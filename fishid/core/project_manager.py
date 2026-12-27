"""Gestion de projets de recherche Vision Lab (manifeste versionné et archives sûres)."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unicodedata
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
PROJECT_MANIFEST = "project.json"
PROJECT_DIRECTORIES = ("datasets", "sessions", "history", "annotations", "models", "exports")
_ALLOWED_FIELDS = {"name", "description", "research_metadata", "resources"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value))
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return slug[:64] or "projet"


class ProjectManager:
    """Crée et gère des espaces de travail isolés sans déplacer les données existantes.

    Chaque projet possède un manifeste JSON atomique et des répertoires dédiés.
    Les ressources existantes peuvent être référencées sans être copiées.
    """

    def __init__(self, base_dir: str | os.PathLike):
        self.base_dir = Path(base_dir).expanduser().resolve()
        self.projects_dir = self.base_dir / "projects"
        self.archives_dir = self.projects_dir / "archives"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.archives_dir.mkdir(parents=True, exist_ok=True)

    def _project_path(self, project_id: str) -> Path:
        identifier = str(project_id or "").strip()
        try:
            parsed = uuid.UUID(identifier)
        except (ValueError, AttributeError) as exc:
            raise ValueError("Identifiant de projet invalide.") from exc
        path = (self.projects_dir / str(parsed)).resolve()
        if path.parent != self.projects_dir.resolve():
            raise ValueError("Chemin de projet non autorisé.")
        return path

    @staticmethod
    def _read_manifest(project_path: Path) -> dict[str, Any]:
        manifest_path = project_path / PROJECT_MANIFEST
        try:
            with manifest_path.open("r", encoding="utf-8") as stream:
                data = json.load(stream)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Manifeste de projet illisible : {manifest_path}") from exc
        if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Version ou structure du manifeste non prise en charge.")
        if str(data.get("project_id", "")) != project_path.name:
            raise ValueError("L'identifiant du manifeste ne correspond pas au dossier.")
        return data

    @staticmethod
    def _write_manifest(project_path: Path, manifest: dict[str, Any]) -> None:
        fd, temporary = tempfile.mkstemp(
            prefix=".project_", suffix=".tmp", dir=str(project_path)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(manifest, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, project_path / PROJECT_MANIFEST)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)

    def create_project(
        self,
        name: str,
        description: str = "",
        research_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        project_name = str(name or "").strip()
        if not project_name:
            raise ValueError("Le nom du projet est obligatoire.")
        if len(project_name) > 160:
            raise ValueError("Le nom du projet ne peut pas dépasser 160 caractères.")
        if not isinstance(research_metadata, (dict, type(None))):
            raise TypeError("Les métadonnées de recherche doivent être un dictionnaire.")

        project_id = str(uuid.uuid4())
        project_path = self._project_path(project_id)
        project_path.mkdir(parents=False, exist_ok=False)
        try:
            for directory in PROJECT_DIRECTORIES:
                (project_path / directory).mkdir()
            now = _utc_now()
            manifest = {
                "schema_version": SCHEMA_VERSION,
                "project_id": project_id,
                "name": project_name,
                "slug": _safe_slug(project_name),
                "description": str(description or "").strip(),
                "created_at": now,
                "updated_at": now,
                "research_metadata": dict(research_metadata or {}),
                "resources": {"datasets": [], "sessions": [], "models": [], "sources": []},
            }
            self._write_manifest(project_path, manifest)
            return {**manifest, "path": str(project_path)}
        except Exception:
            shutil.rmtree(project_path, ignore_errors=True)
            raise

    def list_projects(self) -> list[dict[str, Any]]:
        projects = []
        for child in self.projects_dir.iterdir():
            if not child.is_dir() or child == self.archives_dir:
                continue
            try:
                manifest = self._read_manifest(child)
            except ValueError:
                continue
            projects.append({**manifest, "path": str(child)})
        return sorted(projects, key=lambda item: item.get("updated_at", ""), reverse=True)

    def open_project(self, project_id: str) -> dict[str, Any]:
        project_path = self._project_path(project_id)
        if not project_path.is_dir():
            raise FileNotFoundError(f"Projet introuvable : {project_id}")
        manifest = self._read_manifest(project_path)
        return {**manifest, "path": str(project_path)}

    def update_project(self, project_id: str, **changes) -> dict[str, Any]:
        unknown = set(changes) - _ALLOWED_FIELDS
        if unknown:
            raise ValueError(f"Champs de projet non modifiables : {', '.join(sorted(unknown))}")
        project_path = self._project_path(project_id)
        if not project_path.is_dir():
            raise FileNotFoundError(f"Projet introuvable : {project_id}")
        manifest = self._read_manifest(project_path)
        if "name" in changes:
            name = str(changes["name"] or "").strip()
            if not name or len(name) > 160:
                raise ValueError("Le nom du projet doit contenir entre 1 et 160 caractères.")
            manifest["name"] = name
            manifest["slug"] = _safe_slug(name)
        if "description" in changes:
            manifest["description"] = str(changes["description"] or "").strip()
        if "research_metadata" in changes:
            if not isinstance(changes["research_metadata"], dict):
                raise TypeError("Les métadonnées de recherche doivent être un dictionnaire.")
            manifest["research_metadata"] = dict(changes["research_metadata"])
        if "resources" in changes:
            if not isinstance(changes["resources"], dict):
                raise TypeError("Les ressources du projet doivent être un dictionnaire.")
            manifest["resources"] = dict(changes["resources"])
        manifest["updated_at"] = _utc_now()
        self._write_manifest(project_path, manifest)
        return {**manifest, "path": str(project_path)}

    def rename_project(self, project_id: str, new_name: str) -> dict[str, Any]:
        return self.update_project(project_id, name=new_name)

    def register_resource(
        self, project_id: str, category: str, resource_path: str, label: str = ""
    ) -> dict[str, Any]:
        if category not in {"datasets", "sessions", "models", "sources"}:
            raise ValueError("Catégorie de ressource inconnue.")
        value = str(resource_path or "").strip()
        if not value:
            raise ValueError("Le chemin de la ressource est obligatoire.")
        project = self.open_project(project_id)
        resources = dict(project.get("resources") or {})
        entries = list(resources.get(category) or [])
        entry = {"path": value, "label": str(label or "").strip(), "registered_at": _utc_now()}
        if not any(item.get("path") == value for item in entries if isinstance(item, dict)):
            entries.append(entry)
        resources[category] = entries
        return self.update_project(project_id, resources=resources)

    def archive_project(self, project_id: str) -> str:
        project_path = self._project_path(project_id)
        if not project_path.is_dir():
            raise FileNotFoundError(f"Projet introuvable : {project_id}")
        manifest = self._read_manifest(project_path)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_name = f"{manifest['slug']}_{stamp}_{str(project_id)[:8]}.zip"
        archive_path = self.archives_dir / archive_name
        temporary = archive_path.with_suffix(".zip.tmp")
        try:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(project_path.rglob("*")):
                    if path.is_symlink() or not path.is_file():
                        continue
                    archive.write(path, path.relative_to(project_path).as_posix())
            os.replace(temporary, archive_path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return str(archive_path)
