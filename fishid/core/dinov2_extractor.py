
"""Extracteur de caractéristiques visuelles DINOv2 avec ONNX Runtime."""

from __future__ import annotations

import logging
from typing import Optional

import cv2
import numpy as np
import onnxruntime as ort
from PySide6.QtCore import QObject, Signal


LOGGER = logging.getLogger(__name__)


class DINOv2Extractor(QObject):
    """Extrait des représentations visuelles à partir d'images BGR."""

    model_loaded = Signal(bool)
    status_message = Signal(str)
    error_occurred = Signal(str)

    def __init__(
        self,
        model_path: str = "models/dinov2_backbone.onnx"
    ):
        super().__init__()

        self.model_path = model_path
        self.session = None
        self.input_name = None
        self.output_name = None

        self.input_width = 224
        self.input_height = 224
        self.feature_dim = 384

        self.input_layout = "NCHW"
        self.output_strategy = None

        self.mean = np.array(
            [0.485, 0.456, 0.406],
            dtype=np.float32
        ).reshape(1, 1, 3)

        self.std = np.array(
            [0.229, 0.224, 0.225],
            dtype=np.float32
        ).reshape(1, 1, 3)

    @staticmethod
    def _dimension(value, fallback):
        if isinstance(value, int) and value > 0:
            return value
        return fallback

    def _inspect_input(self):
        inputs = self.session.get_inputs()

        if not inputs:
            raise RuntimeError("Le modèle ONNX ne possède aucune entrée.")

        model_input = inputs[0]
        self.input_name = model_input.name

        shape = model_input.shape

        if len(shape) != 4:
            raise RuntimeError(
                f"Entrée DINOv2 inattendue : {shape}. "
                "Une entrée image à quatre dimensions est attendue."
            )

        # Détection NCHW / NHWC.
        if shape[1] == 3:
            self.input_layout = "NCHW"
            self.input_height = self._dimension(shape[2], 224)
            self.input_width = self._dimension(shape[3], 224)

        elif shape[3] == 3:
            self.input_layout = "NHWC"
            self.input_height = self._dimension(shape[1], 224)
            self.input_width = self._dimension(shape[2], 224)

        else:
            raise RuntimeError(
                f"Format d'entrée image non reconnu : {shape}"
            )

        if model_input.type not in (
            "tensor(float)",
            "tensor(float16)"
        ):
            raise RuntimeError(
                f"Type d'entrée non pris en charge : {model_input.type}"
            )

    def _inspect_outputs(self):
        outputs = self.session.get_outputs()

        if not outputs:
            raise RuntimeError(
                "Le modèle DINOv2 ne possède aucune sortie."
            )

        # Préférence pour une sortie vectorielle de type (1, D).
        vector_outputs = []

        # Sinon, recherche d'une sortie de tokens (1, N, D).
        token_outputs = []

        for output in outputs:
            shape = output.shape

            if len(shape) == 2:
                dim = self._dimension(shape[-1], None)
                if dim:
                    vector_outputs.append((output, dim))

            elif len(shape) == 3:
                dim = self._dimension(shape[-1], None)
                if dim:
                    token_outputs.append((output, dim))

        if vector_outputs:
            selected, dimension = vector_outputs[0]
            self.output_name = selected.name
            self.feature_dim = dimension
            self.output_strategy = "vector"

        elif token_outputs:
            selected, dimension = token_outputs[0]
            self.output_name = selected.name
            self.feature_dim = dimension
            self.output_strategy = "cls_token"

        else:
            raise RuntimeError(
                "Aucune sortie DINOv2 exploitable trouvée. "
                "Sorties disponibles : "
                + str([(o.name, o.shape) for o in outputs])
            )

        LOGGER.info(
            "DINOv2 : sortie=%s, stratégie=%s, dimension=%d",
            self.output_name,
            self.output_strategy,
            self.feature_dim
        )

    def load_model(self, use_gpu: bool = False) -> bool:
        """Charge le modèle ONNX avec fallback CPU."""

        self.unload_model()

        providers = (
            ["CUDAExecutionProvider", "CPUExecutionProvider"]
            if use_gpu
            else ["CPUExecutionProvider"]
        )

        try:
            self.session = ort.InferenceSession(
                self.model_path,
                providers=providers
            )

            self._inspect_input()
            self._inspect_outputs()

            active_providers = self.session.get_providers()

            self.status_message.emit(
                f"DINOv2 chargé : {self.feature_dim} dimensions "
                f"({active_providers[0]})."
            )
            self.model_loaded.emit(True)

            return True

        except Exception as exc:
            LOGGER.exception("Erreur de chargement DINOv2")

            self.unload_model()

            if use_gpu:
                self.error_occurred.emit(
                    f"Chargement GPU impossible : {exc}. "
                    "Nouvelle tentative sur CPU."
                )
                return self.load_model(use_gpu=False)

            self.error_occurred.emit(
                f"Erreur DINOv2 : {exc}"
            )
            self.model_loaded.emit(False)

            return False

    def _preprocess(self, image: np.ndarray) -> np.ndarray:
        if image is None:
            raise ValueError("Image absente.")

        if not isinstance(image, np.ndarray):
            raise TypeError("L'image doit être un tableau NumPy.")

        if image.size == 0:
            raise ValueError("Image vide.")

        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(
                f"Image BGR invalide : forme {image.shape}"
            )

        image = cv2.resize(
            image,
            (self.input_width, self.input_height),
            interpolation=cv2.INTER_LINEAR
        )

        image = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2RGB
        )

        image = image.astype(np.float32) / 255.0

        image = (image - self.mean) / self.std

        if self.input_layout == "NCHW":
            image = np.transpose(image, (2, 0, 1))

        image = np.expand_dims(image, axis=0)

        return np.ascontiguousarray(image, dtype=np.float32)

    def extract_features(self, image: np.ndarray) -> Optional[np.ndarray]:
        """Extrait un vecteur de caractéristiques pour une image."""

        if self.session is None:
            self.error_occurred.emit(
                "DINOv2 n'est pas chargé."
            )
            return None

        try:
            tensor = self._preprocess(image)

            outputs = self.session.run(
                [self.output_name],
                {self.input_name: tensor}
            )

            features = np.asarray(
                outputs[0],
                dtype=np.float32
            )

            if self.output_strategy == "vector":
                features = features.reshape(
                    features.shape[0], -1
                )[0]

            elif self.output_strategy == "cls_token":
                if features.ndim != 3:
                    raise RuntimeError(
                        "La sortie de tokens n'a pas trois dimensions."
                    )

                # Premier token : représentation CLS.
                features = features[0, 0, :]

            features = np.asarray(
                features,
                dtype=np.float32
            ).reshape(-1)

            if features.size != self.feature_dim:
                raise RuntimeError(
                    f"Dimension incorrecte : {features.size}, "
                    f"attendu : {self.feature_dim}."
                )

            if not np.all(np.isfinite(features)):
                raise RuntimeError(
                    "La représentation contient des valeurs NaN ou infinies."
                )

            return features

        except Exception as exc:
            LOGGER.exception("Erreur extraction DINOv2")
            self.error_occurred.emit(
                f"Erreur extraction : {exc}"
            )
            return None

    def extract_features_batch(
        self,
        images: list
    ) -> Optional[np.ndarray]:
        """Extrait les caractéristiques d'une liste d'images."""

        if not images:
            return None

        features_list = []

        for image in images:
            features = self.extract_features(image)

            if features is not None:
                features_list.append(features)

        if not features_list:
            return None

        return np.stack(features_list, axis=0)

    def unload_model(self):
        """Libère la session ONNX."""

        self.session = None
        self.input_name = None
        self.output_name = None
        self.output_strategy = None
