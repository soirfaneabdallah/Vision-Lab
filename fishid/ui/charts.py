"""Graphiques QPainter (courbe lissée, camembert) sans dépendance supplémentaire."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

PALETTE = ("#3B9CFF", "#FFB020", "#FF4D67", "#22C993", "#A879FF")
INK = QColor("#8A9BB5")
EMPTY = "Aucune donnée enregistrée"


class LineChart(QWidget):
    def __init__(self, color: str) -> None:
        super().__init__()
        self.color, self.points = QColor(color), []
        self.setMinimumHeight(170)

    def set_data(self, points: list[tuple[str, float]]) -> None:
        self.points = points
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.points:
            p.setPen(INK)
            p.drawText(self.rect(), Qt.AlignCenter, EMPTY)
            return
        area = QRectF(36, 14, self.width() - 80, self.height() - 40)
        top = max(v for _, v in self.points) or 1
        for i in range(5):
            y = area.bottom() - area.height() * i / 4
            p.setPen(QPen(QColor(138, 155, 181, 50), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(INK)
            p.drawText(QRectF(0, y - 8, 30, 16), Qt.AlignRight, f"{top * i / 4:.3g}")
        step = area.width() / max(len(self.points) - 1, 1)
        xy = [QPointF(area.left() + i * step, area.bottom() - area.height() * v / top)
              for i, (_, v) in enumerate(self.points)]
        path = QPainterPath(xy[0])
        for a, b in zip(xy, xy[1:]):
            mid = (a.x() + b.x()) / 2
            path.cubicTo(mid, a.y(), mid, b.y(), b.x(), b.y())
        fill = QPainterPath(path)
        fill.lineTo(xy[-1].x(), area.bottom())
        fill.lineTo(xy[0].x(), area.bottom())
        shade = QColor(self.color)
        shade.setAlpha(60)
        p.fillPath(fill, shade)
        p.setPen(QPen(self.color, 2.5))
        p.drawPath(path)
        every = max(1, len(xy) // 5)
        for i, (point, (label, _)) in enumerate(zip(xy, self.points)):
            p.setBrush(self.color)
            p.drawEllipse(point, 3, 3)
            if i % every == 0:
                p.setPen(INK)
                p.drawText(QRectF(point.x() - 40, area.bottom() + 6, 80, 16), Qt.AlignCenter, label[:10])
                p.setPen(QPen(self.color, 2.5))


class PieChart(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.slices: list[tuple[str, int]] = []
        self.setMinimumHeight(170)

    def set_data(self, slices: list[tuple[str, int]]) -> None:
        self.slices = slices
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        total = sum(v for _, v in self.slices)
        if not total:
            p.setPen(INK)
            p.drawText(self.rect(), Qt.AlignCenter, EMPTY)
            return
        size = min(self.height() - 16, self.width() * 0.55)
        box = QRectF(8, (self.height() - size) / 2, size, size)
        angle = 90 * 16
        for i, (name, value) in enumerate(self.slices):
            span = -round(360 * 16 * value / total)
            color = QColor(PALETTE[i % len(PALETTE)])
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawPie(box, angle, span)
            angle += span
            y = self.height() / 2 - 11 * len(self.slices) + 22 * i
            p.drawEllipse(QPointF(box.right() + 18, y + 8), 5, 5)
            p.setPen(INK)
            p.drawText(QPointF(box.right() + 30, y + 13), f"{name[:18]} · {value / total:.0%}")
