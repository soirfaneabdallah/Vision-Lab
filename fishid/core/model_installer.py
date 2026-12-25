
"""Installation transactionnelle des modèles de Vision Lab.

Responsabilités :
- préparer les fichiers dans un répertoire temporaire situé sous models_dir ;
- copier les artefacts locaux ou télécharger les artefacts HTTPS ;
- vérifier l'intégrité et la structure du modèle avant installation ;
- sauvegarder les fichiers déjà installés ;
- remplacer les fichiers de manière atomique ;
- restaurer les fichiers précédents en cas d'échec ;
- prendre en charge l'annulation et empêcher les installations concurrentes.

Ce module ne charge jamais les modèles en mémoire et ne désérialise
jamais les fichiers pickle.

Les artefacts distants doivent avoir un SHA-256 valide. Cette exigence
est appliquée par ModelDownloader.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import threading

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


logger = logging.getLogger(__name__)

_SHA256_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")


class ModelInstallationError(RuntimeError):
    """Erreur pendant la préparation ou l'installation d'un modèle."""


class InstallationCancelled(ModelInstallationError):
    """Installation annulée par l'utilisateur."""


@dataclass
class ModelInstallationResult:
    """Résultat d'une opération d'installation."""

    model_id: str
    success: bool
    installed_files: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rolled_back: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "success": self.success,
            "installed_files": list(self.installed_files),
            "skipped_files": list(self.skipped_files),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "rolled_back": self.rolled_back,
        }


class ModelInstaller:
    """Installe un modèle depuis des artefacts déjà résolus.

    Parameters
    ----------
    models_dir:
        Répertoire racine des modèles.
    validator:
        Instance de ModelValidator.
    downloader_class:
        Classe ModelDownloader. L'injection permet de tester l'installateur
        sans réseau.
    dependency_checker:
        Fonction facultative appelée avec l'identifiant du modèle.
        Elle doit retourner True si les dépendances sont satisfaites.
    """

    _installation_lock = threading.Lock()

    def __init__(
        self,
        models_dir: str | Path = "models",
        validator: Any | None = None,
        downloader_class: Any | None = None,
        dependency_checker: Callable[[str], bool] | None = None,
    ) -> None:
        self.models_dir = Path(models_dir).expanduser().resolve()
        self.models_dir.mkdir(parents=True, exist_ok=True)

        if validator is None:
            from fishid.core.model_validator import ModelValidator

            validator = ModelValidator(self.models_dir)

        if downloader_class is None:
            from fishid.core.model_downloader import ModelDownloader

            downloader_class = ModelDownloader

        self.validator = validator
        self.downloader_class = downloader_class
        self.dependency_checker = dependency_checker

    # ------------------------------------------------------------------
    # Utilitaires
    # ------------------------------------------------------------------

    @staticmethod
    def _check_cancelled(cancel_event: threading.Event | None) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise InstallationCancelled("Installation annulée.")

    @staticmethod
    def _model_id(model: Mapping[str, Any]) -> str:
        model_id = model.get("id") or model.get("model_id")

        if not isinstance(model_id, str) or not model_id.strip():
            raise ModelInstallationError(
                "Le modèle doit posséder un identifiant non vide."
            )

        return model_id.strip()

    @staticmethod
    def _safe_filename(filename: str) -> str:
        if not isinstance(filename, str) or not filename.strip():
            raise ModelInstallationError("Nom de fichier invalide.")

        candidate = Path(filename)

        if (
            candidate.is_absolute()
            or candidate.name != filename
            or filename in {".", ".."}
            or "/" in filename
            or "\\" in filename
            or "\x00" in filename
        ):
            raise ModelInstallationError(
                f"Nom de fichier interdit dans le registre : {filename!r}"
            )

        return filename

    def _destination(self, filename: str) -> Path:
        safe_name = self._safe_filename(filename)
        destination = (self.models_dir / safe_name).resolve()

        try:
            destination.relative_to(self.models_dir)
        except ValueError as exc:
            raise ModelInstallationError(
                f"Chemin de destination hors du dossier des modèles : {filename}"
            ) from exc

        return destination

    @staticmethod
    def _file_entries(model: Mapping[str, Any]) -> list[dict[str, Any]]:
        entries = model.get("files")

        if not isinstance(entries, list) or not entries:
            raise ModelInstallationError(
                "Le modèle doit contenir une liste non vide de fichiers."
            )

        normalized: list[dict[str, Any]] = []

        for entry in entries:
            if not isinstance(entry, Mapping):
                raise ModelInstallationError(
                    "Une entrée de fichier du registre est invalide."
                )

            filename = entry.get("filename")
            if not isinstance(filename, str):
                raise ModelInstallationError(
                    "Une entrée du registre ne possède pas de filename valide."
                )

            normalized.append(dict(entry))

        return normalized

    @staticmethod
    def _normalize_artifacts(
        artifacts: Iterable[Any] | Mapping[str, Any],
    ) -> dict[str, Any]:
        if isinstance(artifacts, Mapping):
            values = list(artifacts.values())
        else:
            values = list(artifacts)

        normalized: dict[str, Any] = {}

        for artifact in values:
            filename = getattr(artifact, "filename", None)

            if not isinstance(filename, str) or not filename:
                raise ModelInstallationError(
                    "Un artefact fourni ne possède pas de nom de fichier valide."
                )

            if filename in normalized:
                raise ModelInstallationError(
                    f"Artefact fourni plusieurs fois : {filename}"
                )

            normalized[filename] = artifact

        return normalized

    @staticmethod
    def _validation_is_successful(result: Any) -> bool:
        if isinstance(result, bool):
            return result

        if isinstance(result, Mapping):
            return bool(result.get("valid", False))

        return bool(getattr(result, "valid", False))

    @staticmethod
    def _validation_messages(result: Any) -> list[str]:
        messages: list[str] = []

        if isinstance(result, Mapping):
            errors = result.get("errors", [])
            warnings = result.get("warnings", [])
        else:
            errors = getattr(result, "errors", [])
            warnings = getattr(result, "warnings", [])

        for item in errors or []:
            messages.append(str(item))

        for item in warnings or []:
            messages.append(f"Avertissement : {item}")

        return messages

    # ------------------------------------------------------------------
    # Préparation des artefacts
    # ------------------------------------------------------------------

    def _prepare_local_artifact(
        self,
        artifact: Any,
        destination: Path,
    ) -> None:
        source_value = getattr(artifact, "location", None)

        if not source_value:
            raise ModelInstallationError(
                f"Source locale absente pour {destination.name}."
            )

        source = Path(source_value).expanduser().resolve()

        if not source.is_file():
            raise ModelInstallationError(
                f"Fichier source local introuvable : {source}"
            )

        if source == destination:
            raise ModelInstallationError(
                f"Le fichier {destination.name} est déjà à sa destination."
            )

        shutil.copyfile(source, destination)

    def _prepare_remote_artifact(
        self,
        artifact: Any,
        staging_dir: Path,
        cancel_event: threading.Event | None,
        progress_callback: Callable[[int, Any], None] | None,
        expected_size: int | None,
    ) -> Path:
        provider = getattr(artifact, "provider", None)
        location = getattr(artifact, "location", None)

        if provider not in {"direct_url", "url", "github", "huggingface"}:
            raise ModelInstallationError(
                f"Fournisseur distant non pris en charge : {provider!r}"
            )

        if not isinstance(location, str) or not location.lower().startswith(
            "https://"
        ):
            raise ModelInstallationError(
                f"URL HTTPS invalide pour {artifact.filename}."
            )

        checksum = getattr(artifact, "sha256", None)
        if not isinstance(checksum, str) or not _SHA256_PATTERN.fullmatch(
            checksum
        ):
            raise ModelInstallationError(
                f"SHA-256 absent ou invalide pour {artifact.filename}."
            )

        downloader = self.downloader_class(staging_dir)

        downloaded_path = downloader.download(
            artifact,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
            expected_size=expected_size,
            overwrite=True,
        )

        path = Path(downloaded_path).resolve()

        try:
            path.relative_to(staging_dir.resolve())
        except ValueError as exc:
            raise ModelInstallationError(
                "Le téléchargeur a produit un fichier hors du dossier temporaire."
            ) from exc

        if not path.is_file():
            raise ModelInstallationError(
                f"Le fichier téléchargé est introuvable : {path.name}"
            )

        return path

    def _prepare_artifact(
        self,
        artifact: Any,
        staging_dir: Path,
        cancel_event: threading.Event | None,
        progress_callback: Callable[[int, Any], None] | None,
        expected_size: int | None,
    ) -> Path:
        self._check_cancelled(cancel_event)

        filename = self._safe_filename(artifact.filename)
        provider = getattr(artifact, "provider", None)

        staged_path = staging_dir / filename

        if provider in {None, "local"}:
            self._prepare_local_artifact(artifact, staged_path)
        else:
            staged_path = self._prepare_remote_artifact(
                artifact=artifact,
                staging_dir=staging_dir,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
                expected_size=expected_size,
            )

            # Le nom renvoyé par le téléchargeur doit correspondre au registre.
            if staged_path.name != filename:
                raise ModelInstallationError(
                    f"Nom téléchargé inattendu : {staged_path.name}, "
                    f"attendu : {filename}."
                )

        self._check_cancelled(cancel_event)
        return staged_path

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def _validate_staged_model(
        self,
        model: Mapping[str, Any],
        staged_paths: dict[str, Path],
    ) -> tuple[bool, list[str]]:
        result = self.validator.validate_model(
            model,
            file_paths=staged_paths,
        )

        messages = self._validation_messages(result)

        if not self._validation_is_successful(result):
            if not messages:
                messages.append("La validation du modèle a échoué.")

            return False, messages

        return True, messages

    # ------------------------------------------------------------------
    # Commit et rollback
    # ------------------------------------------------------------------

    def _commit(
        self,
        staged_paths: dict[str, Path],
        backup_dir: Path,
        cancel_event: threading.Event | None,
    ) -> tuple[list[str], bool]:
        installed: list[str] = []
        previous_files: dict[str, Path] = {}
        created_files: set[str] = set()

        try:
            for filename, staged_path in staged_paths.items():
                self._check_cancelled(cancel_event)

                destination = self._destination(filename)

                if destination.exists():
                    if not destination.is_file():
                        raise ModelInstallationError(
                            f"La destination existe mais n'est pas un fichier : "
                            f"{destination}"
                        )

                    backup_path = backup_dir / filename
                    shutil.copy2(destination, backup_path)
                    previous_files[filename] = backup_path
                else:
                    created_files.add(filename)

                os.replace(staged_path, destination)
                installed.append(filename)

            return installed, False

        except Exception as commit_error:
            logger.exception(
                "Échec du commit du modèle. Début du rollback."
            )

            rollback_errors: list[str] = []

            for filename in reversed(installed):
                destination = self._destination(filename)

                try:
                    backup_path = previous_files.get(filename)

                    if backup_path is not None and backup_path.exists():
                        os.replace(backup_path, destination)
                    elif filename in created_files:
                        if destination.exists():
                            destination.unlink()

                except OSError as rollback_error:
                    rollback_errors.append(
                        f"{filename} : {rollback_error}"
                    )

            message = f"Échec de l'installation : {commit_error}"

            if rollback_errors:
                message += (
                    " | Erreurs pendant le rollback : "
                    + "; ".join(rollback_errors)
                )

            raise ModelInstallationError(message) from commit_error

    # ------------------------------------------------------------------
    # API publique
    # ------------------------------------------------------------------

    def install_model(
        self,
        model: Mapping[str, Any],
        artifacts: Iterable[Any] | Mapping[str, Any],
        cancel_event: threading.Event | None = None,
        progress_callback: Callable[[int, Any], None] | None = None,
        overwrite: bool = True,
    ) -> ModelInstallationResult:
        """Prépare, valide et installe un modèle.

        Parameters
        ----------
        model:
            Dictionnaire du modèle provenant du registre.
        artifacts:
            Artefacts résolus par ModelSourceFactory. Ils peuvent être
            fournis sous forme de liste ou de dictionnaire.
        cancel_event:
            Événement threading.Event facultatif pour annuler l'opération.
        progress_callback:
            Callback transmis au téléchargeur.
        overwrite:
            Autorise le remplacement des fichiers déjà présents.
        """

        model_id = self._model_id(model)
        result = ModelInstallationResult(
            model_id=model_id,
            success=False,
        )

        if not self._installation_lock.acquire(blocking=False):
            result.errors.append(
                "Une autre installation est déjà en cours."
            )
            return result

        staging_dir: Path | None = None

        try:
            self._check_cancelled(cancel_event)

            if self.dependency_checker is not None:
                if not self.dependency_checker(model_id):
                    raise ModelInstallationError(
                        f"Les dépendances du modèle {model_id} "
                        "ne sont pas toutes installées."
                    )

            entries = self._file_entries(model)
            artifact_map = self._normalize_artifacts(artifacts)

            entry_map: dict[str, dict[str, Any]] = {}

            for entry in entries:
                filename = self._safe_filename(entry["filename"])

                if filename in entry_map:
                    raise ModelInstallationError(
                        f"Fichier déclaré plusieurs fois dans le registre : "
                        f"{filename}"
                    )

                entry_map[filename] = entry

            unknown_artifacts = set(artifact_map) - set(entry_map)

            if unknown_artifacts:
                raise ModelInstallationError(
                    "Artefacts non déclarés dans le modèle : "
                    + ", ".join(sorted(unknown_artifacts))
                )

            missing_required = [
                filename
                for filename, entry in entry_map.items()
                if entry.get("required", True)
                and filename not in artifact_map
            ]

            if missing_required:
                raise ModelInstallationError(
                    "Artefacts obligatoires manquants : "
                    + ", ".join(missing_required)
                )

            if not artifact_map:
                raise ModelInstallationError(
                    "Aucun artefact à installer n'a été fourni."
                )

            if not overwrite:
                existing = [
                    filename
                    for filename in artifact_map
                    if self._destination(filename).exists()
                ]

                if existing:
                    raise ModelInstallationError(
                        "Certains fichiers existent déjà et overwrite=False : "
                        + ", ".join(existing)
                    )

            staging_dir = Path(
                tempfile.mkdtemp(
                    prefix=f".install-{model_id}-",
                    dir=self.models_dir,
                )
            )

            backup_dir = staging_dir / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)

            staged_paths: dict[str, Path] = {}

            # Préparation de tous les fichiers avant toute modification
            # des destinations définitives.
            for index, (filename, entry) in enumerate(entry_map.items(), start=1):
                self._check_cancelled(cancel_event)

                artifact = artifact_map.get(filename)

                if artifact is None:
                    result.skipped_files.append(filename)
                    continue

                expected_size = entry.get("size_bytes")

                if expected_size is not None:
                    if (
                        isinstance(expected_size, bool)
                        or not isinstance(expected_size, int)
                        or expected_size < 0
                    ):
                        raise ModelInstallationError(
                            f"Taille attendue invalide pour {filename}."
                        )

                staged_path = self._prepare_artifact(
                    artifact=artifact,
                    staging_dir=staging_dir,
                    cancel_event=cancel_event,
                    progress_callback=progress_callback,
                    expected_size=expected_size,
                )

                staged_paths[filename] = staged_path

            if not staged_paths:
                raise ModelInstallationError(
                    "Aucun fichier n'a été préparé pour l'installation."
                )

            self._check_cancelled(cancel_event)

            # Validation complète du modèle dans son emplacement temporaire.
            is_valid, validation_messages = self._validate_staged_model(
                model=model,
                staged_paths=staged_paths,
            )

            result.warnings.extend(
                message
                for message in validation_messages
                if message.startswith("Avertissement :")
            )

            validation_errors = [
                message
                for message in validation_messages
                if not message.startswith("Avertissement :")
            ]

            if not is_valid:
                raise ModelInstallationError(
                    "Validation du modèle impossible : "
                    + "; ".join(validation_errors)
                )

            self._check_cancelled(cancel_event)

            # Remplacement des destinations uniquement après validation.
            installed, rolled_back = self._commit(
                staged_paths=staged_paths,
                backup_dir=backup_dir,
                cancel_event=cancel_event,
            )

            result.installed_files.extend(installed)
            result.rolled_back = rolled_back
            result.success = True

            logger.info(
                "Modèle %s installé. Fichiers : %s",
                model_id,
                ", ".join(installed),
            )

            return result

        except InstallationCancelled as exc:
            result.errors.append(str(exc))
            logger.info("Installation annulée pour %s.", model_id)
            return result

        except Exception as exc:
            result.errors.append(str(exc))
            logger.exception(
                "Échec de l'installation du modèle %s.",
                model_id,
            )
            return result

        finally:
            if staging_dir is not None:
                try:
                    shutil.rmtree(staging_dir, ignore_errors=False)
                except FileNotFoundError:
                    pass
                except OSError:
                    logger.exception(
                        "Impossible de nettoyer le dossier temporaire : %s",
                        staging_dir,
                    )

            self._installation_lock.release()
