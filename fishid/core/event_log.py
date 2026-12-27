"""Thread-safe local event journal and standard logging bridge for Vision Lab."""
from __future__ import annotations

import csv
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EVENT_FIELDS = ("timestamp", "level", "logger", "message", "context")


class EventLogStore:
    """Append-only JSONL journal with bounded rotation and CSV export."""

    def __init__(
        self,
        output_dir: str | os.PathLike,
        max_bytes: int = 10 * 1024 * 1024,
        backups: int = 3,
    ):
        self.root = Path(output_dir).expanduser().resolve() / "logs"
        self.path = self.root / "events.jsonl"
        self.max_bytes = max(1024, int(max_bytes))
        self.backups = max(0, int(backups))
        self._lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)

    def _rotate_if_needed(self, incoming_bytes: int) -> None:
        try:
            current_size = self.path.stat().st_size
        except FileNotFoundError:
            return
        if current_size + incoming_bytes <= self.max_bytes:
            return
        if self.backups:
            oldest = self.path.with_name(f"{self.path.name}.{self.backups}")
            if oldest.exists():
                oldest.unlink()
            for index in range(self.backups - 1, 0, -1):
                source = self.path.with_name(f"{self.path.name}.{index}")
                if source.exists():
                    source.replace(self.path.with_name(f"{self.path.name}.{index + 1}"))
            self.path.replace(self.path.with_name(f"{self.path.name}.1"))
        else:
            self.path.unlink(missing_ok=True)

    def append(
        self,
        level: str,
        logger_name: str,
        message: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": str(level or "INFO").upper(),
            "logger": str(logger_name or "visionlab")[:200],
            "message": str(message or "")[:20_000],
            "context": context if isinstance(context, dict) else {},
        }
        serialized = json.dumps(event, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            self._rotate_if_needed(len(serialized.encode("utf-8")))
            with self.path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(serialized)
                stream.flush()
        return event

    def read(
        self,
        limit: int = 1000,
        level: str | None = None,
        search: str = "",
    ) -> list[dict[str, Any]]:
        count = max(1, min(int(limit), 20_000))
        target_level = str(level or "").upper()
        query = str(search or "").casefold()
        files = [self.path] + [
            self.path.with_name(f"{self.path.name}.{index}")
            for index in range(1, self.backups + 1)
        ]
        events = []
        with self._lock:
            for file_path in files:
                if not file_path.is_file():
                    continue
                try:
                    lines = file_path.read_text(encoding="utf-8").splitlines()
                except OSError:
                    continue
                for line in reversed(lines):
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    event_level = str(event.get("level", "")).upper()
                    if target_level == "ERROR":
                        if event_level not in {"ERROR", "CRITICAL"}:
                            continue
                    elif target_level and event_level != target_level:
                        continue
                    searchable = " ".join((
                        str(event.get("message", "")),
                        str(event.get("logger", "")),
                        json.dumps(event.get("context") or {}, ensure_ascii=False, default=str),
                    )).casefold()
                    if query and query not in searchable:
                        continue
                    events.append(event)
                    if len(events) >= count:
                        return events
        return events

    def export_csv(
        self,
        path: str | os.PathLike,
        events: list[dict[str, Any]] | None = None,
    ) -> str:
        destination = Path(path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        rows = self.read(limit=20_000) if events is None else list(events)
        temporary = destination.with_name(destination.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=EVENT_FIELDS, extrasaction="ignore")
                writer.writeheader()
                for event in rows:
                    row = dict(event)
                    row["context"] = json.dumps(row.get("context") or {}, ensure_ascii=False, default=str)
                    writer.writerow({field: row.get(field, "") for field in EVENT_FIELDS})
            temporary.replace(destination)
        finally:
            if temporary.exists():
                temporary.unlink()
        return str(destination)


class EventLogHandler(logging.Handler):
    """Forwards WARNING/ERROR records from Python logging into the local journal."""

    def __init__(self, store: EventLogStore):
        super().__init__(level=logging.WARNING)
        self.store = store

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.exc_info:
                formatter = self.formatter or logging.Formatter()
                message += "\n" + formatter.formatException(record.exc_info)
            self.store.append(
                record.levelname,
                record.name,
                message,
                {"pathname": record.pathname, "lineno": record.lineno},
            )
        except Exception:
            self.handleError(record)
