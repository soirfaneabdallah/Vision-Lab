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

from PySide6.QtCore import QEvent, QPointF, QRect, Qt, Signal
from PySide6.QtGui import (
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
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class _VideoCanvas(QWidget):
    """Surface de rendu avec zoom ancré sur le pointeur et panoramique borné."""

    zoom_changed = Signal(float)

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
            painter.setPen(muted_color)
            title_font = QFont(self.font())
            title_font.setPointSize(max(10, min(13, title_font.pointSize() + 1)))
            title_font.setWeight(QFont.DemiBold)
            painter.setFont(title_font)
            painter.drawText(
                self.rect().adjusted(20, 20, -20, -20),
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

        # Le bandeau est basé sur la palette du thème, et non sur des couleurs fixes.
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
        if (
            event.button() == Qt.LeftButton
            and self.has_frame
            and self._zoom > 1.001
        ):
            self._dragging = True
            self._last_mouse = event.position()
            self._update_cursor()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._dragging:
            current = event.position()
            self._pan += current - self._last_mouse
            self._last_mouse = current
            self._clamp_pan()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self._update_cursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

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
    mode_change_requested = Signal(str)
    toggle_tracking_requested = Signal()
    toggle_annotations_requested = Signal()
    fullscreen_requested = Signal(bool)
    zoom_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("viewerWidget")
        self._current_pixmap: QPixmap | None = None
        self._fullscreen = False
        self._was_maximized = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.canvas = _VideoCanvas(self)
        # Compatibilité avec le code existant qui attend viewer.label.
        self.label = self.canvas
        self.canvas.zoom_changed.connect(self._sync_zoom_controls)
        self.canvas.zoom_changed.connect(self.zoom_changed.emit)
        root.addWidget(self.canvas, 1)

        self.toolbar = QFrame(self)
        self.toolbar.setObjectName("viewerToolbar")
        self.toolbar.setBackgroundRole(QPalette.Window)
        self.toolbar.setForegroundRole(QPalette.WindowText)
        self.toolbar.setAutoFillBackground(True)
        self.toolbar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(10, 7, 10, 7)
        bar.setSpacing(7)

        self.btn_zoom_out = self._button("−", "Réduire le zoom")
        self.btn_zoom_in = self._button("+", "Augmenter le zoom")
        self.btn_fit = self._button("Ajuster", "Adapter l'image à la fenêtre")
        self.btn_one_to_one = self._button(
            "Taille réelle",
            "Afficher les pixels à leur taille native (1 pixel image = 1 pixel écran)",
        )
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setObjectName("viewerZoomLabel")
        self.zoom_label.setMinimumWidth(48)
        self.zoom_label.setAlignment(Qt.AlignCenter)

        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setObjectName("viewerZoomSlider")
        self.zoom_slider.setRange(
            int(round(_VideoCanvas.MIN_ZOOM * 100)),
            int(round(_VideoCanvas.MAX_ZOOM * 100)),
        )
        self.zoom_slider.setValue(100)
        self.zoom_slider.setMinimumWidth(90)
        self.zoom_slider.setFixedWidth(135)
        self.zoom_slider.setToolTip("Zoom de 10 % à 500 % par rapport à l'ajustement")

        self.btn_reset_screen = self._button(
            "Réinitialiser",
            "Mettre la lecture en pause et vider l'écran sans fermer la source vidéo",
        )
        self.btn_capture = self._button("Capture", "Capturer la frame courante")
        self.btn_fullscreen = self._button("Plein écran", "Basculer en plein écran")

        bar.addWidget(self.btn_zoom_out)
        bar.addWidget(self.btn_zoom_in)
        bar.addWidget(self.zoom_slider, 1)
        bar.addWidget(self.zoom_label)
        bar.addWidget(self.btn_fit)
        bar.addWidget(self.btn_one_to_one)
        bar.addStretch(1)
        bar.addWidget(self.btn_reset_screen)
        bar.addWidget(self.btn_capture)
        bar.addWidget(self.btn_fullscreen)
        root.addWidget(self.toolbar)

        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_fit.clicked.connect(self.canvas.reset_view)
        self.btn_one_to_one.clicked.connect(self._set_native_scale)
        self.zoom_slider.valueChanged.connect(
            lambda value: self.canvas.set_zoom(value / 100.0)
        )
        self.btn_reset_screen.clicked.connect(self.reset_screen_requested.emit)
        self.btn_capture.clicked.connect(self.capture_requested.emit)
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        self._shortcuts = [
            QShortcut(QKeySequence("Ctrl+Plus"), self, activated=self.canvas.zoom_in),
            QShortcut(QKeySequence("Ctrl+Equal"), self, activated=self.canvas.zoom_in),
            QShortcut(QKeySequence("Ctrl+Minus"), self, activated=self.canvas.zoom_out),
            QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.reset_view),
            QShortcut(QKeySequence("F11"), self, activated=self._toggle_fullscreen),
        ]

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
        menu = QMenu(self)
        # Aucun jeu de couleurs local : le menu hérite du thème global Qt.
        capture_action = menu.addAction("Capturer cette frame")
        capture_action.triggered.connect(self.capture_requested.emit)
        menu.addSeparator()

        zoom_in_action = menu.addAction("Zoom avant")
        zoom_in_action.triggered.connect(self.canvas.zoom_in)
        zoom_out_action = menu.addAction("Zoom arrière")
        zoom_out_action.triggered.connect(self.canvas.zoom_out)
        reset_action = menu.addAction("Réinitialiser le zoom")
        reset_action.triggered.connect(self.canvas.reset_view)
        menu.addSeparator()

        mode_menu = menu.addMenu("Mode d'analyse")
        fish_action = mode_menu.addAction("Poissons")
        fish_action.triggered.connect(lambda: self.mode_change_requested.emit("fish"))
        waste_action = mode_menu.addAction("Déchets")
        waste_action.triggered.connect(lambda: self.mode_change_requested.emit("waste"))
        menu.addSeparator()

        tracking_action = menu.addAction("Activer / désactiver le suivi")
        tracking_action.triggered.connect(self.toggle_tracking_requested.emit)
        annotations_action = menu.addAction("Afficher / masquer les annotations")
        annotations_action.triggered.connect(self.toggle_annotations_requested.emit)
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
