"""Dashboard scientifique FishID : synthèse, abondance et export des observations."""
from __future__ import annotations

import os
import csv
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont
import pandas as pd
from fishid.core.publication import build_publication_figure

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QFrame,
    QTableWidget, QTableWidgetItem, QPushButton, QFileDialog, QMessageBox,
    QHeaderView, QWidget
)


class _Kpi(QFrame):
    def __init__(self, title: str, accent: str, parent=None):
        super().__init__(parent)
        self.setObjectName("fishidKpi")
        self.setStyleSheet("QFrame#fishidKpi{background:#142238;border:1px solid #2B405B;border-radius:12px;}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.title = QLabel(title)
        self.title.setStyleSheet("color:#9FB2CB;font-size:11px;font-weight:600;")
        self.value = QLabel("—")
        self.value.setStyleSheet(f"color:{accent};font-size:25px;font-weight:750;")
        layout.addWidget(self.title)
        layout.addWidget(self.value)


class _AbundanceChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.setMinimumHeight(190)

    def set_values(self, values):
        self.values = list(values)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0F1B2D"))
        if not self.values:
            painter.setPen(QColor("#9FB2CB"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Aucune observation à visualiser")
            return
        left, right, top, bottom = 42, self.width()-18, 18, self.height()-34
        max_v = max(v for _, v in self.values) or 1
        painter.setPen(QPen(QColor("#2B405B"), 1))
        painter.drawLine(left, top, left, bottom)
        painter.drawLine(left, bottom, right, bottom)
        slot = max(1, (right-left)//len(self.values))
        bar_w = max(8, int(slot*.58))
        for i, (name, value) in enumerate(self.values):
            x = left + i*slot + (slot-bar_w)//2
            h = int((bottom-top-8)*value/max_v)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor("#4B9BE8")))
            painter.drawRoundedRect(x, bottom-h, bar_w, h, 4, 4)
            painter.setPen(QColor("#C8D7E9"))
            painter.setFont(QFont("Segoe UI", 8))
            label = name if len(name) <= 11 else name[:10] + "…"
            painter.drawText(x-slot//2+bar_w//2, bottom+5, slot, 22, Qt.AlignHCenter|Qt.AlignTop, label)


class AnalyticsDashboard(QDialog):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("Vision Lab | Tableau de bord scientifique")
        self.resize(1050, 720)
        self.setStyleSheet("""
            QDialog{background:#0B1525;color:#E5EDF8;}
            QLabel{color:#DCE6F4;}
            QPushButton{background:#1A3553;color:#EAF3FF;border:1px solid #355778;border-radius:7px;padding:8px 14px;font-weight:600;}
            QPushButton:hover{background:#244A70;}
            QTableWidget{background:#101E31;color:#E5EDF8;alternate-background-color:#14263D;border:1px solid #2B405B;gridline-color:#263B55;}
            QHeaderView::section{background:#172941;color:#BBD0E8;padding:8px;border:0;font-weight:700;}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Analyse des observations")
        title.setStyleSheet("font-size:22px;font-weight:750;color:#F4F8FD;")
        subtitle = QLabel("Synthèse quantitative de la session courante")
        subtitle.setStyleSheet("color:#8FA6C0;")
        title_box.addWidget(title); title_box.addWidget(subtitle)
        header.addLayout(title_box); header.addStretch()
        self.export_btn = QPushButton("Exporter les données CSV")
        self.export_btn.clicked.connect(self.export_csv)
        header.addWidget(self.export_btn)

        self.export_figure_btn = QPushButton("Figure publiable")
        self.export_figure_btn.setToolTip("Exporter l'abondance par classe en PDF, SVG ou PNG 600 DPI")
        self.export_figure_btn.clicked.connect(self.export_publication_figure)
        header.addWidget(self.export_figure_btn)
        root.addLayout(header)

        grid = QGridLayout(); grid.setSpacing(12)
        self.kpis = [
            _Kpi("OBSERVATIONS", "#62B4F5"),
            _Kpi("ESPÈCES / CLASSES", "#F5B95C"),
            _Kpi("CONFIANCE MOYENNE", "#5AD6A0"),
            _Kpi("DURÉE COUVERTE", "#C0A4FF"),
        ]
        for i, card in enumerate(self.kpis): grid.addWidget(card, 0, i)
        root.addLayout(grid)

        chart_title = QLabel("Abondance par classe / espèce")
        chart_title.setStyleSheet("font-size:14px;font-weight:700;color:#DCEBFA;margin-top:8px;")
        root.addWidget(chart_title)
        self.chart = _AbundanceChart()
        root.addWidget(self.chart)

        table_title = QLabel("Détail des classes / espèces")
        table_title.setStyleSheet("font-size:14px;font-weight:700;color:#DCEBFA;margin-top:6px;")
        root.addWidget(table_title)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Espèce / classe", "Effectif", "Confiance moyenne", "Part (%)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for col in (1,2,3): self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        root.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.meta = QLabel("Calcul basé sur les détections disponibles dans la session.")
        self.meta.setStyleSheet("color:#8299B3;font-size:10px;")
        close_btn = QPushButton("Fermer"); close_btn.clicked.connect(self.accept)
        footer.addWidget(self.meta); footer.addStretch(); footer.addWidget(close_btn)
        root.addLayout(footer)
        self._rows = []
        self.refresh()

    def showEvent(self, event):
        """Actualise le tableau chaque seconde tant qu'il est ouvert."""
        if not hasattr(self, "_timer"):
            self._timer = QTimer(self)
            self._timer.timeout.connect(self.refresh)
        self._timer.start(1000)
        super().showEvent(event)

    def refresh(self):
        df = getattr(self.manager, "df_detections", None)
        if df is None or df.empty:
            self.kpis[0].value.setText("0"); self.kpis[1].value.setText("0")
            self.kpis[2].value.setText("—"); self.kpis[3].value.setText("—")
            self.chart.set_values([]); self.table.setRowCount(0); self._rows=[]
            return
        seen = df
        df = (df.dropna(subset=["track_key"]).groupby("track_key")
              .agg(class_name=("class_name", lambda s: s.mode().iat[0]),
                   confidence=("confidence", "mean")).reset_index())
        if df.empty:
            return
        grouped = df.groupby("class_name").agg(count=("class_name","size"), confidence=("confidence","mean")).reset_index()
        grouped = grouped.sort_values("count", ascending=False)
        total = int(len(df)); species = int(grouped.shape[0])
        conf = float(df["confidence"].mean()) if "confidence" in df else 0.0
        duration = float(seen["timestamp_ms"].max()-seen["timestamp_ms"].min())/1000
        self.kpis[0].value.setText(f"{total:,}".replace(",", " "))
        self.kpis[1].value.setText(str(species))
        self.kpis[2].value.setText(f"{conf:.1%}")
        self.kpis[3].value.setText(f"{duration/60:.1f} min")
        self._rows=[]
        self.table.setRowCount(species)
        for row, item in grouped.iterrows():
            name=str(item["class_name"]); count=int(item["count"]); confidence=float(item["confidence"])
            share=100*count/total if total else 0
            values=[name,str(count),f"{confidence:.1%}",f"{share:.1f}"]
            self._rows.append({"species":name,"count":count,"mean_confidence":confidence,"abundance_percent":share})
            r=self.table.rowCount()-species+len(self._rows)-1
            for c, value in enumerate(values):
                cell=QTableWidgetItem(value)
                if c: cell.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r,c,cell)
        self.chart.set_values([(x["species"],x["count"]) for x in self._rows[:10]])
        self.meta.setText(f"{total} observations · {species} espèces/classes · actualisé le {datetime.now():%d/%m/%Y à %H:%M}")

    def export_csv(self):
        if not self._rows:
            QMessageBox.information(self, "Export CSV", "Aucune donnée à exporter.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exporter les observations", f"fishid_observations_{datetime.now():%Y%m%d_%H%M}.csv", "CSV (*.csv)")
        if not path: return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer=csv.DictWriter(stream, fieldnames=list(self._rows[0].keys()), delimiter=";")
                writer.writeheader(); writer.writerows(self._rows)
            QMessageBox.information(self, "Export terminé", f"Les données ont été exportées :\n{path}")
        except OSError as exc:
            QMessageBox.critical(self, "Erreur d'export", str(exc))

    def export_publication_figure(self):
        """Exporte l'abondance par classe avec une mise en page de publication."""
        if not self._rows:
            QMessageBox.information(self, "Figure publiable", "Aucune donnée à représenter.")
            return
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Exporter une figure scientifique",
            f"visionlab_abundance_{datetime.now():%Y%m%d_%H%M%S}.pdf",
            "PDF vectoriel (*.pdf);;SVG vectoriel (*.svg);;PNG haute résolution (*.png)",
        )
        if not path:
            return
        suffix = os.path.splitext(path)[1].lower()
        if not suffix:
            suffix = ".pdf" if "PDF" in selected_filter else ".svg" if "SVG" in selected_filter else ".png"
            path += suffix
        if suffix not in {".pdf", ".svg", ".png"}:
            QMessageBox.warning(self, "Format non pris en charge", "Choisissez PDF, SVG ou PNG.")
            return
        figure = None
        try:
            frame = pd.DataFrame([
                {"time_bin": 0, "class_name": row["species"], "count": row["count"]}
                for row in self._rows
            ])
            figure = build_publication_figure(
                frame,
                plot_type="class_bar",
                title="Abundance by class",
                interval_label="Observation session",
            )
            figure.savefig(
                path, dpi=600, bbox_inches="tight", facecolor="white",
                metadata={"Creator": "Vision Lab", "Title": "Abundance by class"},
            )
            QMessageBox.information(
                self, "Figure exportée",
                f"Figure scientifique enregistrée :\\n{path}\\nPDF/SVG vectoriel · PNG 600 DPI.",
            )
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))
        finally:
            if figure is not None:
                figure.clear()
