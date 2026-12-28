# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : carte sombre, logo central et chargement discret."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


WIDTH, HEIGHT = 640, 420
ACCENT = QColor("#3978D8")
CYAN = QColor("#65D5F2")


class SplashScreen(QSplashScreen):
    """Animation légère, conçue pour rester proche de l'écran de démarrage initial."""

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

        self._logo = self._load_logo()
        self._version = str(version or "Version 1.0.3")
        self._message = "Chargement des modèles…"
        self._started_at = time.monotonic()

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
            if not path:
                continue

            logo = QPixmap(path)
            if logo.isNull():
                continue

            # Préserve la netteté du logo sur les écrans haute densité.
            ratio = max(1.0, QApplication.primaryScreen().devicePixelRatio()
                        if QApplication.primaryScreen() else 1.0)
            logo = logo.scaled(
                round(96 * ratio),
                round(96 * ratio),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo.setDevicePixelRatio(ratio)
            return logo

        return QPixmap()

    @staticmethod
    def _font(
        size: int,
        weight: QFont.Weight = QFont.Weight.Normal,
        spacing: float = 0.0,
    ) -> QFont:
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
        center = QPointF(WIDTH / 2, 130)
        ring = QRectF(center.x() - 66, center.y() - 66, 132, 132)

        # Halo très léger pour détacher le logo du fond sans effet excessif.
        halo = QRadialGradient(center, 174)
        halo.setColorAt(0.0, QColor(47, 111, 219, 54))
        halo.setColorAt(1.0, QColor(47, 111, 219, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, 174, 174)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(205, 222, 248, 34), 1.5))
        painter.drawEllipse(ring)

        # Un arc court tourne lentement autour du logo.
        rotation = (elapsed * 90.0) % 360.0
        sweep = QConicalGradient(center, -rotation)
        sweep.setColorAt(0.0, CYAN)
        sweep.setColorAt(0.28, ACCENT)
        sweep.setColorAt(0.48, QColor(57, 120, 216, 0))
        sweep.setColorAt(1.0, QColor(57, 120, 216, 0))
        painter.setPen(
            QPen(sweep, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawArc(ring, int(rotation * 16), 105 * 16)

        if not self._logo.isNull():
            size = self._logo.deviceIndependentSize()
            target = QRectF(
                center.x() - size.width() / 2,
                center.y() - size.height() / 2,
                size.width(),
                size.height(),
            )
            painter.drawPixmap(target, self._logo, QRectF(self._logo.rect()))
        else:
            painter.setPen(QPen(QColor("#E5EEFC"), 1.4))
            painter.setBrush(QColor(57, 120, 216, 38))
            painter.drawEllipse(center, 34, 34)
            painter.setFont(self._font(23, QFont.Weight.DemiBold))
            painter.drawText(
                QRectF(center.x() - 30, center.y() - 23, 60, 46),
                Qt.AlignmentFlag.AlignCenter,
                "VL",
            )

    def _draw_loading(self, painter: QPainter, elapsed: float) -> None:
        track = QRectF(170, 326, WIDTH - 340, 4)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 25))
        painter.drawRoundedRect(track, 2, 2)

        # Barre indéterminée : elle indique l'activité sans inventer un pourcentage.
        segment_width = 88.0
        phase = (elapsed * 0.62) % 1.0
        eased = phase * phase * (3.0 - 2.0 * phase)
        left = track.left() - segment_width + eased * (
            track.width() + segment_width
        )
        segment = QRectF(
            left, track.top(), segment_width, track.height()
        ).intersected(track)

        gradient = QLinearGradient(left, 0, left + segment_width, 0)
        gradient.setColorAt(0.0, ACCENT)
        gradient.setColorAt(1.0, CYAN)
        painter.setBrush(gradient)
        painter.drawRoundedRect(segment, 2, 2)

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
        clip.addRoundedRect(card, 22, 22)
        painter.setClipPath(clip)

        background = QLinearGradient(0, 0, 0, HEIGHT)
        background.setColorAt(0.0, QColor("#142541"))
        background.setColorAt(1.0, QColor("#080E19"))
        painter.fillRect(card, background)

        self._draw_logo(painter, elapsed)

        self._text(
            painter,
            222,
            46,
            "Vision Lab",
            self._font(36, QFont.Weight.DemiBold, 0.4),
            "#F4F7FD",
        )
        self._text(
            painter,
            270,
            20,
            "COMPUTER VISION & INTELLIGENT IMAGE ANALYSIS",
            self._font(10, QFont.Weight.DemiBold, 1.8),
            "#91ADD5",
        )

        # Les deux domaines réels de l'application.
        self._text(
            painter,
            294,
            20,
            "POISSONS RÉCIFAUX  ·  DÉCHETS MÉNAGERS",
            self._font(10, QFont.Weight.Medium, 0.8),
            "#AFC4E2",
        )

        self._draw_loading(painter, elapsed)

        self._text(
            painter,
            342,
            22,
            self._message,
            self._font(12, QFont.Weight.Normal),
            "#C5D3E8",
        )
        self._text(
            painter,
            382,
            18,
            self._version,
            self._font(10, QFont.Weight.Normal, 0.2),
            "#7185A4",
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(127, 160, 215, 58), 1))
        painter.drawRoundedRect(card, 22, 22)
        painter.restore()

    def _text(
        self,
        painter: QPainter,
        top: int,
        height: int,
        text: str,
        font: QFont,
        color: str,
    ) -> None:
        painter.setFont(font)
        painter.setPen(QColor(color))
        available_width = WIDTH - 60
        display_text = painter.fontMetrics().elidedText(
            str(text),
            Qt.TextElideMode.ElideRight,
            available_width,
        )
        painter.drawText(
            QRectF(30, top, available_width, height),
            Qt.AlignmentFlag.AlignCenter,
            display_text,
        )
