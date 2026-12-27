"""Interface de suivi et de comparaison des expériences de modèles."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)


class ExperimentDialog(QDialog):
    def __init__(self, parent, store, get_analysis, get_context):
        super().__init__(parent)
        self.store = store
        self.get_analysis = get_analysis
        self.get_context = get_context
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
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Expérience", "Date", "Modèle", "Dataset", "Échantillons", "F1 macro"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.MultiSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table, 1)
        actions = QHBoxLayout()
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
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
            self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole, experiment.get("experiment_id"))

    def _record(self):
        analysis = self.get_analysis()
        name, accepted = QInputDialog.getText(self, "Nouvelle expérience", "Nom de l'expérience :")
        if not accepted:
            return
        try:
            record = self.store.record_evaluation(name, analysis, self.get_context())
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Enregistrement impossible", str(exc))
            return
        self._refresh()
        QMessageBox.information(self, "Expérience enregistrée",
                                f"{record['name']}\nID : {record['experiment_id']}\n"
                                f"Accuracy : {record['metrics'].get('accuracy', 0):.1%} · "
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
