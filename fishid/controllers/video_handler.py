"""Orchestration des sources vidéo et du pipeline d'analyse de Vision Lab.

Ce module sépare explicitement le lecteur de fichiers (Qt Multimedia) du
lecteur de caméras (OpenCV/flux smartphone).

Il assure également le raccordement avec ModelManager pour :
- la détection YOLO ;
- l'extraction des caractéristiques DINOv2 ;
- la classification des poissons ;
- la classification directe des déchets ;
- la détection facultative des anomalies.
"""

from __future__ import annotations

import logging
import os
import time
import unicodedata
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import uuid
from typing import Optional, Any

import cv2
import numpy as np

from PySide6.QtCore import QObject, QTimer, Signal

from fishid.core.qt_video_reader import QtVideoReader
from fishid.core.video_reader import VideoReader
from fishid.core.detection import Detection
from fishid.core.model_compatibility import filter_generic_detections
from fishid.core.track_registry import TrackRegistry, TrackStitcher, attach_tracks
from fishid.core.video_event_detector import TrackEventDetector


_LOG = logging.getLogger(__name__)


def _new_session_prefix() -> str:
    """Construit un identifiant de session non réutilisable.

    La précision temporelle seule ne suffit pas : plusieurs sessions peuvent
    être créées dans la même seconde (ou lors d'un changement rapide de source).
    Le suffixe aléatoire évite alors de partager les dossiers de révision et
    d'annotations entre deux sessions distinctes.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return f"session_{timestamp}_{uuid.uuid4().hex[:8]}"


class VideoHandler(QObject):
    """Gère lecture, inférence, annotations, captures et historique."""

    frame_ready = Signal(object)
    progress_updated = Signal(int, int, float)
    video_opened = Signal(str, int, float)
    playback_finished = Signal()
    error_occurred = Signal(str)
    processing_started = Signal()
    processing_stopped = Signal()
    buffering_started = Signal()
    buffering_finished = Signal()
    detections_updated = Signal(object)
    review_pause_requested = Signal(int, int)
    tracks_changed = Signal(object, str)
    session_ending = Signal()
    inference_metrics_updated = Signal(float, float)
    video_event_detected = Signal(dict)

    def __init__(
        self,
        model_manager,
        duplicate_checker,
        session_history,
        spinner=None,
        video_viewer=None,
        parent=None,
    ):
        super().__init__(parent)

        self.model_manager = model_manager
        self.duplicate_checker = duplicate_checker
        self.session_history = session_history
        self.spinner = spinner
        self.video_viewer = video_viewer

        # Lecteur caméra : webcam, IP et smartphone.
        self.video_reader_cam = VideoReader(self)

        # Lecteur fichiers : Qt Multimedia.
        self.video_reader_file = QtVideoReader()

        # Compatibilité avec les anciennes méthodes.
        self.video_reader_cam.video_reader_file = self.video_reader_file

        self.video_reader_cam.frame_ready.connect(self._on_camera_frame)
        self.video_reader_cam.progress_updated.connect(self._forward_progress)
        self.video_reader_cam.video_opened.connect(self._forward_video_opened)
        self.video_reader_cam.playback_finished.connect(
            self._on_playback_finished
        )
        self.video_reader_cam.error_occurred.connect(self.error_occurred)

        self.video_reader_file.frame_ready.connect(self._on_file_frame)
        self.video_reader_file.progress_updated.connect(self._forward_progress)
        self.video_reader_file.video_opened.connect(self._forward_video_opened)
        self.video_reader_file.playback_finished.connect(
            self._on_playback_finished
        )
        self.video_reader_file.error_occurred.connect(self.error_occurred)

        self.current_reader = None
        self.current_source_name = ""

        self.current_mode = "fish"

        self.is_playing = False
        self.is_processing = False
        self.is_paused = False
        self.review_each_prediction = False
        self._review_pause_pending = False

        self.tracking_enabled = True
        self.annotations_enabled = True

        # Compatibilité avec main_window.py.
        self.direct_classifier = None

        self.last_frame = None
        self.last_annotated_frame = None

        self.detections_history = []
        self.registry = TrackRegistry()
        self.event_detector = TrackEventDetector(max_missing_observations=5)
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._labels, self._trails = {}, {}
        self._overlay = []
        self._tracker = None
        self._segment = 0
        self._clock = time.monotonic()
        self.session_prefix = ""
        self.session_save_guard = None

        self.fps = 30.0
        self.frame_interval = 1

        self.conf_threshold = 0.25
        self.anomaly_threshold = 0.9

        self.save_predictions = True
        self.save_mode = "best"

        self.use_gpu = False
        self.processing_speed = 1.0

        self.buffer_enabled = True
        self.buffer_frames = 60

        self._frame_counter = 0
        self.current_frame_idx = 0
        self._last_emit_time = 0.0
        self._last_detection_objects = []
        self._missing_detector_notice_sent = False
        self._inference_durations = deque(maxlen=30)
        self.last_inference_ms = 0.0
        self.average_inference_ms = 0.0
        self.inference_fps = 0.0

        self._session_started_at = datetime.now()

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(100)
        self._progress_timer.timeout.connect(self._emit_live_progress)

    # ==================================================================
    # ACCÈS CENTRALISÉ AUX MODÈLES
    # ==================================================================

    def _get_model(self, getter_name: str, attribute_name: str):
        """Récupère un modèle via ModelManager, avec compatibilité ancienne API."""

        getter = getattr(self.model_manager, getter_name, None)

        if callable(getter):
            try:
                return getter()
            except Exception:
                _LOG.exception(
                    "Erreur lors de l'accès au modèle via %s.",
                    getter_name,
                )

        return getattr(self.model_manager, attribute_name, None)

    def _get_detector(self):
        return self._get_model(
            "get_yolo_detector",
            "object_detector",
        )

    def _get_extractor(self):
        return self._get_model(
            "get_dino_extractor",
            "dinov2",
        )

    def _get_anomaly_detector(self):
        return self._get_model(
            "get_anomaly_detector",
            "anomaly_detector",
        )

    def _get_classifier(self):
        """Retourne le classifieur correspondant au mode actuel."""

        getter = getattr(self.model_manager, "get_classifier", None)

        if callable(getter):
            try:
                return getter(self.current_mode)
            except Exception:
                _LOG.exception(
                    "Impossible de récupérer le classifieur du mode %s.",
                    self.current_mode,
                )

        if self._is_waste_mode():
            return (
                getattr(self.model_manager, "classifier_waste_direct", None)
                or getattr(self.model_manager, "classifier_waste", None)
            )

        return getattr(self.model_manager, "classifier_fish", None)

    def _get_direct_waste_classifier(self):
        """Récupère le classifieur direct sans dépendre de main_window.py."""

        getter = getattr(
            self.model_manager,
            "get_waste_direct_classifier",
            None,
        )

        if callable(getter):
            try:
                classifier = getter()

                if classifier is not None:
                    return classifier

            except Exception:
                _LOG.exception(
                    "Erreur lors de la récupération du classifieur direct."
                )

        return (
            getattr(self.model_manager, "classifier_waste_direct", None)
            or self.direct_classifier
        )

    def _is_waste_mode(self) -> bool:
        mode = str(self.current_mode or "").strip().lower()

        return mode in (
            "waste",
            "dechet",
            "dechets",
            "déchets",
        )

    # ==================================================================
    # CONFIGURATION
    # ==================================================================

    def set_settings(
        self,
        mode="fish",
        frame_interval=1,
        conf_threshold=0.25,
        anomaly_threshold=0.9,
        save_predictions=True,
        save_mode="best",
        use_gpu=False,
        review_each_prediction=False,
        **kwargs,
    ):
        self.current_mode = str(mode or "fish").strip().lower()

        self.frame_interval = max(1, int(frame_interval))
        self.conf_threshold = float(conf_threshold)
        self.anomaly_threshold = float(anomaly_threshold)

        self.save_predictions = bool(save_predictions)
        self.save_mode = save_mode

        self.use_gpu = bool(use_gpu)
        self.review_each_prediction = bool(review_each_prediction)
        if not self.review_each_prediction:
            self._review_pause_pending = False

        try:
            self.duplicate_checker.set_save_mode(save_mode)
        except Exception:
            _LOG.exception(
                "Impossible d'appliquer le mode de sauvegarde."
            )

    def set_buffer_settings(self, enabled=True, frames=60):
        self.buffer_enabled = bool(enabled)
        self.buffer_frames = max(1, int(frames))

    def get_current_source_name(self):
        return self.current_source_name or "Source inconnue"

    def activate_camera_source(self, reader=None, source_name=None):
        if not self._session_save_allowed():
            return False
        self.stop_processing()
        if not self._session_save_allowed():
            return False

        self.current_reader = reader or self.video_reader_cam

        self.current_source_name = (
            source_name
            or getattr(self.current_reader, "video_path", "Caméra")
            or "Caméra"
        )

        self.fps = float(
            getattr(self.current_reader, "fps", 0) or 30.0
        )

        if not self._reset_session(check_save=False):
            return False
        return True

    # ==================================================================
    # GESTION DES SOURCES
    # ==================================================================

    def load_video(self, path: str) -> bool:
        candidate = os.path.abspath(os.path.expanduser(str(path or "")))
        if not os.path.isfile(candidate):
            self.error_occurred.emit(f"Fichier vidéo introuvable : {candidate or path}")
            return False

        if not self._session_save_allowed():
            return False
        self.stop_processing()
        if not self._session_save_allowed():
            return False
        self.video_reader_cam.pause()
        self.video_reader_file.close()
        self.current_reader = self.video_reader_file
        self.current_source_name = os.path.basename(candidate)

        try:
            if not self.video_reader_file.open_media(candidate):
                self.current_reader = None
                self._reset_session(check_save=False)
                return False
            return self._reset_session(check_save=False)
        except Exception as exc:
            self.current_reader = None
            self._reset_session(check_save=False)
            self.error_occurred.emit(f"Impossible de charger la vidéo : {exc}")
            return False

    def load_webcam(self, camera_id=0) -> bool:
        self.stop_processing()

        self.video_reader_file.pause()

        if not self.video_reader_cam.open_webcam(camera_id):
            return False

        if not self.activate_camera_source(
            self.video_reader_cam,
            f"Webcam {camera_id}",
        ):
            self.video_reader_cam.close()
            return False
        return True

    # ==================================================================
    # LECTURE ET ANALYSE
    # ==================================================================

    def start_processing(self):
        if self.current_reader is None:

            if (
                self.video_reader_cam.remote_server
                or self.video_reader_cam.cap
            ):
                if not self.activate_camera_source(self.video_reader_cam):
                    return False

            else:
                self.error_occurred.emit(
                    "Aucune source vidéo n'est ouverte."
                )
                return False

        if self.is_processing:

            if not self.is_playing:
                self._play_reader()

            return True

        self.is_processing = True
        self.is_playing = True

        self._progress_timer.start()

        self.processing_started.emit()

        self._play_reader()

        return True

    def set_playback_speed(self, speed: float) -> bool:
        """Règle la vitesse de lecture d'un fichier sans modifier l'échantillonnage IA."""
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            return False
        if not 0.25 <= speed <= 2.0:
            return False
        reader = self.current_reader
        if reader is not self.video_reader_file:
            # Une caméra/flux temps réel ne peut pas être accéléré ou ralenti
            # sans altérer sa temporalité réelle.
            return False
        player = getattr(reader, "player", None)
        set_rate = getattr(player, "setPlaybackRate", None)
        if not callable(set_rate):
            return False
        set_rate(speed)
        self.processing_speed = speed
        return True

    def _play_reader(self):
        if self.current_reader is None:
            return

        self._review_pause_pending = False
        try:
            if self.current_reader is self.video_reader_file:
                player = getattr(self.current_reader, "player", None)
                set_rate = getattr(player, "setPlaybackRate", None)
                if callable(set_rate):
                    set_rate(float(self.processing_speed or 1.0))
            self.current_reader.play()
            self.is_playing = True
            self.is_paused = False

        except Exception as exc:
            self.is_playing = False

            self.error_occurred.emit(
                f"Impossible de démarrer la lecture : {exc}"
            )

    def stop_processing(self):
        was_active = (
            self.is_processing
            or self.is_playing
        )

        self.is_processing = False
        self.is_playing = False
        self.is_paused = False
        self._review_pause_pending = False

        self._progress_timer.stop()

        if self.current_reader is not None:

            try:
                self.current_reader.pause()

            except Exception:

                try:
                    self.current_reader.stop()

                except Exception:
                    _LOG.debug(
                        "Impossible d'arrêter le lecteur.",
                        exc_info=True,
                    )

        if was_active:
            self.processing_stopped.emit()

    def pause_processing(self):
        """Suspend la lecture sans clôturer ni réinitialiser la session d'analyse."""
        if not self.is_processing or not self.is_playing:
            return False
        if self.current_reader is None:
            return False
        try:
            self.current_reader.pause()
        except Exception as exc:
            _LOG.exception("Impossible de mettre le traitement en pause.")
            self.error_occurred.emit(f"Impossible de mettre en pause : {exc}")
            return False
        self.is_playing = False
        self.is_paused = True
        return True

    def resume_processing(self):
        """Reprend la même session au point où elle a été suspendue."""
        if not self.is_processing:
            return self.start_processing()
        if self.is_playing:
            return True
        self._play_reader()
        return self.is_playing

    def toggle_play_pause(self):
        if self.is_playing:
            return self.pause_processing()
        if self.is_processing and self.is_paused:
            return self.resume_processing()
        return self.start_processing()

    def _advance_tracking_segment(self):
        """Réinitialise le suivi et les événements lors d'un changement de segment."""
        self._tracker = None
        self._segment += 1
        self.event_detector.reset(segment=self._segment)

    def seek(self, frame_idx):
        """Positionne la source sur un numéro de frame (API historique)."""
        if self.current_reader is None:
            return False
        try:
            frame_idx = max(0, int(frame_idx))
            self._advance_tracking_segment()
            if self.current_reader is self.video_reader_file:
                position_ms = int(round(frame_idx * 1000.0 / max(self.fps, 1.0)))
                return self.seek_position_ms(position_ms, reset_tracking=False)
            self.current_reader.seek(frame_idx)
            return True
        except Exception as exc:
            _LOG.warning("Seek impossible : %s", exc)
            return False

    def seek_frame(self, frame_idx: int):
        """Navigue vers une frame exacte du fichier vidéo lorsque OpenCV le permet."""
        if self.current_reader is not self.video_reader_file:
            return False
        try:
            total = int(getattr(self.video_reader_file, "total_frames", 0) or 0)
            target = max(0, int(frame_idx))
            if total > 0:
                target = min(target, total - 1)
            self._advance_tracking_segment()
            if self.video_reader_file.seek_frame(target):
                self.current_frame_idx = target
                return True
            # Repli temporel si le backend OpenCV ne peut pas décoder cette source.
            position_ms = int(round(target * 1000.0 / max(self.fps, 1.0)))
            return self.seek_position_ms(position_ms, reset_tracking=False)
        except (TypeError, ValueError, RuntimeError) as exc:
            _LOG.warning("Navigation image par image impossible : %s", exc)
            return False

    def seek_position_ms(self, position_ms: int, reset_tracking: bool = True):
        """Seek direct en millisecondes pour le lecteur de fichiers vidéo."""
        if self.current_reader is not self.video_reader_file:
            return False
        try:
            duration = int(getattr(self.current_reader, "duration_ms", 0) or 0)
            position_ms = max(0, int(position_ms))
            if duration > 0:
                position_ms = min(position_ms, duration)
            if reset_tracking:
                self._advance_tracking_segment()
            fps = max(float(self.fps or 1.0), 1.0)
            frame_idx = max(0, int(round(position_ms * fps / 1000.0)))
            total_frames = int(getattr(self.current_reader, "total_frames", 0) or 0)
            if total_frames > 0:
                frame_idx = min(frame_idx, total_frames - 1)
            # Préfère le décodage exact d'une frame ; le seek Qt reste le repli
            # pour les codecs ou sources qu'OpenCV ne sait pas ouvrir.
            if self.current_reader.seek_frame(frame_idx):
                self.current_frame_idx = frame_idx
                return True
            self.current_reader.seek(position_ms)
            self.current_frame_idx = frame_idx
            return True
        except (TypeError, ValueError, RuntimeError) as exc:
            _LOG.warning("Seek temporel impossible : %s", exc)
            return False

    def _on_playback_finished(self):
        self.is_playing = False
        self.is_processing = False
        self.is_paused = False

        self._progress_timer.stop()
        if self.current_reader is self.video_reader_file:
            timestamp_ms = int(getattr(self.video_reader_file, "position_ms", 0) or 0)
            end_reason = "video_end"
        else:
            timestamp_ms = int((time.monotonic() - self._clock) * 1000)
            end_reason = "stream_ended"
        for detected_event in self.event_detector.flush(
            self.current_frame_idx, timestamp_ms, reason=end_reason,
        ):
            self.video_event_detected.emit(detected_event)

        self.playback_finished.emit()
        self.processing_stopped.emit()

    # ==================================================================
    # RÉCEPTION DES IMAGES
    # ==================================================================

    def _on_camera_frame(self, frame, frame_idx):
        self._handle_frame(frame, frame_idx)

    def _on_file_frame(self, frame, frame_idx):
        self._handle_frame(frame, frame_idx)

    def _handle_frame(self, frame, frame_idx):

        # Une revue est en attente : ignorer les frames déjà émises par la
        # source avant que la pause ne soit totalement effective.
        if self._review_pause_pending:
            return

        if (
            frame is None
            or not isinstance(frame, np.ndarray)
            or frame.size == 0
        ):
            return

        self.last_frame = frame.copy()
        self.current_frame_idx = int(frame_idx)
        self._frame_counter += 1

        if not self.is_processing:

            self.last_annotated_frame = frame.copy()
            self.frame_ready.emit(frame.copy())

            return

        analysed = self._frame_counter % self.frame_interval == 0
        if analysed:
            inference_started = time.perf_counter()
            try:
                annotated, observations = self._analyse_frame(
                    frame,
                    int(frame_idx),
                )
            except Exception as exc:
                _LOG.exception("Erreur d'analyse de frame.")
                self.error_occurred.emit(f"Erreur pendant l'analyse : {exc}")
                annotated = frame.copy()
                observations = []
            finally:
                self.last_inference_ms = max(0.0, (time.perf_counter() - inference_started) * 1000.0)
                self._inference_durations.append(self.last_inference_ms)
                self.average_inference_ms = sum(self._inference_durations) / len(self._inference_durations)
                self.inference_fps = 1000.0 / self.average_inference_ms if self.average_inference_ms > 0 else 0.0
                self.inference_metrics_updated.emit(self.average_inference_ms, self.inference_fps)

        else:
            annotated = frame.copy()
            observations = []
            if self.annotations_enabled:
                self._draw_overlay(annotated)

        if analysed:
            self._attach_review_provenance(frame, frame_idx, observations)

        if not self.annotations_enabled:
            annotated = frame.copy()

        self.last_annotated_frame = annotated.copy()

        self.frame_ready.emit(annotated)

        if analysed:
            self._record(observations)
            timestamp_ms = (
                int(getattr(self.video_reader_file, "position_ms", 0) or 0)
                if self.current_reader is self.video_reader_file
                else int((time.monotonic() - self._clock) * 1000)
            )
            for detected_event in self.event_detector.update(
                observations, int(frame_idx), timestamp_ms, segment=self._segment,
            ):
                self.video_event_detected.emit(detected_event)
            if self.review_each_prediction and observations and self.is_playing:
                self._review_pause_pending = True
                if self.pause_processing():
                    self.review_pause_requested.emit(
                        int(frame_idx),
                        len(observations),
                    )
                else:
                    self._review_pause_pending = False

    # ==================================================================
    # CLASSIFICATION
    # ==================================================================

    @staticmethod
    def _valid_result(result) -> bool:
        return (
            isinstance(result, dict)
            and "class_name" in result
            and result.get("class_name") is not None
        )

    def _classify_crop(
        self,
        crop: np.ndarray,
        extractor,
        classifier,
        direct_classifier,
        anomaly_model,
    ):
        """Effectue la classification adaptée au mode actif."""

        result = None

        if self._is_waste_mode():

            # Priorité au modèle direct déchets.
            active_classifier = direct_classifier or classifier

            if active_classifier is None:
                return None

            session = getattr(
                active_classifier,
                "session",
                None,
            )

            if session is None:
                return None

            input_type = getattr(
                active_classifier,
                "input_type",
                "image",
            )

            if input_type == "image":

                classify_image = getattr(
                    active_classifier,
                    "classify_image",
                    None,
                )

                if callable(classify_image):
                    result = classify_image(crop)

            elif input_type == "features":

                if extractor is None:
                    return None

                features = extractor.extract_features(crop)

                if features is not None:

                    classify_features = getattr(
                        active_classifier,
                        "classify_from_features",
                        None,
                    )

                    if callable(classify_features):
                        result = classify_features(features)

        else:

            # Pipeline poissons : DINOv2 + FishClassifier.
            if extractor is None or classifier is None:
                return None

            if getattr(classifier, "session", None) is None:
                return None

            features = extractor.extract_features(crop)

            if features is None:
                return None

            # Détection facultative des anomalies.
            if anomaly_model is not None:

                try:
                    is_anomaly = getattr(
                        anomaly_model,
                        "is_anomaly",
                        None,
                    )

                    if callable(is_anomaly) and is_anomaly(features):

                        return {
                            "class_name": "Inconnu",
                            "class_id": -1,
                            "confidence": 1.0,
                        }

                except Exception:
                    _LOG.exception(
                        "Erreur pendant la détection d'anomalies."
                    )

            classify_features = getattr(
                classifier,
                "classify_from_features",
                None,
            )

            if callable(classify_features):
                result = classify_features(features)

        if not self._valid_result(result):
            return None

        try:
            confidence = float(
                result.get("confidence", 0.0)
            )

            if not np.isfinite(confidence):
                return None

            result["confidence"] = confidence

        except (TypeError, ValueError):
            return None

        return result

    # ==================================================================
    # ANALYSE D'UNE FRAME
    # ==================================================================

    def _classify_track(self, track_id, **inputs):
        """Architecture d'origine : une piste est classée en arrière-plan jusqu'à identification.

        Vidéo et interface ne sont jamais bloquées ; « ? » s'affiche en attendant.
        """
        if self.current_reader is None:          # image fixe : classification immédiate
            return self._classify_crop(**inputs)
        pending = {"class_name": "?", "confidence": 1.0}
        if track_id is None:                     # piste pas encore confirmée
            return pending
        state = self._labels.setdefault(
            (self._segment, track_id), {"votes": {}, "job": None, "tries": 0})
        job = state["job"]
        if job is not None and job.done():
            state["job"] = None
            result = None if job.exception() else job.result()
            if job.exception():
                _LOG.error("Classification impossible", exc_info=job.exception())
            if result is not None:
                name = str(result.get("class_name", "Inconnu"))
                score = float(result.get("confidence", 0.0))
                if name != "Inconnu" and score < self.conf_threshold:
                    name = "Incertain"
                total = state["votes"].setdefault(name, [0.0, 0])
                total[0] += score
                total[1] += 1
        named = {n: v for n, v in state["votes"].items() if n not in ("Inconnu", "Incertain")}
        # Arrêt après 3 votes identifiés concordants ou 8 essais.
        settled = max((v[1] for v in named.values()), default=0) >= 3 or state["tries"] >= 8
        if not settled and state["job"] is None and not self._busy():
            inputs["crop"] = inputs["crop"].copy()
            state["tries"] += 1
            state["job"] = self._executor.submit(self._classify_crop, **inputs)
        if named:
            name, (weight, count) = max(named.items(), key=lambda item: item[1][0])
        elif state["votes"]:
            name, (weight, count) = max(state["votes"].items(), key=lambda item: item[1][1])
        else:
            return pending
        return {"class_name": name, "confidence": weight / count}

    def _busy(self) -> bool:
        """Limite la file d'attente à quatre classifications."""
        return sum(1 for s in self._labels.values()
                   if s["job"] is not None and not s["job"].done()) >= 4

    def _draw_overlay(self, image):
        """Dessine boîtes, étiquettes lisibles et trajectoires de la dernière analyse."""
        scale = max(0.5, image.shape[1] / 1600)
        thick = max(2, round(scale * 2))
        for (x1, y1, x2, y2), label, color, track_id in self._overlay:
            cv2.rectangle(image, (x1, y1), (x2, y2), color, thick, cv2.LINE_AA)
            text = label.replace("…", "...")  # les polices OpenCV sont limitées à l'ASCII
            text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
            (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale * 0.7, thick - 1)
            top = max(0, y1 - h - 10)
            cv2.rectangle(image, (x1, top), (x1 + w + 8, top + h + 10), color, -1)
            cv2.putText(image, text, (x1 + 4, top + h + 4), cv2.FONT_HERSHEY_SIMPLEX,
                        scale * 0.7, (255, 255, 255), thick - 1, cv2.LINE_AA)
            points = list(self._trails.get((self._segment, track_id), ()))
            for start, end in zip(points, points[1:]):
                cv2.line(image, start, end, color, thick, cv2.LINE_AA)

    def _record(self, observations):
        """Alimente l'historique cumulatif et le registre des pistes."""
        self._last_detection_objects = observations
        self.detections_history.extend(observations)
        self.registry.add(observations, self.current_source_name)
        self.detections_updated.emit(self.detections_history)
        self.tracks_changed.emit(self.registry, self.current_source_name)

    def _track(self, raw, frame):
        """Associe les détections aux pistes BoT-SORT, si le tracker est disponible."""
        for item in raw:
            item["track_id"] = None
        if not self.tracking_enabled:
            return
        try:
            if self._tracker is None:
                from fishid.core.tracker_wrapper import BoTSORTWrapper
                self._stitcher = TrackStitcher()
                self._tracker = BoTSORTWrapper(
                    frame_rate=self.fps / self.frame_interval,
                    track_activation_threshold=0.25, high_conf_det_threshold=0.25,
                    lost_track_buffer=30, minimum_consecutive_frames=2, enable_cmc=False)
            attach_tracks(raw, self._tracker.update(raw, frame))
            media = self.current_reader is self.video_reader_file
            now = (self.video_reader_file.position_ms if media
                   else (time.monotonic() - self._clock) * 1000)
            self._stitcher.apply(raw, int(now))
        except Exception:
            _LOG.exception("Suivi indisponible : les détections ne sont pas comptées")

    def new_session(self):
        """Démarre explicitement une nouvelle session de comptage."""
        if not self._reset_session():
            return False
        self.detections_updated.emit(self.detections_history)
        self.tracks_changed.emit(self.registry, self.current_source_name)
        return True

    def _analyse_frame(self, frame, frame_idx):

        annotated = frame.copy()
        observations = []

        # 1. Récupération du détecteur.
        self._overlay = []
        detector = self._get_detector()

        if detector is None:
            _LOG.debug("Détecteur spécialisé Vision Lab indisponible.")
            if not self._missing_detector_notice_sent:
                self.error_occurred.emit(
                    "Détection indisponible : aucun détecteur spécialisé Vision Lab "
                    "n'est installé. Les classifieurs seuls ne peuvent pas localiser "
                    "les objets dans l'image."
                )
                self._missing_detector_notice_sent = True
            return annotated, observations

        if getattr(detector, "session", None) is None:
            _LOG.debug("Session YOLO non initialisée.")
            return annotated, observations

        # 2. Détection des objets.
        try:
            raw_detections = detector.detect_objects(frame)

        except Exception:
            _LOG.exception(
                "Erreur pendant la détection YOLO."
            )
            return annotated, observations

        if not raw_detections:
            return annotated, observations

        # Garde-fou : si un ancien détecteur générique est encore présent dans
        # une session héritée, ne transmettre que les classes candidates
        # autorisées. Les détecteurs génériques ne sont plus activables.
        if getattr(self.model_manager, "generic_detector", False):
            raw_detections = filter_generic_detections(
                raw_detections,
                self.current_mode,
            )
            if not raw_detections:
                return annotated, observations

        # 3. Récupération des modèles de classification.
        extractor = self._get_extractor()
        classifier = self._get_classifier()

        direct_classifier = (
            self._get_direct_waste_classifier()
            if self._is_waste_mode()
            else None
        )

        anomaly_model = (
            self._get_anomaly_detector()
            if not self._is_waste_mode()
            else None
        )

        self._track(raw_detections, frame)
        # Temps du média pour une vidéo, temps écoulé depuis le début sinon.
        now_ms = (int(self.video_reader_file.position_ms)
                  if self.current_reader is self.video_reader_file
                  else int((time.monotonic() - self._clock) * 1000))

        height, width = frame.shape[:2]

        # 4. Classification de chaque objet détecté.
        for index, item in enumerate(raw_detections):

            if not isinstance(item, dict):
                continue

            bbox = item.get(
                "bbox",
                [0, 0, 0, 0],
            )

            if bbox is None or len(bbox) != 4:
                continue

            try:
                x1, y1, x2, y2 = [
                    int(round(float(value)))
                    for value in bbox
                ]

            except (TypeError, ValueError, OverflowError):
                continue

            x1 = max(0, min(width, x1))
            x2 = max(0, min(width, x2))

            y1 = max(0, min(height, y1))
            y2 = max(0, min(height, y2))

            if x2 <= x1 or y2 <= y1:
                continue

            crop = frame[y1:y2, x1:x2].copy()

            if crop.size == 0:
                continue

            class_name = str(
                item.get("class_name", "Objet")
            )

            try:
                confidence = float(
                    item.get("confidence", 0.0)
                )
            except (TypeError, ValueError):
                confidence = 0.0

            try:
                class_id = int(
                    item.get("class_id", index)
                )
            except (TypeError, ValueError):
                class_id = index

            # Classification spécialisée.
            try:
                result = self._classify_track(
                    item.get("track_id"),
                    crop=crop,
                    extractor=extractor,
                    classifier=classifier,
                    direct_classifier=direct_classifier,
                    anomaly_model=anomaly_model,
                )

                if result is not None:

                    class_name = str(
                        result.get("class_name", class_name)
                    )

                    confidence = float(
                        result.get("confidence", confidence)
                    )

                    if "class_id" in result:
                        try:
                            class_id = int(result["class_id"])
                        except (TypeError, ValueError):
                            pass

                    if confidence < self.conf_threshold:
                        class_name = "Incertain"

            except Exception:
                _LOG.exception(
                    "Classification impossible pour l'objet %s.",
                    index,
                )

            # 5. Annotation.
            track_id = item.get("track_id")
            # En vidéo, seules les pistes confirmées sont affichées : moins de fausses boîtes.
            tracked_video = self.current_reader is not None and self._tracker is not None
            if track_id is not None or not tracked_video:
                if class_name == "?":
                    label, color = "Analyse…", (0, 190, 255)
                else:
                    label = f"{class_name} {confidence:.0%}"
                    color = ((60, 60, 230) if class_name in ("Inconnu", "Incertain")
                             else (90, 200, 30))
                if track_id is not None:
                    label = f"#{track_id} {label}"
                    trail = self._trails.setdefault((self._segment, track_id), deque(maxlen=30))
                    trail.append(((x1 + x2) // 2, (y1 + y2) // 2))
                self._overlay.append(((x1, y1, x2, y2), label, color, track_id))
            observation = Detection(
                frame_idx=frame_idx,
                timestamp_ms=now_ms,
                class_id=class_id,
                class_name=class_name,
                confidence=confidence,
                bbox=[x1, y1, x2, y2],
                frame_width=width,
                frame_height=height,
            )

            observation.track_id = item.get("track_id")
            if observation.track_id is not None:
                observation.track_key = (self.current_source_name, self._segment, observation.track_id)
            elif self.current_reader is None:
                # Image fixe : chaque détection compte une fois, sans identifiant de suivi.
                observation.track_key = (self.current_source_name, self._segment, f"image-{index}")
            observations.append(observation)

            # 7. Sauvegarde.
            if (
                self.save_predictions
                and class_name not in ("Incertain", "Objet")
            ):

                try:
                    self.duplicate_checker.save_image(
                        crop,
                        class_name,
                        self.current_source_name,
                        frame_idx,
                        confidence,
                    )

                except Exception:
                    _LOG.exception(
                        "Échec de sauvegarde d'une prédiction."
                    )

        if self.annotations_enabled:
            self._draw_overlay(annotated)
        return annotated, observations

    def _attach_review_provenance(self, frame, frame_idx, observations):
        """Conserve toute frame analysée, même sans détection, et relie ses prédictions."""
        source_image_path = self._save_review_frame(frame, frame_idx)
        for index, observation in enumerate(observations or []):
            observation.source_image_path = source_image_path
            observation.prediction_id = (
                f"{self.session_prefix}:{int(frame_idx)}:{index}"
            )

    def _save_review_frame(self, frame, frame_idx):
        """Conserve une image source par frame analysée pour la vérification humaine."""
        try:
            review_dir = os.path.join(
                self.duplicate_checker.output_dir,
                "review_frames",
                self.session_prefix or "session_unknown",
            )
            os.makedirs(review_dir, exist_ok=True)
            image_path = os.path.join(
                review_dir, f"frame_{int(frame_idx):08d}.jpg"
            )
            if not os.path.isfile(image_path):
                saved = cv2.imwrite(
                    image_path,
                    frame,
                    [cv2.IMWRITE_JPEG_QUALITY, 90],
                )
                if not saved:
                    _LOG.warning("Image source non sauvegardée : %s", image_path)
                    return ""
            return image_path
        except (OSError, TypeError, ValueError):
            _LOG.exception("Impossible de conserver l'image source pour revue.")
            return ""

    # ==================================================================
    # ANALYSE D'UNE IMAGE UNIQUE
    # ==================================================================

    def process_single_image(self, image, source_name="Image"):

        if (
            image is None
            or not isinstance(image, np.ndarray)
            or image.size == 0
        ):
            self.error_occurred.emit(
                "Image vide ou invalide."
            )
            return []

        self.current_source_name = (
            os.path.basename(str(source_name))
            or "Image"
        )

        # Pas de remise à zéro : un dossier d'images forme une seule session.
        previous, self.current_reader = self.current_reader, None
        try:
            self._advance_tracking_segment()
            self._frame_counter += 1
            frame_idx = self._frame_counter
            self.current_frame_idx = int(frame_idx)
            annotated, observations = self._analyse_frame(image.copy(), frame_idx)
            self._attach_review_provenance(image, frame_idx, observations)
        except Exception as exc:
            _LOG.exception("Erreur pendant l'analyse de l'image unique.")
            self.error_occurred.emit(
                f"Erreur pendant l'analyse de l'image : {exc}"
            )
            return []
        finally:
            # Une image fixe suspend temporairement le lecteur courant pour
            # désactiver le mode asynchrone vidéo. Le restaurer même en cas
            # d'échec évite de laisser le contrôleur dans un état incohérent.
            self.current_reader = previous

        self.last_frame = image.copy()
        self.last_annotated_frame = annotated.copy()

        if not self.annotations_enabled:
            annotated = image.copy()

        self.frame_ready.emit(annotated)

        self._record(observations)
        return observations

    # ==================================================================
    # COMMANDES DE L'INTERFACE
    # ==================================================================

    def toggle_tracking(self):
        self.tracking_enabled = not self.tracking_enabled
        return self.tracking_enabled

    def toggle_annotations(self):
        self.annotations_enabled = not self.annotations_enabled
        return self.annotations_enabled

    def capture_current_frame(self):

        frame = (
            self.last_annotated_frame
            if self.last_annotated_frame is not None
            else self.last_frame
        )

        if frame is None:
            return None

        try:
            capture_dir = os.path.join(
                self.duplicate_checker.output_dir,
                "captures",
            )

            os.makedirs(
                capture_dir,
                exist_ok=True,
            )

            filename = os.path.join(
                capture_dir,
                f"capture_{datetime.now():%Y%m%d_%H%M%S_%f}.jpg",
            )

            if cv2.imwrite(filename, frame):
                return filename

        except Exception:
            _LOG.exception("Échec de capture.")

        return None

    # ==================================================================
    # PROGRESSION
    # ==================================================================

    def _forward_progress(self, current, total, fps):

        self.fps = float(
            fps or self.fps or 30.0
        )

        self.progress_updated.emit(
            int(current),
            int(total),
            self.fps,
        )

    def _forward_video_opened(self, name, total, fps):

        self.current_source_name = str(
            name or self.current_source_name
        )

        self.fps = float(fps or 30.0)

        self.video_opened.emit(
            self.current_source_name,
            int(total),
            self.fps,
        )

    def _emit_live_progress(self):

        if self.current_reader is None or self.current_reader is self.video_reader_file:
            return  # le lecteur vidéo publie lui-même sa position réelle
        current = int(
            getattr(
                self.current_reader,
                "current_frame_idx",
                0,
            )
        )

        total = int(
            getattr(
                self.current_reader,
                "total_frames",
                1_000_000,
            )
        )

        self.progress_updated.emit(
            current,
            total,
            self.fps or 30.0,
        )

    # ==================================================================
    # GESTION DES SESSIONS
    # ==================================================================

    def _session_save_allowed(self) -> bool:
        """Empêche une réinitialisation si la persistance de la session échoue."""
        guard = self.session_save_guard
        if not callable(guard):
            return True
        try:
            allowed = guard() is not False
        except Exception:
            _LOG.exception("Impossible de sauvegarder la session avant réinitialisation.")
            allowed = False
        if not allowed:
            signal = getattr(self, "error_occurred", None)
            emit = getattr(signal, "emit", None)
            if callable(emit):
                emit(
                    "Changement de source annulé : la session actuelle n'a pas pu être sauvegardée."
                )
        return allowed

    def _reset_session(self, check_save: bool = True):
        if check_save and not self._session_save_allowed():
            return False
        self.session_ending.emit()
        self.registry.reset()
        self._labels, self._trails = {}, {}
        self._overlay = []
        self._tracker, self._segment = None, 0
        self.event_detector.reset(segment=self._segment)
        self._clock = time.monotonic()

        self.detections_history = []
        self._last_detection_objects = []

        self._frame_counter = 0

        self._session_started_at = datetime.now()

        self.session_prefix = _new_session_prefix()

        try:
            self.duplicate_checker.set_session_prefix(
                self.session_prefix
            )

            self.duplicate_checker.reset()

            self.duplicate_checker.set_save_mode(
                self.save_mode
            )

        except Exception:
            _LOG.exception(
                "Impossible de réinitialiser le gestionnaire de doublons."
            )
        return True

    # ==================================================================
    # FERMETURE
    # ==================================================================

    def close(self):

        self.stop_processing()

        try:
            self.video_reader_file.close()

        except Exception:
            _LOG.exception(
                "Erreur pendant la fermeture du lecteur vidéo."
            )

        try:
            self.video_reader_cam.close()

        except Exception:
            _LOG.exception(
                "Erreur pendant la fermeture du lecteur caméra."
            )

        # Les tâches de classification peuvent encore être en attente lorsque
        # l'utilisateur ferme Vision Lab. Annuler celles qui n'ont pas démarré
        # et empêcher toute nouvelle soumission sur cet exécuteur.
        executor = getattr(self, "_executor", None)
        shutdown = getattr(executor, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown(wait=False, cancel_futures=True)
            except TypeError:
                # Compatibilité avec les exécuteurs qui n'exposent pas
                # l'argument cancel_futures.
                try:
                    shutdown(wait=False)
                except Exception:
                    _LOG.exception("Erreur pendant la fermeture de l'exécuteur.")
            except Exception:
                _LOG.exception("Erreur pendant la fermeture de l'exécuteur.")