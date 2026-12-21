"""Panneau latéral : synthèse de l'analyse en cours, comptée par piste de suivi."""
from __future__ import annotations

import datetime
from types import SimpleNamespace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from fishid.core.ecology import analyse, to_history_stats


def _label(text: str, name: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


class DetectionsPanel(QWidget):
    """Affiche les pistes observées ; les couleurs de fond viennent du thème."""

    export_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("detectionsPanel")
        self.class_items: dict[str, int] = {}
        self._sources: dict[str, list] = {}
        self._ignored: dict[int, object] = {}
        self._start: datetime.datetime | None = None
        self._end: datetime.datetime | None = None
        self._unknown = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        self.title = _label("Analyse en cours · Poissons", "section")
        layout.addWidget(self.title)

        self.tiles = self._tiles(layout, (("Pistes", "#3B9CFF"), ("Classes", "#22C993"),
                                          ("Inconnues", "#FF4D67"), ("Durée", "#A879FF")), 2)
        self.indices = self._tiles(layout, (("Shannon", "#3B9CFF"), ("Simpson", "#FF8A3D"),
                                            ("Pielou", "#22C993")), 3)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Classe prédite", "Pistes", "Conf.", "%"])
        self.tree.setRootIsDecorated(False)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(1, Qt.DescendingOrder)
        layout.addWidget(self.tree, 1)

        self.notes = _label("", "muted")
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)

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
            tile.setObjectName("card")
            box = QVBoxLayout(tile)
            box.setContentsMargins(10, 8, 10, 8)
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

    def set_observations(self, observations: list, source: str) -> None:
        """Remplace les observations d'une source (vidéo ou image) puis actualise."""
        self._sources[source] = [o for o in observations if id(o) not in self._ignored]
        self._end = datetime.datetime.now()
        self._start = self._start or self._end
        self._render()

    def _report(self):
        merged = [SimpleNamespace(class_id=(source, o.class_id), class_name=o.class_name,
                                  confidence=o.confidence)
                  for source, items in self._sources.items() for o in items]
        names: dict[tuple, set[str]] = {}
        for o in merged:
            names.setdefault(o.class_id, set()).add(o.class_name)
        self._unknown = sum(1 for n in names.values() if "Inconnu" in n and n <= {"Inconnu", "?", "Incertain"})
        return analyse(merged)

    def _duration(self) -> str:
        if not self._start:
            return "0 s"
        minutes, seconds = divmod(int((self._end - self._start).total_seconds()), 60)
        return f"{minutes} min {seconds} s" if minutes else f"{seconds} s"

    def _render(self) -> None:
        report = self._report()
        total = report.total_tracks
        self.class_items = dict(report.counts)
        for widget, value in zip(self.tiles, (total, report.richness, self._unknown, self._duration())):
            widget.setText(str(value))
        for widget, value in zip(self.indices, (report.shannon, report.simpson, report.pielou)):
            widget.setText("—" if value is None else f"{value:.3f}")
        self.tree.clear()
        for name, count in report.counts.items():
            item = QTreeWidgetItem([name, "", f"{report.mean_confidence[name]:.0%}"])
            item.setData(1, Qt.DisplayRole, count)
            item.setData(3, Qt.DisplayRole, round(100 * count / total, 1))
            self.tree.addTopLevelItem(item)
        self.notes.setText("\n".join(report.warnings) if self._sources else "Aucune analyse en cours.")
        self.btn_export.setEnabled(bool(total))
        self.btn_clear.setEnabled(bool(self._sources))

    def get_all_stats(self) -> dict:
        report = self._report()
        stats = to_history_stats(report)
        stats.update(anomalies=self._unknown, duration=self._duration(), richness=report.richness)
        return stats

    def _confirm_clear(self) -> None:
        if QMessageBox.question(self, "Vider", "Effacer les statistiques affichées ?") != QMessageBox.Yes:
            return
        seen = {id(o): o for items in self._sources.values() for o in items}
        self.clear_all()
        self._ignored = seen

    def clear_all(self) -> None:
        self._sources.clear()
        self._ignored = {}
        self._start = self._end = None
        self._render()
