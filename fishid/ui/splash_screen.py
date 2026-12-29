"""Écran de démarrage animé de Vision Lab."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontDatabase,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


WIDTH = 560
HEIGHT = 360
SIDE = 184
ACCENT = QColor("#49A6FF")
MODULES = (
    ("DÉCHETS MÉNAGERS", "Classification et analyse des déchets"),
    ("POISSONS RÉCIFAUX", "Identification de la biodiversité marine"),
    ("DÉTECTION ET SUIVI", "Localisation et suivi des trajectoires"),
    ("INDICATEURS ET RAPPORTS", "Historique et export des analyses"),
)


def _resolve_display_font() -> str:
    """Privilégie Charter lorsqu'elle est installée, sinon une police système."""
    available = set(QFontDatabase.families())
    for family in ("Charter", "Georgia", "Segoe UI", "Arial"):
        if family in available:
            return family
    return "Sans Serif"


class SplashScreen(QSplashScreen):
    """Écran d'accueil compact avec une animation légère pilotée par QTimer."""

    def __init__(self, version: str = "Vision Lab v1.0.3") -> None:
        canvas = QPixmap(WIDTH, HEIGHT)
        canvas.fill(Qt.GlobalColor.transparent)
        super().__init__(canvas)

        self.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(WIDTH, HEIGHT)

        self._display_font_family = _resolve_display_font()
        self._logo = self._load_logo()
        self._version = str(version or "Vision Lab")
        self._message = "Initialisation de Vision Lab…"
        self._start = time.monotonic()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)
        self._timer.start()

    @staticmethod
    def _load_logo() -> QPixmap:
        """Charge prioritairement l'icône officielle de l'application."""
        screen = QApplication.primaryScreen()
        ratio = max(
            1.0,
            float(screen.devicePixelRatio()) if screen is not None else 1.0,
        )
        target_size = round(104 * ratio)

        for asset in (
            "assets/logos/icon.png",
            "assets/logos/emblem.png",
            "assets/logos/icon3.png",
        ):
            path = find_asset_path(asset)
            if not path:
                continue
            source = QPixmap(path)
            if source.isNull():
                continue
            logo = source.scaled(
                target_size,
                target_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo.setDevicePixelRatio(ratio)
            return logo
        return QPixmap()

    def _font(
        self,
        size: int,
        weight: QFont.Weight = QFont.Weight.Normal,
        spacing: float = 0.0,
    ) -> QFont:
        font = QFont(self._display_font_family)
        font.setPixelSize(size)
        font.setWeight(weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    def set_message(self, message: str) -> None:
        self._message = str(message or "")
        self.repaint()
        QApplication.processEvents()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def drawContents(self, painter: QPainter) -> None:
        elapsed = time.monotonic() - self._start
        pulse = (math.sin(elapsed * 1.7) + 1.0) / 2.0

        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        card = QRectF(0.5, 0.5, WIDTH - 1, HEIGHT - 1)
        clip = QPainterPath()
        clip.addRoundedRect(card, 18, 18)
        painter.setClipPath(clip)

        # Fond bleu nuit et halos animés.
        painter.fillRect(card, QColor("#0A1220"))
        halo = QRadialGradient(QPointF(80, 70), 250)
        halo.setColorAt(0.0, QColor(35, 92, 157, 115))
        halo.setColorAt(1.0, QColor(10, 18, 32, 0))
        painter.fillRect(card, QBrush(halo))

        # Lueur circulaire animée autour de l'identité visuelle.
        center = QPointF(SIDE / 2, 132)
        ring = QConicalGradient(center, (elapsed * 28.0) % 360.0)
        ring.setColorAt(0.0, QColor("#55C5FF"))
        ring.setColorAt(0.35, QColor("#2864B8"))
        ring.setColorAt(0.7, QColor("#142C50"))
        ring.setColorAt(1.0, QColor("#55C5FF"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QBrush(ring), 2.0 + pulse * 1.5))
        painter.drawEllipse(center, 67 + pulse * 3, 67 + pulse * 3)
        painter.setPen(QPen(QColor(80, 155, 225, 45), 1))
        painter.drawEllipse(center, 76, 76)

        if not self._logo.isNull():
            size = self._logo.deviceIndependentSize()
            painter.drawPixmap(
                QPointF(center.x() - size.width() / 2,
                        center.y() - size.height() / 2),
                self._logo,
            )

        self._draw_text(
            painter, QRectF(0, 222, SIDE, 38), "Vision Lab",
            self._font(27, QFont.Weight.DemiBold), "#F4F8FF",
            Qt.AlignmentFlag.AlignCenter,
        )
        self._draw_text(
            painter, QRectF(0, 263, SIDE, 20), self._version,
            self._font(10), "#8298B8", Qt.AlignmentFlag.AlignCenter,
        )

        left = SIDE + 28
        content_width = WIDTH - left - 28
        self._draw_text(
            painter, QRectF(left, 34, content_width, 30),
            "VISION PAR ORDINATEUR",
            self._font(11, QFont.Weight.Bold, 1.4), "#69B9F5",
        )
        self._draw_text(
            painter, QRectF(left, 62, content_width, 34),
            "Comprendre le vivant et\nvaloriser les ressources",
            self._font(17, QFont.Weight.DemiBold), "#F1F6FF",
        )

        for index, (title, detail) in enumerate(MODULES):
            top = 126 + index * 43
            painter.setPen(QPen(QColor("#20334E"), 1))
            painter.drawLine(QPointF(left, top - 7),
                             QPointF(WIDTH - 26, top - 7))
            self._draw_text(
                painter, QRectF(left, top, content_width, 17),
                title, self._font(11, QFont.Weight.Bold), "#D8E6F8",
            )
            self._draw_text(
                painter, QRectF(left, top + 17, content_width, 16),
                detail, self._font(10), "#8197B7",
            )

        self._draw_text(
            painter, QRectF(left, 316, content_width, 17),
            self._message, self._font(10), "#A9BFDE",
        )
        track = QRectF(left, 340, content_width, 2)
        painter.fillRect(track, QColor("#263B59"))
        segment_width = 76.0
        head = (
            track.left() - segment_width
            + ((elapsed * 0.55) % 1.0) * (track.width() + segment_width)
        )
        painter.fillRect(
            QRectF(head, track.top(), segment_width, track.height()).intersected(track),
            ACCENT,
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#304766"), 1))
        painter.drawRoundedRect(card, 18, 18)
        painter.restore()

    @staticmethod
    def _draw_text(
        painter: QPainter,
        area: QRectF,
        text: str,
        font: QFont,
        color: str,
        align: Qt.AlignmentFlag = (
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        ),
    ) -> None:
        painter.setFont(font)
        painter.setPen(QColor(color))
        displayed_text = painter.fontMetrics().elidedText(
            str(text).replace("\\n", " "),
            Qt.TextElideMode.ElideRight,
            max(0, int(area.width())),
        )
        painter.drawText(area, align, displayed_text)
