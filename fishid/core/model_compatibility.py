"""Filtrage de classes pour les détecteurs préentraînés génériques."""

from __future__ import annotations

from typing import Any


# Le COCO standard possède une classe "fish", mais ce détecteur ne fournit
# pas d'identification taxonomique d'espèces de poissons.
GENERIC_FISH_CLASSES = frozenset({"fish"})

# Classes génériques COCO pertinentes comme candidats pour le classifieur
# déchets. Ce filtre ne remplace pas un détecteur entraîné sur des déchets.
GENERIC_WASTE_CLASSES = frozenset({
    "bottle",
    "cup",
    "wine glass",
    "bowl",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot dog",
    "pizza",
    "donut",
    "cake",
})


def filter_generic_detections(
    detections: list[dict[str, Any]] | None,
    mode: str,
) -> list[dict[str, Any]]:
    """Conserve uniquement les classes génériques pertinentes pour le mode.

    Args:
        detections: détections brutes renvoyées par YOLO.
        mode: fish ou waste (alias français également acceptés).

    Returns:
        Une nouvelle liste, sans modifier les dictionnaires d'origine.
    """
    normalized_mode = str(mode or "fish").strip().lower()

    if normalized_mode in {"fish", "poisson", "poissons"}:
        allowed = GENERIC_FISH_CLASSES
    elif normalized_mode in {"waste", "dechet", "dechets", "déchets"}:
        allowed = GENERIC_WASTE_CLASSES
    else:
        return []

    filtered = []
    for item in detections or []:
        if not isinstance(item, dict):
            continue
        class_name = str(item.get("class_name", "")).strip().casefold()
        if class_name in allowed:
            filtered.append(item)
    return filtered
