"""Published Vision Lab model catalogue and verified release downloader.

A public GitHub Release exposes a JSON asset named visionlab-models.json.
The manifest references only other assets attached to that same release.
Every model file is downloaded into a staging directory and SHA-256 checked
before the complete version directory is atomically installed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from fishid.core.model_version_store import ModelVersionStore, ModelVersionError

REPOSITORY = "soirfaneabdallah/Vision-Lab"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
MANIFEST_ASSET = "visionlab-models.json"
_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
_SIMPLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")


class ModelReleaseError(RuntimeError):
    """Invalid or unavailable published model release."""


def _request_json(url: str, timeout: int = 15) -> Any:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {
        "api.github.com", "github.com", "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }:
        raise ModelReleaseError("URL GitHub non autorisée.")
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "VisionLab-ModelManager/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModelReleaseError(f"Lecture de la publication GitHub impossible : {exc}") from exc


def _validate_manifest_model(model: Any, release: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(model, dict):
        raise ModelReleaseError("Une entrée du manifeste doit être un objet.")
    pipeline = str(model.get("pipeline", "")).lower()
    version = str(model.get("version", "")).strip()
    if pipeline not in {"fish", "waste"} or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", version):
        raise ModelReleaseError("Pipeline ou version invalide dans le manifeste.")
    components = model.get("components")
    files = model.get("files")
    if not isinstance(components, dict) or not isinstance(files, list) or not files:
        raise ModelReleaseError(f"Manifeste incomplet pour {pipeline} {version}.")
    required = {"dinov2", "fish"} if pipeline == "fish" else {"waste_direct"}
    if not required.issubset(components):
        raise ModelReleaseError(f"Composants obligatoires absents pour {pipeline}.")
    allowed = {"dinov2", "fish", "anomaly", "yolo"} if pipeline == "fish" else {"waste_direct", "yolo"}
    if not set(components).issubset(allowed):
        raise ModelReleaseError("Le manifeste contient un composant non autorisé.")
    asset_map = {
        str(asset.get("name")): asset
        for asset in release.get("assets", [])
        if isinstance(asset, dict) and asset.get("name")
    }
    normalized_files = []
    filenames = set()
    for entry in files:
        if not isinstance(entry, dict):
            raise ModelReleaseError("Entrée de fichier invalide.")
        filename = entry.get("filename")
        asset_name = entry.get("asset_name")
        checksum = str(entry.get("sha256", "")).lower()
        if not isinstance(filename, str) or not _SIMPLE_NAME_RE.fullmatch(filename):
            raise ModelReleaseError(f"Nom de fichier interdit : {filename!r}")
        if not isinstance(asset_name, str) or not _SIMPLE_NAME_RE.fullmatch(asset_name):
            raise ModelReleaseError(f"Nom d'asset interdit : {asset_name!r}")
        if filename in filenames:
            raise ModelReleaseError(f"Fichier déclaré plusieurs fois : {filename}")
        if not _SHA256_RE.fullmatch(checksum):
            raise ModelReleaseError(f"SHA-256 absent ou invalide pour {filename}.")
        asset = asset_map.get(asset_name)
        if asset is None or not asset.get("browser_download_url"):
            raise ModelReleaseError(f"Asset absent de la Release : {asset_name}")
        size = entry.get("size_bytes", asset.get("size"))
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ModelReleaseError(f"Taille invalide pour {filename}.")
        normalized_files.append({
            "filename": filename,
            "asset_name": asset_name,
            "sha256": checksum,
            "size_bytes": size,
            "url": str(asset["browser_download_url"]),
        })
        filenames.add(filename)
    if not set(components.values()).issubset(filenames):
        raise ModelReleaseError("Un composant référence un fichier absent de la liste files.")
    return {
        "id": str(model.get("id") or f"{pipeline}-{version}"),
        "pipeline": pipeline,
        "version": version,
        "name": str(model.get("name") or f"{pipeline} {version}"),
        "description": str(model.get("description") or ""),
        "requirements": model.get("requirements") if isinstance(model.get("requirements"), dict) else {},
        "components": dict(components),
        "files": normalized_files,
        "release_tag": str(release.get("tag_name") or ""),
        "release_name": str(release.get("name") or release.get("tag_name") or ""),
        "published_at": release.get("published_at"),
        "release_url": release.get("html_url"),
    }


def fetch_published_models(timeout: int = 15) -> dict[str, Any]:
    """Fetch model manifests attached to public Vision Lab GitHub Releases."""
    releases = _request_json(RELEASES_API, timeout=timeout)
    if not isinstance(releases, list):
        raise ModelReleaseError("Réponse inattendue de l'API GitHub Releases.")
    models = []
    release_summaries = []
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        release_summaries.append({
            "tag_name": release.get("tag_name"),
            "name": release.get("name"),
            "published_at": release.get("published_at"),
            "html_url": release.get("html_url"),
        })
        manifest_asset = next(
            (asset for asset in release.get("assets", [])
             if isinstance(asset, dict) and asset.get("name") == MANIFEST_ASSET),
            None,
        )
        if manifest_asset is None:
            continue
        manifest_url = manifest_asset.get("browser_download_url")
        if not isinstance(manifest_url, str):
            continue
        payload = _request_json(manifest_url, timeout=timeout)
        if not isinstance(payload, dict) or payload.get("schema_version") != "1.0":
            raise ModelReleaseError(f"Manifeste invalide dans la Release {release.get('tag_name')}.")
        entries = payload.get("models")
        if not isinstance(entries, list):
            raise ModelReleaseError("Le champ models du manifeste doit être une liste.")
        for item in entries:
            models.append(_validate_manifest_model(item, release))
    return {"repository": REPOSITORY, "releases": release_summaries, "models": models}


def download_model_version(
    model: dict[str, Any],
    models_root: str | Path,
    cancel_event: Any = None,
    progress_callback: Callable[[str, int, int], None] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Download, checksum and atomically install one complete model version."""
    if not isinstance(model, dict):
        raise ModelReleaseError("Définition du modèle invalide.")
    pipeline = str(model.get("pipeline", "")).lower()
    version = str(model.get("version", "")).strip()
    store = ModelVersionStore(models_root)
    target = store.version_dir(pipeline, version)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ModelReleaseError(f"La version {pipeline} {version} existe déjà.")
    files = model.get("files")
    components = model.get("components")
    required = {"dinov2", "fish"} if pipeline == "fish" else {"waste_direct"}
    allowed = {"dinov2", "fish", "anomaly", "yolo"} if pipeline == "fish" else {"waste_direct", "yolo"}
    if not isinstance(files, list) or not files or not isinstance(components, dict):
        raise ModelReleaseError("Aucun fichier ou composant à télécharger.")
    if not required.issubset(components) or not set(components).issubset(allowed):
        raise ModelReleaseError("Les composants obligatoires du pipeline sont absents ou invalides.")
    declared_names = set()
    for entry in files:
        if not isinstance(entry, dict):
            raise ModelReleaseError("Entrée de fichier de modèle invalide.")
        filename = entry.get("filename")
        if not isinstance(filename, str) or not _SIMPLE_NAME_RE.fullmatch(filename) or filename in declared_names:
            raise ModelReleaseError(f"Nom de fichier invalide ou dupliqué : {filename!r}")
        declared_names.add(filename)
        if not _SHA256_RE.fullmatch(str(entry.get("sha256", ""))):
            raise ModelReleaseError(f"SHA-256 invalide pour {filename}.")
        if isinstance(entry.get("size_bytes"), bool) or not isinstance(entry.get("size_bytes"), int) or entry["size_bytes"] < 0:
            raise ModelReleaseError(f"Taille invalide pour {filename}.")
    if not set(components.values()).issubset(declared_names):
        raise ModelReleaseError("Un composant référence un fichier absent.")
    staging = Path(tempfile.mkdtemp(prefix=f".{pipeline}-{version}-", dir=target.parent))
    try:
        for entry in files:
            if cancel_event is not None and cancel_event.is_set():
                raise ModelReleaseError("Téléchargement annulé.")
            filename = entry["filename"]
            url = entry["url"]
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.hostname not in {
                "github.com", "objects.githubusercontent.com",
                "release-assets.githubusercontent.com",
            }:
                raise ModelReleaseError("URL d'asset non autorisée.")
            request = urllib.request.Request(url, headers={"User-Agent": "VisionLab-ModelManager/1.0"})
            destination = staging / filename
            digest = hashlib.sha256()
            received = 0
            expected = int(entry["size_bytes"])
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response, destination.open("wb") as output:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise ModelReleaseError("Téléchargement annulé.")
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
                        digest.update(chunk)
                        received += len(chunk)
                        if progress_callback:
                            progress_callback(filename, received, expected)
            except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
                raise ModelReleaseError(f"Téléchargement de {filename} impossible : {exc}") from exc
            if received != expected:
                raise ModelReleaseError(f"Taille incorrecte pour {filename} : {received} au lieu de {expected} octets.")
            if digest.hexdigest().lower() != str(entry["sha256"]).lower():
                raise ModelReleaseError(f"SHA-256 incorrect pour {filename}.")
        manifest = {
            "schema_version": "1.0",
            "pipeline": pipeline,
            "version": version,
            "name": model.get("name", f"{pipeline} {version}"),
            "description": model.get("description", ""),
            "requirements": model.get("requirements", {}),
            "components": model.get("components", {}),
            "files": [entry["filename"] for entry in files],
        }
        (staging / ModelVersionStore.MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        # Validate every required artifact before committing the directory.
        for filename in manifest["components"].values():
            if not (staging / filename).is_file():
                raise ModelReleaseError(f"Composant requis absent après téléchargement : {filename}")
        if target.exists():
            raise ModelReleaseError("La version a été installée entre-temps.")
        os.replace(staging, target)
        try:
            store.read_manifest(pipeline, version)
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise
        return {"success": True, "pipeline": pipeline, "version": version, "directory": str(target)}
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
