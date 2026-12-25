"""Carnet d'expériences : consultation, comparaison et export des sessions."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QPlainTextEdit, QFileDialog, QAbstractItemView,
)


def _number(value, default=0.0):
    try:
        result = float(value)
        return result if result == result else default
    except (TypeError, ValueError):
        return default


def _session_stats(session):
    return session.get("stats", {}) or {}


class HistoryDialog(QDialog):
    """Carnet scientifique basé sur les sessions réellement enregistrées."""

    def __init__(self, parent, history_data, on_delete):
        super().__init__(parent)
        from fishid.utils import add_logo_to_dialog

        add_logo_to_dialog(self)
        self.setWindowTitle("Carnet d'expériences — Vision Lab")
        self.setMinimumSize(1050, 700)
        self._on_delete_callback = on_delete
        self._sessions = {
            str(item.get("session_id", "")): item
            for item in list(history_data or [])
            if item.get("session_id")
        }

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(11)

        heading = QLabel("Carnet d'expériences")
        heading.setObjectName("section")
        layout.addWidget(heading)

        description = QLabel(
            "Retrouvez les campagnes d'analyse, examinez leurs indicateurs, "
            "comparez deux sessions et exportez les données pour vos travaux."
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        layout.addWidget(description)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText(
            "Rechercher une date, une source, un mode, une espèce ou une classe…"
        )
        self.search_edit.textChanged.connect(self._filter_items)
        filters.addWidget(self.search_edit, 1)

        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        filters.addWidget(self.count_label)
        layout.addLayout(filters)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            ["Date", "Source / campagne", "Domaine", "Pistes / classes",
             "Richesse", "Shannon", "Simpson", "Durée"]
        )
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setSortingEnabled(False)
        self.tree.header().setStretchLastSection(True)
        for column, width in enumerate((150, 220, 100, 105, 75, 75, 75, 90)):
            self.tree.setColumnWidth(column, width)

        for session_id, session in self._sessions.items():
            stats = _session_stats(session)
            mode = str(session.get("mode", "fish")).lower()
            mode_label = "Déchets" if mode == "waste" else "Milieu marin" if mode == "fish" else mode
            item = QTreeWidgetItem([
                str(session.get("date", ""))[:19].replace("T", " "),
                str(session.get("video_name", "")),
                mode_label,
                str(stats.get("total_detections", stats.get("total", 0))),
                str(stats.get("species_count", stats.get("species", 0))),
                f"{_number(stats.get('shannon')):.3f}",
                f"{_number(stats.get('simpson')):.3f}",
                str(stats.get("duration", "")),
            ])
            item.setToolTip(0, session_id)
            item.setData(0, Qt.UserRole, mode)
            self.tree.addTopLevelItem(item)

        self.tree.setSortingEnabled(True)
        self.tree.currentItemChanged.connect(lambda *_args: self._show_details())
        self.tree.itemSelectionChanged.connect(self._sync_actions)
        layout.addWidget(self.tree, 3)

        detail_title = QLabel("Fiche de l'expérience")
        detail_title.setObjectName("section")
        layout.addWidget(detail_title)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(170)
        self.details.setPlaceholderText("Sélectionnez une session pour afficher ses détails.")
        layout.addWidget(self.details)

        note = QLabel(
            "Précaution méthodologique : les pistes sont des unités de suivi vidéo, "
            "pas des individus biologiquement confirmés. Les indices de diversité "
            "doivent être interprétés avec le protocole d'échantillonnage."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        footer = QHBoxLayout()
        self.compare_button = QPushButton("Comparer 2 sessions")
        self.compare_button.clicked.connect(self._compare_sessions)
        footer.addWidget(self.compare_button)

        self.csv_button = QPushButton("Exporter CSV")
        self.csv_button.clicked.connect(self._export_csv)
        footer.addWidget(self.csv_button)

        self.json_button = QPushButton("Exporter JSON")
        self.json_button.clicked.connect(self._export_json)
        footer.addWidget(self.json_button)

        self.delete_button = QPushButton("Supprimer")
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self._on_delete)
        footer.addWidget(self.delete_button)
        footer.addStretch()

        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        layout.addLayout(footer)

        self._filter_items()
        self._sync_actions()

    def _selected_sessions(self):
        sessions = []
        for item in self.tree.selectedItems():
            session = self._sessions.get(item.toolTip(0).strip())
            if session is not None:
                sessions.append(session)
        return sessions

    def _filter_items(self, query: str = "") -> None:
        needle = (query or "").strip().casefold()
        visible = 0
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            session = self._sessions.get(item.toolTip(0), {})
            searchable = " ".join(
                [item.text(column) for column in range(self.tree.columnCount())]
                + [json.dumps(session.get("stats", {}), ensure_ascii=False)]
            )
            matches = not needle or needle in searchable.casefold()
            item.setHidden(not matches)
            visible += int(matches)

        total = self.tree.topLevelItemCount()
        self.count_label.setText(
            f"{visible} / {total} expérience(s)" if needle
            else f"{total} expérience(s)"
        )
        if total and visible == 0:
            self.details.setPlainText("Aucun résultat. Modifiez votre recherche.")
        elif total == 0:
            self.details.setPlainText("Aucune expérience enregistrée pour le moment.")
        self._sync_actions()

    def _show_details(self):
        item = self.tree.currentItem()
        if item is None:
            self.details.clear()
            self._sync_actions()
            return
        session = self._sessions.get(item.toolTip(0), {})
        stats = _session_stats(session)
        metadata = session.get("research_metadata", {}) or {}
        lines = [
            f"Identifiant : {session.get('session_id', '—')}",
            f"Date : {session.get('date', '—')}",
            f"Source : {session.get('video_name', '—')}",
            f"Mode : {session.get('mode', '—')}",
            f"Durée : {stats.get('duration', '—')}",
            f"Observations enregistrées : {stats.get('total_detections', stats.get('total', 0))}",
            f"Richesse / classes : {stats.get('species_count', stats.get('species', 0))}",
            f"Shannon : {_number(stats.get('shannon')):.4f}",
            f"Simpson : {_number(stats.get('simpson')):.4f}",
            f"Pielou : {_number(stats.get('pielou')):.4f}",
            f"Anomalies : {stats.get('anomalies', 0)}",
        ]
        if metadata:
            lines.extend(["", "Métadonnées scientifiques :"])
            lines.extend(f"  {key} : {value}" for key, value in metadata.items() if value)
        species = stats.get("species_list", []) or []
        if species:
            lines.extend(["", "Répartition par espèce / classe :"])
            for row in species:
                lines.append(
                    f"  {row.get('name', 'Non renseigné')} : "
                    f"{row.get('count', 0)} · confiance "
                    f"{_number(row.get('confidence')):.1%} · "
                    f"part {_number(row.get('abundance')):.1f}%"
                )
        self.details.setPlainText("\n".join(lines))
        self._sync_actions()

    def _sync_actions(self) -> None:
        selected = self._selected_sessions()
        self.compare_button.setEnabled(len(selected) == 2)
        self.delete_button.setEnabled(len(selected) == 1)
        has_data = bool(self._sessions)
        self.csv_button.setEnabled(has_data)
        self.json_button.setEnabled(has_data)

    def _compare_sessions(self) -> None:
        selected = self._selected_sessions()
        if len(selected) != 2:
            return
        first, second = selected
        a, b = _session_stats(first), _session_stats(second)
        def value(stats, key, fallback):
            return _number(stats.get(key, stats.get(fallback, 0)))
        fields = [
            ("Observations / pistes", "total_detections", "total"),
            ("Richesse / classes", "species_count", "species"),
            ("Shannon", "shannon", "shannon"),
            ("Simpson", "simpson", "simpson"),
            ("Pielou", "pielou", "pielou"),
        ]
        lines = [
            "COMPARAISON DE DEUX EXPÉRIENCES",
            f"A — {first.get('date', '')} | {first.get('video_name', '')}",
            f"B — {second.get('date', '')} | {second.get('video_name', '')}",
            "",
            f"{'Indicateur':<27} {'A':>12} {'B':>12} {'B − A':>12}",
            "-" * 65,
        ]
        for label, key, fallback in fields:
            av, bv = value(a, key, fallback), value(b, key, fallback)
            lines.append(f"{label:<27} {av:>12.3f} {bv:>12.3f} {bv-av:>+12.3f}")
        lines.extend([
            "",
            "À interpréter avec prudence : une différence d'indice ne démontre pas "
            "à elle seule une évolution écologique. Vérifiez la comparabilité des "
            "sites, durées, saisons, protocoles et efforts d'échantillonnage.",
        ])
        QMessageBox.information(self, "Comparaison des expériences", "\n".join(lines))

    def _export_json(self) -> None:
        if not self._sessions:
            return
        default = f"visionlab_experiences_{datetime.now():%Y%m%d_%H%M}.json"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter le carnet d'expériences", default, "JSON (*.json)"
        )
        if not path:
            return
        try:
            Path(path).write_text(
                json.dumps(list(self._sessions.values()), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            QMessageBox.information(self, "Export terminé", f"Fichier enregistré :\n{path}")
        except OSError as exc:
            QMessageBox.critical(self, "Erreur d'export", str(exc))

    def _export_csv(self) -> None:
        if not self._sessions:
            return
        default = f"visionlab_experiences_{datetime.now():%Y%m%d_%H%M}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter le carnet d'expériences", default, "CSV (*.csv)"
        )
        if not path:
            return
        fields = [
            "session_id", "date", "video_name", "mode", "total_detections",
            "species_count", "anomalies", "duration", "shannon", "simpson",
            "pielou", "institution", "project", "dataset", "protocol",
        ]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
                writer.writeheader()
                for session in self._sessions.values():
                    stats = _session_stats(session)
                    metadata = session.get("research_metadata", {}) or {}
                    row = {
                        "session_id": session.get("session_id", ""),
                        "date": session.get("date", ""),
                        "video_name": session.get("video_name", ""),
                        "mode": session.get("mode", ""),
                        **{key: stats.get(key, "") for key in fields[4:11]},
                        **{key: metadata.get(key, "") for key in fields[11:]},
                    }
                    writer.writerow(row)
            QMessageBox.information(self, "Export terminé", f"Fichier enregistré :\n{path}")
        except OSError as exc:
            QMessageBox.critical(self, "Erreur d'export", str(exc))

    def _on_delete(self) -> None:
        selected = self._selected_sessions()
        if len(selected) != 1:
            return
        session = selected[0]
        session_id = str(session.get("session_id", "")).strip()
        item = self.tree.currentItem()
        if not session_id or item is None:
            QMessageBox.warning(
                self, "Suppression impossible",
                "Cette entrée ne possède pas d'identifiant de session valide.",
            )
            return

        answer = QMessageBox.question(
            self,
            "Confirmer la suppression",
            "Supprimer définitivement cette expérience de l'historique ?\n\n"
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

        self._sessions.pop(session_id, None)
        index = self.tree.indexOfTopLevelItem(item)
        if index >= 0:
            self.tree.takeTopLevelItem(index)
        self._filter_items(self.search_edit.text())
        self._show_details()
