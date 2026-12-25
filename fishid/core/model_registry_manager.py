
"""Gestion du catalogue des modèles de Vision Lab.

Le registre décrit les modèles disponibles et leurs fichiers.
Il ne remplace pas ModelManager, qui reste responsable du chargement
effectif des composants en mémoire.

Le format du catalogue est indépendant de son emplacement :
un registre local ou distant doit respecter le même schéma.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


class ModelRegistryError(Exception):
    """Erreur liée au catalogue des modèles."""


class ModelRegistryManager:
    """Charge, valide et interroge le registre des modèles."""

    SUPPORTED_SCHEMA_VERSION = "1.0"

    def __init__(
        self,
        models_dir: Optional[str | Path] = None,
        registry_path: Optional[str | Path] = None,
    ) -> None:
        self.models_dir = Path(
            models_dir or Path(__file__).resolve().parents[2] / "models"
        ).expanduser().resolve()

        self.registry_path = Path(
            registry_path or self.models_dir / "registry.json"
        ).expanduser().resolve()

        self._registry: dict[str, Any] = {}
        self._models: dict[str, dict[str, Any]] = {}

        self.load_registry()

    # --------------------------------------------------------------
    # Chargement et validation
    # --------------------------------------------------------------

    def load_registry(self) -> dict[str, Any]:
        """Charge le registre JSON et vérifie sa structure."""

        if not self.registry_path.is_file():
            raise ModelRegistryError(
                f"Registre introuvable : {self.registry_path}"
            )

        try:
            with self.registry_path.open("r", encoding="utf-8") as file:
                registry = json.load(file)
        except json.JSONDecodeError as exc:
            raise ModelRegistryError(
                f"Le registre JSON est invalide : {exc}"
            ) from exc
        except OSError as exc:
            raise ModelRegistryError(
                f"Impossible de lire le registre : {exc}"
            ) from exc

        self._validate_registry(registry)

        models = {
            model["id"]: model
            for model in registry["models"]
        }

        self._validate_dependencies(models)

        self._registry = registry
        self._models = models

        logger.info(
            "Registre chargé : %d modèle(s), version %s.",
            len(self._models),
            registry["catalog_version"],
        )

        return self.get_registry()

    def _validate_registry(self, registry: Any) -> None:
        """Vérifie les champs essentiels sans dépendance externe."""

        if not isinstance(registry, dict):
            raise ModelRegistryError(
                "La racine du registre doit être un objet JSON."
            )

        required_fields = {
            "schema_version",
            "catalog_version",
            "catalog_name",
            "source",
            "models",
        }

        missing = required_fields.difference(registry)

        if missing:
            raise ModelRegistryError(
                "Champs manquants dans le registre : "
                + ", ".join(sorted(missing))
            )

        if registry["schema_version"] != self.SUPPORTED_SCHEMA_VERSION:
            raise ModelRegistryError(
                "Version de schéma non prise en charge : "
                f"{registry['schema_version']}"
            )

        if not isinstance(registry["models"], list):
            raise ModelRegistryError(
                "Le champ 'models' doit être une liste."
            )

        if not isinstance(registry["source"], dict):
            raise ModelRegistryError(
                "Le champ 'source' doit être un objet."
            )

        source_type = registry["source"].get("type")

        if source_type not in {"local", "remote"}:
            raise ModelRegistryError(
                f"Type de source invalide : {source_type!r}"
            )

        identifiers: set[str] = set()

        for model in registry["models"]:
            self._validate_model(model)

            model_id = model["id"]

            if model_id in identifiers:
                raise ModelRegistryError(
                    f"Identifiant de modèle dupliqué : {model_id}"
                )

            identifiers.add(model_id)

    def _validate_model(self, model: Any) -> None:
        if not isinstance(model, dict):
            raise ModelRegistryError(
                "Chaque modèle doit être un objet JSON."
            )

        required_fields = {
            "id",
            "name",
            "description",
            "task",
            "category",
            "framework",
            "files",
            "dependencies",
            "source",
            "license",
            "hardware",
            "tags",
        }

        missing = required_fields.difference(model)

        if missing:
            raise ModelRegistryError(
                f"Champs manquants pour un modèle : {sorted(missing)}"
            )

        model_id = model["id"]

        if not isinstance(model_id, str) or not re.fullmatch(
            r"[a-z0-9][a-z0-9_-]*", model_id
        ):
            raise ModelRegistryError(
                f"Identifiant de modèle invalide : {model_id!r}"
            )

        if not isinstance(model["files"], list) or not model["files"]:
            raise ModelRegistryError(
                f"Le modèle {model_id} doit déclarer au moins un fichier."
            )

        if not isinstance(model["dependencies"], list):
            raise ModelRegistryError(
                f"Dépendances invalides pour {model_id}."
            )

        if not isinstance(model["source"], dict):
            raise ModelRegistryError(
                f"Source invalide pour {model_id}."
            )

        if not isinstance(model["license"], dict):
            raise ModelRegistryError(
                f"Licence invalide pour {model_id}."
            )

        if not isinstance(model["hardware"], dict):
            raise ModelRegistryError(
                f"Informations matérielles invalides pour {model_id}."
            )

        filenames: set[str] = set()

        for file_info in model["files"]:
            if not isinstance(file_info, dict):
                raise ModelRegistryError(
                    f"Entrée de fichier invalide pour {model_id}."
                )

            filename = file_info.get("filename")

            self._validate_filename(filename, model_id)

            if filename in filenames:
                raise ModelRegistryError(
                    f"Fichier déclaré plusieurs fois pour {model_id} : "
                    f"{filename}"
                )

            filenames.add(filename)

            if not isinstance(file_info.get("required"), bool):
                raise ModelRegistryError(
                    f"Champ 'required' invalide pour {filename}."
                )

        source = model["source"]
        checksum = source.get("sha256")

        if checksum is not None and not re.fullmatch(
            r"[a-fA-F0-9]{64}", str(checksum)
        ):
            raise ModelRegistryError(
                f"SHA-256 invalide pour le modèle {model_id}."
            )

    @staticmethod
    def _validate_filename(filename: Any, model_id: str) -> None:
        """Accepte uniquement un nom de fichier simple, sans chemin."""

        if not isinstance(filename, str) or not filename.strip():
            raise ModelRegistryError(
                f"Nom de fichier invalide pour {model_id}."
            )

        if filename in {".", ".."}:
            raise ModelRegistryError(
                f"Nom de fichier interdit pour {model_id}."
            )

        if Path(filename).name != filename:
            raise ModelRegistryError(
                f"Les chemins sont interdits dans le registre : {filename}"
            )

        if "/" in filename or "\\" in filename or "\x00" in filename:
            raise ModelRegistryError(
                f"Nom de fichier dangereux : {filename}"
            )

    def _validate_dependencies(
        self,
        models: dict[str, dict[str, Any]],
    ) -> None:
        """Vérifie les dépendances et détecte les cycles."""

        for model_id, model in models.items():
            for dependency in model["dependencies"]:
                if dependency not in models:
                    raise ModelRegistryError(
                        f"Dépendance inconnue pour {model_id} : {dependency}"
                    )

                if dependency == model_id:
                    raise ModelRegistryError(
                        f"Un modèle ne peut pas dépendre de lui-même : {model_id}"
                    )

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(model_id: str) -> None:
            if model_id in visiting:
                raise ModelRegistryError(
                    f"Cycle de dépendances détecté autour de {model_id}."
                )

            if model_id in visited:
                return

            visiting.add(model_id)

            for dependency in models[model_id]["dependencies"]:
                visit(dependency)

            visiting.remove(model_id)
            visited.add(model_id)

        for model_id in models:
            visit(model_id)

    # --------------------------------------------------------------
    # Accès au registre
    # --------------------------------------------------------------

    def get_registry(self) -> dict[str, Any]:
        """Retourne une copie du catalogue."""

        return json.loads(json.dumps(self._registry))

    def get_catalog_info(self) -> dict[str, Any]:
        return {
            "name": self._registry.get("catalog_name"),
            "version": self._registry.get("catalog_version"),
            "schema_version": self._registry.get("schema_version"),
            "source": dict(self._registry.get("source", {})),
            "model_count": len(self._models),
        }

    def get_model(self, model_id: str) -> Optional[dict[str, Any]]:
        """Retourne une copie de la définition d'un modèle."""

        model = self._models.get(model_id)

        if model is None:
            return None

        return json.loads(json.dumps(model))

    def list_models(
        self,
        category: Optional[str] = None,
        task: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Liste les modèles, avec filtres facultatifs."""

        results = []

        for model in self._models.values():
            if category and model["category"] != category:
                continue

            if task and model["task"] != task:
                continue

            results.append(json.loads(json.dumps(model)))

        return results

    # --------------------------------------------------------------
    # Présence des fichiers sur disque
    # --------------------------------------------------------------

    def get_file_path(self, filename: str) -> Path:
        """Construit un chemin sûr dans le dossier des modèles."""

        self._validate_filename(filename, "unknown")
        return self.models_dir / filename

    def get_model_installation_status(
        self,
        model_id: str,
    ) -> dict[str, Any]:
        """Vérifie la présence des fichiers déclarés pour un modèle."""

        model = self._models.get(model_id)

        if model is None:
            raise ModelRegistryError(
                f"Modèle inconnu : {model_id}"
            )

        files = []
        missing_required = []
        missing_optional = []

        for file_info in model["files"]:
            path = self.get_file_path(file_info["filename"])
            exists = path.is_file()

            entry = {
                "filename": file_info["filename"],
                "path": str(path),
                "exists": exists,
                "required": file_info["required"],
                "size_bytes": path.stat().st_size if exists else 0,
            }

            files.append(entry)

            if not exists:
                if file_info["required"]:
                    missing_required.append(file_info["filename"])
                else:
                    missing_optional.append(file_info["filename"])

        installed = not missing_required

        return {
            "model_id": model_id,
            "installed": installed,
            "complete": installed and not missing_optional,
            "files": files,
            "missing_required": missing_required,
            "missing_optional": missing_optional,
        }

    def list_installation_status(self) -> list[dict[str, Any]]:
        """Retourne l'état réel des fichiers de tous les modèles."""

        return [
            self.get_model_installation_status(model_id)
            for model_id in self._models
        ]

    # --------------------------------------------------------------
    # Dépendances
    # --------------------------------------------------------------

    def get_dependencies(self, model_id: str) -> list[str]:
        """Retourne les dépendances dans leur ordre d'installation."""

        if model_id not in self._models:
            raise ModelRegistryError(
                f"Modèle inconnu : {model_id}"
            )

        ordered: list[str] = []
        visited: set[str] = set()

        def visit(current_id: str) -> None:
            if current_id in visited:
                return

            visited.add(current_id)

            for dependency in self._models[current_id]["dependencies"]:
                visit(dependency)

            if current_id != model_id:
                ordered.append(current_id)

        visit(model_id)
        return ordered

    def check_dependencies_installed(
        self,
        model_id: str,
    ) -> dict[str, Any]:
        """Vérifie les dépendances directes et indirectes."""

        dependencies = self.get_dependencies(model_id)

        results = [
            self.get_model_installation_status(dependency)
            for dependency in dependencies
        ]

        missing = [
            item["model_id"]
            for item in results
            if not item["installed"]
        ]

        return {
            "model_id": model_id,
            "ready": not missing,
            "dependencies": results,
            "missing": missing,
        }
