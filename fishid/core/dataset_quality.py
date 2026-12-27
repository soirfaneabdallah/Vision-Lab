"""Contrôles qualité des annotations avant la construction d'un dataset."""
from __future__ import annotations

import hashlib
import math
import os
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

from fishid.core.dataset_builder import ACCEPTED_STATUSES, _records


def inspect_annotation_dataset(review_data, hash_images: bool = True) -> dict:
    """Inspecte images, classes, boîtes, recadrages et doublons sans modifier les sources."""
    records = _records(review_data)
    issues = []
    statuses = Counter()
    classes = Counter()
    source_paths = set()
    image_cache = {}
    duplicate_annotations = set()
    seen_annotations = {}
    seen_hashes = {}
    eligible = 0
    excluded = 0
    missing_images = 0
    invalid_boxes = 0
    missing_crops = 0
    duplicate_images = 0

    def add_issue(severity, code, annotation_id, message):
        issues.append({
            "severity": severity,
            "code": code,
            "annotation_id": str(annotation_id or ""),
            "message": message,
        })

    for item in records:
        annotation_id = item.get("annotation_id") or item.get("prediction_id") or ""
        human = item.get("human_annotation") or {}
        if not isinstance(human, dict):
            human = {}
        status = str(human.get("status") or "uncertain")
        statuses[status] += 1
        label = str(human.get("class_name") or "").strip()
        image_path = str(item.get("source_image_path") or "").strip()
        if image_path:
            source_paths.add(image_path)

        if status not in ACCEPTED_STATUSES:
            excluded += 1
            if status not in {"false_positive", "deleted", "uncertain"}:
                add_issue("warning", "unknown_status", annotation_id,
                          f"Statut non reconnu : {status}.")
            continue

        if not label:
            excluded += 1
            add_issue("error", "missing_class", annotation_id, "Classe humaine absente.")
            continue
        classes[label] += 1

        if not image_path or not os.path.isfile(image_path):
            missing_images += 1
            excluded += 1
            add_issue("error", "missing_image", annotation_id,
                      f"Image source introuvable : {image_path or 'chemin vide'}.")
            continue

        if image_path not in image_cache:
            try:
                with Image.open(image_path) as image:
                    width, height = image.size
                    image.verify()
                digest = None
                if hash_images:
                    hasher = hashlib.sha256()
                    with open(image_path, "rb") as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            hasher.update(chunk)
                    digest = hasher.hexdigest()
                image_cache[image_path] = (width, height, digest, None)
            except (OSError, ValueError) as exc:
                image_cache[image_path] = (0, 0, None, str(exc))
        width, height, digest, image_error = image_cache[image_path]
        if image_error or width <= 0 or height <= 0:
            missing_images += 1
            excluded += 1
            add_issue("error", "unreadable_image", annotation_id,
                      f"Image source illisible : {image_error or image_path}.")
            continue

        if digest:
            previous = seen_hashes.get(digest)
            if previous and previous != image_path:
                duplicate_images += 1
                add_issue("warning", "duplicate_image", annotation_id,
                          f"Image identique à une autre source : {Path(previous).name}.")
            else:
                seen_hashes[digest] = image_path

        bbox = human.get("bbox") or item.get("bbox") or []
        try:
            coordinates = [float(value) for value in bbox]
            valid_numeric = len(coordinates) == 4 and all(math.isfinite(value) for value in coordinates)
        except (TypeError, ValueError):
            valid_numeric = False
            coordinates = []
        if not valid_numeric:
            invalid_boxes += 1
            excluded += 1
            add_issue("error", "invalid_box", annotation_id,
                      "Boîte absente, non numérique ou contenant une valeur non finie.")
            continue
        x1, y1, x2, y2 = coordinates
        if x2 <= x1 or y2 <= y1 or x1 < 0 or y1 < 0 or x2 > width or y2 > height:
            invalid_boxes += 1
            excluded += 1
            add_issue("error", "box_out_of_bounds", annotation_id,
                      f"Boîte XYXY invalide pour une image de {width}×{height} pixels : {coordinates}.")
            continue

        crop_path = str(item.get("class_crop_path") or "")
        if not crop_path or not os.path.isfile(crop_path):
            missing_crops += 1
            add_issue("warning", "missing_crop", annotation_id,
                      "Recadrage de classe absent ; il sera régénéré lors d'une nouvelle sauvegarde.")

        duplicate_key = (image_path, tuple(round(value, 2) for value in coordinates), label)
        if duplicate_key in seen_annotations:
            duplicate_annotations.add(duplicate_key)
            add_issue("warning", "duplicate_annotation", annotation_id,
                      f"Annotation identique à {seen_annotations[duplicate_key]} sur la même image.")
        else:
            seen_annotations[duplicate_key] = str(annotation_id or "sans identifiant")
        eligible += 1

    return {
        "summary": {
            "total_annotations": len(records),
            "eligible_annotations": eligible,
            "excluded_annotations": excluded,
            "source_images": len(source_paths),
            "classes": len(classes),
            "class_counts": dict(sorted(classes.items())),
            "status_counts": dict(sorted(statuses.items())),
            "missing_images": missing_images,
            "invalid_boxes": invalid_boxes,
            "missing_crops": missing_crops,
            "duplicate_images": duplicate_images,
            "duplicate_annotations": len(duplicate_annotations),
            "issue_count": len(issues),
        },
        "issues": issues,
        "is_valid": not any(issue["severity"] == "error" for issue in issues),
    }
