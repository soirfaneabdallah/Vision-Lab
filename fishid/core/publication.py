"""Publication-quality scientific figures from temporal observation tables."""
from __future__ import annotations

from typing import Iterable

import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure


PALETTE = (
    "#0072B2", "#E69F00", "#009E73", "#D55E00",
    "#CC79A7", "#56B4E9", "#F0E442", "#333333",
)
PUBLICATION_STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 12,
    "axes.labelsize": 10,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
    "figure.titlesize": 13,
    "savefig.facecolor": "white",
    "axes.facecolor": "white",
    "figure.facecolor": "white",
    "axes.edgecolor": "#333333",
    "axes.linewidth": 0.8,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
}


def build_publication_figure(
    data: pd.DataFrame,
    plot_type: str = "line",
    selected_classes: Iterable[str] | None = None,
    title: str = "Temporal distribution of observations",
    interval_label: str = "Time interval (s)",
) -> Figure:
    """Build a print-ready figure from columns time_bin, class_name, count."""
    required = {"time_bin", "class_name", "count"}
    if data is None or data.empty or not required.issubset(data.columns):
        raise ValueError("Données temporelles insuffisantes pour créer la figure.")

    frame = data.copy()
    if selected_classes is not None:
        frame = frame[frame["class_name"].isin(list(selected_classes))]
    if frame.empty:
        raise ValueError("Aucune classe sélectionnée ne possède de données.")

    frame["time_bin"] = pd.to_numeric(frame["time_bin"], errors="coerce")
    frame["count"] = pd.to_numeric(frame["count"], errors="coerce")
    frame = frame.dropna(subset=["time_bin", "count", "class_name"])
    if frame.empty:
        raise ValueError("Aucune valeur numérique exploitable.")

    pivot = (
        frame.pivot_table(
            index="time_bin", columns="class_name", values="count",
            aggfunc="sum", fill_value=0,
        )
        .sort_index()
    )
    if pivot.empty:
        raise ValueError("Aucune observation à représenter.")

    with matplotlib.rc_context(PUBLICATION_STYLE):
        fig = Figure(figsize=(8.0, 4.8), constrained_layout=True, facecolor="white")
        ax = fig.add_subplot(111)
        colors = {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(pivot.columns)}
        kind = str(plot_type or "line").lower()

        if kind == "class_bar":
            totals = frame.groupby("class_name")["count"].sum().sort_values(ascending=False)
            bars = ax.bar(
                [str(name) for name in totals.index], totals.values,
                color=[colors[name] for name in totals.index],
                width=0.72, edgecolor="white", linewidth=0.6,
            )
            ax.bar_label(bars, padding=3, fontsize=8)
            ax.set_xlabel("Class")
            ax.tick_params(axis="x", rotation=25)
        elif kind == "bar":
            pivot.plot(kind="bar", ax=ax, color=[colors[c] for c in pivot.columns], width=0.82)
            ax.set_xlabel(interval_label)
        elif kind == "area":
            pivot.plot(kind="area", ax=ax, color=[colors[c] for c in pivot.columns], alpha=0.72)
            ax.set_xlabel(interval_label)
        elif kind == "scatter":
            for name in pivot.columns:
                ax.scatter(
                    pivot.index, pivot[name], s=24, alpha=0.85,
                    color=colors[name], label=str(name),
                    edgecolors="white", linewidths=0.35,
                )
            ax.set_xlabel(interval_label)
        elif kind == "hist":
            for name in pivot.columns:
                ax.hist(
                    pivot[name].to_numpy(), bins="auto", alpha=0.48,
                    color=colors[name], label=str(name), edgecolor="white",
                )
            ax.set_xlabel("Number of tracked observations per interval")
        elif kind == "box":
            values = [pivot[name].to_numpy() for name in pivot.columns]
            ax.boxplot(
                values, tick_labels=[str(c) for c in pivot.columns], patch_artist=True,
                medianprops={"color": "#222222", "linewidth": 1.4},
                boxprops={"facecolor": "#DCEAF4", "edgecolor": "#0072B2"},
                whiskerprops={"color": "#555555"}, capprops={"color": "#555555"},
            )
            ax.tick_params(axis="x", rotation=25)
            ax.set_xlabel("Class")
        elif kind == "pie":
            totals = pivot.sum(axis=0)
            totals = totals[totals > 0]
            if totals.empty:
                raise ValueError("Aucun effectif positif pour le diagramme circulaire.")
            ax.pie(
                totals, labels=[str(x) for x in totals.index],
                autopct="%1.1f%%", startangle=90,
                colors=[colors[c] for c in totals.index],
                wedgeprops={"edgecolor": "white", "linewidth": 1.0},
                textprops={"fontsize": 8},
            )
            ax.set_aspect("equal")
        elif kind == "trend":
            for name in pivot.columns:
                x = pivot.index.to_numpy(dtype=float)
                y = pivot[name].to_numpy(dtype=float)
                ax.plot(x, y, marker="o", markersize=3, linewidth=1.5,
                        color=colors[name], label=str(name))
                if len(x) >= 3 and len(np.unique(x)) >= 3:
                    centered = x - x.mean()
                    coefficients = np.polyfit(centered, y, 1)
                    ax.plot(x, np.polyval(coefficients, centered), linestyle="--",
                            linewidth=1.1, alpha=0.8, color=colors[name])
            ax.set_xlabel(interval_label)
        else:
            for name in pivot.columns:
                ax.plot(
                    pivot.index, pivot[name], marker="o", markersize=3.2,
                    linewidth=1.7, color=colors[name], label=str(name),
                )
            ax.set_xlabel(interval_label)

        if kind != "pie":
            ax.set_ylabel("Number of tracked observations")
            ax.grid(axis="y", color="#D9DEE3", linestyle="--", linewidth=0.55, alpha=0.8)
            ax.set_axisbelow(True)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.tick_params(colors="#333333")
            if len(pivot.columns) > 1 and kind not in {"box", "class_bar"}:
                ax.legend(frameon=False, loc="best", ncol=1)

        ax.set_title(str(title), loc="left", pad=12, fontweight="semibold")
        fig.text(
            0.99, 0.005,
            f"n = {int(pivot.to_numpy().sum())} track-interval observations",
            ha="right", va="bottom", fontsize=7, color="#555555",
        )
        return fig



def save_publication_figure(
    data: pd.DataFrame,
    path: str,
    plot_type: str = "line",
    selected_classes: Iterable[str] | None = None,
    title: str = "Temporal distribution of observations",
    interval_label: str = "Time interval (s)",
    dpi: int = 600,
) -> None:
    """Render and save a figure while publication font settings are active."""
    with matplotlib.rc_context(PUBLICATION_STYLE):
        figure = build_publication_figure(
            data=data,
            plot_type=plot_type,
            selected_classes=selected_classes,
            title=title,
            interval_label=interval_label,
        )
        try:
            figure.savefig(
                path,
                dpi=int(dpi),
                bbox_inches="tight",
                facecolor="white",
                metadata={
                    "Creator": "Vision Lab",
                    "Title": str(title),
                },
            )
        finally:
            figure.clear()
