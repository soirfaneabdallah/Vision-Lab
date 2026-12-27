"""Lightweight lifecycle event detection for tracked video objects."""
from __future__ import annotations

import uuid
from typing import Any, Iterable


PLACEHOLDER_CLASSES = {"", "?", "analyse…", "analyse...", "objet", "incertain"}


class TrackEventDetector:
    """Detect track entry, classification and confirmed exit events.

    An exit is emitted only after a track is absent for a configurable number
    of consecutive analysed frames. A tracker segment change (for example a
    seek) resets the active state without creating false exit events.
    """

    def __init__(self, max_missing_observations: int = 5):
        self.max_missing_observations = max(1, int(max_missing_observations))
        self._active: dict[str, dict[str, Any]] = {}
        self._segment: Any = None

    def reset(self, segment: Any = None) -> None:
        self._active.clear()
        self._segment = segment

    @staticmethod
    def _value(observation: Any, name: str, default=None):
        if isinstance(observation, dict):
            return observation.get(name, default)
        return getattr(observation, name, default)

    @staticmethod
    def _event(event_type: str, track_id: str, state: dict, frame_idx: int,
               timestamp_ms: int, segment: Any, **extra) -> dict:
        return {
            "event_id": uuid.uuid4().hex,
            "event_type": event_type,
            "track_id": track_id,
            "class_name": str(state.get("class_name") or "Objet"),
            "frame_idx": int(frame_idx),
            "timestamp_ms": int(timestamp_ms),
            "segment": segment,
            "bbox": list(state.get("bbox") or []),
            **extra,
        }

    def update(
        self,
        observations: Iterable[Any] | None,
        frame_idx: int,
        timestamp_ms: int,
        segment: Any = 0,
    ) -> list[dict]:
        if self._segment != segment:
            self.reset(segment=segment)

        current = {}
        events = []
        for observation in observations or []:
            raw_id = self._value(observation, "track_id")
            if raw_id is None:
                continue
            track_id = str(raw_id)
            class_name = str(self._value(observation, "class_name", "Objet") or "Objet")
            bbox = self._value(observation, "bbox", []) or []
            current[track_id] = (class_name, list(bbox))

        for track_id, (class_name, bbox) in current.items():
            state = self._active.get(track_id)
            if state is None:
                state = {
                    "first_frame": int(frame_idx),
                    "last_seen_frame": int(frame_idx),
                    "last_seen_timestamp_ms": int(timestamp_ms),
                    "missing_observations": 0,
                    "class_name": class_name,
                    "bbox": bbox,
                }
                self._active[track_id] = state
                events.append(self._event(
                    "track_entered", track_id, state, frame_idx, timestamp_ms, segment,
                ))
            else:
                previous_class = str(state.get("class_name") or "Objet")
                if class_name.casefold() != previous_class.casefold():
                    if previous_class.casefold() in PLACEHOLDER_CLASSES and class_name.casefold() not in PLACEHOLDER_CLASSES:
                        event_type = "track_classified"
                    else:
                        event_type = "track_reclassified"
                    state["class_name"] = class_name
                    events.append(self._event(
                        event_type, track_id, state, frame_idx, timestamp_ms, segment,
                        previous_class=previous_class,
                    ))
                state["last_seen_frame"] = int(frame_idx)
                state["last_seen_timestamp_ms"] = int(timestamp_ms)
                state["missing_observations"] = 0
                state["bbox"] = bbox

        for track_id in list(self._active):
            if track_id in current:
                continue
            state = self._active[track_id]
            state["missing_observations"] = int(state.get("missing_observations", 0)) + 1
            if state["missing_observations"] >= self.max_missing_observations:
                events.append(self._event(
                    "track_exited", track_id, state, frame_idx, timestamp_ms, segment,
                    first_frame=int(state.get("first_frame", frame_idx)),
                    last_seen_frame=int(state.get("last_seen_frame", frame_idx)),
                    duration_frames=max(1, int(state.get("last_seen_frame", frame_idx))
                                         - int(state.get("first_frame", frame_idx)) + 1),
                    reason="missing_track",
                    last_seen_timestamp_ms=int(state.get("last_seen_timestamp_ms", timestamp_ms)),
                ))
                del self._active[track_id]
        return events

    def flush(
        self,
        frame_idx: int,
        timestamp_ms: int,
        reason: str = "source_ended",
    ) -> list[dict]:
        events = []
        for track_id, state in list(self._active.items()):
            events.append(self._event(
                "track_exited", track_id, state, frame_idx, timestamp_ms, self._segment,
                first_frame=int(state.get("first_frame", frame_idx)),
                last_seen_frame=int(state.get("last_seen_frame", frame_idx)),
                duration_frames=max(1, int(state.get("last_seen_frame", frame_idx))
                                     - int(state.get("first_frame", frame_idx)) + 1),
                reason=reason,
                last_seen_timestamp_ms=int(state.get("last_seen_timestamp_ms", timestamp_ms)),
            ))
        self._active.clear()
        return events
