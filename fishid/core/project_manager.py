"""Gestion de projets de recherche Vision Lab (manifeste versionné et archives sûres)."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import unicodedata
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


SCHEMA_VERSION = 1
PROJECT_MANIFEST = "project.json"
PROJECT_DIRECTORIES = ("datasets", "sessions", "history", "annotations", "models", "exports", "logs")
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
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            raise ValueError("Le nom du projet est absent ou invalide.")
        resources = data.setdefault("resources", {})
        if not isinstance(resources, dict):
            raise ValueError("La structure des ressources du projet est invalide.")
        for category, entries in resources.items():
            if not isinstance(category, str) or not isinstance(entries, list):
                raise ValueError("Une catégorie de ressources du projet est invalide.")
            if any(not isinstance(entry, dict) for entry in entries):
                raise ValueError(f"Les ressources de la catégorie {category!r} sont invalides.")
        metadata = data.setdefault("research_metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError("Les métadonnées scientifiques du projet sont invalides.")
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
        self, project_id: str, category: str, resource_path: str, label: str = "",
        verified: bool = False,
    ) -> dict[str, Any]:
        if category not in {"datasets", "sessions", "models", "sources"}:
            raise ValueError("Catégorie de ressource inconnue.")
        value = str(resource_path or "").strip()
        if not value:
            raise ValueError("Le chemin de la ressource est obligatoire.")
        project = self.open_project(project_id)
        resources = dict(project.get("resources") or {})
        entries = list(resources.get(category) or [])
        entry = {
            "path": value,
            "label": str(label or "").strip(),
            "registered_at": _utc_now(),
        }
        if verified:
            entry["verified"] = True
        existing = next(
            (item for item in entries if isinstance(item, dict) and item.get("path") == value),
            None,
        )
        if existing is None:
            entries.append(entry)
        else:
            existing["label"] = entry["label"] or existing.get("label", "")
            if verified:
                existing["verified"] = True
        resources[category] = entries
        return self.update_project(project_id, resources=resources)


    def inspect_resources(self, project_id: str) -> dict[str, Any]:
        """Vérifie les chemins externes référencés sans modifier le projet."""
        project = self.open_project(project_id)
        results = []
        for category in ("datasets", "sessions", "models", "sources"):
            entries = (project.get("resources") or {}).get(category, [])
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                raw_path = str(entry.get("path") or "").strip()
                if not raw_path:
                    status, resolved = "invalid", ""
                elif category == "sessions":
                    # Les anciennes références restent consultables mais ne sont
                    # pas déclarées vérifiables. Les nouvelles sont marquées verified.
                    history_path = Path(project["path"]) / "history" / "session_history.json"
                    resolved = str(history_path)
                    if not history_path.is_file():
                        status = "missing" if entry.get("verified") else "reference"
                    else:
                        try:
                            history_data = json.loads(history_path.read_text(encoding="utf-8"))
                            if not isinstance(history_data, list):
                                status = "invalid"
                            elif any(
                                isinstance(item, dict)
                                and str(item.get("source_session_id") or "") == raw_path
                                for item in history_data
                            ):
                                status = "available"
                            else:
                                status = "missing" if entry.get("verified") else "reference"
                        except (OSError, json.JSONDecodeError):
                            status = "invalid"
                elif "://" in raw_path:
                    status, resolved = "reference", raw_path
                else:
                    expanded = os.path.expandvars(os.path.expanduser(raw_path))
                    candidate = Path(expanded)
                    if not candidate.is_absolute():
                        candidate = Path(project["path"]) / candidate
                    resolved = str(candidate.resolve())
                    status = "available" if candidate.exists() else "missing"
                results.append({
                    "category": category,
                    "label": str(entry.get("label") or raw_path or "Ressource sans nom"),
                    "path": raw_path,
                    "resolved_path": resolved,
                    "status": status,
                })
        return {
            "project_id": str(project_id),
            "project_name": project.get("name", ""),
            "resources": results,
            "checked_count": len(results),
            "missing_count": sum(item["status"] == "missing" for item in results),
            "invalid_count": sum(item["status"] == "invalid" for item in results),
        }

    def archive_project(self, project_id: str) -> str:
        project_path = self._project_path(project_id)
        if not project_path.is_dir():
            raise FileNotFoundError(f"Projet introuvable : {project_id}")
        manifest = self._read_manifest(project_path)
        # Les microsecondes empêchent un archivage rapproché d'écraser
        # silencieusement une sauvegarde précédente du même projet.
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        archive_name = f"{manifest['slug']}_{stamp}_{str(project_id)[:8]}_{uuid.uuid4().hex}.zip"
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

    def restore_project_archive(self, archive_path: str | os.PathLike) -> dict[str, Any]:
        """Restaure une archive de projet après validation stricte de son contenu.

        L'extraction se fait dans un dossier temporaire du même volume, puis le
        projet est déplacé atomiquement vers son identifiant définitif.
        Les chemins absolus, traversées de répertoires, liens symboliques,
        doublons et archives démesurées sont refusés.
        """
        source = Path(archive_path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(f"Archive introuvable : {source}")

        max_members = 100_000
        max_uncompressed_size = 20 * 1024 * 1024 * 1024
        temporary_dir = None
        try:
            with zipfile.ZipFile(source, "r") as archive:
                members = archive.infolist()
                if not members or len(members) > max_members:
                    raise ValueError("Archive vide ou contenant trop d'éléments.")
                total_size = sum(max(0, item.file_size) for item in members)
                if total_size > max_uncompressed_size:
                    raise ValueError("L'archive dépasse la taille maximale autorisée (20 Gio).")

                seen = set()
                manifest_member = None
                validated = []
                allowed_roots = {PROJECT_MANIFEST, *PROJECT_DIRECTORIES}
                for info in members:
                    raw_name = str(info.filename)
                    if info.flag_bits & 0x1:
                        raise ValueError("Les archives chiffrées ne sont pas prises en charge.")
                    if not raw_name or "\\" in raw_name:
                        raise ValueError("L'archive contient un chemin invalide.")
                    member = PurePosixPath(raw_name)
                    if member.is_absolute() or ".." in member.parts or not member.parts:
                        raise ValueError("L'archive contient un chemin dangereux.")
                    if member.parts[0] not in allowed_roots:
                        raise ValueError(f"Élément non autorisé dans l'archive : {raw_name}")
                    if member.parts[0] == PROJECT_MANIFEST and len(member.parts) != 1:
                        raise ValueError("Le manifeste doit être placé à la racine de l'archive.")
                    normalized = member.as_posix().rstrip("/")
                    if normalized in seen:
                        raise ValueError(f"Élément dupliqué dans l'archive : {normalized}")
                    seen.add(normalized)

                    mode = (info.external_attr >> 16) & 0xFFFF
                    if stat.S_ISLNK(mode):
                        raise ValueError("Les liens symboliques sont interdits dans une archive de projet.")
                    file_type = stat.S_IFMT(mode)
                    if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                        raise ValueError("L'archive contient un type de fichier non pris en charge.")
                    if info.is_dir():
                        continue
                    if normalized == PROJECT_MANIFEST:
                        manifest_member = info
                    validated.append((info, member))

                if manifest_member is None:
                    raise ValueError("Le manifeste project.json est absent de l'archive.")
                if manifest_member.file_size > 5 * 1024 * 1024:
                    raise ValueError("Le manifeste du projet dépasse la taille maximale autorisée (5 Mio).")
                try:
                    manifest = json.loads(archive.read(manifest_member).decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError("Le manifeste du projet est illisible.") from exc
                if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
                    raise ValueError("Version de manifeste non prise en charge.")
                try:
                    project_id = str(uuid.UUID(str(manifest.get("project_id", ""))))
                except (ValueError, AttributeError) as exc:
                    raise ValueError("Identifiant de projet invalide dans le manifeste.") from exc
                if project_id != str(manifest.get("project_id", "")):
                    raise ValueError("L'identifiant du projet n'est pas canonique.")
                if not str(manifest.get("name") or "").strip():
                    raise ValueError("Le nom du projet est absent du manifeste.")

                destination = self._project_path(project_id)
                if destination.exists():
                    raise FileExistsError(
                        "Ce projet existe déjà. Renommez ou déplacez le projet existant avant la restauration."
                    )

                temporary_dir = Path(tempfile.mkdtemp(prefix=".restore_", dir=str(self.projects_dir)))
                for info, member in validated:
                    target = temporary_dir.joinpath(*member.parts)
                    resolved = target.resolve()
                    if temporary_dir.resolve() not in resolved.parents:
                        raise ValueError("Un chemin de l'archive sort du dossier de restauration.")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info, "r") as source_stream, target.open("xb") as target_stream:
                        shutil.copyfileobj(source_stream, target_stream)

                for directory in PROJECT_DIRECTORIES:
                    (temporary_dir / directory).mkdir(parents=True, exist_ok=True)

                os.replace(temporary_dir, destination)
                temporary_dir = None
                try:
                    restored = self._read_manifest(destination)
                except Exception:
                    shutil.rmtree(destination, ignore_errors=True)
                    raise
                return {**restored, "path": str(destination)}
        except zipfile.BadZipFile as exc:
            raise ValueError("Le fichier sélectionné n'est pas une archive ZIP valide.") from exc
        finally:
            if temporary_dir is not None:
                shutil.rmtree(temporary_dir, ignore_errors=True)
