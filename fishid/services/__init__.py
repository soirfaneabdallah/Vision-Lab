
"""Service central de gestion des modèles de Vision Lab.

Ce service orchestre :
- le registre des modèles ;
- la résolution des sources ;
- la vérification des dépendances ;
- la validation des modèles ;
- l'installation sécurisée.

Il ne charge pas les modèles en mémoire et ne dépend pas de PySide6.
"""

from __future__ import annotations

import logging

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from fishid.core.model_registry_manager import ModelRegistryManager
from fishid.core.model_sources.source_factory import ModelSourceFactory
from fishid.core.model_validator import ModelValidator
from fishid.core.model_installer import ModelInstaller


logger = logging.getLogger(__name__)


class ModelManagementError(Exception):
    """Erreur générale du service de gestion des modèles."""


class ModelNotFoundError(ModelManagementError):
    """Modèle absent du registre."""


class ModelResolutionError(ModelManagementError):
    """Impossible de résoudre les fichiers d'un modèle."""


@dataclass
class ModelManagementResult:
    """Résultat normalisé d'une opération de gestion."""

    success: bool
    model_id: str
    message: str
    installed_files: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_installation_result(
        cls,
        model_id: str,
        result: Any,
    ) -> "ModelManagementResult":
        """Convertit le résultat de ModelInstaller."""

        return cls(
            success=bool(getattr(result, "success", False)),
            model_id=model_id,
            message=str(
                getattr(
                    result,
                    "message",
                    "Installation terminée." if getattr(
                        result, "success", False
                    ) else "Échec de l'installation.",
                )
            ),
            installed_files=list(
                getattr(result, "installed_files", []) or []
            ),
            skipped_files=list(
                getattr(result, "skipped_files", []) or []
            ),
            errors=list(getattr(result, "errors", []) or []),
            warnings=list(getattr(result, "warnings", []) or []),
            details={
                "rolled_back": getattr(result, "rolled_back", False),
                "backup_path": getattr(result, "backup_path", None),
            },
        )


class ModelManagementService:
    """Point d'entrée central pour la gestion des modèles."""

    def __init__(
        self,
        models_dir: str | Path = "models",
        registry_manager: Optional[ModelRegistryManager] = None,
        validator: Optional[ModelValidator] = None,
        installer: Optional[ModelInstaller] = None,
        source_factory: Any = ModelSourceFactory,
    ) -> None:
        self.models_dir = Path(models_dir).expanduser().resolve()

        if not self.models_dir.exists():
            raise ModelManagementError(
                f"Le dossier des modèles n'existe pas : "
                f"{self.models_dir}"
            )

        if not self.models_dir.is_dir():
            raise ModelManagementError(
                f"Le chemin des modèles n'est pas un dossier : "
                f"{self.models_dir}"
            )

        self.registry_manager = (
            registry_manager
            or ModelRegistryManager(models_dir=self.models_dir)
        )

        self.validator = (
            validator
            or ModelValidator(models_dir=self.models_dir)
        )

        self.installer = (
            installer
            or ModelInstaller(
                models_dir=self.models_dir,
                validator=self.validator,
            )
        )

        self.source_factory = source_factory

        # Le registre doit être chargé avant toute opération.
        self.registry_manager.load_registry()

        logger.info(
            "Service de gestion des modèles initialisé : %s",
            self.models_dir,
        )

    # ---------------------------------------------------------
    # REGISTRE
    # ---------------------------------------------------------

    def get_catalog(self) -> dict[str, Any]:
        """Retourne les informations générales du catalogue."""

        return self.registry_manager.get_catalog_info()

    def list_models(self) -> list[dict[str, Any]]:
        """Retourne la liste des modèles déclarés."""

        return self.registry_manager.list_models()

    def get_model(self, model_id: str) -> dict[str, Any]:
        """Récupère un modèle par son identifiant."""

        model = self.registry_manager.get_model(model_id)

        if model is None:
            raise ModelNotFoundError(
                f"Modèle introuvable dans le registre : {model_id}"
            )

        return model

    def get_model_details(self, model_id: str) -> dict[str, Any]:
        """Retourne les informations détaillées d'un modèle."""

        model = self.get_model(model_id)

        installation = (
            self.registry_manager.get_model_installation_status(
                model_id
            )
        )

        dependencies = self.get_dependencies(model_id)

        return {
            "model": model,
            "installation": installation,
            "dependencies": dependencies,
        }

    # ---------------------------------------------------------
    # INSTALLATION ET ÉTAT
    # ---------------------------------------------------------

    def get_installation_status(
        self,
        model_id: Optional[str] = None,
    ) -> Any:
        """Retourne l'état d'installation d'un modèle ou du catalogue."""

        if model_id is not None:
            self.get_model(model_id)

            return (
                self.registry_manager.get_model_installation_status(
                    model_id
                )
            )

        return self.registry_manager.list_installation_status()

    def get_installed_file_paths(
        self,
        model_id: str,
    ) -> dict[str, Path]:
        """Retourne les chemins des fichiers actuellement présents."""

        model = self.get_model(model_id)
        paths: dict[str, Path] = {}

        for file_info in model.get("files", []):
            filename = file_info["filename"]
            path = self.registry_manager.get_file_path(
                filename
            )

            if path is not None and Path(path).is_file():
                paths[filename] = Path(path)

        return paths

    # ---------------------------------------------------------
    # DÉPENDANCES
    # ---------------------------------------------------------

    def get_dependencies(self, model_id: str) -> list[str]:
        """Retourne les dépendances directes d'un modèle."""

        self.get_model(model_id)

        return list(
            self.registry_manager.get_dependencies(model_id)
        )

    def check_dependencies(
        self,
        model_id: str,
    ) -> dict[str, Any]:
        """Vérifie si les dépendances sont installées."""

        self.get_model(model_id)

        installed = (
            self.registry_manager.check_dependencies_installed(
                model_id
            )
        )

        dependencies = self.get_dependencies(model_id)

        return {
            "model_id": model_id,
            "valid": bool(installed),
            "dependencies": dependencies,
        }

    # ---------------------------------------------------------
    # RÉSOLUTION DES SOURCES
    # ---------------------------------------------------------

    def resolve_model(
        self,
        model_id: str,
        include_optional: bool = True,
    ) -> list[Any]:
        """Résout les artefacts nécessaires à un modèle.

        Les fichiers locaux facultatifs absents sont ignorés.
        Les fichiers obligatoires absents restent des erreurs.
        Les sources distantes sont résolues sans téléchargement.
        """

        model = self.get_model(model_id)
        artifacts = []
        missing_required = []

        for file_info in model.get("files", []):
            filename = file_info["filename"]
            required = bool(file_info.get("required", True))

            if not required and not include_optional:
                continue

            try:
                artifact = self.source_factory.resolve(
                    model,
                    file_info,
                    self.models_dir,
                )

            except Exception as exc:
                if required:
                    missing_required.append(
                        f"{filename}: {exc}"
                    )
                else:
                    logger.warning(
                        "Fichier facultatif ignoré : %s (%s)",
                        filename,
                        exc,
                    )
                continue

            if artifact is None:
                if required:
                    missing_required.append(
                        f"{filename}: aucune source disponible"
                    )
                continue

            is_remote = bool(
                getattr(artifact, "is_remote", False)
            )

            if not is_remote:
                location = Path(artifact.location)

                if not location.is_file():
                    if required:
                        missing_required.append(
                            f"{filename}: fichier local absent"
                        )
                    else:
                        logger.info(
                            "Fichier facultatif absent : %s",
                            filename,
                        )
                    continue

            artifacts.append(artifact)

        if missing_required:
            raise ModelResolutionError(
                "Impossible de résoudre les fichiers obligatoires : "
                + "; ".join(missing_required)
            )

        return artifacts

    # ---------------------------------------------------------
    # VALIDATION
    # ---------------------------------------------------------

    def validate_model(
        self,
        model_id: str,
    ) -> Any:
        """Valide les fichiers installés d'un modèle."""

        model = self.get_model(model_id)
        file_paths = self.get_installed_file_paths(model_id)

        return self.validator.validate_model(
            model,
            file_paths=file_paths,
        )

    # ---------------------------------------------------------
    # INSTALLATION
    # ---------------------------------------------------------

    def install_model(
        self,
        model_id: str,
        cancel_event=None,
        progress_callback=None,
        overwrite: bool = True,
        include_optional: bool = True,
    ) -> ModelManagementResult:
        """Résout, valide et installe un modèle.

        Les dépendances ne sont pas installées automatiquement.
        Elles sont vérifiées avant l'installation.
        """

        model = self.get_model(model_id)

        dependency_status = self.check_dependencies(model_id)

        if not dependency_status["valid"]:
            missing = [
                dependency
                for dependency in dependency_status["dependencies"]
                if not self._is_dependency_installed(dependency)
            ]

            return ModelManagementResult(
                success=False,
                model_id=model_id,
                message="Les dépendances du modèle ne sont pas installées.",
                errors=[
                    f"Dépendance manquante : {item}"
                    for item in missing
                ],
            )

        try:
            artifacts = self.resolve_model(
                model_id,
                include_optional=include_optional,
            )

            if cancel_event is not None and cancel_event.is_set():
                return ModelManagementResult(
                    success=False,
                    model_id=model_id,
                    message="Installation annulée.",
                    errors=["Opération annulée avant l'installation."],
                )

            result = self.installer.install_model(
                model=model,
                artifacts=artifacts,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
                overwrite=overwrite,
            )

            return ModelManagementResult.from_installation_result(
                model_id,
                result,
            )

        except Exception as exc:
            logger.exception(
                "Erreur de gestion pendant l'installation de %s",
                model_id,
            )

            return ModelManagementResult(
                success=False,
                model_id=model_id,
                message="Impossible d'installer le modèle.",
                errors=[str(exc)],
            )

    def _is_dependency_installed(
        self,
        dependency_id: str,
    ) -> bool:
        """Vérifie l'état d'installation d'une dépendance."""

        try:
            status = (
                self.registry_manager.get_model_installation_status(
                    dependency_id
                )
            )
        except Exception:
            return False

        if isinstance(status, dict):
            return bool(
                status.get("installed", False)
                or status.get("is_installed", False)
            )

        return bool(
            getattr(status, "installed", False)
            or getattr(status, "is_installed", False)
        )
