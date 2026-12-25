"""Read-only inventory of the public Vision Lab GitHub Releases.

Only release metadata and attached asset metadata are returned. This module
never downloads files and never treats an asset as an installable model unless
it is actually attached to a public release.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


REPOSITORY = "soirfaneabdallah/Vision-Lab"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=20"


def fetch_vision_lab_releases(timeout: int = 12) -> dict[str, Any]:
    """Fetch up to twenty public releases and their actual attached assets."""
    request = urllib.request.Request(
        RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "VisionLab-ModelCenter/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=max(2, int(timeout))) as response:
            if response.status != 200:
                raise RuntimeError(f"GitHub a répondu avec le statut HTTP {response.status}.")
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub HTTP {exc.code} : {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Connexion à GitHub impossible : {exc.reason}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Réponse GitHub invalide ou illisible.") from exc

    if not isinstance(payload, list):
        raise RuntimeError("Format inattendu : l'API GitHub n'a pas renvoyé une liste de Releases.")

    releases = []
    for release in payload:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        assets = []
        for asset in release.get("assets", []):
            if not isinstance(asset, dict):
                continue
            assets.append({
                "name": str(asset.get("name") or ""),
                "size": int(asset.get("size") or 0),
                "download_count": int(asset.get("download_count") or 0),
                "content_type": str(asset.get("content_type") or ""),
                "browser_download_url": str(asset.get("browser_download_url") or ""),
                "created_at": asset.get("created_at"),
                "updated_at": asset.get("updated_at"),
            })
        releases.append({
            "tag_name": str(release.get("tag_name") or ""),
            "name": str(release.get("name") or ""),
            "published_at": release.get("published_at"),
            "html_url": str(release.get("html_url") or ""),
            "assets": assets,
        })

    return {"repository": REPOSITORY, "releases": releases}
