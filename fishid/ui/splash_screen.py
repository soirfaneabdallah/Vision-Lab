# fishid/ui/splash_screen.py
"""Écran de démarrage premium de Vision Lab.

Carte sombre haute définition, halo lumineux, emblème central en orbite et
indicateur de chargement indéterminé. L'animation utilise l'horloge monotone
pour rester régulière quelle que soit la cadence réelle de rafraîchissement.
"""
from __future__ import annotations

import math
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


WIDTH = 720
HEIGHT = 460

BACKGROUND_TOP = QColor("#101D32")
BACKGROUND_BOTTOM = QColor("#070B13")
ACCENT = QColor("#4C8DFF")
CYAN = QColor("#69DFFF")
TEXT_PRIMARY = QColor("#F4F7FF")
TEXT_SECONDARY = QColor("#A9BBD6")
TEXT_MUTED = QColor("#7185A5")


class SplashScreen(QSplashScreen):
    """Écran de démarrage animé, sans dépendance à une progression artificielle."""

    def __init__(self, version: str = "Version 1.0.3") -> None:
        # Le pixmap transparent sert de surface de dessin. Toute l'interface
        # est peinte dans drawContents afin de rester nette sur les écrans HiDPI.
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
        self._animation_timer = QTimer(self)
        self._animation_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._animation_timer.setInterval(16)
        self._animation_timer.timeout.connect(self.update)

        self._logo = self._load_logo()
        self._stars = (
            (62, 76, 1.2, 0.30),
            (126, 142, 1.0, 0.22),
            (204, 58, 1.4, 0.32),
            (292, 104, 1.0, 0.20),
            (425, 66, 1.2, 0.24),
            (548, 116, 1.0, 0.28),
            (646, 74, 1.4, 0.24),
            (90, 270, 1.0, 0.18),
            (620, 278, 1.2, 0.20),
            (172, 350, 1.0, 0.18),
            (548, 360, 1.0, 0.22),
        )
        self._animation_timer.start()

    @staticmethod
    def _load_logo() -> QPixmap:
        """Charge l'emblème avec plusieurs chemins de repli."""
        for asset in (
            "assets/logos/emblem.png",
            "assets/logos/icon.png",
            "assets/logos/icon3.png",
        ):
            path = find_asset_path(asset)
            if not path:
                continue
            candidate = QPixmap(path)
            if not candidate.isNull():
                return candidate
        return QPixmap()

    @staticmethod
    def _font(
        size: int,
        weight: QFont.Weight = QFont.Weight.Normal,
        letter_spacing: float = 0.0,
    ) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, letter_spacing)
        return font

    def set_message(self, message: str) -> None:
        """Actualise le statut affiché pendant l'initialisation."""
        self._message = str(message or "")
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._animation_timer.isActive():
            self._started_at = time.monotonic()
            self._animation_timer.start()

    def hideEvent(self, event) -> None:
        self._animation_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._animation_timer.stop()
        super().closeEvent(event)

    def _draw_background(self, painter: QPainter, card: QRectF) -> None:
        background = QLinearGradient(card.topLeft(), card.bottomLeft())
        background.setColorAt(0.0, BACKGROUND_TOP)
        background.setColorAt(0.55, QColor("#0B1424"))
        background.setColorAt(1.0, BACKGROUND_BOTTOM)
        painter.fillRect(card, background)

        # Lumières diffuses : elles donnent du relief sans surcharger l'écran.
        for center, radius, color in (
            (QPointF(WIDTH * 0.50, 150), 250, QColor(43, 105, 210, 74)),
            (QPointF(WIDTH * 0.12, 30), 190, QColor(40, 105, 190, 25)),
            (QPointF(WIDTH * 0.88, 300), 210, QColor(24, 153, 190, 20)),
        ):
            glow = QRadialGradient(center, radius)
            glow.setColorAt(0.0, color)
            glow.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 0))
            painter.fillRect(card, glow)

        # Grille technique extrêmement discrète dans le fond.
        painter.save()
        painter.setPen(QPen(QColor(142, 178, 230, 10), 1))
        step = 32
        x = 20
        while x < WIDTH:
            painter.drawLine(x, 0, x, HEIGHT)
            x += step
        y = 18
        while y < HEIGHT:
            painter.drawLine(0, y, WIDTH, y)
            y += step
        painter.restore()

    def _draw_particles(self, painter: QPainter, elapsed: float) -> None:
        painter.save()
        for index, (x, y, radius, phase) in enumerate(self._stars):
            pulse = 0.5 + 0.5 * math.sin(elapsed * 1.15 + index * 0.83 + phase)
            alpha = int(28 + pulse * 70)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(160, 205, 255, alpha))
            painter.drawEllipse(QPointF(x, y), radius, radius)
        painter.restore()

    def _draw_emblem(self, painter: QPainter, center: QPointF, elapsed: float) -> None:
        painter.save()

        # Disque lumineux derrière l'emblème.
        halo = QRadialGradient(center, 112)
        halo.setColorAt(0.0, QColor(54, 126, 255, 54))
        halo.setColorAt(0.52, QColor(35, 105, 220, 20))
        halo.setColorAt(1.0, QColor(35, 105, 220, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, 112, 112)

        # Anneaux orbitaux fins.
        orbit = QRectF(center.x() - 69, center.y() - 69, 138, 138)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(190, 215, 255, 34), 1.2))
        painter.drawEllipse(orbit)

        inner_orbit = QRectF(center.x() - 82, center.y() - 82, 164, 164)
        painter.setPen(QPen(QColor(135, 174, 235, 24), 1, Qt.PenStyle.DashLine))
        painter.drawEllipse(inner_orbit)

        # Arc coloré animé, rendu en segments pour conserver des extrémités nettes.
        rotation = (elapsed * 92.0) % 360.0
        arc_gradient = QConicalGradient(center, -rotation)
        arc_gradient.setColorAt(0.00, CYAN)
        arc_gradient.setColorAt(0.18, ACCENT)
        arc_gradient.setColorAt(0.38, QColor(76, 141, 255, 0))
        arc_gradient.setColorAt(1.00, QColor(76, 141, 255, 0))
        painter.setPen(QPen(arc_gradient, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(orbit, int(rotation * 16), 112 * 16)

        # Petit satellite lumineux sur l'orbite.
        satellite_angle = math.radians(rotation - 28)
        satellite = QPointF(
            center.x() + 69 * math.cos(satellite_angle),
            center.y() - 69 * math.sin(satellite_angle),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(105, 222, 255, 45))
        painter.drawEllipse(satellite, 8, 8)
        painter.setBrush(CYAN)
        painter.drawEllipse(satellite, 3.2, 3.2)

        if not self._logo.isNull():
            logo = self._logo.scaled(
                88,
                88,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_rect = QRectF(
                center.x() - logo.width() / 2,
                center.y() - logo.height() / 2,
                logo.width(),
                logo.height(),
            )
            painter.setOpacity(0.98)
            painter.drawPixmap(logo_rect, logo, QRectF(logo.rect()))
            painter.setOpacity(1.0)
        else:
            # Repli typographique si aucun fichier de logo n'est disponible.
            painter.setPen(QPen(QColor(220, 237, 255, 210), 2))
            painter.setBrush(QColor(47, 111, 219, 70))
            painter.drawEllipse(center, 34, 34)
            painter.setFont(self._font(28, QFont.Weight.DemiBold))
            painter.drawText(QRectF(center.x() - 30, center.y() - 25, 60, 50),
                             Qt.AlignmentFlag.AlignCenter, "VL")

        painter.restore()

    def _draw_loading(self, painter: QPainter, elapsed: float) -> None:
        track = QRectF(190, 374, WIDTH - 380, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 24))
        painter.drawRoundedRect(track, 2, 2)

        # Segment indéterminé : aucun faux pourcentage n'est affiché.
        segment_width = 112.0
        travel = track.width() + segment_width
        phase = (elapsed * 0.72) % 1.0
        eased = phase * phase * (3.0 - 2.0 * phase)
        left = track.left() - segment_width + eased * travel
        segment = QRectF(left, track.top(), segment_width, track.height()).intersected(track)

        gradient = QLinearGradient(left, 0, left + segment_width, 0)
        gradient.setColorAt(0.0, ACCENT)
        gradient.setColorAt(0.55, QColor("#5AAEFF"))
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
        clip.addRoundedRect(card, 25, 25)
        painter.setClipPath(clip)

        self._draw_background(painter, card)
        self._draw_particles(painter, elapsed)

        center = QPointF(WIDTH / 2, 151)
        self._draw_emblem(painter, center, elapsed)

        # Identité de marque.
        painter.setPen(TEXT_PRIMARY)
        painter.setFont(self._font(37, QFont.Weight.DemiBold, 0.2))
        painter.drawText(QRectF(35, 238, WIDTH - 70, 48),
                         Qt.AlignmentFlag.AlignCenter, "Vision Lab")

        painter.setPen(QColor("#8FB8F4"))
        painter.setFont(self._font(10, QFont.Weight.DemiBold, 2.25))
        painter.drawText(
            QRectF(35, 285, WIDTH - 70, 22),
            Qt.AlignmentFlag.AlignCenter,
            "COMPUTER VISION  ·  REEF FISH MONITORING  ·  HOUSEHOLD WASTE CLASSIFICATION",
        )

        # Filet de séparation et statut.
        painter.setPen(QPen(QColor(150, 184, 235, 35), 1))
        painter.drawLine(210, 330, WIDTH - 210, 330)

        pulse = 0.65 + 0.35 * math.sin(elapsed * 3.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(92, 211, 164, int(120 * pulse)))
        painter.drawEllipse(QPointF(224, 352), 5.5, 5.5)
        painter.setBrush(QColor("#65D9AC"))
        painter.drawEllipse(QPointF(224, 352), 2.5, 2.5)

        painter.setPen(TEXT_SECONDARY)
        painter.setFont(self._font(12, QFont.Weight.Medium))
        status_rect = QRectF(240, 340, WIDTH - 280, 25)
        status = painter.fontMetrics().elidedText(
            self._message, Qt.TextElideMode.ElideRight, int(status_rect.width())
        )
        painter.drawText(status_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         status)

        self._draw_loading(painter, elapsed)

        painter.setPen(TEXT_MUTED)
        painter.setFont(self._font(10, QFont.Weight.Medium, 0.35))
        painter.drawText(
            QRectF(30, 397, WIDTH - 60, 22),
            Qt.AlignmentFlag.AlignCenter,
            self._version,
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(122, 164, 230, 70), 1))
        painter.drawRoundedRect(card, 25, 25)
        painter.restore()
