# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : présentation sobre et professionnelle."""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


WIDTH, HEIGHT = 640, 420
BACKGROUND_TOP = QColor("#14243B")
BACKGROUND_BOTTOM = QColor("#0B1422")
ACCENT = QColor("#4B86D8")


class SplashScreen(QSplashScreen):
    """Écran de lancement minimal, sans éléments décoratifs superflus."""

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
        self._message = "Initialisation de Vision Lab…"
        self._progress_offset = 0.0

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._advance_loading)
        self._timer.start()

    @staticmethod
    def _load_logo() -> QPixmap:
        # Le PNG maître est plus détaillé que l'icône multi-tailles ICO.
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
            screen = QApplication.primaryScreen()
            ratio = max(1.0, float(screen.devicePixelRatio() if screen else 1.0))
            logo = source.scaled(
                round(104 * ratio),
                round(104 * ratio),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo.setDevicePixelRatio(ratio)
            return logo
        return QPixmap()

    @staticmethod
    def _font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def _advance_loading(self) -> None:
        self._progress_offset = (self._progress_offset + 3.0) % 260.0
        self.update()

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
            self._timer.start()

    def drawContents(self, painter: QPainter) -> None:
        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        card = QRectF(1, 1, WIDTH - 2, HEIGHT - 2)
        clip = QPainterPath()
        clip.addRoundedRect(card, 12, 12)
        painter.setClipPath(clip)

        background = QLinearGradient(0, 0, 0, HEIGHT)
        background.setColorAt(0.0, BACKGROUND_TOP)
        background.setColorAt(1.0, BACKGROUND_BOTTOM)
        painter.fillRect(card, background)

        if not self._logo.isNull():
            size = self._logo.deviceIndependentSize()
            logo_rect = QRectF((WIDTH - size.width()) / 2, 68, size.width(), size.height())
            painter.drawPixmap(logo_rect, self._logo, QRectF(self._logo.rect()))

        painter.setPen(QColor("#F4F7FB"))
        painter.setFont(self._font(30, QFont.Weight.DemiBold))
        painter.drawText(QRectF(35, 190, WIDTH - 70, 43), Qt.AlignmentFlag.AlignCenter, "Vision Lab")

        painter.setPen(QColor("#AABBD1"))
        painter.setFont(self._font(10, QFont.Weight.Medium))
        painter.drawText(
            QRectF(35, 235, WIDTH - 70, 22),
            Qt.AlignmentFlag.AlignCenter,
            "COMPUTER VISION  |  IMAGE ANALYSIS",
        )

        painter.setPen(QColor("#C5D2E2"))
        painter.setFont(self._font(11))
        painter.drawText(
            QRectF(35, 274, WIDTH - 70, 22),
            Qt.AlignmentFlag.AlignCenter,
            "POISSONS RÉCIFAUX  ·  DÉCHETS MÉNAGERS",
        )

        # Indicateur d'activité fin et discret, sans faux pourcentage.
        track = QRectF(176, 330, WIDTH - 352, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 32))
        painter.drawRoundedRect(track, 1.5, 1.5)
        segment_width = 74.0
        left = track.left() + (self._progress_offset / 260.0) * (track.width() + segment_width) - segment_width
        segment = QRectF(left, track.top(), segment_width, track.height()).intersected(track)
        painter.setBrush(ACCENT)
        painter.drawRoundedRect(segment, 1.5, 1.5)

        painter.setPen(QColor("#D0D9E6"))
        painter.setFont(self._font(11))
        status = painter.fontMetrics().elidedText(
            self._message, Qt.TextElideMode.ElideRight, WIDTH - 80
        )
        painter.drawText(QRectF(40, 346, WIDTH - 80, 22), Qt.AlignmentFlag.AlignCenter, status)

        painter.setPen(QColor("#74869F"))
        painter.setFont(self._font(10))
        painter.drawText(QRectF(30, 382, WIDTH - 60, 18), Qt.AlignmentFlag.AlignCenter, self._version)

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(150, 174, 205, 48), 1))
        painter.drawRoundedRect(card, 12, 12)
        painter.restore()
