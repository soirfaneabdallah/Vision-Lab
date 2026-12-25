
"""Validation de l'intégrité des modèles de Vision Lab.

Ce module vérifie les fichiers d'un modèle avant leur installation ou
leur utilisation.

Contrôles :
- existence et accessibilité du fichier ;
- nom de fichier sécurisé ;
- taille minimale et taille attendue ;
- empreinte SHA-256 ;
- cohérence entre le rôle déclaré et l'extension ;
- présence des fichiers obligatoires d'un modèle.

Sécurité :
- aucun fichier pickle n'est désérialisé ;
- aucun modèle n'est exécuté ou chargé ;
- aucun téléchargement n'est effectué ;
- les chemins déclarés dans le catalogue ne peuvent pas contenir
  de traversée de répertoires.

Le module utilise uniquement la bibliothèque standard Python.
"""

from __future__ import annotations

import hashlib
import logging
import re

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping


logger = logging.getLogger(__name__)


SHA256_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")

CHUNK_SIZE = 1024 * 1024


# Extensions reconnues selon les rôles des fichiers.
ROLE_EXTENSIONS: dict[str, set[str]] = {
    "model": {
        ".onnx",
        ".pt",
        ".pth",
        ".torch",
        ".h5",
        ".keras",
        ".pb",
        ".tflite",
        ".engine",
        ".xml",
        ".bin",
        ".safetensors",
        ".gguf",
        ".ggml",
        ".pkl",
        ".pickle",
        ".joblib",
    },
    "weights": {
        ".pt",
        ".pth",
        ".bin",
        ".safetensors",
        ".weights",
    },
    "backbone": {
        ".onnx",
        ".pt",
        ".pth",
        ".h5",
        ".keras",
        ".safetensors",
    },
    "classifier": {
        ".onnx",
        ".pt",
        ".pth",
        ".h5",
        ".keras",
        ".pkl",
        ".pickle",
        ".joblib",
    },
    "detector": {
        ".onnx",
        ".pt",
        ".pth",
        ".engine",
        ".xml",
        ".bin",
    },
    "data": {
        ".data",
        ".bin",
        ".dat",
        ".weights",
    },
    "labels": {
        ".names",
        ".txt",
        ".json",
        ".yaml",
        ".yml",
        ".csv",
    },
    "config": {
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
    },
    "metadata": {
        ".json",
        ".txt",
        ".yaml",
        ".yml",
        ".md",
    },
}

DEFAULT_ALLOWED_EXTENSIONS = {
    extension
    for extensions in ROLE_EXTENSIONS.values()
    for extension in extensions
}


@dataclass
class FileValidationResult:
    """Résultat de validation d'un fichier."""

    filename: str
    path: str

    valid: bool = False
    exists: bool = False

    size_bytes: int | None = None
    expected_size_bytes: int | None = None

    sha256: str | None = None
    expected_sha256: str | None = None

    hash_verified: bool = False

    role: str | None = None
    extension: str | None = None

    required: bool = True

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "path": self.path,
            "valid": self.valid,
            "exists": self.exists,
            "size_bytes": self.size_bytes,
            "expected_size_bytes": self.expected_size_bytes,
            "sha256": self.sha256,
            "expected_sha256": self.expected_sha256,
            "hash_verified": self.hash_verified,
            "role": self.role,
            "extension": self.extension,
            "required": self.required,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


@dataclass
class ModelValidationResult:
    """Résultat de validation de tous les fichiers d'un modèle."""

    model_id: str
    model_name: str = ""

    valid: bool = False

    files_checked: int = 0
    files_valid: int = 0
    files_missing: int = 0
    files_invalid: int = 0
    optional_files_missing: int = 0

    files: list[FileValidationResult] = field(default_factory=list)

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "model_name": self.model_name,
            "valid": self.valid,
            "files_checked": self.files_checked,
            "files_valid": self.files_valid,
            "files_missing": self.files_missing,
            "files_invalid": self.files_invalid,
            "optional_files_missing": self.optional_files_missing,
            "files": [item.to_dict() for item in self.files],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


class ModelValidationError(Exception):
    """Erreur générale de validation d'un modèle."""


class ModelValidator:
    """Validateur indépendant des modèles de Vision Lab."""

    def __init__(
        self,
        models_dir: str | Path,
        chunk_size: int = CHUNK_SIZE,
        min_file_size: int = 1,
        allowed_extensions: Iterable[str] | None = None,
        require_sha256: bool = False,
    ) -> None:
        self.models_dir = Path(models_dir).expanduser().resolve()

        self.chunk_size = max(4096, int(chunk_size))
        self.min_file_size = max(0, int(min_file_size))

        self.require_sha256 = bool(require_sha256)

        extensions = (
            allowed_extensions
            if allowed_extensions is not None
            else DEFAULT_ALLOWED_EXTENSIONS
        )

        self.allowed_extensions = {
            str(extension).lower()
            if str(extension).startswith(".")
            else f".{str(extension).lower()}"
            for extension in extensions
        }

    # ---------------------------------------------------------
    # Utilitaires
    # ---------------------------------------------------------

    @staticmethod
    def _safe_filename(filename: str) -> str:
        """Refuse les chemins et les noms de fichiers dangereux."""

        if not isinstance(filename, str) or not filename.strip():
            raise ModelValidationError(
                "Nom de fichier absent ou invalide."
            )

        filename = filename.strip()

        if "\x00" in filename:
            raise ModelValidationError(
                "Le nom contient un caractère nul."
            )

        path = Path(filename)

        if path.is_absolute():
            raise ModelValidationError(
                f"Chemin absolu interdit dans le catalogue : {filename}"
            )

        if path.name != filename:
            raise ModelValidationError(
                f"Chemin relatif interdit dans le catalogue : {filename}"
            )

        if filename in {".", ".."}:
            raise ModelValidationError(
                "Nom de fichier interdit."
            )

        return filename

    @staticmethod
    def _get_expected_sha256(
        file_info: Mapping[str, Any],
    ) -> str | None:
        """Récupère le SHA-256 défini au niveau du fichier ou de sa source."""

        direct_hash = file_info.get("sha256")

        source = file_info.get("source")

        source_hash = None

        if isinstance(source, Mapping):
            source_hash = source.get("sha256")

        value = direct_hash or source_hash

        if value is None:
            return None

        if not isinstance(value, str):
            raise ModelValidationError(
                "L'empreinte SHA-256 doit être une chaîne de caractères."
            )

        value = value.strip().lower()

        if not SHA256_PATTERN.fullmatch(value):
            raise ModelValidationError(
                "L'empreinte SHA-256 déclarée est invalide."
            )

        return value

    @staticmethod
    def _get_expected_size(
        file_info: Mapping[str, Any],
    ) -> int | None:
        value = file_info.get("size_bytes")

        if value is None:
            return None

        if isinstance(value, bool):
            raise ModelValidationError(
                "La taille attendue doit être un entier positif."
            )

        try:
            size = int(value)
        except (TypeError, ValueError) as exc:
            raise ModelValidationError(
                "La taille attendue est invalide."
            ) from exc

        if size < 0:
            raise ModelValidationError(
                "La taille attendue ne peut pas être négative."
            )

        return size

    @staticmethod
    def _get_file_role(
        file_info: Mapping[str, Any],
    ) -> str:
        role = file_info.get("role", "model")

        if not isinstance(role, str) or not role.strip():
            return "model"

        return role.strip().lower()

    def _check_extension(
        self,
        filename: str,
        role: str,
    ) -> tuple[bool, str]:
        extension = Path(filename).suffix.lower()

        if not extension:
            return False, extension

        if extension not in self.allowed_extensions:
            return False, extension

        expected_extensions = ROLE_EXTENSIONS.get(role)

        if expected_extensions is not None:
            if extension not in expected_extensions:
                return False, extension

        return True, extension

    def _resolve_file_path(
        self,
        filename: str,
        supplied_path: str | Path | None = None,
    ) -> Path:
        """Résout un chemin sans autoriser une sortie du dossier modèles."""

        safe_name = self._safe_filename(filename)

        candidate = (
            Path(supplied_path).expanduser()
            if supplied_path is not None
            else self.models_dir / safe_name
        )

        try:
            resolved = candidate.resolve(strict=False)
            resolved.relative_to(self.models_dir)
        except (ValueError, OSError) as exc:
            raise ModelValidationError(
                f"Le fichier sort du dossier autorisé : {filename}"
            ) from exc

        return resolved

    # ---------------------------------------------------------
    # Calcul SHA-256
    # ---------------------------------------------------------

    def calculate_sha256(
        self,
        file_path: str | Path,
    ) -> str:
        """Calcule le SHA-256 sans charger le fichier entièrement en mémoire."""

        path = Path(file_path)

        if not path.is_file():
            raise ModelValidationError(
                f"Impossible de calculer le SHA-256 : fichier absent ({path})."
            )

        digest = hashlib.sha256()

        try:
            with path.open("rb") as file:
                while True:
                    chunk = file.read(self.chunk_size)

                    if not chunk:
                        break

                    digest.update(chunk)

        except OSError as exc:
            raise ModelValidationError(
                f"Erreur de lecture pendant le calcul SHA-256 : {exc}"
            ) from exc

        return digest.hexdigest()

    # ---------------------------------------------------------
    # Validation d'un fichier
    # ---------------------------------------------------------

    def validate_file(
        self,
        file_path: str | Path,
        file_info: Mapping[str, Any] | None = None,
        *,
        strict_hash: bool | None = None,
    ) -> FileValidationResult:
        """Valide un fichier individuel.

        file_info peut contenir :
            filename
            required
            role
            size_bytes
            sha256
            source.sha256

        strict_hash :
            True  : refuse un fichier sans SHA-256 attendu.
            False : accepte un fichier local sans SHA-256.
            None  : utilise require_sha256 configuré dans le constructeur.
        """

        info: Mapping[str, Any] = file_info or {}

        filename = str(
            info.get("filename")
            or Path(file_path).name
        )

        required = bool(info.get("required", True))
        role = self._get_file_role(info)

        result = FileValidationResult(
            filename=filename,
            path=str(file_path),
            required=required,
            role=role,
        )

        enforce_hash = (
            self.require_sha256
            if strict_hash is None
            else bool(strict_hash)
        )

        try:
            filename = self._safe_filename(filename)

            result.filename = filename

            expected_size = self._get_expected_size(info)
            expected_hash = self._get_expected_sha256(info)

            result.expected_size_bytes = expected_size
            result.expected_sha256 = expected_hash

            extension_valid, extension = self._check_extension(
                filename,
                role,
            )

            result.extension = extension

            if not extension_valid:
                result.errors.append(
                    f"Extension non autorisée pour le rôle '{role}' : "
                    f"{extension or '(aucune)'}."
                )

            path = self._resolve_file_path(
                filename,
                supplied_path=file_path,
            )

            result.path = str(path)

            if not path.exists():
                result.errors.append(
                    f"Fichier absent : {filename}."
                )

                return result

            if not path.is_file():
                result.errors.append(
                    f"Le chemin n'est pas un fichier régulier : {filename}."
                )

                return result

            result.exists = True

            try:
                actual_size = path.stat().st_size
            except OSError as exc:
                result.errors.append(
                    f"Impossible de lire la taille du fichier : {exc}"
                )

                return result

            result.size_bytes = actual_size

            if actual_size < self.min_file_size:
                result.errors.append(
                    f"Fichier vide ou trop petit : {actual_size} octet(s)."
                )

            if expected_size is not None:
                if actual_size != expected_size:
                    result.errors.append(
                        "Taille incorrecte : "
                        f"{actual_size} octets reçus, "
                        f"{expected_size} attendus."
                    )

            if expected_hash is None:
                if enforce_hash:
                    result.errors.append(
                        "Empreinte SHA-256 absente : "
                        "validation stricte impossible."
                    )
                else:
                    result.warnings.append(
                        "Aucun SHA-256 de référence dans le catalogue : "
                        "l'intégrité cryptographique n'a pas été vérifiée."
                    )
            else:
                actual_hash = self.calculate_sha256(path)

                result.sha256 = actual_hash

                if actual_hash.lower() != expected_hash.lower():
                    result.errors.append(
                        "SHA-256 incorrect : le fichier ne correspond "
                        "pas à l'empreinte du catalogue."
                    )
                else:
                    result.hash_verified = True

        except ModelValidationError as exc:
            result.errors.append(str(exc))

        except OSError as exc:
            result.errors.append(
                f"Erreur système pendant la validation : {exc}"
            )

        except Exception as exc:
            logger.exception(
                "Erreur inattendue pendant la validation de %s",
                filename,
            )

            result.errors.append(
                f"Erreur inattendue : {exc}"
            )

        result.valid = not result.errors

        return result

    # ---------------------------------------------------------
    # Validation d'un modèle complet
    # ---------------------------------------------------------

    def validate_model(
        self,
        model: Mapping[str, Any],
        file_paths: Mapping[str, str | Path] | None = None,
        *,
        strict_hash: bool | None = None,
    ) -> ModelValidationResult:
        """Valide tous les fichiers déclarés dans un modèle du registre.

        file_paths permet de fournir des chemins temporaires, par exemple
        pour valider les fichiers téléchargés dans un dossier staging.

        Les clés de file_paths doivent correspondre aux noms de fichiers.
        """

        if not isinstance(model, Mapping):
            raise ModelValidationError(
                "La définition du modèle doit être un dictionnaire."
            )

        model_id = str(model.get("id", "unknown"))

        result = ModelValidationResult(
            model_id=model_id,
            model_name=str(model.get("name", model_id)),
        )

        declared_files = model.get("files")

        if not isinstance(declared_files, list) or not declared_files:
            result.errors.append(
                f"Le modèle '{model_id}' ne contient aucune liste de fichiers."
            )

            return result

        supplied_paths = file_paths or {}

        seen_filenames: set[str] = set()

        for file_info in declared_files:
            if not isinstance(file_info, Mapping):
                result.files_invalid += 1
                result.errors.append(
                    "Une entrée de fichier du catalogue est invalide."
                )
                continue

            filename = file_info.get("filename")

            if not isinstance(filename, str) or not filename.strip():
                result.files_invalid += 1
                result.errors.append(
                    "Une entrée de fichier ne possède pas de nom valide."
                )
                continue

            filename = filename.strip()

            if filename in seen_filenames:
                result.files_invalid += 1
                result.errors.append(
                    f"Fichier déclaré plusieurs fois : {filename}."
                )
                continue

            seen_filenames.add(filename)

            required = bool(file_info.get("required", True))

            supplied_path = supplied_paths.get(filename)

            path = (
                Path(supplied_path)
                if supplied_path is not None
                else self.models_dir / filename
            )

            file_result = self.validate_file(
                path,
                file_info,
                strict_hash=strict_hash,
            )

            result.files.append(file_result)
            result.files_checked += 1

            if file_result.valid:
                result.files_valid += 1

            elif not file_result.exists:
                if required:
                    result.files_missing += 1
                else:
                    result.optional_files_missing += 1

            else:
                result.files_invalid += 1

            if file_result.errors:
                for error in file_result.errors:
                    if required:
                        result.errors.append(
                            f"{filename} : {error}"
                        )
                    else:
                        result.warnings.append(
                            f"{filename} (facultatif) : {error}"
                        )

            result.warnings.extend(
                f"{filename} : {warning}"
                for warning in file_result.warnings
            )

        result.valid = (
            result.files_invalid == 0
            and result.files_missing == 0
            and not result.errors
        )

        return result

    # ---------------------------------------------------------
    # Intégration avec ModelRegistryManager
    # ---------------------------------------------------------

    def validate_registered_model(
        self,
        model_id: str,
        registry_manager: Any,
        *,
        strict_hash: bool | None = None,
    ) -> ModelValidationResult:
        """Récupère un modèle dans le registre puis le valide."""

        if registry_manager is None:
            raise ModelValidationError(
                "Le gestionnaire du registre est obligatoire."
            )

        getter = getattr(registry_manager, "get_model", None)

        if not callable(getter):
            raise ModelValidationError(
                "Le registre ne fournit pas la méthode get_model()."
            )

        model = getter(model_id)

        if model is None:
            raise ModelValidationError(
                f"Modèle introuvable dans le registre : {model_id}."
            )

        return self.validate_model(
            model,
            strict_hash=strict_hash,
        )

    # ---------------------------------------------------------
    # Validation de plusieurs modèles
    # ---------------------------------------------------------

    def validate_all(
        self,
        models: Iterable[Mapping[str, Any]],
        *,
        strict_hash: bool | None = None,
    ) -> dict[str, ModelValidationResult]:
        """Valide plusieurs modèles et retourne leurs résultats."""

        results: dict[str, ModelValidationResult] = {}

        for model in models:
            if not isinstance(model, Mapping):
                logger.warning(
                    "Entrée de modèle ignorée : définition invalide."
                )
                continue

            model_id = str(model.get("id", "unknown"))

            results[model_id] = self.validate_model(
                model,
                strict_hash=strict_hash,
            )

        return results
