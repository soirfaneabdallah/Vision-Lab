"""Coquille principale : navigation latérale, barre de session et pages."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from fishid.ui.dashboard import Dashboard
from fishid.utils import find_asset_path, load_svg_icon

NAV_ICONS = ("chart_line.svg", "open.svg", "stats.svg")


def _label(text: str, name: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    return frame, layout


class Shell(QWidget):
    """Organise l'application ; les chiffres viennent de l'historique enregistré."""

    def __init__(self, analysis: QWidget, history, actions: dict[str, Callable[[], None]]) -> None:
        super().__init__()
        self.history = history
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(220)
        nav = QVBoxLayout(side)
        nav.setContentsMargins(12, 16, 12, 16)
        logo = _label("")
        logo.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap(find_asset_path("assets/logos/emblem.png") or "")
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(120, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        nav.addWidget(logo)
        for text, style in (("Vision Lab", "brand"), ("Biodiversité aquatique", "muted")):
            line = _label(text, style)
            line.setAlignment(Qt.AlignCenter)
            nav.addWidget(line)
        nav.addSpacing(18)

        right = QVBoxLayout()
        right.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        bar = QHBoxLayout(top)
        bar.setContentsMargins(24, 12, 24, 12)
        self.title = _label("", "title")
        self.dashboard = Dashboard()
        bar.addWidget(self.title)
        bar.addStretch()
        self.stack = QStackedWidget()
        right.addWidget(top)
        right.addWidget(self.stack, 1)

        self.buttons: list[QPushButton] = []
        pages = [("Tableau de bord", self.dashboard), ("Analyse vidéo", analysis),
                 ("Sessions", self._sessions())]
        main = self._group(nav, "Principal")
        for index, (name, page) in enumerate(pages):
            self.stack.addWidget(page)
            button = self._nav_button(main, name)
            button.setCheckable(True)
            button.setIcon(load_svg_icon(NAV_ICONS[index], QColor("#5B9BFF"), 18))
            button.clicked.connect(lambda _=False, i=index: self.show_page(i))
            self.buttons.append(button)
        tools = list(actions.items())
        for title, icon, color, entries in (
                ("Analyse", "stats.svg", "#FFB020", tools[:-1]),
                ("Réglages", "settings.svg", "#C07BFF", tools[-1:])):
            group = self._group(nav, title)
            for name, callback in entries:
                button = self._nav_button(group, name)
                button.setIcon(load_svg_icon(icon, QColor(color), 18))
                button.clicked.connect(lambda _=False, c=callback: c())
        nav.addStretch()

        root.addWidget(side)
        root.addLayout(right, 1)
        self.show_page(0)

    @staticmethod
    def _nav_button(layout: QVBoxLayout, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("nav")
        button.setCursor(Qt.PointingHandCursor)
        layout.addWidget(button)
        return button

    def show_page(self, index: int) -> None:
        self.refresh()
        self.stack.setCurrentIndex(index)
        for i, button in enumerate(self.buttons):
            button.setChecked(i == index)
        self.title.setText(self.buttons[index].text())

    @staticmethod
    def _group(layout: QVBoxLayout, title: str) -> QVBoxLayout:
        """Ajoute un groupe repliable au menu latéral."""
        header = QPushButton(f"{title}  ▾")
        header.setObjectName("group")
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setContentsMargins(8, 0, 0, 6)
        inner.setSpacing(2)

        def toggle() -> None:
            body.setVisible(body.isHidden())
            header.setText(f"{title}  {'▸' if body.isHidden() else '▾'}")

        header.clicked.connect(toggle)
        layout.addWidget(header)
        layout.addWidget(body)
        return inner

    def _sessions(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Date", "Source", "Pistes", "Classes", "Shannon"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)
        return page

    def refresh(self) -> None:
        """Recharge le tableau de bord et la liste des sessions."""
        sessions = self.history.load()
        self.table.setRowCount(len(sessions))
        for row, session in enumerate(reversed(sessions)):
            stats = session.get("stats", {})
            values = (session.get("date", "")[:16].replace("T", " "), session.get("video_name", ""),
                      stats.get("total_detections", 0), stats.get("species_count", 0),
                      f"{stats.get('shannon', 0):.2f}")
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
        self.dashboard.update_data(sessions)
