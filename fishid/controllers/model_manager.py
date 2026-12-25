
"""Gestion centralisée des modèles d'intelligence artificielle de Vision Lab.

Les composants facultatifs ne bloquent pas le démarrage de l'application.
Les pipelines poissons et déchets sont évalués indépendamment.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from fishid.utils import resource_path
from fishid.core.dinov2_extractor import DINOv2Extractor
from fishid.core.anomaly_detector import AnomalyDetector
from fishid.core.classifier import FishClassifier
from fishid.core.classifier_direct import DirectClassifier

logger = logging.getLogger(__name__)


def key_is_detector(path: str) -> bool:
    return os.path.basename(path) in ("yolov8n.onnx", "fish_detector.onnx")


class ModelManager:
    """Charge, conserve et libère les modèles utilisés par Vision Lab."""

    MODEL_FILES = {
        "dinov2": "dinov2_backbone.onnx",
        "fish": "classifier_fish.onnx",
        "waste": "classifier_waste.onnx",
        "waste_direct": "classifier_waste_direct.onnx",
        "anomaly": "model_det_fish.pkl",
        "yolo": "yolov8n.onnx",
        "fish_yolo": "fish_detector.onnx",
    }

    def __init__(self, models_dir: Optional[str] = None):
        self.models_dir = self._resolve_models_dir(models_dir)

        self.dino_extractor = None
        self.classifier_fish = None
        self.classifier_waste = None
        self.classifier_waste_direct = None
        self.anomaly_detector = None
        self.yolo_detector = None

        self.states: dict[str, bool] = {
            name: False for name in self.MODEL_FILES
        }

        self.errors: dict[str, str] = {}
        self.unavailable: list[str] = []
        self.missing: list[str] = []

        self._loaded = False
        self._use_gpu = False

        logger.info("Dossier des modèles : %s", self.models_dir)

    # ------------------------------------------------------------------
    # Résolution du dossier
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_models_dir(
        explicit_dir: Optional[str] = None,
    ) -> str:
        """Trouve le dossier models dans une installation source ou PyInstaller."""

        if explicit_dir:
            return os.path.abspath(os.path.expanduser(explicit_dir))

        candidates: list[str] = []

        if getattr(sys, "frozen", False):
            executable_dir = os.path.dirname(sys.executable)
            candidates.extend([
                os.path.join(executable_dir, "models"),
                os.path.join(getattr(sys, "_MEIPASS", executable_dir), "models"),
            ])

        candidates.extend([
            os.path.join(os.getcwd(), "models"),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "models"),
        ])

        try:
            candidates.append(resource_path("models"))
        except Exception:
            logger.debug("resource_path(models) indisponible.", exc_info=True)

        existing = []
        seen = set()

        for candidate in candidates:
            path = os.path.abspath(os.path.normpath(candidate))

            if path not in seen and os.path.isdir(path):
                existing.append(path)
                seen.add(path)

        if not existing:
            return os.path.abspath(os.path.join(os.getcwd(), "models"))

        # Privilégier le dossier contenant le plus de modèles connus.
        def score(directory: str) -> int:
            return sum(
                os.path.isfile(os.path.join(directory, filename))
                for filename in ModelManager.MODEL_FILES.values()
            )

        return max(existing, key=score)

    def _model_path(self, key: str) -> str:
        if key == "yolo":
            # Un détecteur de poissons, s'il est présent, remplace le modèle générique.
            fish = os.path.join(self.models_dir, "fish_detector.onnx")
            if os.path.isfile(fish):
                return fish
        return os.path.join(self.models_dir, self.MODEL_FILES[key])

    def _file_exists(self, key: str) -> bool:
        return os.path.isfile(self._model_path(key))

    # ------------------------------------------------------------------
    # Chargement individuel
    # ------------------------------------------------------------------

    def _report(
        self,
        callback: Optional[Callable[[str], None]],
        message: str,
    ) -> None:
        logger.info(message)

        if callback:
            try:
                callback(message)
            except Exception:
                logger.exception("Erreur dans le callback de statut.")

    def _record_error(self, name: str, error: Any) -> None:
        message = str(error)
        self.errors[name] = message
        logger.error("Chargement de %s impossible : %s", name, message)

    def _load_component(
        self,
        name: str,
        factory: Callable[..., Any],
        use_gpu: bool,
        callback: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """Charge un composant ONNX en utilisant son chemin explicite."""

        path = self._model_path(name)

        if not os.path.isfile(path):
            self.states[name] = False
            self.unavailable.append(name)
            self._report(callback, f"Modèle facultatif absent : {self.MODEL_FILES[name]}")
            return False

        component = None

        try:
            self._report(callback, f"Chargement du modèle : {self.MODEL_FILES[name]}")

            component = factory(model_path=path)
            if key_is_detector(path):
                component.conf_threshold, component.nms_threshold = 0.1, 0.2  # réglages d'origine

            try:
                loaded = component.load_model(use_gpu=use_gpu)
            except TypeError:
                # Compatibilité avec les composants dont load_model()
                # ne possède pas de paramètre use_gpu.
                loaded = component.load_model()

            if loaded is not True:
                raise RuntimeError("Le composant a refusé de confirmer son chargement.")

            setattr(self, self._attribute_for(name), component)
            self.states[name] = True
            self.errors.pop(name, None)

            self._report(callback, f"Modèle chargé : {self.MODEL_FILES[name]}")
            return True

        except Exception as exc:
            if component is not None:
                try:
                    unload = getattr(component, "unload_model", None)
                    if callable(unload):
                        unload()
                except Exception:
                    logger.debug("Échec du nettoyage de %s.", name, exc_info=True)

            self.states[name] = False
            self._record_error(name, exc)
            self._report(callback, f"Échec du chargement : {self.MODEL_FILES[name]}")
            return False

    @staticmethod
    def _attribute_for(name: str) -> str:
        return {
            "dinov2": "dino_extractor",
            "fish": "classifier_fish",
            "waste": "classifier_waste",
            "waste_direct": "classifier_waste_direct",
            "anomaly": "anomaly_detector",
            "yolo": "yolo_detector",
        }[name]

    def _load_anomaly(
        self,
        callback: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """Charge le détecteur d'anomalies uniquement si son fichier existe."""

        name = "anomaly"
        path = self._model_path(name)

        if not os.path.isfile(path):
            self.states[name] = False
            self.unavailable.append(name)
            self._report(
                callback,
                "Détection d'anomalies non configurée : isolation_forest.pkl absent.",
            )
            return False

        detector = None

        try:
            detector = AnomalyDetector(model_path=path)

            if detector.load_model() is not True:
                raise RuntimeError("Le détecteur d'anomalies n'est pas entraîné ou chargé.")

            self.anomaly_detector = detector
            self.states[name] = True
            self.errors.pop(name, None)
            self._report(callback, "Détecteur d'anomalies chargé.")
            return True

        except Exception as exc:
            self.states[name] = False
            self._record_error(name, exc)
            self._report(callback, "Détecteur d'anomalies indisponible.")
            return False

    # ------------------------------------------------------------------
    # Chargement global
    # ------------------------------------------------------------------

    def load_models(
        self,
        use_gpu: bool = False,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """Charge les modèles disponibles sans bloquer sur les options absentes."""

        self.unload_all()

        self._use_gpu = bool(use_gpu)
        self.errors.clear()
        self.unavailable.clear()
        self.missing.clear()

        self._report(status_callback, "Initialisation des modèles Vision Lab...")

        # Backbone de représentation DINOv2.
        self._load_component(
            "dinov2",
            DINOv2Extractor,
            use_gpu,
            status_callback,
        )

        # Classifieur de poissons : nécessite le backbone DINOv2.
        if self.states["dinov2"]:
            self._load_component(
                "fish",
                FishClassifier,
                use_gpu,
                status_callback,
            )
        else:
            self.unavailable.append("fish")
            self._report(
                status_callback,
                "Classifieur poissons indisponible : backbone DINOv2 non chargé.",
            )

        # Classifieur déchets direct.
        self._load_component(
            "waste_direct",
            DirectClassifier,
            use_gpu,
            status_callback,
        )

        # Ancien/autre classifieur déchets : facultatif.
        self._load_component(
            "waste",
            DirectClassifier,
            use_gpu,
            status_callback,
        )

        # Détecteur YOLO : indépendant des classifieurs.
        try:
            from fishid.core.object_detector_yolov8 import YOLOv8Detector

            self._load_component(
                "yolo",
                YOLOv8Detector,
                use_gpu,
                status_callback,
            )

        except ImportError as exc:
            self.states["yolo"] = False
            self.unavailable.append("yolo")
            self._record_error("yolo", exc)

        # Détection d'anomalies : facultative.
        self._load_anomaly(status_callback)

        # Un pipeline est opérationnel si :
        # - le pipeline poissons dispose de DINOv2 et de son classifieur ;
        # - ou le classifieur direct déchets est disponible.
        # Noms d'espèces : une ligne par classe, dans l'ordre d'entraînement. Jamais inventés.
        names_file = os.path.join(self.models_dir, "classifier_fish.names")
        classifier = self.get_classifier("fish")
        self.species_names_loaded = os.path.isfile(names_file) and classifier is not None
        if self.species_names_loaded:
            with open(names_file, encoding="utf-8") as handle:
                classifier.set_class_names([line.strip() for line in handle if line.strip()])
        else:
            print("classifier_fish.names absent : les espèces apparaissent en « classe_N ».")
        # Le modèle COCO générique ne connaît aucune classe « poisson ».
        self.generic_detector = not os.path.isfile(os.path.join(self.models_dir, "fish_detector.onnx"))
        fish_pipeline_ok = (
            self.states["dinov2"] and self.states["fish"]
        )

        waste_pipeline_ok = self.states["waste_direct"]

        if not fish_pipeline_ok and not waste_pipeline_ok:
            self.missing = [
                self.MODEL_FILES["dinov2"],
                self.MODEL_FILES["fish"],
                self.MODEL_FILES["waste_direct"],
            ]
            self._loaded = False
            self._report(
                status_callback,
                "Aucun pipeline de classification principal n'est opérationnel.",
            )
            return False

        self._loaded = True

        self._report(status_callback, "Initialisation des modèles terminée.")

        logger.info("État final des modèles : %s", self.states)
        logger.info("Modèles facultatifs indisponibles : %s", self.unavailable)

        return True

    # ------------------------------------------------------------------
    # Accès aux modèles
    # ------------------------------------------------------------------

    def get_classifier(self, mode: str = "fish"):
        """Retourne le classifieur correspondant au mode actif."""

        mode = (mode or "fish").strip().lower()

        if mode in ("fish", "poisson", "poissons"):
            return self.classifier_fish

        if mode in ("waste", "dechet", "dechets", "déchets"):
            return self.classifier_waste_direct or self.classifier_waste

        return None

    def get_waste_direct_classifier(self):
        return self.classifier_waste_direct

    def get_dino_extractor(self):
        return self.dino_extractor

    def get_anomaly_detector(self):
        return self.anomaly_detector

    def get_yolo_detector(self):
        return self.yolo_detector

    def get_model_states(self) -> dict[str, bool]:
        return dict(self.states)

    def get_model_errors(self) -> dict[str, str]:
        return dict(self.errors)

    def get_unavailable_models(self) -> list[str]:
        return list(dict.fromkeys(self.unavailable))

    # ------------------------------------------------------------------
    # Déchargement
    # ------------------------------------------------------------------

    def _unload_component(self, attribute: str, state_name: str) -> None:
        component = getattr(self, attribute, None)

        if component is not None:
            try:
                unload = getattr(component, "unload_model", None)

                if callable(unload):
                    unload()

            except Exception:
                logger.exception("Erreur pendant le déchargement de %s.", state_name)

        setattr(self, attribute, None)
        self.states[state_name] = False

    def unload_classifier(self, mode: str) -> None:
        mode = (mode or "").strip().lower()

        if mode in ("fish", "poisson", "poissons"):
            self._unload_component("classifier_fish", "fish")

        elif mode in ("waste", "dechet", "dechets", "déchets"):
            self._unload_component("classifier_waste", "waste")
            self._unload_component("classifier_waste_direct", "waste_direct")

    def unload_all(self) -> None:
        """Libère tous les modèles chargés."""

        components = [
            ("classifier_fish", "fish"),
            ("classifier_waste", "waste"),
            ("classifier_waste_direct", "waste_direct"),
            ("dino_extractor", "dinov2"),
            ("anomaly_detector", "anomaly"),
            ("yolo_detector", "yolo"),
        ]

        for attribute, name in components:
            self._unload_component(attribute, name)

        self._loaded = False

    # ------------------------------------------------------------------
    # Rechargement
    # ------------------------------------------------------------------

    def reload_classifier(self, mode: str, use_gpu: bool = False) -> bool:
        """Recharge un classifieur sans toucher aux autres composants."""

        mode = (mode or "").strip().lower()

        if mode in ("fish", "poisson", "poissons"):
            if not self.states["dinov2"]:
                logger.error("Impossible de charger le classifieur poissons : DINOv2 absent.")
                return False

            self._unload_component("classifier_fish", "fish")

            return self._load_component(
                "fish",
                FishClassifier,
                use_gpu,
            )

        if mode in ("waste", "dechet", "dechets", "déchets"):
            self._unload_component("classifier_waste_direct", "waste_direct")

            return self._load_component(
                "waste_direct",
                DirectClassifier,
                use_gpu,
            )

        logger.warning("Mode de classification inconnu : %s", mode)
        return False
