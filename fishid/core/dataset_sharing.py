"""Privacy-aware selection and preparation of Vision Lab dataset packages."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath


def list_shareable_files(archive_path: str) -> list[dict]:
    """Return safe, user-visible file entries from a validated dataset archive."""
    from fishid.core.dataset_builder import inspect_dataset_archive

    manifest = inspect_dataset_archive(archive_path)
    with zipfile.ZipFile(archive_path, "r") as package:
        entries = []
        for info in package.infolist():
            if info.is_dir() or info.filename == "manifest.json":
                continue
            name = info.filename
            if name.startswith("images/"):
                category = "images"
            elif name.startswith("labels/") or name == "data.yaml":
                category = "annotations"
            elif name == "annotations.json":
                category = "annotations"
            elif name == "README.md":
                category = "documentation"
            else:
                category = "other"
            entries.append({
                "path": name,
                "size": info.file_size,
                "category": category,
                "selected_by_default": category in {"images", "labels", "annotations", "documentation"},
            })
    return entries


def create_selected_share_archive(
    source_archive: str,
    destination_archive: str,
    selected_paths: list[str],
    include_model_predictions: bool = False,
    include_research_metadata: bool = True,
) -> dict:
    """Create a new archive containing only explicitly selected files.

    The source archive is never modified. Excluded members are not copied.
    Manifest checksums are recalculated for the resulting package.
    """
    from fishid.core.dataset_builder import inspect_dataset_archive

    selected = {str(item) for item in selected_paths}
    if not selected:
        raise ValueError("Sélection vide : choisissez au moins un fichier à partager.")
    source = Path(source_archive)
    target = Path(destination_archive)
    target.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(source, "r") as package:
        original = inspect_dataset_archive(str(source))
        available = {
            info.filename for info in package.infolist()
            if not info.is_dir() and info.filename != "manifest.json"
        }
        unknown = selected - available
        if unknown:
            raise ValueError("La sélection contient des fichiers absents du paquet source.")
        if not include_research_metadata:
            original["research_metadata"] = {}
            original["project"] = ""
        if not selected:
            raise ValueError("Aucun fichier ne reste après application des options de confidentialité.")

        payloads = {name: package.read(name) for name in sorted(selected)}
        # Les annotations humaines sont le minimum scientifique nécessaire pour
        # interpréter un jeu partagé ; elles sont conservées même si l'utilisateur
        # sélectionne uniquement les images. Les prédictions brutes restent optionnelles.
        if "annotations.json" in available and "annotations.json" not in payloads:
            payloads["annotations.json"] = package.read("annotations.json")
        if "annotations.json" not in payloads:
            raise ValueError("Le paquet source ne contient pas d'annotations humaines.")
        if not include_model_predictions:
            if "README.md" in payloads:
                readme = payloads["README.md"].decode("utf-8")
                readme = readme.replace(
                    "- Original model outputs are retained in annotations.json for provenance.\\n",
                    "- Raw model predictions were excluded from this shared package by the researcher.\\n",
                )
                payloads["README.md"] = readme.encode("utf-8")
            if "annotations.json" in payloads:
                try:
                    annotation_rows = json.loads(payloads["annotations.json"].decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError("Le fichier d'annotations est illisible.") from exc
                if not isinstance(annotation_rows, list):
                    raise ValueError("Le format des annotations est invalide.")
                for row in annotation_rows:
                    if isinstance(row, dict):
                        row.pop("model_prediction", None)
                payloads["annotations.json"] = json.dumps(
                    annotation_rows, ensure_ascii=False, indent=2
                ).encode("utf-8")
        hashes = {
            name: hashlib.sha256(content).hexdigest()
            for name, content in payloads.items()
        }
        original["files_sha256"] = hashes
        original["share_selection"] = {
            "selected_file_count": len(payloads),
            "model_predictions_included": bool(include_model_predictions and "annotations.json" in payloads),
            "research_metadata_included": bool(include_research_metadata),
        }
        if not include_model_predictions:
            original["model_predictions_preserved"] = False

    temporary_manifest = json.dumps(original, ensure_ascii=False, indent=2).encode("utf-8")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for name, content in payloads.items():
            safe = PurePosixPath(name)
            if safe.is_absolute() or ".." in safe.parts or "\\" in name:
                raise ValueError("Chemin dangereux détecté dans la sélection.")
            output.writestr(name, content)
        output.writestr("manifest.json", temporary_manifest)

    verified = inspect_dataset_archive(str(target))
    verified["share_archive"] = str(target)
    verified["shared_files"] = sorted(payloads)
    return verified
