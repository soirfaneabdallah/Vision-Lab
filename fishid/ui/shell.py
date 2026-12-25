"""Coquille principale : navigation, tableau de bord et gestion des sessions."""
from __future__ import annotations

import csv
from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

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
    """Organise les pages ; les indicateurs proviennent de l'historique enregistré."""

    def __init__(
        self,
        analysis: QWidget,
        history,
        actions: dict[str, Callable[[], None]],
    ) -> None:
        super().__init__()
        self.history = history
        self._sessions_cache: list[dict] = []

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
            logo.setPixmap(
                pixmap.scaled(120, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        nav.addWidget(logo)

        for text, style in (
            ("Vision Lab", "brand"),
            ("Biodiversité aquatique", "muted"),
        ):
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
        self.sessions_page = self._sessions()
        pages = [
            ("Tableau de bord", self.dashboard),
            ("Analyse vidéo", analysis),
            ("Sessions", self.sessions_page),
        ]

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
            ("Réglages", "settings.svg", "#C07BFF", tools[-1:]),
        ):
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
        """Ajoute un groupe repliable à la navigation latérale."""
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
        """Construit une page de consultation, recherche et export des sessions."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(12)

        heading = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title_box.addWidget(_label("Historique des analyses", "section"))
        title_box.addWidget(
            _label(
                "Consultez les sessions enregistrées et retrouvez rapidement une source.",
                "muted",
            )
        )
        heading.addLayout(title_box, 1)

        self.export_sessions_button = QPushButton("Exporter CSV")
        self.export_sessions_button.setObjectName("primary")
        self.export_sessions_button.setToolTip(
            "Exporter les sessions actuellement affichées dans le tableau."
        )
        self.export_sessions_button.clicked.connect(self._export_sessions)
        heading.addWidget(self.export_sessions_button)
        layout.addLayout(heading)

        filters = QHBoxLayout()
        self.session_search = QLineEdit()
        self.session_search.setClearButtonEnabled(True)
        self.session_search.setPlaceholderText(
            "Rechercher par date, nom de vidéo ou source…"
        )
        self.session_search.textChanged.connect(self._filter_sessions)
        filters.addWidget(self.session_search, 1)

        self.session_count = _label("0 session", "muted")
        self.session_count.setMinimumWidth(120)
        self.session_count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.session_count)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Date et heure", "Source", "Pistes suivies", "Classes", "Shannon"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setToolTip(
            "Les pistes correspondent aux trajectoires suivies, pas nécessairement "
            "au nombre d'individus biologiques distincts."
        )
        layout.addWidget(self.table, 1)

        self.sessions_hint = _label(
            "Les statistiques sont calculées à partir des sessions sauvegardées.",
            "muted",
        )
        layout.addWidget(self.sessions_hint)
        return page

    def _filter_sessions(self, query: str = "") -> None:
        """Filtre les lignes sans modifier les données enregistrées."""
        needle = (query or "").strip().casefold()
        visible = 0
        for row in range(self.table.rowCount()):
            values = []
            for column in range(self.table.columnCount()):
                item = self.table.item(row, column)
                values.append(item.text() if item else "")
            matches = not needle or needle in " ".join(values).casefold()
            self.table.setRowHidden(row, not matches)
            visible += int(matches)

        total = self.table.rowCount()
        self.session_count.setText(
            f"{visible} / {total} session(s)" if needle else
            f"{total} session(s)"
        )
        self.export_sessions_button.setEnabled(visible > 0)

    def _export_sessions(self) -> None:
        """Exporte uniquement les lignes visibles, dans un CSV compatible tableur."""
        rows = []
        for row in range(self.table.rowCount()):
            if self.table.isRowHidden(row):
                continue
            rows.append([
                self.table.item(row, column).text()
                if self.table.item(row, column) else ""
                for column in range(self.table.columnCount())
            ])

        if not rows:
            QMessageBox.information(
                self, "Export CSV", "Aucune session à exporter."
            )
            return

        default_name = f"vision_lab_sessions_{datetime.now():%Y%m%d_%H%M}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exporter les sessions",
            default_name,
            "Fichier CSV (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(
                    ["Date et heure", "Source", "Pistes suivies", "Classes", "Shannon"]
                )
                writer.writerows(rows)
        except OSError as exc:
            QMessageBox.critical(
                self, "Échec de l'export", f"Impossible d'écrire le fichier :\n{exc}"
            )
            return

        QMessageBox.information(
            self, "Export terminé", f"{len(rows)} session(s) exportée(s) :\n{path}"
        )

    def refresh(self) -> None:
        """Recharge l'historique, le tableau des sessions et le tableau de bord."""
        sessions = self.history.load()
        self._sessions_cache = list(sessions)

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(sessions))
        for row, session in enumerate(reversed(sessions)):
            stats = session.get("stats", {})
            values = (
                session.get("date", "")[:16].replace("T", " "),
                session.get("video_name", ""),
                stats.get("total_detections", 0),
                stats.get("species_count", 0),
                f"{stats.get('shannon', 0):.2f}",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column >= 2:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, column, item)

        self.table.setSortingEnabled(True)
        self._filter_sessions(self.session_search.text())
        self.dashboard.update_data(sessions)
