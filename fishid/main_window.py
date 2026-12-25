"""Fenêtre principale de Vision Lab : acquisition, analyse et visualisation."""

from __future__ import annotations

import datetime
import json
import logging
import os
import sys
import tempfile
import uuid

import cv2

from PySide6.QtCore import QThread, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSlider,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QVBoxLayout as QVBoxLayoutDlg,
    QWidget,
)

from fishid.utils import load_app_icon, load_svg_icon
from fishid.ui.menu_bar import create_menu_bar
from fishid.ui.control_bar import create_control_bar
from fishid.ui.viewer_widget import ViewerWidget
from fishid.ui.detections_panel import DetectionsPanel
from fishid.ui.status_bar import AppStatusBar
from fishid.ui.spinner_widget import ElegantSpinner
from fishid.ui.theme import DARK_THEME, LIGHT_THEME, icon_color
from fishid.ui.shell import Shell
from fishid.ui.temporal_analysis_widget import TemporalAnalysisWidget
from fishid.ui.analytics_dashboard import AnalyticsDashboard

from fishid.controllers.model_manager import ModelManager
from fishid.controllers.video_handler import VideoHandler
from fishid.controllers.camera_handler import CameraHandler
from fishid.controllers.report_handler import ReportHandler
from fishid.controllers.history_handler import HistoryHandler
from fishid.controllers.settings_handler import SettingsHandler
from fishid.controllers.player_controls import PlayerControls
from fishid.controllers.app_controller import load_settings, save_settings

from fishid.core.duplicate_checker import DuplicateChecker
from fishid.core.session_history import SessionHistory
from fishid.controllers.video_timeline import VideoTimeline
from fishid.core.ecology import analyse, to_history_stats
from fishid.core.image_stitcher import StitcherWorker
from fishid.core.analysis_manager import AnalysisDataManager


os.environ["OPENCV_LOG_LEVEL"] = "OFF"
os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"

logger = logging.getLogger(__name__)


class FishIDApp(QMainWindow):
    """Fenêtre principale de l'application Vision Lab."""

    def __init__(self):
        super().__init__()

        self.setWindowIcon(load_app_icon())
        self.setWindowTitle("Vision Lab — Analyse et identification des espèces")
        self.setMinimumSize(1040, 680)
        self.resize(1500, 920)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)

        # Charger les paramètres utilisateur.
        self.app_settings = load_settings()
        self.current_theme = self.app_settings["theme"]
        self.apply_theme()
        self._update_icons(QColor(icon_color(self.current_theme)))

        # Déterminer le dossier de sortie.
        if getattr(sys, "frozen", False):
            appdata = os.path.join(
                os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                "Vision Lab",
            )
            default_output = os.path.join(appdata, "output")
        else:
            default_output = "output"

        output_dir = self.app_settings.get("output_dir", default_output)
        if not output_dir:
            output_dir = default_output

        # Objets métier.
        self.duplicate_checker = DuplicateChecker(output_dir=output_dir)
        self.session_history = SessionHistory(base_path=output_dir)
        saved_detector = str(
            self.app_settings.get("active_detector_model", "") or ""
        ).strip()
        self.model_manager = ModelManager(
            active_detector_path=saved_detector or None
        )

        # Écarte les anciens chemins enregistrés vers des détecteurs génériques.
        if (
            saved_detector
            and not self.model_manager.get_active_detector_relative_path()
        ):
            self.app_settings["active_detector_model"] = ""
            save_settings(self.app_settings)

        self.model_manager.load_models(use_gpu=self.app_settings["use_gpu"])

        # Création de l'interface.
        self._create_ui()
        self._create_menu_bar()

        if self.model_manager.missing:
            QMessageBox.warning(
                self,
                "Analyse indisponible",
                "Modèles non chargés : "
                + ", ".join(self.model_manager.missing)
                + f"\nDossier consulté : {self.model_manager.models_dir}",
            )

        self._create_status_bar()

        # Spinner de traitement.
        self.spinner = ElegantSpinner(
            size=60,
            color="#89B4FA",
            text="Pré-traitement vidéo...",
        )
        self.spinner.setParent(self.viewer)
        self._center_spinner()

        # Gestionnaire vidéo.
        self.video_handler = VideoHandler(
            self.model_manager,
            self.duplicate_checker,
            self.session_history,
            spinner=self.spinner,
            video_viewer=self.viewer,
        )

        self.video_handler.set_buffer_settings(
            self.app_settings.get("buffer_enabled", True),
            self.app_settings.get("buffer_frames", 60),
        )

        if hasattr(self.video_handler, "video_reader_file"):
            self.video_handler.video_reader_file.set_muted(True)

        self.video_handler.set_settings(
            mode=self.app_settings["mode"],
            frame_interval=self.app_settings["frame_interval"],
            conf_threshold=self.app_settings["conf_threshold"],
            anomaly_threshold=self.app_settings["anomaly_threshold"],
            save_predictions=self.app_settings["save_predictions"],
            save_mode=self.app_settings["save_mode"],
            use_gpu=self.app_settings["use_gpu"],
        )

        self.video_handler.buffering_started.connect(self._on_buffering_started)
        self.video_handler.buffering_finished.connect(self._on_buffering_finished)
        self.video_handler.direct_classifier = (
            self.model_manager.get_waste_direct_classifier()
        )

        self.player_controls = PlayerControls(
            self,
            self.video_handler,
            lambda: self.current_theme,
        )
        self.timeline = None

        self.analysis_manager = AnalysisDataManager()
        self.temporal_analysis_widget = TemporalAnalysisWidget(self.analysis_manager)

        self.video_handler.detections_updated.connect(self._on_detections_updated)
        self.viewer.annotation_mode_changed.connect(self._on_annotation_mode_changed)
        self.viewer.annotation_created.connect(self._save_live_annotation)
        self.viewer.annotation_updated.connect(self._save_live_annotation)

        # Gestionnaire caméra.
        def app_status_msg(message):
            self.app_status.set_ready(message)

        def stop_cb():
            """Arrête proprement le traitement avant de changer de caméra."""
            self.video_handler.stop_processing()

        def start_cb():
            """Enregistre le lecteur caméra puis démarre son traitement."""
            reader = self.video_handler.video_reader_cam
            source_name = getattr(reader, "video_path", "") or "Camera"
            self.video_handler.activate_camera_source(reader, source_name)
            self.video_handler.start_processing()

        # CameraHandler attend (processing_callback, stop_callback).
        self.camera_handler = CameraHandler(
            self.video_handler.video_reader_cam,
            app_status_msg,
            start_cb,
            stop_cb,
            session_finished_callback=self._on_remote_session_finished,
        )

        # Gestionnaires de rapports, historique et paramètres.
        self.report_handler = ReportHandler(
            self.duplicate_checker,
            self.detections_panel,
            lambda: self.app_settings["report_author"],
            lambda: self.video_handler.get_current_source_name(),
            lambda: {
                "institution": self.app_settings.get("research_institution", ""),
                "project": self.app_settings.get("research_project", ""),
                "dataset": self.app_settings.get("research_dataset", ""),
                "protocol": self.app_settings.get("research_protocol", ""),
            },
        )
        self.history_handler = HistoryHandler(self.session_history)
        self.settings_handler = SettingsHandler(
            self,
            self.model_manager,
            self.duplicate_checker,
            self.app_settings,
        )

        # Connexions des signaux.
        self.video_handler.frame_ready.connect(self.viewer.set_frame)
        self.video_handler.processing_started.connect(self._on_processing_started)
        self.video_handler.processing_stopped.connect(self._on_processing_stopped)

        # Un seul rafraîchissement toutes les 700 ms, quel que soit le débit d'images.
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(700)
        self._refresh_timer.timeout.connect(self._refresh_views)

        self.video_handler.tracks_changed.connect(self._schedule_refresh)
        self.detections_panel.reset_requested.connect(self.video_handler.new_session)
        self._saved_signature = None
        self.video_handler.processing_stopped.connect(self._save_session)
        self.video_handler.playback_finished.connect(self._save_session)
        self.video_handler.session_ending.connect(self._save_session)
        self.video_handler.error_occurred.connect(
            lambda message: self.app_status.set_ready(message)
        )
        self.video_handler.video_opened.connect(self._on_video_opened)

        self._connect_ui_signals()

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tracking_enabled = True
        self.annotations_enabled = True
        self.muted = True

    def _center_spinner(self):
        """Centre le spinner sur le viewer quelle que soit sa taille."""
        if (
            hasattr(self, "spinner")
            and self.spinner
            and hasattr(self, "viewer")
            and self.viewer
        ):
            x = (self.viewer.width() - self.spinner.width()) // 2
            y = (self.viewer.height() - self.spinner.height()) // 2
            self.spinner.move(x, y)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._center_spinner()

    def _on_buffering_started(self):
        pass

    def _on_buffering_finished(self):
        pass

    def apply_theme(self):
        self.setStyleSheet(DARK_THEME if self.current_theme == "dark" else LIGHT_THEME)

    def _create_ui(self):
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)

        self.viewer = ViewerWidget()
        self.viewer.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        # Recentrer le spinner lors du redimensionnement du viewer.
        original_resize = self.viewer.resizeEvent

        def viewer_resize_event(event):
            if original_resize:
                original_resize(event)
            self._center_spinner()

        self.viewer.resizeEvent = viewer_resize_event

        self.detections_panel = DetectionsPanel()
        self.detections_panel.setMinimumWidth(360)
        self.detections_panel.setMaximumWidth(560)

        splitter.addWidget(self.viewer)
        splitter.addWidget(self.detections_panel)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        splitter.setSizes([980, 460])

        self.control_bar = create_control_bar(self, QColor("#FFFFFF"))
        layout.addWidget(splitter, 1)
        layout.addWidget(self.control_bar)

        self.shell = Shell(
            central,
            self.session_history,
            {
                "Analyse temporelle": lambda: self._show_temporal_analysis(),
                "Historique détaillé": lambda: self._show_history(),
                "Atelier de datasets": lambda: self._show_dataset_studio(),
                "Paramètres": lambda: self._show_settings(),
            },
        )
        self.setCentralWidget(self.shell)
        self._update_icons(QColor(icon_color(self.current_theme)))

    def _create_menu_bar(self):
        create_menu_bar(self)

    def _create_status_bar(self):
        self.app_status = AppStatusBar()
        self.setStatusBar(self.app_status)
        self.app_status.performance_monitor.apply(
            bool(self.app_settings.get("performance_monitoring_enabled", False))
        )

    def _connect_ui_signals(self):
        self.viewer.capture_requested.connect(self._on_capture)
        self.viewer.reset_screen_requested.connect(self._reset_viewer_screen)
        self.viewer.mode_change_requested.connect(self._set_mode)
        self.viewer.toggle_tracking_requested.connect(self._toggle_tracking)
        self.viewer.toggle_annotations_requested.connect(self._toggle_annotations)
        self.detections_panel.export_requested.connect(self._on_export)

        # Le seek n'est déclenché qu'au relâchement du curseur.
        self._slider_was_playing = False
        self._slider_progress_slot_connected = True
        self.timeline = VideoTimeline(
            self.position_slider,
            self.lbl_time,
            self.video_handler,
        )

        self.btn_volume_icon.hide()
        self.volume_slider.hide()
        self.video_handler.video_reader_file.set_volume(0.0)

    def _resume_after_seek(self):
        handler = getattr(self, "video_handler", None)
        if handler is None or handler.current_reader is None:
            return
        handler.current_reader.play()
        handler.is_playing = True
        if hasattr(self, "player_controls"):
            self.player_controls.update_play_pause_icon()

    # ------------------------------------------------------------------
    # Actions utilisateur
    # ------------------------------------------------------------------
    def _on_load_video(self):
        self.camera_handler.stop_remote_camera()
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Charger une vidéo",
            "",
            "Vidéos (*.mp4 *.avi *.mov *.mkv *.wmv);;Tous les fichiers (*)",
        )
        if path and self.video_handler.load_video(path):
            self.app_status.set_ready(
                f"📹 Vidéo chargée : {os.path.basename(path)}. "
                "Appuyez sur Lecture pour démarrer."
            )

    def _start_processing(self):
        self.video_handler.start_processing()

    def _stop_processing(self):
        self.video_handler.stop_processing()

    def _set_mode(self, mode):
        previous_mode = self.app_settings["mode"]
        if mode == previous_mode:
            return

        self.model_manager.unload_classifier(previous_mode)
        self.app_settings["mode"] = mode
        self.video_handler.current_mode = mode
        self.detections_panel.set_mode(mode)
        self.app_status.set_ready(f"Mode {mode} sélectionné")

    def _show_history(self):
        self.history_handler.show_history(self)

    def _show_dataset_studio(self):
        """Ouvre l'espace de construction et d'échange des datasets validés."""
        from fishid.ui.dataset_studio import DatasetStudioDialog

        dialog = DatasetStudioDialog(
            self,
            self.duplicate_checker.output_dir,
            self.video_handler.session_prefix,
            project=self.app_settings.get("research_project", ""),
            research_metadata={
                "institution": self.app_settings.get("research_institution", ""),
                "project": self.app_settings.get("research_project", ""),
                "dataset": self.app_settings.get("research_dataset", ""),
                "protocol": self.app_settings.get("research_protocol", ""),
            },
        )
        dialog.exec()

    def _show_about(self):
        QMessageBox.about(
            self,
            "À propos",
            "Vision Lab v2.0\n"
            "Plateforme d'analyse et d'identification des espèces.\n"
            "Chargement de dossiers d'images intégré.",
        )

    def _show_settings(self):
        if not self.settings_handler.show():
            return

        dialog = self.settings_handler.settings_dialog
        buffer_enabled = dialog.get_buffer_enabled()
        buffer_frames = dialog.get_buffer_frames()

        self.app_settings["buffer_enabled"] = buffer_enabled
        self.app_settings["buffer_frames"] = buffer_frames
        self.video_handler.set_buffer_settings(buffer_enabled, buffer_frames)
        self.video_handler.set_settings(
            mode=self.app_settings.get("mode", "fish"),
            frame_interval=self.app_settings.get("frame_interval", 10),
            conf_threshold=self.app_settings.get("conf_threshold", 0.4),
            anomaly_threshold=self.app_settings.get("anomaly_threshold", 0.9),
            save_predictions=self.app_settings.get("save_predictions", False),
            save_mode=self.app_settings.get("save_mode", "best"),
            use_gpu=self.app_settings.get("use_gpu", False),
        )
        if hasattr(self, "app_status") and hasattr(self.app_status, "performance_monitor"):
            self.app_status.performance_monitor.apply(
                bool(self.app_settings.get("performance_monitoring_enabled", False))
            )

        self.detections_panel.set_mode(self.app_settings["mode"])
        self.current_theme = self.app_settings["theme"]
        self.apply_theme()
        self._update_icons(QColor(icon_color(self.current_theme)))
        self.app_status.set_ready("⚙️ Paramètres appliqués")

    def _show_settings_dialog(self):
        self._show_settings()

    def _open_manual_review(self):
        """Ouvre la revue de toutes les prédictions de la session courante."""
        from fishid.ui.prediction_review import PredictionReviewDialog

        # Une revue manuelle ne doit jamais concurrencer le traitement vidéo.
        if self.video_handler.is_playing:
            if not self.video_handler.pause_processing():
                QMessageBox.warning(
                    self,
                    "Mise en pause impossible",
                    "Le traitement n'a pas pu être suspendu. Réessayez avant d'ouvrir la revue.",
                )
                return
            self.player_controls.update_play_pause_icon()
            self.app_status.set_ready(
                "Traitement en pause — vous pouvez vérifier et corriger les prédictions."
            )

        detections = list(self.video_handler.detections_history or [])
        if not detections:
            QMessageBox.information(
                self,
                "Aucune prédiction",
                "Aucune prédiction n'est disponible dans cette session. "
                "Lancez une analyse avant d'ouvrir la revue scientifique.",
            )
            return

        # La revue est non destructive : les annotations humaines sont stockées
        # séparément des sorties originales du modèle.
        class_names = sorted({
            str(getattr(item, "class_name", ""))
            for item in detections
            if getattr(item, "class_name", "")
        })
        dialog = PredictionReviewDialog(
            self,
            detections,
            self.duplicate_checker.output_dir,
            self.video_handler.session_prefix,
            class_names=class_names,
        )
        dialog.exec()

    def _change_output_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Choisir le dossier de sortie")
        if path:
            self.duplicate_checker.set_output_dir(path)
            self.app_settings["output_dir"] = path
            save_settings(self.app_settings)
            self.app_status.set_ready(f"📁 Dossier de sortie modifié : {path}")

    def _on_load_image_folder(self):
        self.camera_handler.stop_remote_camera()
        folder = QFileDialog.getExistingDirectory(self, "Charger un dossier d'images")
        if not folder:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Mode de traitement")
        layout = QVBoxLayoutDlg(dialog)
        radio_single = QRadioButton(
            "Objet unique (l'image entière est classifiée)"
        )
        radio_multi = QRadioButton(
            "Plusieurs objets (détection YOLO + classification par objet)"
        )
        radio_multi.setChecked(True)
        layout.addWidget(radio_single)
        layout.addWidget(radio_multi)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        QMessageBox.information(
            self,
            "Fonctionnalité à venir",
            "Le chargement de dossiers d'images sera bientôt disponible. "
            "Utilisez une vidéo ou une webcam pour l'instant.",
        )

    def _on_webcam(self):
        self._stop_processing()
        available = []

        for index in range(5):
            capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            if capture.isOpened():
                available.append(index)
                capture.release()
            else:
                capture.release()

        if not available:
            QMessageBox.warning(self, "Aucune caméra", "Aucune webcam détectée.")
            return

        if len(available) == 1:
            index = available[0]
        else:
            items = [f"Caméra {index}" for index in available]
            item, ok = QInputDialog.getItem(
                self,
                "Choisir la webcam",
                "Plusieurs caméras détectées. Sélectionnez celle à utiliser :",
                items,
                0,
                False,
            )
            if not ok:
                return
            index = int(item.split()[-1])

        if self.video_handler.load_webcam(index):
            self.app_status.set_ready(f"📷 Webcam {index} activée")
            self.video_handler.start_processing()
        else:
            self.app_status.set_ready("🔴 Impossible d'ouvrir la webcam")

    def _on_browser_camera_requested(self):
        self.camera_handler.start_browser_camera(self)

    def _clear_viewer_frame(self):
        """Efface la dernière image sans réinitialiser les résultats de session."""
        self.video_handler.last_frame = None
        self.video_handler.last_annotated_frame = None
        self.viewer.clear_end_screen("")

    def _reset_viewer_screen(self):
        """Met en pause la source courante et vide l'écran, quel que soit le mode."""
        self.video_handler.stop_processing()
        self._clear_viewer_frame()
        self.app_status.set_ready(
            "Écran réinitialisé — la source reste ouverte et peut être relancée."
        )

    def _on_remote_session_finished(self):
        """Clôture la caméra distante et laisse le visualiseur réellement vierge."""
        self._save_session()
        self._clear_viewer_frame()
        self._refresh_views()
        self.app_status.set_ready(
            "Session distante terminée — diffusion arrêtée."
        )

    def _toggle_play_pause(self):
        self.player_controls.on_play_pause_clicked()

    def _toggle_detections_panel(self):
        self.detections_panel.setVisible(not self.detections_panel.isVisible())

    def _toggle_tracking(self):
        self.tracking_enabled = self.video_handler.toggle_tracking()
        self.app_status.set_ready(
            f"👁 Tracking {'activé' if self.tracking_enabled else 'désactivé'}"
        )

    def _toggle_annotations(self):
        self.annotations_enabled = self.video_handler.toggle_annotations()
        self.app_status.set_ready(
            f"🏷 Annotations {'affichées' if self.annotations_enabled else 'masquées'}"
        )

    def _on_export(self):
        self.report_handler.export_report(self)

    def _on_capture(self):
        filename = self.video_handler.capture_current_frame()
        if filename:
            self.app_status.set_ready(f"📷 Capture enregistrée : {filename}")
        else:
            self.app_status.set_ready("⚠️ Aucune frame à capturer")

    def _on_video_opened(self, name, total_frames, fps):
        self.position_slider.setRange(0, total_frames)
        self.position_slider.setEnabled(True)
        self.lbl_time.setEnabled(True)
        self.btn_play_pause.setEnabled(True)

    def _on_processing_started(self):
        self.btn_stop.setEnabled(True)
        self.player_controls.update_play_pause_icon()
        self.app_status.progress_bar.setVisible(True)

    def _on_processing_stopped(self):
        self.btn_stop.setEnabled(False)
        self.player_controls.update_play_pause_icon()
        self.app_status.progress_bar.setVisible(False)

    def _update_icons(self, color: QColor):
        """Met à jour toutes les icônes de l'application."""
        from fishid.ui.control_bar import update_control_bar_icons

        update_control_bar_icons(self, color)
        if hasattr(self, "header_bar"):
            self.header_bar.update_icons(color)
        if hasattr(self, "player_controls"):
            self.player_controls.update_play_pause_icon()

    def toggle_theme(self):
        """Bascule entre le thème sombre et clair."""
        self.current_theme = (
            "light" if self.current_theme == "dark" else "dark"
        )
        self.apply_theme()
        self._update_icons(QColor(icon_color(self.current_theme)))

        self.app_settings["theme"] = self.current_theme
        save_settings(self.app_settings)

        if hasattr(self, "header_bar"):
            self.header_bar.set_theme(self.current_theme)

        self.app_status.set_ready(f"🎨 Thème {self.current_theme} activé")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self._toggle_play_pause()
        elif event.key() == Qt.Key.Key_Right and self.timeline:
            self.timeline.jump(5000)
        elif event.key() == Qt.Key.Key_Left and self.timeline:
            self.timeline.jump(-5000)
        elif event.key() == Qt.Key.Key_S:
            self._on_capture()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def _volume_changed(self, value):
        volume = value / 100.0
        color = QColor(icon_color(self.current_theme))

        if hasattr(self.video_handler, "video_reader_file"):
            self.video_handler.video_reader_file.set_volume(volume)

        self.volume_slider.setToolTip(f"Volume : {value}%")
        if value == 0:
            icon_name = "volume_off.svg"
        elif value <= 30:
            icon_name = "volume_low.svg"
        elif value <= 70:
            icon_name = "volume_medium.svg"
        else:
            icon_name = "volume_up.svg"

        self.btn_volume_icon.setIcon(load_svg_icon(icon_name, color, 24))

    def _toggle_mute(self):
        self.muted = not getattr(self, "muted", False)
        color = QColor(icon_color(self.current_theme))

        if self.muted:
            self.btn_volume_icon.setIcon(
                load_svg_icon("volume_off.svg", color, 24)
            )
            self.volume_slider.setEnabled(False)
            if hasattr(self.video_handler, "video_reader_file"):
                self.video_handler.video_reader_file.set_muted(True)
        else:
            self._volume_changed(self.volume_slider.value())
            self.volume_slider.setEnabled(True)
            if hasattr(self.video_handler, "video_reader_file"):
                self.video_handler.video_reader_file.set_muted(False)

    def _on_process_image_folder(self):
        """Analyse un dossier avec progression, annulation et sauvegarde de session."""
        self._stop_processing()
        self.camera_handler.stop_remote_camera()

        folder = QFileDialog.getExistingDirectory(
            self,
            "Choisir un dossier d'images",
        )
        if not folder:
            return

        import glob

        extensions = ("*.jpg", "*.jpeg", "*.png", "*.bmp", "*.tif", "*.tiff")
        image_files = []
        for extension in extensions:
            image_files.extend(glob.glob(os.path.join(folder, extension)))
        image_files.sort(key=str.casefold)

        if not image_files:
            QMessageBox.warning(
                self,
                "Aucune image",
                f"Aucune image trouvée dans {folder}",
            )
            return

        total = len(image_files)
        progress = QProgressDialog(
            "Préparation de l'analyse…",
            "Annuler",
            0,
            total,
            self,
        )
        progress.setWindowTitle("Analyse du dossier")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setValue(0)

        self.video_handler.new_session()
        self.video_handler._batch_mode = True
        processed = 0
        skipped = 0
        cancelled = False

        try:
            for index, image_path in enumerate(image_files, start=1):
                filename = os.path.basename(image_path)
                progress.setLabelText(
                    f"Analyse de l'image {index}/{total} :\\n{filename}"
                )
                self.app_status.set_ready(
                    f"Analyse du dossier · {index}/{total} · {filename}"
                )
                QApplication.processEvents()

                # L'annulation est vérifiée entre deux images : une inférence
                # déjà lancée est laissée se terminer proprement.
                if progress.wasCanceled():
                    cancelled = True
                    break

                image = cv2.imread(image_path)
                if image is None:
                    logger.warning("Image illisible ignorée : %s", image_path)
                    skipped += 1
                    progress.setValue(index)
                    continue

                try:
                    # Une seule session cumulative pour l'ensemble du dossier.
                    self.video_handler.process_single_image(image, image_path)
                    processed += 1
                except Exception:
                    logger.exception(
                        "Échec de l'analyse de l'image : %s",
                        image_path,
                    )
                    skipped += 1

                progress.setValue(index)
                QApplication.processEvents()

                if progress.wasCanceled():
                    cancelled = True
                    break
        finally:
            self.video_handler._batch_mode = False
            progress.close()

        # Met à jour les vues et sauvegarde aussi les sessions issues d'images,
        # qui ne déclenchent pas les signaux de fin de lecture vidéo.
        self._refresh_views()
        self._save_session()

        if cancelled:
            summary = (
                f"Analyse interrompue : {processed} image(s) analysée(s), "
                f"{skipped} ignorée(s) sur {total}."
            )
        else:
            summary = (
                f"Analyse terminée : {processed}/{total} image(s) analysée(s), "
                f"{skipped} ignorée(s)."
            )

        self.app_status.set_ready(summary)
        QMessageBox.information(self, "Analyse du dossier", summary)

    def _on_analyze_single_image(self):
        """Charge puis, sur confirmation, analyse une image."""
        self._stop_processing()
        self.camera_handler.stop_remote_camera()

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Ouvrir une image",
            "",
            "Images (*.jpg *.jpeg *.png *.bmp);;Tous les fichiers (*.*)",
        )
        if not path:
            return

        image = cv2.imread(path)
        if image is None:
            QMessageBox.critical(
                self,
                "Erreur",
                f"Impossible de lire l'image : {path}",
            )
            return

        self.viewer.set_frame(image)
        self.app_status.set_ready(f"🖼️ Image chargée : {os.path.basename(path)}")

        reply = QMessageBox.question(
            self,
            "Analyser l'image",
            "Voulez-vous analyser cette image avec le pipeline IA ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )

        if reply == QMessageBox.StandardButton.Yes:
            self.video_handler.new_session()
            self.video_handler.process_single_image(image, path)

    def _show_temporal_graph(self):
        """Affiche le graphique temporel des espèces."""
        manager = self.analysis_manager
        if manager is None or not hasattr(manager, "df_detections"):
            QMessageBox.information(
                self,
                "Données insuffisantes",
                "Aucune donnée d'analyse disponible.",
            )
            return

        if manager.df_detections is None or manager.df_detections.empty:
            QMessageBox.information(
                self,
                "Données insuffisantes",
                "Aucune détection trouvée. Lancez d'abord une analyse sur une vidéo.",
            )
            return

        try:
            from fishid.ui.temporal_analysis_widget import TemporalAnalysisWidget

            dialog = QDialog(self)
            dialog.setWindowTitle("Analyse temporelle")
            dialog.setMinimumSize(900, 600)
            dialog.setModal(True)

            layout = QVBoxLayout(dialog)
            widget = TemporalAnalysisWidget(manager, dialog)
            layout.addWidget(widget)

            from PySide6.QtWidgets import QHBoxLayout

            button_layout = QHBoxLayout()
            close_button = QPushButton("Fermer")
            close_button.clicked.connect(dialog.close)
            button_layout.addStretch()
            button_layout.addWidget(close_button)
            layout.addLayout(button_layout)

            dialog.exec()

        except ImportError as exc:
            QMessageBox.critical(
                self,
                "Erreur",
                f"Impossible de charger le module d'analyse : {exc}",
            )
        except Exception as exc:
            logger.exception("Erreur d'affichage du graphique temporel.")
            QMessageBox.critical(
                self,
                "Erreur",
                f"Erreur lors de l'affichage : {exc}",
            )

    def _show_heatmap(self):
        """Affiche la carte de densité des détections."""
        manager = self.analysis_manager
        if manager is None or not hasattr(manager, "df_detections"):
            QMessageBox.information(
                self,
                "Données insuffisantes",
                "Aucune donnée d'analyse disponible.",
            )
            return

        if manager.df_detections is None or manager.df_detections.empty:
            QMessageBox.information(
                self,
                "Données insuffisantes",
                "Aucune détection trouvée. Lancez d'abord une analyse sur une vidéo.",
            )
            return

        try:
            from fishid.ui.heatmap_dialog import HeatmapDialog

            dialog = HeatmapDialog(self, manager)
            dialog.setWindowTitle("Carte de densité spatiale")
            dialog.resize(900, 700)
            dialog.exec()
        except ImportError as exc:
            QMessageBox.critical(
                self,
                "Erreur",
                f"Impossible de charger le module heatmap : {exc}",
            )
        except Exception as exc:
            logger.exception("Erreur d'affichage de la heatmap.")
            QMessageBox.critical(
                self,
                "Erreur",
                f"Erreur lors de l'affichage de la heatmap : {exc}",
            )

    def _schedule_refresh(self, *_):
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _refresh_views(self):
        """Synchronise le panneau et les analyses avec la session en cours."""
        self.detections_panel.set_registry(self.video_handler.registry)
        self.analysis_manager.load_detections(
            self.video_handler.detections_history
        )
        if self.temporal_analysis_widget.isVisible():
            self.temporal_analysis_widget.refresh()

    def _on_detections_updated(self, history):
        latest = list(getattr(self.video_handler, "_last_detection_objects", []) or [])
        self.viewer.set_detection_overlays(latest)
        self._schedule_refresh()

    def _on_annotation_mode_changed(self, enabled: bool):
        if enabled and self.video_handler.is_playing:
            if not self.video_handler.pause_processing():
                self.viewer.btn_annotate.blockSignals(True)
                self.viewer.btn_annotate.setChecked(False)
                self.viewer.btn_annotate.blockSignals(False)
                self.viewer.canvas.set_annotation_mode(False)
                QMessageBox.warning(
                    self, "Annotation indisponible",
                    "La lecture n'a pas pu être suspendue. Réessayez lorsque la vidéo est en pause.",
                )
                return
            self.player_controls.update_play_pause_icon()
        self.app_status.set_ready(
            "Mode annotation actif : dessinez un rectangle, puis saisissez son libellé."
            if enabled else "Mode annotation désactivé."
        )

    def _save_live_annotation(self, annotation: dict):
        """Persiste les corrections du lecteur sans modifier les prédictions sources."""
        if not isinstance(annotation, dict):
            return
        session = str(self.video_handler.session_prefix or "session_unknown")
        review_dir = os.path.join(self.duplicate_checker.output_dir, "reviews")
        path = os.path.join(review_dir, f"{session}_live_annotations.json")
        annotation_id = str(annotation.get("id") or annotation.get("prediction_id") or "")
        if not annotation_id:
            annotation_id = f"manual:{uuid.uuid4().hex}"
        frame_idx = int(getattr(self.video_handler, "current_frame_idx", 0) or 0)
        record = {
            "annotation_id": annotation_id,
            "session_prefix": session,
            "frame_idx": frame_idx,
            "timestamp_ms": int(frame_idx / max(float(self.video_handler.fps or 1.0), 1.0) * 1000),
            "frame_width": int(annotation.get("frame_width", 0) or 0),
            "frame_height": int(annotation.get("frame_height", 0) or 0),
            "bbox": list(annotation.get("bbox", []) or []),
            "model_prediction": annotation.get("model_prediction"),
            "human_annotation": {
                "class_name": str(annotation.get("human_label") or annotation.get("label") or "").strip(),
                "bbox": list(annotation.get("bbox", []) or []),
                "status": str(annotation.get("status") or ("corrected" if annotation.get("source") == "prediction" else "missed_detection")),
            },
            "reviewed_at": datetime.datetime.now().astimezone().isoformat(),
        }
        try:
            os.makedirs(review_dir, exist_ok=True)
            try:
                existing = json.loads(open(path, "r", encoding="utf-8").read())
                if not isinstance(existing, dict):
                    existing = {}
            except FileNotFoundError:
                existing = {}
            existing[annotation_id] = record
            fd, temporary = tempfile.mkstemp(prefix="visionlab_live_review_", suffix=".tmp", dir=review_dir)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(existing, stream, ensure_ascii=False, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.remove(temporary)
        except (OSError, ValueError, TypeError):
            logger.exception("Échec de sauvegarde d'une annotation du lecteur vidéo.")

    def _show_analytics_dashboard(self):
        """Ouvre le tableau de bord scientifique de la session courante."""
        if not hasattr(self, "analysis_manager"):
            QMessageBox.information(
                self,
                "Analyse",
                "Le gestionnaire d'analyse n'est pas initialisé.",
            )
            return
        AnalyticsDashboard(self.analysis_manager, self).exec()

    def _show_temporal_analysis(self):
        """Ouvre l'analyse temporelle intégrée au projet."""
        if not hasattr(self, "temporal_analysis_widget"):
            QMessageBox.information(
                self,
                "Analyse temporelle",
                "Le module n'est pas initialisé.",
            )
            return

        self.temporal_analysis_widget.refresh()
        self.temporal_analysis_widget.show()
        self.temporal_analysis_widget.raise_()
        self.temporal_analysis_widget.activateWindow()

    def _save_session(self):
        """Enregistre les pistes uniques de la session, une seule fois."""
        registry = self.video_handler.registry
        signature = (
            self.video_handler.session_prefix,
            len(registry.tracks),
        )
        if not registry.tracks or signature == self._saved_signature:
            return

        try:
            self.session_history.add_session(
                registry.source,
                to_history_stats(analyse(registry.summary())),
                {},
            )
            self._saved_signature = signature
            self.shell.refresh()
        except (OSError, ValueError):
            logger.exception("Échec d'enregistrement de la session")

    def closeEvent(self, event):
        """Sauvegarde la session et libère les ressources à la fermeture."""
        self._save_session()

        reply = QMessageBox.question(
            self,
            "Quitter Vision Lab",
            "Voulez-vous vraiment quitter l'application ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            event.ignore()
            return

        if hasattr(self, "settings_handler") and not self.settings_handler.shutdown():
            QMessageBox.warning(
                self,
                "Installation d'un modèle Vision Lab en cours",
                "Une opération de gestion de modèle est toujours en cours. "
                "Attendez sa fin avant de fermer l'application. "
                "La fermeture est reportée pour éviter d'interrompre l'installation.",
            )
            event.ignore()
            return

        save_settings(self.app_settings)

        try:
            self.video_handler.stop_processing()
            self.camera_handler.stop_remote_camera()

            for attribute in ("video_reader_file", "video_reader_cam"):
                reader = getattr(self.video_handler, attribute, None)
                close = getattr(reader, "close", None)
                if callable(close):
                    close()

            executor = getattr(self.video_handler, "_executor", None)
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=True)

        except Exception:
            logger.exception("Erreur pendant la fermeture de Vision Lab")

        event.accept()
