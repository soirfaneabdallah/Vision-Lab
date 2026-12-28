"""Create and validate portable, provenance-aware human-labelled datasets."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import tempfile
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from PIL import Image


ACCEPTED_STATUSES = frozenset({"correct", "class_error", "box_error", "both_error", "missed_detection"})
PACKAGE_FORMAT = "vision-lab-dataset"
PACKAGE_VERSION = 1


def _safe_name(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip())
    value = value.strip("._-")
    return value[:80] or "visionlab_dataset"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _records(review_data):
    if isinstance(review_data, (str, os.PathLike)):
        with open(review_data, "r", encoding="utf-8") as stream:
            review_data = json.load(stream)
    if isinstance(review_data, dict):
        values = list(review_data.values())
    elif isinstance(review_data, list):
        values = review_data
    else:
        raise ValueError("Le fichier d'annotations doit contenir un objet ou une liste JSON.")
    return [item for item in values if isinstance(item, dict)]


def _normalise_records(review_data):
    valid, excluded = [], 0
    for item in _records(review_data):
        human = item.get("human_annotation") or {}
        status = str(human.get("status", "uncertain"))
        if status not in ACCEPTED_STATUSES:
            excluded += 1
            continue
        image_path = str(item.get("source_image_path", "") or "")
        class_name = str(human.get("class_name", "") or "").strip()
        bbox = human.get("bbox") or []
        if not image_path or not os.path.isfile(image_path) or not class_name or len(bbox) != 4:
            excluded += 1
            continue
        try:
            coords = [float(value) for value in bbox]
        except (TypeError, ValueError):
            excluded += 1
            continue
        if not all(value == value and abs(value) != float("inf") for value in coords):
            excluded += 1
            continue
        valid.append({**item, "_image_path": image_path, "_class_name": class_name, "_bbox": coords})
    return valid, excluded


def build_dataset_archive(
    review_data,
    archive_path: str,
    dataset_name: str = "Vision Lab dataset",
    task: str = "detection",
    validation_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
    license_name: str = "UNSPECIFIED",
    project: str = "",
    research_metadata: dict | None = None,
) -> dict:
    """Build a reproducible classification or YOLO detection dataset ZIP.

    Splits are performed by source frame, preventing crops/boxes from one frame
    leaking across train/validation/test partitions.
    """
    task = str(task).lower().strip()
    if task not in {"classification", "detection", "detection_coco"}:
        raise ValueError("La tâche doit être 'classification', 'detection' ou 'detection_coco'.")
    validation_ratio, test_ratio = float(validation_ratio), float(test_ratio)
    if validation_ratio < 0 or test_ratio < 0 or validation_ratio + test_ratio >= 1:
        raise ValueError("Les proportions validation/test doivent être positives et leur somme inférieure à 1.")

    records, excluded = _normalise_records(review_data)
    if not records:
        raise ValueError("Aucune annotation humaine exploitable. Vérifiez les prédictions et leurs images sources.")

    grouped = defaultdict(list)
    for record in records:
        grouped[record["_image_path"]].append(record)
    source_images = sorted(grouped)
    rng = random.Random(int(seed))
    rng.shuffle(source_images)
    n = len(source_images)
    n_test = int(round(n * test_ratio))
    n_val = int(round(n * validation_ratio))
    if n >= 3:
        n_test = max(1, n_test) if test_ratio > 0 else 0
        n_val = max(1, n_val) if validation_ratio > 0 else 0
        while n_test + n_val >= n:
            if n_test >= n_val and n_test:
                n_test -= 1
            elif n_val:
                n_val -= 1
            else:
                break
    splits = {
        "test": set(source_images[:n_test]),
        "validation": set(source_images[n_test:n_test + n_val]),
        "train": set(source_images[n_test + n_val:]),
    }
    if not splits["train"]:
        raise ValueError("Le découpage ne laisse aucune image dans l'entraînement.")

    classes = sorted({record["_class_name"] for record in records})
    class_to_id = {name: index for index, name in enumerate(classes)}
    dataset_name_safe = _safe_name(dataset_name)
    archive = Path(archive_path)
    archive.parent.mkdir(parents=True, exist_ok=True)
    annotation_export = []

    with tempfile.TemporaryDirectory(prefix="visionlab_dataset_") as temporary:
        root = Path(temporary) / dataset_name_safe
        root.mkdir()
        image_counts = {split: 0 for split in ("train", "validation", "test")}
        annotation_counts = {split: 0 for split in ("train", "validation", "test")}

        if task == "detection":
            for split, members in splits.items():
                (root / "images" / split).mkdir(parents=True, exist_ok=True)
                (root / "labels" / split).mkdir(parents=True, exist_ok=True)
                for image_index, image_path in enumerate(sorted(members)):
                    group = grouped[image_path]
                    with Image.open(image_path) as source:
                        width, height = source.size
                    stem = hashlib.sha256(
                        (image_path + "|" + str(group[0].get("frame_idx", ""))).encode("utf-8")
                    ).hexdigest()[:16]
                    image_name = f"{stem}{Path(image_path).suffix.lower() or '.jpg'}"
                    target_image = root / "images" / split / image_name
                    shutil.copy2(image_path, target_image)
                    label_lines = []
                    for record in group:
                        x1, y1, x2, y2 = record["_bbox"]
                        x1, x2 = max(0.0, min(width, x1)), max(0.0, min(width, x2))
                        y1, y2 = max(0.0, min(height, y1)), max(0.0, min(height, y2))
                        if x2 <= x1 or y2 <= y1:
                            excluded += 1
                            continue
                        xc, yc = ((x1 + x2) / 2 / width, (y1 + y2) / 2 / height)
                        bw, bh = ((x2 - x1) / width, (y2 - y1) / height)
                        label_lines.append(
                            f"{class_to_id[record['_class_name']]} {xc:.8f} {yc:.8f} {bw:.8f} {bh:.8f}"
                        )
                        annotation_counts[split] += 1
                        annotation_export.append({
                            "prediction_id": record.get("prediction_id"),
                            "frame_idx": record.get("frame_idx"),
                            "class_name": record["_class_name"],
                            "bbox_xyxy": [x1, y1, x2, y2],
                            "source_image": image_name,
                            "split": split,
                            "model_prediction": record.get("model_prediction", {}),
                            "reviewed_at": record.get("reviewed_at", ""),
                        })
                    label_path = root / "labels" / split / f"{stem}.txt"
                    label_path.write_text("\n".join(label_lines) + ("\n" if label_lines else ""), encoding="utf-8")
                    image_counts[split] += 1
            names = "\n".join(f"  {index}: {name}" for name, index in class_to_id.items())
            yaml = (
                f"path: .\ntrain: images/train\nval: images/validation\n"
                f"test: images/test\nnc: {len(classes)}\nnames:\n{names}\n"
            )
            (root / "data.yaml").write_text(yaml, encoding="utf-8")
        elif task == "detection_coco":
            annotation_id = 1
            category_rows = [
                {"id": class_to_id[name] + 1, "name": name, "supercategory": "object"}
                for name in classes
            ]
            for split, members in splits.items():
                (root / "images" / split).mkdir(parents=True, exist_ok=True)
                coco = {
                    "info": {
                        "description": dataset_name,
                        "version": str(PACKAGE_VERSION),
                        "year": datetime.now(timezone.utc).year,
                        "date_created": datetime.now(timezone.utc).isoformat(),
                    },
                    "licenses": [],
                    "images": [],
                    "annotations": [],
                    "categories": category_rows,
                }
                for image_index, image_path in enumerate(sorted(members), start=1):
                    group = grouped[image_path]
                    with Image.open(image_path) as source:
                        width, height = source.size
                    stem = hashlib.sha256(
                        (image_path + "|" + str(group[0].get("frame_idx", ""))).encode("utf-8")
                    ).hexdigest()[:16]
                    image_name = f"{stem}{Path(image_path).suffix.lower() or '.jpg'}"
                    target_image = root / "images" / split / image_name
                    shutil.copy2(image_path, target_image)
                    coco["images"].append({
                        "id": image_index,
                        "file_name": f"images/{split}/{image_name}",
                        "width": width,
                        "height": height,
                    })
                    for record in group:
                        x1, y1, x2, y2 = record["_bbox"]
                        x1, x2 = max(0.0, min(width, x1)), max(0.0, min(width, x2))
                        y1, y2 = max(0.0, min(height, y1)), max(0.0, min(height, y2))
                        if x2 <= x1 or y2 <= y1:
                            excluded += 1
                            continue
                        box_width, box_height = x2 - x1, y2 - y1
                        category_id = class_to_id[record["_class_name"]] + 1
                        coco["annotations"].append({
                            "id": annotation_id,
                            "image_id": image_index,
                            "category_id": category_id,
                            "bbox": [round(x1, 3), round(y1, 3), round(box_width, 3), round(box_height, 3)],
                            "area": round(box_width * box_height, 3),
                            "iscrowd": 0,
                        })
                        annotation_export.append({
                            "prediction_id": record.get("prediction_id"),
                            "frame_idx": record.get("frame_idx"),
                            "class_name": record["_class_name"],
                            "bbox_xyxy": [x1, y1, x2, y2],
                            "source_image": image_name,
                            "split": split,
                            "model_prediction": record.get("model_prediction", {}),
                            "reviewed_at": record.get("reviewed_at", ""),
                        })
                        annotation_id += 1
                        annotation_counts[split] += 1
                    image_counts[split] += 1
                annotation_dir = root / "annotations"
                annotation_dir.mkdir(parents=True, exist_ok=True)
                (annotation_dir / f"instances_{split}.json").write_text(
                    json.dumps(coco, ensure_ascii=False, indent=2), encoding="utf-8"
                )
        else:
            for split, members in splits.items():
                for image_path in sorted(members):
                    group = grouped[image_path]
                    for record_index, record in enumerate(group):
                        with Image.open(image_path) as source:
                            image = source.convert("RGB")
                            width, height = image.size
                            x1, y1, x2, y2 = record["_bbox"]
                            x1, x2 = max(0, min(width, int(round(x1)))), max(0, min(width, int(round(x2))))
                            y1, y2 = max(0, min(height, int(round(y1)))), max(0, min(height, int(round(y2))))
                            if x2 <= x1 or y2 <= y1:
                                excluded += 1
                                continue
                            crop = image.crop((x1, y1, x2, y2))
                            class_dir = root / "images" / split / _safe_name(record["_class_name"])
                            class_dir.mkdir(parents=True, exist_ok=True)
                            prediction_id = _safe_name(record.get("prediction_id") or f"{Path(image_path).stem}_{record_index}")
                            target = class_dir / f"{prediction_id}.jpg"
                            crop.save(target, quality=95)
                        image_counts[split] += 1
                        annotation_counts[split] += 1
                        annotation_export.append({
                            "prediction_id": record.get("prediction_id"),
                            "class_name": record["_class_name"],
                            "source_image": Path(image_path).name,
                            "crop_xyxy": [x1, y1, x2, y2],
                            "split": split,
                            "model_prediction": record.get("model_prediction", {}),
                            "reviewed_at": record.get("reviewed_at", ""),
                        })

        (root / "annotations.json").write_text(
            json.dumps(annotation_export, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        file_hashes = {
            path.relative_to(root).as_posix(): _sha256(path)
            for path in sorted(root.rglob("*")) if path.is_file()
        }
        manifest = {
            "format": PACKAGE_FORMAT,
            "format_version": PACKAGE_VERSION,
            "dataset_name": dataset_name,
            "task": task,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "project": str(project or ""),
            "research_metadata": {
                str(key): str(value)
                for key, value in (research_metadata or {}).items()
                if value is not None and str(value).strip()
            },
            "license": str(license_name or "UNSPECIFIED"),
            "classes": classes,
            "class_to_id": class_to_id,
            "split_strategy": "grouped_by_source_frame",
            "split_ratios": {
                "train": round(len(splits["train"]) / n, 4),
                "validation": round(len(splits["validation"]) / n, 4),
                "test": round(len(splits["test"]) / n, 4),
            },
            "source_frame_count": n,
            "image_counts": image_counts,
            "annotation_counts": annotation_counts,
            "excluded_records": excluded,
            "model_predictions_preserved": True,
            "files_sha256": file_hashes,
        }
        (root / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        readme = (
            f"# {dataset_name}\n\n"
            f"- Task: {task}\n- Classes: {', '.join(classes)}\n"
            f"- Project: {project or 'Not specified'}\n- License: {license_name}\n"
            f"- Research metadata: {json.dumps(manifest['research_metadata'], ensure_ascii=False)}\n"
            "- Human-validated annotations only; uncertain/unreviewed items are excluded.\n"
            "- Splits are grouped by source frame to reduce train/validation/test leakage.\n"
            "- Original model outputs are retained in annotations.json for provenance.\n"
            "- Review all annotations and license terms before redistribution or model training.\n"
        )
        (root / "README.md").write_text(readme, encoding="utf-8")

        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
            for file_path in sorted(root.rglob("*")):
                if file_path.is_file():
                    package.write(file_path, file_path.relative_to(root).as_posix())

    return manifest


def inspect_dataset_archive(archive_path: str) -> dict:
    """Validate archive paths, format and SHA-256 checksums without extracting."""
    with zipfile.ZipFile(archive_path, "r") as package:
        names = package.namelist()
        for name in names:
            member = PurePosixPath(name)
            if member.is_absolute() or ".." in member.parts or "\\" in name:
                raise ValueError("Le paquet contient un chemin de fichier dangereux.")
        if "manifest.json" not in names:
            raise ValueError("Le paquet ne contient pas de manifeste Vision Lab.")
        manifest = json.loads(package.read("manifest.json").decode("utf-8"))
        if manifest.get("format") != PACKAGE_FORMAT or manifest.get("format_version") != PACKAGE_VERSION:
            raise ValueError("Format de paquet Vision Lab non pris en charge.")
        hashes = manifest.get("files_sha256")
        share_without_annotations = bool(manifest.get("share_selection")) and "annotations.json" not in names
        if not isinstance(hashes, dict) or not hashes or (
            "annotations.json" not in names and not share_without_annotations
        ):
            raise ValueError("Le manifeste ou les annotations du paquet sont incomplets.")
        if manifest.get("task") not in {"classification", "detection", "detection_coco"}:
            raise ValueError("Type de dataset non reconnu dans le manifeste.")
        for relative, expected in hashes.items():
            if relative not in names:
                raise ValueError(f"Fichier manquant dans le paquet : {relative}")
            digest = hashlib.sha256(package.read(relative)).hexdigest()
            if digest != expected:
                raise ValueError(f"Somme de contrôle incorrecte : {relative}")
        return manifest


def extract_dataset_archive(archive_path: str, destination: str) -> dict:
    """Extract a previously validated dataset archive into a new destination."""
    manifest = inspect_dataset_archive(archive_path)
    target = Path(destination).resolve()
    if target.exists() and any(target.iterdir()):
        raise ValueError("Le dossier de destination doit être vide.")
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as package:
        for name in package.namelist():
            relative = PurePosixPath(name)
            output = (target / Path(*relative.parts)).resolve()
            if target not in output.parents and output != target:
                raise ValueError("Chemin d'extraction hors du dossier autorisé.")
            if name.endswith("/"):
                output.mkdir(parents=True, exist_ok=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(package.read(name))
    return manifest
