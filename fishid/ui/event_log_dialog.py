"""Viewer and CSV export for the local Vision Lab event journal."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)


class EventLogDialog(QDialog):
    """Journal consultable avec contexte détaillé et accès aux événements vidéo."""

    def __init__(self, parent, store, on_event_activated=None):
        super().__init__(parent)
        self.store = store
        self.on_event_activated = on_event_activated
        self.events = []
        self.setWindowTitle("Journal des événements — Vision Lab")
        self.resize(1180, 760)
        self.setMinimumSize(860, 560)

        layout = QVBoxLayout(self)
        title = QLabel("Événements et diagnostics de l'application")
        title.setObjectName("section")
        layout.addWidget(title)
        note = QLabel(
            "Consultez les avertissements, erreurs et événements vidéo. "
            "Sélectionnez une ligne pour examiner son contexte complet ; "
            "les événements vidéo peuvent être rejoints dans la session correspondante."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("Niveau :"))
        self.level_filter = QComboBox()
        self.level_filter.addItem("Tous", "")
        self.level_filter.addItem("Erreur", "ERROR")
        self.level_filter.addItem("Avertissement", "WARNING")
        self.level_filter.addItem("Information", "INFO")
        self.level_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.level_filter)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Rechercher dans les messages, composants ou détails…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.refresh)
        filters.addWidget(self.search_edit, 1)
        self.refresh_button = QPushButton("Actualiser")
        self.refresh_button.clicked.connect(self.refresh)
        filters.addWidget(self.refresh_button)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Date", "Niveau", "Type", "Composant", "Frame", "Message"]
        )
        header = self.table.horizontalHeader()
        for column in (0, 1, 2, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._show_selected_details)
        self.table.cellDoubleClicked.connect(self._activate_event)
        layout.addWidget(self.table, 1)

        details_title = QLabel("Détails de l'événement sélectionné")
        details_title.setObjectName("section")
        layout.addWidget(details_title)
        self.details_view = QPlainTextEdit()
        self.details_view.setReadOnly(True)
        self.details_view.setPlaceholderText("Sélectionnez un événement pour afficher son contexte.")
        self.details_view.setMaximumBlockCount(500)
        self.details_view.setMinimumHeight(105)
        layout.addWidget(self.details_view)

        actions = QHBoxLayout()
        self.count_label = QLabel()
        actions.addWidget(self.count_label)
        actions.addStretch()
        self.navigate_button = QPushButton("Rejoindre dans la vidéo")
        self.navigate_button.setEnabled(False)
        self.navigate_button.clicked.connect(self._activate_selected_event)
        actions.addWidget(self.navigate_button)
        self.export_button = QPushButton("Exporter en CSV")
        self.export_button.clicked.connect(self.export_csv)
        actions.addWidget(self.export_button)
        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.accept)
        actions.addWidget(close_button)
        layout.addLayout(actions)
        self.refresh()

    def refresh(self, *_):
        self.events = self.store.read(
            limit=20_000,
            level=self.level_filter.currentData(),
            search=self.search_edit.text(),
        )
        self.table.setRowCount(len(self.events))
        for row, event in enumerate(self.events):
            context = event.get("context") or {}
            event_type = str(context.get("event_type") or "—")
            frame = context.get("last_seen_frame") if event_type == "track_exited" else context.get("frame_idx")
            values = (
                str(event.get("timestamp", "")).replace("T", " ")[:23],
                event.get("level", ""),
                event_type,
                event.get("logger", ""),
                str(frame) if frame is not None else "—",
                event.get("message", ""),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.table.setItem(row, column, item)
        self.count_label.setText(f"{len(self.events)} événement(s) affiché(s)")
        if self.events:
            self.table.selectRow(0)
        else:
            self.details_view.clear()
            self.navigate_button.setEnabled(False)

    def _selected_event(self):
        row = self.table.currentRow()
        if not 0 <= row < len(self.events):
            return None
        return self.events[row]

    def _show_selected_details(self):
        event = self._selected_event()
        if event is None:
            self.details_view.clear()
            self.navigate_button.setEnabled(False)
            return
        self.details_view.setPlainText(
            json.dumps(event, ensure_ascii=False, indent=2, default=str)
        )
        context = event.get("context") or {}
        has_video_location = (
            bool(context.get("event_type"))
            and (
                context.get("frame_idx") is not None
                or context.get("last_seen_frame") is not None
            )
        )
        self.navigate_button.setEnabled(
            has_video_location and callable(self.on_event_activated)
        )

    def _activate_selected_event(self):
        event = self._selected_event()
        if event is not None and callable(self.on_event_activated):
            self.on_event_activated(event)

    def _activate_event(self, row, _column):
        if 0 <= row < len(self.events) and callable(self.on_event_activated):
            self.on_event_activated(self.events[row])

    def export_csv(self):
        if not self.events:
            QMessageBox.information(self, "Export du journal", "Aucun événement à exporter.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter le journal", "visionlab_events.csv", "Fichier CSV (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            saved = self.store.export_csv(path, self.events)
        except OSError as exc:
            QMessageBox.critical(self, "Export impossible", str(exc))
            return
        QMessageBox.information(self, "Export terminé", f"Journal exporté :\\n{saved}")
