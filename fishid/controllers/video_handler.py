"""Orchestration des sources vidéo et du pipeline d'analyse de Vision Lab.

Ce module sépare explicitement le lecteur de fichiers (Qt Multimedia) du
lecteur de caméras (OpenCV/flux smartphone). Il conserve l'API attendue par
main_window.py et PlayerControls.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from typing import Optional

import cv2
import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from fishid.core.qt_video_reader import QtVideoReader
from fishid.core.video_reader import VideoReader
from fishid.core.detection import Detection


_LOG = logging.getLogger(__name__)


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
    tracks_changed = Signal(object, str)

    def __init__(self, model_manager, duplicate_checker, session_history,
                 spinner=None, video_viewer=None, parent=None):
        super().__init__(parent)
        self.model_manager = model_manager
        self.duplicate_checker = duplicate_checker
        self.session_history = session_history
        self.spinner = spinner
        self.video_viewer = video_viewer

        # Les deux lecteurs ont des rôles distincts. camera_reader gère webcam,
        # IP et smartphone ; QtVideoReader gère les fichiers avec audio.
        self.video_reader_cam = VideoReader(self)
        self.video_reader_file = QtVideoReader()
        # Compatibilité avec les anciennes méthodes de VideoReader.
        self.video_reader_cam.video_reader_file = self.video_reader_file

        self.video_reader_cam.frame_ready.connect(self._on_camera_frame)
        self.video_reader_cam.progress_updated.connect(self._forward_progress)
        self.video_reader_cam.video_opened.connect(self._forward_video_opened)
        self.video_reader_cam.playback_finished.connect(self._on_playback_finished)
        self.video_reader_cam.error_occurred.connect(self.error_occurred)

        self.video_reader_file.frame_ready.connect(self._on_file_frame)
        self.video_reader_file.progress_updated.connect(self._forward_progress)
        self.video_reader_file.video_opened.connect(self._forward_video_opened)
        self.video_reader_file.playback_finished.connect(self._on_playback_finished)
        self.video_reader_file.error_occurred.connect(self.error_occurred)

        self.current_reader = None
        self.current_source_name = ""
        self.current_mode = "fish"
        self.is_playing = False
        self.is_processing = False
        self.tracking_enabled = True
        self.annotations_enabled = True
        self.direct_classifier = None
        self.last_frame = None
        self.last_annotated_frame = None
        self.detections_history = []
        self.session_prefix = ""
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
        self._last_emit_time = 0.0
        self._last_detection_objects = []
        self._session_started_at = datetime.now()

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(100)
        self._progress_timer.timeout.connect(self._emit_live_progress)

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    def set_settings(self, mode="fish", frame_interval=1, conf_threshold=0.25,
                     anomaly_threshold=0.9, save_predictions=True,
                     save_mode="best", use_gpu=False, **kwargs):
        self.current_mode = mode
        self.frame_interval = max(1, int(frame_interval))
        self.conf_threshold = float(conf_threshold)
        self.anomaly_threshold = float(anomaly_threshold)
        self.save_predictions = bool(save_predictions)
        self.save_mode = save_mode
        self.use_gpu = bool(use_gpu)
        try:
            self.duplicate_checker.set_save_mode(save_mode)
        except Exception:
            _LOG.exception("Impossible d'appliquer le mode de sauvegarde")

    def set_buffer_settings(self, enabled=True, frames=60):
        self.buffer_enabled = bool(enabled)
        self.buffer_frames = max(1, int(frames))

    def get_current_source_name(self):
        return self.current_source_name or "Source inconnue"

    def activate_camera_source(self, reader=None, source_name=None):
        self.stop_processing()
        self.current_reader = reader or self.video_reader_cam
        self.current_source_name = source_name or getattr(self.current_reader, "video_path", "Caméra") or "Caméra"
        self.fps = float(getattr(self.current_reader, "fps", 0) or 30.0)
        self._reset_session()
        return True

    # ------------------------------------------------------------------
    # Source management
    # ------------------------------------------------------------------
    def load_video(self, path: str) -> bool:
        self.stop_processing()
        self.video_reader_cam.pause()
        self.video_reader_file.close()
        self.current_reader = self.video_reader_file
        self.current_source_name = os.path.basename(path)
        self._reset_session()
        try:
            self.video_reader_file.open_media(os.path.abspath(path))
            return True
        except Exception as exc:
            self.current_reader = None
            self.error_occurred.emit(f"Impossible de charger la vidéo : {exc}")
            return False

    def load_webcam(self, camera_id=0) -> bool:
        self.stop_processing()
        self.video_reader_file.pause()
        if not self.video_reader_cam.open_webcam(camera_id):
            return False
        self.activate_camera_source(self.video_reader_cam, f"Webcam {camera_id}")
        return True

    # ------------------------------------------------------------------
    # Playback and processing
    # ------------------------------------------------------------------
    def start_processing(self):
        if self.current_reader is None:
            # Une caméra peut avoir été ouverte juste avant l'appel.
            if self.video_reader_cam.remote_server or self.video_reader_cam.cap:
                self.activate_camera_source(self.video_reader_cam)
            else:
                self.error_occurred.emit("Aucune source vidéo n'est ouverte.")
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

    def _play_reader(self):
        if self.current_reader is None:
            return
        try:
            self.current_reader.play()
            self.is_playing = True
        except Exception as exc:
            self.is_playing = False
            self.error_occurred.emit(f"Impossible de démarrer la lecture : {exc}")

    def stop_processing(self):
        was_active = self.is_processing or self.is_playing
        self.is_processing = False
        self.is_playing = False
        self._progress_timer.stop()
        if self.current_reader is not None:
            try:
                self.current_reader.pause()
            except Exception:
                try:
                    self.current_reader.stop()
                except Exception:
                    pass
        if was_active:
            self.processing_stopped.emit()

    def toggle_play_pause(self):
        if self.is_playing:
            self.stop_processing()
        else:
            self.start_processing()

    def seek(self, frame_idx):
        if self.current_reader is None:
            return
        try:
            frame_idx = max(0, int(frame_idx))
            # QtVideoReader attend une position en millisecondes ; VideoReader
            # (webcam/flux smartphone) attend un index de frame.
            if self.current_reader is self.video_reader_file:
                position_ms = int(frame_idx / max(self.fps, 1.0) * 1000.0)
                self.current_reader.seek(position_ms)
            else:
                self.current_reader.seek(frame_idx)
        except Exception as exc:
            _LOG.warning("Seek impossible : %s", exc)

    def _on_playback_finished(self):
        self.is_playing = False
        self.is_processing = False
        self._progress_timer.stop()
        self.playback_finished.emit()
        self.processing_stopped.emit()

    # ------------------------------------------------------------------
    # Frame pipeline
    # ------------------------------------------------------------------
    def _on_camera_frame(self, frame, frame_idx):
        self._handle_frame(frame, frame_idx)

    def _on_file_frame(self, frame, frame_idx):
        self._handle_frame(frame, frame_idx)

    def _handle_frame(self, frame, frame_idx):
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return
        self.last_frame = frame.copy()
        self._frame_counter += 1
        if not self.is_processing:
            self.last_annotated_frame = frame.copy()
            self.frame_ready.emit(frame.copy())
            return

        if self._frame_counter % self.frame_interval == 0:
            try:
                annotated, observations = self._analyse_frame(frame, int(frame_idx))
            except Exception as exc:
                _LOG.exception("Erreur d'analyse de frame")
                self.error_occurred.emit(f"Erreur pendant l'analyse : {exc}")
                annotated, observations = frame.copy(), []
        else:
            annotated, observations = frame.copy(), []

        if not self.annotations_enabled:
            annotated = frame.copy()
        self.last_annotated_frame = annotated.copy()
        self.frame_ready.emit(annotated)
        if observations:
            self._last_detection_objects = observations
            self.detections_history.extend(observations)
            self.detections_updated.emit(self.detections_history)
            self.tracks_changed.emit(observations, self.current_source_name)

    def _analyse_frame(self, frame, frame_idx):
        detector = getattr(self.model_manager, "object_detector", None)
        annotated = frame.copy()
        observations = []
        if detector is None or not getattr(detector, "session", None):
            return annotated, observations

        raw_detections = detector.detect_objects(frame)
        extractor = getattr(self.model_manager, "dinov2", None)
        anomaly_model = getattr(self.model_manager, "anomaly_detector", None)
        classifier = self.model_manager.get_classifier(self.current_mode)
        direct = self.direct_classifier if self.current_mode == "waste" else None
        now_ms = int(time.time() * 1000)

        for index, item in enumerate(raw_detections):
            bbox = [int(v) for v in item.get("bbox", [0, 0, 0, 0])]
            x1, y1, x2, y2 = bbox
            h, w = frame.shape[:2]
            x1, x2 = max(0, x1), min(w, x2)
            y1, y2 = max(0, y1), min(h, y2)
            if x2 <= x1 or y2 <= y1:
                continue
            crop = frame[y1:y2, x1:x2].copy()
            if crop.size == 0:
                continue

            class_name = item.get("class_name", "Objet")
            confidence = float(item.get("confidence", 0.0))
            class_id = int(item.get("class_id", index))

            try:
                result = None
                if direct is not None and getattr(direct, "session", None) is not None:
                    if getattr(direct, "input_type", "image") == "image" and hasattr(direct, "classify_image"):
                        result = direct.classify_image(crop)
                    elif extractor is not None:
                        features = extractor.extract_features(crop)
                        if features is not None and hasattr(direct, "classify_from_features"):
                            result = direct.classify_from_features(features)
                elif extractor is not None and classifier is not None:
                    features = extractor.extract_features(crop)
                    if features is not None:
                        anomalous = False
                        if anomaly_model is not None:
                            try:
                                anomalous = bool(anomaly_model.is_anomaly(features))
                            except Exception:
                                anomalous = False
                        if anomalous:
                            result = {"class_name": "Inconnu", "confidence": 1.0}
                        else:
                            result = classifier.classify_from_features(features)
                if result:
                    class_name = str(result.get("class_name", class_name))
                    confidence = float(result.get("confidence", confidence))
                    if confidence < self.conf_threshold:
                        class_name = "Incertain"
            except Exception as exc:
                _LOG.debug("Classification d'objet ignorée : %s", exc)

            if self.annotations_enabled:
                color = (0, 190, 80) if class_name not in ("Inconnu", "Incertain") else (0, 0, 220)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
                cv2.putText(annotated, f"{class_name} {confidence:.0%}",
                            (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                            0.55, color, 2, cv2.LINE_AA)

            observation = Detection(
                frame_idx=frame_idx,
                timestamp_ms=now_ms,
                class_id=class_id,
                class_name=class_name,
                confidence=confidence,
                bbox=[x1, y1, x2, y2],
            )
            observations.append(observation)
            if self.save_predictions and class_name not in ("Incertain", "Objet"):
                try:
                    self.duplicate_checker.save_image(
                        crop, class_name, self.current_source_name,
                        frame_idx, confidence
                    )
                except Exception:
                    _LOG.exception("Échec de sauvegarde d'une prédiction")
        return annotated, observations

    def process_single_image(self, image, source_name="Image"):
        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            self.error_occurred.emit("Image vide ou invalide.")
            return []
        self.current_source_name = os.path.basename(str(source_name)) or "Image"
        self._reset_session()
        annotated, observations = self._analyse_frame(image.copy(), 0)
        self.last_frame = image.copy()
        self.last_annotated_frame = annotated.copy()
        if not self.annotations_enabled:
            annotated = image.copy()
        self.frame_ready.emit(annotated)
        self.detections_history.extend(observations)
        self.detections_updated.emit(self.detections_history)
        self.tracks_changed.emit(observations, self.current_source_name)
        return observations

    # ------------------------------------------------------------------
    # UI actions and utilities
    # ------------------------------------------------------------------
    def toggle_tracking(self):
        self.tracking_enabled = not self.tracking_enabled
        return self.tracking_enabled

    def toggle_annotations(self):
        self.annotations_enabled = not self.annotations_enabled
        return self.annotations_enabled

    def capture_current_frame(self):
        frame = self.last_annotated_frame if self.last_annotated_frame is not None else self.last_frame
        if frame is None:
            return None
        try:
            capture_dir = os.path.join(self.duplicate_checker.output_dir, "captures")
            os.makedirs(capture_dir, exist_ok=True)
            filename = os.path.join(capture_dir, f"capture_{datetime.now():%Y%m%d_%H%M%S_%f}.jpg")
            if cv2.imwrite(filename, frame):
                return filename
        except Exception:
            _LOG.exception("Échec de capture")
        return None

    def _forward_progress(self, current, total, fps):
        self.fps = float(fps or self.fps or 30.0)
        self.progress_updated.emit(int(current), int(total), self.fps)

    def _forward_video_opened(self, name, total, fps):
        self.current_source_name = str(name or self.current_source_name)
        self.fps = float(fps or 30.0)
        self.video_opened.emit(self.current_source_name, int(total), self.fps)

    def _emit_live_progress(self):
        if self.current_reader is None:
            return
        current = int(getattr(self.current_reader, "current_frame_idx", 0))
        total = int(getattr(self.current_reader, "total_frames", 1_000_000))
        self.progress_updated.emit(current, total, self.fps or 30.0)

    def _reset_session(self):
        self.detections_history = []
        self._last_detection_objects = []
        self._frame_counter = 0
        self._session_started_at = datetime.now()
        self.session_prefix = datetime.now().strftime("session_%Y%m%d_%H%M%S")
        try:
            self.duplicate_checker.set_session_prefix(self.session_prefix)
            self.duplicate_checker.reset()
            self.duplicate_checker.set_save_mode(self.save_mode)
        except Exception:
            _LOG.exception("Impossible de réinitialiser le gestionnaire de doublons")

    def close(self):
        self.stop_processing()
        try:
            self.video_reader_file.close()
        except Exception:
            pass
        try:
            self.video_reader_cam.close()
        except Exception:
            pass
