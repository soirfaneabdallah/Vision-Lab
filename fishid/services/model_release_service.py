"""Published Vision Lab model catalogue and verified release downloader.

Every model asset must belong to the same public GitHub Release. Downloads
are size-limited, HTTPS-host-checked, SHA-256 verified and committed atomically.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from fishid.core.model_version_store import ModelVersionStore

REPOSITORY = "soirfaneabdallah/Vision-Lab"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
MANIFEST_ASSET = "visionlab-models.json"
_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
_SIMPLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_API_HOSTS = {
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
_ASSET_HOSTS = {
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_RELEASE_FILE_BYTES = 20 * 1024 * 1024 * 1024
MAX_MODEL_TOTAL_BYTES = 64 * 1024 * 1024 * 1024

_ALLOWED_COMPONENTS = {
    "fish": {"dinov2", "fish", "fish_labels", "anomaly"},
    "waste": {"waste_direct"},
}
_REQUIRED_COMPONENTS = {
    "fish": {"dinov2", "fish", "fish_labels"},
    "waste": {"waste_direct"},
}


class ModelReleaseError(RuntimeError):
    """Invalid or unavailable model release."""


def _validate_github_url(url: str, allowed_hosts: set[str], context: str) -> None:
    try:
        parsed = urlparse(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname in allowed_hosts
            and parsed.username is None
            and parsed.password is None
            and parsed.port in (None, 443)
        )
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise ModelReleaseError(f"URL GitHub non autorisée ({context}).")


def _request_json(url: str, timeout: int = 15) -> Any:
    """Read a bounded JSON response from GitHub's API or release asset hosts."""
    _validate_github_url(url, _API_HOSTS, "JSON")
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
            _validate_github_url(response.geturl(), _API_HOSTS, "redirection JSON")
            payload = response.read(MAX_MANIFEST_BYTES + 1)
        if len(payload) > MAX_MANIFEST_BYTES:
            raise ModelReleaseError("Réponse JSON GitHub trop volumineuse.")
        return json.loads(payload.decode("utf-8"))
    except ModelReleaseError:
        raise
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        raise ModelReleaseError(
            f"Lecture de la publication GitHub impossible : {exc}"
        ) from exc


def _validate_requirements(requirements: Any) -> dict[str, Any]:
    if requirements is None:
        return {}
    if not isinstance(requirements, dict):
        raise ModelReleaseError("Les exigences matérielles doivent être un objet.")
    normalized: dict[str, Any] = {}
    for key in ("ram_gb", "disk_gb", "vram_gb"):
        value = requirements.get(key)
        if value is None:
            continue
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or value < 0
        ):
            raise ModelReleaseError(f"Exigence matérielle invalide : {key}.")
        normalized[key] = float(value)
    gpu = requirements.get("gpu", False)
    if not isinstance(gpu, bool):
        raise ModelReleaseError("L'exigence 'gpu' doit être booléenne.")
    normalized["gpu"] = gpu
    return normalized


def _validate_components(pipeline: str, components: Any) -> dict[str, str]:
    if not isinstance(components, dict):
        raise ModelReleaseError("Les composants doivent être déclarés dans un objet.")
    required = _REQUIRED_COMPONENTS[pipeline]
    allowed = _ALLOWED_COMPONENTS[pipeline]
    if not required.issubset(components):
        raise ModelReleaseError(
            f"Composants obligatoires absents pour {pipeline} : "
            + ", ".join(sorted(required.difference(components)))
        )
    if not set(components).issubset(allowed):
        raise ModelReleaseError(
            "Le manifeste contient un composant qui n'est pas pris en charge "
            "par cette version de Vision Lab."
        )
    normalized = {}
    for key, filename in components.items():
        if (
            not isinstance(key, str)
            or not isinstance(filename, str)
            or not _SIMPLE_NAME_RE.fullmatch(filename)
        ):
            raise ModelReleaseError(f"Composant ou fichier invalide : {key!r}.")
        normalized[key] = filename
    return normalized


def _validate_manifest_model(model: Any, release: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(model, dict):
        raise ModelReleaseError("Une entrée du manifeste doit être un objet.")
    pipeline = str(model.get("pipeline", "")).lower()
    version = str(model.get("version", "")).strip()
    if pipeline not in _ALLOWED_COMPONENTS or not _VERSION_RE.fullmatch(version):
        raise ModelReleaseError("Pipeline ou version invalide dans le manifeste.")

    components = _validate_components(pipeline, model.get("components"))
    files = model.get("files")
    if not isinstance(files, list) or not files:
        raise ModelReleaseError(f"Manifeste incomplet pour {pipeline} {version}.")

    assets = release.get("assets", [])
    if not isinstance(assets, list):
        raise ModelReleaseError("La liste des assets GitHub est invalide.")
    asset_map = {
        str(asset.get("name")): asset
        for asset in assets
        if isinstance(asset, dict) and asset.get("name")
    }

    normalized_files = []
    filenames: set[str] = set()
    asset_names: set[str] = set()
    total_size = 0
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
        if filename in filenames or asset_name in asset_names:
            raise ModelReleaseError(
                f"Fichier ou asset déclaré plusieurs fois : {filename}"
            )
        if not _SHA256_RE.fullmatch(checksum):
            raise ModelReleaseError(f"SHA-256 absent ou invalide pour {filename}.")

        asset = asset_map.get(asset_name)
        if asset is None or not isinstance(asset.get("browser_download_url"), str):
            raise ModelReleaseError(f"Asset absent de la Release : {asset_name}")
        _validate_github_url(
            asset["browser_download_url"], _ASSET_HOSTS, "asset GitHub"
        )

        size = entry.get("size_bytes", asset.get("size"))
        asset_size = asset.get("size")
        if (
            isinstance(size, bool)
            or not isinstance(size, int)
            or size <= 0
            or size > MAX_RELEASE_FILE_BYTES
        ):
            raise ModelReleaseError(f"Taille invalide ou excessive pour {filename}.")
        if (
            isinstance(asset_size, bool)
            or not isinstance(asset_size, int)
            or asset_size != size
        ):
            raise ModelReleaseError(
                f"La taille déclarée ne correspond pas à l'asset GitHub : {filename}."
            )
        total_size += size
        if total_size > MAX_MODEL_TOTAL_BYTES:
            raise ModelReleaseError("Le modèle dépasse la limite totale de téléchargement autorisée.")

        normalized_files.append({
            "filename": filename,
            "asset_name": asset_name,
            "sha256": checksum,
            "size_bytes": size,
            "url": str(asset["browser_download_url"]),
        })
        filenames.add(filename)
        asset_names.add(asset_name)

    if not set(components.values()).issubset(filenames):
        raise ModelReleaseError(
            "Un composant référence un fichier absent de la liste files."
        )

    return {
        "id": str(model.get("id") or f"{pipeline}-{version}")[:128],
        "pipeline": pipeline,
        "version": version,
        "name": str(model.get("name") or f"{pipeline} {version}")[:200],
        "description": str(model.get("description") or "")[:2000],
        "requirements": _validate_requirements(model.get("requirements", {})),
        "components": components,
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
        release_assets = release.get("assets", [])
        if not isinstance(release_assets, list):
            continue
        manifest_asset = next(
            (
                asset for asset in release_assets
                if isinstance(asset, dict)
                and asset.get("name") == MANIFEST_ASSET
            ),
            None,
        )
        if manifest_asset is None:
            continue
        manifest_url = manifest_asset.get("browser_download_url")
        if not isinstance(manifest_url, str):
            raise ModelReleaseError(
                f"URL du manifeste absente dans la Release {release.get('tag_name')}."
            )
        payload = _request_json(manifest_url, timeout=timeout)
        if not isinstance(payload, dict) or payload.get("schema_version") != "1.0":
            raise ModelReleaseError(
                f"Manifeste invalide dans la Release {release.get('tag_name')}."
            )
        entries = payload.get("models")
        if not isinstance(entries, list):
            raise ModelReleaseError("Le champ models du manifeste doit être une liste.")
        for item in entries:
            models.append(_validate_manifest_model(item, release))
    return {
        "repository": REPOSITORY,
        "releases": release_summaries,
        "models": models,
    }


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
    if pipeline not in _ALLOWED_COMPONENTS or not _VERSION_RE.fullmatch(version):
        raise ModelReleaseError("Pipeline ou version invalide.")
    components = _validate_components(pipeline, model.get("components"))
    files = model.get("files")
    if not isinstance(files, list) or not files:
        raise ModelReleaseError("Aucun fichier à télécharger.")

    declared_names: set[str] = set()
    normalized_files = []
    total_size = 0
    for entry in files:
        if not isinstance(entry, dict):
            raise ModelReleaseError("Entrée de fichier de modèle invalide.")
        filename = entry.get("filename")
        if (
            not isinstance(filename, str)
            or not _SIMPLE_NAME_RE.fullmatch(filename)
            or filename in declared_names
        ):
            raise ModelReleaseError(
                f"Nom de fichier invalide ou dupliqué : {filename!r}"
            )
        checksum = str(entry.get("sha256", "")).lower()
        if not _SHA256_RE.fullmatch(checksum):
            raise ModelReleaseError(f"SHA-256 invalide pour {filename}.")
        expected = entry.get("size_bytes")
        if (
            isinstance(expected, bool)
            or not isinstance(expected, int)
            or expected <= 0
            or expected > MAX_RELEASE_FILE_BYTES
        ):
            raise ModelReleaseError(f"Taille invalide ou excessive pour {filename}.")
        url = entry.get("url")
        if not isinstance(url, str):
            raise ModelReleaseError(f"URL absente pour {filename}.")
        _validate_github_url(url, _ASSET_HOSTS, "téléchargement")
        total_size += expected
        if total_size > MAX_MODEL_TOTAL_BYTES:
            raise ModelReleaseError("Le modèle dépasse la limite totale de téléchargement autorisée.")
        normalized_files.append({
            "filename": filename,
            "sha256": checksum,
            "size_bytes": expected,
            "url": url,
        })
        declared_names.add(filename)

    if not set(components.values()).issubset(declared_names):
        raise ModelReleaseError("Un composant référence un fichier absent.")

    store = ModelVersionStore(models_root)
    target = store.version_dir(pipeline, version)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ModelReleaseError(f"La version {pipeline} {version} existe déjà.")

    staging = Path(
        tempfile.mkdtemp(prefix=f".{pipeline}-{version}-", dir=target.parent)
    )
    try:
        for entry in normalized_files:
            if cancel_event is not None and cancel_event.is_set():
                raise ModelReleaseError("Téléchargement annulé.")

            filename = entry["filename"]
            url = entry["url"]
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "VisionLab-ModelManager/1.0"},
            )
            destination = staging / filename
            digest = hashlib.sha256()
            received = 0
            expected = entry["size_bytes"]
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    _validate_github_url(
                        response.geturl(), _ASSET_HOSTS, "redirection de l'asset"
                    )
                    with destination.open("wb") as output:
                        while True:
                            if cancel_event is not None and cancel_event.is_set():
                                raise ModelReleaseError("Téléchargement annulé.")
                            chunk = response.read(1024 * 1024)
                            if not chunk:
                                break
                            received += len(chunk)
                            if received > expected:
                                raise ModelReleaseError(
                                    f"L'asset {filename} dépasse la taille annoncée."
                                )
                            output.write(chunk)
                            digest.update(chunk)
                            if progress_callback:
                                progress_callback(filename, received, expected)
            except ModelReleaseError:
                raise
            except (
                urllib.error.URLError,
                urllib.error.HTTPError,
                OSError,
            ) as exc:
                raise ModelReleaseError(
                    f"Téléchargement de {filename} impossible : {exc}"
                ) from exc

            if received != expected:
                raise ModelReleaseError(
                    f"Taille incorrecte pour {filename} : "
                    f"{received} au lieu de {expected} octets."
                )
            if digest.hexdigest().lower() != entry["sha256"]:
                raise ModelReleaseError(f"SHA-256 incorrect pour {filename}.")

        manifest = {
            "schema_version": "1.0",
            "pipeline": pipeline,
            "version": version,
            "name": model.get("name", f"{pipeline} {version}"),
            "description": model.get("description", ""),
            "requirements": model.get("requirements", {}),
            "components": components,
            "files": [entry["filename"] for entry in normalized_files],
        }
        (staging / ModelVersionStore.MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        # Validate all declared files and the version-specific component map.
        for filename in manifest["files"]:
            if not (staging / filename).is_file():
                raise ModelReleaseError(
                    f"Fichier absent après téléchargement : {filename}"
                )
        if target.exists():
            raise ModelReleaseError("La version a été installée entre-temps.")

        os.replace(staging, target)
        try:
            store.read_manifest(pipeline, version)
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise

        return {
            "success": True,
            "pipeline": pipeline,
            "version": version,
            "directory": str(target),
        }
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
