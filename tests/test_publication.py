import matplotlib
matplotlib.use("Agg")
import pandas as pd

from fishid.core.publication import build_publication_figure


def test_publication_figure_builds_from_temporal_data():
    data = pd.DataFrame({
        "time_bin": [0, 5, 10, 0, 5, 10],
        "class_name": ["Fish A", "Fish A", "Fish A", "Fish B", "Fish B", "Fish B"],
        "count": [3, 5, 4, 2, 1, 6],
    })
    figure = build_publication_figure(
        data,
        plot_type="line",
        selected_classes=["Fish A", "Fish B"],
        title="Abundance through time",
    )
    assert len(figure.axes) == 1
    assert figure.axes[0].get_title() == "Abundance through time"
    assert len(figure.axes[0].lines) == 2


def test_publication_abundance_bar_chart():
    data = pd.DataFrame({
        "time_bin": [0, 0],
        "class_name": ["Plastic", "Metal"],
        "count": [12, 8],
    })
    figure = build_publication_figure(data, plot_type="class_bar")
    assert len(figure.axes[0].patches) == 2


def test_publication_figure_rejects_empty_data():
    import pytest
    with pytest.raises(ValueError, match="Données temporelles insuffisantes"):
        build_publication_figure(pd.DataFrame())
