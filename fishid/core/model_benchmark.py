"""Évaluation reproductible de classifieurs sur la partition test d'un dataset Vision Lab."""
from __future__ import annotations

import hashlib
import json
import math
import time
import hashlib
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import cv2
import numpy as np
import pandas as pd

from fishid.core.dataset_builder import _safe_name


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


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
