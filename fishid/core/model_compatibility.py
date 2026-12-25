"""Filtrage prudent des classes des détecteurs génériques COCO.

Les poids Ultralytics génériques utilisés par Vision Lab sont entraînés sur
COCO. COCO ne contient aucune classe « fish » : ils ne peuvent donc pas
alimenter le pipeline poissons sans détecteur spécialisé.
"""

from __future__ import annotations

from typing import Any


# COCO ne contient pas de classe « fish ». Ne jamais transmettre les
# détections génériques au classifieur des espèces.
GENERIC_FISH_CLASSES: frozenset[str] = frozenset()

# Candidats COCO susceptibles d'être des déchets. Ce filtre reste heuristique :
# il ne transforme pas un détecteur généraliste en détecteur de déchets.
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
    """Filtre les détections COCO avant leur classification métier.

    En mode poissons, retourne toujours une liste vide : un détecteur COCO
    standard ne possède pas de classe « fish ». Il faut un détecteur spécialisé.

    En mode déchets, conserve uniquement quelques classes candidates
    susceptibles d'être utiles au classifieur, sans garantir qu'il s'agisse
    réellement de déchets.
    """
    normalized_mode = str(mode or "fish").strip().lower()

    if normalized_mode in {"fish", "poisson", "poissons"}:
        return []

    if normalized_mode not in {"waste", "dechet", "dechets", "déchets"}:
        return []

    filtered: list[dict[str, Any]] = []
    for item in detections or []:
        if not isinstance(item, dict):
            continue

        class_name = str(item.get("class_name", "")).strip().casefold()
        if class_name in GENERIC_WASTE_CLASSES:
            filtered.append(item)

    return filtered
