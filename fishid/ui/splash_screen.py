# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : présentation sobre des fonctions de l'application."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path


WIDTH, HEIGHT = 700, 360
SIDE = 224
MODULES = (
    ("Déchets ménagers et assimilés", "Détection et classification des différentes catégories"),
    ("Détection et suivi", "Localisation des objets et suivi de leurs trajectoires"),
    ("Biodiversité récifale", "Identification et suivi des espèces de poissons"),
    ("Indicateurs et rapports", "Indices écologiques, historique et export des analyses"),
)
ACCENT = QColor("#3B82F6")


class SplashScreen(QSplashScreen):
    """Animation fondée sur l'horloge, indépendante de la cadence d'affichage."""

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
        """Charge le logo en conservant sa netteté sur les écrans haute densité."""
        screen = QApplication.primaryScreen()
        ratio = max(
            1.0,
            float(screen.devicePixelRatio()) if screen is not None else 1.0,
        )
        target_size = round(110 * ratio)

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
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    def set_message(self, message: str) -> None:
        """Met à jour le texte de chargement sans simuler de progression."""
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

        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        card = QRectF(0.5, 0.5, WIDTH - 1, HEIGHT - 1)
        clip = QPainterPath()
        clip.addRoundedRect(card, 10, 10)
        painter.setClipPath(clip)

        # Fond et bandeau d'identité.
        painter.fillRect(card, QColor("#0D1420"))
        painter.fillRect(QRectF(0, 0, SIDE, HEIGHT), QColor("#121D31"))
        painter.fillRect(QRectF(SIDE, 0, 1, HEIGHT), QColor("#22314D"))

        if not self._logo.isNull():
            size = self._logo.deviceIndependentSize()
            painter.drawPixmap(
                QPointF((SIDE - size.width()) / 2, 120 - size.height() / 2),
                self._logo,
            )

        self._draw_text(
            painter, QRectF(0, 192, SIDE, 34), "Vision Lab",
            self._font(27, QFont.Weight.DemiBold), "#F4F8FF",
            Qt.AlignmentFlag.AlignCenter,
        )
        self._draw_text(
            painter, QRectF(0, HEIGHT - 40, SIDE, 18), self._version,
            self._font(11), "#5F7394", Qt.AlignmentFlag.AlignCenter,
        )

        # Les déchets constituent le domaine principal de l'application.
        left = SIDE + 36
        content_width = WIDTH - SIDE - 72
        self._draw_text(
            painter, QRectF(left, 30, content_width, 26),
            "Détection et classification des déchets",
            self._font(19, QFont.Weight.DemiBold), "#EAF1FC",
        )
        self._draw_text(
            painter, QRectF(left, 57, content_width, 18),
            "Déchets ménagers  ·  biodiversité récifale  ·  suivi écologique",
            self._font(12), "#7F93B3",
        )

        for index, (title, detail) in enumerate(MODULES):
            top = 96 + index * 46
            painter.fillRect(
                QRectF(left, top - 8, content_width, 1),
                QColor("#1D2A42"),
            )
            self._draw_text(
                painter, QRectF(left, top, content_width, 18),
                title, self._font(13, QFont.Weight.DemiBold), "#C9D8EF",
            )
            self._draw_text(
                painter, QRectF(left, top + 18, content_width, 17),
                detail, self._font(11), "#6F83A5",
            )

        # Barre indéterminée : elle ne représente aucun pourcentage fictif.
        self._draw_text(
            painter, QRectF(left, 302, content_width, 18),
            self._message, self._font(12), "#9FB4D6",
        )
        track = QRectF(left, 326, content_width, 2)
        painter.fillRect(track, QColor("#22314D"))

        segment_width = 90.0
        head = (
            track.left() - segment_width
            + ((elapsed * 0.6) % 1.0) * (track.width() + segment_width)
        )
        segment = QRectF(
            head, track.top(), segment_width, track.height()
        ).intersected(track)
        painter.fillRect(segment, ACCENT)

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#2A3B5C"), 1))
        painter.drawRoundedRect(card, 10, 10)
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
            str(text),
            Qt.TextElideMode.ElideRight,
            max(0, int(area.width())),
        )
        painter.drawText(area, align, displayed_text)
