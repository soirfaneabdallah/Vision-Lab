"""Viewer and CSV export for the local Vision Lab event journal."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)


class EventLogDialog(QDialog):
    def __init__(self, parent, store, on_event_activated=None):
        super().__init__(parent)
        self.store = store
        self.on_event_activated = on_event_activated
        self.events = []
        self.setWindowTitle("Journal des événements — Vision Lab")
        self.resize(1100, 620)
        self.setMinimumSize(820, 440)

        layout = QVBoxLayout(self)
        title = QLabel("Événements et diagnostics de l'application")
        title.setObjectName("section")
        layout.addWidget(title)
        note = QLabel(
            "Les avertissements et erreurs Python sont enregistrés automatiquement. "
            "Les actions importantes de l'application sont également journalisées localement."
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
        self.search_edit.setPlaceholderText("Rechercher dans les messages ou les composants…")
        self.search_edit.textChanged.connect(self.refresh)
        filters.addWidget(self.search_edit, 1)
        self.refresh_button = QPushButton("Actualiser")
        self.refresh_button.clicked.connect(self.refresh)
        filters.addWidget(self.refresh_button)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Date", "Niveau", "Composant", "Message"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self._activate_event)
        self.table.setToolTip("Double-cliquez sur un événement de la session vidéo active pour rejoindre sa frame.")
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.count_label = QLabel()
        actions.addWidget(self.count_label)
        actions.addStretch()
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
            values = (
                str(event.get("timestamp", "")).replace("T", " ")[:23],
                event.get("level", ""),
                event.get("logger", ""),
                event.get("message", ""),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 3:
                    item.setToolTip(json.dumps(event.get("context") or {}, ensure_ascii=False, indent=2))
                self.table.setItem(row, column, item)
        self.count_label.setText(f"{len(self.events)} événement(s) affiché(s)")


    def _activate_event(self, row, _column):
        if not callable(self.on_event_activated) or not (0 <= row < len(self.events)):
            return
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
        QMessageBox.information(self, "Export terminé", f"Journal exporté :\n{saved}")
