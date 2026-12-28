# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : sobre, net et adapté aux écrans HiDPI."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


# Dimensions logiques : Qt adapte automatiquement l'affichage selon le DPI.
SPLASH_WIDTH = 640
SPLASH_HEIGHT = 420
BACKGROUND_TOP = QColor("#14243A")
BACKGROUND_BOTTOM = QColor("#0A1422")
ACCENT = QColor("#6EA8F2")
TEXT_PRIMARY = QColor("#F3F6FB")
TEXT_SECONDARY = QColor("#AABBD0")
TEXT_MUTED = QColor("#71849D")


class SplashScreen(QSplashScreen):
    """Fenêtre de démarrage compacte, sans modifier l'interface principale."""

    def __init__(self, version: str = "Vision Lab v1.0.3") -> None:
        # QSplashScreen exige un pixmap de base. Le contenu est peint dans
        # drawContents afin de conserver une mise en page parfaitement nette.
        canvas = QPixmap(SPLASH_WIDTH, SPLASH_HEIGHT)
        canvas.fill(Qt.GlobalColor.transparent)
        super().__init__(canvas)

        self.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(SPLASH_WIDTH, SPLASH_HEIGHT)

        self._logo = self._load_logo()
        self._version = str(version or "Vision Lab")
        self._message = "Initialisation de Vision Lab…"
        self._animation_position = 0.0

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._advance_animation)
        self._timer.start()

    @staticmethod
    def _load_logo() -> QPixmap:
        """Charge le meilleur logo disponible et prépare une version HiDPI."""
        candidates = (
            "assets/logos/icon.png",
            "assets/logos/emblem.png",
            "assets/logos/icon3.png",
        )

        screen = QApplication.primaryScreen()
        device_ratio = max(
            1.0,
            float(screen.devicePixelRatio()) if screen is not None else 1.0,
        )
        target_pixels = round(112 * device_ratio)

        for asset in candidates:
            asset_path = find_asset_path(asset)
            if not asset_path:
                continue

            original = QPixmap(asset_path)
            if original.isNull():
                continue

            # KeepAspectRatio évite toute déformation du logo.
            logo = original.scaled(
                target_pixels,
                target_pixels,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo.setDevicePixelRatio(device_ratio)
            return logo

        return QPixmap()

    @staticmethod
    def _font(
        pixel_size: int,
        weight: QFont.Weight = QFont.Weight.Normal,
    ) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(pixel_size)
        font.setWeight(weight)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    def _advance_animation(self) -> None:
        # Déplacement continu du segment, sans afficher de faux pourcentage.
        self._animation_position = (self._animation_position + 2.6) % 430.0
        self.update()

    def set_message(self, message: str) -> None:
        """Actualise le texte d'état depuis le processus de démarrage."""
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
        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        bounds = QRectF(0.5, 0.5, SPLASH_WIDTH - 1, SPLASH_HEIGHT - 1)

        # Fond bleu nuit discret et contour fin.
        card_path = QPainterPath()
        card_path.addRoundedRect(bounds, 14, 14)
        painter.setClipPath(card_path)

        background = QLinearGradient(0, 0, 0, SPLASH_HEIGHT)
        background.setColorAt(0.0, BACKGROUND_TOP)
        background.setColorAt(1.0, BACKGROUND_BOTTOM)
        painter.fillRect(bounds, background)

        # Filet supérieur très discret : repère visuel, sans effet lumineux.
        painter.fillRect(QRectF(18, 0, SPLASH_WIDTH - 36, 2), ACCENT)

        # Logo centré, affiché à sa taille logique.
        if not self._logo.isNull():
            logo_size = self._logo.deviceIndependentSize()
            logo_rect = QRectF(
                (SPLASH_WIDTH - logo_size.width()) / 2,
                54,
                logo_size.width(),
                logo_size.height(),
            )
            painter.drawPixmap(
                logo_rect,
                self._logo,
                QRectF(self._logo.rect()),
            )

        # Nom de l'application.
        painter.setPen(TEXT_PRIMARY)
        painter.setFont(self._font(30, QFont.Weight.DemiBold))
        painter.drawText(
            QRectF(36, 184, SPLASH_WIDTH - 72, 44),
            Qt.AlignmentFlag.AlignCenter,
            "Vision Lab",
        )

        # Domaine fonctionnel, en capitales et avec un contraste secondaire.
        painter.setPen(TEXT_SECONDARY)
        painter.setFont(self._font(10, QFont.Weight.DemiBold))
        painter.drawText(
            QRectF(36, 232, SPLASH_WIDTH - 72, 20),
            Qt.AlignmentFlag.AlignCenter,
            "COMPUTER VISION  ·  IMAGE ANALYSIS",
        )

        painter.setPen(QColor("#C4D0DF"))
        painter.setFont(self._font(11))
        painter.drawText(
            QRectF(36, 270, SPLASH_WIDTH - 72, 22),
            Qt.AlignmentFlag.AlignCenter,
            "POISSONS RÉCIFAUX  ·  DÉCHETS MÉNAGERS",
        )

        # Barre d'activité fine : elle indique le chargement sans prétendre
        # représenter un avancement réel.
        track = QRectF(174, 326, SPLASH_WIDTH - 348, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 34))
        painter.drawRoundedRect(track, 1.5, 1.5)

        segment_width = 76.0
        travel = track.width() + segment_width
        segment_left = (
            track.left()
            + (self._animation_position / 430.0) * travel
            - segment_width
        )
        segment = QRectF(
            segment_left,
            track.top(),
            segment_width,
            track.height(),
        ).intersected(track)
        painter.setBrush(ACCENT)
        painter.drawRoundedRect(segment, 1.5, 1.5)

        # Message d'état : une seule ligne pour éviter les changements de layout.
        painter.setPen(QColor("#D5DEEA"))
        painter.setFont(self._font(11, QFont.Weight.Medium))
        status = painter.fontMetrics().elidedText(
            self._message,
            Qt.TextElideMode.ElideRight,
            SPLASH_WIDTH - 88,
        )
        painter.drawText(
            QRectF(44, 342, SPLASH_WIDTH - 88, 22),
            Qt.AlignmentFlag.AlignCenter,
            status,
        )

        painter.setPen(TEXT_MUTED)
        painter.setFont(self._font(10))
        painter.drawText(
            QRectF(30, 382, SPLASH_WIDTH - 60, 18),
            Qt.AlignmentFlag.AlignCenter,
            self._version,
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(153, 176, 204, 55), 1))
        painter.drawRoundedRect(bounds, 14, 14)
        painter.restore()
