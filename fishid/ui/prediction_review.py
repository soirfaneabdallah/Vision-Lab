"""Human review of model predictions with preserved source-frame provenance."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QPainter, QPen, QPixmap, QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget, QHeaderView,
)


class BoundingBoxEditor(QWidget):
    """Displays a source frame and lets the reviewer redraw one bounding box."""

    bbox_changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(560, 380)
        self.setMouseTracking(True)
        self._pixmap = QPixmap()
        self._bbox = None
        self._drag_start = None
        self._drag_end = None
        self._scale = 1.0
        self._offset = (0.0, 0.0)

    def set_image(self, path: str, bbox=None):
        self._pixmap = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
        self._bbox = list(bbox) if bbox and len(bbox) == 4 else None
        self._drag_start = self._drag_end = None
        self.update()

    def set_bbox(self, bbox):
        self._bbox = list(bbox) if bbox and len(bbox) == 4 else None
        self.update()

    def bbox(self):
        return list(self._bbox) if self._bbox else None

    def _geometry(self):
        if self._pixmap.isNull():
            return 1.0, 0.0, 0.0, 0, 0
        width, height = self._pixmap.width(), self._pixmap.height()
        scale = min(self.width() / max(width, 1), self.height() / max(height, 1))
        draw_w, draw_h = width * scale, height * scale
        return scale, (self.width() - draw_w) / 2, (self.height() - draw_h) / 2, width, height

    def _to_image(self, point):
        scale, ox, oy, width, height = self._geometry()
        x = min(max((point.x() - ox) / scale, 0), width)
        y = min(max((point.y() - oy) / scale, 0), height)
        return x, y

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#101827"))
        if self._pixmap.isNull():
            painter.setPen(QColor("#AAB8C8"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Image source indisponible")
            return
        scale, ox, oy, width, height = self._geometry()
        draw_w, draw_h = width * scale, height * scale
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(QRectF(ox, oy, draw_w, draw_h), self._pixmap, QRectF(0, 0, width, height))
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#00D084"), 2))
        if self._bbox:
            x1, y1, x2, y2 = self._bbox
            painter.drawRect(QRectF(ox + x1 * scale, oy + y1 * scale,
                                    (x2 - x1) * scale, (y2 - y1) * scale))
        if self._drag_start and self._drag_end:
            painter.setPen(QPen(QColor("#FFB020"), 2, Qt.DashLine))
            rect = QRectF(self._drag_start, self._drag_end).normalized()
            painter.drawRect(rect)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self._pixmap.isNull():
            self._drag_start = event.position()
            self._drag_end = event.position()
            self.update()

    def mouseMoveEvent(self, event):
        if self._drag_start is not None:
            self._drag_end = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._drag_start is None:
            return
        self._drag_end = event.position()
        x1, y1 = self._to_image(self._drag_start)
        x2, y2 = self._to_image(self._drag_end)
        bbox = [int(round(min(x1, x2))), int(round(min(y1, y2))),
                int(round(max(x1, x2))), int(round(max(y1, y2)))]
        self._drag_start = self._drag_end = None
        if bbox[2] - bbox[0] >= 2 and bbox[3] - bbox[1] >= 2:
            self._bbox = bbox
            self.bbox_changed.emit(list(bbox))
        self.update()


class PredictionReviewDialog(QDialog):
    """Review every detection in the active session without overwriting model output."""

    STATUS_LABELS = {
        "correct": "Prédiction correcte",
        "class_error": "Erreur de classe",
        "box_error": "Erreur de boîte",
        "both_error": "Classe et boîte incorrectes",
        "uncertain": "À confirmer / incertain",
        "false_positive": "Faux positif — aucun objet réel",
        "missed_detection": "Objet absent du modèle — ajouté manuellement",
    }

    def __init__(self, parent, detections, output_dir, session_prefix, class_names=None):
        super().__init__(parent)
        self.setWindowTitle("Vérification scientifique des prédictions — Vision Lab")
        self.resize(1250, 790)
        self.setMinimumSize(1000, 650)
        self.output_dir = str(output_dir)
        self.session_prefix = str(session_prefix or "session")
        self.detections = list(detections or [])
        self._current_detection = None
        self._current_frame_path = ""
        self._current_frame_idx = 0
        self._adding_missed = False
        self._reviews = {}
        self.review_path = os.path.join(
            self.output_dir, "reviews", f"{self.session_prefix}_human_review.json"
        )
        self._load_reviews()

        layout = QVBoxLayout(self)
        title = QLabel("Vérification des prédictions du modèle")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        layout.addWidget(title)
        description = QLabel(
            "Chaque ligne correspond à une prédiction enregistrée. Les corrections humaines "
            "sont conservées séparément : les résultats originaux du modèle ne sont jamais écrasés. "
            "Vous pouvez signaler un faux positif, corriger une classe ou une boîte, parcourir "
            "toutes les frames analysées et ajouter les objets manqués par le modèle. "
            "Les frames sources sont conservées dans output/review_frames ; l'espace disque "
            "utilisé augmente avec la durée et la résolution des vidéos."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.summary = QLabel()
        self.summary.setObjectName("muted")
        layout.addWidget(self.summary)

        splitter = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Frame", "Temps (ms)", "Piste", "Classe prédite", "Confiance", "Vérification", "Image"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        for col in (0, 1, 2, 4, 6):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        splitter.addWidget(self.table)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(QLabel("Frames analysées (y compris sans détection)"))
        self.frame_selector = QComboBox()
        self.frame_selector.currentIndexChanged.connect(self._frame_selected)
        right_layout.addWidget(self.frame_selector)
        self.editor = BoundingBoxEditor()
        right_layout.addWidget(self.editor, 1)
        self.editor.bbox_changed.connect(self._bbox_updated)

        self.image_info = QLabel("Sélectionnez une prédiction.")
        self.image_info.setWordWrap(True)
        right_layout.addWidget(self.image_info)

        self._populate_frame_selector()

        right_layout.addWidget(QLabel("Classe de référence humaine"))
        self.class_combo = QComboBox()
        self.class_combo.setEditable(True)
        classes = sorted({str(getattr(d, "class_name", "")) for d in self.detections if getattr(d, "class_name", "")})
        classes.extend(name for name in (class_names or []) if name not in classes)
        self.class_combo.addItems(classes)
        right_layout.addWidget(self.class_combo)

        right_layout.addWidget(QLabel("Évaluation de la prédiction"))
        self.status_combo = QComboBox()
        for key, label in self.STATUS_LABELS.items():
            self.status_combo.addItem(label, key)
        right_layout.addWidget(self.status_combo)

        box_actions = QHBoxLayout()
        self.reset_box_button = QPushButton("Restaurer la boîte du modèle")
        self.reset_box_button.clicked.connect(self._reset_bbox)
        box_actions.addWidget(self.reset_box_button)
        right_layout.addLayout(box_actions)

        self.add_missed_button = QPushButton("Ajouter un objet absent du modèle")
        self.add_missed_button.clicked.connect(self._add_missed_detection)
        right_layout.addWidget(self.add_missed_button)

        self.save_button = QPushButton("Enregistrer la vérification humaine")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self._save_current_review)
        right_layout.addWidget(self.save_button)
        splitter.addWidget(right)
        splitter.setSizes([580, 620])
        layout.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.export_button = QPushButton("Exporter les annotations")
        self.export_button.clicked.connect(self._export_reviews)
        footer.addWidget(self.export_button)
        footer.addStretch()
        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        layout.addLayout(footer)

        self._populate_table()
        if self.table.rowCount():
            self.table.selectRow(0)
        else:
            self.summary.setText("Aucune prédiction : utilisez le sélecteur de frames pour ajouter des objets manqués par le modèle.")

    def _load_reviews(self):
        try:
            with open(self.review_path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
            if isinstance(data, dict):
                self._reviews = data
        except FileNotFoundError:
            self._reviews = {}
        except (OSError, json.JSONDecodeError):
            QMessageBox.warning(
                self, "Historique de revue illisible",
                "Le fichier de corrections est illisible. Les nouvelles vérifications "
                "seront enregistrées dans une nouvelle structure.",
            )
            self._reviews = {}

    def _populate_table(self):
        self.table.setRowCount(len(self.detections))
        for row, detection in enumerate(self.detections):
            prediction_id = str(getattr(detection, "prediction_id", "") or f"row-{row}")
            review = self._reviews.get(prediction_id, {})
            values = [
                str(getattr(detection, "frame_idx", "")),
                str(getattr(detection, "timestamp_ms", "")),
                str(getattr(detection, "track_id", "") or "—"),
                str(getattr(detection, "class_name", "")),
                f"{float(getattr(detection, 'confidence', 0.0)):.1%}",
                self.STATUS_LABELS.get((review.get("human_annotation") or {}).get("status", ""), "Non vérifiée"),
                "Disponible" if os.path.isfile(str(getattr(detection, "source_image_path", "") or "")) else "Absente",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col in (0, 1, 2, 4):
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)
            self.table.item(row, 0).setData(Qt.UserRole, row)
        reviewed = sum(1 for d in self.detections if str(getattr(d, "prediction_id", "")) in self._reviews)
        self.summary.setText(
            f"{len(self.detections)} prédiction(s) · {reviewed} vérifiée(s) · "
            f"{len(self.detections) - reviewed} en attente"
        )
        self.table.itemSelectionChanged.connect(self._selection_changed)

    def _populate_frame_selector(self):
        frames_dir = Path(self.output_dir) / "review_frames" / self.session_prefix
        if not frames_dir.is_dir():
            self.frame_selector.setEnabled(False)
            return
        frames = sorted(frames_dir.glob("frame_*.jpg"))
        for frame_path in frames:
            self.frame_selector.addItem(frame_path.stem, str(frame_path))
        self.frame_selector.setEnabled(bool(frames))
        if frames:
            self._frame_selected(0)

    def _frame_selected(self, index):
        if index < 0:
            return
        path = str(self.frame_selector.itemData(index) or "")
        if not path:
            return
        self._current_frame_path = path
        try:
            self._current_frame_idx = int(Path(path).stem.rsplit("_", 1)[-1])
        except ValueError:
            self._current_frame_idx = 0
        self._current_detection = None
        self.editor.set_image(path, None)
        self.image_info.setText(
            f"Frame {self._current_frame_idx} — dessinez une boîte pour ajouter "
            "un objet absent du modèle."
        )

    def _selection_changed(self):
        self._adding_missed = False
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            self._current_detection = None
            return
        row = selected[0].row()
        if row < 0 or row >= len(self.detections):
            return
        detection = self.detections[row]
        self._current_detection = detection
        original_bbox = list(getattr(detection, "bbox", []) or [])
        image_path = str(getattr(detection, "source_image_path", "") or "")
        self._current_frame_path = image_path
        self._current_frame_idx = int(getattr(detection, "frame_idx", 0))
        if image_path:
            selector_index = self.frame_selector.findData(image_path)
            if selector_index >= 0:
                self.frame_selector.blockSignals(True)
                self.frame_selector.setCurrentIndex(selector_index)
                self.frame_selector.blockSignals(False)
        self.editor.set_image(image_path, original_bbox)
        self.image_info.setText(
            f"Prédiction originale : {getattr(detection, 'class_name', '—')} · "
            f"Confiance : {float(getattr(detection, 'confidence', 0.0)):.1%} · "
            f"Frame : {getattr(detection, 'frame_idx', '—')} · "
            f"Boîte : {original_bbox or 'non disponible'}"
        )
        self.class_combo.setCurrentText(str(getattr(detection, "class_name", "")))
        key = str(getattr(detection, "prediction_id", "") or f"row-{row}")
        review = self._reviews.get(key, {})
        human = review.get("human_annotation") or {}
        if human.get("class_name"):
            self.class_combo.setCurrentText(str(human["class_name"]))
        status_index = self.status_combo.findData(human.get("status", "uncertain"))
        self.status_combo.setCurrentIndex(max(0, status_index))
        if review.get("corrected_bbox"):
            self.editor.set_bbox(review["corrected_bbox"])

    def _bbox_updated(self, bbox):
        self.image_info.setText(self.image_info.text().split(" · Boîte :")[0] + f" · Nouvelle boîte : {bbox}")

    def _reset_bbox(self):
        if self._current_detection is not None:
            self.editor.set_bbox(getattr(self._current_detection, "bbox", None))

    def _add_missed_detection(self):
        """Start a new manual annotation on the currently displayed source frame."""
        detection = self._current_detection
        image_path = self._current_frame_path or str(
            getattr(detection, "source_image_path", "") or ""
        )
        if not image_path or not os.path.isfile(image_path):
            QMessageBox.warning(
                self, "Image source indisponible",
                "Impossible d'ajouter un objet absent : aucune image source n'est disponible.",
            )
            return
        self._adding_missed = True
        self.editor.set_image(image_path, None)
        self.class_combo.setCurrentText("")
        status_index = self.status_combo.findData("missed_detection")
        if status_index >= 0:
            self.status_combo.setCurrentIndex(status_index)
        self.image_info.setText(
            "Nouvel objet absent de la prédiction du modèle. Dessinez sa boîte "
            "englobante sur l'image puis saisissez sa classe de référence."
        )

    def _save_current_review(self):
        detection = self._current_detection
        is_new_missed = self._adding_missed
        if detection is None and not is_new_missed:
            return
        if is_new_missed and detection is None:
            detection = SimpleNamespace(
                frame_idx=self._current_frame_idx,
                timestamp_ms=0,
                source_image_path=self._current_frame_path,
            )

        if is_new_missed:
            new_bbox = self.editor.bbox()
            if not new_bbox:
                QMessageBox.warning(
                    self, "Boîte manquante",
                    "Dessinez d'abord la boîte de l'objet absent sur l'image.",
                )
                return
            prediction_id = (
                f"manual:{self.session_prefix}:{getattr(detection, 'frame_idx', 0)}:"
                f"{datetime.now().strftime('%H%M%S%f')}"
            )
            detection = SimpleNamespace(
                prediction_id=prediction_id,
                frame_idx=int(getattr(detection, "frame_idx", self._current_frame_idx)),
                timestamp_ms=int(getattr(detection, "timestamp_ms", 0)),
                track_id=None,
                class_id=-1,
                class_name="Non détecté par le modèle",
                confidence=0.0,
                bbox=[],
                source_image_path=str(getattr(detection, "source_image_path", self._current_frame_path)),
            )
            self.detections.append(detection)
            self._current_detection = detection
        else:
            prediction_id = str(getattr(detection, "prediction_id", "") or "")
            if not prediction_id:
                QMessageBox.warning(self, "Identifiant manquant", "Cette prédiction ne possède pas d'identifiant stable.")
                return
        corrected_class = self.class_combo.currentText().strip()
        if not corrected_class:
            QMessageBox.warning(self, "Classe manquante", "Saisissez une classe de référence.")
            return
        original_bbox = list(getattr(detection, "bbox", []) or [])
        corrected_bbox = self.editor.bbox() or original_bbox
        status = "missed_detection" if is_new_missed else self.status_combo.currentData()
        self._reviews[prediction_id] = {
            "prediction_id": prediction_id,
            "session_prefix": self.session_prefix,
            "source_image_path": str(getattr(detection, "source_image_path", "") or ""),
            "frame_idx": int(getattr(detection, "frame_idx", 0)),
            "timestamp_ms": int(getattr(detection, "timestamp_ms", 0)),
            "track_id": getattr(detection, "track_id", None),
            "model_prediction": {
                "class_id": int(getattr(detection, "class_id", -1)),
                "class_name": str(getattr(detection, "class_name", "")),
                "confidence": float(getattr(detection, "confidence", 0.0)),
                "bbox": original_bbox,
            },
            "human_annotation": {
                "class_name": corrected_class,
                "bbox": corrected_bbox,
                "status": status,
            },
            "reviewed_at": datetime.now().astimezone().isoformat(),
        }
        try:
            os.makedirs(os.path.dirname(self.review_path), exist_ok=True)
            fd, temporary = tempfile.mkstemp(
                prefix="visionlab_review_", suffix=".tmp",
                dir=os.path.dirname(self.review_path),
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(self._reviews, stream, ensure_ascii=False, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self.review_path)
            finally:
                if os.path.exists(temporary):
                    os.remove(temporary)
        except OSError as exc:
            QMessageBox.critical(self, "Échec de sauvegarde", str(exc))
            return
        row = self.detections.index(detection)
        if is_new_missed:
            self.table.insertRow(row)
            values = [
                str(getattr(detection, "frame_idx", "")),
                str(getattr(detection, "timestamp_ms", "")),
                "—",
                "Non détecté par le modèle",
                "0.0%",
                self.STATUS_LABELS.get(status, "Vérifiée"),
                "Disponible",
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column in (0, 1, 2, 4):
                    cell.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, column, cell)
            self.table.selectRow(row)
            self._adding_missed = False
        else:
            self.table.item(row, 5).setText(self.STATUS_LABELS.get(status, "Vérifiée"))
        reviewed = sum(1 for d in self.detections if str(getattr(d, "prediction_id", "")) in self._reviews)
        self.summary.setText(
            f"{len(self.detections)} prédiction(s) · {reviewed} vérifiée(s) · "
            f"{len(self.detections) - reviewed} en attente"
        )

    def _export_reviews(self):
        if not self._reviews:
            QMessageBox.information(self, "Export", "Aucune vérification humaine à exporter.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter les annotations humaines",
            f"{self.session_prefix}_human_annotations.json", "JSON (*.json)",
        )
        if not path:
            return
        try:
            exportable = {}
            for key, review in self._reviews.items():
                item = dict(review)
                source_path = str(item.pop("source_image_path", "") or "")
                item["source_image"] = Path(source_path).name if source_path else ""
                exportable[key] = item
            Path(path).write_text(
                json.dumps(exportable, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            QMessageBox.information(
                self, "Export terminé",
                f"Annotations exportées sans chemins locaux :\\n{path}",
            )
        except OSError as exc:
            QMessageBox.critical(self, "Erreur d'export", str(exc))
