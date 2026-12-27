"""Vision Lab — visualiseur vidéo professionnel.

Le zoom et le déplacement sont exclusivement des transformations d'affichage.
Les frames NumPy transmises au pipeline de détection restent inchangées.

Le visualiseur utilise la palette Qt (QPalette) plutôt que des couleurs fixes :
les surfaces, textes, contrôles et écrans d'attente suivent ainsi les thèmes
clair/sombre appliqués à l'application.
"""
from __future__ import annotations

import cv2
import numpy as np

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QResizeEvent,
    QShortcut,
    QWheelEvent,
    QFont,
    QFontMetrics,
)
from PySide6.QtWidgets import (
    QFrame,
    QDialog,
    QDialogButtonBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QInputDialog,
    QLineEdit,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class _VideoCanvas(QWidget):
    """Surface de rendu avec zoom ancré sur le pointeur et panoramique borné."""

    zoom_changed = Signal(float)
    annotation_created = Signal(dict)
    annotation_updated = Signal(dict)
    annotation_edit_requested = Signal(int)
    annotation_selected = Signal(int)

    MIN_ZOOM = 0.10
    MAX_ZOOM = 5.00

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("videoCanvas")
        self.setMinimumSize(320, 220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)

        self._pixmap: QPixmap | None = None
        # 1.0 signifie « ajuster à la fenêtre » ; les valeurs inférieures
        # permettent notamment d'atteindre l'échelle native d'une petite image.
        self._zoom = 1.0
        self._fit_mode = True
        self._pan = QPointF(0.0, 0.0)
        self._dragging = False
        self._last_mouse = QPointF()
        self._empty_message = "Aucune source vidéo"
        self._source_label = "EN ATTENTE"
        self._fps_label = ""
        self._end_screen = False
        self._annotation_mode = False
        self._annotation_boxes: list[dict] = []
        self._drawing_start: QPointF | None = None
        self._drawing_current: QPointF | None = None
        self._selected_annotation = -1
        self._drag_action: str | None = None
        self._drag_handle: str | None = None
        self._drag_origin: QPointF | None = None
        self._drag_original_bbox: list[float] | None = None
        # Cycle de sélection pour accéder aux objets superposés.
        self._overlap_cycle_point: QPointF | None = None
        self._overlap_cycle_signature: tuple | None = None
        self._overlap_cycle_index = -1

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def pixmap(self) -> QPixmap | None:
        return self._pixmap

    @property
    def has_frame(self) -> bool:
        return self._pixmap is not None and not self._pixmap.isNull()

    def set_pixmap(self, pixmap: QPixmap):
        """Définit l'image à afficher sans modifier la frame source."""
        if pixmap is None or pixmap.isNull():
            return

        self._pixmap = pixmap
        self._end_screen = False
        # Les rectangles sont liés à une frame : ne jamais les reporter sur
        # la frame suivante. Les prédictions correspondantes sont réinjectées
        # après l'émission de detections_updated.
        self._annotation_boxes.clear()
        self._selected_annotation = -1
        self._drawing_start = None
        self._drawing_current = None
        if self._fit_mode:
            self._pan = QPointF(0.0, 0.0)
        else:
            self._clamp_pan()
        self._update_cursor()
        self.update()

    def set_empty_message(self, message: str):
        self._empty_message = str(message)
        self._end_screen = False
        self.update()

    def show_end_screen(self):
        """Affiche un écran de fin de transmission dans le canvas existant."""
        self._pixmap = None
        self._end_screen = True
        self._zoom = 1.0
        self._fit_mode = True
        self._pan = QPointF(0.0, 0.0)
        self._dragging = False
        self._source_label = "TRANSMISSION TERMINÉE"
        self._fps_label = ""
        self._update_cursor()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def clear_end_screen(self, message: str = "Aucune source vidéo"):
        """Revient à l'état d'attente normal, prêt pour une nouvelle source."""
        self._end_screen = False
        self._pixmap = None
        self._empty_message = str(message)
        self._zoom = 1.0
        self._fit_mode = True
        self._pan = QPointF(0.0, 0.0)
        self._dragging = False
        self._source_label = "EN ATTENTE"
        self._fps_label = ""
        self._update_cursor()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def set_source_status(self, text: str, fps: str = ""):
        self._source_label = str(text).upper()
        self._fps_label = str(fps)
        self.update()

    def _fit_scale(self) -> float:
        if not self.has_frame:
            return 1.0
        image_width = self._pixmap.width()
        image_height = self._pixmap.height()
        if image_width <= 0 or image_height <= 0:
            return 1.0
        return max(
            0.001,
            min(self.width() / image_width, self.height() / image_height),
        )

    def _base_origin(self, scale: float) -> QPointF:
        if not self.has_frame:
            return QPointF(0.0, 0.0)
        x = (self.width() - self._pixmap.width() * scale) / 2.0
        y = (self.height() - self._pixmap.height() * scale) / 2.0
        return QPointF(x, y)

    def _image_origin(self, scale: float) -> QPointF:
        return self._base_origin(scale) + self._pan

    def _clamp_pan(self):
        """Empêche de déplacer complètement l'image hors de la zone visible."""
        if not self.has_frame:
            self._pan = QPointF(0.0, 0.0)
            return

        scale = self._fit_scale() * self._zoom
        displayed_width = self._pixmap.width() * scale
        displayed_height = self._pixmap.height() * scale

        x = self._pan.x()
        y = self._pan.y()

        if displayed_width <= self.width():
            x = 0.0
        else:
            x = min(0.0, max(self.width() - displayed_width, x))

        if displayed_height <= self.height():
            y = 0.0
        else:
            y = min(0.0, max(self.height() - displayed_height, y))

        self._pan = QPointF(x, y)

    def set_zoom(self, value: float, anchor: QPointF | None = None):
        """Change le zoom en conservant le point situé sous l'ancre."""
        value = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(value)))
        if abs(value - self._zoom) < 1e-4:
            return

        if anchor is None:
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)

        old_zoom = self._zoom
        if self.has_frame:
            base_scale = self._fit_scale()
            old_scale = base_scale * old_zoom
            new_scale = base_scale * value
            if old_scale > 0.0:
                image_point = (anchor - self._image_origin(old_scale)) / old_scale
                self._pan = (
                    anchor
                    - image_point * new_scale
                    - self._base_origin(new_scale)
                )

        self._zoom = value
        self._fit_mode = abs(value - 1.0) < 1e-4
        if self._fit_mode:
            self._pan = QPointF(0.0, 0.0)
        else:
            self._clamp_pan()

        self._update_cursor()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def zoom_in(self):
        self.set_zoom(self._zoom * 1.20)

    def zoom_out(self):
        self.set_zoom(self._zoom / 1.20)

    def set_native_scale(self):
        """Affiche, dans la limite du zoom disponible, un pixel par pixel écran."""
        if not self.has_frame:
            return
        fit_scale = self._fit_scale()
        if fit_scale > 0.0:
            self.set_zoom(1.0 / fit_scale)

    def reset_view(self):
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._fit_mode = True
        self._dragging = False
        self._update_cursor()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def _update_cursor(self):
        if self._dragging:
            self.setCursor(Qt.ClosedHandCursor)
        elif self.has_frame and self._zoom > 1.001:
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    @staticmethod
    def _palette_color(palette: QPalette, role, group=None) -> QColor:
        if group is None:
            return palette.color(role)
        return palette.color(group, role)

    def set_annotation_mode(self, enabled: bool):
        self._annotation_mode = bool(enabled)
        self._drawing_start = None
        self._drawing_current = None
        self._drag_action = None
        self._drag_handle = None
        self._drag_origin = None
        self._drag_original_bbox = None
        self.setCursor(Qt.CrossCursor if self._annotation_mode else Qt.ArrowCursor)
        self.update()

    def set_detection_overlays(self, detections):
        """Affiche les prédictions et corrections humaines de la frame courante."""
        selected_keys = set()
        if 0 <= self._selected_annotation < len(self._annotation_boxes):
            selected = self._annotation_boxes[self._selected_annotation]
            for key in (selected.get("id"), selected.get("prediction_id")):
                if key:
                    selected_keys.add(str(key))
        self._annotation_boxes = []
        for detection in detections or []:
            get_value = detection.get if isinstance(detection, dict) else (
                lambda name, default=None: getattr(detection, name, default)
            )
            bbox = list(get_value("bbox", []) or [])
            if len(bbox) != 4:
                continue
            try:
                bbox = [float(value) for value in bbox]
                confidence_value = get_value("confidence", 0.0)
                confidence = float(confidence_value) if confidence_value is not None else 0.0
            except (TypeError, ValueError, OverflowError):
                continue
            class_name = str(
                get_value("class_name", "")
                or get_value("human_label", "")
                or get_value("label", "Objet")
            )
            prediction_id = str(get_value("prediction_id", "") or "")
            source = str(get_value("source", "prediction") or "prediction")
            model_prediction = get_value("model_prediction", None)
            if not isinstance(model_prediction, dict):
                model_prediction = {
                    "class_id": get_value("class_id", -1),
                    "class_name": class_name,
                    "confidence": confidence,
                    "bbox": list(bbox),
                }
            try:
                class_id = int(model_prediction.get("class_id", get_value("class_id", -1)))
            except (TypeError, ValueError, OverflowError):
                class_id = -1
            original_label = str(get_value("original_label", "") or "")
            if not original_label:
                original_class = str(model_prediction.get("class_name") or class_name)
                original_label = f"{original_class} {confidence:.0%}"
            item = {
                "id": str(get_value("id", "") or get_value("annotation_id", "") or prediction_id),
                "bbox": bbox,
                "label": class_name,
                "original_label": original_label,
                "confidence": confidence,
                "prediction_id": prediction_id,
                "frame_idx": int(get_value("frame_idx", 0) or 0),
                "timestamp_ms": int(get_value("timestamp_ms", 0) or 0),
                "frame_width": int(get_value("frame_width", 0) or 0),
                "frame_height": int(get_value("frame_height", 0) or 0),
                "source_image_path": str(get_value("source_image_path", "") or ""),
                "source": source,
                "status": str(get_value("status", "") or ""),
                "human_label": str(get_value("human_label", "") or ""),
                "class_origin": str(get_value("class_origin", "") or ""),
                "model_prediction": dict(model_prediction),
            }
            self._annotation_boxes.append(item)
        self._selected_annotation = -1
        if selected_keys:
            for index, item in enumerate(self._annotation_boxes):
                current_keys = {
                    str(value) for value in (item.get("id"), item.get("prediction_id"))
                    if value
                }
                if selected_keys.intersection(current_keys):
                    self._selected_annotation = index
                    break
        self.update()

    def add_manual_annotation(self, annotation: dict):
        item = dict(annotation)
        item["source"] = "human"
        self._annotation_boxes.append(item)
        self._selected_annotation = len(self._annotation_boxes) - 1
        self.update()

    def update_annotation_label(self, index: int, label: str):
        if 0 <= index < len(self._annotation_boxes):
            self._annotation_boxes[index]["label"] = str(label)
            self._annotation_boxes[index]["human_label"] = str(label)
            self.update()
            return dict(self._annotation_boxes[index])
        return None

    def _widget_to_image(self, point: QPointF) -> QPointF | None:
        if not self.has_frame:
            return None
        scale = self._fit_scale() * self._zoom
        if scale <= 0:
            return None
        image_point = (point - self._image_origin(scale)) / scale
        if not (0 <= image_point.x() < self._pixmap.width()
                and 0 <= image_point.y() < self._pixmap.height()):
            return None
        return image_point

    def _widget_to_image_unbounded(self, point: QPointF) -> QPointF | None:
        """Convertit même hors de l'image : indispensable pendant un glissement."""
        if not self.has_frame:
            return None
        scale = self._fit_scale() * self._zoom
        if scale <= 0:
            return None
        return (point - self._image_origin(scale)) / scale

    def _annotation_indices_at(self, point: QPointF) -> list[int]:
        """Toutes les boîtes sous le pointeur, de la plus haute à la plus basse."""
        image_point = self._widget_to_image(point)
        if image_point is None:
            return []
        hits = []
        for index in range(len(self._annotation_boxes) - 1, -1, -1):
            if self._annotation_boxes[index].get("status") in {"deleted", "false_positive"}:
                continue
            bbox = self._annotation_boxes[index].get("bbox", [])
            if len(bbox) != 4:
                continue
            x1, y1, x2, y2 = map(float, bbox)
            if min(x1, x2) <= image_point.x() <= max(x1, x2) and min(y1, y2) <= image_point.y() <= max(y1, y2):
                hits.append(index)
        return hits

    def _annotation_at(self, point: QPointF) -> int:
        hits = self._annotation_indices_at(point)
        return hits[0] if hits else -1

    def _choose_overlapping_annotation(self, point: QPointF, hits: list[int]) -> int:
        """Un clic sélectionne la boîte du dessus ; les clics suivants parcourent les couches."""
        signature = tuple(
            str(self._annotation_boxes[i].get("id") or
                self._annotation_boxes[i].get("prediction_id") or i)
            for i in hits
        )
        same_spot = (
            self._overlap_cycle_point is not None
            and (point - self._overlap_cycle_point).manhattanLength() <= 6.0
            and signature == self._overlap_cycle_signature
        )
        if same_spot and len(hits) > 1:
            self._overlap_cycle_index = (self._overlap_cycle_index + 1) % len(hits)
        else:
            self._overlap_cycle_index = 0
        self._overlap_cycle_point = QPointF(point)
        self._overlap_cycle_signature = signature
        return hits[self._overlap_cycle_index]

    def _handle_at(self, point: QPointF, index: int | None = None) -> str | None:
        """Détecte les poignées en pixels écran, y compris sur les bords de l'image."""
        index = self._selected_annotation if index is None else index
        if not (0 <= index < len(self._annotation_boxes)):
            return None
        if self._annotation_boxes[index].get("status") in {"deleted", "false_positive"}:
            return None
        scale = self._fit_scale() * self._zoom
        if scale <= 0:
            return None
        x1, y1, x2, y2 = map(float, self._annotation_boxes[index]["bbox"])
        left, right = sorted((x1, x2))
        top, bottom = sorted((y1, y2))
        origin = self._image_origin(scale)
        handles = {
            "nw": (left, top), "n": ((left + right) / 2, top),
            "ne": (right, top), "e": (right, (top + bottom) / 2),
            "se": (right, bottom), "s": ((left + right) / 2, bottom),
            "sw": (left, bottom), "w": (left, (top + bottom) / 2),
        }
        # Distance euclidienne dans le repère écran : la zone de clic reste
        # confortable quelle que soit la résolution ou le niveau de zoom.
        candidates = []
        for name, (hx, hy) in handles.items():
            screen = QPointF(origin.x() + hx * scale, origin.y() + hy * scale)
            distance = (point - screen).manhattanLength()
            if abs(point.x() - screen.x()) <= 18.0 and abs(point.y() - screen.y()) <= 18.0:
                candidates.append((distance, name))
        return min(candidates)[1] if candidates else None

    def _set_bbox_from_drag(self, point: QPointF):
        """Applique un déplacement ou un redimensionnement en coordonnées image."""
        if not (0 <= self._selected_annotation < len(self._annotation_boxes)):
            return
        if self._drag_origin is None or self._drag_original_bbox is None:
            return
        item = self._annotation_boxes[self._selected_annotation]
        ox1, oy1, ox2, oy2 = self._drag_original_bbox
        dx, dy = point.x() - self._drag_origin.x(), point.y() - self._drag_origin.y()
        width, height = self._pixmap.width(), self._pixmap.height()
        minimum = 3.0

        if self._drag_action == "move":
            box_w, box_h = ox2 - ox1, oy2 - oy1
            nx1 = min(max(0.0, ox1 + dx), max(0.0, width - box_w))
            ny1 = min(max(0.0, oy1 + dy), max(0.0, height - box_h))
            item["bbox"] = [nx1, ny1, nx1 + box_w, ny1 + box_h]
            return

        x1, y1, x2, y2 = ox1, oy1, ox2, oy2
        handle = self._drag_handle or ""
        if "w" in handle:
            x1 = min(max(0.0, ox1 + dx), ox2 - minimum)
        if "e" in handle:
            x2 = max(min(float(width), ox2 + dx), ox1 + minimum)
        if "n" in handle:
            y1 = min(max(0.0, oy1 + dy), oy2 - minimum)
        if "s" in handle:
            y2 = max(min(float(height), oy2 + dy), oy1 + minimum)
        item["bbox"] = [x1, y1, x2, y2]

    def _delete_selected_annotation(self):
        index = self._selected_annotation
        if not (0 <= index < len(self._annotation_boxes)):
            return False
        item = self._annotation_boxes[index]
        if item.get("status") in {"deleted", "false_positive"}:
            return False
        item["status"] = "false_positive" if item.get("source") == "prediction" else "deleted"
        self._selected_annotation = index
        self._drag_action = None
        self._drag_handle = None
        self._drag_origin = None
        self._drag_original_bbox = None
        self.annotation_selected.emit(index)
        self.annotation_updated.emit(dict(item))
        self.update()
        return True

    def _draw_annotation_overlays(self, painter: QPainter, scale: float, origin: QPointF):
        painter.save()
        painter.setClipRect(self.rect())
        for index, item in enumerate(self._annotation_boxes):
            if item.get("status") in {"deleted", "false_positive"}:
                continue
            x1, y1, x2, y2 = item["bbox"]
            rect = QRectF(
                origin.x() + min(x1, x2) * scale,
                origin.y() + min(y1, y2) * scale,
                abs(x2 - x1) * scale,
                abs(y2 - y1) * scale,
            )
            selected = index == self._selected_annotation
            color = QColor("#F59E0B") if item.get("source") == "human" else QColor("#22C55E")
            pen = QPen(color, 2.5 if selected else 1.8)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect)
            label = str(item.get("label", "Objet"))
            if item.get("source") == "prediction" and item.get("confidence") is not None:
                label = f"{label} · {float(item['confidence']):.0%}"
            font = painter.font()
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            metrics = QFontMetrics(font)
            tag_width = min(max(52, metrics.horizontalAdvance(label) + 12), max(52, self.width() - 20))
            tag_height = metrics.height() + 7
            tag = QRectF(rect.left(), max(2.0, rect.top() - tag_height), tag_width, tag_height)
            if item.get("source") == "prediction" and item.get("human_label"):
                original_width = metrics.horizontalAdvance(str(item.get("original_label", label))) + 14
                cover = QRectF(tag.left(), tag.top(), max(tag_width, original_width), tag.height())
                painter.fillRect(cover, color)
            else:
                painter.fillRect(tag, color)
            painter.setPen(QColor("#111827"))
            painter.drawText(tag.adjusted(6, 0, -5, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

            if selected:
                painter.setPen(QPen(QColor("#FFFFFF"), 1))
                painter.setBrush(color)
                handle_size = 12.0
                points = [
                    (rect.left(), rect.top()), (rect.center().x(), rect.top()),
                    (rect.right(), rect.top()), (rect.right(), rect.center().y()),
                    (rect.right(), rect.bottom()), (rect.center().x(), rect.bottom()),
                    (rect.left(), rect.bottom()), (rect.left(), rect.center().y()),
                ]
                for hx, hy in points:
                    painter.drawRect(QRectF(
                        hx - handle_size / 2, hy - handle_size / 2,
                        handle_size, handle_size,
                    ))

        if self._drawing_start is not None and self._drawing_current is not None:
            a = self._drawing_start
            b = self._drawing_current
            preview = QRectF(a, b).normalized()
            pen = QPen(QColor("#F59E0B"), 2, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(
                origin.x() + preview.left() * scale,
                origin.y() + preview.top() * scale,
                preview.width() * scale,
                preview.height() * scale,
            ))
        painter.restore()

    def _draw_end_screen(self, painter: QPainter):
        """Écran de fin responsive, dessiné avec les couleurs du thème courant."""
        palette = self.palette()
        background = palette.color(QPalette.Base)
        card_color = palette.color(QPalette.Window)
        text_color = palette.color(QPalette.WindowText)
        muted_color = palette.color(QPalette.Disabled, QPalette.WindowText)
        border_color = palette.color(QPalette.Mid)
        accent_color = palette.color(QPalette.Highlight)
        accent_text = palette.color(QPalette.HighlightedText)

        painter.fillRect(self.rect(), background)

        width = min(540, max(220, self.width() - 36))
        height = min(228, max(150, self.height() - 28))
        card = QRect(0, 0, int(width), int(height))
        card.moveCenter(self.rect().center())

        painter.setPen(QPen(border_color, 1))
        painter.setBrush(card_color)
        painter.drawRoundedRect(card, 16, 16)

        center_x = card.center().x()
        icon_center_y = card.top() + 48
        icon_radius = 21

        painter.setPen(Qt.NoPen)
        painter.setBrush(accent_color)
        painter.drawEllipse(
            QPointF(center_x, icon_center_y), icon_radius, icon_radius
        )

        check_pen = QPen(accent_text, 2.8)
        check_pen.setCapStyle(Qt.RoundCap)
        check_pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(check_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(
            QPointF(center_x - 9, icon_center_y + 1),
            QPointF(center_x - 2, icon_center_y + 8),
        )
        painter.drawLine(
            QPointF(center_x - 2, icon_center_y + 8),
            QPointF(center_x + 11, icon_center_y - 7),
        )

        title_font = QFont(self.font())
        title_font.setPointSize(max(10, min(15, title_font.pointSize() + 2)))
        title_font.setWeight(QFont.DemiBold)
        painter.setFont(title_font)
        painter.setPen(text_color)
        title_rect = QRect(
            card.left() + 16,
            card.top() + 76,
            card.width() - 32,
            32,
        )
        painter.drawText(
            title_rect,
            Qt.AlignHCenter | Qt.AlignVCenter | Qt.TextWordWrap,
            "Transmission terminée",
        )

        body_font = QFont(self.font())
        body_font.setPointSize(max(8, min(10, body_font.pointSize())))
        painter.setFont(body_font)
        painter.setPen(muted_color)
        body_top = title_rect.bottom() + 4
        body_rect = QRect(
            card.left() + 18,
            body_top,
            card.width() - 36,
            max(24, card.bottom() - body_top - 12),
        )
        message = (
            "La caméra du smartphone a été déconnectée.\n"
            "Vous pouvez démarrer une nouvelle transmission."
        )
        painter.drawText(
            body_rect,
            Qt.AlignHCenter | Qt.AlignVCenter | Qt.TextWordWrap,
            message,
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        palette = self.palette()
        background = palette.color(QPalette.Base)
        text_color = palette.color(QPalette.Text)
        muted_color = palette.color(QPalette.Disabled, QPalette.Text)

        if self._end_screen:
            self._draw_end_screen(painter)
            painter.end()
            return

        painter.fillRect(self.rect(), background)

        if not self.has_frame:
            # L'état d'attente reste visible uniquement lorsqu'aucune frame
            # n'est affichée. Dès qu'une vidéo fournit une image, ce badge
            # disparaît pour ne pas masquer inutilement le contenu.
            waiting_font = QFont(self.font())
            waiting_font.setPointSize(8)
            waiting_font.setWeight(QFont.DemiBold)
            painter.setFont(waiting_font)
            waiting_metrics = QFontMetrics(waiting_font)
            waiting_text = "●  EN ATTENTE"
            waiting_width = waiting_metrics.horizontalAdvance(waiting_text) + 22
            waiting_rect = self.rect().adjusted(14, 14, -14, -14)
            waiting_rect.setWidth(min(waiting_width, max(0, self.width() - 28)))
            waiting_rect.setHeight(29)
            waiting_background = palette.color(QPalette.Window)
            waiting_background.setAlpha(226)
            painter.setPen(QPen(palette.color(QPalette.Mid), 1))
            painter.setBrush(waiting_background)
            painter.drawRoundedRect(waiting_rect, 7, 7)
            painter.setPen(palette.color(QPalette.WindowText))
            painter.drawText(waiting_rect, Qt.AlignCenter, waiting_text)

            painter.setPen(muted_color)
            title_font = QFont(self.font())
            title_font.setPointSize(max(10, min(13, title_font.pointSize() + 1)))
            title_font.setWeight(QFont.DemiBold)
            painter.setFont(title_font)
            painter.drawText(
                self.rect().adjusted(20, 48, -20, -20),
                Qt.AlignCenter | Qt.TextWordWrap,
                self._empty_message,
            )
            painter.end()
            return

        scale = self._fit_scale() * self._zoom
        origin = self._image_origin(scale)
        target = self._pixmap.rect()
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawPixmap(
            int(round(origin.x())),
            int(round(origin.y())),
            int(round(target.width() * scale)),
            int(round(target.height() * scale)),
            self._pixmap,
        )

        self._draw_annotation_overlays(painter, scale, origin)

        # « EN ATTENTE » est réservé à l'écran vide ; les autres états
        # informatifs restent affichés sur la vidéo.
        if self._source_label != "EN ATTENTE":
            status_font = QFont(self.font())
            status_font.setPointSize(8)
            status_font.setWeight(QFont.DemiBold)
            painter.setFont(status_font)
            metrics = QFontMetrics(status_font)
            status_text = f"●  {self._source_label}"
            badge_width = min(self.width() - 28, max(112, metrics.horizontalAdvance(status_text) + 22))
            badge_rect = self.rect().adjusted(14, 14, -14, -14)
            badge_rect.setWidth(int(badge_width))
            badge_rect.setHeight(29)

            badge_background = palette.color(QPalette.Window)
            badge_background.setAlpha(226)
            badge_border = palette.color(QPalette.Mid)
            badge_border.setAlpha(190)
            painter.setPen(QPen(badge_border, 1))
            painter.setBrush(badge_background)
            painter.drawRoundedRect(badge_rect, 7, 7)

            painter.setPen(palette.color(QPalette.WindowText))
            painter.drawText(
                badge_rect.adjusted(10, 0, -6, 0),
                Qt.AlignVCenter | Qt.AlignLeft,
                status_text,
            )

        if self._fps_label:
            fps_metrics = QFontMetrics(status_font)
            fps_width = fps_metrics.horizontalAdvance(self._fps_label)
            if self.width() > badge_width + fps_width + 48:
                fps_background = palette.color(QPalette.Window)
                fps_background.setAlpha(226)
                fps_rect = self.rect().adjusted(14, 14, -14, -14)
                fps_rect.setLeft(self.width() - fps_width - 38)
                fps_rect.setHeight(29)
                painter.setPen(QPen(badge_border, 1))
                painter.setBrush(fps_background)
                painter.drawRoundedRect(fps_rect, 7, 7)
                painter.setPen(text_color)
                painter.drawText(
                    fps_rect.adjusted(10, 0, -10, 0),
                    Qt.AlignVCenter | Qt.AlignRight,
                    self._fps_label,
                )

        painter.end()

    def wheelEvent(self, event: QWheelEvent):
        delta = event.angleDelta().y()
        if delta:
            factor = 1.15 if delta > 0 else 1.0 / 1.15
            self.set_zoom(self._zoom * factor, event.position())
            event.accept()
            return
        event.ignore()

    def mousePressEvent(self, event: QMouseEvent):
        if not self.has_frame:
            super().mousePressEvent(event)
            return

        if event.button() == Qt.RightButton:
            index = self._annotation_at(event.position())
            if index >= 0:
                self._selected_annotation = index
                self.annotation_selected.emit(index)
                self.annotation_edit_requested.emit(index)
                self.update()
                event.accept()
                return

        if event.button() == Qt.LeftButton:
            # PRIORITÉ ABSOLUE AUX POIGNÉES : leur centre se trouve sur le
            # bord de la boîte et peut donc être légèrement hors de son aire.
            selected_handle = self._handle_at(event.position())
            if selected_handle and 0 <= self._selected_annotation < len(self._annotation_boxes):
                index = self._selected_annotation
                self._drag_action = "resize"
                self._drag_handle = selected_handle
                self._drag_origin = self._widget_to_image_unbounded(event.position())
                self._drag_original_bbox = list(self._annotation_boxes[index]["bbox"])
                self.setFocus(Qt.MouseFocusReason)
                self.update()
                event.accept()
                return

            index = self._annotation_at(event.position())
            if index >= 0:
                hits = self._annotation_indices_at(event.position())
                index = self._choose_overlapping_annotation(event.position(), hits)
                self._selected_annotation = index
                self.annotation_selected.emit(index)

                # Si la boîte qui vient d'être sélectionnée possède une
                # poignée sous le pointeur, démarrer directement le resize.
                handle = self._handle_at(event.position(), index)
                self._drag_action = "resize" if handle else "move"
                self._drag_handle = handle
                self._drag_origin = self._widget_to_image_unbounded(event.position())
                self._drag_original_bbox = list(self._annotation_boxes[index]["bbox"])
                self.setFocus(Qt.MouseFocusReason)
                self.update()
                event.accept()
                return

            if self._annotation_mode:
                point = self._widget_to_image(event.position())
                if point is not None:
                    self._drawing_start = point
                    self._drawing_current = point
                    self._selected_annotation = -1
                    self.annotation_selected.emit(-1)
                self.update()
                event.accept()
                return

            self._selected_annotation = -1
            self.annotation_selected.emit(-1)
            if self._zoom > 1.001:
                self._dragging = True
                self._last_mouse = event.position()
                self._update_cursor()
            self.update()
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._drawing_start is not None and self._annotation_mode:
            point = self._widget_to_image_unbounded(event.position())
            if point is not None:
                self._drawing_current = QPointF(
                    min(max(0.0, point.x()), float(self._pixmap.width())),
                    min(max(0.0, point.y()), float(self._pixmap.height())),
                )
                self.update()
            event.accept()
            return

        # Le déplacement/redimensionnement est indépendant du mode de dessin.
        if self._drag_action in ("move", "resize"):
            if not (event.buttons() & Qt.LeftButton):
                self._drag_action = None
                self._drag_handle = None
                self._drag_origin = None
                self._drag_original_bbox = None
                self._update_annotation_cursor(event.position())
                return
            point = self._widget_to_image_unbounded(event.position())
            if point is not None:
                self._set_bbox_from_drag(point)
                self.update()
            event.accept()
            return

        if self._dragging:
            current = event.position()
            self._pan += current - self._last_mouse
            self._last_mouse = current
            self._clamp_pan()
            self.update()
            event.accept()
            return

        self._update_annotation_cursor(event.position())
        super().mouseMoveEvent(event)

    def _update_annotation_cursor(self, point: QPointF):
        if not self.has_frame:
            self.setCursor(Qt.ArrowCursor)
            return
        if self._selected_annotation >= 0:
            handle = self._handle_at(point)
            if handle:
                self.setCursor(
                    Qt.SizeFDiagCursor if handle in ("nw", "se") else
                    Qt.SizeBDiagCursor if handle in ("ne", "sw") else
                    Qt.SizeHorCursor if handle in ("e", "w") else Qt.SizeVerCursor
                )
                return
        if self._annotation_at(point) >= 0:
            self.setCursor(Qt.SizeAllCursor)
        elif self._annotation_mode:
            self.setCursor(Qt.CrossCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if self.has_frame and event.button() == Qt.LeftButton:
            index = self._annotation_at(event.position())
            if index >= 0:
                self._selected_annotation = index
                self.annotation_selected.emit(index)
                self.annotation_edit_requested.emit(index)
                self.update()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            if self._drawing_start is not None:
                point = self._widget_to_image_unbounded(event.position())
                if point is None:
                    point = self._drawing_current
                if point is not None:
                    point = QPointF(
                        min(max(0.0, point.x()), float(self._pixmap.width())),
                        min(max(0.0, point.y()), float(self._pixmap.height())),
                    )
                start = self._drawing_start
                self._drawing_start = None
                self._drawing_current = None
                if point is not None:
                    x1, x2 = sorted((start.x(), point.x()))
                    y1, y2 = sorted((start.y(), point.y()))
                    if (x2 - x1) >= 3 and (y2 - y1) >= 3:
                        self.annotation_created.emit({
                            "bbox": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
                            "frame_width": self._pixmap.width(),
                            "frame_height": self._pixmap.height(),
                        })
                self.update()
                event.accept()
                return

            if self._drag_action in ("move", "resize"):
                index = self._selected_annotation
                if 0 <= index < len(self._annotation_boxes):
                    updated = dict(self._annotation_boxes[index])
                    updated["bbox"] = [round(float(value), 2) for value in updated["bbox"]]
                    updated["status"] = "box_error"
                    self.annotation_updated.emit(updated)
                self._drag_action = None
                self._drag_handle = None
                self._drag_origin = None
                self._drag_original_bbox = None
                self._update_annotation_cursor(event.position())
                self.update()
                event.accept()
                return

        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self._update_cursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            if self._delete_selected_annotation():
                event.accept()
                return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent):
        super().changeEvent(event)
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.StyleChange,
        ):
            self.update()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        if not self._fit_mode:
            self._clamp_pan()
        self.update()


class ViewerWidget(QWidget):
    """Visualiseur central compatible avec l'API historique de FishID."""

    capture_requested = Signal()
    reset_screen_requested = Signal()
    toggle_tracking_requested = Signal()
    toggle_annotations_requested = Signal()
    fullscreen_requested = Signal(bool)
    zoom_changed = Signal(float)
    annotation_mode_changed = Signal(bool)
    annotation_created = Signal(dict)
    annotation_updated = Signal(dict)
    annotation_history_requested = Signal(str)
    annotation_undo_requested = Signal(str)
    annotation_redo_requested = Signal(str)
    session_annotation_history_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("viewerWidget")
        self._current_pixmap: QPixmap | None = None
        self._fullscreen = False
        self._was_maximized = False
        self._selected_annotation_index = -1

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.canvas = _VideoCanvas(self)
        # Compatibilité avec le code existant qui attend viewer.label.
        self.label = self.canvas
        self.canvas.zoom_changed.connect(self._sync_zoom_controls)
        self.canvas.zoom_changed.connect(self.zoom_changed.emit)
        self.canvas.annotation_created.connect(self._create_manual_annotation)
        self.canvas.annotation_updated.connect(self.annotation_updated.emit)
        self.canvas.annotation_selected.connect(self._select_annotation)
        self.canvas.annotation_edit_requested.connect(self._edit_annotation_from_canvas)
        root.addWidget(self.canvas, 1)

        self.toolbar = QFrame(self)
        self.toolbar.setObjectName("viewerToolbar")
        self.toolbar.setBackgroundRole(QPalette.Window)
        self.toolbar.setForegroundRole(QPalette.WindowText)
        self.toolbar.setAutoFillBackground(True)
        self.toolbar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        # Barre unique : toutes les commandes restent visibles et alignées.
        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(8, 5, 8, 5)
        bar.setSpacing(5)

        self.btn_zoom_out = self._button("−", "Réduire le zoom (Ctrl + −)")
        self.btn_zoom_in = self._button("+", "Augmenter le zoom (Ctrl + +)")
        self.btn_fit = self._button("Ajuster", "Adapter l'image à la fenêtre (Ctrl + 0)")
        self.btn_one_to_one = self._button(
            "Taille réelle",
            "Afficher les pixels à leur taille native (1 pixel image = 1 pixel écran)",
        )
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setObjectName("viewerZoomLabel")
        self.zoom_label.setFixedWidth(50)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setObjectName("viewerZoomSlider")
        self.zoom_slider.setRange(
            int(round(_VideoCanvas.MIN_ZOOM * 100)),
            int(round(_VideoCanvas.MAX_ZOOM * 100)),
        )
        self.zoom_slider.setValue(100)
        # Le curseur absorbe l'espace disponible au lieu d'imposer une largeur fixe.
        self.zoom_slider.setMinimumWidth(64)
        self.zoom_slider.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.zoom_slider.setToolTip("Zoom de 10 % à 500 % par rapport à l'ajustement")

        self.btn_annotate = self._button("Dessiner", "Créer une nouvelle annotation en dessinant un rectangle")
        self.btn_session_history = self._button(
            "Annotations",
            "Consulter l'historique des annotations de la session, y compris les boîtes supprimées",
        )
        self.btn_annotate.setCheckable(True)
        self.btn_annotate.setChecked(False)
        self.class_editor = QComboBox(self.toolbar)
        self.class_editor.setObjectName("predictionClassEditor")
        self.class_editor.setEditable(True)
        self.class_editor.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.class_editor.setPlaceholderText("Corriger la classe…")
        self.class_editor.setMinimumWidth(190)
        self.class_editor.setEnabled(False)
        self.class_editor.setToolTip("Sélectionnez une prédiction, puis choisissez ou saisissez sa classe corrigée.")
        self.btn_apply_class = self._button("Appliquer", "Enregistrer la correction de classe de l'objet sélectionné")
        self.btn_apply_class.setEnabled(False)
        self.btn_delete_annotation = self._button(
            "Supprimer la boîte",
            "Retirer cette boîte de la frame et enregistrer sa suppression dans l'historique d'annotation",
        )
        self.btn_delete_annotation.setEnabled(False)
        self.btn_annotation_history = self._button(
            "Révisions",
            "Consulter et restaurer une ancienne révision de cette annotation",
        )
        self.btn_annotation_history.setEnabled(False)
        self.btn_undo_annotation = self._button("Annuler", "Annuler la dernière correction de l'annotation sélectionnée")
        self.btn_undo_annotation.setEnabled(False)
        self.btn_redo_annotation = self._button("Rétablir", "Rétablir une correction précédemment annulée")
        self.btn_redo_annotation.setEnabled(False)
        self.btn_reset_screen = self._button(
            "Vider écran",
            "Mettre la lecture en pause et vider l'écran sans fermer la source vidéo",
        )
        self.btn_capture = self._button("Capture", "Capturer la frame courante (Ctrl + Maj + C)")
        self.btn_fullscreen = self._button("Plein écran", "Basculer en plein écran (F11)")

        # Ordre de lecture : zoom, annotation, historique et actions d'écran.
        for control in (
            self.btn_zoom_out, self.btn_zoom_in, self.btn_fit,
            self.btn_one_to_one, self.btn_annotate, self.btn_session_history,
            self.btn_reset_screen, self.btn_capture, self.btn_fullscreen,
        ):
            control.setMinimumHeight(32)
            control.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)

        bar.addWidget(self.btn_zoom_out)
        bar.addWidget(self.btn_zoom_in)
        bar.addWidget(self.zoom_slider, 1)
        bar.addWidget(self.zoom_label)
        bar.addWidget(self.btn_fit)
        bar.addWidget(self.btn_one_to_one)
        bar.addSpacing(3)
        bar.addWidget(self.btn_annotate)
        bar.addWidget(self.btn_session_history)
        bar.addWidget(self.btn_reset_screen)
        bar.addWidget(self.btn_capture)
        bar.addWidget(self.btn_fullscreen)
        root.addWidget(self.toolbar)

        # L'éditeur de classe est séparé de la barre principale : il n'apparaît
        # que lorsqu'une boîte est sélectionnée et ne comprime plus le lecteur.
        self.annotation_panel = QFrame(self)
        self.annotation_panel.setObjectName("annotationCorrectionPanel")
        self.annotation_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        annotation_layout = QHBoxLayout(self.annotation_panel)
        annotation_layout.setContentsMargins(12, 7, 12, 7)
        annotation_layout.setSpacing(9)

        self.annotation_selection_label = QLabel("Aucune prédiction sélectionnée")
        self.annotation_selection_label.setObjectName("annotationSelectionInfo")
        self.annotation_selection_label.setMinimumWidth(210)
        self.annotation_selection_label.setWordWrap(True)
        annotation_layout.addWidget(self.annotation_selection_label, 1)

        class_label = QLabel("Classe corrigée")
        class_label.setObjectName("annotationEditorLabel")
        annotation_layout.addWidget(class_label)
        annotation_layout.addWidget(self.class_editor, 2)
        annotation_layout.addWidget(self.btn_apply_class)
        annotation_layout.addWidget(self.btn_delete_annotation)
        annotation_layout.addWidget(self.btn_annotation_history)
        annotation_layout.addWidget(self.btn_undo_annotation)
        annotation_layout.addWidget(self.btn_redo_annotation)

        self.btn_clear_selection = self._button("Fermer", "Fermer le panneau de correction")
        annotation_layout.addWidget(self.btn_clear_selection)
        self.annotation_panel.hide()
        root.addWidget(self.annotation_panel)

        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_fit.clicked.connect(self.canvas.reset_view)
        self.btn_one_to_one.clicked.connect(self._set_native_scale)
        self.zoom_slider.valueChanged.connect(
            lambda value: self.canvas.set_zoom(value / 100.0)
        )
        self.btn_annotate.toggled.connect(self._set_annotation_mode)
        self.btn_session_history.clicked.connect(self.session_annotation_history_requested.emit)
        self.btn_apply_class.clicked.connect(self._apply_selected_class)
        self.btn_delete_annotation.clicked.connect(self._delete_selected_annotation)
        self.btn_annotation_history.clicked.connect(self._request_annotation_history)
        self.btn_undo_annotation.clicked.connect(self._request_annotation_undo)
        self.btn_redo_annotation.clicked.connect(self._request_annotation_redo)
        self.class_editor.lineEdit().returnPressed.connect(self._apply_selected_class)
        self.btn_clear_selection.clicked.connect(self._clear_selected_annotation)
        self.btn_reset_screen.clicked.connect(self.reset_screen_requested.emit)
        self.btn_capture.clicked.connect(self.capture_requested.emit)
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        # Le canvas dispose d'un menu contextuel limité aux bascules sans
        # commande dédiée dans la barre du visualiseur.
        self.canvas.setContextMenuPolicy(Qt.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(
            lambda pos: self._show_context_menu(self.canvas.mapTo(self, pos))
        )

        self._shortcuts = [
            QShortcut(QKeySequence("Ctrl+Plus"), self, activated=self.canvas.zoom_in),
            QShortcut(QKeySequence("Ctrl+Equal"), self, activated=self.canvas.zoom_in),
            QShortcut(QKeySequence("Ctrl+Minus"), self, activated=self.canvas.zoom_out),
            QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.reset_view),
            QShortcut(QKeySequence("F11"), self, activated=self._toggle_fullscreen),
        ]
        undo_shortcut = QShortcut(QKeySequence("Ctrl+Alt+Z"), self)
        undo_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        undo_shortcut.activated.connect(self._request_annotation_undo)
        redo_shortcut = QShortcut(QKeySequence("Ctrl+Alt+Y"), self)
        redo_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        redo_shortcut.activated.connect(self._request_annotation_redo)
        self._shortcuts.extend([undo_shortcut, redo_shortcut])

        self.set_source_status("EN ATTENTE")
        self._sync_zoom_controls(self.canvas.zoom)

    @staticmethod
    def _button(text: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("viewerControlButton")
        button.setText(text)
        button.setToolTip(tooltip)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.StrongFocus)
        return button

    def _sync_zoom_controls(self, zoom: float):
        value = int(round(zoom * 100))
        self.zoom_label.setText(f"{value} %")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(value)
        self.zoom_slider.blockSignals(False)
        self.btn_zoom_out.setEnabled(value > self.zoom_slider.minimum())
        self.btn_zoom_in.setEnabled(value < self.zoom_slider.maximum())

    def set_frame(self, frame):
        """Affiche une frame NumPy BGR ou un QPixmap sans modifier la source."""
        if isinstance(frame, np.ndarray):
            if frame.size == 0:
                return
            try:
                pixmap = self._numpy_to_pixmap(frame)
            except (ValueError, TypeError, cv2.error):
                return
            if pixmap.isNull():
                return
            self._current_pixmap = pixmap
        elif isinstance(frame, QPixmap):
            if frame.isNull():
                return
            self._current_pixmap = QPixmap(frame)
        else:
            return

        self.canvas.set_pixmap(self._current_pixmap)

    @staticmethod
    def _numpy_to_pixmap(frame: np.ndarray) -> QPixmap:
        """Convertit une frame en QPixmap avec copie mémoire sûre.

        La fonction ne modifie jamais le tableau fourni par le pipeline. Les
        vues non contiguës et les tableaux dont le type n'est pas uint8 sont
        normalisés dans un nouveau tableau avant conversion.
        """
        if not isinstance(frame, np.ndarray) or frame.size == 0:
            return QPixmap()

        array = frame
        if array.dtype != np.uint8:
            if np.issubdtype(array.dtype, np.floating):
                finite = array[np.isfinite(array)]
                if finite.size and float(finite.min()) >= 0.0 and float(finite.max()) <= 1.0:
                    array = array * 255.0
            array = np.nan_to_num(array, copy=True, nan=0.0, posinf=255.0, neginf=0.0)
            array = np.clip(array, 0, 255).astype(np.uint8, copy=False)

        if array.ndim == 2:
            gray = np.ascontiguousarray(array)
            image = QImage(
                gray.data,
                gray.shape[1],
                gray.shape[0],
                gray.strides[0],
                QImage.Format_Grayscale8,
            ).copy()
            return QPixmap.fromImage(image)

        if array.ndim != 3:
            raise ValueError("Format de frame non pris en charge.")

        channels = array.shape[2]
        if channels == 1:
            gray = np.ascontiguousarray(array[:, :, 0])
            image = QImage(
                gray.data,
                gray.shape[1],
                gray.shape[0],
                gray.strides[0],
                QImage.Format_Grayscale8,
            ).copy()
        elif channels == 3:
            rgb = cv2.cvtColor(np.ascontiguousarray(array), cv2.COLOR_BGR2RGB)
            image = QImage(
                rgb.data,
                rgb.shape[1],
                rgb.shape[0],
                rgb.strides[0],
                QImage.Format_RGB888,
            ).copy()
        elif channels == 4:
            rgba = cv2.cvtColor(np.ascontiguousarray(array), cv2.COLOR_BGRA2RGBA)
            image = QImage(
                rgba.data,
                rgba.shape[1],
                rgba.shape[0],
                rgba.strides[0],
                QImage.Format_RGBA8888,
            ).copy()
        else:
            raise ValueError(f"Nombre de canaux non pris en charge : {channels}.")

        return QPixmap.fromImage(image)

    def _set_native_scale(self):
        self.canvas.set_native_scale()

    def _set_annotation_mode(self, enabled: bool):
        self.canvas.set_annotation_mode(enabled)
        self.btn_annotate.setText("Terminer dessin" if enabled else "Dessiner")
        self.annotation_mode_changed.emit(bool(enabled))

    def set_class_names(self, names):
        """Définit les classes connues du modèle pour l'éditeur direct."""
        if isinstance(names, dict):
            values = list(names.keys())
        elif isinstance(names, (list, tuple, set)):
            values = list(names)
        elif isinstance(getattr(names, "class_names", None), (list, tuple, set)):
            values = list(names.class_names)
        elif isinstance(getattr(names, "maxn", None), dict):
            values = list(names.maxn.keys())
        else:
            values = []
        self._known_class_names = sorted({
            str(value).strip() for value in values if str(value).strip()
        }, key=str.casefold)
        current = self.class_editor.currentText()
        self.class_editor.blockSignals(True)
        self.class_editor.clear()
        self.class_editor.addItems(self._known_class_names)
        self.class_editor.setCurrentText(current)
        self.class_editor.blockSignals(False)

    def _select_annotation(self, index: int):
        """Sélectionne une boîte et expose immédiatement son éditeur de classe."""
        boxes = self.canvas._annotation_boxes
        if not (0 <= index < len(boxes)):
            self._selected_annotation_index = -1
            self.class_editor.setEnabled(False)
            self.btn_apply_class.setEnabled(False)
            self.btn_delete_annotation.setEnabled(False)
            self.btn_annotation_history.setEnabled(False)
            self.btn_undo_annotation.setEnabled(False)
            self.btn_redo_annotation.setEnabled(False)
            self.annotation_panel.hide()
            self.class_editor.setToolTip("Cliquez sur une boîte de prédiction pour la corriger.")
            return
        self._selected_annotation_index = index
        item = boxes[index]
        status = str(item.get("status") or "")
        inactive = status in {"deleted", "false_positive"}
        current = str(item.get("human_label") or item.get("label") or "")
        self.class_editor.setCurrentText(current)
        self.class_editor.setEnabled(not inactive)
        self.btn_apply_class.setEnabled(not inactive)
        self.btn_delete_annotation.setEnabled(not inactive)
        has_identity = bool(item.get("id") or item.get("prediction_id"))
        self.btn_annotation_history.setEnabled(has_identity)
        self.btn_undo_annotation.setEnabled(has_identity)
        self.btn_redo_annotation.setEnabled(has_identity)
        model = item.get("model_prediction") or {}
        source_label = str(model.get("class_name") or item.get("original_label") or item.get("label") or "")
        confidence = model.get("confidence", item.get("confidence"))
        source_kind = "Annotation manuelle" if item.get("source") == "human" else "Prédiction initiale"
        if status == "deleted":
            source_kind = "Annotation supprimée"
        elif status == "false_positive":
            source_kind = "Faux positif rejeté"
        confidence_text = f" · confiance {float(confidence):.0%}" if confidence is not None and item.get("source") != "human" else ""
        self.annotation_selection_label.setText(f"{source_kind} : {source_label}{confidence_text}")
        self.class_editor.setToolTip(f"{source_kind} : {source_label}. Choisissez une classe ou saisissez un libellé libre.")
        self.annotation_panel.show()

    def _edit_annotation_from_canvas(self, index: int):
        """Double-clic ou clic droit : modifier immédiatement le libellé humain."""
        self._select_annotation(index)
        if not (0 <= index < len(self.canvas._annotation_boxes)):
            return
        item = self.canvas._annotation_boxes[index]
        current = str(item.get("human_label") or item.get("label") or "")
        label, accepted = QInputDialog.getText(
            self, "Modifier l'annotation", "Nouveau libellé de l'objet :",
            QLineEdit.EchoMode.Normal, current,
        )
        if accepted and label.strip():
            self.class_editor.setCurrentText(label.strip())
            self._apply_selected_class()


    def _request_annotation_undo(self):
        index = self._selected_annotation_index
        if 0 <= index < len(self.canvas._annotation_boxes):
            item = self.canvas._annotation_boxes[index]
            annotation_id = str(item.get("id") or item.get("prediction_id") or "")
            if annotation_id:
                self.annotation_undo_requested.emit(annotation_id)

    def _request_annotation_redo(self):
        index = self._selected_annotation_index
        if 0 <= index < len(self.canvas._annotation_boxes):
            item = self.canvas._annotation_boxes[index]
            annotation_id = str(item.get("id") or item.get("prediction_id") or "")
            if annotation_id:
                self.annotation_redo_requested.emit(annotation_id)

    def _request_annotation_history(self):
        index = self._selected_annotation_index
        if not (0 <= index < len(self.canvas._annotation_boxes)):
            return
        item = self.canvas._annotation_boxes[index]
        annotation_id = str(item.get("id") or item.get("prediction_id") or "")
        if annotation_id:
            self.annotation_history_requested.emit(annotation_id)

    def apply_restored_annotation(self, record: dict):
        """Répercute dans le canvas la dernière révision restaurée."""
        if not isinstance(record, dict):
            return False
        annotation_id = str(record.get("annotation_id") or record.get("prediction_id") or "")
        human = record.get("human_annotation") or {}
        status = str(human.get("status") or "correct")
        restored = {
            "id": annotation_id,
            "prediction_id": str(record.get("prediction_id") or annotation_id),
            "bbox": list(human.get("bbox") or record.get("bbox") or []),
            "label": str(human.get("class_name") or "Objet"),
            "human_label": str(human.get("class_name") or "Objet"),
            "class_origin": str(human.get("class_origin") or "free_text"),
            "status": status,
            "source": "prediction" if record.get("model_prediction") is not None else "human",
            "model_prediction": record.get("model_prediction"),
            "frame_idx": int(record.get("frame_idx", 0)),
            "timestamp_ms": int(record.get("timestamp_ms", 0)),
            "frame_width": int(record.get("frame_width", 0)),
            "frame_height": int(record.get("frame_height", 0)),
            "source_image_path": str(record.get("source_image_path") or ""),
        }
        if len(restored["bbox"]) != 4:
            return False
        boxes = self.canvas._annotation_boxes
        index = next((i for i, box in enumerate(boxes)
                      if str(box.get("id") or box.get("prediction_id") or "") == annotation_id), -1)
        if index >= 0:
            boxes[index].update(restored)
        else:
            boxes.append(restored)
            index = len(boxes) - 1
        self.canvas._selected_annotation = index
        self.canvas.update()
        self._select_annotation(index)
        return True

    def _apply_selected_class(self):
        """Applique la classe saisie sans altérer la prédiction originale."""
        index = self._selected_annotation_index
        if not (0 <= index < len(self.canvas._annotation_boxes)):
            return
        label = self.class_editor.currentText().strip()
        if not label:
            return
        known = {name.casefold() for name in getattr(self, "_known_class_names", [])}
        origin = "model_registry" if label.casefold() in known else "free_text"
        updated = self.canvas.update_annotation_label(index, label)
        if updated is None:
            return
        updated["class_origin"] = origin
        updated["human_label"] = label
        model = updated.get("model_prediction") or {}
        original_label = str(model.get("class_name") or updated.get("original_label") or "")
        updated["status"] = (
            "missed_detection" if updated.get("source") == "human"
            else ("correct" if original_label.casefold() == label.casefold() else "class_error")
        )
        self.annotation_updated.emit(dict(updated))
        self.class_editor.setCurrentText(label)
        self._select_annotation(index)

    def _clear_selected_annotation(self):
        self._selected_annotation_index = -1
        self.canvas._selected_annotation = -1
        self.canvas.update()
        self.class_editor.setEnabled(False)
        self.btn_apply_class.setEnabled(False)
        self.btn_delete_annotation.setEnabled(False)
        self.annotation_panel.hide()

    def _delete_selected_annotation(self):
        """Supprime la boîte sélectionnée et archive son statut de suppression."""
        self.canvas._delete_selected_annotation()

    def _ask_annotation_class(self, title: str, current: str = ""):
        """Choix assisté parmi les classes connues, avec saisie libre toujours possible."""
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        intro = QLabel(
            "Sélectionnez une classe du modèle ou saisissez librement "
            "le nom de l'objet si aucune classe ne convient."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        combo = QComboBox(dialog)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.setPlaceholderText("Choisir ou saisir une classe…")
        combo.addItems(getattr(self, "_known_class_names", []))
        combo.setCurrentText(str(current or ""))
        combo.setMinimumHeight(36)
        form.addRow("Classe / libellé :", combo)
        layout.addLayout(form)

        hint = QLabel("La saisie libre sera conservée comme classe humaine, sans modifier le modèle.")
        hint.setWordWrap(True)
        hint.setObjectName("annotationClassHint")
        layout.addWidget(hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save |
            QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        label = combo.currentText().strip()
        if not label:
            return None
        known = {name.casefold() for name in getattr(self, "_known_class_names", [])}
        origin = "model_registry" if label.casefold() in known else "free_text"
        return label, origin

    def _create_manual_annotation(self, geometry: dict):
        result = self._ask_annotation_class("Ajouter une annotation")
        if result is None:
            self.canvas.update()
            return
        label, origin = result
        annotation = dict(geometry)
        annotation.update({
            "id": f"manual:{__import__('uuid').uuid4().hex}",
            "label": label,
            "human_label": label,
            "class_origin": origin,
            "source": "human",
            "status": "missed_detection",
        })
        self.canvas.add_manual_annotation(annotation)
        self._select_annotation(self.canvas._selected_annotation)
        self.annotation_created.emit(dict(annotation))

    def _edit_annotation_label(self, index: int):
        if not (0 <= index < len(self.canvas._annotation_boxes)):
            return
        item = self.canvas._annotation_boxes[index]
        current = str(item.get("human_label") or item.get("label", ""))
        result = self._ask_annotation_class("Corriger la classe de l'objet", current)
        if result is None:
            return
        label, origin = result
        updated = self.canvas.update_annotation_label(index, label)
        if updated is not None:
            updated["class_origin"] = origin
            updated["human_label"] = label
            model = updated.get("model_prediction") or {}
            original_label = str(model.get("class_name") or updated.get("original_label") or "")
            updated["status"] = "correct" if original_label.casefold() == label.casefold() else "class_error"
            self.annotation_updated.emit(dict(updated))

    def set_detection_overlays(self, detections):
        self.canvas.set_detection_overlays(detections)

    def set_source_status(self, text: str, fps: str = ""):
        self.canvas.set_source_status(text, fps)

    def set_empty_message(self, message: str):
        self._current_pixmap = None
        self.canvas.set_empty_message(message)

    def show_end_screen(self):
        """Affiche l'écran « Transmission terminée » sans fermer l'application."""
        self._current_pixmap = None
        self.canvas.show_end_screen()

    def clear_end_screen(self, message: str = "Aucune source vidéo"):
        """Réinitialise le visualiseur lors du démarrage d'une nouvelle source."""
        self._current_pixmap = None
        self.canvas.clear_end_screen(message)
        self.set_source_status("EN ATTENTE")

    def reset_zoom(self):
        self.canvas.reset_view()

    def zoom_in(self):
        self.canvas.zoom_in()

    def zoom_out(self):
        self.canvas.zoom_out()

    def _toggle_fullscreen(self):
        window = self.window()
        if window is None:
            return

        if not self._fullscreen:
            self._was_maximized = window.isMaximized()
            window.showFullScreen()
            self._fullscreen = True
            self.btn_fullscreen.setText("Quitter")
            self.btn_fullscreen.setToolTip("Quitter le plein écran")
            self.fullscreen_requested.emit(True)
        else:
            if self._was_maximized:
                window.showMaximized()
            else:
                window.showNormal()
            self._fullscreen = False
            self.btn_fullscreen.setText("Plein écran")
            self.btn_fullscreen.setToolTip("Basculer en plein écran")
            self.fullscreen_requested.emit(False)

    def _show_context_menu(self, pos):
        """Expose les commandes utiles sans surcharger la barre principale."""
        canvas_pos = self.canvas.mapFrom(self, pos)
        clicked_index = self.canvas._annotation_at(QPointF(canvas_pos))
        if clicked_index >= 0:
            self.canvas._selected_annotation = clicked_index
            self.canvas.update()
            self._select_annotation(clicked_index)

        menu = QMenu(self)
        zoom_menu = menu.addMenu("Affichage")
        zoom_in_action = zoom_menu.addAction("Agrandir")
        zoom_in_action.setText("Agrandir\tCtrl + +")
        zoom_in_action.triggered.connect(self.canvas.zoom_in)
        zoom_out_action = zoom_menu.addAction("Réduire")
        zoom_out_action.setText("Réduire\tCtrl + −")
        zoom_out_action.triggered.connect(self.canvas.zoom_out)
        fit_action = zoom_menu.addAction("Ajuster à la fenêtre")
        fit_action.setText("Ajuster à la fenêtre\tCtrl + 0")
        fit_action.triggered.connect(self.canvas.reset_view)
        native_action = zoom_menu.addAction("Taille réelle")
        native_action.triggered.connect(self._set_native_scale)
        zoom_menu.addSeparator()
        fullscreen_action = zoom_menu.addAction("Basculer en plein écran")
        fullscreen_action.setText("Basculer en plein écran\tF11")
        fullscreen_action.triggered.connect(self._toggle_fullscreen)

        menu.addSeparator()
        window = self.window()
        if callable(getattr(window, "_on_load_video", None)):
            source_action = menu.addAction("Charger une vidéo…\tCtrl + O")
            source_action.triggered.connect(window._on_load_video)

        mode_menu = menu.addMenu("Mode d'analyse")
        settings = getattr(window, "app_settings", {}) or {}
        current_mode = str(settings.get("mode", "fish"))
        fish_label = "Poissons (mode actif)" if current_mode == "fish" else "Poissons"
        waste_label = "Déchets (mode actif)" if current_mode == "waste" else "Déchets"
        fish_mode = mode_menu.addAction(fish_label)
        waste_mode = mode_menu.addAction(waste_label)
        if callable(getattr(window, "_set_mode", None)):
            fish_mode.triggered.connect(lambda: window._set_mode("fish"))
            waste_mode.triggered.connect(lambda: window._set_mode("waste"))
        else:
            fish_mode.setEnabled(False)
            waste_mode.setEnabled(False)

        menu.addSeparator()
        tracking_action = menu.addAction("Activer / désactiver le suivi\tCtrl + Maj + T")
        tracking_action.triggered.connect(self.toggle_tracking_requested.emit)
        annotations_action = menu.addAction("Afficher / masquer les annotations\tCtrl + Maj + A")
        annotations_action.triggered.connect(self.toggle_annotations_requested.emit)
        if callable(getattr(window, "_toggle_detections_panel", None)):
            detections_action = menu.addAction("Afficher / masquer le panneau des détections\tCtrl + Maj + D")
            detections_action.triggered.connect(window._toggle_detections_panel)
        draw_action = menu.addAction(
            "Terminer le dessin" if self.canvas._annotation_mode
            else "Créer une annotation"
        )
        draw_action.setCheckable(True)
        draw_action.setChecked(self.canvas._annotation_mode)
        draw_action.triggered.connect(
            lambda checked: self.btn_annotate.setChecked(bool(checked))
        )
        menu.addAction("Historique des annotations de la session").triggered.connect(
            self.session_annotation_history_requested.emit
        )

        selected = self._selected_annotation_index
        has_selected = 0 <= selected < len(self.canvas._annotation_boxes)
        if has_selected:
            menu.addSeparator()
            edit_action = menu.addAction("Modifier la classe de l'objet")
            edit_action.triggered.connect(
                lambda _checked=False, index=selected:
                self._edit_annotation_from_canvas(index)
            )
            history_action = menu.addAction("Historique des révisions")
            history_action.setEnabled(bool(
                self.canvas._annotation_boxes[selected].get("id")
                or self.canvas._annotation_boxes[selected].get("prediction_id")
            ))
            history_action.triggered.connect(self._request_annotation_history)
            undo_action = menu.addAction("Annuler la dernière correction")
            undo_action.setText("Annuler la dernière correction\tCtrl + Alt + Z")
            undo_action.triggered.connect(self._request_annotation_undo)
            redo_action = menu.addAction("Rétablir la correction")
            redo_action.setText("Rétablir la correction\tCtrl + Alt + Y")
            redo_action.triggered.connect(self._request_annotation_redo)
            delete_action = menu.addAction("Supprimer cette boîte")
            delete_action.triggered.connect(self._delete_selected_annotation)

        menu.addSeparator()
        if callable(getattr(window, "_stop_processing", None)):
            stop_action = menu.addAction("Arrêter le traitement\tCtrl + Maj + S")
            stop_action.triggered.connect(window._stop_processing)
        capture_action = menu.addAction("Capturer l'image courante")
        capture_action.setText("Capturer l'image courante\tCtrl + Maj + C")
        capture_action.triggered.connect(self.capture_requested.emit)
        reset_action = menu.addAction("Vider l'écran\tCtrl + Maj + R")
        reset_action.triggered.connect(self.reset_screen_requested.emit)
        menu.exec(self.mapToGlobal(pos))

    def show_spinner(self, text="Pré-traitement vidéo..."):
        if not hasattr(self, "spinner"):
            from fishid.ui.spinner_widget import ElegantSpinner
            self.spinner = ElegantSpinner(self, size=60)
        self.spinner.set_text(text)
        self.spinner.start()
        self.spinner.move(
            self.width() // 2 - self.spinner.width() // 2,
            self.height() // 2 - self.spinner.height() // 2,
        )
        self.spinner.raise_()

    def hide_spinner(self):
        if hasattr(self, "spinner"):
            self.spinner.stop()
            self.spinner.hide()

    def changeEvent(self, event: QEvent):
        super().changeEvent(event)
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.StyleChange,
        ):
            # La barre utilise les rôles de palette Qt et les widgets héritent
            # du style global ; il suffit donc de demander un nouveau rendu.
            self.toolbar.update()
            self.canvas.update()
            self.update()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        if hasattr(self, "spinner") and self.spinner:
            self.spinner.move(
                self.width() // 2 - self.spinner.width() // 2,
                self.height() // 2 - self.spinner.height() // 2,
            )
