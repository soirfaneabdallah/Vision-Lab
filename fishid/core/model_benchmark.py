"""Évaluation reproductible de classifieurs sur la partition test d'un dataset Vision Lab."""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import cv2
import numpy as np
import pandas as pd

from fishid.core.dataset_builder import _safe_name


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}



def _box_iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def _ap101(tp, fp, ground_truth_count):
    if ground_truth_count <= 0:
        return 0.0
    tp_sum = np.cumsum(np.asarray(tp, dtype=float))
    fp_sum = np.cumsum(np.asarray(fp, dtype=float))
    recall = tp_sum / ground_truth_count
    precision = tp_sum / np.maximum(tp_sum + fp_sum, 1e-12)
    return float(np.mean([
        np.max(precision[recall >= threshold]) if np.any(recall >= threshold) else 0.0
        for threshold in np.linspace(0.0, 1.0, 101)
    ]))


def evaluate_detection_dataset(dataset_dir, predictor, progress_callback=None, cancel_check=None, iou_threshold=0.5):
    """Calcule AP50 par classe sur un paquet de détection Vision Lab au format COCO."""
    root = Path(dataset_dir).expanduser().resolve()
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Le manifeste Vision Lab est absent.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "vision-lab-dataset" or manifest.get("task") != "detection_coco":
        raise ValueError("Le benchmark de détection exige un dataset Vision Lab au format COCO.")
    hashes = manifest.get("files_sha256")
    if not isinstance(hashes, dict) or not hashes:
        raise ValueError("Le manifeste ne contient pas de sommes de contrôle.")
    for relative, expected in hashes.items():
        member = PurePosixPath(str(relative))
        if member.is_absolute() or ".." in member.parts or "\\" in str(relative):
            raise ValueError("Le manifeste contient un chemin dangereux.")
        path = (root / Path(*member.parts)).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError(f"Fichier manquant dans le dataset : {relative}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != str(expected):
            raise ValueError(f"Somme de contrôle incorrecte : {relative}")
    hashed_paths = {PurePosixPath(str(path)).as_posix() for path in hashes}
    coco_relative = "annotations/instances_test.json"
    if coco_relative not in hashed_paths:
        raise ValueError("Le manifeste ne protège pas les annotations COCO de la partition test.")
    coco_path = root / "annotations" / "instances_test.json"
    if not coco_path.is_file():
        raise ValueError("Les annotations COCO de la partition test sont absentes.")
    coco = json.loads(coco_path.read_text(encoding="utf-8"))
    categories = {int(item["id"]): str(item["name"]) for item in coco.get("categories", [])}
    images = list(coco.get("images", []))
    if not categories or not images:
        raise ValueError("La partition COCO ne contient aucune image ou catégorie.")
    ground_truth = {int(item["id"]): [] for item in images}
    for item in coco.get("annotations", []):
        image_id, category_id = int(item["image_id"]), int(item["category_id"])
        if image_id not in ground_truth or category_id not in categories:
            continue
        x, y, width, height = [float(value) for value in item["bbox"]]
        ground_truth[image_id].append({"class_name": categories[category_id], "bbox": [x, y, x + width, y + height]})
    total_gt = sum(len(items) for items in ground_truth.values())
    if total_gt == 0:
        raise ValueError("La partition test ne contient aucune boîte de référence.")

    predictions_by_class = {name: [] for name in categories.values()}
    predictions_saved, evaluation_rows, skipped, latencies = [], [], [], []
    for index, image_info in enumerate(images, start=1):
        if callable(cancel_check) and cancel_check():
            raise InterruptedError("Benchmark annulé par l'utilisateur.")
        relative = PurePosixPath(str(image_info["file_name"]))
        if relative.is_absolute() or ".." in relative.parts or "\\" in str(image_info["file_name"]):
            raise ValueError("Chemin d'image COCO dangereux.")
        if relative.as_posix() not in hashed_paths:
            raise ValueError(
                f"Le manifeste ne protège pas l'image de test COCO : {relative.as_posix()}"
            )
        image_path = (root / Path(*relative.parts)).resolve()
        if root not in image_path.parents or not image_path.is_file():
            skipped.append({"image": str(relative), "error": "Image absente"})
            if callable(progress_callback): progress_callback(index, len(images))
            continue
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None or image.size == 0:
            skipped.append({"image": str(relative), "error": "Image illisible"})
            if callable(progress_callback): progress_callback(index, len(images))
            continue
        started = time.perf_counter()
        try:
            raw_predictions = predictor(image) or []
        except Exception as exc:
            raw_predictions = []
            skipped.append({"image": str(relative), "error": str(exc)})
        latency = max(0.0, (time.perf_counter() - started) * 1000.0)
        latencies.append(latency)
        image_id = int(image_info["id"])
        for detection in raw_predictions:
            if isinstance(detection, dict):
                class_name = str(detection.get("class_name") or "")
                class_id = detection.get("class_id")
                bbox = detection.get("bbox") or []
                confidence = detection.get("confidence", 0.0)
            else:
                class_name = str(getattr(detection, "class_name", "") or "")
                class_id = getattr(detection, "class_id", None)
                bbox = getattr(detection, "bbox", [])
                confidence = getattr(detection, "confidence", 0.0)
            if not class_name and class_id is not None:
                try:
                    # Les détecteurs YOLO exposent des identifiants de classes
                    # indexés à partir de zéro ; COCO utilise des IDs à partir de 1.
                    numeric_class_id = int(class_id)
                except (TypeError, ValueError, OverflowError):
                    numeric_class_id = None
                if numeric_class_id is not None:
                    class_name = categories.get(numeric_class_id + 1, categories.get(numeric_class_id, ""))
            try:
                box = [float(value) for value in bbox]
                score = float(confidence)
            except (TypeError, ValueError):
                continue
            if len(box) != 4 or not all(math.isfinite(value) for value in box + [score]):
                continue
            if box[2] <= box[0] or box[3] <= box[1] or not class_name:
                continue
            saved = {"image_id": image_id, "image": relative.as_posix(), "class_name": class_name,
                     "bbox": box, "confidence": score, "latency_ms": latency}
            predictions_saved.append(saved)
            if class_name in predictions_by_class:
                predictions_by_class[class_name].append(saved)
        if callable(progress_callback): progress_callback(index, len(images))

    class_rows = []
    for class_name in sorted(categories.values()):
        class_gt = {image_id: [box for box in boxes if box["class_name"] == class_name]
                    for image_id, boxes in ground_truth.items()}
        total_class_gt = sum(len(boxes) for boxes in class_gt.values())
        matched = {image_id: set() for image_id in ground_truth}
        ordered = sorted(predictions_by_class[class_name], key=lambda item: item["confidence"], reverse=True)
        tp_flags, fp_flags = [], []
        tp = fp = 0
        for prediction in ordered:
            candidates = [(idx, box) for idx, box in enumerate(class_gt[prediction["image_id"]])
                          if idx not in matched[prediction["image_id"]]]
            best = max(candidates, key=lambda pair: _box_iou(prediction["bbox"], pair[1]["bbox"]), default=None)
            if best is not None and _box_iou(prediction["bbox"], best[1]["bbox"]) >= float(iou_threshold):
                matched[prediction["image_id"]].add(best[0])
                tp += 1
                tp_flags.append(1); fp_flags.append(0)
                evaluation_rows.append({"y_true": class_name, "y_pred": class_name})
            else:
                fp += 1
                tp_flags.append(0); fp_flags.append(1)
                evaluation_rows.append({"y_true": "__background__", "y_pred": class_name})
        fn = max(0, total_class_gt - tp)
        for image_id, boxes in class_gt.items():
            for idx, _box in enumerate(boxes):
                if idx not in matched[image_id]:
                    evaluation_rows.append({"y_true": class_name, "y_pred": "__missed__"})
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / total_class_gt if total_class_gt else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        class_rows.append({"class_name": class_name, "support": total_class_gt,
                           "precision": precision, "recall": recall, "f1_score": f1,
                           "ap50": _ap101(tp_flags, fp_flags, total_class_gt)})

    evaluated = [row for row in class_rows if row["support"] > 0]
    if not evaluated:
        raise ValueError("Aucune classe ne possède de boîte de référence dans la partition test.")
    total_support = sum(row["support"] for row in evaluated)
    summary = {
        "n_samples": total_gt,
        "map50": float(np.mean([row["ap50"] for row in evaluated])),
        "macro_ap50": float(np.mean([row["ap50"] for row in evaluated])),
        "macro_precision": float(np.mean([row["precision"] for row in evaluated])),
        "macro_recall": float(np.mean([row["recall"] for row in evaluated])),
        "macro_f1_score": float(np.mean([row["f1_score"] for row in evaluated])),
        "weighted_precision": sum(row["precision"] * row["support"] for row in evaluated) / total_support,
        "weighted_recall": sum(row["recall"] * row["support"] for row in evaluated) / total_support,
        "weighted_f1_score": sum(row["f1_score"] * row["support"] for row in evaluated) / total_support,
    }
    evaluation = pd.DataFrame(evaluation_rows, columns=["y_true", "y_pred"])
    labels = sorted(set(evaluation.y_true) | set(evaluation.y_pred))
    matrix = pd.crosstab(pd.Categorical(evaluation.y_true, categories=labels),
                         pd.Categorical(evaluation.y_pred, categories=labels), dropna=False)
    matrix.index.name, matrix.columns.name = "Référence", "Prédiction"
    average_latency = float(np.mean(latencies)) if latencies else 0.0
    dataset_id = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    analysis = SimpleNamespace(evaluation_summary=summary, classification_metrics=pd.DataFrame(class_rows),
                               confusion_matrix=matrix, df_evaluation=evaluation, df_detections=pd.DataFrame())
    return {
        "analysis": analysis,
        "dataset": {"id": dataset_id, "name": str(manifest.get("dataset_name") or root.name),
                    "path": str(root), "split": "test", "manifest_sha256": dataset_id,
                    "sample_count": len(images), "class_names": sorted(categories.values()), "task": "detection_coco"},
        "latency": {"average_ms": average_latency,
                    "median_ms": float(np.median(latencies)) if latencies else 0.0,
                    "p95_ms": float(np.percentile(latencies, 95)) if latencies else 0.0,
                    "throughput_fps": 1000.0 / average_latency if average_latency > 0 else 0.0},
        "skipped_images": skipped,
        "predictions": predictions_saved,
    }


def evaluate_visionlab_dataset(dataset_dir, predictor, **kwargs):
    """Sélectionne le benchmark selon la tâche du manifeste Vision Lab."""
    root = Path(dataset_dir).expanduser().resolve()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    task = manifest.get("task")
    if task == "classification":
        return evaluate_classification_dataset(root, predictor, **kwargs)
    if task == "detection_coco":
        return evaluate_detection_dataset(root, predictor, **kwargs)
    raise ValueError("Le Model Lab prend en charge la classification et la détection COCO. Exportez un dataset COCO pour évaluer un détecteur.")

def evaluate_classification_dataset(
    dataset_dir: str | Path,
    predictor,
    split: str = "test",
    progress_callback=None,
    cancel_check=None,
):
    """Évalue un prédicteur image sur un dataset exporté par Vision Lab.

    Seule la partition test est acceptée par défaut. Les dossiers de classes
    constituent les références, et le prédicteur doit retourner au minimum
    un dictionnaire contenant class_name.
    """
    root = Path(dataset_dir).expanduser().resolve()
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Le dossier sélectionné ne contient pas de manifeste Vision Lab.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Manifeste de dataset illisible : {exc}") from exc
    if manifest.get("format") != "vision-lab-dataset":
        raise ValueError("Le manifeste n'est pas un paquet Vision Lab.")
    if manifest.get("task") != "classification":
        raise ValueError("Le benchmark de classification exige un dataset de classification.")
    hashes = manifest.get("files_sha256")
    if not isinstance(hashes, dict) or not hashes:
        raise ValueError("Le manifeste ne contient pas de sommes de contrôle pour vérifier le dataset.")
    for relative, expected in hashes.items():
        member = PurePosixPath(str(relative))
        if member.is_absolute() or ".." in member.parts or "\\" in str(relative):
            raise ValueError("Le manifeste contient un chemin de fichier dangereux.")
        file_path = (root / Path(*member.parts)).resolve()
        if root not in file_path.parents or not file_path.is_file():
            raise ValueError(f"Fichier manquant ou chemin invalide dans le dataset : {relative}")
        digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
        if digest != str(expected):
            raise ValueError(f"Somme de contrôle incorrecte pour le fichier : {relative}")
    if split != "test":
        raise ValueError("Le benchmark reproductible utilise exclusivement la partition test.")
    split_dir = root / "images" / split
    if not split_dir.is_dir():
        raise ValueError("La partition test est absente du dataset.")
    samples = []
    class_mapping = {
        _safe_name(name): str(name)
        for name in manifest.get("classes", [])
    }
    for class_dir in sorted(path for path in split_dir.iterdir() if path.is_dir()):
        true_label = class_mapping.get(class_dir.name, class_dir.name)
        for image_path in sorted(path for path in class_dir.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES):
            samples.append((true_label, image_path))
    if not samples:
        raise ValueError("Aucune image exploitable n'a été trouvée dans la partition test.")
    hashed_paths = {PurePosixPath(str(path)).as_posix() for path in hashes}
    unhashed_samples = [
        image_path.relative_to(root).as_posix()
        for _label, image_path in samples
        if image_path.relative_to(root).as_posix() not in hashed_paths
    ]
    if unhashed_samples:
        raise ValueError(
            "Le manifeste ne protège pas toutes les images de test : "
            + ", ".join(unhashed_samples[:5])
        )

    y_true, y_pred, confidences, latencies = [], [], [], []
    errors = []
    sample_records = []
    total = len(samples)
    for index, (truth, image_path) in enumerate(samples, start=1):
        if callable(cancel_check) and cancel_check():
            raise InterruptedError("Benchmark annulé par l'utilisateur.")
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None or image.size == 0:
            errors.append({"image": str(image_path), "error": "Image illisible"})
            if callable(progress_callback):
                progress_callback(index, total)
            continue
        started = time.perf_counter()
        try:
            result = predictor(image)
        except Exception as exc:
            result = None
            errors.append({"image": str(image_path), "error": str(exc)})
        latency = max(0.0, (time.perf_counter() - started) * 1000.0)
        latencies.append(latency)
        predicted = str(result.get("class_name") or "__abstain__") if isinstance(result, dict) else "__abstain__"
        confidence = None
        if isinstance(result, dict) and result.get("confidence") is not None:
            try:
                value = float(result["confidence"])
                confidence = value if math.isfinite(value) else None
            except (TypeError, ValueError):
                confidence = None
        y_true.append(str(truth))
        y_pred.append(predicted)
        confidences.append(confidence)
        sample_records.append({
            "image": image_path.relative_to(root).as_posix(),
            "y_true": str(truth), "y_pred": predicted,
            "confidence": confidence, "latency_ms": latency,
        })
        if callable(progress_callback):
            progress_callback(index, total)

    if not y_true:
        raise ValueError("Aucune prédiction n'a pu être évaluée sur la partition test.")

    labels = sorted(set(y_true) | set(y_pred))
    rows = []
    for label in labels:
        tp = sum(1 for truth, pred in zip(y_true, y_pred) if truth == label and pred == label)
        fp = sum(1 for truth, pred in zip(y_true, y_pred) if truth != label and pred == label)
        fn = sum(1 for truth, pred in zip(y_true, y_pred) if truth == label and pred != label)
        support = tp + fn
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        rows.append({"class_name": label, "support": support,
                     "precision": precision, "recall": recall, "f1_score": f1})
    per_class = pd.DataFrame(rows)
    support_values = per_class["support"].to_numpy(dtype=float)
    total_support = float(support_values.sum())
    accuracy = sum(1 for truth, pred in zip(y_true, y_pred) if truth == pred) / len(y_true)
    summary = {"n_samples": len(y_true), "accuracy": accuracy}
    for metric in ("precision", "recall", "f1_score"):
        values = per_class[metric].to_numpy(dtype=float)
        summary[f"macro_{metric}"] = float(np.mean(values)) if len(values) else 0.0
        summary[f"weighted_{metric}"] = float(np.average(values, weights=support_values)) if total_support else 0.0
        summary[f"micro_{metric}"] = accuracy
    matrix = pd.crosstab(
        pd.Categorical(y_true, categories=labels),
        pd.Categorical(y_pred, categories=labels), dropna=False,
    )
    matrix.index.name = "Référence"
    matrix.columns.name = "Prédiction"
    evaluation = pd.DataFrame({"y_true": y_true, "y_pred": y_pred, "confidence": confidences})
    average_latency = float(np.mean(latencies)) if latencies else 0.0
    dataset_id = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    analysis = SimpleNamespace(
        evaluation_summary=summary,
        classification_metrics=per_class,
        confusion_matrix=matrix,
        df_evaluation=evaluation,
        df_detections=pd.DataFrame(),
    )
    return {
        "analysis": analysis,
        "dataset": {
            "id": dataset_id,
            "name": str(manifest.get("dataset_name") or root.name),
            "path": str(root),
            "split": split,
            "manifest_sha256": dataset_id,
            "sample_count": len(y_true),
            "class_names": labels,
        },
        "latency": {
            "average_ms": average_latency,
            "median_ms": float(np.median(latencies)) if latencies else 0.0,
            "p95_ms": float(np.percentile(latencies, 95)) if latencies else 0.0,
            "throughput_fps": 1000.0 / average_latency if average_latency > 0 else 0.0,
        },
        "skipped_images": errors,
        "predictions": sample_records,
    }
