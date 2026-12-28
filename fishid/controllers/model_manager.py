
"""Gestion centralisée des modèles d'intelligence artificielle de Vision Lab.

Les composants facultatifs ne bloquent pas le démarrage de l'application.
Les pipelines poissons et déchets sont évalués indépendamment.
"""

from __future__ import annotations

import json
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
    return os.path.basename(path) == "fish_detector.onnx"


class ModelManager:
    """Charge, conserve et libère les modèles utilisés par Vision Lab."""

    MODEL_FILES = {
        "dinov2": "dinov2_backbone.onnx",
        "fish": "classifier_fish.onnx",
        "waste": "classifier_waste.onnx",
        "waste_direct": "classifier_waste_direct.onnx",
        "anomaly": "model_det_fish.pkl",
        "yolo": "fish_detector.onnx",
    }

    def __init__(
        self,
        models_dir: Optional[str] = None,
        active_detector_path: Optional[str] = None,
        user_models_dir: Optional[str] = None,
    ):
        self.models_dir = self._resolve_models_dir(models_dir)
        self.user_models_dir = self._resolve_user_models_dir(
            self.models_dir,
            user_models_dir,
        )
        self.user_models_dir.mkdir(parents=True, exist_ok=True)
        try:
            from fishid.core.model_version_store import ModelVersionStore
            self.version_store = ModelVersionStore(self.user_models_dir)
        except Exception:
            logger.exception("Gestionnaire de versions de modèles indisponible.")
            self.version_store = None
        self._active_detector_relpath = self._normalise_active_detector_path(
            active_detector_path
        )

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
        self._version_fallback_in_progress = False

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

    @staticmethod
    def _resolve_user_models_dir(
        models_dir: str,
        explicit_dir: Optional[str] = None,
    ) -> Path:
        """Retourne un dossier inscriptible, distinct des ressources PyInstaller."""

        if explicit_dir:
            return Path(explicit_dir).expanduser().resolve()

        environment_override = os.environ.get("VISIONLAB_USER_MODELS_DIR")
        if environment_override:
            return Path(environment_override).expanduser().resolve()

        if getattr(sys, "frozen", False):
            local_appdata = os.environ.get("LOCALAPPDATA")
            if local_appdata:
                base = Path(local_appdata)
            else:
                base = Path.home() / "AppData" / "Local"
            return (base / "Vision Lab" / "models").resolve()

        return Path(models_dir).expanduser().resolve()

    def _normalise_active_detector_path(
        self,
        value: Optional[str],
    ) -> str:
        """N'accepte qu'un détecteur métier validé dans la bibliothèque utilisateur."""

        if not value:
            return ""

        raw = str(value).strip().replace("\\", "/")
        candidate_path = Path(raw)
        if candidate_path.is_absolute():
            logger.warning("Chemin du détecteur actif absolu refusé : %s", raw)
            return ""

        candidate = (self.user_models_dir / candidate_path).resolve()
        try:
            relative = candidate.relative_to(self.user_models_dir)
        except ValueError:
            logger.warning("Chemin du détecteur actif hors bibliothèque : %s", raw)
            return ""

        if candidate.suffix.lower() != ".onnx" or not candidate.is_file():
            logger.warning("Détecteur actif introuvable ou non ONNX : %s", candidate)
            return ""

        if not self._is_specialized_detector(candidate):
            logger.warning(
                "Détecteur non spécialisé ignoré au démarrage : %s",
                candidate,
            )
            return ""

        return relative.as_posix()

    @staticmethod
    def _is_specialized_detector(path: str | Path) -> bool:
        """Vérifie le manifeste Vision Lab avant toute activation."""

        candidate = Path(path).expanduser().resolve()
        manifest_path = candidate.parent / "visionlab_model.json"
        if not manifest_path.is_file():
            return False

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return False

        if not isinstance(manifest, dict):
            return False

        detector_kind = str(manifest.get("detector_kind", "")).strip().lower()
        return detector_kind in {
            "fish_specialized",
            "waste_specialized",
            "visionlab_specialized",
        }

    def _configured_active_detector_path(self) -> str:
        if not self._active_detector_relpath:
            return ""

        candidate = (
            self.user_models_dir / Path(self._active_detector_relpath)
        ).resolve()
        try:
            candidate.relative_to(self.user_models_dir)
        except ValueError:
            self._active_detector_relpath = ""
            return ""

        if candidate.is_file() and candidate.suffix.lower() == ".onnx":
            return str(candidate)

        logger.warning("Le détecteur actif enregistré n'existe plus : %s", candidate)
        self._active_detector_relpath = ""
        return ""

    def _generic_yolov9t_fallback_path(self) -> str:
        """Retourne le YOLOv9t local comme solution de repli non spécialisée.

        Ce modèle COCO n'est jamais présenté comme un détecteur métier :
        VideoHandler applique ensuite le filtre prudent des classes candidates.
        Aucun téléchargement n'est déclenché ici.
        """
        directory = Path(self.models_dir) / "ultralytics" / "yolov9t"
        model_path = directory / "yolov9t.onnx"
        manifest_path = directory / "visionlab_model.json"
        names_path = directory / "yolov9t.names"

        if not model_path.is_file() or not manifest_path.is_file():
            return ""

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Manifeste YOLOv9t local illisible : %s", manifest_path)
            return ""

        if not isinstance(manifest, dict):
            return ""

        if (
            str(manifest.get("task", "")).strip().lower() != "detect"
            or str(manifest.get("detector_kind", "")).strip().lower()
            != "generic_pretrained"
        ):
            return ""

        if not names_path.is_file():
            logger.warning(
                "YOLOv9t local ignoré : fichier de classes absent (%s).",
                names_path,
            )
            return ""

        return str(model_path)

    def _model_path(self, key: str) -> str:
        # Les versions explicitement activées sont prioritaires sur les poids
        # intégrés. Chaque pipeline conserve sa propre sélection.
        if self.version_store is not None:
            pipeline = "fish" if key in {"dinov2", "fish", "anomaly"} else (
                "waste" if key == "waste_direct" else None
            )
            component = key
            if pipeline:
                try:
                    versioned_path = self.version_store.get_component_path(
                        pipeline, component
                    )
                    if versioned_path is not None:
                        return str(versioned_path)
                except Exception:
                    logger.warning(
                        "Version active ignorée pour %s.", key, exc_info=True
                    )

        if key == "yolo":
            configured = self._configured_active_detector_path()
            if configured:
                return configured

            # Le détecteur spécialisé historique reste prioritaire.
            fish = os.path.join(self.models_dir, "fish_detector.onnx")
            if os.path.isfile(fish):
                return fish

            # Repli local facultatif : YOLOv9t COCO, uniquement comme
            # générateur de propositions pour le mode déchets.
            generic_fallback = self._generic_yolov9t_fallback_path()
            if generic_fallback:
                return generic_fallback

        return os.path.join(self.models_dir, self.MODEL_FILES[key])

    def _detector_is_generic(self, detector_path: str | Path) -> bool:
        """Retourne True pour tout détecteur absent de la liste des modèles métier."""

        path = Path(detector_path).expanduser().resolve()
        if not path.is_file():
            return False
        return not self._is_specialized_detector(path)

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
            self._report(callback, f"Chargement du modèle : {Path(path).name}")

            component = factory(model_path=path)
            if name == "yolo" or key_is_detector(path):
                component.conf_threshold, component.nms_threshold = 0.1, 0.2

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

            self._report(callback, f"Modèle chargé : {Path(path).name}")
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

        # Vérifier l'intégrité de chaque version sélectionnée avant de
        # résoudre les chemins : ne jamais mélanger une version et le bundle.
        if self.version_store is not None:
            selected = self.version_store.get_selection()
            valid_selection = dict(selected)
            for pipeline, version in selected.items():
                try:
                    manifest = self.version_store.read_manifest(pipeline, version)
                    directory = self.version_store.version_dir(pipeline, version)
                    declared_files = manifest.get(
                        "files", list(manifest["components"].values())
                    )
                    if any(
                        not (directory / filename).is_file()
                        for filename in declared_files
                    ):
                        valid_selection.pop(pipeline, None)
                except Exception:
                    valid_selection.pop(pipeline, None)
            if valid_selection != selected:
                logger.warning(
                    "Versions locales incomplètes désactivées : %s",
                    sorted(set(selected) - set(valid_selection)),
                )
                self.version_store.restore_selection(valid_selection)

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
        versioned_names = None
        if self.version_store is not None:
            try:
                versioned_names = self.version_store.get_component_path(
                    "fish", "fish_labels"
                )
            except Exception:
                logger.warning(
                    "Fichier d'étiquettes de la version poissons indisponible.",
                    exc_info=True,
                )
        names_file = str(
            versioned_names
            if versioned_names is not None
            else Path(self.models_dir) / "classifier_fish.names"
        )
        classifier = self.get_classifier("fish")
        self.species_names_loaded = False
        try:
            if not os.path.isfile(names_file):
                raise FileNotFoundError(
                    f"Fichier d'étiquettes absent : {names_file}"
                )
            with open(names_file, encoding="utf-8") as handle:
                class_names = [
                    line.strip()
                    for line in handle
                    if line.strip()
                ]
            if not class_names:
                raise ValueError("Le fichier d'étiquettes est vide.")
            if classifier is None or getattr(classifier, "session", None) is None:
                raise RuntimeError("Le classifieur poissons n'est pas chargé.")

            outputs = classifier.session.get_outputs()
            output_shape = outputs[0].shape if outputs else ()
            expected_classes = (
                output_shape[-1]
                if output_shape and isinstance(output_shape[-1], int)
                else None
            )
            if expected_classes is not None and len(class_names) != expected_classes:
                raise ValueError(
                    "Le nombre d'étiquettes ne correspond pas à la sortie du modèle "
                    f"({len(class_names)} noms pour {expected_classes} classes)."
                )

            classifier.set_class_names(class_names)
            self.species_names_loaded = True
            self.errors.pop("fish_labels", None)
        except Exception as exc:
            self.unavailable.append("fish_labels")
            self._record_error("fish_labels", exc)

        # Les poids génériques sont filtrés avant le classifieur métier.
        self.generic_detector = self._detector_is_generic(
            self.get_active_detector_path()
        )
        fish_pipeline_ok = (
            self.states["dinov2"]
            and self.states["fish"]
            and self.species_names_loaded
        )

        waste_pipeline_ok = self.states["waste_direct"]

        # Si une version sélectionnée ne se charge plus (fichier altéré,
        # runtime incompatible, matériel modifié), revenir aux modèles
        # intégrés sans laisser une sélection cassée persistante.
        if self.version_store is not None and not self._version_fallback_in_progress:
            selected = self.version_store.get_selection()
            fallback = dict(selected)
            if "fish" in selected and not fish_pipeline_ok:
                fallback.pop("fish", None)
            if "waste" in selected and not waste_pipeline_ok:
                fallback.pop("waste", None)
            if fallback != selected:
                logger.warning(
                    "Une version sélectionnée est inutilisable ; retour au modèle intégré : %s",
                    sorted(set(selected) - set(fallback)),
                )
                self._version_fallback_in_progress = True
                try:
                    self.version_store.restore_selection(fallback)
                    return self.load_models(
                        use_gpu=use_gpu,
                        status_callback=status_callback,
                    )
                finally:
                    self._version_fallback_in_progress = False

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

    def get_active_detector_relative_path(self) -> str:
        """Chemin relatif persistant du détecteur utilisateur actuellement sélectionné."""
        return self._active_detector_relpath

    def get_active_detector_path(self) -> str:
        """Chemin ONNX du détecteur actif ou du modèle local de secours."""
        if self.yolo_detector is not None:
            loaded_path = getattr(self.yolo_detector, "model_path", None)
            if loaded_path:
                return str(loaded_path)
        configured = self._configured_active_detector_path()
        candidate = configured or self._model_path("yolo")
        return candidate if candidate and Path(candidate).is_file() else ""

    def get_active_detector_name(self) -> str:
        path = self.get_active_detector_path()
        return Path(path).stem if path else "Aucun détecteur"

    def activate_detector(
        self,
        model_path: str | Path,
        use_gpu: Optional[bool] = None,
    ) -> bool:
        """Charge et vérifie un ONNX avant de remplacer le détecteur actif.

        Le détecteur courant reste en service si le nouveau modèle échoue.
        Seuls les ONNX installés dans le dossier de modèles utilisateur sont
        activables par cette méthode.
        """

        candidate = Path(model_path).expanduser().resolve()
        try:
            relative = candidate.relative_to(self.user_models_dir)
        except ValueError:
            self.errors["yolo"] = (
                "Le détecteur doit se trouver dans la bibliothèque locale de Vision Lab."
            )
            return False

        if candidate.suffix.lower() != ".onnx" or not candidate.is_file():
            self.errors["yolo"] = "Le détecteur doit être un fichier ONNX existant."
            return False

        if not self._is_specialized_detector(candidate):
            self.errors["yolo"] = (
                "Activation refusée : seuls les détecteurs spécialisés publiés "
                "avec un manifeste Vision Lab valide sont autorisés."
            )
            return False

        from fishid.core.object_detector_yolov8 import YOLOv8Detector

        gpu = self._use_gpu if use_gpu is None else bool(use_gpu)
        new_detector = None
        try:
            new_detector = YOLOv8Detector(model_path=str(candidate))
            new_detector.conf_threshold = 0.1
            new_detector.nms_threshold = 0.2
            if new_detector.load_model(use_gpu=gpu) is not True:
                raise RuntimeError("ONNX Runtime n'a pas confirmé le chargement.")
            if getattr(new_detector, "session", None) is None:
                raise RuntimeError("Le détecteur n'a pas créé de session ONNX Runtime.")

        except Exception as exc:
            if new_detector is not None:
                unload = getattr(new_detector, "unload_model", None)
                if callable(unload):
                    try:
                        unload()
                    except Exception:
                        logger.exception("Erreur pendant le nettoyage du nouveau détecteur.")
            self.errors["yolo"] = str(exc)
            logger.exception("Activation du détecteur refusée : %s", candidate)
            return False

        previous_detector = self.yolo_detector
        self.yolo_detector = new_detector
        self.states["yolo"] = True
        self.errors.pop("yolo", None)
        self._active_detector_relpath = relative.as_posix()
        self._use_gpu = gpu
        self.generic_detector = self._detector_is_generic(candidate)

        if previous_detector is not None and previous_detector is not new_detector:
            unload = getattr(previous_detector, "unload_model", None)
            if callable(unload):
                try:
                    unload()
                except Exception:
                    logger.exception("Impossible de libérer l'ancien détecteur YOLO.")

        return True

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
