"""Tableau de bord alimenté exclusivement par l'historique des sessions."""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from fishid.ui.charts import LineChart, PieChart


def label(text: str, name: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    return widget


def card(title: str, *widgets: QWidget) -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(16, 14, 16, 14)
    box.addWidget(label(title, "section"))
    for widget in widgets:
        box.addWidget(widget)
    return frame


def table(headers: list[str]) -> QTableWidget:
    view = QTableWidget(0, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    view.verticalHeader().hide()
    view.setEditTriggers(QTableWidget.NoEditTriggers)
    view.setShowGrid(False)
    view.setMinimumHeight(200)
    return view


def fill(view: QTableWidget, rows: list[tuple]) -> None:
    view.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            view.setItem(r, c, QTableWidgetItem(str(value)))


class Dashboard(QScrollArea):
    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        page = QWidget()
        self.setWidget(page)
        root = QVBoxLayout(page)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        banner = QFrame()
        banner.setObjectName("banner")
        head = QVBoxLayout(banner)
        head.addWidget(label("Tableau de bord", "bannerTitle"))
        head.addWidget(label("Vue d’ensemble et analyse des observations", "bannerText"))
        root.addWidget(banner)

        strip = QWidget()
        tiles = QHBoxLayout(strip)
        tiles.setContentsMargins(0, 0, 0, 0)
        self.values: list[QLabel] = []
        for name, color in (("SESSIONS", "#3B9CFF"), ("SOURCES", "#FF8A3D"), ("PISTES", "#22C993"),
                            ("CLASSES", "#A879FF"), ("SHANNON MOYEN", "#FF4D67")):
            tile = QFrame()
            tile.setObjectName("tile")
            box = QVBoxLayout(tile)
            caption = label(name, "muted")
            value = label("—")
            value.setStyleSheet(f"color:{color};font-size:24px;font-weight:700")
            for widget in (caption, value):
                widget.setAlignment(Qt.AlignCenter)
                box.addWidget(widget)
            self.values.append(value)
            tiles.addWidget(tile)
        root.addWidget(card("Résumé", strip))

        grid = QGridLayout()
        grid.setSpacing(14)
        self.top, self.pie = LineChart("#3B9CFF"), PieChart()
        pair = QWidget()
        row = QHBoxLayout(pair)
        row.addWidget(self.top)
        row.addWidget(self.pie)
        self.recent = table(["Date", "Source", "Pistes"])
        self.ranking = table(["Rang", "Classe prédite", "Pistes"])
        self.tracks, self.shannon = LineChart("#6FC3FF"), LineChart("#5BD075")
        grid.addWidget(card("Observations · 5 classes principales", pair), 0, 0, 1, 2)
        grid.addWidget(card("Sessions récentes", self.recent), 0, 2)
        grid.addWidget(card("Pistes par session", self.tracks), 1, 0)
        grid.addWidget(card("Diversité de Shannon par session", self.shannon), 1, 1)
        grid.addWidget(card("Classes les plus observées", self.ranking), 1, 2)
        for column, stretch in enumerate((3, 3, 3)):
            grid.setColumnStretch(column, stretch)
        root.addLayout(grid)
        root.addWidget(label("Les pistes correspondent à des trajectoires suivies ; elles ne représentent pas nécessairement des individus biologiques distincts. Les prédictions restent à valider.", "muted"))
        root.addStretch()

    def update_data(self, sessions: list[dict]) -> None:
        counts: Counter[str] = Counter()
        stats = [s.get("stats", {}) for s in sessions]
        for item in stats:
            for species in item.get("species_list", []):
                counts[species["name"]] += species["count"]
        mean = (f"{sum(s.get('shannon', 0) for s in stats) / len(stats):.2f}" if stats else "—")
        source_names = {
            str(session.get("video_name", "")).strip()
            for session in sessions
            if str(session.get("video_name", "")).strip()
        }
        total_tracks = sum(
            int(item.get("total_detections", item.get("total", 0)) or 0)
            for item in stats
        )
        figures = (len(sessions), len(source_names), total_tracks, len(counts), mean)
        for widget, value in zip(self.values, figures):
            widget.setText(str(value))
        top = counts.most_common(5)
        self.top.set_data(top)
        self.pie.set_data(top)
        dates = [s.get("date", "")[5:10] for s in sessions][-12:]
        self.tracks.set_data(list(zip(dates, [s.get("total_detections", 0) for s in stats[-12:]])))
        self.shannon.set_data(list(zip(dates, [s.get("shannon", 0) for s in stats[-12:]])))
        fill(self.recent, [(s.get("date", "")[:10], s.get("video_name", ""),
                            s.get("stats", {}).get("total_detections", 0)) for s in sessions[::-1][:5]])
        fill(self.ranking, [(f"#{i}", name, n) for i, (name, n) in enumerate(top, 1)])
