"""Panneau latéral : synthèse de l'analyse en cours, comptée par piste de suivi."""
from __future__ import annotations

import datetime
from types import SimpleNamespace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from fishid.core.ecology import analyse, to_history_stats


def _label(text: str, name: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


class DetectionsPanel(QWidget):
    """Affiche les pistes observées ; les couleurs de fond viennent du thème."""

    export_requested = Signal()
    reset_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("detectionsPanel")
        self.class_items: dict[str, int] = {}
        self._tracks: list = []
        self._visible = 0
        self._maxn: dict[str, int] = {}
        self._has_data = False
        self._note = ""
        self._start: datetime.datetime | None = None
        self._end: datetime.datetime | None = None
        self._unknown = 0
        self._warnings: tuple = ()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        self.title = _label("Analyse en cours · Poissons", "section")
        # Les précisions méthodologiques restent à un clic, sans encombrer le panneau.
        self.info = QToolButton()
        self.info.setText("ⓘ")
        self.info.setCursor(Qt.PointingHandCursor)
        self.info.setToolTip("Méthode et limites")
        self.info.setStyleSheet("QToolButton{border:0;background:transparent;font-size:18px;"
                                "color:#8A9BB5;padding:2px 6px}QToolButton:hover{color:#3B9CFF}")
        self.info.clicked.connect(self._show_method)
        head = QHBoxLayout()
        head.addWidget(self.title, 1)
        head.addWidget(self.info)
        layout.addLayout(head)
        self.alert = _label("")
        self.alert.setWordWrap(True)
        self.alert.setStyleSheet("background:rgba(255,176,32,35);border-radius:8px;"
                                 "color:#D98E04;padding:7px 10px")
        layout.addWidget(self.alert)

        self.tiles = self._tiles(layout, (("Pistes uniques", "#3B9CFF"), ("Visibles", "#22C993"),
                                          ("Disparues", "#FF8A3D"), ("Classes", "#A879FF"),
                                          ("Inconnues", "#FF4D67"), ("Durée", "#8A9BB5")), 3)
        self.indices = self._tiles(layout, (("Shannon", "#3B9CFF"), ("Simpson", "#FF8A3D"),
                                            ("Pielou", "#22C993")), 3)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Espèce", "Pistes", "Conf.", "%", "MaxN"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setStyleSheet("QTreeWidget{border-radius:10px;padding:4px}"
                                "QTreeWidget::item{height:32px}")
        self.tree.headerItem().setToolTip(4, "Maximum d'individus visibles sur une même image")
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnHidden(3, True)          # proportion affichée en infobulle
        header.setStyleSheet("QHeaderView::section{padding:8px 4px}")
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(1, Qt.DescendingOrder)
        layout.addWidget(self.tree, 1)
        self.empty = _label("Aucune observation pour le moment.\nLancez une analyse pour commencer.", "muted")
        self.empty.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty, 1)

        actions = QHBoxLayout()
        self.btn_clear = QPushButton("Vider")
        self.btn_clear.clicked.connect(self._confirm_clear)
        self.btn_export = QPushButton("Exporter le rapport")
        self.btn_export.setObjectName("primary")
        self.btn_export.clicked.connect(lambda _=False: self.export_requested.emit())
        actions.addWidget(self.btn_clear)
        actions.addWidget(self.btn_export, 1)
        layout.addLayout(actions)
        self._render()

    @staticmethod
    def _tiles(layout: QVBoxLayout, specs: tuple, columns: int) -> list[QLabel]:
        grid = QGridLayout()
        values = []
        for i, (caption, color) in enumerate(specs):
            tile = QFrame()
            tile.setObjectName("tileCard")
            # Fond translucide et liseré coloré : lisible en thème sombre comme clair.
            tile.setStyleSheet("QFrame#tileCard{background:rgba(110,140,190,26);border-radius:10px;"
                               f"border-left:3px solid {color}}}")
            box = QVBoxLayout(tile)
            box.setContentsMargins(12, 8, 8, 8)
            box.setSpacing(2)
            box.addWidget(_label(caption, "muted"))
            value = _label("—")
            value.setStyleSheet(f"color:{color};font-size:20px;font-weight:700")
            box.addWidget(value)
            values.append(value)
            grid.addWidget(tile, i // columns, i % columns)
        layout.addLayout(grid)
        return values

    def set_mode(self, mode: str) -> None:
        self.title.setText(f"Analyse en cours · {'Poissons' if mode == 'fish' else 'Déchets'}")

    def set_registry(self, registry, source: str = "") -> None:
        """Affiche le bilan cumulatif du registre de pistes."""
        self._tracks = registry.summary()
        self._maxn = dict(registry.maxn)
        self._visible = len(registry.visible)
        self._has_data = bool(registry.tracks or registry.untracked)
        self._note = ("Suivi indisponible ou pistes non confirmées : rien n'est compté."
                      if registry.untracked and not registry.tracks else "")
        self._end = datetime.datetime.now()
        self._start = (self._start or self._end) if self._has_data else None
        self._render()

    def _report(self):
        self._unknown = sum(t.class_name == "Inconnu" for t in self._tracks)
        return analyse(self._tracks)

    def _duration(self) -> str:
        if not self._start:
            return "0 s"
        minutes, seconds = divmod(int((self._end - self._start).total_seconds()), 60)
        return f"{minutes} min {seconds} s" if minutes else f"{seconds} s"

    def _render(self) -> None:
        report = self._report()
        total = report.total_tracks
        self.class_items = dict(report.counts)
        for widget, value in zip(self.tiles, (len(self._tracks), self._visible, len(self._tracks) - self._visible,
                                            report.richness, self._unknown, self._duration())):
            widget.setText(str(value))
        for widget, value in zip(self.indices, (report.shannon, report.simpson, report.pielou)):
            widget.setText("—" if value is None else f"{value:.3f}")
        self.tree.clear()
        for name, count in report.counts.items():
            item = QTreeWidgetItem([name, "", f"{report.mean_confidence[name]:.0%}"])
            item.setData(1, Qt.DisplayRole, count)
            item.setToolTip(0, f"{name}\n{100 * count / total:.1f} % des pistes identifiées")
            if " " in name:          # nom binomial : italique, comme l'usage scientifique
                font = item.font(0)
                font.setItalic(True)
                item.setFont(0, font)
            item.setData(3, Qt.DisplayRole, round(100 * count / total, 1))
            item.setData(4, Qt.DisplayRole, self._maxn.get(name, 0))
            self.tree.addTopLevelItem(item)
        self._warnings = report.warnings if self._has_data else ()
        self.alert.setText(self._note)
        self.alert.setVisible(bool(self._note))
        self.tree.setVisible(bool(report.counts))
        self.empty.setVisible(not report.counts)
        self.btn_export.setEnabled(bool(total))
        self.btn_clear.setEnabled(self._has_data)

    def _show_method(self) -> None:
        lines = list(self._warnings) or [
            "Les indices sont calculés sur les pistes de suivi, pas sur les détections répétées."]
        lines.append("MaxN : maximum d'individus d'une classe visibles sur une même image.")
        QMessageBox.information(self, "Méthode et limites", "\n\n".join(lines))

    def get_all_stats(self) -> dict:
        report = self._report()
        stats = to_history_stats(report)
        stats.update(anomalies=self._unknown, duration=self._duration(), richness=report.richness)
        return stats

    def _confirm_clear(self) -> None:
        if QMessageBox.question(self, "Vider", "Effacer les statistiques affichées ?") != QMessageBox.Yes:
            return
        self.reset_requested.emit()

    def clear_all(self) -> None:
        """Vide l'affichage ; le registre est réinitialisé par la session vidéo."""
        self._tracks, self._maxn, self._visible = [], {}, 0
        self._has_data, self._note = False, ""
        self._start = self._end = None
        self._render()