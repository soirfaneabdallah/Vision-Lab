"""Indices écologiques calculés par piste de suivi, et non par détection."""
from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Protocol

logger = logging.getLogger(__name__)
UNIDENTIFIED = frozenset({"?", "Incertain", "Inconnu"})


class Observation(Protocol):
    class_id: int  # identifiant de piste dans le pipeline FishID
    class_name: str
    confidence: float


@dataclass(frozen=True)
class EcologyReport:
    counts: dict[str, int] = field(default_factory=dict)
    unidentified_tracks: int = 0
    shannon: float | None = None
    simpson: float | None = None
    pielou: float | None = None
    mean_confidence: dict[str, float] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    @property
    def richness(self) -> int:
        return len(self.counts)

    @property
    def total_tracks(self) -> int:
        return sum(self.counts.values())


def analyse(observations: Iterable[Observation]) -> EcologyReport:
    """Attribue une classe par piste (vote pondéré par la confiance), puis calcule les indices."""
    votes: defaultdict[int, defaultdict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for obs in observations:
        if obs.track_key is None:
            continue
        votes[obs.track_key][obs.class_name].append(float(obs.confidence))

    counts: Counter[str] = Counter()
    confidences: defaultdict[str, list[float]] = defaultdict(list)
    unidentified = 0
    for by_name in votes.values():
        named = {n: c for n, c in by_name.items() if n not in UNIDENTIFIED}
        if not named:
            unidentified += 1
            continue
        winner = max(named, key=lambda n: (sum(named[n]), n))
        counts[winner] += 1
        confidences[winner].extend(named[winner])

    warnings = ["Unité : piste de suivi. Une piste n'est pas un individu biologiquement confirmé."]
    total = sum(counts.values())
    shannon = simpson = pielou = None
    if total:
        props = [c / total for c in counts.values()]
        shannon = -sum(p * math.log(p) for p in props) + 0.0
        simpson = 1.0 - sum(p * p for p in props)
        if len(counts) > 1:
            pielou = shannon / math.log(len(counts))
        else:
            warnings.append("Équitabilité de Pielou non définie pour une seule classe.")
        if total < 30:
            warnings.append(f"Échantillon faible ({total} pistes) : indices à interpréter avec prudence.")
    else:
        warnings.append("Aucune piste identifiée : indices non calculés.")
    if unidentified:
        warnings.append(f"{unidentified} piste(s) non identifiée(s), exclue(s) des indices.")

    logger.info("Analyse : %d pistes identifiées, %d classes", total, len(counts))
    return EcologyReport(
        counts=dict(counts), unidentified_tracks=unidentified,
        shannon=shannon, simpson=simpson, pielou=pielou,
        mean_confidence={n: sum(v) / len(v) for n, v in confidences.items()},
        warnings=tuple(warnings),
    )


def to_history_stats(report: EcologyReport) -> dict:
    """Convertit le rapport au format attendu par SessionHistory.add_session."""
    total = report.total_tracks
    return {
        "total": total, "species": report.richness, "anomalies": 0, "duration": "",
        "shannon": report.shannon or 0.0, "simpson": report.simpson or 0.0,
        "pielou": report.pielou or 0.0,
        "species_list": [
            {"name": n, "count": c, "confidence": report.mean_confidence[n],
             "abundance": 100 * c / total}
            for n, c in sorted(report.counts.items())
        ],
    }
