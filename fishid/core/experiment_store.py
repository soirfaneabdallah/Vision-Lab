"""Journal d'expériences reproductibles pour les évaluations Vision Lab."""
from __future__ import annotations

import json
import math
import os
import platform
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1


def _safe_value(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _safe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value]
    try:
        return _safe_value(value.item())
    except (AttributeError, ValueError, TypeError):
        return str(value)


def _package_version(name: str) -> str | None:
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:
        return None


class ExperimentStore:
    """Enregistre les métriques, données, modèles et paramètres d'une évaluation."""

    def __init__(self, output_dir: str | os.PathLike):
        self.root = Path(output_dir).expanduser().resolve() / "experiments"
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "experiments.json"

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Journal d'expériences illisible : {self.path}") from exc
        if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
            raise ValueError("Structure du journal d'expériences invalide.")
        return data

    def _save(self, records: list[dict[str, Any]]) -> None:
        fd, temporary = tempfile.mkstemp(prefix=".experiments_", suffix=".tmp", dir=str(self.root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(records, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)

    @staticmethod
    def _environment() -> dict[str, Any]:
        return {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pytorch": _package_version("torch"),
            "onnxruntime": _package_version("onnxruntime"),
            "opencv": _package_version("opencv-python"),
        }

    def record_evaluation(self, name: str, analysis_data, context: dict | None = None) -> dict[str, Any]:
        experiment_name = str(name or "").strip()
        if not experiment_name:
            raise ValueError("Le nom de l'expérience est obligatoire.")
        summary = getattr(analysis_data, "evaluation_summary", {}) or {}
        sample_count = int(summary.get("n_samples", 0) or 0)
        if sample_count <= 0:
            raise ValueError("Aucune évaluation humaine appariée : annotez et validez des prédictions avant d'enregistrer une expérience.")

        metrics = {
            key: _safe_value(summary.get(key))
            for key in (
                "accuracy", "map50", "macro_ap50", "macro_precision", "macro_recall", "macro_f1_score",
                "weighted_precision", "weighted_recall", "weighted_f1_score",
                "micro_precision", "micro_recall", "micro_f1_score", "n_samples",
            )
            if summary.get(key) is not None
        }
        per_class = []
        table = getattr(analysis_data, "classification_metrics", None)
        if table is not None and not table.empty:
            for row in table.itertuples(index=False):
                per_class.append({
                    "class_name": str(row.class_name),
                    "support": int(row.support),
                    "precision": _safe_value(float(row.precision)),
                    "recall": _safe_value(float(row.recall)),
                    "f1_score": _safe_value(float(row.f1_score)),
                    "ap50": _safe_value(float(getattr(row, "ap50", float("nan")))),
                })

        matrix = getattr(analysis_data, "confusion_matrix", None)
        confusion = None
        if matrix is not None and not matrix.empty:
            confusion = {
                "labels": [str(value) for value in matrix.index],
                "values": matrix.to_numpy(dtype=int).tolist(),
            }

        evaluation = getattr(analysis_data, "df_evaluation", None)
        errors = []
        if evaluation is not None and not evaluation.empty and {"y_true", "y_pred"}.issubset(evaluation.columns):
            wrong = evaluation[evaluation.y_true.astype(str) != evaluation.y_pred.astype(str)]
            if not wrong.empty:
                grouped = wrong.groupby(["y_true", "y_pred"]).size().sort_values(ascending=False).head(20)
                errors = [
                    {"true_class": str(pair[0]), "predicted_class": str(pair[1]), "count": int(count)}
                    for pair, count in grouped.items()
                ]

        payload = {
            "schema_version": SCHEMA_VERSION,
            "experiment_id": str(uuid.uuid4()),
            "name": experiment_name,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "dataset": {},
            "model": {},
            "configuration": {},
            "source": {},
            "environment": self._environment(),
            "metrics": metrics,
            "per_class_metrics": per_class,
            "confusion_matrix": confusion,
            "classification_errors": errors,
        }
        payload.update(_safe_value(context or {}))
        # Les données calculées restent la source de vérité, même si le contexte
        # contient par erreur une clé portant le même nom.
        payload.update({
            "schema_version": SCHEMA_VERSION,
            "experiment_id": payload["experiment_id"],
            "name": experiment_name,
            "created_at": payload["created_at"],
            "environment": payload["environment"],
            "metrics": metrics,
            "per_class_metrics": per_class,
            "confusion_matrix": confusion,
            "classification_errors": errors,
        })
        records = self._load()
        records.append(payload)
        self._save(records)
        return payload

    def list_experiments(self) -> list[dict[str, Any]]:
        return sorted(self._load(), key=lambda item: str(item.get("created_at", "")), reverse=True)

    def get_experiment(self, experiment_id: str) -> dict[str, Any]:
        for record in self._load():
            if record.get("experiment_id") == str(experiment_id):
                return record
        raise KeyError(f"Expérience introuvable : {experiment_id}")

    def compare(self, first_id: str, second_id: str) -> dict[str, Any]:
        first = self.get_experiment(first_id)
        second = self.get_experiment(second_id)
        first_dataset = first.get("dataset") or {}
        second_dataset = second.get("dataset") or {}
        dataset_id_a = first_dataset.get("id")
        dataset_id_b = second_dataset.get("id")
        comparable = bool(dataset_id_a and dataset_id_b and dataset_id_a == dataset_id_b)
        first_metrics, second_metrics = first.get("metrics", {}), second.get("metrics", {})
        deltas = {}
        for key in sorted(set(first_metrics) & set(second_metrics)):
            try:
                a, b = float(first_metrics[key]), float(second_metrics[key])
            except (TypeError, ValueError):
                continue
            if math.isfinite(a) and math.isfinite(b):
                deltas[key] = {"first": a, "second": b, "delta": b - a}
        return {
            "first": first,
            "second": second,
            "same_dataset": comparable,
            "deltas": deltas,
            "warning": None if comparable else "Les expériences ne déclarent pas le même jeu de données : comparaison indicative uniquement.",
        }
