"""Construction de figures scientifiques exportables en PDF/SVG/PNG."""
from __future__ import annotations

from typing import Iterable
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

PALETTE = ("#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#333333")
PUBLICATION_STYLE = {
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 12,
    "axes.labelsize": 10, "xtick.labelsize": 8, "ytick.labelsize": 8,
    "legend.fontsize": 8, "figure.titlesize": 13,
    "savefig.facecolor": "white", "axes.facecolor": "white",
    "figure.facecolor": "white", "axes.edgecolor": "#333333",
    "axes.linewidth": 0.8, "pdf.fonttype": 42, "ps.fonttype": 42,
    "svg.fonttype": "none",
}


def build_confusion_matrix_figure(matrix: pd.DataFrame, normalize: bool = False,
                                  title: str = "Classification confusion matrix") -> Figure:
    """Matrice de confusion avec vérité terrain en lignes et prédictions en colonnes."""
    if matrix is None or matrix.empty:
        raise ValueError("Aucune donnée pour construire la matrice de confusion.")
    values = matrix.to_numpy(dtype=float)
    display = values.copy()
    if normalize:
        totals = values.sum(axis=1, keepdims=True)
        display = np.divide(values, totals, out=np.zeros_like(values), where=totals != 0)
    with matplotlib.rc_context(PUBLICATION_STYLE):
        fig = Figure(figsize=(max(5.5, .85 * len(matrix.columns)), max(4.8, .75 * len(matrix.index))), constrained_layout=True, facecolor="white")
        ax = fig.add_subplot(111)
        image = ax.imshow(display, cmap="Blues", aspect="auto", interpolation="nearest")
        fig.colorbar(image, ax=ax, label="Proportion" if normalize else "Nombre d'échantillons")
        ax.set_xticks(np.arange(len(matrix.columns)), labels=[str(x) for x in matrix.columns], rotation=35, ha="right")
        ax.set_yticks(np.arange(len(matrix.index)), labels=[str(x) for x in matrix.index])
        ax.set_xlabel("Classe prédite")
        ax.set_ylabel("Classe de référence")
        ax.set_title(title, loc="left", fontweight="semibold")
        threshold = float(display.max()) / 2 if display.size else 0
        for i in range(display.shape[0]):
            for j in range(display.shape[1]):
                label = f"{display[i, j]:.2f}" if normalize else f"{int(values[i, j])}"
                ax.text(j, i, label, ha="center", va="center",
                        color="white" if display[i, j] > threshold else "#222222", fontsize=8)
        return fig


def build_publication_figure(data: pd.DataFrame, plot_type: str = "line",
                             selected_classes: Iterable[str] | None = None,
                             title: str = "Temporal distribution of observations",
                             interval_label: str = "Time interval (s)") -> Figure:
    required = {"time_bin", "class_name", "count"}
    if data is None or data.empty or not required.issubset(data.columns):
        raise ValueError("Données temporelles insuffisantes pour créer la figure.")
    frame = data.copy()
    if selected_classes is not None:
        frame = frame[frame.class_name.isin(list(selected_classes))]
    frame["time_bin"] = pd.to_numeric(frame.time_bin, errors="coerce")
    frame["count"] = pd.to_numeric(frame["count"], errors="coerce")
    frame = frame.dropna(subset=["time_bin", "count", "class_name"])
    if frame.empty:
        raise ValueError("Aucune valeur numérique exploitable.")
    pivot = frame.pivot_table(index="time_bin", columns="class_name", values="count", aggfunc="sum", fill_value=0).sort_index()
    if pivot.empty:
        raise ValueError("Aucune observation à représenter.")
    colors = {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(pivot.columns)}
    kind = str(plot_type or "line").lower()
    with matplotlib.rc_context(PUBLICATION_STYLE):
        fig = Figure(figsize=(8, 4.8), constrained_layout=True, facecolor="white")
        ax = fig.add_subplot(111)
        if kind == "class_bar":
            totals = frame.groupby("class_name")["count"].sum().sort_values(ascending=False)
            bars = ax.bar(totals.index.astype(str), totals.values, color=[colors[n] for n in totals.index], width=.72, edgecolor="white", linewidth=.6)
            ax.bar_label(bars, padding=3, fontsize=8)
            ax.set_xlabel("Class")
            ax.tick_params(axis="x", rotation=25)
            ax.set_ylabel("Number of observations")
        elif kind == "bar":
            pivot.plot(kind="bar", ax=ax, color=[colors[c] for c in pivot.columns], width=.82)
            ax.set_xlabel(interval_label)
            ax.set_ylabel("Number of observations per interval")
        elif kind == "area":
            pivot.plot(kind="area", ax=ax, color=[colors[c] for c in pivot.columns], alpha=.72)
            ax.set_xlabel(interval_label)
            ax.set_ylabel("Number of observations per interval")
        elif kind == "scatter":
            for name in pivot.columns:
                ax.scatter(pivot.index, pivot[name], s=24, alpha=.85, color=colors[name], label=str(name), edgecolors="white", linewidths=.35)
            ax.set_xlabel(interval_label)
            ax.set_ylabel("Number of observations")
        elif kind == "hist":
            for name in pivot.columns:
                values = pivot[name].to_numpy(dtype=float)
                if values.size:
                    ax.hist(values, bins="auto", alpha=.45, color=colors[name], label=str(name), edgecolor="white")
            ax.set_xlabel("Observations per time interval")
            ax.set_ylabel("Frequency")
        elif kind == "box":
            # Chaque boîte représente ici la distribution des effectifs par intervalle.
            values = [pivot[name].to_numpy(dtype=float) for name in pivot.columns]
            ax.boxplot(values, tick_labels=[str(c) for c in pivot.columns], patch_artist=True,
                       medianprops={"color": "#222222", "linewidth": 1.4},
                       boxprops={"facecolor": "#DCEAF4", "edgecolor": "#0072B2"},
                       whiskerprops={"color": "#555555"}, capprops={"color": "#555555"})
            ax.tick_params(axis="x", rotation=25)
            ax.set_xlabel("Class")
            ax.set_ylabel("Observations per interval")
        elif kind == "pie":
            totals = pivot.sum(axis=0)
            totals = totals[totals > 0]
            if totals.empty:
                raise ValueError("Aucun effectif positif.")
            ax.pie(totals, labels=[str(x) for x in totals.index], autopct="%1.1f%%", startangle=90,
                   colors=[colors[c] for c in totals.index], wedgeprops={"edgecolor": "white", "linewidth": 1})
            ax.set_aspect("equal")
        elif kind in {"trend", "line"}:
            for name in pivot.columns:
                x = pivot.index.to_numpy(dtype=float)
                y = pivot[name].to_numpy(dtype=float)
                ax.plot(x, y, marker="o", markersize=3, linewidth=1.6, color=colors[name], label=str(name))
                if kind == "trend" and len(np.unique(x)) >= 3:
                    centered = x - x.mean()
                    coefficients = np.polyfit(centered, y, 1)
                    ax.plot(x, np.polyval(coefficients, centered), linestyle="--", linewidth=1.1, color=colors[name], alpha=.85)
            ax.set_xlabel(interval_label)
            ax.set_ylabel("Number of observations")
        else:
            raise ValueError(f"Type de graphique inconnu : {kind}")
        if kind != "pie":
            ax.grid(axis="y", color="#D9DEE3", linestyle="--", linewidth=.55, alpha=.8)
            ax.set_axisbelow(True)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.tick_params(colors="#333333")
            if len(pivot.columns) > 1 and kind not in {"box", "class_bar"}:
                ax.legend(frameon=False, loc="best")
        ax.set_title(str(title), loc="left", pad=12, fontweight="semibold")
        fig.text(.99, .005, f"n = {int(pivot.to_numpy().sum())} observations", ha="right", va="bottom", fontsize=7, color="#555555")
        return fig


def save_publication_figure(data: pd.DataFrame, path: str, plot_type: str = "line",
                            selected_classes: Iterable[str] | None = None,
                            title: str = "Temporal distribution of observations",
                            interval_label: str = "Time interval (s)", dpi: int = 600) -> None:
    with matplotlib.rc_context(PUBLICATION_STYLE):
        figure = build_publication_figure(data, plot_type, selected_classes, title, interval_label)
        try:
            figure.savefig(path, dpi=int(dpi), bbox_inches="tight", facecolor="white",
                           metadata={"Creator": "Vision Lab", "Title": str(title)})
        finally:
            figure.clear()
