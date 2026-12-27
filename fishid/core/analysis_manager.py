"""Normalisation et analyse des observations et annotations humaines de Vision Lab."""
from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd

from fishid.core.detection import Detection

_LOG = logging.getLogger(__name__)
TEMPORAL_COLUMNS = ["time_bin", "class_name", "count"]
ANNOTATION_STATUSES = {"correct", "class_error", "box_error", "both_error", "missed_detection"}


class AnalysisDataManager:
    """Source de données unique pour les analyses descriptives et l'évaluation."""

    COLUMNS = [
        "frame_idx", "timestamp_ms", "class_id", "class_name", "confidence",
        "bbox", "x_min", "y_min", "x_max", "y_max", "timestamp_sec",
        "frame_width", "frame_height", "track_key", "prediction_id",
        "source", "predicted_class", "human_class", "annotation_status", "class_origin",
        "session_prefix", "object_width", "object_height", "bbox_area",
        "bbox_area_fraction", "source_image_path", "predicted_bbox", "human_bbox",
    ]

    def __init__(self):
        self.detections_history = []
        self.annotation_records = {}
        self.df_detections = pd.DataFrame(columns=self.COLUMNS)
        self.df_temporal_agg = pd.DataFrame(columns=TEMPORAL_COLUMNS)
        self.df_evaluation = pd.DataFrame(
            columns=["annotation_id", "prediction_id", "y_true", "y_pred",
                     "confidence", "status", "frame_idx", "timestamp_ms"]
        )
        self.confusion_matrix = pd.DataFrame()
        self.classification_metrics = pd.DataFrame()
        self.evaluation_summary = {}
        self.all_class_names = set()
        self.current_interval = 1

    @staticmethod
    def _flatten_history(history):
        if history is None:
            return []
        if isinstance(history, Detection):
            return [history]
        if not isinstance(history, Iterable) or isinstance(history, (str, bytes, dict)):
            return []
        result = []
        for item in history:
            if isinstance(item, Detection):
                result.append(item)
            elif isinstance(item, Iterable) and not isinstance(item, (str, bytes, dict)):
                result.extend(x for x in item if isinstance(x, Detection))
        return result

    @staticmethod
    def _valid_box(box):
        try:
            values = [float(v) for v in box]
            if len(values) != 4 or not np.isfinite(values).all():
                return None
            x1, y1, x2, y2 = values
            if x2 <= x1 or y2 <= y1:
                return None
            return values
        except (TypeError, ValueError):
            return None

    def load_detections(self, history=None, annotation_records=None):
        """Charge les prédictions, puis applique les corrections humaines sans perdre l'original."""
        self.detections_history = history if history is not None else []
        if annotation_records is not None:
            self.annotation_records = annotation_records if isinstance(annotation_records, dict) else {}
        detections = self._flatten_history(self.detections_history)
        rows = []
        by_prediction = {}
        for detection in detections:
            box = self._valid_box(getattr(detection, "bbox", None))
            if box is None:
                continue
            prediction_id = str(getattr(detection, "prediction_id", "") or "")
            class_name = str(getattr(detection, "class_name", "Inconnu") or "Inconnu")
            try:
                timestamp = float(getattr(detection, "timestamp_ms", 0) or 0)
                confidence = float(getattr(detection, "confidence", np.nan))
                if not np.isfinite(timestamp):
                    continue
            except (TypeError, ValueError):
                continue
            row = self._make_row(
                frame_idx=getattr(detection, "frame_idx", 0),
                timestamp_ms=timestamp,
                class_id=getattr(detection, "class_id", -1),
                class_name=class_name,
                confidence=confidence,
                bbox=box,
                frame_width=getattr(detection, "frame_width", 0),
                frame_height=getattr(detection, "frame_height", 0),
                track_key=getattr(detection, "track_key", None),
                prediction_id=prediction_id,
                source="model",
                predicted_class=class_name,
                session_prefix="",
                source_image_path=getattr(detection, "source_image_path", "") or "",
            )
            rows.append(row)
            if prediction_id:
                by_prediction[prediction_id] = row

        evaluation_rows = []
        manual_rows = []
        for key, record in (self.annotation_records or {}).items():
            if not isinstance(record, dict):
                continue
            human = record.get("human_annotation") or {}
            if not isinstance(human, dict):
                continue
            # Un faux positif est une prédiction rejetée, pas une référence
            # humaine positive. Une annotation supprimée ne doit plus compter.
            record_status = str(human.get("status") or "")
            if record_status in {"false_positive", "deleted"}:
                continue
            true_class = str(human.get("class_name") or "").strip()
            box = self._valid_box(human.get("bbox") or record.get("bbox"))
            if not true_class or box is None:
                continue
            status = str(human.get("status") or "missed_detection")
            if status not in ANNOTATION_STATUSES:
                status = "missed_detection"
            prediction_id = str(record.get("prediction_id") or "")
            model = record.get("model_prediction") or {}
            if not isinstance(model, dict):
                model = {}
            pred_class = str(model.get("class_name") or "").strip()
            try:
                confidence = float(model.get("confidence", np.nan))
            except (TypeError, ValueError):
                confidence = np.nan
            frame_idx = int(record.get("frame_idx", 0) or 0)
            timestamp = float(record.get("timestamp_ms", 0) or 0)
            class_origin = str(human.get("class_origin") or "model_registry")
            if (
                pred_class
                and class_origin != "free_text"
                and status in {"correct", "class_error", "box_error", "both_error"}
            ):
                evaluation_rows.append({
                    "annotation_id": str(record.get("annotation_id") or key),
                    "prediction_id": prediction_id,
                    "y_true": true_class,
                    "y_pred": pred_class,
                    "confidence": confidence,
                    "status": status,
                    "frame_idx": frame_idx,
                    "timestamp_ms": timestamp,
                })

            row = self._make_row(
                frame_idx=frame_idx, timestamp_ms=timestamp,
                class_id=-1, class_name=true_class, confidence=confidence,
                bbox=box, frame_width=record.get("frame_width", 0),
                frame_height=record.get("frame_height", 0), track_key=None,
                prediction_id=prediction_id or str(record.get("annotation_id") or key),
                source="human", predicted_class=pred_class or None,
                session_prefix=str(record.get("session_prefix") or ""),
                source_image_path=str(record.get("source_image_path") or ""),
            )
            row["human_class"] = true_class
            row["annotation_status"] = status
            row["class_origin"] = class_origin
            if prediction_id and prediction_id in by_prediction:
                # Une correction remplace la classe et la boîte visibles en analyse,
                # mais la classe et le score initiaux restent accessibles.
                original = by_prediction[prediction_id]
                original.update({
                    "class_name": true_class, "human_class": true_class,
                    "annotation_status": status, "class_origin": class_origin,
                    "source": "human_validated",
                    "x_min": box[0], "y_min": box[1], "x_max": box[2], "y_max": box[3],
                    "bbox": box, "human_bbox": box,
                })
                self._update_morphometrics(original)
            else:
                manual_rows.append(row)

        rows.extend(manual_rows)
        self.df_detections = pd.DataFrame(rows, columns=self.COLUMNS)
        if not self.df_detections.empty:
            self.df_detections.sort_values(
                ["timestamp_sec", "frame_idx"], inplace=True, ignore_index=True
            )
        self.all_class_names = set(self.df_detections["class_name"].dropna().astype(str)) if not self.df_detections.empty else set()
        self.df_evaluation = pd.DataFrame(evaluation_rows, columns=self.df_evaluation.columns)
        self._calculate_classification_evaluation()
        self._calculate_temporal_aggregation(self.current_interval)

    @staticmethod
    def _update_morphometrics(row):
        width = max(0.0, float(row["x_max"]) - float(row["x_min"]))
        height = max(0.0, float(row["y_max"]) - float(row["y_min"]))
        row["object_width"] = width
        row["object_height"] = height
        row["bbox_area"] = width * height
        fw, fh = float(row["frame_width"] or 0), float(row["frame_height"] or 0)
        row["bbox_area_fraction"] = (width * height / (fw * fh)) if fw > 0 and fh > 0 else np.nan

    def _make_row(self, *, frame_idx, timestamp_ms, class_id, class_name,
                  confidence, bbox, frame_width, frame_height, track_key,
                  prediction_id, source, predicted_class, session_prefix,
                  source_image_path=""):
        x1, y1, x2, y2 = bbox
        row = {
            "frame_idx": int(frame_idx or 0), "timestamp_ms": float(timestamp_ms),
            "class_id": int(class_id if class_id is not None else -1),
            "class_name": str(class_name), "confidence": confidence, "bbox": bbox,
            "x_min": x1, "y_min": y1, "x_max": x2, "y_max": y2,
            "timestamp_sec": float(timestamp_ms) / 1000.0,
            "frame_width": int(frame_width or 0), "frame_height": int(frame_height or 0),
            "track_key": track_key, "prediction_id": str(prediction_id or ""),
            "source": source, "predicted_class": predicted_class,
            "human_class": None, "annotation_status": None, "class_origin": None,
            "session_prefix": session_prefix, "source_image_path": source_image_path,
            "predicted_bbox": list(bbox) if source == "model" else None,
            "human_bbox": list(bbox) if source == "human" else None,
        }
        self._update_morphometrics(row)
        return row

    def _calculate_classification_evaluation(self):
        if self.df_evaluation.empty:
            self.confusion_matrix = pd.DataFrame()
            self.classification_metrics = pd.DataFrame()
            self.evaluation_summary = {}
            return
        labels = sorted(set(self.df_evaluation["y_true"]) | set(self.df_evaluation["y_pred"]))
        matrix = pd.crosstab(
            pd.Categorical(self.df_evaluation["y_true"], categories=labels),
            pd.Categorical(self.df_evaluation["y_pred"], categories=labels),
            dropna=False,
        )
        matrix.index.name = "Référence"
        matrix.columns.name = "Prédiction"
        self.confusion_matrix = matrix
        rows = []
        for label in labels:
            tp = int(((self.df_evaluation.y_true == label) & (self.df_evaluation.y_pred == label)).sum())
            fp = int(((self.df_evaluation.y_true != label) & (self.df_evaluation.y_pred == label)).sum())
            fn = int(((self.df_evaluation.y_true == label) & (self.df_evaluation.y_pred != label)).sum())
            precision = tp / (tp + fp) if tp + fp else 0.0
            recall = tp / (tp + fn) if tp + fn else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            rows.append({"class_name": label, "support": tp + fn, "precision": precision, "recall": recall, "f1_score": f1})
        self.classification_metrics = pd.DataFrame(rows)
        accuracy = float((self.df_evaluation.y_true == self.df_evaluation.y_pred).mean())
        if self.classification_metrics.empty:
            self.evaluation_summary = {}
            return
        support = self.classification_metrics["support"].to_numpy(dtype=float)
        total_support = float(support.sum())
        summary = {}
        for metric in ("precision", "recall", "f1_score"):
            values = self.classification_metrics[metric].to_numpy(dtype=float)
            summary[f"macro_{metric}"] = float(np.mean(values))
            summary[f"weighted_{metric}"] = float(np.average(values, weights=support)) if total_support else 0.0
            summary[f"micro_{metric}"] = accuracy
        summary["accuracy"] = accuracy
        summary["n_samples"] = int(len(self.df_evaluation))
        self.evaluation_summary = summary

    def _calculate_temporal_aggregation(self, interval_sec=1):
        interval_sec = max(1, int(interval_sec))
        self.current_interval = interval_sec
        if self.df_detections.empty:
            self.df_temporal_agg = pd.DataFrame(columns=TEMPORAL_COLUMNS)
            return
        df = self.df_detections.copy()
        min_time, max_time = float(df.timestamp_sec.min()), float(df.timestamp_sec.max())
        bins = np.array([min_time, min_time + interval_sec]) if min_time == max_time else np.arange(
            min_time, max_time + interval_sec, interval_sec, dtype=float
        )
        if len(bins) < 2:
            bins = np.array([min_time, min_time + interval_sec])
        elif bins[-1] <= max_time:
            bins = np.append(bins, bins[-1] + interval_sec)
        df["time_bin"] = pd.cut(df.timestamp_sec, bins=bins, labels=bins[:-1], right=False, include_lowest=True)
        # Une piste n'est comptée qu'une fois par intervalle ; les objets non suivis
        # restent des observations distinctes au lieu d'être éliminés par nunique().
        tracked = df[df.track_key.notna() & (df.track_key.astype(str) != "")]
        untracked = df[df.track_key.isna() | (df.track_key.astype(str) == "")]
        counts = tracked.groupby(["time_bin", "class_name"], observed=False).track_key.nunique()
        extra = untracked.groupby(["time_bin", "class_name"], observed=False).size()
        combined = counts.add(extra, fill_value=0).rename("count").reset_index()
        classes = sorted(self.all_class_names)
        index = pd.MultiIndex.from_product([bins[:-1], classes], names=["time_bin", "class_name"])
        self.df_temporal_agg = combined.set_index(["time_bin", "class_name"]).reindex(index, fill_value=0).reset_index()
        self.df_temporal_agg["time_bin"] = pd.to_numeric(self.df_temporal_agg["time_bin"])
        self.df_temporal_agg["count"] = self.df_temporal_agg["count"].astype(int)

    def get_temporal_data(self, interval_sec=1):
        if self.current_interval != max(1, int(interval_sec)):
            self._calculate_temporal_aggregation(interval_sec)
        return self.df_temporal_agg.copy()

    def get_class_names(self):
        return sorted(self.all_class_names)

    @property
    def species_list(self):
        return self.get_class_names()

    @property
    def has_data(self):
        return self.df_detections is not None and not self.df_detections.empty

    @property
    def detection_count(self):
        return int(len(self.df_detections)) if self.has_data else 0

    @property
    def has_evaluation_data(self):
        return self.df_evaluation is not None and not self.df_evaluation.empty
