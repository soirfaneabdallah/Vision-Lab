"""Classifieur ONNX direct pour les crops de déchets.

La configuration JSON adjacente au modèle est la source de vérité lorsqu'une
valeur est renseignée. Les champs historiques inconnus restent compatibles :
aucune normalisation ni activation n'est inventée.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort

logger = logging.getLogger(__name__)


class DirectClassifier:
    """Classifieur ONNX image ou features, configuré par son fichier JSON."""

    DEFAULT_CLASSES = ["Canette", "Organique", "Plastique", "Textile", "Verre"]

    def __init__(self, model_path: str, config_path: str | None = None):
        self.model_path = str(model_path)
        self.config_path = str(
            config_path or Path(self.model_path).with_suffix(".json")
        )
        self.session = None
        self.input_name = None
        self.output_name = None
        self.class_names = list(self.DEFAULT_CLASSES)
        self.imgsz = 224
        self.input_type = None
        self.input_format = None
        self.input_dtype = np.float32
        self.color_space = "RGB"
        self.normalization: dict[str, Any] = {"type": "unknown", "range": "unknown"}
        self.output_activation = "unknown"
        self.config: dict[str, Any] = {}

    @staticmethod
    def _known_dim(value: Any) -> int | None:
        return value if isinstance(value, int) and value > 0 else None

    def _load_config(self) -> None:
        """Charge et valide le contrat JSON sans supposer les champs inconnus."""
        path = Path(self.config_path)
        if not path.is_file():
            logger.warning(
                "Configuration du classifieur absente (%s) : mode de compatibilité.",
                path,
            )
            return

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Configuration JSON illisible : {path} ({exc})") from exc

        if not isinstance(data, dict):
            raise ValueError("La configuration du classifieur doit être un objet JSON.")

        if data.get("task") not in (None, "image_classification"):
            raise ValueError(f"Tâche ONNX non prise en charge : {data.get('task')!r}")

        classes = data.get("classes")
        if classes is not None:
            if (
                not isinstance(classes, list)
                or not classes
                or any(not isinstance(name, str) or not name.strip() for name in classes)
            ):
                raise ValueError("Le champ 'classes' doit être une liste de noms non vides.")
            self.class_names = [name.strip() for name in classes]

        input_config = data.get("input", {})
        output_config = data.get("output", {})
        if not isinstance(input_config, dict) or not isinstance(output_config, dict):
            raise ValueError("Les sections 'input' et 'output' doivent être des objets.")

        self.config = data
        self.color_space = str(input_config.get("color_space", "RGB")).upper()
        if self.color_space not in ("RGB", "BGR", "GRAY"):
            raise ValueError(f"Espace couleur non pris en charge : {self.color_space}")

        dtype = str(input_config.get("dtype", "float32")).lower()
        dtype_map = {"float32": np.float32, "float": np.float32}
        if dtype not in dtype_map:
            raise ValueError(f"Type d'entrée non pris en charge : {dtype}")
        self.input_dtype = dtype_map[dtype]

        normalization = input_config.get("normalization", {})
        if normalization is None:
            normalization = {}
        if not isinstance(normalization, dict):
            raise ValueError("'input.normalization' doit être un objet JSON.")
        self.normalization = normalization
        self.output_activation = str(
            output_config.get("activation", "unknown")
        ).strip().lower()

        shape = input_config.get("shape")
        layout = str(input_config.get("layout", "")).upper()
        if shape is not None:
            if not isinstance(shape, list) or len(shape) not in (2, 4):
                raise ValueError("'input.shape' doit être une liste de rang 2 ou 4.")
            if layout and layout not in ("NHWC", "NCHW"):
                raise ValueError(f"Disposition d'entrée inconnue : {layout}")
            if len(shape) == 4 and layout:
                h_index, w_index = ((1, 2) if layout == "NHWC" else (2, 3))
                height = self._known_dim(shape[h_index])
                width = self._known_dim(shape[w_index])
                if height and width and height != width:
                    raise ValueError("Le classifieur actuel exige une entrée carrée.")
                if height and width:
                    self.imgsz = height

    def load_model(self, use_gpu: bool = False) -> bool:
        providers = (
            ["CUDAExecutionProvider", "CPUExecutionProvider"]
            if use_gpu else ["CPUExecutionProvider"]
        )
        try:
            self._load_config()
            try:
                self.session = ort.InferenceSession(
                    self.model_path,
                    providers=providers,
                )
            except Exception:
                if not use_gpu:
                    raise
                logger.warning(
                    "Chargement GPU du classifieur impossible ; nouvelle tentative CPU : %s",
                    self.model_path,
                    exc_info=True,
                )
                self.session = ort.InferenceSession(
                    self.model_path,
                    providers=["CPUExecutionProvider"],
                )

            inputs = self.session.get_inputs()
            outputs = self.session.get_outputs()
            if len(inputs) != 1:
                raise ValueError(
                    f"Le modèle doit exposer une seule entrée, reçu : {len(inputs)}."
                )
            if not outputs:
                raise ValueError("Le modèle ONNX ne déclare aucune sortie.")

            model_input = inputs[0]
            model_output = next(
                (item for item in outputs if item.name == self.config.get("output", {}).get("name")),
                outputs[0],
            )
            self.input_name = model_input.name
            self.output_name = model_output.name

            input_shape = model_input.shape
            if len(input_shape) == 2:
                self.input_type = "features"
                self.input_format = None
            elif len(input_shape) == 4:
                self.input_type = "image"
                configured_layout = str(
                    self.config.get("input", {}).get("layout", "")
                ).upper()
                if configured_layout:
                    self.input_format = configured_layout
                else:
                    channel_first = self._known_dim(input_shape[1]) == 3
                    channel_last = self._known_dim(input_shape[3]) == 3
                    if channel_first == channel_last:
                        raise ValueError(
                            "Disposition ONNX ambiguë : NHWC/NCHW non déterminable."
                        )
                    self.input_format = "NCHW" if channel_first else "NHWC"

                channel_index = 1 if self.input_format == "NCHW" else 3
                channels = self._known_dim(input_shape[channel_index])
                if channels not in (None, 3):
                    raise ValueError(
                        f"Le modèle attend {channels} canaux, le prétraitement en fournit 3."
                    )

                spatial_indices = (2, 3) if self.input_format == "NCHW" else (1, 2)
                dimensions = [
                    self._known_dim(input_shape[index]) for index in spatial_indices
                ]
                if all(dimensions):
                    if dimensions[0] != dimensions[1]:
                        raise ValueError("Le modèle ONNX attend une image non carrée.")
                    self.imgsz = dimensions[0]
            else:
                raise ValueError(
                    f"Rang d'entrée ONNX non pris en charge : {len(input_shape)}."
                )

            expected_classes = self.config.get("output", {}).get("classes")
            output_shape = model_output.shape
            output_count = (
                self._known_dim(output_shape[-1])
                if output_shape else None
            )
            if expected_classes is not None and output_count is not None:
                if int(expected_classes) != output_count:
                    raise ValueError(
                        "Le nombre de sorties ONNX ne correspond pas à la configuration "
                        f"({output_count} != {expected_classes})."
                    )
            if output_count is not None and output_count != len(self.class_names):
                raise ValueError(
                    "Le nombre de classes du JSON ne correspond pas à la sortie ONNX "
                    f"({len(self.class_names)} noms pour {output_count} scores)."
                )

            if self.color_space == "GRAY":
                raise ValueError(
                    "Le prétraitement en niveaux de gris n'est pas encore pris en charge."
                )

            logger.info(
                "Classifieur direct chargé : %s | entrée=%s %s | classes=%d",
                self.model_path, self.input_format or "features",
                input_shape, len(self.class_names),
            )
            return True

        except Exception:
            logger.exception("Échec du chargement du classifieur direct : %s", self.model_path)
            self.session = None
            self.input_name = None
            self.output_name = None
            self.input_type = None
            self.input_format = None
            return False

    def set_class_names(self, names: list):
        if not isinstance(names, list) or not names:
            raise ValueError("La liste des classes ne peut pas être vide.")
        self.class_names = list(names)

    def _apply_normalization(self, image: np.ndarray) -> np.ndarray:
        """Applique seulement une normalisation explicitement déclarée."""
        kind = str(self.normalization.get("type", "unknown")).strip().lower()
        value = image.astype(self.input_dtype, copy=False)

        if kind in ("", "unknown", "none", "identity", "raw"):
            if kind in ("", "unknown"):
                logger.warning(
                    "Normalisation inconnue dans %s : conservation de l'échelle 0-255 "
                    "pour préserver le comportement historique.",
                    self.config_path,
                )
            return value
        if kind in ("rescale_0_1", "divide_by_255", "zero_one", "0_1"):
            return value / self.input_dtype(255.0)
        if kind in ("minus1_1", "minus_1_1", "normalize_minus1_1"):
            return value / self.input_dtype(127.5) - self.input_dtype(1.0)
        if kind in ("standardize", "mean_std"):
            mean = self.normalization.get("mean")
            std = self.normalization.get("std")
            if not isinstance(mean, list) or not isinstance(std, list) or len(mean) != 3 or len(std) != 3:
                raise ValueError(
                    "La normalisation mean_std exige trois valeurs 'mean' et 'std'."
                )
            mean_array = np.asarray(mean, dtype=self.input_dtype).reshape(1, 1, 3)
            std_array = np.asarray(std, dtype=self.input_dtype).reshape(1, 1, 3)
            if np.any(std_array == 0):
                raise ValueError("Les écarts-types de normalisation ne peuvent pas être nuls.")
            return (value / self.input_dtype(255.0) - mean_array) / std_array

        raise ValueError(f"Type de normalisation non pris en charge : {kind}")

    def _preprocess_image(self, image: np.ndarray) -> np.ndarray:
        if not isinstance(image, np.ndarray) or image.size == 0:
            raise ValueError("L'image à classifier est vide ou invalide.")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(
                f"Une image BGR à trois canaux est attendue, reçu : {image.shape}."
            )

        resized = cv2.resize(image, (self.imgsz, self.imgsz))
        if self.color_space == "RGB":
            resized = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)

        processed = self._apply_normalization(resized)
        if self.input_format == "NCHW":
            processed = np.transpose(processed, (2, 0, 1))
        return np.expand_dims(processed, axis=0).astype(self.input_dtype, copy=False)

    @staticmethod
    def _to_probabilities(scores: np.ndarray, activation: str) -> np.ndarray:
        values = np.asarray(scores, dtype=np.float64).reshape(-1)
        if values.size == 0 or not np.all(np.isfinite(values)):
            raise ValueError("La sortie du modèle contient des scores invalides.")

        if activation == "softmax":
            shifted = values - np.max(values)
            exp_values = np.exp(shifted)
            return exp_values / exp_values.sum()

        if activation in ("sigmoid", "logistic"):
            return 1.0 / (1.0 + np.exp(-np.clip(values, -80.0, 80.0)))

        if activation in ("probabilities", "probability", "softmax_output"):
            if np.any(values < 0.0) or np.any(values > 1.0):
                raise ValueError("La sortie déclarée comme probabilités est hors de [0, 1].")
            total = float(values.sum())
            if total <= 0.0:
                raise ValueError("La somme des probabilités est nulle.")
            return values / total

        # Le JSON actuel indique activation='unknown'. On conserve une sortie
        # déjà normalisée ; sinon on traite les valeurs comme des logits.
        if np.all(values >= 0.0) and np.all(values <= 1.0):
            total = float(values.sum())
            if np.isclose(total, 1.0, atol=1e-3):
                return values / total

        shifted = values - np.max(values)
        exp_values = np.exp(shifted)
        return exp_values / exp_values.sum()

    def _build_result(self, output: np.ndarray) -> dict:
        scores = np.asarray(output)
        if scores.ndim == 0:
            raise ValueError("La sortie du classifieur est scalaire.")
        scores = scores.reshape(-1)
        if scores.size != len(self.class_names):
            raise ValueError(
                f"Le modèle a renvoyé {scores.size} scores pour "
                f"{len(self.class_names)} classes."
            )

        probabilities = self._to_probabilities(scores, self.output_activation)
        class_id = int(np.argmax(probabilities))
        return {
            "class_name": self.class_names[class_id],
            "class_id": class_id,
            "confidence": float(probabilities[class_id]),
            "all_probs": probabilities.astype(np.float32).tolist(),
        }

    def classify_image(self, image: np.ndarray) -> dict | None:
        if self.session is None:
            return None
        if self.input_type != "image":
            raise ValueError(
                "Ce modèle attend des features, pas une image. "
                "Utilisez classify_from_features()."
            )
        batch = self._preprocess_image(image)
        outputs = self.session.run([self.output_name], {self.input_name: batch})
        return self._build_result(outputs[0])

    def classify_from_features(self, features: np.ndarray) -> dict | None:
        if self.session is None or features is None:
            return None
        if self.input_type != "features":
            raise ValueError(
                "Ce modèle attend une image, pas des features. "
                "Utilisez classify_image()."
            )
        values = np.asarray(features, dtype=self.input_dtype).reshape(1, -1)
        outputs = self.session.run([self.output_name], {self.input_name: values})
        return self._build_result(outputs[0])

    def unload_model(self):
        self.session = None
        self.input_name = None
        self.output_name = None
        self.input_type = None
        self.input_format = None
