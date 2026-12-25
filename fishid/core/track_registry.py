"""Registre cumulatif des pistes : une entrée par piste, même après disparition."""
from __future__ import annotations

from collections import Counter, defaultdict
from types import SimpleNamespace

UNNAMED = ("?", "Incertain", "Inconnu", "Objet")


def _iou(a: list, b: list) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def attach_tracks(raw: list[dict], tracked: list[dict]) -> None:
    """Reporte les identifiants du tracker sur les détections ; aucun n'est inventé."""
    free = [t for t in tracked if t.get("track_id", -1) >= 0]
    for item in raw:
        item["track_id"] = None
        best = max(free, key=lambda t: _iou(item["bbox"], t["bbox"]), default=None)
        if best and _iou(item["bbox"], best["bbox"]) > 0.5:
            item["track_id"] = best["track_id"]
            free.remove(best)


class TrackStitcher:
    """Raccorde une piste qui réapparaît aussitôt, au même endroit, sous un nouveau numéro.

    Critères prudents : disparition brève, centre proche et taille comparable.
    """

    def __init__(self, max_gap_ms: int = 1500) -> None:
        self.max_gap_ms = max_gap_ms
        self.alias: dict[int, int] = {}
        self.last: dict[int, tuple[list, int]] = {}

    def apply(self, detections: list[dict], now_ms: int) -> None:
        present = {self.alias.get(d["track_id"], d["track_id"])
                   for d in detections if d.get("track_id") is not None}
        for item in detections:
            raw = item.get("track_id")
            if raw is None:
                continue
            if raw not in self.alias and raw not in self.last:
                match = self._closest(item["bbox"], now_ms, present)
                if match is not None:
                    self.alias[raw] = match
                    present.add(match)
            item["track_id"] = self.alias.get(raw, raw)
            self.last[item["track_id"]] = (item["bbox"], now_ms)

    def _closest(self, box: list, now_ms: int, present: set) -> int | None:
        best, best_distance = None, 1.0
        area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        for track_id, (old, seen) in self.last.items():
            if track_id in present or not 0 < now_ms - seen <= self.max_gap_ms:
                continue
            old_area = max(1.0, (old[2] - old[0]) * (old[3] - old[1]))
            dx = (box[0] + box[2] - old[0] - old[2]) / 2
            dy = (box[1] + box[3] - old[1] - old[3]) / 2
            # Distance rapportée à la diagonale de l'ancienne boîte.
            diagonal = max(1.0, ((old[2] - old[0]) ** 2 + (old[3] - old[1]) ** 2) ** 0.5)
            distance = (dx * dx + dy * dy) ** 0.5 / diagonal
            if 0.5 <= area / old_area <= 2.0 and distance < best_distance:
                best, best_distance = track_id, distance
        return best


class TrackRegistry:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.tracks: dict[tuple, dict] = {}
        self.visible: set[tuple] = set()
        self.untracked = 0
        self.source = ""
        self.maxn: dict[str, int] = {}

    def add(self, observations: list, source: str) -> None:
        """Enregistre les observations d'une image analysée (liste éventuellement vide)."""
        self.source = self.source or source
        self.visible = set()
        # MaxN : plus grand nombre d'individus d'une classe sur une même image.
        for name, count in Counter(o.class_name for o in observations).items():
            if name not in UNNAMED:
                self.maxn[name] = max(count, self.maxn.get(name, 0))
        for obs in observations:
            if obs.track_key is None:
                self.untracked += 1
                continue
            track = self.tracks.setdefault(obs.track_key, {
                "first_ms": obs.timestamp_ms, "frames": 0, "votes": defaultdict(list)})
            track["last_ms"] = obs.timestamp_ms
            track["frames"] += 1
            track["votes"][obs.class_name].append(obs.confidence)
            self.visible.add(obs.track_key)

    def summary(self) -> list:
        """Une observation par piste, avec la classe votée par la confiance."""
        result = []
        for key, track in self.tracks.items():
            votes = track["votes"]
            names = [n for n in votes if n not in UNNAMED] or list(votes)
            name = max(names, key=lambda n: sum(votes[n]))
            result.append(SimpleNamespace(track_key=key, class_name=name,
                                          confidence=sum(votes[name]) / len(votes[name])))
        return result
