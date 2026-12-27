"""Construction des overlays correspondant à une frame vidéo précise."""
from __future__ import annotations


def build_frame_overlays(
    *,
    detections,
    annotation_records,
    session_prefix: str,
    frame_idx: int,
) -> list:
    """Fusionne les prédictions d'une frame et ses corrections humaines.

    Une correction humaine remplace la prédiction associée. Les faux positifs et
    annotations supprimées masquent la prédiction au lieu de la réafficher.
    """
    session = str(session_prefix or "")
    frame = int(frame_idx)
    records = []
    overridden_prediction_ids = set()
    for key, record in (annotation_records or {}).items():
        if not isinstance(record, dict):
            continue
        if str(record.get("session_prefix") or "") != session:
            continue
        try:
            record_frame = int(record.get("frame_idx", -1))
        except (TypeError, ValueError, OverflowError):
            continue
        if record_frame != frame:
            continue
        human = record.get("human_annotation") or {}
        if not isinstance(human, dict):
            continue
        prediction_id = str(record.get("prediction_id") or "")
        if prediction_id:
            overridden_prediction_ids.add(prediction_id)
        status = str(human.get("status") or "")
        if status in {"false_positive", "deleted"}:
            continue
        bbox = human.get("bbox") or record.get("bbox") or []
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            continue
        try:
            bbox = [float(value) for value in bbox]
        except (TypeError, ValueError, OverflowError):
            continue
        label = str(human.get("class_name") or "").strip()
        if not label:
            continue
        model = record.get("model_prediction")
        if not isinstance(model, dict):
            model = {}
        try:
            confidence = float(model.get("confidence", 0.0) or 0.0)
        except (TypeError, ValueError, OverflowError):
            confidence = 0.0
        def safe_int(value):
            try:
                return int(value or 0)
            except (TypeError, ValueError, OverflowError):
                return 0

        records.append({
            "id": str(record.get("annotation_id") or key),
            "annotation_id": str(record.get("annotation_id") or key),
            "prediction_id": prediction_id,
            "bbox": bbox,
            "class_name": label,
            "label": label,
            "human_label": label,
            "confidence": confidence,
            "class_id": model.get("class_id", -1),
            "frame_idx": frame,
            "timestamp_ms": safe_int(record.get("timestamp_ms", 0)),
            "frame_width": safe_int(record.get("frame_width", 0)),
            "frame_height": safe_int(record.get("frame_height", 0)),
            "source_image_path": str(record.get("source_image_path") or ""),
            "source": "human",
            "status": status,
            "class_origin": str(human.get("class_origin") or ""),
            "model_prediction": dict(model),
            "original_label": str(model.get("class_name") or label),
        })

    result = []
    for detection in detections or []:
        try:
            detection_frame = int(getattr(detection, "frame_idx", -1))
        except (TypeError, ValueError, OverflowError):
            continue
        if detection_frame != frame:
            continue
        prediction_id = str(getattr(detection, "prediction_id", "") or "")
        if prediction_id and prediction_id in overridden_prediction_ids:
            continue
        result.append(detection)
    result.extend(records)
    return result


def detections_for_frame(history, latest, frame_idx: int, is_playing: bool) -> list:
    """Évite de parcourir tout l'historique à chaque frame pendant la lecture."""
    frame = int(frame_idx)

    def matching(items):
        return [
            item for item in (items or [])
            if int(getattr(item, "frame_idx", -1)) == frame
        ]

    current = matching(latest)
    if current:
        return current
    if is_playing:
        # En lecture, l'absence de détection courante signifie qu'aucun overlay
        # ne doit rester affiché depuis la frame précédente.
        return []
    return matching(history)
