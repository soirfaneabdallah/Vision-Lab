"""Dialogue de consultation et de suppression sécurisée des sessions."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)


class HistoryDialog(QDialog):
    """Historique filtrable avec confirmation avant toute suppression."""

    def __init__(self, parent, history_data, on_delete):
        super().__init__(parent)
        from fishid.utils import add_logo_to_dialog

        add_logo_to_dialog(self)
        self.setWindowTitle("Historique des sessions — Vision Lab")
        self.setMinimumSize(820, 540)
        self._on_delete_callback = on_delete

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        heading = QLabel("Historique des analyses")
        heading.setObjectName("section")
        layout.addWidget(heading)

        description = QLabel(
            "Retrouvez les analyses enregistrées. Une suppression est définitive "
            "pour l’entrée sélectionnée."
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        layout.addWidget(description)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText(
            "Rechercher une date, une vidéo, un mode ou une classe…"
        )
        self.search_edit.textChanged.connect(self._filter_items)
        filters.addWidget(self.search_edit, 1)

        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        filters.addWidget(self.count_label)
        layout.addLayout(filters)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            ["Date", "Source", "Mode", "Classes", "Shannon", "Durée"]
        )
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        self.tree.setSortingEnabled(False)
        self.tree.header().setStretchLastSection(True)
        self.tree.header().setMinimumSectionSize(85)
        for column, width in enumerate((155, 230, 95, 75, 85, 100)):
            self.tree.setColumnWidth(column, width)

        for session in list(history_data or []):
            stats = session.get("stats", {}) or {}
            mode = str(session.get("mode", "fish")).lower()
            mode_label = (
                "Déchets" if mode == "waste"
                else "Poissons" if mode == "fish"
                else "Inconnu"
            )
            item = QTreeWidgetItem([
                str(session.get("date", ""))[:19].replace("T", " "),
                str(session.get("video_name", "")),
                mode_label,
                str(stats.get("species_count", stats.get("species", 0))),
                f"{float(stats.get('shannon', 0.0) or 0.0):.2f}",
                str(stats.get("duration", "")),
            ])
            item.setToolTip(0, str(session.get("session_id", "")))
            item.setData(0, Qt.UserRole, mode)
            self.tree.addTopLevelItem(item)

        self.tree.setSortingEnabled(True)
        self.tree.currentItemChanged.connect(lambda *_args: self._sync_actions())
        layout.addWidget(self.tree, 1)

        self.empty_label = QLabel()
        self.empty_label.setObjectName("muted")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)

        footer = QHBoxLayout()
        self.delete_button = QPushButton("Supprimer la session sélectionnée")
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self._on_delete)
        footer.addWidget(self.delete_button)
        footer.addStretch()

        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        layout.addLayout(footer)

        self._filter_items()

    def _filter_items(self, query: str = "") -> None:
        """Filtre les sessions sans modifier le fichier d'historique."""
        needle = (query or "").strip().casefold()
        visible = 0
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            values = [
                item.text(column)
                for column in range(self.tree.columnCount())
            ]
            matches = not needle or needle in " ".join(values).casefold()
            item.setHidden(not matches)
            visible += int(matches)

        total = self.tree.topLevelItemCount()
        self.count_label.setText(
            f"{visible} / {total} session(s)" if needle
            else f"{total} session(s)"
        )
        self._sync_actions()
        if total == 0:
            self.empty_label.setText("Aucune session n'est enregistrée pour le moment.")
            self.empty_label.show()
        elif visible == 0:
            self.empty_label.setText(
                "Aucun résultat. Modifiez votre recherche pour retrouver une session."
            )
            self.empty_label.show()
        else:
            self.empty_label.hide()

    def _sync_actions(self) -> None:
        item = self.tree.currentItem()
        self.delete_button.setEnabled(item is not None and not item.isHidden())

    def _on_delete(self) -> None:
        item = self.tree.currentItem()
        if item is None:
            return

        session_id = item.toolTip(0).strip()
        if not session_id:
            QMessageBox.warning(
                self, "Suppression impossible",
                "Cette entrée ne possède pas d'identifiant de session valide.",
            )
            return

        answer = QMessageBox.question(
            self,
            "Confirmer la suppression",
            "Supprimer définitivement cette session de l'historique ?\n\n"
            f"{item.text(1)} — {item.text(0)}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        try:
            self._on_delete_callback(session_id)
        except Exception as exc:
            QMessageBox.critical(
                self, "Échec de la suppression",
                f"La session n'a pas pu être supprimée :\n{exc}",
            )
            return

        index = self.tree.indexOfTopLevelItem(item)
        if index >= 0:
            self.tree.takeTopLevelItem(index)
        self._filter_items(self.search_edit.text())
