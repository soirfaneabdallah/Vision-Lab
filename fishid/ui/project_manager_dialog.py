"""Interface de création et de gestion des projets Vision Lab."""
from __future__ import annotations

import zipfile

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)


class ProjectManagerDialog(QDialog):
    """Liste, crée, renomme, active et archive les projets locaux."""

    def __init__(self, parent, manager, active_project_id: str = ""):
        super().__init__(parent)
        self.manager = manager
        self.active_project_id = str(active_project_id or "")
        self.selected_project_id = None
        self.setWindowTitle("Projets de recherche — Vision Lab")
        self.resize(820, 520)
        self.setMinimumSize(680, 420)

        layout = QVBoxLayout(self)
        title = QLabel("Espaces de travail")
        title.setObjectName("section")
        layout.addWidget(title)
        intro = QLabel(
            "Chaque projet possède son propre espace de données, d'annotations, "
            "de sessions et d'exports. Les projets archivés restent disponibles "
            "dans le dossier projects/archives."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.active_label = QLabel()
        self.active_label.setObjectName("muted")
        layout.addWidget(self.active_label)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Nom", "Description", "Dernière modification", "Identifiant"])
        self.table.setColumnHidden(3, True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.cellDoubleClicked.connect(lambda *_: self._activate())
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.create_button = QPushButton("Nouveau projet")
        self.create_button.clicked.connect(self._create)
        actions.addWidget(self.create_button)
        self.rename_button = QPushButton("Renommer")
        self.rename_button.clicked.connect(self._rename)
        actions.addWidget(self.rename_button)
        self.archive_button = QPushButton("Archiver")
        self.archive_button.clicked.connect(self._archive)
        actions.addWidget(self.archive_button)
        self.check_resources_button = QPushButton("Vérifier les ressources")
        self.check_resources_button.clicked.connect(self._check_resources)
        actions.addWidget(self.check_resources_button)
        self.restore_button = QPushButton("Restaurer une archive")
        self.restore_button.clicked.connect(self._restore_archive)
        actions.addWidget(self.restore_button)
        actions.addStretch()
        self.activate_button = QPushButton("Activer le projet")
        self.activate_button.setObjectName("primary")
        self.activate_button.clicked.connect(self._activate)
        actions.addWidget(self.activate_button)
        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.reject)
        actions.addWidget(close_button)
        layout.addLayout(actions)

        self._refresh()

    def _selected_id(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 3)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _refresh(self):
        projects = self.manager.list_projects()
        self.table.setRowCount(len(projects))
        selected_row = -1
        for row, project in enumerate(projects):
            values = (
                project.get("name", ""),
                project.get("description", ""),
                str(project.get("updated_at", "")).replace("T", " ")[:19],
                project.get("project_id", ""),
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
            self.table.item(row, 3).setData(Qt.ItemDataRole.UserRole, project.get("project_id"))
            if project.get("project_id") == self.active_project_id:
                selected_row = row
        self.active_label.setText(
            f"Projet actif : {next((p.get('name', '') for p in projects if p.get('project_id') == self.active_project_id), 'Aucun')}"
        )
        if selected_row >= 0:
            self.table.selectRow(selected_row)
        elif projects:
            self.table.selectRow(0)
        self._update_buttons()

    def _update_buttons(self):
        selected = self._selected_id()
        self.rename_button.setEnabled(bool(selected))
        self.archive_button.setEnabled(bool(selected))
        self.check_resources_button.setEnabled(bool(selected))
        self.activate_button.setEnabled(bool(selected))

    def _create(self):
        name, accepted = QInputDialog.getText(self, "Nouveau projet", "Nom du projet :")
        if not accepted:
            return
        try:
            project = self.manager.create_project(name)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Création impossible", str(exc))
            return
        self._refresh()
        for row in range(self.table.rowCount()):
            if self.table.item(row, 3).data(Qt.ItemDataRole.UserRole) == project["project_id"]:
                self.table.selectRow(row)
                break

    def _rename(self):
        project_id = self._selected_id()
        if not project_id:
            return
        project = self.manager.open_project(project_id)
        name, accepted = QInputDialog.getText(
            self, "Renommer le projet", "Nouveau nom :", text=project.get("name", "")
        )
        if not accepted:
            return
        try:
            self.manager.rename_project(project_id, name)
            self._refresh()
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Renommage impossible", str(exc))

    def _archive(self):
        project_id = self._selected_id()
        if not project_id:
            return
        project = self.manager.open_project(project_id)
        answer = QMessageBox.question(
            self, "Archiver le projet",
            f"Créer une archive ZIP du projet « {project.get('name')} » ?\n"
            "Le projet original ne sera pas supprimé.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            archive = self.manager.archive_project(project_id)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            QMessageBox.warning(self, "Archivage impossible", str(exc))
            return
        QMessageBox.information(self, "Archive créée", f"Archive enregistrée :\n{archive}")


    def _check_resources(self):
        project_id = self._selected_id()
        if not project_id:
            return
        try:
            result = self.manager.inspect_resources(project_id)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Vérification impossible", str(exc))
            return
        lines = [
            f"Projet : {result['project_name']}",
            f"Ressources vérifiées : {result['checked_count']}",
            f"Chemins manquants : {result['missing_count']}",
            f"Références invalides : {result['invalid_count']}",
            "",
        ]
        for item in result["resources"]:
            status = {
                "available": "Disponible",
                "missing": "MANQUANT",
                "reference": "Référence de session",
                "invalid": "INVALIDE",
            }.get(item["status"], item["status"])
            lines.append(f"[{status}] {item['label']} — {item['path']}")
        message = "\n".join(lines)
        if result["missing_count"] or result["invalid_count"]:
            QMessageBox.warning(self, "Ressources du projet", message)
        else:
            QMessageBox.information(self, "Ressources du projet", message or "Aucune ressource référencée.")

    def _restore_archive(self):
        archive_path, _ = QFileDialog.getOpenFileName(
            self, "Restaurer un projet Vision Lab",
            str(self.manager.archives_dir), "Archives de projets (*.zip);;Tous les fichiers (*.*)",
        )
        if not archive_path:
            return
        try:
            project = self.manager.restore_project_archive(archive_path)
        except (OSError, ValueError, TypeError, zipfile.BadZipFile) as exc:
            QMessageBox.warning(self, "Restauration impossible", str(exc))
            return
        self._refresh()
        for row in range(self.table.rowCount()):
            if self.table.item(row, 3).data(Qt.ItemDataRole.UserRole) == project["project_id"]:
                self.table.selectRow(row)
                break
        QMessageBox.information(
            self, "Projet restauré",
            f"Le projet « {project.get('name', 'Sans nom')} » a été restauré.\n"
            "Sélectionnez-le puis cliquez sur « Activer le projet » pour le reprendre.",
        )

    def _activate(self):
        self.selected_project_id = self._selected_id()
        if self.selected_project_id:
            self.accept()
