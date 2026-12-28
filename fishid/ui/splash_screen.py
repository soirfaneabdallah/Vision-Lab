# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : sobre, élégant et proche de l'identité initiale."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QConicalGradient, QFont, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


WIDTH, HEIGHT = 640, 420
ACCENT = QColor("#3978D8")
CYAN = QColor("#65D5F2")


class SplashScreen(QSplashScreen):
    """Carte de lancement animée avec un design discret et institutionnel."""

    def __init__(self, version: str = "Version 1.0.3") -> None:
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

        self._version = str(version or "Version 1.0.3")
        self._message = "Initialisation de Vision Lab…"
        self._started_at = time.monotonic()
        self._logo = self._load_logo()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self.update)
        self._timer.start()

    @staticmethod
    def _load_logo() -> QPixmap:
        for asset in (
            "assets/logos/emblem.png",
            "assets/logos/icon.png",
            "assets/logos/icon3.png",
        ):
            path = find_asset_path(asset)
            if path:
                logo = QPixmap(path)
                if not logo.isNull():
                    return logo.scaled(
                        92, 92,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
        return QPixmap()

    @staticmethod
    def _font(size: int, weight: QFont.Weight = QFont.Weight.Normal,
              spacing: float = 0.0) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        return font

    def set_message(self, message: str) -> None:
        self._message = str(message or "")
        self.repaint()
        QApplication.processEvents()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._timer.isActive():
            self._started_at = time.monotonic()
            self._timer.start()

    def _draw_logo(self, painter: QPainter, elapsed: float) -> None:
        center = QPointF(WIDTH / 2, 153)
        ring = QRectF(center.x() - 63, center.y() - 63, 126, 126)

        halo = QRadialGradient(center, 142)
        halo.setColorAt(0.0, QColor(49, 111, 207, 48))
        halo.setColorAt(1.0, QColor(49, 111, 207, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, 142, 142)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(190, 215, 250, 35), 1.4))
        painter.drawEllipse(ring)

        rotation = (elapsed * 105.0) % 360.0
        arc = QConicalGradient(center, -rotation)
        arc.setColorAt(0.0, CYAN)
        arc.setColorAt(0.22, ACCENT)
        arc.setColorAt(0.42, QColor(57, 120, 216, 0))
        arc.setColorAt(1.0, QColor(57, 120, 216, 0))
        painter.setPen(QPen(
            arc, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
        ))
        painter.drawArc(ring, int(rotation * 16), 105 * 16)

        if not self._logo.isNull():
            rect = QRectF(
                center.x() - self._logo.width() / 2,
                center.y() - self._logo.height() / 2,
                self._logo.width(), self._logo.height(),
            )
            painter.drawPixmap(rect, self._logo, QRectF(self._logo.rect()))
        else:
            painter.setPen(QPen(QColor("#DCEAFF"), 1.5))
            painter.setBrush(QColor(57, 120, 216, 45))
            painter.drawEllipse(center, 34, 34)
            painter.setFont(self._font(24, QFont.Weight.DemiBold))
            painter.drawText(
                QRectF(center.x() - 30, center.y() - 24, 60, 48),
                Qt.AlignmentFlag.AlignCenter, "VL",
            )

    def _draw_loading(self, painter: QPainter, elapsed: float) -> None:
        track = QRectF(166, 337, WIDTH - 332, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 27))
        painter.drawRoundedRect(track, 2, 2)

        segment_width = 86.0
        phase = (elapsed * 0.62) % 1.0
        eased = phase * phase * (3.0 - 2.0 * phase)
        left = track.left() - segment_width + eased * (
            track.width() + segment_width
        )
        visible = QRectF(
            left, track.top(), segment_width, track.height()
        ).intersected(track)

        gradient = QLinearGradient(left, 0, left + segment_width, 0)
        gradient.setColorAt(0.0, ACCENT)
        gradient.setColorAt(1.0, CYAN)
        painter.setBrush(gradient)
        painter.drawRoundedRect(visible, 2, 2)

    def drawContents(self, painter: QPainter) -> None:
        elapsed = max(0.0, time.monotonic() - self._started_at)
        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        card = QRectF(1, 1, WIDTH - 2, HEIGHT - 2)
        clip = QPainterPath()
        clip.addRoundedRect(card, 21, 21)
        painter.setClipPath(clip)

        background = QLinearGradient(0, 0, 0, HEIGHT)
        background.setColorAt(0.0, QColor("#142541"))
        background.setColorAt(1.0, QColor("#080E19"))
        painter.fillRect(card, background)

        halo = QRadialGradient(QPointF(WIDTH / 2, 145), 235)
        halo.setColorAt(0.0, QColor(47, 111, 219, 62))
        halo.setColorAt(1.0, QColor(47, 111, 219, 0))
        painter.fillRect(card, halo)

        painter.setPen(QColor("#F2F6FF"))
        painter.setFont(self._font(33, QFont.Weight.DemiBold, 0.3))
        painter.drawText(
            QRectF(30, 31, WIDTH - 60, 45),
            Qt.AlignmentFlag.AlignCenter, "Vision Lab",
        )

        painter.setPen(QColor("#91ADD5"))
        painter.setFont(self._font(9, QFont.Weight.DemiBold, 1.7))
        painter.drawText(
            QRectF(28, 78, WIDTH - 56, 20),
            Qt.AlignmentFlag.AlignCenter,
            "COMPUTER VISION & INTELLIGENT IMAGE ANALYSIS",
        )

        self._draw_logo(painter, elapsed)

        painter.setPen(QColor("#DCE6F5"))
        painter.setFont(self._font(11, QFont.Weight.Medium, 0.55))
        painter.drawText(
            QRectF(30, 246, WIDTH - 60, 23),
            Qt.AlignmentFlag.AlignCenter,
            "POISSONS RÉCIFAUX  ·  DÉCHETS MÉNAGERS",
        )

        painter.setPen(QPen(QColor(145, 174, 218, 45), 1))
        painter.drawLine(190, 291, WIDTH - 190, 291)

        painter.setPen(QColor("#B9C9DF"))
        painter.setFont(self._font(12))
        status_rect = QRectF(55, 303, WIDTH - 110, 23)
        status = painter.fontMetrics().elidedText(
            self._message, Qt.TextElideMode.ElideRight,
            int(status_rect.width()),
        )
        painter.drawText(
            status_rect, Qt.AlignmentFlag.AlignCenter, status
        )

        self._draw_loading(painter, elapsed)

        painter.setPen(QColor("#7185A4"))
        painter.setFont(self._font(10))
        painter.drawText(
            QRectF(30, 354, WIDTH - 60, 22),
            Qt.AlignmentFlag.AlignCenter, self._version,
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(120, 158, 218, 65), 1))
        painter.drawRoundedRect(card, 21, 21)
        painter.restore()
