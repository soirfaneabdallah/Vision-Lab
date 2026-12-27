"""Dataset workspace for exporting human-validated classification and detection data."""
from __future__ import annotations

import json
import os
import zipfile
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

from fishid.ui.dataset_share_dialog import DatasetShareDialog

from fishid.core.dataset_builder import (
    build_dataset_archive,
    extract_dataset_archive,
    inspect_dataset_archive,
)
from fishid.core.dataset_quality import inspect_annotation_dataset


class DatasetStudioDialog(QDialog):
    """Build local training datasets and exchange validated ZIP packages."""

    def __init__(self, parent, output_dir: str, session_prefix: str, project: str = "", research_metadata=None, on_dataset_created=None):
        super().__init__(parent)
        self.setWindowTitle("Atelier de datasets — Vision Lab")
        self.resize(760, 590)
        self.setMinimumSize(680, 520)
        self.output_dir = str(output_dir)
        self.session_prefix = str(session_prefix or "session")
        self.project = str(project or "")
        self.research_metadata = dict(research_metadata or {})
        self.on_dataset_created = on_dataset_created
        self.review_path = Path(self.output_dir) / "annotations" / "annotations.json"

        layout = QVBoxLayout(self)
        title = QLabel("Construire et partager des jeux de données")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        layout.addWidget(title)
        intro = QLabel(
            "Les datasets sont construits à partir des annotations humaines du lecteur et des images importées. "
            "Les éléments non vérifiés ou incertains sont exclus. Les partitions sont "
            "séparées par image source pour limiter les fuites entre entraînement, validation et test."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.source_label = QLabel()
        self.source_label.setWordWrap(True)
        self.source_label.setObjectName("muted")
        layout.addWidget(self.source_label)

        form = QFormLayout()
        self.dataset_name = QLineEdit(f"VisionLab_{self.session_prefix}")
        form.addRow("Nom du dataset", self.dataset_name)

        self.task_combo = QComboBox()
        self.task_combo.addItem("Classification d'images", "classification")
        self.task_combo.addItem("Détection d'objets (YOLO)", "detection")
        self.task_combo.addItem("Détection d'objets (COCO JSON)", "detection_coco")
        form.addRow("Type de dataset", self.task_combo)

        self.validation_ratio = QDoubleSpinBox()
        self.validation_ratio.setRange(0.0, 45.0)
        self.validation_ratio.setSingleStep(5.0)
        self.validation_ratio.setValue(15.0)
        self.validation_ratio.setSuffix(" %")
        self.validation_ratio.setToolTip("Proportion de validation (0 à 45 %).")
        form.addRow("Validation", self.validation_ratio)

        self.test_ratio = QDoubleSpinBox()
        self.test_ratio.setRange(0.0, 45.0)
        self.test_ratio.setSingleStep(5.0)
        self.test_ratio.setValue(15.0)
        self.test_ratio.setSuffix(" %")
        self.test_ratio.setToolTip("Proportion de test (0 à 45 %).")
        form.addRow("Test", self.test_ratio)

        self.license_combo = QComboBox()
        self.license_combo.addItems([
            "UNSPECIFIED",
            "CC BY 4.0",
            "CC BY-SA 4.0",
            "CC0 1.0",
            "Accord institutionnel",
        ])
        form.addRow("Licence / conditions de partage", self.license_combo)
        layout.addLayout(form)

        self.consent = QCheckBox(
            "Je confirme disposer des droits et autorisations nécessaires pour partager "
            "les images, les annotations et les métadonnées de ce dataset."
        )
        layout.addWidget(self.consent)

        warning = QLabel(
            "Le paquet ZIP contient les images sources ou leurs recadrages, les annotations "
            "humaines, les prédictions originales, les métadonnées et les sommes de contrôle. "
            "Vérifiez les droits, la confidentialité et la licence avant de le transmettre."
        )
        warning.setWordWrap(True)
        warning.setStyleSheet("color:#C58A2A;")
        layout.addWidget(warning)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status, 1)

        actions = QHBoxLayout()
        self.quality_button = QPushButton("Vérifier la qualité")
        self.quality_button.clicked.connect(self._inspect_quality)
        actions.addWidget(self.quality_button)

        self.build_button = QPushButton("Construire et exporter le dataset")
        self.build_button.setObjectName("primary")
        self.build_button.clicked.connect(self._build_dataset)
        actions.addWidget(self.build_button)

        self.import_button = QPushButton("Importer un paquet reçu")
        self.import_button.clicked.connect(self._import_package)
        actions.addWidget(self.import_button)
        actions.addStretch()

        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.accept)
        actions.addWidget(close_button)
        layout.addLayout(actions)
        self._refresh_source_status()

    def _refresh_source_status(self):
        if not self.review_path.is_file():
            self.source_label.setText(
                f"Aucune annotation disponible : {self.review_path}. "
                "Importez une image ou annotez une frame depuis le lecteur vidéo."
            )
            self.build_button.setEnabled(False)
            self.quality_button.setEnabled(False)
            return
        try:
            data = json.loads(self.review_path.read_text(encoding="utf-8"))
            count = len(data) if isinstance(data, dict) else len(data) if isinstance(data, list) else 0
            self.source_label.setText(
                f"Source : {self.review_path}\n{count} annotation(s) enregistrée(s) "
                "(les annotations incertaines seront exclues)."
            )
            self.build_button.setEnabled(count > 0)
            self.quality_button.setEnabled(count > 0)
        except (OSError, json.JSONDecodeError):
            self.source_label.setText("Le fichier d'annotations est illisible.")
            self.build_button.setEnabled(False)
            self.quality_button.setEnabled(False)

    def _inspect_quality(self):
        """Affiche un audit des images et annotations avant export du dataset."""
        try:
            review_data = json.loads(self.review_path.read_text(encoding="utf-8"))
            result = inspect_annotation_dataset(review_data)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.critical(self, "Contrôle qualité impossible", str(exc))
            return
        summary = result["summary"]
        lines = [
            f"Annotations enregistrées : {summary['total_annotations']}",
            f"Annotations exploitables : {summary['eligible_annotations']}",
            f"Annotations exclues : {summary['excluded_annotations']}",
            f"Images sources : {summary['source_images']}",
            f"Classes : {summary['classes']}",
            f"Images manquantes/illisibles : {summary['missing_images']}",
            f"Boîtes invalides : {summary['invalid_boxes']}",
            f"Recadrages manquants : {summary['missing_crops']}",
            f"Images dupliquées : {summary['duplicate_images']}",
            f"Annotations dupliquées : {summary['duplicate_annotations']}",
            f"Problèmes détectés : {summary['issue_count']}",
        ]
        if result["issues"]:
            lines.extend(["", "Détails (15 premiers) :"])
            lines.extend(
                f"[{item['severity'].upper()}] {item['annotation_id']}: {item['message']}"
                for item in result["issues"][:15]
            )
        self.status.setText("\n".join(lines))
        if result["is_valid"]:
            QMessageBox.information(self, "Contrôle qualité terminé", "Aucune erreur bloquante détectée. Consultez le détail dans l'atelier.")
        else:
            QMessageBox.warning(self, "Qualité à corriger", "Des erreurs bloquantes ont été détectées. Corrigez les images ou boîtes indiquées avant l'export.")

    def _build_dataset(self):
        if not self.consent.isChecked():
            QMessageBox.warning(
                self, "Autorisation requise",
                "Confirmez que vous êtes autorisé à partager les images et les annotations.",
            )
            return
        if self.validation_ratio.value() + self.test_ratio.value() >= 100.0:
            QMessageBox.warning(
                self, "Partitions invalides",
                "La somme des proportions validation et test doit rester inférieure à 100 %.",
            )
            return
        try:
            review_data = json.loads(self.review_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.critical(self, "Annotations indisponibles", str(exc))
            return

        task = self.task_combo.currentData()
        extension = {
            "classification": "classification",
            "detection": "detection_yolo",
            "detection_coco": "detection_coco",
        }.get(task, "dataset")
        dataset_directory = Path(self.output_dir) / "datasets"
        try:
            dataset_directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, "Dossier indisponible", str(exc))
            return
        default_path = str(
            dataset_directory /
            f"{self.dataset_name.text().strip() or 'visionlab'}_{extension}_{datetime.now():%Y%m%d_%H%M}.zip"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le paquet de dataset", default_path, "Archive ZIP (*.zip)"
        )
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"

        try:
            manifest = build_dataset_archive(
                review_data=review_data,
                archive_path=path,
                dataset_name=self.dataset_name.text().strip() or "Vision Lab dataset",
                task=task,
                validation_ratio=self.validation_ratio.value() / 100.0,
                test_ratio=self.test_ratio.value() / 100.0,
                seed=42,
                license_name=self.license_combo.currentText(),
                project=self.project,
                research_metadata=self.research_metadata,
            )
            if callable(self.on_dataset_created):
                self.on_dataset_created(path, manifest)
            self.status.setText(
                f"Dataset créé : {path}\n"
                f"Tâche : {manifest['task']} · Classes : {len(manifest['classes'])} · "
                f"Images : {sum(manifest['image_counts'].values())} · "
                f"Annotations : {sum(manifest['annotation_counts'].values())} · "
                f"Éléments exclus : {manifest['excluded_records']}."
            )
            QMessageBox.information(
                self, "Dataset prêt",
                "Le dataset source a été créé localement. Vous allez maintenant choisir "
                "précisément les fichiers à préparer pour un partage public ou confidentiel.",
            )
            sharing = DatasetShareDialog(self, path)
            sharing.exec()
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Échec de construction", str(exc))

    def _import_package(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir un paquet de dataset", "", "Paquet Vision Lab (*.zip)"
        )
        if not path:
            return
        try:
            manifest = inspect_dataset_archive(path)
        except (OSError, ValueError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
            QMessageBox.critical(self, "Paquet invalide", str(exc))
            return

        summary = (
            f"Nom : {manifest.get('dataset_name', '—')}\n"
            f"Tâche : {manifest.get('task', '—')}\n"
            f"Classes : {', '.join(manifest.get('classes', []))}\n"
            f"Licence : {manifest.get('license', 'UNSPECIFIED')}\n"
            f"Images : {sum((manifest.get('image_counts') or {}).values())}\n"
            f"Annotations : {sum((manifest.get('annotation_counts') or {}).values())}\n\n"
            "Les sommes de contrôle sont valides. Importer ce paquet dans votre bibliothèque locale ?"
        )
        if QMessageBox.question(
            self, "Vérifier le paquet partagé", summary,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        base = Path(self.output_dir) / "shared_datasets"
        name = "".join(
            char if char.isalnum() or char in "-_" else "_"
            for char in str(manifest.get("dataset_name", "dataset"))
        ).strip("_") or "dataset"
        destination = base / f"{name}_{datetime.now():%Y%m%d_%H%M%S}"
        try:
            imported = extract_dataset_archive(path, str(destination))
            self.status.setText(
                f"Dataset importé et vérifié : {destination}\n"
                f"Licence déclarée : {imported.get('license', 'UNSPECIFIED')}. "
                "Vérifiez les droits d'utilisation avant tout entraînement ou redistribution."
            )
            QMessageBox.information(
                self, "Import terminé",
                f"Le dataset est disponible dans :\n{destination}",
            )
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            QMessageBox.critical(self, "Échec de l'import", str(exc))
