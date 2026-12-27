"""Active learning utilities for ranking uncertain samples for human review.

The module is model-agnostic: it accepts prediction records produced by Vision Lab
or external inference scripts and never changes the source dataset.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any, Iterable

import numpy as np


SUPPORTED_STRATEGIES = frozenset({"least_confidence", "entropy", "margin", "hybrid"})
CSV_FIELDS = (
    "rank", "sample_id", "image", "predicted_class", "reference_class",
    "confidence", "uncertainty_score", "strategy", "selection_reason",
)


def _probabilities(record: dict[str, Any]) -> list[float] | None:
    raw = record.get("probabilities")
    if isinstance(raw, dict):
        raw = list(raw.values())
    if not isinstance(raw, (list, tuple, np.ndarray)):
        return None
    try:
        values = [float(value) for value in raw]
    except (TypeError, ValueError):
        return None
    if len(values) < 2 or not all(math.isfinite(value) and value >= 0 for value in values):
        return None
    total = sum(values)
    if total <= 0:
        return None
    return [value / total for value in values]


def _confidence(record: dict[str, Any], probabilities: list[float] | None) -> float | None:
    raw = record.get("confidence")
    if raw is None and probabilities:
        return max(probabilities)
    if raw is None and str(record.get("predicted_class") or record.get("y_pred") or "") == "__abstain__":
        return 0.0
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        return None
    return value


def _uncertainty(
    confidence: float,
    probabilities: list[float] | None,
    strategy: str,
) -> float:
    least_confidence = 1.0 - confidence
    if probabilities is None:
        return least_confidence
    entropy = -sum(p * math.log(p) for p in probabilities if p > 0)
    entropy = entropy / math.log(len(probabilities))
    ordered = sorted(probabilities, reverse=True)
    margin = 1.0 - (ordered[0] - ordered[1])
    if strategy == "entropy":
        return entropy
    if strategy == "margin":
        return margin
    if strategy == "hybrid":
        return (least_confidence + entropy + margin) / 3.0
    return least_confidence


def _embedding(record: dict[str, Any]) -> np.ndarray | None:
    raw = record.get("embedding")
    if raw is None:
        return None
    try:
        vector = np.asarray(raw, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return None
    if vector.size == 0 or not np.all(np.isfinite(vector)):
        return None
    norm = float(np.linalg.norm(vector))
    if norm <= 1e-12:
        return None
    return vector / norm


def rank_uncertain_samples(
    samples: Iterable[dict[str, Any]],
    limit: int | None = None,
    strategy: str = "least_confidence",
    diversity_weight: float = 0.0,
) -> dict[str, Any]:
    """Rank unique samples by uncertainty and optionally diversify embeddings.

    Accepted records may contain sample_id or image, confidence or a probability
    vector, optional embedding, and optional class metadata. Records without a
    stable identity or usable confidence are skipped.
    """
    if strategy not in SUPPORTED_STRATEGIES:
        raise ValueError(f"Stratégie inconnue : {strategy}")
    try:
        weight = float(diversity_weight)
    except (TypeError, ValueError) as exc:
        raise ValueError("Le poids de diversité doit être compris entre 0 et 1.") from exc
    if not math.isfinite(weight) or not 0.0 <= weight <= 1.0:
        raise ValueError("Le poids de diversité doit être compris entre 0 et 1.")
    if limit is not None and (isinstance(limit, bool) or int(limit) < 1):
        raise ValueError("La limite doit être un entier strictement positif.")
    if limit is not None:
        limit = int(limit)

    candidates = []
    seen = set()
    skipped = 0
    for index, original in enumerate(samples):
        if not isinstance(original, dict):
            skipped += 1
            continue
        record = dict(original)
        identity = str(record.get("sample_id") or record.get("image") or "").strip()
        if not identity or identity in seen:
            skipped += 1
            continue
        probabilities = _probabilities(record)
        confidence = _confidence(record, probabilities)
        if confidence is None:
            skipped += 1
            continue
        seen.add(identity)
        score = _uncertainty(confidence, probabilities, strategy)
        candidates.append({
            "sample_id": identity,
            "image": str(record.get("image") or ""),
            "predicted_class": str(record.get("predicted_class") or record.get("y_pred") or ""),
            "reference_class": str(record.get("reference_class") or record.get("y_true") or ""),
            "confidence": confidence,
            "uncertainty_score": float(min(1.0, max(0.0, score))),
            "strategy": strategy,
            "selection_reason": f"{strategy}: incertitude={score:.4f}",
            "_embedding": _embedding(record),
            "_index": index,
        })

    if not candidates:
        return {
            "selected": [], "candidate_count": 0, "skipped_count": skipped,
            "strategy": strategy, "diversity_applied": False,
        }

    embeddings = [item["_embedding"] for item in candidates]
    dimensions = {vector.size for vector in embeddings if vector is not None}
    diversity_applied = (
        weight > 0 and len(dimensions) == 1 and len(dimensions) > 0
        and all(vector is not None for vector in embeddings)
    )
    if diversity_applied:
        remaining = sorted(
            range(len(candidates)),
            key=lambda idx: (-candidates[idx]["uncertainty_score"], candidates[idx]["_index"]),
        )
        selected_indices = []
        target_count = min(limit or len(candidates), len(candidates))
        while remaining and len(selected_indices) < target_count:
            if not selected_indices:
                chosen = remaining[0]
            else:
                best_key = None
                chosen = remaining[0]
                for candidate_index in remaining:
                    distances = [
                        (1.0 - float(np.clip(
                            np.dot(embeddings[candidate_index], embeddings[selected_index]), -1.0, 1.0
                        ))) / 2.0
                        for selected_index in selected_indices
                    ]
                    diversity = min(distances)
                    uncertainty = candidates[candidate_index]["uncertainty_score"]
                    combined = (1.0 - weight) * uncertainty + weight * diversity
                    key = (combined, uncertainty, -candidates[candidate_index]["_index"])
                    if best_key is None or key > best_key:
                        best_key, chosen = key, candidate_index
            selected_indices.append(chosen)
            remaining.remove(chosen)
    else:
        selected_indices = sorted(
            range(len(candidates)),
            key=lambda idx: (-candidates[idx]["uncertainty_score"], candidates[idx]["_index"]),
        )[:limit]

    selected = []
    for rank, index in enumerate(selected_indices, start=1):
        item = {key: value for key, value in candidates[index].items() if not key.startswith("_")}
        item["rank"] = rank
        if diversity_applied:
            item["selection_reason"] += f"; diversité={weight:.2f}"
        selected.append(item)

    return {
        "selected": selected,
        "candidate_count": len(candidates),
        "skipped_count": skipped,
        "strategy": strategy,
        "diversity_applied": diversity_applied,
    }


def export_review_queue(path: str | Path, samples: Iterable[dict[str, Any]]) -> str:
    """Write a portable UTF-8 CSV review queue without altering image files."""
    destination = Path(path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    rows = list(samples)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for item in rows:
                writer.writerow({field: item.get(field, "") for field in CSV_FIELDS})
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return str(destination)
