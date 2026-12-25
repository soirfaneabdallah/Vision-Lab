
# fishid/core/analysis_manager.py

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Union

import numpy as np
import pandas as pd

from fishid.core.detection import Detection


_LOG = logging.getLogger(__name__)


class AnalysisDataManager:
    """
    Gestionnaire des données d'analyse de Vision Lab.

    Accepte deux formats d'historique :
        1. Liste plate :
           [Detection, Detection, Detection]

        2. Liste regroupée par frame :
           [[Detection, Detection], [Detection]]

    Les données sont normalisées pour les analyses statistiques
    et temporelles sans modifier les objets Detection originaux.
    """

    COLUMNS = [
        "frame_idx",
        "timestamp_ms",
        "class_id",
        "class_name",
        "confidence",
        "bbox",
        "x_min",
        "y_min",
        "x_max",
        "y_max",
        "timestamp_sec",
        "frame_width",
        "frame_height",
    ]

    def __init__(self):
        self.detections_history = []

        self.df_detections = pd.DataFrame(columns=self.COLUMNS)
        self.df_temporal_agg = pd.DataFrame(
            columns=["time_bin", "class_name", "count"]
        )

        self.all_class_names = set()
        self.current_interval = 1

    # ---------------------------------------------------------
    # Normalisation de l'historique
    # ---------------------------------------------------------

    @staticmethod
    def _flatten_history(history):
        """
        Transforme un historique plat ou imbriqué en liste
        d'objets Detection.

        Les entrées invalides sont ignorées.
        """

        if history is None:
            return []

        if isinstance(history, Detection):
            return [history]

        if not isinstance(history, Iterable) or isinstance(
            history, (str, bytes, dict)
        ):
            return []

        detections = []

        for item in history:
            if isinstance(item, Detection):
                detections.append(item)

            elif isinstance(item, Iterable) and not isinstance(
                item, (str, bytes, dict)
            ):
                for detection in item:
                    if isinstance(detection, Detection):
                        detections.append(detection)
                    else:
                        _LOG.debug(
                            "Élément ignoré dans l'historique : %s",
                            type(detection).__name__,
                        )

            else:
                _LOG.debug(
                    "Entrée d'historique ignorée : %s",
                    type(item).__name__,
                )

        return detections

    # ---------------------------------------------------------
    # Chargement des détections
    # ---------------------------------------------------------

    def load_detections(
        self,
        history: Union[
            list[Detection],
            list[list[Detection]],
            None,
        ],
    ):
        """
        Charge les détections et prépare les DataFrames.

        Compatible avec le format actuellement produit par
        VideoHandler.detections_history.
        """

        self.detections_history = history if history is not None else []
        self.all_class_names = set()

        detections = self._flatten_history(self.detections_history)

        data = []

        for detection in detections:
            try:
                bbox = detection.bbox

                if bbox is None or len(bbox) != 4:
                    _LOG.warning(
                        "Bounding box invalide pour la détection %s",
                        detection.class_name,
                    )
                    continue

                x_min, y_min, x_max, y_max = [
                    float(value) for value in bbox
                ]

                timestamp_ms = float(detection.timestamp_ms)
                confidence = float(detection.confidence)

                if not np.isfinite(timestamp_ms):
                    continue

                if not np.isfinite(confidence):
                    continue

                class_name = str(detection.class_name)

                row = {
                    "frame_idx": int(detection.frame_idx),
                    "timestamp_ms": timestamp_ms,
                    "class_id": int(detection.class_id),
                    "class_name": class_name,
                    "confidence": confidence,
                    "bbox": [
                        x_min,
                        y_min,
                        x_max,
                        y_max,
                    ],
                    "x_min": x_min,
                    "y_min": y_min,
                    "x_max": x_max,
                    "y_max": y_max,
                    "timestamp_sec": timestamp_ms / 1000.0,
                    "frame_width": int(getattr(detection, "frame_width", 0) or 0),
                    "frame_height": int(getattr(detection, "frame_height", 0) or 0),
                }

                row["track_key"] = detection.track_key
                data.append(row)
                self.all_class_names.add(class_name)

            except (AttributeError, TypeError, ValueError, OverflowError):
                _LOG.exception(
                    "Impossible de convertir une détection en données d'analyse"
                )

        if not data:
            self.df_detections = pd.DataFrame(columns=self.COLUMNS)
            self.df_temporal_agg = pd.DataFrame(
                columns=["time_bin", "class_name", "count"]
            )
            return

        self.df_detections = pd.DataFrame(data)

        self.df_detections.sort_values(
            by=["timestamp_sec", "frame_idx"],
            inplace=True,
            ignore_index=True,
        )

        self._calculate_temporal_aggregation(
            interval_sec=self.current_interval
        )

        _LOG.info(
            "Analyse chargée : %d détections, %d classes",
            len(self.df_detections),
            len(self.all_class_names),
        )

    # ---------------------------------------------------------
    # Agrégation temporelle
    # ---------------------------------------------------------

    def _calculate_temporal_aggregation(self, interval_sec: int = 1):
        """
        Agrège les détections par intervalles temporels
        et par classe.
        """

        interval_sec = max(1, int(interval_sec))
        self.current_interval = interval_sec

        if self.df_detections is None or self.df_detections.empty:
            self.df_temporal_agg = pd.DataFrame(
                columns=["time_bin", "class_name", "count"]
            )
            return

        min_time = float(
            self.df_detections["timestamp_sec"].min()
        )
        max_time = float(
            self.df_detections["timestamp_sec"].max()
        )

        if min_time == max_time:
            bins = np.array(
                [min_time, min_time + interval_sec],
                dtype=float,
            )
        else:
            number_of_bins = max(
                1,
                int(np.ceil((max_time - min_time) / interval_sec)),
            )

            bins = (
                min_time
                + np.arange(number_of_bins + 1) * interval_sec
            )

            if bins[-1] <= max_time:
                bins = np.append(
                    bins,
                    bins[-1] + interval_sec,
                )

        # Affectation de chaque détection à un intervalle.
        self.df_detections["time_bin"] = pd.cut(
            self.df_detections["timestamp_sec"],
            bins=bins,
            labels=bins[:-1],
            right=False,
            include_lowest=True,
        )

        temporal_counts = (
            self.df_detections
            .dropna(subset=["time_bin"])
            .groupby(
                ["time_bin", "class_name"],
                observed=False,
            )["track_key"]
            .nunique()  # pistes distinctes par intervalle, pas détections
        )

        self.df_temporal_agg = temporal_counts.reset_index(
            name="count"
        )

        # Construire toutes les combinaisons intervalle/classe.
        all_time_bins = pd.Index(
            bins[:-1],
            name="time_bin",
        )

        all_class_names_index = pd.Index(
            sorted(self.all_class_names),
            name="class_name",
        )

        multi_index = pd.MultiIndex.from_product(
            [all_time_bins, all_class_names_index],
            names=["time_bin", "class_name"],
        )

        if len(multi_index) == 0:
            self.df_temporal_agg = pd.DataFrame(
                columns=["time_bin", "class_name", "count"]
            )
            return

        self.df_temporal_agg = (
            self.df_temporal_agg
            .set_index(["time_bin", "class_name"])
            .reindex(multi_index, fill_value=0)
            .reset_index()
        )

        self.df_temporal_agg["time_bin"] = pd.to_numeric(
            self.df_temporal_agg["time_bin"]
        )

        self.df_temporal_agg["count"] = (
            self.df_temporal_agg["count"].astype(int)
        )

    # ---------------------------------------------------------
    # API publique utilisée par l'interface
    # ---------------------------------------------------------

    def get_temporal_data(
        self,
        interval_sec: int = 1,
    ) -> pd.DataFrame:
        """Retourne les données agrégées temporelles."""

        interval_sec = max(1, int(interval_sec))

        if (
            self.df_temporal_agg is None
            or self.current_interval != interval_sec
        ):
            self._calculate_temporal_aggregation(
                interval_sec=interval_sec
            )

        return (
            self.df_temporal_agg
            if self.df_temporal_agg is not None
            else pd.DataFrame()
        )

    def get_class_names(self) -> list:
        """Retourne les noms des classes détectées."""

        return sorted(self.all_class_names)

    @property
    def species_list(self):
        """Alias de get_class_names pour compatibilité widget."""

        return self.get_class_names()

    @property
    def has_data(self) -> bool:
        """Indique si des détections sont disponibles."""

        return (
            self.df_detections is not None
            and not self.df_detections.empty
        )

    @property
    def detection_count(self) -> int:
        """Nombre total de détections chargées."""

        if not self.has_data:
            return 0

        return len(self.df_detections)
