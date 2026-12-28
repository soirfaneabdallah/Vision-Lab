# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : logo en orbite et chargement animé."""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QFontDatabase,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


WIDTH = 640
HEIGHT = 420

ACCENT = QColor("#2F6FDB")
CYAN = QColor("#5FD4FF")
TEXT_PRIMARY = QColor("#F4F8FF")
TEXT_SECONDARY = QColor("#C5D3EA")
TEXT_MUTED = QColor("#7185A5")

# La police Charter est prioritaire. Georgia sert uniquement de repli si
# Charter/Bitstream Charter n'est pas installée sur le poste Windows.
def _resolve_display_font() -> str:
    available = {family.casefold(): family for family in QFontDatabase().families()}
    for candidate in ("Charter", "Bitstream Charter", "XCharter"):
        if candidate.casefold() in available:
            return available[candidate.casefold()]
    return available.get("georgia", "Charter")


class SplashScreen(QSplashScreen):
    """Splash screen animé, indépendant de l'interface principale."""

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

        # QApplication existe déjà à ce stade : QFontDatabase peut être utilisé.
        self._display_font_family = _resolve_display_font()
        self._logo = self._load_logo()
        self._version = str(version or "Vision Lab")
        self._message = "Initialisation de Vision Lab…"
        self._start_time = time.monotonic()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)
        self._timer.start()

    @staticmethod
    def _load_logo() -> QPixmap:
        """Charge le logo source en conservant sa netteté sur écran HiDPI."""
        screen = QApplication.primaryScreen()
        ratio = max(
            1.0,
            float(screen.devicePixelRatio()) if screen is not None else 1.0,
        )
        target_size = round(112 * ratio)

        for asset in (
            "assets/logos/emblem.png",
            "assets/logos/icon.png",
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
        font.setStyleHint(QFont.StyleHint.Serif)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    def set_message(self, message: str) -> None:
        """Met à jour le message affiché pendant le démarrage."""
        self._message = str(message or "")
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def drawContents(self, painter: QPainter) -> None:
        elapsed = time.monotonic() - self._start_time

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

        # Fond bleu nuit avec une légère variation verticale.
        background = QLinearGradient(0, 0, 0, HEIGHT)
        background.setColorAt(0.0, QColor("#132440"))
        background.setColorAt(1.0, QColor("#070C16"))
        painter.fillRect(card, background)

        # Halo central doux : il met le logo en valeur sans surcharger l'écran.
        center = QPointF(WIDTH / 2, 130)
        halo = QRadialGradient(center, 210)
        halo.setColorAt(0.0, QColor(47, 111, 219, 88))
        halo.setColorAt(0.48, QColor(34, 83, 158, 34))
        halo.setColorAt(1.0, QColor(47, 111, 219, 0))
        painter.fillRect(card, halo)

        # Orbite circulaire et arc lumineux animé autour du logo.
        orbit = QRectF(center.x() - 68, center.y() - 68, 136, 136)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 25), 1.5))
        painter.drawEllipse(orbit)

        sweep = QConicalGradient(center, -elapsed * 150.0)
        sweep.setColorAt(0.00, CYAN)
        sweep.setColorAt(0.12, QColor(47, 111, 219, 150))
        sweep.setColorAt(0.36, QColor(47, 111, 219, 0))
        sweep.setColorAt(1.00, QColor(47, 111, 219, 0))
        painter.setPen(QPen(sweep, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(orbit, 0, 360 * 16)

        if not self._logo.isNull():
            size = self._logo.deviceIndependentSize()
            logo_position = QPointF(
                center.x() - size.width() / 2,
                center.y() - size.height() / 2,
            )
            painter.drawPixmap(logo_position, self._logo)

        # Identité de l'application.
        self._draw_text(
            painter,
            216,
            48,
            "Vision Lab",
            self._font(36, QFont.Weight.DemiBold, 0.4),
            TEXT_PRIMARY,
        )
        self._draw_text(
            painter,
            266,
            24,
            "COMPUTER VISION  ·  IMAGE ANALYSIS",
            self._font(10, QFont.Weight.DemiBold, 1.8),
            QColor("#82A9E5"),
        )
        self._draw_text(
            painter,
            292,
            22,
            "POISSONS RÉCIFAUX  ·  DÉCHETS MÉNAGERS",
            self._font(10, QFont.Weight.Medium, 0.7),
            QColor("#AFC1DA"),
        )

        # Barre indéterminée : le mouvement ne simule pas un pourcentage.
        track = QRectF(170, 337, WIDTH - 340, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 30))
        painter.drawRoundedRect(track, 2, 2)

        phase = (elapsed * 0.7) % 1.0
        eased = phase * phase * (3.0 - 2.0 * phase)
        segment_width = 100.0
        segment_left = track.left() - segment_width + eased * (
            track.width() + segment_width
        )
        segment = QRectF(
            segment_left,
            track.top(),
            segment_width,
            track.height(),
        ).intersected(track)

        progress_gradient = QLinearGradient(
            segment_left, 0, segment_left + segment_width, 0
        )
        progress_gradient.setColorAt(0.0, ACCENT)
        progress_gradient.setColorAt(1.0, CYAN)
        painter.setBrush(progress_gradient)
        painter.drawRoundedRect(segment, 2, 2)

        self._draw_text(
            painter,
            353,
            22,
            self._message,
            self._font(12, QFont.Weight.Medium),
            TEXT_SECONDARY,
        )
        self._draw_text(
            painter,
            386,
            18,
            self._version,
            self._font(10),
            TEXT_MUTED,
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(127, 168, 232, 62), 1))
        painter.drawRoundedRect(card, 22, 22)
        painter.restore()

    @staticmethod
    def _draw_text(
        painter: QPainter,
        top: int,
        height: int,
        text: str,
        font: QFont,
        color: QColor,
    ) -> None:
        painter.setFont(font)
        painter.setPen(color)
        displayed_text = painter.fontMetrics().elidedText(
            text,
            Qt.TextElideMode.ElideRight,
            WIDTH - 60,
        )
        painter.drawText(
            QRectF(30, top, WIDTH - 60, height),
            Qt.AlignmentFlag.AlignCenter,
            displayed_text,
        )
