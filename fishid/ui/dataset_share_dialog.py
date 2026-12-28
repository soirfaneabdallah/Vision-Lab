"""File-by-file review and real transfer dialog for Vision Lab datasets."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QProgressBar, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from fishid.core.dataset_sharing import (
    create_selected_share_archive, list_shareable_files,
    publish_dataset_github_release, send_dataset_email,
)


class DatasetTransferWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, archive_path: str, source_archive: str, selected_paths: list[str],
                 include_predictions: bool, include_metadata: bool, destination: str,
                 options: dict, parent=None):
        super().__init__(parent)
        self.archive_path = archive_path
        self.source_archive = source_archive
        self.selected_paths = list(selected_paths)
        self.include_predictions = include_predictions
        self.include_metadata = include_metadata
        self.destination = destination
        self.options = dict(options)

    def run(self):
        try:
            create_selected_share_archive(
                self.source_archive, self.archive_path, self.selected_paths,
                include_model_predictions=self.include_predictions,
                include_research_metadata=self.include_metadata,
            )
            if self.destination == "github":
                result = publish_dataset_github_release(
                    self.archive_path,
                    self.options["repository"],
                    self.options["tag"],
                    self.options["token"],
                    release_name=self.options.get("release_name"),
                )
            else:
                result = send_dataset_email(
                    self.archive_path,
                    self.options["recipient"],
                    self.options["host"],
                    self.options["port"],
                    self.options["username"],
                    self.options["password"],
                    sender=self.options["sender"],
                    use_tls=self.options["use_tls"],
                    max_attachment_mb=self.options["max_attachment_mb"],
                    subject=self.options["subject"],
                )
            result["destination"] = self.destination
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class DatasetShareDialog(QDialog):
    """Explicitly review each file, then save, publish, or email a filtered ZIP."""

    def __init__(self, parent, source_archive: str):
        super().__init__(parent)
        self.source_archive = str(source_archive)
        self.setWindowTitle("Partage sécurisé d'un dataset — Vision Lab")
        self.resize(980, 760)
        self.setMinimumSize(820, 640)
        self.entries = list_shareable_files(self.source_archive)
        self._temp_archive = None

        root = QVBoxLayout(self)
        title = QLabel("Préparer le partage du dataset")
        title.setObjectName("heading")
        title.setStyleSheet("font-size:22px;font-weight:700;")
        root.addWidget(title)
        intro = QLabel(
            "Vérifiez les fichiers un par un, choisissez une destination, puis confirmez le transfert. "
            "Le dataset source ne sera jamais modifié."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        root.addWidget(intro)

        privacy = QLabel(
            "Confidentialité : vous pouvez exclure chaque fichier, y compris les annotations humaines. "
            "Les prédictions du modèle et les métadonnées de recherche peuvent être retirées. "
            "Les fichiers non cochés ne seront pas inclus."
        )
        privacy.setWordWrap(True)
        privacy.setStyleSheet("padding:10px;border-radius:6px;background:rgba(190,140,40,0.12);")
        root.addWidget(privacy)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        files_tab = QWidget()
        files_layout = QVBoxLayout(files_tab)
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un fichier…")
        self.search.textChanged.connect(self._filter_rows)
        toolbar.addWidget(self.search, 1)
        self.category = QComboBox()
        self.category.addItems(["Toutes les catégories", "Images", "Annotations", "Documentation", "Autres fichiers"])
        self.category.currentTextChanged.connect(self._filter_rows)
        toolbar.addWidget(self.category)
        self.select_all = QPushButton("Tout cocher")
        self.select_all.clicked.connect(lambda: self._set_all(True))
        toolbar.addWidget(self.select_all)
        self.select_none = QPushButton("Tout décocher")
        self.select_none.clicked.connect(lambda: self._set_all(False))
        toolbar.addWidget(self.select_none)
        files_layout.addLayout(toolbar)

        self.file_table = QTableWidget(0, 4)
        self.file_table.setHorizontalHeaderLabels(["Inclure", "Fichier", "Catégorie", "Taille"])
        self.file_table.verticalHeader().hide()
        self.file_table.setAlternatingRowColors(True)
        self.file_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.file_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.file_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.file_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        for entry in self.entries:
            row = self.file_table.rowCount()
            self.file_table.insertRow(row)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Checked if entry["selected_by_default"] else Qt.CheckState.Unchecked)
            check.setData(Qt.ItemDataRole.UserRole, entry["path"])
            self.file_table.setItem(row, 0, check)
            name = QTableWidgetItem(entry["path"])
            name.setToolTip(entry["path"])
            self.file_table.setItem(row, 1, name)
            category_label = {
                "images": "Images", "annotations": "Annotations",
                "documentation": "Documentation", "other": "Autres fichiers",
            }.get(entry["category"], "Autres fichiers")
            self.file_table.setItem(row, 2, QTableWidgetItem(category_label))
            self.file_table.setItem(row, 3, QTableWidgetItem(self._format_size(entry["size"])))
        self.file_table.itemChanged.connect(self._refresh_summary)
        files_layout.addWidget(self.file_table, 1)

        options = QGroupBox("Options de confidentialité — communes à GitHub et à l'e-mail")
        options_layout = QVBoxLayout(options)
        self.predictions = QCheckBox("Inclure les prédictions originales du modèle")
        self.predictions.setChecked(False)
        self.predictions.setToolTip("Désactivé : le champ model_prediction est retiré des annotations.")
        self.metadata = QCheckBox("Inclure le nom du projet et les métadonnées de recherche")
        self.metadata.setChecked(False)
        options_layout.addWidget(self.predictions)
        options_layout.addWidget(self.metadata)
        files_layout.addWidget(options)
        self.tabs.addTab(files_tab, "1. Fichiers")

        github_tab = QWidget()
        github_form = QFormLayout(github_tab)
        self.github_repo = QLineEdit()
        self.github_repo.setPlaceholderText("proprietaire/nom-du-depot")
        self.github_tag = QLineEdit("dataset-v1.0")
        self.github_name = QLineEdit()
        self.github_name.setPlaceholderText("Nom affiché de la release (facultatif)")
        github_form.addRow("Dépôt GitHub", self.github_repo)
        github_form.addRow("Tag de release", self.github_tag)
        github_form.addRow("Nom de la release", self.github_name)
        token_ready = bool(os.environ.get("VISION_LAB_GITHUB_TOKEN"))
        self.github_status = QLabel(
            "Jeton détecté : VISION_LAB_GITHUB_TOKEN est configuré."
            if token_ready else
            "Jeton manquant : configurez VISION_LAB_GITHUB_TOKEN dans l'environnement Windows."
        )
        self.github_status.setWordWrap(True)
        github_form.addRow("Configuration", self.github_status)
        note = QLabel(
            "Le ZIP sera publié comme fichier joint à une GitHub Release (pas dans l'historique Git). "
            "La visibilité suit celle du dépôt : une release d'un dépôt public est téléchargeable publiquement."
        )
        note.setWordWrap(True)
        github_form.addRow(note)
        self.tabs.addTab(github_tab, "2. GitHub")

        email_tab = QWidget()
        email_form = QFormLayout(email_tab)
        self.recipient = QLineEdit()
        self.recipient.setPlaceholderText("destinataire@exemple.org")
        self.email_subject = QLineEdit("Dataset Vision Lab")
        email_form.addRow("Adresse du destinataire", self.recipient)
        email_form.addRow("Objet", self.email_subject)
        smtp_ready = all(os.environ.get(key) for key in (
            "VISION_LAB_SMTP_HOST", "VISION_LAB_SMTP_USER", "VISION_LAB_SMTP_PASSWORD"
        ))
        self.email_status = QLabel(
            "Configuration SMTP détectée." if smtp_ready else
            "Configuration SMTP incomplète. Définissez VISION_LAB_SMTP_HOST, "
            "VISION_LAB_SMTP_PORT, VISION_LAB_SMTP_USER, VISION_LAB_SMTP_PASSWORD "
            "et éventuellement VISION_LAB_SMTP_FROM."
        )
        self.email_status.setWordWrap(True)
        email_form.addRow("Configuration", self.email_status)
        self.tabs.addTab(email_tab, "3. E-mail")

        destination_row = QHBoxLayout()
        destination_row.addWidget(QLabel("Destination du transfert"))
        self.destination_combo = QComboBox()
        self.destination_combo.addItems(["GitHub Release", "E-mail"])
        self.destination_combo.currentIndexChanged.connect(self._sync_destination_tab)
        destination_row.addWidget(self.destination_combo)
        destination_row.addStretch(1)
        root.addLayout(destination_row)
        self.tabs.currentChanged.connect(self._sync_destination_from_tab)

        self.summary = QLabel()
        self.summary.setObjectName("muted")
        root.addWidget(self.summary)
        self.transfer_status = QLabel("Prêt pour le partage.")
        self.transfer_status.setObjectName("muted")
        root.addWidget(self.transfer_status)
        self.transfer_progress = QProgressBar()
        self.transfer_progress.setRange(0, 0)
        self.transfer_progress.hide()
        root.addWidget(self.transfer_progress)
        footer = QHBoxLayout()
        self.save_button = QPushButton("Enregistrer le ZIP filtré…")
        self.save_button.clicked.connect(self._save_archive)
        footer.addWidget(self.save_button)
        footer.addStretch(1)
        self.transfer_button = QPushButton("Transférer maintenant")
        self.transfer_button.setObjectName("primary")
        self.transfer_button.clicked.connect(self._transfer)
        footer.addWidget(self.transfer_button)
        self.close_button = QPushButton("Fermer")
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.close_button)
        self._transfer_worker = None
        self._transfer_success = False
        root.addLayout(footer)
        self._refresh_summary()

    @staticmethod
    def _format_size(size: int) -> str:
        return f"{size / 1048576:.2f} Mio" if size >= 1048576 else f"{size / 1024:.1f} Kio"

    def _selected_paths(self) -> list[str]:
        paths = []
        for row in range(self.file_table.rowCount()):
            item = self.file_table.item(row, 0)
            if item.checkState() == Qt.CheckState.Checked:
                paths.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return paths

    def _set_all(self, checked: bool):
        self.file_table.blockSignals(True)
        for row in range(self.file_table.rowCount()):
            self.file_table.item(row, 0).setCheckState(
                Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            )
        self.file_table.blockSignals(False)
        self._refresh_summary()

    def _filter_rows(self, *_):
        query = self.search.text().strip().casefold()
        category = self.category.currentText()
        for row in range(self.file_table.rowCount()):
            path = self.file_table.item(row, 1).text().casefold()
            row_category = self.file_table.item(row, 2).text()
            visible = (not query or query in path) and (
                category == "Toutes les catégories" or category == row_category
            )
            self.file_table.setRowHidden(row, not visible)

    def _refresh_summary(self, *_):
        selected = set(self._selected_paths())
        total = sum(item["size"] for item in self.entries if item["path"] in selected)
        self.summary.setText(
            f"{len(selected)} fichier(s) sélectionné(s) / {len(self.entries)} · "
            f"{self._format_size(total)} avant compression · annotations humaines : {'incluses' if 'annotations.json' in selected else 'exclues'}"
        )

    def _make_archive(self, destination: str) -> dict:
        selected = self._selected_paths()
        if not selected:
            raise ValueError("Cochez au moins un fichier à partager.")
        return create_selected_share_archive(
            self.source_archive, destination, selected,
            include_model_predictions=self.predictions.isChecked(),
            include_research_metadata=self.metadata.isChecked(),
        )

    def _save_archive(self):
        default = Path(self.source_archive).stem + "_share_filtered.zip"
        path, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le paquet filtré", default, "Archive ZIP (*.zip)"
        )
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        try:
            result = self._make_archive(path)
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Préparation impossible", str(exc))
            return
        QMessageBox.information(
            self, "Archive créée",
            f"Paquet filtré enregistré :\n{path}\n"
            f"{len(result['shared_files'])} fichier(s) inclus. Aucun transfert effectué.",
        )

    def _sync_destination_tab(self, index: int):
        target_tab = 1 if index == 0 else 2
        if self.tabs.currentIndex() != target_tab:
            self.tabs.setCurrentIndex(target_tab)

    def _sync_destination_from_tab(self, index: int):
        if index in (1, 2):
            self.destination_combo.blockSignals(True)
            self.destination_combo.setCurrentIndex(0 if index == 1 else 1)
            self.destination_combo.blockSignals(False)

    def _transfer(self):
        selected = self._selected_paths()
        if not selected:
            QMessageBox.warning(self, "Sélection vide", "Cochez au moins un fichier.")
            return
        github = self.destination_combo.currentIndex() == 0
        if github:
            repo, tag = self.github_repo.text().strip(), self.github_tag.text().strip()
            if not repo or not tag:
                QMessageBox.warning(self, "Informations manquantes", "Indiquez le dépôt et le tag GitHub.")
                return
            token = os.environ.get("VISION_LAB_GITHUB_TOKEN", "")
            if not token:
                QMessageBox.warning(self, "Jeton absent", "Configurez VISION_LAB_GITHUB_TOKEN avant le transfert.")
                return
            destination = f"GitHub Release : {repo} · {tag}"
            options = {
                "repository": repo, "tag": tag, "token": token,
                "release_name": self.github_name.text().strip() or None,
            }
            destination_key = "github"
        else:
            recipient = self.recipient.text().strip()
            if not recipient:
                QMessageBox.warning(self, "Destinataire manquant", "Indiquez l'adresse e-mail du destinataire.")
                return
            destination = f"Courriel vers : {recipient}"
            username = os.environ.get("VISION_LAB_SMTP_USER", "")
            try:
                smtp_port = int(os.environ.get("VISION_LAB_SMTP_PORT", "587"))
                attachment_limit = float(os.environ.get("VISION_LAB_SMTP_MAX_ATTACHMENT_MB", "20"))
            except ValueError:
                QMessageBox.warning(
                    self, "Configuration SMTP invalide",
                    "VISION_LAB_SMTP_PORT et VISION_LAB_SMTP_MAX_ATTACHMENT_MB doivent être numériques.",
                )
                return
            options = {
                "recipient": recipient,
                "host": os.environ.get("VISION_LAB_SMTP_HOST", ""),
                "port": smtp_port,
                "username": username,
                "password": os.environ.get("VISION_LAB_SMTP_PASSWORD", ""),
                "sender": os.environ.get("VISION_LAB_SMTP_FROM", username),
                "use_tls": os.environ.get("VISION_LAB_SMTP_USE_TLS", "true").lower() not in {"0", "false", "no"},
                "max_attachment_mb": attachment_limit,
                "subject": self.email_subject.text().strip(),
            }
            destination_key = "email"
        warning = (
            f"Vous allez transmettre {len(selected)} fichier(s) sélectionné(s) vers {destination}.\n\n"
            "Vérifiez les droits, la confidentialité et les options de retrait des prédictions/métadonnées. "
            "Cette action transmet réellement les données. Continuer ?"
        )
        if QMessageBox.question(
            self, "Confirmer le transfert", warning,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return

        temp = tempfile.NamedTemporaryFile(prefix="visionlab_share_", suffix=".zip", delete=False)
        temp.close()
        self._temp_archive = temp.name
        self.transfer_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.transfer_progress.show()
        self.transfer_status.setText("Préparation de l'archive et transfert en cours…")
        self._transfer_worker = DatasetTransferWorker(
            self._temp_archive, self.source_archive, selected,
            self.predictions.isChecked(), self.metadata.isChecked(),
            destination_key, options, self,
        )
        self._transfer_worker.completed.connect(self._on_transfer_completed)
        self._transfer_worker.failed.connect(self._on_transfer_failed)
        self._transfer_worker.finished.connect(self._on_transfer_finished)
        self._transfer_worker.start()

    def _on_transfer_completed(self, result: dict):
        if result.get("destination") == "github":
            details = (
                f"Release : {result.get('release_url', '')}\n"
                f"Téléchargement : {result.get('download_url') or 'URL non fournie'}"
            )
        else:
            details = (
                f"Message envoyé à {result.get('recipient')} avec "
                f"{self._format_size(result.get('size', 0))} en pièce jointe."
            )
        self.transfer_status.setText("Transfert terminé avec succès.")
        QMessageBox.information(self, "Transfert terminé", details)

    def _on_transfer_failed(self, message: str):
        self.transfer_status.setText("Le transfert a échoué. Vérifiez la configuration et réessayez.")
        QMessageBox.critical(self, "Transfert échoué", message)

    def _on_transfer_finished(self):
        self.transfer_progress.hide()
        self.transfer_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self.close_button.setEnabled(True)
        if self._temp_archive and Path(self._temp_archive).exists():
            try:
                Path(self._temp_archive).unlink()
            except OSError:
                pass
        self._temp_archive = None
        self._transfer_worker = None

    def closeEvent(self, event):
        worker = self._transfer_worker
        if worker is not None and worker.isRunning():
            QMessageBox.warning(
                self, "Transfert en cours",
                "Attendez la fin du transfert avant de fermer cette fenêtre.",
            )
            event.ignore()
            return
        super().closeEvent(event)
