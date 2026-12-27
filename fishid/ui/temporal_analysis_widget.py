# fishid/ui/temporal_analysis_widget.py
"""Analyse temporelle compacte des observations détectées par Vision Lab.

Les visualisations proposées sont volontairement limitées aux deux vues qui
répondent à des questions temporelles utiles : évolution par classe et
contribution des classes au total. Les histogrammes, camemberts et boxplots
ont été retirés de cette vue car ils ne représentent pas directement le temps.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Dict, List

import matplotlib
matplotlib.use("QtAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qtagg import (
    FigureCanvasQTAgg as FigureCanvas,
    NavigationToolbar2QT as NavigationToolbar,
)
from matplotlib.figure import Figure
import numpy as np
import pandas as pd

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from fishid.core.analysis_manager import AnalysisDataManager
from fishid.core.publication import save_publication_figure


DARK_COLORS = {
    "background": "#0B1220",
    "surface": "#142238",
    "surface_alt": "#172940",
    "text": "#E7EEF8",
    "muted": "#91A4BD",
    "line": "#263A55",
    "grid": "#344B68",
    "accent": "#3987D5",
    "button": "#192C45",
}
LIGHT_COLORS = {
    "background": "#F3F6FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F5F8FB",
    "text": "#1C2B3D",
    "muted": "#66788E",
    "line": "#D9E2EC",
    "grid": "#D9E2EC",
    "accent": "#2468AD",
    "button": "#F7FAFD",
}
SERIES_PALETTE = [
    "#56B4E9", "#E69F00", "#009E73", "#D55E00",
    "#CC79A7", "#0072B2", "#8C8C8C", "#6F63C2",
]


class _MetricCard(QFrame):
    """Petite carte KPI cohérente avec le thème de l'application."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("temporalMetricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(3)
        self.caption = QLabel(title)
        self.caption.setObjectName("temporalMetricCaption")
        self.value = QLabel("—")
        self.value.setObjectName("temporalMetricValue")
        layout.addWidget(self.caption)
        layout.addWidget(self.value)


class TemporalAnalysisWidget(QWidget):
    """Tableau de bord temporel des détections et pistes observées."""

    data_changed = Signal()

    def __init__(self, analysis_manager: AnalysisDataManager, parent=None):
        super().__init__(parent)
        self._mgr = analysis_manager
        self._species_checks: Dict[str, QCheckBox] = {}
        self._interval_sec = 1
        self._plot_mode = "line"
        self._time_min = 0.0
        self._time_max = 0.0
        self._range_initialized = False
        self._data_time_max = None
        self._theme_name = self._find_theme()
        self._theme = DARK_COLORS if self._theme_name == "dark" else LIGHT_COLORS
        self.setWindowTitle("Analyse temporelle | Vision Lab")
        self.setMinimumSize(900, 620)
        self.resize(1180, 780)
        self._build_ui()
        self.set_theme(self._theme_name)
        self.refresh()

    def _find_theme(self) -> str:
        parent = self.parentWidget()
        while parent is not None:
            value = getattr(parent, "current_theme", None)
            if value in {"dark", "light"}:
                return value
            parent = parent.parentWidget()
        return "dark"

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        title = QLabel("Analyse temporelle")
        title.setObjectName("temporalTitle")
        subtitle = QLabel(
            "Évolution des objets observés au fil de la vidéo, par classe et par intervalle."
        )
        subtitle.setObjectName("temporalSubtitle")
        subtitle.setWordWrap(True)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading, 1)

        self.plot_type_combo = QComboBox()
        self.plot_type_combo.addItem("Évolution par classe", "line")
        self.plot_type_combo.addItem("Contribution au total", "area")
        self.plot_type_combo.setMinimumWidth(190)
        self.plot_type_combo.currentIndexChanged.connect(self._on_plot_type_changed)
        header.addWidget(QLabel("Visualisation"))
        header.addWidget(self.plot_type_combo)

        self.interval_combo = QComboBox()
        self.interval_combo.addItems(["1 s", "5 s", "10 s", "30 s", "1 min", "5 min"])
        self.interval_combo.setCurrentIndex(0)
        self.interval_combo.setMinimumWidth(95)
        self.interval_combo.currentIndexChanged.connect(self._on_interval_changed)
        header.addWidget(QLabel("Agrégation"))
        header.addWidget(self.interval_combo)

        self.btn_export = QPushButton("Exporter")
        self.btn_export.setObjectName("temporalSecondaryButton")
        export_menu = QMenu(self.btn_export)
        for label, callback in (
            ("Données filtrées (CSV)", self._export_csv),
            ("Graphique (PNG)", self._export_png),
            ("Graphique (SVG)", self._export_svg),
            ("Figure scientifique (PDF / SVG / PNG)", self._export_publication_figure),
        ):
            action = QAction(label, export_menu)
            action.triggered.connect(callback)
            export_menu.addAction(action)
        self.btn_export.setMenu(export_menu)
        header.addWidget(self.btn_export)
        root.addLayout(header)

        self.metrics = [
            _MetricCard("OBSERVATIONS"),
            _MetricCard("CLASSES ACTIVES"),
            _MetricCard("PIC D'OBSERVATIONS"),
            _MetricCard("INTERVALLE DU PIC"),
        ]
        metric_layout = QHBoxLayout()
        metric_layout.setSpacing(8)
        for card in self.metrics:
            metric_layout.addWidget(card, 1)
        root.addLayout(metric_layout)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        filter_panel = QFrame()
        filter_panel.setObjectName("temporalFilterPanel")
        filter_panel.setMinimumWidth(185)
        filter_panel.setMaximumWidth(250)
        filter_layout = QVBoxLayout(filter_panel)
        filter_layout.setContentsMargins(12, 12, 12, 12)
        filter_layout.setSpacing(8)

        filter_title = QLabel("Classes affichées")
        filter_title.setObjectName("temporalSectionTitle")
        filter_layout.addWidget(filter_title)
        filter_help = QLabel("Sélectionnez les classes à comparer.")
        filter_help.setObjectName("temporalMuted")
        filter_help.setWordWrap(True)
        filter_layout.addWidget(filter_help)

        self._species_scroll = QScrollArea()
        self._species_scroll.setWidgetResizable(True)
        self._species_scroll.setFrameShape(QFrame.NoFrame)
        self._species_container = QWidget()
        self._species_layout = QVBoxLayout(self._species_container)
        self._species_layout.setContentsMargins(2, 2, 2, 2)
        self._species_layout.setSpacing(7)
        self._species_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._species_scroll.setWidget(self._species_container)
        filter_layout.addWidget(self._species_scroll, 1)

        filter_actions = QHBoxLayout()
        self.btn_select_all = QPushButton("Tout")
        self.btn_select_none = QPushButton("Aucun")
        self.btn_select_all.setObjectName("temporalSmallButton")
        self.btn_select_none.setObjectName("temporalSmallButton")
        self.btn_select_all.clicked.connect(lambda: self._toggle_all(True))
        self.btn_select_none.clicked.connect(lambda: self._toggle_all(False))
        filter_actions.addWidget(self.btn_select_all)
        filter_actions.addWidget(self.btn_select_none)
        filter_layout.addLayout(filter_actions)
        splitter.addWidget(filter_panel)

        chart_panel = QFrame()
        chart_panel.setObjectName("temporalChartPanel")
        chart_layout = QVBoxLayout(chart_panel)
        chart_layout.setContentsMargins(8, 8, 8, 8)
        chart_layout.setSpacing(5)

        self.chart_heading = QLabel("Nombre d'objets observés par intervalle")
        self.chart_heading.setObjectName("temporalChartHeading")
        chart_layout.addWidget(self.chart_heading)

        self.figure = Figure(figsize=(9, 5), constrained_layout=True)
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.canvas.setMinimumHeight(320)
        chart_layout.addWidget(self.canvas, 1)

        self.navigation_toolbar = NavigationToolbar(self.canvas, self)
        chart_layout.addWidget(self.navigation_toolbar)

        self.summary_label = QLabel(
            "Les effectifs représentent des pistes uniques par intervalle lorsque le suivi est disponible."
        )
        self.summary_label.setObjectName("temporalMuted")
        self.summary_label.setWordWrap(True)
        chart_layout.addWidget(self.summary_label)
        splitter.addWidget(chart_panel)
        splitter.setSizes([215, 900])
        root.addWidget(splitter, 1)

        range_panel = QFrame()
        range_panel.setObjectName("temporalRangePanel")
        range_layout = QHBoxLayout(range_panel)
        range_layout.setContentsMargins(10, 7, 10, 7)
        range_layout.setSpacing(8)
        range_title = QLabel("Période")
        range_title.setObjectName("temporalSectionTitle")
        range_layout.addWidget(range_title)

        range_layout.addWidget(QLabel("De"))
        self.time_min_spin = QDoubleSpinBox()
        self.time_min_spin.setDecimals(1)
        self.time_min_spin.setSuffix(" s")
        self.time_min_spin.setRange(0, 1000000)
        self.time_min_spin.setSingleStep(1)
        self.time_min_spin.setMaximumWidth(115)
        self.time_min_spin.valueChanged.connect(self._on_time_range_changed)
        range_layout.addWidget(self.time_min_spin)

        range_layout.addWidget(QLabel("à"))
        self.time_max_spin = QDoubleSpinBox()
        self.time_max_spin.setDecimals(1)
        self.time_max_spin.setSuffix(" s")
        self.time_max_spin.setRange(0, 1000000)
        self.time_max_spin.setSingleStep(1)
        self.time_max_spin.setMaximumWidth(115)
        self.time_max_spin.valueChanged.connect(self._on_time_range_changed)
        range_layout.addWidget(self.time_max_spin)

        self.btn_reset = QPushButton("Réinitialiser")
        self.btn_reset.setObjectName("temporalSecondaryButton")
        self.btn_reset.clicked.connect(self._reset_range)
        range_layout.addStretch(1)
        range_layout.addWidget(self.btn_reset)
        root.addWidget(range_panel)

    def set_theme(self, theme: str):
        """Applique le thème clair/sombre aux contrôles, figures et outils."""
        self._theme_name = "light" if str(theme).lower() == "light" else "dark"
        self._theme = LIGHT_COLORS if self._theme_name == "light" else DARK_COLORS
        t = self._theme
        self.setStyleSheet(f"""
            QWidget {{ background:{t['background']}; color:{t['text']}; }}
            QFrame#temporalMetricCard, QFrame#temporalFilterPanel,
            QFrame#temporalChartPanel, QFrame#temporalRangePanel {{
                background:{t['surface']}; border:1px solid {t['line']};
                border-radius:10px;
            }}
            QLabel#temporalTitle {{ font-size:21px; font-weight:750; color:{t['text']}; }}
            QLabel#temporalSubtitle, QLabel#temporalMuted {{ color:{t['muted']}; font-size:11px; }}
            QLabel#temporalSectionTitle, QLabel#temporalChartHeading {{
                color:{t['text']}; font-size:13px; font-weight:700;
            }}
            QLabel#temporalMetricCaption {{ color:{t['muted']}; font-size:10px; font-weight:700; }}
            QLabel#temporalMetricValue {{ color:{t['accent']}; font-size:23px; font-weight:750; }}
            QComboBox, QDoubleSpinBox {{
                background:{t['surface_alt']}; color:{t['text']}; border:1px solid {t['line']};
                border-radius:7px; padding:6px 8px; min-height:22px;
            }}
            QPushButton {{
                background:{t['button']}; color:{t['text']}; border:1px solid {t['line']};
                border-radius:7px; padding:7px 11px; font-weight:600;
            }}
            QPushButton:hover {{ border-color:{t['accent']}; background:{t['surface_alt']}; }}
            QPushButton#temporalSmallButton {{ padding:5px 8px; }}
            QCheckBox {{ color:{t['text']}; spacing:7px; padding:3px; }}
            QCheckBox::indicator {{
                width:15px; height:15px; border:1px solid {t['line']};
                border-radius:4px; background:{t['surface_alt']};
            }}
            QCheckBox::indicator:checked {{ background:{t['accent']}; border-color:{t['accent']}; }}
            QScrollArea, QScrollArea QWidget {{ background:transparent; border:0; }}
            QToolBar {{ background:{t['surface_alt']}; border:0; spacing:4px; }}
            QToolButton {{
                background:transparent; color:{t['text']}; border:1px solid transparent;
                border-radius:5px; padding:4px;
            }}
            QToolButton:hover {{ background:{t['button']}; border-color:{t['line']}; }}
            QMenu {{ background:{t['surface']}; color:{t['text']}; border:1px solid {t['line']}; }}
            QMenu::item {{ padding:7px 22px; }}
            QMenu::item:selected {{ background:{t['surface_alt']}; }}
        """)
        self._style_figure()
        self.canvas.draw_idle()

    def _style_figure(self):
        t = self._theme
        self.figure.set_facecolor(t["background"])
        self.figure.patch.set_facecolor(t["background"])
        for axis in self.figure.axes:
            axis.set_facecolor(t["surface"])
            axis.title.set_color(t["text"])
            axis.xaxis.label.set_color(t["muted"])
            axis.yaxis.label.set_color(t["muted"])
            axis.tick_params(axis="both", colors=t["muted"])
            for spine in axis.spines.values():
                spine.set_color(t["line"])
            axis.grid(True, color=t["grid"], linestyle="--", linewidth=0.7, alpha=0.65)
            axis.set_axisbelow(True)
            legend = axis.get_legend()
            if legend is not None:
                legend.get_frame().set_facecolor(t["surface_alt"])
                legend.get_frame().set_edgecolor(t["line"])
                for label in legend.get_texts():
                    label.set_color(t["text"])
            for text_item in axis.texts:
                text_item.set_color(t["text"])

    def _get_interval_sec(self) -> int:
        mapping = {
            "1 s": 1, "5 s": 5, "10 s": 10,
            "30 s": 30, "1 min": 60, "5 min": 300,
        }
        return mapping.get(self.interval_combo.currentText(), 1)

    def _on_plot_type_changed(self, *_):
        self._plot_mode = str(self.plot_type_combo.currentData() or "line")
        self._draw()

    def _on_interval_changed(self, *_):
        self._interval_sec = self._get_interval_sec()
        if self._mgr and self._mgr.has_data:
            self._update_time_range(reset=False)
        self._draw()

    def _on_time_range_changed(self, *_):
        low = float(self.time_min_spin.value())
        high = float(self.time_max_spin.value())
        if low > high:
            sender = self.sender()
            if sender is self.time_min_spin:
                self.time_max_spin.blockSignals(True)
                self.time_max_spin.setValue(low)
                self.time_max_spin.blockSignals(False)
                high = low
            else:
                self.time_min_spin.blockSignals(True)
                self.time_min_spin.setValue(high)
                self.time_min_spin.blockSignals(False)
                low = high
        self._time_min, self._time_max = low, high
        self._draw()

    def _update_time_range(self, reset: bool = False):
        if not self._mgr or not self._mgr.has_data:
            return
        data = self._mgr.get_temporal_data(interval_sec=self._interval_sec)
        if data.empty:
            return
        minimum = float(data["time_bin"].min())
        maximum = float(data["time_bin"].max())
        follow_latest = (
            reset
            or not self._range_initialized
            or self._data_time_max is None
            or self._time_max >= self._data_time_max - 1e-6
        )
        if reset or not self._range_initialized:
            low = minimum
        else:
            low = min(max(self._time_min, minimum), maximum)
        if follow_latest:
            high = maximum
        else:
            high = min(max(self._time_max, low), maximum)
        for spin, value in (
            (self.time_min_spin, low),
            (self.time_max_spin, high),
        ):
            spin.blockSignals(True)
            spin.setRange(minimum, maximum)
            spin.setValue(value)
            spin.blockSignals(False)
        self._time_min, self._time_max = low, high
        self._data_time_max = maximum
        self._range_initialized = True

    def _reset_range(self):
        self._update_time_range(reset=True)
        self._draw()

    def _rebuild_species_filters(self):
        previously_unchecked = {
            name for name, checkbox in self._species_checks.items()
            if not checkbox.isChecked()
        }
        while self._species_layout.count():
            item = self._species_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._species_checks.clear()

        names = self._mgr.get_class_names() if self._mgr and self._mgr.has_data else []
        for name in names:
            checkbox = QCheckBox(str(name))
            checkbox.setChecked(name not in previously_unchecked)
            color = self._class_color(str(name))
            checkbox.setStyleSheet(
                f"QCheckBox::indicator:checked {{ background:{color}; border:1px solid {color}; }}"
            )
            checkbox.stateChanged.connect(self._draw)
            self._species_checks[str(name)] = checkbox
            self._species_layout.addWidget(checkbox)
        if not names:
            empty = QLabel("Aucune classe disponible.")
            empty.setObjectName("temporalMuted")
            empty.setWordWrap(True)
            self._species_layout.addWidget(empty)

    def _class_color(self, class_name: str) -> str:
        """Couleur stable pour une classe, même si les filtres changent."""
        names = self._mgr.get_class_names() if self._mgr and self._mgr.has_data else []
        try:
            index = names.index(class_name)
        except ValueError:
            index = 0
        return SERIES_PALETTE[index % len(SERIES_PALETTE)]

    def _toggle_all(self, checked: bool):
        for checkbox in self._species_checks.values():
            checkbox.setChecked(checked)

    def _selected_species(self) -> List[str]:
        return [
            name for name, checkbox in self._species_checks.items()
            if checkbox.isChecked()
        ]

    def refresh(self):
        """Recharge les filtres, les agrégats et les indicateurs."""
        self._rebuild_species_filters()
        if self._mgr and self._mgr.has_data:
            self._update_time_range(reset=not self._range_initialized)
        self._draw()

    def _show_empty(self, message: str):
        self.figure.clear()
        axis = self.figure.add_subplot(111)
        axis.text(
            0.5, 0.5, message, ha="center", va="center",
            color=self._theme["muted"], fontsize=11,
            transform=axis.transAxes, wrap=True,
        )
        axis.set_xticks([])
        axis.set_yticks([])
        axis.set_facecolor(self._theme["surface"])
        self._style_figure()
        self.canvas.draw_idle()
        for card in self.metrics:
            card.value.setText("—")
        self.summary_label.setText(message)

    def _draw(self, *_):
        if not self._mgr or not self._mgr.has_data:
            self._show_empty("Aucune observation disponible. Lancez une analyse vidéo.")
            return

        selected = self._selected_species()
        if not selected:
            self._show_empty("Sélectionnez au moins une classe dans le panneau de gauche.")
            return

        data = self._mgr.get_temporal_data(interval_sec=self._interval_sec)
        if data.empty:
            self._show_empty("Aucune donnée temporelle disponible pour cette session.")
            return
        data = data[
            data["class_name"].astype(str).isin(selected)
            & data["time_bin"].between(self._time_min, self._time_max)
        ]
        if data.empty:
            self._show_empty("Aucune observation dans la période sélectionnée.")
            return

        pivot = (
            data.pivot(index="time_bin", columns="class_name", values="count")
            .fillna(0)
            .sort_index()
        )
        if pivot.empty:
            self._show_empty("Aucune observation à représenter.")
            return

        self.figure.clear()
        axis = self.figure.add_subplot(111)
        colors = {
            str(name): self._class_color(str(name))
            for name in pivot.columns
        }
        x = pivot.index.to_numpy(dtype=float)
        if self._plot_mode == "area":
            axis.stackplot(
                x,
                *[pivot[name].to_numpy(dtype=float) for name in pivot.columns],
                labels=[str(name) for name in pivot.columns],
                colors=[colors[str(name)] for name in pivot.columns],
                alpha=0.82,
            )
            axis.set_title("Contribution des classes au nombre total observé")
            self.chart_heading.setText("Contribution des classes au total par intervalle")
        else:
            marker_step = max(1, len(x) // 35)
            for name in pivot.columns:
                axis.plot(
                    x,
                    pivot[name].to_numpy(dtype=float),
                    label=str(name),
                    color=colors[str(name)],
                    linewidth=2.0,
                    marker="o" if len(x) <= 35 else None,
                    markersize=4,
                    markevery=marker_step if len(x) > 35 else None,
                )
            axis.set_title("Évolution du nombre d'objets observés par classe")
            self.chart_heading.setText("Nombre d'objets observés par intervalle")

        axis.set_xlabel("Temps écoulé (secondes)")
        axis.set_ylabel("Nombre d'objets")
        axis.margins(x=0.02, y=0.12)
        if len(pivot.columns) <= 12:
            legend = axis.legend(
                loc="upper left", bbox_to_anchor=(1.01, 1.0),
                borderaxespad=0, fontsize=8, frameon=True,
            )
            if legend:
                legend.get_frame().set_alpha(0.95)
        self._style_figure()
        self.canvas.draw_idle()
        self._update_metrics(pivot)

    def _update_metrics(self, pivot: pd.DataFrame):
        totals_by_interval = pivot.sum(axis=1)
        total = int(totals_by_interval.sum())
        active_classes = int((pivot.sum(axis=0) > 0).sum())
        if not totals_by_interval.empty:
            peak_time = float(totals_by_interval.idxmax())
            peak_count = int(totals_by_interval.max())
            interval_label = f"{peak_time:.1f} s"
        else:
            peak_count, interval_label = 0, "—"
        values = [
            str(total),
            str(active_classes),
            str(peak_count),
            interval_label,
        ]
        for card, value in zip(self.metrics, values):
            card.value.setText(value)
        self.summary_label.setText(
            f"{len(pivot):,} intervalles analysés · pas de {self._interval_sec} s · "
            "une piste suivie est comptée une seule fois par intervalle ; "
            "les observations sans identifiant de piste restent comptées séparément."
        )

    def _filtered_data(self) -> pd.DataFrame:
        selected = self._selected_species()
        data = self._mgr.get_temporal_data(interval_sec=self._interval_sec).copy()
        if data.empty:
            return data
        return data[
            data["class_name"].astype(str).isin(selected)
            & data["time_bin"].between(self._time_min, self._time_max)
        ].copy()

    def _export_csv(self):
        if not self._mgr or not self._mgr.has_data:
            QMessageBox.information(self, "Export CSV", "Aucune donnée à exporter.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter les données temporelles",
            f"visionlab_temporal_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            data = self._filtered_data()
            data.to_csv(path, index=False, sep=";", encoding="utf-8-sig")
            QMessageBox.information(self, "Export CSV", f"Données enregistrées :\n{path}")
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))

    def _export_png(self):
        self._export_figure("PNG", "png")

    def _export_svg(self):
        self._export_figure("SVG", "svg")

    def _export_figure(self, label: str, extension: str):
        if not self._mgr or not self._mgr.has_data:
            QMessageBox.information(self, "Export", "Aucune donnée à exporter.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, f"Exporter le graphique en {label}",
            f"visionlab_temporal_{datetime.now():%Y%m%d_%H%M%S}.{extension}",
            f"{label} (*.{extension})",
        )
        if not path:
            return
        if not path.lower().endswith(f".{extension}"):
            path += f".{extension}"
        try:
            self.figure.savefig(
                path, dpi=300, bbox_inches="tight",
                facecolor=self.figure.get_facecolor(),
            )
            QMessageBox.information(self, "Export", f"Graphique enregistré :\n{path}")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))

    def _export_publication_figure(self):
        if not self._mgr or not self._mgr.has_data:
            QMessageBox.information(self, "Publication", "Aucune donnée à publier.")
            return
        selected = self._selected_species()
        if not selected:
            QMessageBox.information(self, "Publication", "Sélectionnez au moins une classe.")
            return
        data = self._filtered_data()
        if data.empty:
            QMessageBox.information(self, "Publication", "La sélection ne contient aucune observation.")
            return
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Exporter une figure scientifique",
            f"visionlab_temporal_figure_{datetime.now():%Y%m%d_%H%M%S}.pdf",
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
        try:
            save_publication_figure(
                data,
                path,
                plot_type=self._plot_mode,
                selected_classes=selected,
                title="Temporal distribution of observed objects",
                interval_label=f"Elapsed time (s; aggregation = {self._interval_sec} s)",
                dpi=600,
            )
            QMessageBox.information(self, "Publication", f"Figure scientifique enregistrée :\n{path}")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))
