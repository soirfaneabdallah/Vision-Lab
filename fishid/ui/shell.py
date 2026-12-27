"""Coquille principale : navigation, tableau de bord et gestion des sessions."""
from __future__ import annotations

import csv
from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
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


class _SortableItem(QTableWidgetItem):
    """Trie les valeurs numériques comme des nombres, pas comme du texte."""

    def __lt__(self, other):
        left = self.data(Qt.UserRole)
        right = other.data(Qt.UserRole)
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left < right
        return self.text().casefold() < other.text().casefold()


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

        # La navigation reste lisible même lorsque tous les groupes sont ouverts.
        # Le défilement vertical évite que les derniers boutons soient coupés
        # sur les écrans de faible hauteur.
        side = QFrame()
        side.setObjectName("sidebar")
        side.setMinimumWidth(244)
        side.setMaximumWidth(264)
        side.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(0)

        sidebar_scroll = QScrollArea()
        sidebar_scroll.setObjectName("sidebarScroll")
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFrameShape(QFrame.NoFrame)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sidebar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # En-tête fixe : le logo et l'identité visuelle ne défilent jamais.
        # Seule la navigation située en dessous est placée dans la zone scrollable.
        logo_panel = QWidget()
        logo_panel.setObjectName("sidebarHeader")
        logo_layout = QVBoxLayout(logo_panel)
        logo_layout.setContentsMargins(12, 16, 12, 12)
        logo_layout.setSpacing(3)

        logo = _label("")
        logo.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap(find_asset_path("assets/logos/emblem.png") or "")
        if not pixmap.isNull():
            logo.setPixmap(
                pixmap.scaled(120, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        logo_layout.addWidget(logo)

        for text, style in (
            ("Vision Lab", "brand"),
            ("Biodiversité marine & déchets", "muted"),
        ):
            line = _label(text, style)
            line.setAlignment(Qt.AlignCenter)
            logo_layout.addWidget(line)

        side_layout.addWidget(logo_panel, 0)

        nav_content = QWidget()
        nav = QVBoxLayout(nav_content)
        nav.setContentsMargins(12, 8, 12, 16)
        nav.setSpacing(5)
        sidebar_scroll.setWidget(nav_content)
        side_layout.addWidget(sidebar_scroll, 1)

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
        workspace_tools = [item for item in tools if item[0] in {"Projets", "Laboratoire de modèles"}]
        analysis_tools = [item for item in tools if item[0] not in {"Projets", "Laboratoire de modèles", "Paramètres"}]
        settings_tools = [item for item in tools if item[0] == "Paramètres"]
        for title, icon, color, entries in (
            ("Analyse", "stats.svg", "#FFB020", analysis_tools),
            ("Espace de travail", "open.svg", "#5B9BFF", workspace_tools),
            ("Réglages", "settings.svg", "#C07BFF", settings_tools),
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
        button.setMinimumWidth(0)
        button.setMinimumHeight(38)
        button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        button.setToolTip(text)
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
        header.setMinimumHeight(38)
        header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        header.setToolTip(f"Afficher ou masquer le groupe {title}")
        body = QWidget()
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        inner = QVBoxLayout(body)
        inner.setContentsMargins(8, 0, 0, 8)
        inner.setSpacing(4)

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

        self.refresh_sessions_button = QPushButton("Actualiser")
        self.refresh_sessions_button.setToolTip("Recharger les sessions enregistrées.")
        self.refresh_sessions_button.clicked.connect(self.refresh)
        heading.addWidget(self.refresh_sessions_button)
        layout.addLayout(heading)

        filters = QHBoxLayout()
        self.session_search = QLineEdit()
        self.session_search.setClearButtonEnabled(True)
        self.session_search.setPlaceholderText(
            "Rechercher par date, nom de vidéo ou source…"
        )
        self.session_search.textChanged.connect(self._filter_sessions)
        filters.addWidget(self.session_search, 1)

        self.mode_filter = QComboBox()
        self.mode_filter.addItem("Tous les modes", "all")
        self.mode_filter.addItem("Poissons", "fish")
        self.mode_filter.addItem("Déchets", "waste")
        self.mode_filter.setToolTip("Filtrer les sessions par pipeline Vision Lab.")
        self.mode_filter.currentIndexChanged.connect(
            lambda _index: self._filter_sessions(self.session_search.text())
        )
        filters.addWidget(self.mode_filter)

        self.session_count = _label("0 session", "muted")
        self.session_count.setMinimumWidth(120)
        self.session_count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.session_count)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Date et heure", "Source", "Mode", "Pistes suivies", "Classes", "Shannon"]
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

        self.sessions_empty = _label(
            "Aucune session enregistrée. Lancez une analyse puis enregistrez-la pour "
            "alimenter cet historique.",
            "muted",
        )
        self.sessions_empty.setAlignment(Qt.AlignCenter)
        self.sessions_empty.setWordWrap(True)
        self.sessions_empty.setMinimumHeight(72)
        layout.addWidget(self.sessions_empty)

        self.sessions_hint = _label(
            "Les statistiques sont calculées à partir des sessions sauvegardées.",
            "muted",
        )
        layout.addWidget(self.sessions_hint)
        return page

    def _filter_sessions(self, query: object = "") -> None:
        """Filtre les lignes sans modifier les données enregistrées.

        QComboBox.currentIndexChanged émet un entier ; seule la valeur du
        champ de recherche doit être utilisée comme texte de recherche.
        """
        needle = str(query or "").strip().casefold()
        selected_mode = self.mode_filter.currentData()
        visible = 0
        for row in range(self.table.rowCount()):
            values = []
            for column in range(self.table.columnCount()):
                item = self.table.item(row, column)
                values.append(item.text() if item else "")
            text_match = not needle or needle in " ".join(values).casefold()
            mode_match = (
                selected_mode == "all"
                or (self.table.item(row, 2) and self.table.item(row, 2).data(Qt.UserRole) == selected_mode)
            )
            matches = text_match and mode_match
            self.table.setRowHidden(row, not matches)
            visible += int(matches)

        total = self.table.rowCount()
        filters_active = bool(needle) or selected_mode != "all"
        self.session_count.setText(
            f"{visible} / {total} session(s)" if filters_active else
            f"{total} session(s)"
        )
        self.export_sessions_button.setEnabled(visible > 0)
        if total == 0:
            self.sessions_empty.setText(
                "Aucune session enregistrée. Lancez une analyse puis enregistrez-la "
                "pour alimenter cet historique."
            )
            self.sessions_empty.show()
        elif visible == 0:
            self.sessions_empty.setText(
                "Aucun résultat pour ces filtres. Modifiez la recherche ou choisissez "
                "un autre mode."
            )
            self.sessions_empty.show()
        else:
            self.sessions_empty.hide()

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
                    ["Date et heure", "Source", "Mode", "Pistes suivies", "Classes", "Shannon"]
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
            mode = str(session.get("mode", "fish")).lower()
            mode_label = "Déchets" if mode == "waste" else "Poissons" if mode == "fish" else "Inconnu"
            values = (
                session.get("date", "")[:16].replace("T", " "),
                session.get("video_name", ""),
                mode_label,
                int(stats.get("total_detections", stats.get("total", 0)) or 0),
                int(stats.get("species_count", stats.get("species", 0)) or 0),
                float(stats.get("shannon", 0.0) or 0.0),
            )
            for column, value in enumerate(values):
                item = _SortableItem(
                    f"{value:.2f}" if column == 5 else str(value)
                )
                if column == 2:
                    item.setData(Qt.UserRole, mode)
                elif column == 3 or column == 4 or column == 5:
                    item.setData(Qt.UserRole, float(value))
                    item.setTextAlignment(Qt.AlignCenter)
                else:
                    item.setData(Qt.UserRole, str(value).casefold())
                self.table.setItem(row, column, item)

        self.table.setSortingEnabled(True)
        self._filter_sessions(self.session_search.text())
        self.dashboard.update_data(sessions)
