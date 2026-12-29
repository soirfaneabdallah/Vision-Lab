# fishid/ui/splash_screen.py
"""Écran de démarrage Vision Lab : mise en page éditoriale sobre, sans décor superflu."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QSplashScreen

from fishid.utils import find_asset_path

WIDTH, HEIGHT = 500, 360
SIDE = 180  # largeur du bandeau d'identité
MODULES = (("Détection et suivi", "Localisation des objets, pistes et trajectoires"),
           ("Identification", "Déchets ménagers et poissons récifaux"),
           ("Indicateurs écologiques", "MaxN, Shannon, Simpson, Pielou"),
           ("Sessions et rapports", "Historique des analyses et export"))
ACCENT = QColor("#3B82F6")


class SplashScreen(QSplashScreen):
    """Animation fondée sur l'horloge : fluide quelle que soit la cadence d'affichage."""

    def __init__(self, version: str = "Version 1.0.1") -> None:
        canvas = QPixmap(WIDTH, HEIGHT)
        canvas.fill(Qt.transparent)
        super().__init__(canvas)
        self.setWindowFlags(Qt.SplashScreen | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(WIDTH, HEIGHT)

        path = find_asset_path("assets/logos/emblem.png") or find_asset_path("assets/logos/icon.png")
        logo = QPixmap(path) if path else QPixmap()
        ratio = self.devicePixelRatioF()
        if not logo.isNull():          # mise à l'échelle unique, nette sur écran haute densité
            logo = logo.scaled(int(110 * ratio), int(110 * ratio),
                               Qt.KeepAspectRatio, Qt.SmoothTransformation)
            logo.setDevicePixelRatio(ratio)
        self._logo = logo
        self._version = version
        self._message = "Chargement des modèles…"
        self._start = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(16)

    def set_message(self, msg: str) -> None:
        self._message = msg
        self.repaint()
        QApplication.processEvents()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    @staticmethod
    def _font(size: int, weight=QFont.Normal, spacing: float = 0.0) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        font.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        return font

    def drawContents(self, painter: QPainter) -> None:
        t = time.monotonic() - self._start
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform
                               | QPainter.TextAntialiasing)
        card = QRectF(0.5, 0.5, WIDTH - 1, HEIGHT - 1)
        clip = QPainterPath()
        clip.addRoundedRect(card, 10, 10)
        painter.setClipPath(clip)
        painter.fillRect(card, QColor("#0D1420"))
        painter.fillRect(QRectF(0, 0, SIDE, HEIGHT), QColor("#121D31"))
        painter.fillRect(QRectF(SIDE, 0, 1, HEIGHT), QColor("#22314D"))

        # Bandeau d'identité.
        if not self._logo.isNull():
            size = self._logo.deviceIndependentSize()
            painter.drawPixmap(QPointF((SIDE - size.width()) / 2, 120 - size.height() / 2), self._logo)
        self._text(painter, QRectF(0, 192, SIDE, 34), "Vision Lab",
                   self._font(27, QFont.DemiBold), "#F4F8FF", Qt.AlignCenter)
        self._text(painter, QRectF(0, HEIGHT - 40, SIDE, 18), self._version,
                   self._font(11), "#5F7394", Qt.AlignCenter)

        # Contenu : priorité aux déchets ménagers et assimilés.
        left, width = SIDE + 36, WIDTH - SIDE - 72
        self._text(painter, QRectF(left, 22, width, 21), "Classification des déchets",
                   self._font(15, QFont.DemiBold), "#EAF1FC")
        self._text(painter, QRectF(left, 43, width, 21), "ménagers et assimilés",
                   self._font(15, QFont.DemiBold), "#EAF1FC")
        self._text(painter, QRectF(left, 69, width, 17), "Détection, identification et suivi",
                   self._font(10), "#7F93B3")

        for row, (title, detail) in enumerate(MODULES):
            top = 105 + row * 45
            painter.fillRect(QRectF(left, top - 7, width, 1), QColor("#1D2A42"))
            self._text(painter, QRectF(left, top, width, 18), title,
                       self._font(13, QFont.DemiBold), "#C9D8EF")
            self._text(painter, QRectF(left, top + 18, width, 17), detail,
                       self._font(11), "#6F83A5")

        # Barre indéterminée : aucune progression inventée.
        self._text(painter, QRectF(left, 302, width, 18), self._message, self._font(12), "#9FB4D6")
        track = QRectF(left, 326, width, 2)
        painter.fillRect(track, QColor("#22314D"))
        head = track.left() - 90 + ((t * 0.6) % 1.0) * (width + 90)
        painter.fillRect(QRectF(head, track.top(), 90, 2).intersected(track), ACCENT)

        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor("#2A3B5C"), 1))
        painter.drawRoundedRect(card, 10, 10)

    def _text(self, painter: QPainter, area: QRectF, text: str, font: QFont, color: str,
              align=Qt.AlignLeft | Qt.AlignVCenter) -> None:
        """Dessine le texte sans dépasser horizontalement de sa zone."""
        painter.save()
        painter.setFont(font)
        painter.setPen(QColor(color))
        text = painter.fontMetrics().elidedText(text, Qt.ElideRight, max(1, int(area.width())))
        painter.drawText(area, align, text)
        painter.restore()
