"""Persistance robuste de l'historique des sessions FishID."""
from __future__ import annotations
import os, json, datetime, shutil, tempfile
from pathlib import Path

HISTORY_DIR = "history"
HISTORY_FILE = "session_history.json"


class SessionHistory:
    """Historique JSON avec écriture atomique et récupération des fichiers invalides."""
    def __init__(self, base_path="."):
        self.base_path = str(base_path)
        self.history_path = os.path.join(self.base_path, HISTORY_DIR, HISTORY_FILE)
        os.makedirs(os.path.dirname(self.history_path), exist_ok=True)

    def load(self) -> list:
        if not os.path.exists(self.history_path):
            return []
        try:
            with open(self.history_path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            # Conserver le fichier défectueux pour diagnostic, sans bloquer l'application.
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup = self.history_path + f".corrupt_{stamp}"
            try: shutil.copy2(self.history_path, backup)
            except OSError: pass
            return []

    def save(self, entry: dict):
        history = self.load()
        source_session_id = str(entry.get("source_session_id") or "")
        replaced = False
        if source_session_id:
            for index, existing in enumerate(history):
                if (
                    isinstance(existing, dict)
                    and str(existing.get("source_session_id") or "") == source_session_id
                ):
                    entry["session_id"] = existing.get("session_id", entry.get("session_id"))
                    entry["images_dir"] = existing.get("images_dir", entry.get("images_dir"))
                    history[index] = entry
                    replaced = True
                    break
        if not replaced:
            history.append(entry)
        directory = os.path.dirname(self.history_path)
        fd, temp_path = tempfile.mkstemp(prefix="fishid_history_", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(history, stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, self.history_path)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def delete(self, session_id: str) -> bool:
        history = self.load()
        kept = [item for item in history if item.get("session_id") != session_id]
        if len(kept) == len(history): return False
        directory = os.path.dirname(self.history_path)
        fd, temp_path = tempfile.mkstemp(prefix="fishid_history_", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(kept, stream, indent=2, ensure_ascii=False)
            os.replace(temp_path, self.history_path)
        finally:
            if os.path.exists(temp_path): os.remove(temp_path)
        return True

    def add_session(
        self,
        video_name,
        stats,
        best_images: dict,
        source_session_id: str | None = None,
        mode: str | None = None,
    ):
        now = datetime.datetime.now()
        raw_mode = mode if mode is not None else getattr(self, "mode", "fish")
        normalized_mode = str(raw_mode or "fish").strip().lower()
        normalized_mode = (
            "waste"
            if normalized_mode in {"waste", "dechet", "dechets", "déchet", "déchets"}
            else "fish"
        )
        existing = None
        if source_session_id:
            existing = next(
                (
                    item for item in self.load()
                    if isinstance(item, dict)
                    and str(item.get("source_session_id") or "") == str(source_session_id)
                ),
                None,
            )
        session_id = (
            str(existing.get("session_id"))
            if existing and existing.get("session_id")
            else now.strftime("%Y%m%d_%H%M%S_%f")
        )
        images_dir = (
            str(existing.get("images_dir"))
            if existing and existing.get("images_dir")
            else os.path.join(self.base_path, HISTORY_DIR, "images", session_id)
        )
        os.makedirs(images_dir, exist_ok=True)
        for class_name, img_path in (best_images or {}).items():
            if os.path.exists(img_path):
                safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(class_name))
                ext = os.path.splitext(img_path)[1].lower() or ".jpg"
                try: shutil.copy2(img_path, os.path.join(images_dir, f"{safe_name}{ext}"))
                except OSError: pass
        entry = {
            "session_id": session_id, "date": now.isoformat(),
            "video_name": str(video_name), "mode": normalized_mode,
            "stats": {
                "total_detections": int(stats.get("total", 0)),
                "species_count": int(stats.get("species", 0)),
                "anomalies": int(stats.get("anomalies", 0)),
                "duration": str(stats.get("duration", "")),
                "shannon": float(stats.get("shannon", 0.0)),
                "simpson": float(stats.get("simpson", 0.0)),
                "pielou": float(stats.get("pielou", 0.0)),
                "species_list": stats.get("species_list", [])
            }, "images_dir": images_dir
        }
        if source_session_id:
            entry["source_session_id"] = str(source_session_id)
        self.save(entry)
        return entry
