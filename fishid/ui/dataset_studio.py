"""Dataset workspace for exporting human-validated classification and detection data."""
from __future__ import annotations

import json
import os
import zipfile
from datetime import datetime
from pathlib import Path

import cv2
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QVBoxLayout,
)

from fishid.ui.dataset_share_dialog import DatasetShareDialog

from fishid.core.dataset_builder import (
    build_dataset_archive,
    extract_dataset_archive,
    inspect_dataset_archive,
)
from fishid.core.dataset_quality import inspect_annotation_dataset
from fishid.core.active_learning import export_review_queue, rank_uncertain_samples


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


class ActiveLearningWorker(QThread):
    progress = Signal(int, int)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, image_dir, predictor, parent=None):
        super().__init__(parent)
        self.image_dir = Path(image_dir).expanduser().resolve()
        self.predictor = predictor
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            paths = sorted(
                path for path in self.image_dir.rglob("*")
                if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
            )
            if not paths:
                raise ValueError("Aucune image prise en charge dans le dossier sélectionné.")
            predictions, errors = [], []
            for index, path in enumerate(paths, start=1):
                if self._cancel_requested:
                    raise InterruptedError("Analyse Active Learning annulée.")
                image = cv2.imread(str(path), cv2.IMREAD_COLOR)
                if image is None or image.size == 0:
                    errors.append({"image": str(path), "error": "Image illisible"})
                    self.progress.emit(index, len(paths))
                    continue
                try:
                    result = self.predictor(image)
                    if isinstance(result, dict):
                        get_value = result.get
                    else:
                        get_value = lambda key, default=None: getattr(result, key, default)
                    # Les prédicteurs Vision Lab et les prédicteurs externes
                    # n'utilisent pas toujours le même nom de champ.
                    predicted_value = (
                        get_value("class_name")
                        or get_value("predicted_class")
                        or get_value("y_pred")
                        or get_value("label")
                    )
                    predicted = str(predicted_value or "__abstain__")
                    row = {
                        "sample_id": path.relative_to(self.image_dir).as_posix(),
                        "image": str(path),
                        "predicted_class": predicted,
                        "confidence": get_value("confidence"),
                    }
                    probabilities = get_value("probabilities")
                    embedding = get_value("embedding")
                    if probabilities is not None:
                        row["probabilities"] = probabilities
                    if embedding is not None:
                        row["embedding"] = embedding
                    predictions.append(row)
                except Exception as exc:
                    errors.append({"image": str(path), "error": str(exc)})
                self.progress.emit(index, len(paths))
            if not predictions:
                raise RuntimeError("Aucune image n'a pu être évaluée par le modèle chargé.")
            self.completed.emit({
                "samples": predictions, "total_images": len(paths),
                "skipped_images": errors, "source_dir": str(self.image_dir),
            })
        except Exception as exc:
            self.failed.emit(str(exc))


class DatasetStudioDialog(QDialog):
    """Build local training datasets and exchange validated ZIP packages."""

    def __init__(self, parent, output_dir: str, session_prefix: str, project: str = "", research_metadata=None, on_dataset_created=None, get_predictor=None, on_review_image_requested=None):
        super().__init__(parent)
        self.setWindowTitle("Atelier de datasets — Vision Lab")
        self.resize(760, 590)
        self.setMinimumSize(680, 520)
        self.output_dir = str(output_dir)
        self.session_prefix = str(session_prefix or "session")
        self.project = str(project or "")
        self.research_metadata = dict(research_metadata or {})
        self.on_dataset_created = on_dataset_created
        self.get_predictor = get_predictor
        self.on_review_image_requested = on_review_image_requested
        self._active_learning_worker = None
        self._active_learning_samples = []
        self._active_learning_ranked = []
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
        self.active_learning_progress = QProgressBar()
        self.active_learning_progress.setRange(0, 100)
        self.active_learning_progress.hide()
        layout.addWidget(self.active_learning_progress)
        self.review_table = QTableWidget(0, 5)
        self.review_table.setHorizontalHeaderLabels([
            "Rang", "Image", "Classe prédite", "Confiance", "Incertitude",
        ])
        self.review_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.review_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.review_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.review_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.review_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.review_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.review_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.review_table.verticalHeader().hide()
        self.review_table.setMaximumHeight(190)
        self.review_table.itemSelectionChanged.connect(self._update_review_actions)
        self.review_table.cellDoubleClicked.connect(lambda *_: self._open_selected_review_image())
        self.review_table.hide()
        layout.addWidget(self.review_table)

        actions = QHBoxLayout()
        self.quality_button = QPushButton("Vérifier la qualité")
        self.quality_button.clicked.connect(self._inspect_quality)
        actions.addWidget(self.quality_button)

        self.active_learning_button = QPushButton("Analyser des images non annotées")
        self.active_learning_button.setToolTip(
            "Évalue un dossier d'images avec le classifieur chargé et prépare une file des exemples les plus incertains."
        )
        self.active_learning_button.setEnabled(callable(self.get_predictor))
        self.active_learning_button.clicked.connect(self._run_active_learning)
        actions.addWidget(self.active_learning_button)

        self.export_review_button = QPushButton("Exporter la file de revue")
        self.export_review_button.setEnabled(False)
        self.export_review_button.clicked.connect(self._export_active_learning_queue)
        actions.addWidget(self.export_review_button)
        self.open_review_image_button = QPushButton("Annoter l'image sélectionnée")
        self.open_review_image_button.setEnabled(False)
        self.open_review_image_button.clicked.connect(self._open_selected_review_image)
        actions.addWidget(self.open_review_image_button)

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


    def _run_active_learning(self):
        """Évalue un dossier non annoté et prépare les candidats à revoir."""
        if not callable(self.get_predictor):
            QMessageBox.warning(self, "Active Learning indisponible", "Aucun classifieur chargé.")
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Choisir un dossier d'images non annotées", "",
        )
        if not folder:
            return
        try:
            predictor = self.get_predictor("classification")
        except Exception as exc:
            QMessageBox.warning(self, "Modèle indisponible", str(exc))
            return
        self._active_learning_samples = []
        self._active_learning_ranked = []
        self.review_table.setRowCount(0)
        self.review_table.hide()
        self.export_review_button.setEnabled(False)
        self.open_review_image_button.setEnabled(False)
        self.active_learning_button.setEnabled(False)
        self.build_button.setEnabled(False)
        self.active_learning_progress.setRange(0, 0)
        self.active_learning_progress.show()
        self.status.setText("Évaluation des images avec le modèle chargé…")
        self._active_learning_worker = ActiveLearningWorker(folder, predictor, self)
        self._active_learning_worker.progress.connect(self._on_active_learning_progress)
        self._active_learning_worker.completed.connect(self._on_active_learning_completed)
        self._active_learning_worker.failed.connect(self._on_active_learning_failed)
        self._active_learning_worker.finished.connect(self._on_active_learning_finished)
        self._active_learning_worker.start()

    def _on_active_learning_progress(self, current, total):
        self.active_learning_progress.setRange(0, max(1, int(total)))
        self.active_learning_progress.setValue(int(current))

    def _on_active_learning_completed(self, result):
        self._active_learning_samples = list(result.get("samples") or [])
        self._active_learning_source_dir = str(result.get("source_dir") or "")
        ranked = rank_uncertain_samples(
            self._active_learning_samples,
            strategy="least_confidence",
            diversity_weight=0.25,
        )
        self._active_learning_ranked = ranked["selected"]
        visible = self._active_learning_ranked[:200]
        self.review_table.setRowCount(len(visible))
        for row, item in enumerate(visible):
            values = (
                str(item["rank"]), item.get("sample_id", ""),
                item.get("predicted_class", ""),
                f"{item.get('confidence', 0.0):.1%}",
                f"{item.get('uncertainty_score', 0.0):.1%}",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column == 1:
                    cell.setToolTip(str(item.get("image", "")))
                self.review_table.setItem(row, column, cell)
        self.review_table.setVisible(bool(visible))
        self.export_review_button.setEnabled(bool(self._active_learning_ranked))
        self._update_review_actions()
        self.status.setText(
            f"Analyse terminée : {len(self._active_learning_samples)} image(s) évaluée(s), "
            f"{len(result.get('skipped_images') or [])} ignorée(s). "
            f"{len(self._active_learning_ranked)} candidat(s) classé(s). "
            "Double-cliquez sur une ligne ou sélectionnez-la pour l'annoter dans le lecteur."
        )

    def _on_active_learning_failed(self, message):
        self.status.setText(f"Active Learning non terminé : {message}")
        QMessageBox.warning(self, "Analyse Active Learning impossible", message)

    def _on_active_learning_finished(self):
        self.active_learning_progress.hide()
        self.active_learning_button.setEnabled(callable(self.get_predictor))
        self._refresh_source_status()
        self._active_learning_worker = None


    def _update_review_actions(self):
        row = self.review_table.currentRow()
        self.open_review_image_button.setEnabled(
            callable(self.on_review_image_requested)
            and 0 <= row < min(200, len(self._active_learning_ranked))
        )

    def _open_selected_review_image(self):
        row = self.review_table.currentRow()
        if not callable(self.on_review_image_requested) or not (0 <= row < min(200, len(self._active_learning_ranked))):
            return
        image_path = str(self._active_learning_ranked[row].get("image") or "")
        if not image_path or not Path(image_path).is_file():
            QMessageBox.warning(self, "Image indisponible", "Le fichier image sélectionné n'existe plus.")
            return
        self.accept()
        self.on_review_image_requested(image_path)

    def _export_active_learning_queue(self):
        if not self._active_learning_samples:
            QMessageBox.information(self, "File de revue", "Aucun échantillon incertain disponible.")
            return
        ranked_samples = self._active_learning_ranked
        if not ranked_samples:
            QMessageBox.information(
                self, "File de revue",
                "Le modèle n'a fourni aucune confiance exploitable pour classer les images.",
            )
            return
        default_count = min(50, len(ranked_samples))
        count, accepted = QInputDialog.getInt(
            self, "Taille de la file de revue",
            f"{len(ranked_samples)} candidat(s) classé(s). Combien d'images souhaitez-vous revoir ?",
            default_count, 1, len(ranked_samples), 1,
        )
        if not accepted:
            return
        selected = ranked_samples[:count]
        default_path = str(
            Path(self.output_dir) / "datasets" /
            f"active_learning_review_{datetime.now():%Y%m%d_%H%M%S}.csv"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer la file de revue", default_path, "Fichier CSV (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            saved = export_review_queue(path, selected)
        except OSError as exc:
            QMessageBox.critical(self, "Export impossible", str(exc))
            return
        QMessageBox.information(
            self, "File de revue créée",
            f"{len(selected)} image(s) prioritaire(s) exportée(s) :\n{saved}\n\n"
            "Le CSV contient le chemin de chaque image, la classe prédite, la confiance "
            "et le score d'incertitude. Les corrections humaines restent à effectuer dans le lecteur.",
        )

    def closeEvent(self, event):
        worker = self._active_learning_worker
        if worker is not None and worker.isRunning():
            worker.cancel()
            if not worker.wait(3000):
                QMessageBox.warning(
                    self, "Analyse en cours",
                    "Attendez la fin de l'image en cours avant de fermer l'atelier.",
                )
                event.ignore()
                return
        super().closeEvent(event)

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
        destination = base / f"{name}_{datetime.now():%Y%m%d_%H%M%S_%f}"
        try:
            imported = extract_dataset_archive(path, str(destination))
            if callable(self.on_dataset_created):
                self.on_dataset_created(str(destination), imported)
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
