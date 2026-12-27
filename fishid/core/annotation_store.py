"""Persistent workspace for frame-level and class-organized human annotations."""
from __future__ import annotations
import json, os, re, uuid
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np

ACCEPTED_STATUSES = {"correct", "class_error", "box_error", "both_error", "missed_detection", "false_positive", "deleted"}

def _safe(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip())
    return value.strip("._-")[:80] or "unknown"

class AnnotationStore:
    """Store source frames, XYXY coordinates, YOLO labels and class crops."""
    def __init__(self, output_dir: str):
        self.root = Path(output_dir) / "annotations"
        self.frames_dir = self.root / "frames"
        self.labels_dir = self.root / "labels"
        self.classes_dir = self.root / "classes"
        self.records_path = self.root / "annotations.json"
        self.history_path = self.root / "history.json"
        self.class_map_path = self.root / "classes.json"

    @staticmethod
    def _read_json(path: Path, default):
        try:
            with path.open("r", encoding="utf-8") as stream:
                return json.load(stream)
        except FileNotFoundError:
            return default
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Fichier d'annotations illisible : {path}") from exc

    @staticmethod
    def _atomic_json(path: Path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def _class_ids(self, class_name: str) -> dict:
        # IDs are append-only: adding a new class never renumbers old YOLO labels.
        classes = self._read_json(self.class_map_path, [])
        if not isinstance(classes, list):
            raise ValueError("Le registre des classes est invalide.")
        if class_name not in classes:
            classes.append(class_name)
            self._atomic_json(self.class_map_path, classes)
        return {str(name): index for index, name in enumerate(classes)}

    def save(self, *, session_prefix: str, frame_idx: int, timestamp_ms: int,
             frame: np.ndarray, annotation: dict) -> dict:
        if not isinstance(frame, np.ndarray) or frame.size == 0:
            raise ValueError("La frame source est absente ou invalide.")
        if frame.ndim not in (2, 3):
            raise ValueError("Format de frame non pris en charge.")
        height, width = frame.shape[:2]
        bbox = annotation.get("bbox") or []
        if len(bbox) != 4:
            raise ValueError("Une boîte doit contenir quatre coordonnées XYXY.")
        x1, y1, x2, y2 = map(float, bbox)
        x1, x2 = max(0.0, min(float(width), x1)), max(0.0, min(float(width), x2))
        y1, y2 = max(0.0, min(float(height), y1)), max(0.0, min(float(height), y2))
        if x2 <= x1 or y2 <= y1:
            raise ValueError("La boîte annotée est vide ou hors de l'image.")
        label = str(annotation.get("human_label") or annotation.get("label") or "").strip()
        if not label:
            raise ValueError("Le nom de classe est obligatoire.")

        session = _safe(session_prefix)
        frame_idx = int(frame_idx)
        frame_name = f"frame_{frame_idx:08d}"
        frame_dir = self.frames_dir / session
        frame_dir.mkdir(parents=True, exist_ok=True)
        frame_path = frame_dir / f"{frame_name}.jpg"
        if not frame_path.exists() and not cv2.imwrite(
            str(frame_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95]
        ):
            raise OSError(f"Impossible d'enregistrer la frame : {frame_path}")

        annotation_id = str(annotation.get("id") or annotation.get("prediction_id") or f"manual:{uuid.uuid4().hex}")
        records = self._read_json(self.records_path, {})
        if not isinstance(records, dict):
            raise ValueError("La bibliothèque d'annotations possède un format invalide.")
        previous = records.get(annotation_id)
        revision = int((previous or {}).get("revision", 0)) + 1

        status = str(annotation.get("status") or (
            "corrected" if annotation.get("source") == "prediction" else "missed_detection"
        ))
        if status == "corrected":
            status = "class_error"
        if status not in ACCEPTED_STATUSES:
            status = "missed_detection"
        coords = [round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)]
        record = {
            "annotation_id": annotation_id,
            "revision": revision,
            "prediction_id": annotation.get("prediction_id") or annotation_id,
            "session_prefix": session,
            "frame_idx": frame_idx,
            "timestamp_ms": int(timestamp_ms),
            "frame_width": int(width),
            "frame_height": int(height),
            "bbox": coords,
            "source_image_path": str(frame_path.resolve()),
            "model_prediction": annotation.get("model_prediction"),
            "human_annotation": {
                "class_name": label,
                "bbox": coords,
                "status": status,
                "class_origin": str(annotation.get("class_origin") or "free_text"),
            },
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }

        # Les faux positifs et suppressions restent dans le journal de revue,
        # mais ne deviennent jamais des exemples positifs pour l'entraînement.
        if status not in {"false_positive", "deleted"}:
            class_dir = self.classes_dir / _safe(label)
            class_dir.mkdir(parents=True, exist_ok=True)
            crop_path = class_dir / (
                f"{session}_{frame_name}_{_safe(annotation_id)}_r{revision:06d}.jpg"
            )
            crop = frame[int(y1):int(y2), int(x1):int(x2)]
            if crop.size == 0 or not cv2.imwrite(
                str(crop_path), crop, [cv2.IMWRITE_JPEG_QUALITY, 95]
            ):
                raise OSError(f"Impossible d'enregistrer le recadrage : {crop_path}")
            record["class_crop_path"] = str(crop_path.resolve())
        else:
            record["class_crop_path"] = None

        records[annotation_id] = record
        self._atomic_json(self.records_path, records)
        self._append_history(
            annotation_id=annotation_id,
            action=(status if status in {"false_positive", "deleted"}
                    else ("created" if previous is None else "updated")),
            before=previous,
            after=record,
        )

        frame_records = {
            key: value for key, value in records.items()
            if value.get("session_prefix") == session
            and int(value.get("frame_idx", -1)) == frame_idx
        }
        self._atomic_json(frame_dir / f"{frame_name}.json", frame_records)

        class_ids = self._class_ids(label)
        labels_dir = self.labels_dir / session
        labels_dir.mkdir(parents=True, exist_ok=True)
        lines = []
        for item in sorted(frame_records.values(), key=lambda value: str(value.get("annotation_id", ""))):
            human = item.get("human_annotation") or {}
            name, box = str(human.get("class_name") or ""), human.get("bbox") or []
            if human.get("status") in {"false_positive", "deleted"}:
                continue
            if name not in class_ids or len(box) != 4:
                continue
            ax1, ay1, ax2, ay2 = map(float, box)
            xc, yc = ((ax1 + ax2) / 2 / width, (ay1 + ay2) / 2 / height)
            bw, bh = ((ax2 - ax1) / width, (ay2 - ay1) / height)
            lines.append(f"{class_ids[name]} {xc:.8f} {yc:.8f} {bw:.8f} {bh:.8f}")
        (labels_dir / f"{frame_name}.txt").write_text(
            "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
        )
        return record

    def _append_history(self, *, annotation_id: str, action: str,
                        before: dict | None, after: dict) -> None:
        """Ajoute un événement immuable avec les états avant/après de l'annotation."""
        history = self._read_json(self.history_path, [])
        if not isinstance(history, list):
            raise ValueError("Le journal des annotations possède un format invalide.")
        previous_events = [
            item for item in history
            if isinstance(item, dict)
            and str(item.get("annotation_id")) == str(annotation_id)
            and isinstance(item.get("after"), dict)
        ]
        previous_event = previous_events[-1] if previous_events else None
        if before is None:
            undo_stack, redo_stack = [], []
        else:
            if previous_event and isinstance(previous_event.get("undo_stack"), list):
                undo_stack = list(previous_event.get("undo_stack") or [])
            else:
                undo_stack = [int(item.get("revision", 0)) for item in previous_events[:-1]]
            undo_stack.append(int(before.get("revision", 0)))
            redo_stack = []
        history.append({
            "event_id": uuid.uuid4().hex,
            "annotation_id": str(annotation_id),
            "revision": int(after.get("revision", 1)),
            "action": str(action),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "before": before,
            "after": after,
            "undo_stack": undo_stack,
            "redo_stack": redo_stack,
        })
        self._atomic_json(self.history_path, history)

    def restore_revision(self, annotation_id: str, revision: int) -> dict:
        """Restaure une ancienne révision comme une nouvelle révision traçable.

        L'historique reste append-only : aucune entrée n'est effacée et la
        restauration reçoit un nouveau numéro de révision. Les fichiers
        dérivés (recadrage, manifeste de frame et étiquette YOLO) sont régénérés
        via save(), comme lors d'une correction normale.
        """
        target_id = str(annotation_id)
        target_revision = int(revision)
        if target_revision < 1:
            raise ValueError("Le numéro de révision doit être positif.")

        event = next(
            (
                item for item in self.load_history(target_id)
                if int(item.get("revision", -1)) == target_revision
                and isinstance(item.get("after"), dict)
            ),
            None,
        )
        if event is None:
            raise KeyError(
                f"Révision {target_revision} introuvable pour l'annotation {target_id}."
            )

        snapshot = event["after"]
        frame_path = Path(str(snapshot.get("source_image_path") or ""))
        if not frame_path.is_file():
            raise FileNotFoundError(
                f"Frame source indisponible pour restaurer l'annotation : {frame_path}"
            )
        frame = cv2.imread(str(frame_path), cv2.IMREAD_UNCHANGED)
        if frame is None or frame.size == 0:
            raise OSError(f"Impossible de relire la frame source : {frame_path}")

        human = snapshot.get("human_annotation") or {}
        label = str(human.get("class_name") or "").strip()
        bbox = human.get("bbox") or snapshot.get("bbox") or []
        if not label or len(bbox) != 4:
            raise ValueError("La révision ciblée ne contient pas une annotation restaurable.")

        restored = self.save(
            session_prefix=str(snapshot.get("session_prefix") or "unknown"),
            frame_idx=int(snapshot.get("frame_idx", 0)),
            timestamp_ms=int(snapshot.get("timestamp_ms", 0)),
            frame=frame,
            annotation={
                "id": target_id,
                "prediction_id": snapshot.get("prediction_id") or target_id,
                "bbox": bbox,
                "label": label,
                "human_label": label,
                "class_origin": human.get("class_origin") or "free_text",
                "source": "prediction" if snapshot.get("model_prediction") is not None else "human",
                "model_prediction": snapshot.get("model_prediction"),
                "status": human.get("status") or "correct",
            },
        )
        # save() conserve l'historique et incrémente automatiquement revision.
        history = self._read_json(self.history_path, [])
        if history:
            history[-1]["action"] = "restored"
            history[-1]["restored_from_revision"] = target_revision
            self._atomic_json(self.history_path, history)
        return restored


    def _record_history_operation(
        self, annotation_id: str, action: str, target_revision: int,
        undo_stack: list[int], redo_stack: list[int],
    ) -> None:
        history = self._read_json(self.history_path, [])
        if not history or str(history[-1].get("annotation_id")) != str(annotation_id):
            raise ValueError("Impossible de finaliser l'opération d'historique.")
        history[-1]["action"] = action
        history[-1]["operation_target_revision"] = int(target_revision)
        history[-1]["undo_stack"] = [int(value) for value in undo_stack]
        history[-1]["redo_stack"] = [int(value) for value in redo_stack]
        self._atomic_json(self.history_path, history)

    def undo(self, annotation_id: str) -> dict:
        """Annule la dernière correction sans supprimer aucune révision."""
        events = self.load_history(annotation_id)
        if not events:
            raise KeyError(f"Aucun historique pour l'annotation {annotation_id}.")
        latest = events[-1]
        if isinstance(latest.get("undo_stack"), list):
            undo_stack = list(latest.get("undo_stack") or [])
        else:
            undo_stack = [int(item.get("revision", 0)) for item in events[:-1]]
        redo_stack = list(latest.get("redo_stack") or [])
        if not undo_stack:
            raise ValueError("Aucune correction précédente à annuler.")
        target_revision = int(undo_stack.pop())
        current_revision = int(latest.get("revision", 0))
        redo_stack.append(current_revision)
        restored = self.restore_revision(annotation_id, target_revision)
        self._record_history_operation(
            annotation_id, "undo", target_revision, undo_stack, redo_stack,
        )
        return restored

    def redo(self, annotation_id: str) -> dict:
        """Rétablit une correction précédemment annulée."""
        events = self.load_history(annotation_id)
        if not events:
            raise KeyError(f"Aucun historique pour l'annotation {annotation_id}.")
        latest = events[-1]
        undo_stack = list(latest.get("undo_stack") or [])
        redo_stack = list(latest.get("redo_stack") or [])
        if not redo_stack:
            raise ValueError("Aucune correction à rétablir.")
        target_revision = int(redo_stack.pop())
        current_revision = int(latest.get("revision", 0))
        undo_stack.append(current_revision)
        restored = self.restore_revision(annotation_id, target_revision)
        self._record_history_operation(
            annotation_id, "redo", target_revision, undo_stack, redo_stack,
        )
        return restored

    def load_history(self, annotation_id: str | None = None) -> list:
        """Retourne le journal complet ou les révisions d'une annotation."""
        history = self._read_json(self.history_path, [])
        if not isinstance(history, list):
            raise ValueError("Le journal des annotations possède un format invalide.")
        if annotation_id is None:
            return history
        target = str(annotation_id)
        return [event for event in history
                if isinstance(event, dict)
                and str(event.get("annotation_id")) == target]

    def load_records(self) -> dict:
        records = self._read_json(self.records_path, {})
        if not isinstance(records, dict):
            raise ValueError("La bibliothèque d'annotations possède un format invalide.")
        return records
