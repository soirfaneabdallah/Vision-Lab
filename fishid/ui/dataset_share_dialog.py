"""Review and filter every file before preparing a public or confidential share."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QRadioButton, QVBoxLayout,
)

from fishid.core.dataset_sharing import list_shareable_files, create_selected_share_archive


class DatasetShareDialog(QDialog):
    """Explicit file-level sharing review; never modifies the source archive."""

    def __init__(self, parent, source_archive: str):
        super().__init__(parent)
        self.source_archive = str(source_archive)
        self.setWindowTitle("Contrôle des données à partager — Vision Lab")
        self.resize(760, 650)
        self.setMinimumSize(640, 500)
        self.entries = list_shareable_files(self.source_archive)

        layout = QVBoxLayout(self)
        title = QLabel("Vérifier et sélectionner les données")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        layout.addWidget(title)
        intro = QLabel(
            "Décochez chaque fichier que vous ne souhaitez pas transmettre. "
            "Les fichiers exclus resteront intacts dans votre dataset local. "
            "Le paquet partagé sera une nouvelle archive indépendante."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        toolbar = QHBoxLayout()
        self.select_all = QPushButton("Tout sélectionner")
        self.select_all.clicked.connect(lambda: self._set_all(True))
        toolbar.addWidget(self.select_all)
        self.select_none = QPushButton("Tout désélectionner")
        self.select_none.clicked.connect(lambda: self._set_all(False))
        toolbar.addWidget(self.select_none)
        toolbar.addStretch()
        layout.addLayout(toolbar)

        self.file_list = QListWidget()
        for entry in self.entries:
            size_mb = entry["size"] / (1024 * 1024)
            label = f'{entry["path"]}  ·  {size_mb:.2f} Mo  ·  {entry["category"]}'
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, entry["path"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(
                Qt.Checked if entry["selected_by_default"] else Qt.Unchecked
            )
            self.file_list.addItem(item)
        layout.addWidget(self.file_list, 1)

        self.predictions = QCheckBox(
            "Inclure les prédictions originales du modèle (annotations.json)"
        )
        self.predictions.setChecked(False)
        self.predictions.setToolTip(
            "Décochez cette option pour ne pas transmettre les sorties brutes du modèle."
        )
        layout.addWidget(self.predictions)

        self.metadata = QCheckBox(
            "Inclure le nom du projet et les métadonnées de recherche"
        )
        self.metadata.setChecked(True)
        layout.addWidget(self.metadata)

        destination_label = QLabel("Destination prévue")
        destination_label.setStyleSheet("font-weight:700;")
        layout.addWidget(destination_label)
        destination_row = QHBoxLayout()
        self.github = QRadioButton("GitHub — partage public")
        self.email = QRadioButton("E-mail — transmission confidentielle")
        self.github.setChecked(True)
        destination_row.addWidget(self.github)
        destination_row.addWidget(self.email)
        layout.addLayout(destination_row)

        privacy = QLabel(
            "Attention : GitHub public rendra les fichiers accessibles publiquement. "
            "Pour les données confidentielles, choisissez e-mail et vérifiez le destinataire "
            "ainsi que la protection de l'archive. Aucun transfert n'est déclenché ici."
        )
        privacy.setWordWrap(True)
        privacy.setStyleSheet("color:#C58A2A;")
        layout.addWidget(privacy)

        self.summary = QLabel("")
        layout.addWidget(self.summary)
        self.file_list.itemChanged.connect(self._refresh_summary)
        self._refresh_summary()

        actions = QHBoxLayout()
        prepare = QPushButton("Préparer l'archive sélectionnée…")
        prepare.setObjectName("primary")
        prepare.clicked.connect(self._prepare)
        actions.addWidget(prepare)
        close = QPushButton("Annuler")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)

    def _set_all(self, checked: bool):
        for index in range(self.file_list.count()):
            self.file_list.item(index).setCheckState(
                Qt.Checked if checked else Qt.Unchecked
            )
        self._refresh_summary()

    def _selected_paths(self):
        return [
            self.file_list.item(index).data(Qt.UserRole)
            for index in range(self.file_list.count())
            if self.file_list.item(index).checkState() == Qt.Checked
        ]

    def _refresh_summary(self, *_):
        selected = self._selected_paths()
        total = sum(
            item["size"] for item in self.entries if item["path"] in selected
        )
        self.summary.setText(
            f"{len(selected)} fichier(s) sélectionné(s) sur {len(self.entries)} "
            f"· {total / (1024 * 1024):.2f} Mo avant compression"
        )

    def _prepare(self):
        selected = self._selected_paths()
        if not selected:
            QMessageBox.warning(
                self, "Sélection vide",
                "Sélectionnez au moins un fichier avant de continuer.",
            )
            return
        if self.github.isChecked():
            warning = (
                "Vous préparez un paquet destiné à un dépôt GitHub public. "
                "Tout fichier inclus pourra être consulté et téléchargé publiquement. "
                "Confirmez-vous avoir vérifié chaque fichier ?"
            )
        else:
            warning = (
                "Vous préparez un paquet destiné à un envoi confidentiel par e-mail. "
                "Vérifiez le destinataire et protégez l'archive avant son envoi. "
                "Confirmez-vous avoir vérifié chaque fichier ?"
            )
        if QMessageBox.question(
            self, "Confirmation de partage", warning,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        default_name = Path(self.source_archive).stem + (
            "_public_selection.zip" if self.github.isChecked()
            else "_confidential_selection.zip"
        )
        destination, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le paquet filtré", default_name, "Archive ZIP (*.zip)"
        )
        if not destination:
            return
        if not destination.lower().endswith(".zip"):
            destination += ".zip"
        try:
            manifest = create_selected_share_archive(
                self.source_archive,
                destination,
                selected,
                include_model_predictions=self.predictions.isChecked(),
                include_research_metadata=self.metadata.isChecked(),
            )
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Préparation impossible", str(exc))
            return
        target = "GitHub public" if self.github.isChecked() else "e-mail confidentiel"
        QMessageBox.information(
            self, "Paquet filtré prêt",
            f"Archive préparée pour : {target}\n"
            f"Fichiers inclus : {len(manifest['shared_files'])}\n"
            f"Archive : {destination}\n\n"
            "Aucun transfert n'a été effectué. Vous pouvez encore vérifier le contenu "
            "de cette archive avant de la publier ou de l'envoyer.",
        )
        self.accept()
