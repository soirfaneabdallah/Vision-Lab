"""Interface de suivi et de comparaison des expériences de modèles."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from fishid.core.model_benchmark import evaluate_visionlab_dataset




class BenchmarkWorker(QThread):
    progress = Signal(int, int)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, dataset_dir, predictor, parent=None):
        super().__init__(parent)
        self.dataset_dir = str(dataset_dir)
        self.predictor = predictor
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel_event.set()

    def run(self):
        try:
            result = evaluate_visionlab_dataset(
                self.dataset_dir, self.predictor,
                progress_callback=lambda current, total: self.progress.emit(current, total),
                cancel_check=self._cancel_event.is_set,
            )
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))

class ExperimentDialog(QDialog):
    def __init__(self, parent, store, get_analysis, get_context, get_predictor=None):
        super().__init__(parent)
        self.store = store
        self.get_analysis = get_analysis
        self.get_context = get_context
        self.get_predictor = get_predictor
        self._worker = None
        self._benchmark_analysis = None
        self._benchmark_context = None
        self.setWindowTitle("Model Lab — Expériences reproductibles")
        self.resize(980, 580)
        self.setMinimumSize(760, 440)
        layout = QVBoxLayout(self)
        title = QLabel("Laboratoire de modèles")
        title.setObjectName("section")
        layout.addWidget(title)
        note = QLabel(
            "Enregistrez les évaluations humaines validées avec le modèle, le dataset, "
            "les paramètres et l'environnement logiciel. Une comparaison n'est "
            "considérée équitable que si le même dataset est déclaré."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Expérience", "Date", "Modèle", "Dataset", "Échantillons", "F1 macro", "mAP50",
        ])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.MultiSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table, 1)
        self.benchmark_status = QLabel("Le benchmark utilise la partition test d'un dataset Vision Lab : classification ou détection COCO.")
        self.benchmark_status.setWordWrap(True)
        layout.addWidget(self.benchmark_status)
        self.benchmark_progress = QProgressBar()
        self.benchmark_progress.setRange(0, 100)
        self.benchmark_progress.setValue(0)
        self.benchmark_progress.hide()
        layout.addWidget(self.benchmark_progress)

        actions = QHBoxLayout()
        self.benchmark_button = QPushButton("Lancer un benchmark test")
        self.benchmark_button.clicked.connect(self._run_benchmark)
        self.benchmark_button.setEnabled(callable(self.get_predictor))
        actions.addWidget(self.benchmark_button)
        self.record_button = QPushButton("Enregistrer l'évaluation courante")
        self.record_button.setObjectName("primary")
        self.record_button.clicked.connect(self._record)
        actions.addWidget(self.record_button)
        self.compare_button = QPushButton("Comparer deux expériences")
        self.compare_button.clicked.connect(self._compare)
        actions.addWidget(self.compare_button)
        actions.addStretch()
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self._refresh()

    def _refresh(self):
        experiments = self.store.list_experiments()
        self.table.setRowCount(len(experiments))
        for row, experiment in enumerate(experiments):
            dataset = experiment.get("dataset") or {}
            model = experiment.get("model") or {}
            metrics = experiment.get("metrics") or {}
            values = (
                experiment.get("name", ""),
                str(experiment.get("created_at", "")).replace("T", " ")[:19],
                model.get("name", model.get("detector", "—")),
                dataset.get("name", dataset.get("id", "—")),
                str(metrics.get("n_samples", 0)),
                f"{float(metrics.get('macro_f1_score', 0.0)):.3f}",
                f"{float(metrics['map50']):.3f}" if metrics.get("map50") is not None else "—",
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
            self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole, experiment.get("experiment_id"))

    def _run_benchmark(self):
        if not callable(self.get_predictor):
            QMessageBox.warning(self, "Benchmark indisponible", "Aucun prédicteur chargé pour le mode actuel.")
            return
        dataset_dir = QFileDialog.getExistingDirectory(
            self, "Choisir le dataset importé", str(self.store.root.parent / "shared_datasets")
        )
        if not dataset_dir:
            return
        # Efface le résultat précédent dès qu'un nouveau benchmark est demandé.
        # Même une erreur de manifeste ou de prédicteur ne doit pas laisser
        # l'ancien résultat présenté comme celui de la nouvelle tentative.
        self._benchmark_analysis = None
        self._benchmark_context = None
        try:
            manifest = json.loads((Path(dataset_dir) / "manifest.json").read_text(encoding="utf-8"))
            task = str(manifest.get("task") or "")
            predictor = self.get_predictor(task)
        except Exception as exc:
            self.benchmark_status.setText(f"Benchmark non démarré : {exc}")
            self.record_button.setEnabled(True)
            QMessageBox.warning(self, "Modèle indisponible", str(exc))
            return
        self.benchmark_button.setEnabled(False)
        self.record_button.setEnabled(False)
        self.benchmark_progress.setRange(0, 0)
        self.benchmark_progress.show()
        self.benchmark_status.setText("Benchmark en cours sur la partition test…")
        self._worker = BenchmarkWorker(dataset_dir, predictor, self)
        self._worker.progress.connect(self._on_benchmark_progress)
        self._worker.completed.connect(self._on_benchmark_completed)
        self._worker.failed.connect(self._on_benchmark_failed)
        self._worker.finished.connect(self._on_benchmark_finished)
        self._worker.start()

    def _on_benchmark_progress(self, current, total):
        self.benchmark_progress.setRange(0, max(1, int(total)))
        self.benchmark_progress.setValue(int(current))

    def _on_benchmark_completed(self, result):
        self._benchmark_analysis = result["analysis"]
        context = dict(self.get_context() or {})
        context["dataset"] = result["dataset"]
        source = dict(context.get("source") or {})
        source["benchmark_split"] = result["dataset"]["split"]
        source["benchmark_latency"] = result["latency"]
        source["benchmark_skipped_images"] = result["skipped_images"]
        source["benchmark_predictions"] = result["predictions"]
        context["source"] = source
        self._benchmark_context = context
        summary = result["analysis"].evaluation_summary
        latency = result["latency"]
        primary_metric = (
            f"mAP50 {summary['map50']:.1%}" if "map50" in summary
            else f"Accuracy {summary['accuracy']:.1%}"
        )
        self.benchmark_status.setText(
            f"Benchmark terminé · {result['dataset']['sample_count']} images test · "
            f"{primary_metric} · F1 macro {summary['macro_f1_score']:.1%} · "
            f"latence moyenne {latency['average_ms']:.1f} ms · "
            f"{len(result['skipped_images'])} image(s) ignorée(s)."
        )
        self.record_button.setEnabled(True)

    def _on_benchmark_failed(self, message):
        self.benchmark_status.setText(f"Benchmark non terminé : {message}")
        QMessageBox.warning(self, "Benchmark impossible", message)

    def _on_benchmark_finished(self):
        self.benchmark_button.setEnabled(callable(self.get_predictor))
        self.record_button.setEnabled(True)
        self.benchmark_progress.hide()
        self._worker = None

    def _record(self):
        analysis = self._benchmark_analysis or self.get_analysis()
        context = self._benchmark_context or self.get_context()
        name, accepted = QInputDialog.getText(self, "Nouvelle expérience", "Nom de l'expérience :")
        if not accepted:
            return
        try:
            record = self.store.record_evaluation(name, analysis, context)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Enregistrement impossible", str(exc))
            return
        self._refresh()
        primary_label = "mAP50" if "map50" in record["metrics"] else "Accuracy"
        primary_value = record["metrics"].get("map50", record["metrics"].get("accuracy", 0))
        QMessageBox.information(self, "Expérience enregistrée",
                                f"{record['name']}\nID : {record['experiment_id']}\n"
                                f"{primary_label} : {primary_value:.1%} · "
                                f"F1 macro : {record['metrics'].get('macro_f1_score', 0):.1%}")

    def _compare(self):
        selected = self.table.selectionModel().selectedRows()
        if len(selected) != 2:
            QMessageBox.information(self, "Comparaison", "Sélectionnez exactement deux expériences dans le tableau.")
            return
        ids = [self.table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole) for index in selected]
        try:
            result = self.store.compare(ids[0], ids[1])
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, "Comparaison impossible", str(exc))
            return
        first, second = result["first"], result["second"]
        lines = [f"{first['name']}  →  {second['name']}"]
        if result["warning"]:
            lines.extend(["", "ATTENTION : " + result["warning"]])
        lines.append("")
        for key, values in result["deltas"].items():
            if key == "n_samples":
                continue
            lines.append(f"{key} : {values['first']:.4f} → {values['second']:.4f} (Δ {values['delta']:+.4f})")
        QMessageBox.information(self, "Comparaison des expériences", "\n".join(lines))


    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            if not self._worker.wait(3000):
                QMessageBox.warning(self, "Benchmark en cours", "Attendez la fin de l'image en cours avant de fermer cette fenêtre.")
                event.ignore()
                return
        super().closeEvent(event)
