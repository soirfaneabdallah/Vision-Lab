
"""Détecteur d'objets YOLO au format ONNX."""

from __future__ import annotations

import logging
import os
from typing import Optional

import cv2
import numpy as np
import onnxruntime as ort
from PySide6.QtCore import QObject, Signal


LOGGER = logging.getLogger(__name__)


class YOLOv8Detector(QObject):

    model_loaded = Signal(bool)
    status_message = Signal(str)
    error_occurred = Signal(str)

    def __init__(
        self,
        model_path: str = "models/yolov8n.onnx",
        conf_threshold: float = 0.2,
        nms_threshold: float = 0.1
    ):
        super().__init__()

        self.model_path = model_path
        self.conf_threshold = conf_threshold
        self.nms_threshold = nms_threshold

        self.session = None
        self.input_name = None

        self.input_width = 640
        self.input_height = 640
        self.input_layout = "NCHW"

        self.class_names = []
        self.num_classes = None
        self.output_format = None

        self._load_names()

    @staticmethod
    def _dimension(value, fallback):
        if isinstance(value, int) and value > 0:
            return value
        return fallback

    def _load_names(self):
        """Charge les noms de classes à côté du modèle ou du projet."""

        candidates = [
            os.path.splitext(os.path.abspath(self.model_path))[0] + ".names",
            os.path.join(
                os.path.dirname(os.path.abspath(self.model_path)),
                "coco.names"
            ),
            os.path.join("models", "coco.names"),
        ]

        for filename in candidates:
            if os.path.isfile(filename):
                try:
                    with open(
                        filename,
                        "r",
                        encoding="utf-8"
                    ) as file:
                        names = [
                            line.strip()
                            for line in file
                            if line.strip()
                        ]

                    if names:
                        self.class_names = names
                        return

                except OSError:
                    LOGGER.exception(
                        "Impossible de lire %s", filename
                    )

        if not self.class_names:
            self.class_names = [str(i) for i in range(80)]

    def _inspect_input(self):
        inputs = self.session.get_inputs()

        if not inputs:
            raise RuntimeError(
                "Le modèle YOLO ne possède aucune entrée."
            )

        model_input = inputs[0]
        self.input_name = model_input.name

        shape = model_input.shape

        if len(shape) != 4:
            raise RuntimeError(
                f"Entrée YOLO non reconnue : {shape}"
            )

        if shape[1] == 3:
            self.input_layout = "NCHW"
            self.input_height = self._dimension(shape[2], 640)
            self.input_width = self._dimension(shape[3], 640)

        elif shape[3] == 3:
            self.input_layout = "NHWC"
            self.input_height = self._dimension(shape[1], 640)
            self.input_width = self._dimension(shape[2], 640)

        else:
            raise RuntimeError(
                f"Format d'entrée YOLO inconnu : {shape}"
            )

        if model_input.type not in (
            "tensor(float)",
            "tensor(float16)"
        ):
            raise RuntimeError(
                f"Type d'entrée YOLO non pris en charge : "
                f"{model_input.type}"
            )

    def load_model(self, use_gpu: bool = False) -> bool:
        """Charge le modèle ONNX, avec fallback CPU."""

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

            self.status_message.emit(
                f"YOLO chargé : {self.model_path}"
            )
            self.model_loaded.emit(True)

            return True

        except Exception as exc:
            LOGGER.exception("Erreur chargement YOLO")
            self.unload_model()

            if use_gpu:
                self.error_occurred.emit(
                    f"Chargement GPU impossible : {exc}. "
                    "Nouvelle tentative CPU."
                )
                return self.load_model(use_gpu=False)

            self.error_occurred.emit(
                f"Erreur chargement YOLO : {exc}"
            )
            self.model_loaded.emit(False)

            return False

    def _preprocess(self, frame: np.ndarray):
        """Redimensionne avec conservation du ratio et padding."""

        if frame is None or not isinstance(frame, np.ndarray):
            raise ValueError("Image invalide.")

        if frame.size == 0:
            raise ValueError("Image vide.")

        if frame.ndim != 3 or frame.shape[2] != 3:
            raise ValueError(
                f"Image BGR invalide : {frame.shape}"
            )

        original_height, original_width = frame.shape[:2]

        scale = min(
            self.input_width / original_width,
            self.input_height / original_height
        )

        resized_width = int(round(original_width * scale))
        resized_height = int(round(original_height * scale))

        resized = cv2.resize(
            frame,
            (resized_width, resized_height),
            interpolation=cv2.INTER_LINEAR
        )

        canvas = np.full(
            (self.input_height, self.input_width, 3),
            114,
            dtype=np.uint8
        )

        pad_x = (self.input_width - resized_width) // 2
        pad_y = (self.input_height - resized_height) // 2

        canvas[
            pad_y:pad_y + resized_height,
            pad_x:pad_x + resized_width
        ] = resized

        image = cv2.cvtColor(
            canvas,
            cv2.COLOR_BGR2RGB
        )

        image = image.astype(np.float32) / 255.0

        if self.input_layout == "NCHW":
            image = np.transpose(image, (2, 0, 1))

        image = np.expand_dims(image, axis=0)

        image = np.ascontiguousarray(
            image,
            dtype=np.float32
        )

        transform = {
            "scale": scale,
            "pad_x": pad_x,
            "pad_y": pad_y,
            "original_width": original_width,
            "original_height": original_height,
        }

        return image, transform

    @staticmethod
    def _normalize_prediction_shape(prediction):
        """Convertit une sortie brute en matrice (N, C)."""

        prediction = np.asarray(prediction)

        if prediction.ndim == 3:
            prediction = prediction[0]

        if prediction.ndim != 2:
            raise RuntimeError(
                f"Forme de prédiction YOLO inattendue : "
                f"{prediction.shape}"
            )

        # Les sorties brutes YOLO sont fréquemment (84, N).
        # On les transpose uniquement si le premier axe
        # ressemble à un nombre de canaux.
        if (
            prediction.shape[0] < prediction.shape[1]
            and prediction.shape[0] <= 512
        ):
            prediction = prediction.T

        return prediction

    def _decode_end_to_end(self, prediction, transform):
        """Décode une sortie finale [x1, y1, x2, y2, score, classe]."""

        detections = []

        prediction = np.asarray(prediction)

        if prediction.ndim == 3:
            prediction = prediction[0]

        if prediction.ndim != 2 or prediction.shape[1] < 6:
            raise RuntimeError(
                "Sortie YOLO end-to-end non reconnue."
            )

        for row in prediction:
            x1, y1, x2, y2, score, class_id = row[:6]

            score = float(score)

            if not np.isfinite(score) or score < self.conf_threshold:
                continue

            class_id = int(class_id)

            if class_id < 0:
                continue

            # Certaines exportations fournissent des coordonnées normalisées.
            if max(abs(x1), abs(y1), abs(x2), abs(y2)) <= 1.5:
                x1 *= self.input_width
                x2 *= self.input_width
                y1 *= self.input_height
                y2 *= self.input_height

            detections.append(
                self._make_detection(
                    x1, y1, x2, y2, score, class_id, transform
                )
            )

        return detections

    def _make_detection(
        self,
        x1,
        y1,
        x2,
        y2,
        score,
        class_id,
        transform
    ):
        """Retire le padding et ramène les coordonnées à l'image originale."""

        scale = transform["scale"]
        pad_x = transform["pad_x"]
        pad_y = transform["pad_y"]

        x1 = (float(x1) - pad_x) / scale
        y1 = (float(y1) - pad_y) / scale
        x2 = (float(x2) - pad_x) / scale
        y2 = (float(y2) - pad_y) / scale

        width = transform["original_width"]
        height = transform["original_height"]

        x1 = int(np.clip(round(x1), 0, width))
        y1 = int(np.clip(round(y1), 0, height))
        x2 = int(np.clip(round(x2), 0, width))
        y2 = int(np.clip(round(y2), 0, height))

        return {
            "bbox": [x1, y1, x2, y2],
            "confidence": float(score),
            "class_id": int(class_id),
            "class_name": (
                self.class_names[class_id]
                if class_id < len(self.class_names)
                else f"cls_{class_id}"
            )
        }

    def _decode_raw(self, prediction, transform):
        """Décode les prédictions brutes YOLOv8 ou YOLOv5."""

        prediction = self._normalize_prediction_shape(prediction)

        if prediction.shape[1] < 5:
            raise RuntimeError(
                f"Nombre de canaux YOLO insuffisant : "
                f"{prediction.shape[1]}"
            )

        # 84 = 4 coordonnées + 80 scores de classes (YOLOv8 COCO).
        # 85 = 4 coordonnées + objectness + 80 scores (YOLOv5).
        has_objectness = prediction.shape[1] == 85

        if has_objectness:
            class_scores = prediction[:, 5:] * prediction[:, 4:5]
        else:
            class_scores = prediction[:, 4:]

        class_ids = np.argmax(class_scores, axis=1)
        confidences = class_scores[
            np.arange(len(class_scores)),
            class_ids
        ]

        boxes = []
        scores = []
        ids = []

        for index, confidence in enumerate(confidences):
            confidence = float(confidence)

            if (
                not np.isfinite(confidence)
                or confidence < self.conf_threshold
            ):
                continue

            xc, yc, width, height = prediction[index, :4]

            if not np.all(
                np.isfinite([xc, yc, width, height])
            ):
                continue

            # Les sorties YOLO brutes sont généralement en pixels
            # dans le repère de l'image d'entrée.
            if max(abs(xc), abs(yc), abs(width), abs(height)) <= 1.5:
                xc *= self.input_width
                width *= self.input_width
                yc *= self.input_height
                height *= self.input_height

            x1 = xc - width / 2
            y1 = yc - height / 2
            x2 = xc + width / 2
            y2 = yc + height / 2

            boxes.append(
                self._make_detection(
                    x1, y1, x2, y2,
                    confidence,
                    int(class_ids[index]),
                    transform
                )
            )

            scores.append(confidence)
            ids.append(int(class_ids[index]))

        if not boxes:
            return []

        # NMS séparée par classe afin d'éviter qu'une classe
        # supprime une détection d'une autre classe.
        selected = []

        for class_id in set(ids):
            class_indices = [
                i for i, value in enumerate(ids)
                if value == class_id
            ]

            rects = []
            class_scores = []

            for i in class_indices:
                x1, y1, x2, y2 = boxes[i]["bbox"]

                # OpenCV attend [x, y, largeur, hauteur].
                rects.append([
                    x1,
                    y1,
                    max(0, x2 - x1),
                    max(0, y2 - y1)
                ])
                class_scores.append(scores[i])

            keep = cv2.dnn.NMSBoxes(
                rects,
                class_scores,
                self.conf_threshold,
                self.nms_threshold
            )

            if len(keep) > 0:
                for local_index in np.asarray(keep).flatten():
                    selected.append(
                        boxes[class_indices[int(local_index)]]
                    )

        return selected

    def detect_objects(self, frame: np.ndarray) -> list:
        """Détecte les objets présents dans une image BGR."""

        if frame is None or self.session is None:
            return []

        try:
            tensor, transform = self._preprocess(frame)

            output_names = [
                output.name
                for output in self.session.get_outputs()
            ]

            outputs = self.session.run(
                output_names,
                {self.input_name: tensor}
            )

            if not outputs:
                return []

            prediction = outputs[0]

            array = np.asarray(prediction)

            # Format end-to-end : (1, N, 6).
            if (
                array.ndim == 3
                and array.shape[-1] == 6
            ):
                return self._decode_end_to_end(
                    array,
                    transform
                )

            # Format brut YOLO.
            return self._decode_raw(
                array,
                transform
            )

        except Exception as exc:
            LOGGER.exception("Erreur inférence YOLO")
            self.error_occurred.emit(
                f"Erreur détection YOLO : {exc}"
            )
            return []

    def crop_object(
        self,
        frame: np.ndarray,
        bbox,
        margin: int = 10
    ) -> Optional[np.ndarray]:
        """Extrait une région de l'image à partir d'une boîte xyxy."""

        if frame is None or frame.size == 0:
            return None

        try:
            x1, y1, x2, y2 = map(int, bbox)

            height, width = frame.shape[:2]

            x1 = max(0, x1 - margin)
            y1 = max(0, y1 - margin)
            x2 = min(width, x2 + margin)
            y2 = min(height, y2 + margin)

            if x2 <= x1 or y2 <= y1:
                return None

            return frame[y1:y2, x1:x2].copy()

        except (TypeError, ValueError):
            return None

    def unload_model(self):
        """Libère la session ONNX."""

        self.session = None
        self.input_name = None
