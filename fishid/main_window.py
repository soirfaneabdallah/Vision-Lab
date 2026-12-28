"""Fenêtre principale de Vision Lab : acquisition, analyse et visualisation."""

from __future__ import annotations

import datetime
import logging
import os
from pathlib import Path
import sys

import cv2

from PySide6.QtCore import QSettings, QThread, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QAbstractButton,
    QAbstractSlider,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSlider,
    QSplitter,
    QTextEdit,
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
from fishid.controllers.app_controller import load_settings, save_settings, get_settings_store

from fishid.core.duplicate_checker import DuplicateChecker
from fishid.core.session_history import SessionHistory
from fishid.controllers.video_timeline import VideoTimeline
from fishid.core.ecology import analyse, to_history_stats
from fishid.core.image_stitcher import StitcherWorker
from fishid.core.analysis_manager import AnalysisDataManager
from fishid.core.annotation_store import AnnotationStore
from fishid.core.project_manager import ProjectManager
from fishid.core.experiment_store import ExperimentStore
from fishid.core.session_persistence import persist_session_snapshot, session_signature
from fishid.core.annotation_overlays import build_frame_overlays, detections_for_frame
from fishid.core.event_log import EventLogStore, EventLogHandler
from fishid.ui.event_log_dialog import EventLogDialog
from fishid.ui.help_dialog import HelpDialog
from fishid.ui.project_manager_dialog import ProjectManagerDialog
from fishid.ui.experiment_dialog import ExperimentDialog


os.environ["OPENCV_LOG_LEVEL"] = "OFF"
os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"

logger = logging.getLogger(__name__)


class _ModelUpdateCheckWorker(QThread):
    """Vérifie en arrière-plan les versions de modèles publiées."""

    completed = Signal(object)

    def run(self):
        try:
            from fishid.services.model_release_service import fetch_published_models
            self.completed.emit({"success": True, "catalog": fetch_published_models()})
        except Exception as exc:
            self.completed.emit({"success": False, "error": str(exc)})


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

        configured_output_dir = self.app_settings.get("output_dir", default_output)
        if not configured_output_dir:
            configured_output_dir = default_output
        project_library_dir = self.app_settings.get("project_library_dir") or configured_output_dir
        # Persister les chemins effectifs dès la première exécution installée.
        # Les anciennes valeurs vides ne doivent pas rester prioritaires à chaque
        # redémarrage, et les chemins choisis par l'utilisateur restent inchangés.
        self.app_settings["output_dir"] = configured_output_dir
        self.app_settings["project_library_dir"] = project_library_dir
        self.project_manager = ProjectManager(project_library_dir)
        self.active_project = None
        active_project_id = str(self.app_settings.get("active_project_id", "") or "")
        output_dir = configured_output_dir
        if active_project_id:
            try:
                self.active_project = self.project_manager.open_project(active_project_id)
                output_dir = self.active_project["path"]
            except (OSError, ValueError, FileNotFoundError):
                self.app_settings.pop("active_project_id", None)
                output_dir = project_library_dir

        # Le stockage des expériences doit suivre le projet effectivement ouvert.
        # output_dir n'est déterminé qu'après la résolution du projet actif.
        self.experiment_store = ExperimentStore(output_dir)
        self._configure_event_log(output_dir)

        # Objets métier.
        self.duplicate_checker = DuplicateChecker(output_dir=output_dir)
        self.annotation_store = AnnotationStore(output_dir)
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
        self.video_handler.event_detector.max_missing_observations = max(
            1, int(self.app_settings.get("event_gap_frames", 5))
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
            review_each_prediction=self.app_settings.get("review_each_prediction", False),
        )

        self.video_handler.buffering_started.connect(self._on_buffering_started)
        self.video_handler.buffering_finished.connect(self._on_buffering_finished)
        self.video_handler.direct_classifier = (
            self.model_manager.get_waste_direct_classifier()
        )
        self.viewer.set_class_names(self._current_model_class_names())

        self.player_controls = PlayerControls(
            self,
            self.video_handler,
            lambda: self.current_theme,
        )
        self.timeline = None

        self.analysis_manager = AnalysisDataManager()
        self.temporal_analysis_widget = TemporalAnalysisWidget(self.analysis_manager)

        self.video_handler.detections_updated.connect(self._on_detections_updated)
        self.video_handler.review_pause_requested.connect(self._on_review_pause_requested)
        self.viewer.annotation_mode_changed.connect(self._on_annotation_mode_changed)
        self.viewer.annotation_created.connect(self._save_live_annotation)
        self.viewer.annotation_updated.connect(self._save_live_annotation)
        self.viewer.annotation_history_requested.connect(self._show_annotation_history)
        self.viewer.annotation_undo_requested.connect(self._undo_annotation)
        self.viewer.annotation_redo_requested.connect(self._redo_annotation)
        self.viewer.session_annotation_history_requested.connect(self._show_session_annotation_history)
        self._analytics_dialog = None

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
            if not self.video_handler.activate_camera_source(reader, source_name):
                self.app_status.set_ready("Session précédente non sauvegardée : changement de source annulé.")
                return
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
            self._report_metadata,
            get_analysis_manager=lambda: self.analysis_manager,
        )
        self.history_handler = HistoryHandler(self.session_history)
        self.settings_handler = SettingsHandler(
            self,
            self.model_manager,
            self.duplicate_checker,
            self.app_settings,
        )

        # Connexions des signaux.
        self.video_handler.frame_ready.connect(self._on_video_frame_ready)
        self.video_handler.inference_metrics_updated.connect(
            self.app_status.performance_monitor.set_inference_metrics
        )
        self.video_handler.video_event_detected.connect(self._on_video_event)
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
        self.video_handler.session_save_guard = self._save_session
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
        self._install_global_shortcuts()

        self._model_update_worker = None
    def _check_published_model_updates(self):
        if self._model_update_worker is not None and self._model_update_worker.isRunning():
            return
        self._model_update_worker = _ModelUpdateCheckWorker(self)
        self._model_update_worker.completed.connect(self._on_published_model_updates_checked)
        self._model_update_worker.finished.connect(self._on_model_update_worker_finished)
        self._model_update_worker.finished.connect(self._model_update_worker.deleteLater)
        self._model_update_worker.start()

    def _on_model_update_worker_finished(self):
        self._model_update_worker = None

    def _on_published_model_updates_checked(self, payload):
        if not isinstance(payload, dict) or not payload.get("success"):
            logger.info(
                "Vérification des modèles publiés ignorée : %s",
                payload.get("error", "réponse invalide") if isinstance(payload, dict) else "réponse invalide",
            )
            return
        store = getattr(self.model_manager, "version_store", None)
        if store is None:
            return
        models = payload.get("catalog", {}).get("models", [])
        updates = []
        for model in models:
            pipeline = model.get("pipeline")
            version = model.get("version")
            if pipeline not in {"fish", "waste"} or not version:
                continue
            installed_versions = {
                item.get("version")
                for item in store.list_installed(pipeline)
                if item.get("installed")
            }
            if version not in installed_versions:
                updates.append(model)
        if not updates:
            return
        lines = [
            f"• {item.get('name') or item.get('id')} — "
            f"{item.get('pipeline')} · {item.get('version')}"
            for item in updates
        ]
        QMessageBox.information(
            self,
            "Nouveaux modèles Vision Lab",
            "De nouvelles versions de modèles sont disponibles sur GitHub :\n\n"
            + "\n".join(lines)
            + "\n\nVous pouvez les consulter et les télécharger dans "
            "Paramètres → Gestion des modèles → Publications du projet Vision Lab. "
            "Aucun modèle ne sera remplacé automatiquement.",
        )

    def _install_global_shortcuts(self):
        """Centralise les raccourcis globaux et évite d'intercepter la saisie texte."""
        self._global_shortcuts = []

        def bind(sequence: str, callback, *, protect_text_input: bool = True):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)

            def invoke():
                if protect_text_input:
                    focus = QApplication.focusWidget()
                    if isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractButton, QAbstractSlider, QComboBox)):
                        return
                callback()

            shortcut.activated.connect(invoke)
            self._global_shortcuts.append(shortcut)

        bind("Space", self._toggle_play_pause)
        bind("Shift+Left", lambda: self.timeline.step_frame(-1))
        bind("Shift+Right", lambda: self.timeline.step_frame(1))
        bind("Ctrl+Shift+C", self._on_capture)
        bind("Ctrl+Shift+S", self._stop_processing)
        bind("Ctrl+Shift+R", self._reset_viewer_screen)
        bind("Ctrl+Shift+T", self._toggle_tracking)
        bind("Ctrl+Shift+A", self._toggle_annotations)
        bind("Ctrl+Shift+D", self._toggle_detections_panel)

    def _show_user_guide(self):
        """Ouvre la documentation intégrée de Vision Lab."""
        HelpDialog(self).exec()

    def show_first_run_guide(self):
        """Présente le guide une seule fois après le premier lancement installé."""
        if not getattr(sys, "frozen", False):
            return

        settings = get_settings_store()
        if settings.value("onboarding/user_guide_shown", False, type=bool):
            return

        # Enregistrer après la fermeture : si l'utilisateur ferme l'application
        # avant d'avoir vu le guide, celui-ci sera proposé au prochain lancement.
        HelpDialog(self).exec()
        settings.setValue("onboarding/user_guide_shown", True)
        settings.sync()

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
                "Historique avancé": lambda: self._show_history(),
                "Atelier de datasets": lambda: self._show_dataset_studio(),
                "Projets": lambda: self._show_projects(),
                "Laboratoire de modèles": lambda: self._show_model_lab(),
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
            self._log_event("INFO", "Vidéo chargée", {"path": path})

    def _start_processing(self):
        started = self.video_handler.start_processing()
        if started:
            self._log_event("INFO", "Analyse vidéo démarrée", {
                "source": self.video_handler.get_current_source_name(),
                "session": self.video_handler.session_prefix,
            })

    def _stop_processing(self):
        self.video_handler.stop_processing()
        self._log_event("INFO", "Analyse vidéo arrêtée", {
            "session": self.video_handler.session_prefix,
        })


    def _configure_event_log(self, output_dir: str):
        """Attache un journal local au dossier de sortie ou au projet actif."""
        self.event_log_store = EventLogStore(output_dir)
        handler = getattr(self, "_event_log_handler", None)
        if handler is None:
            handler = EventLogHandler(self.event_log_store)
            logging.getLogger().addHandler(handler)
            self._event_log_handler = handler
        else:
            handler.store = self.event_log_store
        # Le journal reste vide au premier lancement ; seules les actions
        # effectives de l'utilisateur et les avertissements/erreurs y sont inscrits.

    def _log_event(self, level: str, message: str, context=None):
        store = getattr(self, "event_log_store", None)
        if store is None:
            return
        try:
            store.append(level, "visionlab.application", message, context or {})
        except OSError:
            # Ne pas réémettre via logging : le handler courant est précisément
            # celui qui écrit dans ce journal et provoquerait une récursion.
            return

    def _show_event_log(self):
        dialog = EventLogDialog(self, self.event_log_store, self._navigate_to_video_event)
        dialog.exec()

    def _navigate_to_video_event(self, event: dict):
        context = event.get("context") or {}
        event_session = str(context.get("session_prefix") or "")
        current_session = str(self.video_handler.session_prefix or "")
        if not event_session or event_session != current_session:
            QMessageBox.information(
                self, "Navigation vers l'événement",
                "Cet événement appartient à une autre session. Ouvrez d'abord sa vidéo et sa session.",
            )
            return
        if self.video_handler.current_reader is not self.video_handler.video_reader_file:
            QMessageBox.information(
                self, "Navigation vers l'événement",
                "La navigation par frame est disponible lorsque la vidéo correspondante est ouverte.",
            )
            return
        target_frame = context.get("last_seen_frame") if context.get("event_type") == "track_exited" else context.get("frame_idx")
        try:
            frame_idx = int(target_frame)
        except (TypeError, ValueError):
            QMessageBox.warning(self, "Événement", "Le numéro de frame de cet événement est invalide.")
            return
        if not self.video_handler.seek_frame(frame_idx):
            target_time = context.get("last_seen_timestamp_ms") if context.get("event_type") == "track_exited" else context.get("timestamp_ms")
            timestamp_ms = int(target_time or 0)
            if not self.video_handler.seek_position_ms(timestamp_ms):
                QMessageBox.warning(self, "Navigation impossible", "Impossible de rejoindre la frame de l'événement.")
                return
        self.app_status.set_ready(f"Événement rejoint · frame {frame_idx}")

    def _set_mode(self, mode):
        """Applique immédiatement le pipeline choisi à toute l'application.

        Les deux classifieurs sont chargés au démarrage : ne pas décharger
        l'ancien lors d'un changement, sinon un retour vers ce mode laisserait
        le pipeline sans modèle actif.
        """
        normalized_mode = str(mode or "fish").strip().lower()
        if normalized_mode in ("waste", "dechet", "dechets", "déchets"):
            normalized_mode = "waste"
        else:
            normalized_mode = "fish"

        previous_mode = str(
            self.app_settings.get("mode", "fish") or "fish"
        ).strip().lower()
        previous_mode = (
            "waste"
            if previous_mode in {"waste", "dechet", "dechets", "déchet", "déchets"}
            else "fish"
        )

        # Une session ne doit jamais mélanger les observations de deux pipelines.
        # new_session sauvegarde d'abord le registre courant, puis réinitialise
        # le tracker et les votes sans arrêter la lecture de la vidéo.
        if previous_mode != normalized_mode and hasattr(self, "video_handler"):
            start_new_session = getattr(self.video_handler, "new_session", None)
            if callable(start_new_session) and not start_new_session():
                if hasattr(self, "app_status"):
                    self.app_status.set_ready(
                        "Changement de mode annulé : la session actuelle n'a pas pu être sauvegardée."
                    )
                return

        self.app_settings["mode"] = normalized_mode

        # Le VideoHandler lit current_mode à chaque analyse de frame : le
        # nouveau pipeline s'applique donc immédiatement à la lecture en cours.
        if hasattr(self, "video_handler"):
            self.video_handler.current_mode = normalized_mode

        if hasattr(self, "detections_panel"):
            self.detections_panel.set_mode(normalized_mode)

        if hasattr(self, "viewer"):
            self.viewer.set_class_names(self._current_model_class_names())

        if previous_mode != normalized_mode:
            self.app_status.set_ready(
                "Mode Déchets sélectionné" if normalized_mode == "waste"
                else "Mode Poissons sélectionné"
            )
            self._log_event(
                "INFO",
                "Mode de travail modifié",
                {"mode": normalized_mode},
            )

        # Le choix effectué depuis le menu principal doit survivre au redémarrage.
        save_settings(self.app_settings)

    def _show_history(self):
        self.history_handler.show_history(self)

    def _show_projects(self):
        """Gère les espaces de travail isolés et active le projet choisi."""
        if self.video_handler.is_processing:
            QMessageBox.information(
                self, "Traitement en cours",
                "Mettez d'abord l'analyse en pause ou arrêtez-la avant de changer de projet.",
            )
            return
        dialog = ProjectManagerDialog(
            self, self.project_manager,
            active_project_id=(self.active_project or {}).get("project_id", ""),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_project_id:
            return
        try:
            project = self.project_manager.open_project(dialog.selected_project_id)
        except (OSError, ValueError, FileNotFoundError) as exc:
            QMessageBox.warning(self, "Projet indisponible", str(exc))
            return
        if (self.active_project or {}).get("project_id") == project["project_id"]:
            return

        # Persiste l'ancienne session dans son projet avant que new_session()
        # ne réinitialise le registre et que les stockages ne soient remplacés.
        if not self._save_session():
            QMessageBox.warning(
                self, "Changement de projet annulé",
                "La session actuelle n'a pas pu être sauvegardée. "
                "Le projet actif n'a pas été modifié.",
            )
            return
        self.video_handler.new_session()
        project_path = project["path"]
        self.duplicate_checker.set_output_dir(project_path)
        self.annotation_store = AnnotationStore(project_path)
        self.session_history = SessionHistory(base_path=project_path)
        self.video_handler.session_history = self.session_history
        self.history_handler = HistoryHandler(self.session_history)
        self.shell.history = self.session_history
        self.active_project = project
        self.experiment_store = ExperimentStore(project_path)
        self._configure_event_log(project_path)
        self._log_event("INFO", "Projet activé", {"project_id": project["project_id"], "project_name": project.get("name")})
        self.app_settings["active_project_id"] = project["project_id"]
        self.app_settings["project_library_dir"] = str(self.project_manager.base_dir)
        self.app_settings["output_dir"] = project_path
        save_settings(self.app_settings)
        self._saved_signature = None
        self.analysis_manager.load_detections([], annotation_records={})
        self._refresh_views()
        self.shell.refresh()
        if self._analytics_dialog is not None:
            self._analytics_dialog.refresh()
        self.app_status.set_ready(f"Projet actif : {project.get('name', 'Sans nom')}")

    def _show_model_lab(self):
        """Ouvre le journal des expériences et leur comparaison."""
        dialog = ExperimentDialog(
            self, self.experiment_store,
            get_analysis=lambda: self.analysis_manager,
            get_context=self._experiment_context,
            get_predictor=self._get_benchmark_predictor,
        )
        dialog.exec()


    def _get_active_learning_predictor(self, task="classification"):
        """Évite une inférence concurrente sur le même modèle pendant la revue."""
        if self.video_handler.is_processing:
            self._stop_processing()
        return self._get_benchmark_predictor(task)

    def _get_benchmark_predictor(self, task="classification"):
        """Construit le détecteur ou classifieur actuellement chargé pour le benchmark."""
        if task == "detection_coco":
            detector = self.model_manager.get_yolo_detector()
            if detector is None or not callable(getattr(detector, "detect_objects", None)):
                raise RuntimeError("Aucun détecteur YOLO chargé pour évaluer ce dataset COCO.")
            return detector.detect_objects
        if task != "classification":
            raise RuntimeError("Format non pris en charge. Exportez la détection au format COCO JSON.")
        mode = str(self.app_settings.get("mode", "fish") or "fish").strip().lower()
        classifier = self.model_manager.get_classifier(mode)
        if classifier is None or getattr(classifier, "session", None) is None:
            raise RuntimeError(f"Aucun classifieur chargé pour le mode {mode!r}.")
        if mode in ("waste", "dechet", "dechets", "déchets"):
            input_type = getattr(classifier, "input_type", "image")
            if input_type == "image" and callable(getattr(classifier, "classify_image", None)):
                return classifier.classify_image
        extractor = self.model_manager.get_dino_extractor()
        if extractor is None or getattr(extractor, "session", None) is None:
            if callable(getattr(classifier, "classify_image", None)):
                return classifier.classify_image
            raise RuntimeError("Le backbone DINOv2 nécessaire au pipeline de classification n'est pas chargé.")
        classify_features = getattr(classifier, "classify_from_features", None)
        if not callable(classify_features):
            raise RuntimeError("Le classifieur chargé ne prend pas en charge les représentations latentes.")
        def predict(image):
            features = extractor.extract_features(image)
            result = classify_features(features)
            if isinstance(result, dict):
                result = dict(result)
                try:
                    if hasattr(features, "detach"):
                        embedding = features.detach().cpu().reshape(-1).tolist()
                    elif hasattr(features, "reshape"):
                        embedding = features.reshape(-1).tolist()
                    else:
                        embedding = list(features)
                    result.setdefault("embedding", embedding)
                except (TypeError, ValueError, AttributeError):
                    pass
            return result
        return predict

    def _experiment_context(self):
        """Capture les conditions connues de l'évaluation courante."""
        detector_path = self.model_manager.get_active_detector_path()
        dataset_name = str(self.app_settings.get("research_dataset") or "").strip()
        mode = str(self.app_settings.get("mode", "fish") or "fish").strip().lower()
        classifier = self.model_manager.get_classifier(mode)
        classifier_path = str(getattr(classifier, "model_path", "") or "")
        classifier_info = {
            "name": Path(classifier_path).stem if classifier_path else mode,
            "path": classifier_path,
        }
        if classifier_path and os.path.isfile(classifier_path):
            try:
                stat = os.stat(classifier_path)
                classifier_info["file_size_bytes"] = int(stat.st_size)
                classifier_info["modified_at"] = datetime.datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat()
            except OSError:
                pass
        detector = {
            "name": self.model_manager.get_active_detector_name(),
            "path": detector_path,
            "states": self.model_manager.get_model_states(),
        }
        if detector_path and os.path.isfile(detector_path):
            try:
                stat = os.stat(detector_path)
                detector["file_size_bytes"] = int(stat.st_size)
                detector["modified_at"] = datetime.datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat()
            except OSError:
                pass
        return {
            "dataset": {
                # Un nom saisi par l’utilisateur est une étiquette, pas une preuve
                # d’identité du dataset. Les benchmarks utilisent l’empreinte SHA-256
                # du manifeste et remplacent ce contexte avec une identité vérifiée.
                "id": None,
                "name": dataset_name or "Non renseigné",
                "identity_source": "label_only" if dataset_name else "unknown",
            },
            "model": {
                "name": classifier_info["name"],
                "classifier": classifier_info,
                "detector": detector,
                "pipeline": mode,
            },
            "configuration": {
                "frame_interval": self.app_settings.get("frame_interval", 1),
                "confidence_threshold": self.app_settings.get("conf_threshold", 0.25),
                "anomaly_threshold": self.app_settings.get("anomaly_threshold", 0.9),
                "event_gap_frames": self.app_settings.get("event_gap_frames", 5),
                "use_gpu": self.app_settings.get("use_gpu", False),
                "save_mode": self.app_settings.get("save_mode", "best"),
            },
            "source": {
                "video": self.video_handler.get_current_source_name(),
                "session_prefix": self.video_handler.session_prefix,
                "project": (self.active_project or {}).get("name", ""),
                "inference_latency_ms": self.video_handler.average_inference_ms,
                "inference_fps": self.video_handler.inference_fps,
            },
        }

    def _register_project_dataset(self, archive_path: str, manifest: dict):
        if not self.active_project:
            return
        self.project_manager.register_resource(
            self.active_project["project_id"],
            "datasets",
            str(archive_path),
            label=str(manifest.get("dataset_name") or Path(archive_path).name),
        )
        self._log_event("INFO", "Dataset enregistré dans le projet", {
            "dataset": manifest.get("dataset_name"), "archive": str(archive_path),
        })

    def _show_dataset_studio(self):
        """Ouvre l'espace de construction et d'échange des datasets validés."""
        from fishid.ui.dataset_studio import DatasetStudioDialog

        dialog = DatasetStudioDialog(
            self,
            self.duplicate_checker.output_dir,
            self.video_handler.session_prefix,
            project=(self.active_project or {}).get("name") or self.app_settings.get("research_project", ""),
            research_metadata={
                "institution": self.app_settings.get("research_institution", ""),
                "project": self.app_settings.get("research_project", ""),
                "dataset": self.app_settings.get("research_dataset", ""),
                "protocol": self.app_settings.get("research_protocol", ""),
            },
            on_dataset_created=self._register_project_dataset,
            get_predictor=self._get_active_learning_predictor,
            on_review_image_requested=self._open_image_for_annotation,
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
        self.video_handler.event_detector.max_missing_observations = max(
            1, int(self.app_settings.get("event_gap_frames", 5))
        )
        self.video_handler.set_settings(
            mode=self.app_settings.get("mode", "fish"),
            frame_interval=self.app_settings.get("frame_interval", 10),
            conf_threshold=self.app_settings.get("conf_threshold", 0.4),
            anomaly_threshold=self.app_settings.get("anomaly_threshold", 0.9),
            save_predictions=self.app_settings.get("save_predictions", False),
            save_mode=self.app_settings.get("save_mode", "best"),
            use_gpu=self.app_settings.get("use_gpu", False),
            review_each_prediction=self.app_settings.get("review_each_prediction", False),
        )
        if hasattr(self, "app_status") and hasattr(self.app_status, "performance_monitor"):
            self.app_status.performance_monitor.apply(
                bool(self.app_settings.get("performance_monitoring_enabled", False))
            )

        self.detections_panel.set_mode(self.app_settings["mode"])
        self.viewer.set_class_names(self._current_model_class_names())
        self.current_theme = self.app_settings["theme"]
        self.apply_theme()
        self._update_icons(QColor(icon_color(self.current_theme)))
        self.app_status.set_ready("⚙️ Paramètres appliqués")

    def _apply_output_dir(self, path: str) -> bool:
        """Bascule tous les stockages vers un dossier de sortie unique."""
        raw_path = str(path or "").strip()
        if not raw_path:
            return False

        target = os.path.abspath(os.path.expanduser(raw_path))
        current = os.path.abspath(
            os.path.expanduser(str(self.app_settings.get("output_dir", "output") or "output"))
        )
        if os.path.normcase(target) == os.path.normcase(current):
            return True

        try:
            os.makedirs(target, exist_ok=True)
            next_experiment_store = ExperimentStore(target)
            next_annotation_store = AnnotationStore(target)
            next_session_history = SessionHistory(base_path=target)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(
                self,
                "Dossier de sortie indisponible",
                f"Impossible de préparer le dossier choisi :\n{exc}",
            )
            return False

        if not self._save_session():
            QMessageBox.warning(
                self,
                "Changement de dossier annulé",
                "La session actuelle n'a pas pu être sauvegardée. "
                "Le dossier de sortie n'a pas été modifié.",
            )
            return False

        if not self.video_handler.new_session():
            QMessageBox.warning(
                self,
                "Changement de dossier annulé",
                "La session actuelle n'a pas pu être clôturée correctement.",
            )
            return False

        try:
            self.duplicate_checker.set_output_dir(target)
        except Exception as exc:
            logger.exception("Impossible de basculer le gestionnaire de doublons.")
            QMessageBox.warning(
                self,
                "Changement de dossier annulé",
                f"Le gestionnaire de doublons n'a pas pu être reconfiguré :\n{exc}",
            )
            return False

        self.experiment_store = next_experiment_store
        self.annotation_store = next_annotation_store
        self.session_history = next_session_history
        self.video_handler.session_history = next_session_history
        self.history_handler = HistoryHandler(next_session_history)
        self.shell.history = next_session_history
        self.active_project = None
        self._configure_event_log(target)

        self.app_settings.pop("active_project_id", None)
        self.app_settings["output_dir"] = target
        save_settings(self.app_settings)
        self.analysis_manager.load_detections([], annotation_records={})
        self._refresh_views()
        self.shell.refresh()
        self.app_status.set_ready(f"📁 Dossier de sortie modifié : {target}")
        self._log_event("INFO", "Dossier de sortie modifié", {"output_dir": target})
        return True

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


    def _report_metadata(self):
        """Capture les paramètres réels du pipeline au moment de l'export PDF."""
        mode = str(self.app_settings.get("mode", "fish") or "fish").strip().lower()
        classifier = self.model_manager.get_classifier(mode)
        classifier_path = str(getattr(classifier, "model_path", "") or "")
        model_name = Path(classifier_path).name if classifier_path else ""
        if not model_name:
            model_name = str(self.model_manager.get_active_detector_name() or "")
        latency = getattr(self.video_handler, "average_inference_ms", None)
        fps = getattr(self.video_handler, "inference_fps", None)
        return {
            "institution": self.app_settings.get("research_institution", ""),
            "project": (self.active_project or {}).get("name")
                       or self.app_settings.get("research_project", ""),
            "dataset": self.app_settings.get("research_dataset", ""),
            "protocol": self.app_settings.get("research_protocol", ""),
            "source": self.video_handler.get_current_source_name(),
            "session": self.video_handler.session_prefix,
            "mode": mode,
            "model": model_name,
            "confidence_threshold": self.app_settings.get("conf_threshold", ""),
            "frame_interval": self.app_settings.get("frame_interval", ""),
            "event_gap_frames": self.app_settings.get("event_gap_frames", 5),
            "gpu_enabled": self.app_settings.get("use_gpu", False),
            "inference_latency": f"{float(latency):.2f} ms" if latency is not None else "",
            "inference_fps": f"{float(fps):.2f} FPS" if fps is not None else "",
        }

    def _on_export(self):
        saved_path = self.report_handler.export_report(self)
        if saved_path:
            self._log_event("INFO", "Rapport PDF exporté", {"path": str(saved_path)})

    def _on_capture(self):
        filename = self.video_handler.capture_current_frame()
        if filename:
            self._log_event("INFO", "Capture de frame enregistrée", {"path": filename})
            self.app_status.set_ready(f"📷 Capture enregistrée : {filename}")
        else:
            self.app_status.set_ready("⚠️ Aucune frame à capturer")

    def _on_video_opened(self, name, total_frames, fps):
        self.position_slider.setRange(0, total_frames)
        self.position_slider.setEnabled(True)
        self.lbl_time.setEnabled(True)
        self.btn_play_pause.setEnabled(True)
        is_file = self.video_handler.current_reader is self.video_handler.video_reader_file
        self.btn_previous_frame.setEnabled(is_file and total_frames > 0)
        self.btn_next_frame.setEnabled(is_file and total_frames > 0)
        self.playback_speed_combo.setEnabled(is_file)
        if is_file:
            self.video_handler.set_playback_speed(
                self.playback_speed_combo.currentData() or 1.0
            )
        else:
            self.playback_speed_combo.setToolTip(
                "La vitesse variable est disponible pour les fichiers vidéo, pas pour les flux caméra."
            )

    def _on_playback_speed_changed(self, _index):
        speed = self.playback_speed_combo.currentData()
        if speed is None:
            return
        if self.video_handler.set_playback_speed(speed):
            self.app_status.set_ready(
                f"Vitesse de lecture réglée à {self.playback_speed_combo.currentText()}."
            )
        elif self.video_handler.current_reader is not None:
            self.app_status.set_ready(
                "La vitesse variable est disponible uniquement pour les fichiers vidéo."
            )


    def _on_video_event(self, event: dict):
        event_type = str(event.get("event_type") or "video_event")
        labels = {
            "track_entered": "Objet suivi apparu",
            "track_classified": "Objet suivi identifié",
            "track_reclassified": "Classe d'un objet suivi modifiée",
            "track_exited": "Objet suivi disparu",
        }
        self._log_event(
            "INFO",
            f"{labels.get(event_type, 'Événement vidéo')} [{event_type}]",
            {
                **event,
                "session_prefix": self.video_handler.session_prefix,
                "source": self.video_handler.get_current_source_name(),
            },
        )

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

        if hasattr(self, "temporal_analysis_widget"):
            self.temporal_analysis_widget.set_theme(self.current_theme)
        if self._analytics_dialog is not None and self._analytics_dialog.isVisible():
            self._analytics_dialog._apply_theme()

        self.app_settings["theme"] = self.current_theme
        save_settings(self.app_settings)

        if hasattr(self, "header_bar"):
            self.header_bar.set_theme(self.current_theme)

        self.app_status.set_ready(f"🎨 Thème {self.current_theme} activé")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self._toggle_play_pause()
        elif event.key() == Qt.Key.Key_Right and self.timeline:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.timeline.step_frame(1)
            else:
                self.timeline.jump(5000)
        elif event.key() == Qt.Key.Key_Left and self.timeline:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.timeline.step_frame(-1)
            else:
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

        self.video_handler.new_session()
        self.video_handler.current_source_name = os.path.basename(path)
        self.video_handler.last_frame = image.copy()
        self.video_handler.current_frame_idx = 0
        if reply == QMessageBox.StandardButton.Yes:
            self.video_handler.process_single_image(image, path)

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

    def _on_review_pause_requested(self, frame_idx: int, prediction_count: int):
        """Informe l'utilisateur qu'une frame est arrêtée pour révision."""
        if hasattr(self, "player_controls"):
            self.player_controls.update_play_pause_icon()
        if hasattr(self, "app_status"):
            self.app_status.set_ready(
                f"Révision en pause — frame {int(frame_idx)} : "
                f"{int(prediction_count)} prédiction(s). Corrigez les boîtes "
                "souhaitées, puis cliquez sur Lecture pour continuer."
            )

    def _current_model_class_names(self):
        """Retourne les classes du classifieur actif, pas le registre des pistes."""
        mode = str(self.app_settings.get("mode", "fish")).strip().lower()
        if mode == "waste":
            classifier = self.model_manager.get_waste_direct_classifier()
            if classifier is None:
                classifier = self.model_manager.get_classifier("waste")
        else:
            classifier = self.model_manager.get_classifier("fish")
        names = getattr(classifier, "class_names", None)
        if isinstance(names, (list, tuple, set)):
            return [str(name) for name in names if str(name).strip()]
        return []

    def _schedule_refresh(self, *_):
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _refresh_views(self):
        """Synchronise les analyses avec les prédictions et annotations persistées."""
        self.detections_panel.set_registry(self.video_handler.registry)
        self.viewer.set_class_names(self._current_model_class_names())
        try:
            all_annotations = self.annotation_store.load_records()
            current_session = str(self.video_handler.session_prefix or "")
            annotation_records = {
                key: value for key, value in all_annotations.items()
                if isinstance(value, dict)
                and str(value.get("session_prefix") or "") == current_session
            }
        except (OSError, ValueError):
            logger.exception("Impossible de charger les annotations pour l'analyse.")
            annotation_records = {}
        self._annotation_records_cache = annotation_records
        self.analysis_manager.load_detections(
            self.video_handler.detections_history,
            annotation_records=annotation_records,
        )
        self._refresh_frame_annotation_overlays()
        if self.temporal_analysis_widget.isVisible():
            self.temporal_analysis_widget.refresh()
        if self._analytics_dialog is not None and self._analytics_dialog.isVisible():
            self._analytics_dialog.refresh()

    def _on_video_frame_ready(self, frame):
        """Affiche la frame puis les annotations propres à cette frame."""
        self.viewer.set_frame(frame)
        self._refresh_frame_annotation_overlays()

    def _refresh_frame_annotation_overlays(self):
        """Synchronise les boîtes du lecteur avec la frame et la session courantes."""
        if not hasattr(self, "_annotation_records_cache"):
            try:
                records = self.annotation_store.load_records()
                session = str(self.video_handler.session_prefix or "")
                self._annotation_records_cache = {
                    key: value for key, value in records.items()
                    if isinstance(value, dict)
                    and str(value.get("session_prefix") or "") == session
                }
            except (OSError, ValueError):
                logger.exception("Impossible de charger les annotations du lecteur.")
                self._annotation_records_cache = {}
        current_frame = int(getattr(self.video_handler, "current_frame_idx", -1))
        frame_detections = detections_for_frame(
            history=self.video_handler.detections_history,
            latest=getattr(self.video_handler, "_last_detection_objects", []),
            frame_idx=current_frame,
            is_playing=bool(getattr(self.video_handler, "is_playing", False)),
        )
        overlays = build_frame_overlays(
            detections=frame_detections,
            annotation_records=self._annotation_records_cache,
            session_prefix=str(self.video_handler.session_prefix or ""),
            frame_idx=current_frame,
        )
        self.viewer.set_detection_overlays(overlays)

    def _on_detections_updated(self, history):
        self._refresh_frame_annotation_overlays()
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
        """Archive la frame, les coordonnées XYXY, le crop de classe et le label YOLO."""
        if not isinstance(annotation, dict):
            return
        source_path = str(annotation.get("source_image_path") or "")
        frame = cv2.imread(source_path) if source_path and os.path.isfile(source_path) else None
        if frame is None:
            frame = getattr(self.video_handler, "last_frame", None)
        if frame is None:
            logger.warning("Annotation ignorée : aucune frame source disponible.")
            return
        session = str(self.video_handler.session_prefix or "session_unknown")
        frame_idx = int(annotation.get("frame_idx", getattr(self.video_handler, "current_frame_idx", 0)) or 0)
        timestamp_ms = int(annotation.get(
            "timestamp_ms",
            frame_idx / max(float(self.video_handler.fps or 1.0), 1.0) * 1000,
        ))
        try:
            record = self.annotation_store.save(
                session_prefix=session, frame_idx=frame_idx,
                timestamp_ms=timestamp_ms, frame=frame, annotation=annotation,
            )
            if not hasattr(self, "_annotation_records_cache"):
                self._annotation_records_cache = {}
            self._annotation_records_cache[str(record.get("annotation_id") or "")] = record
            self.app_status.set_ready(
                f"Annotation enregistrée · {record['human_annotation']['class_name']} · frame {frame_idx}"
            )
            # Met à jour immédiatement les KPI, tableaux et graphiques : aucune
            # attente du prochain événement de détection vidéo.
            self._refresh_views()
        except (OSError, ValueError, TypeError):
            logger.exception("Échec d'archivage de l'annotation.")
            QMessageBox.warning(
                self, "Annotation non enregistrée",
                "La boîte reste affichée, mais son image ou ses coordonnées n'ont pas pu être archivées. "
                "Vérifiez le dossier de sortie et réessayez.",
            )


    def _apply_annotation_history_operation(self, annotation_id: str, operation: str):
        try:
            record = getattr(self.annotation_store, operation)(str(annotation_id))
            current_session = str(self.video_handler.session_prefix or "")
            current_frame = int(getattr(self.video_handler, "current_frame_idx", -1))
            if (str(record.get("session_prefix") or "") == current_session
                    and int(record.get("frame_idx", -2)) == current_frame):
                self.viewer.apply_restored_annotation(record)
            self._refresh_views()
            action = "Annulation" if operation == "undo" else "Rétablissement"
            self.app_status.set_ready(
                f"{action} effectuée · frame {record.get('frame_idx')} · "
                f"révision {record.get('revision')}"
            )
        except (OSError, ValueError, TypeError, KeyError) as exc:
            logger.exception("Opération %s impossible pour l'annotation %s.", operation, annotation_id)
            QMessageBox.information(self, "Historique des annotations", str(exc))

    def _undo_annotation(self, annotation_id: str):
        self._apply_annotation_history_operation(annotation_id, "undo")

    def _redo_annotation(self, annotation_id: str):
        self._apply_annotation_history_operation(annotation_id, "redo")

    def _show_annotation_history(self, annotation_id: str):
        """Affiche les révisions d'une annotation et restaure celle choisie."""
        try:
            history = self.annotation_store.load_history(str(annotation_id))
        except (OSError, ValueError):
            logger.exception("Impossible de charger l'historique de l'annotation %s.", annotation_id)
            QMessageBox.warning(self, "Historique indisponible",
                                "Le journal de cette annotation est illisible.")
            return
        revisions = [event for event in history
                     if isinstance(event, dict) and isinstance(event.get("after"), dict)]
        if not revisions:
            QMessageBox.information(self, "Historique",
                                    "Aucune révision enregistrée pour cette annotation.")
            return
        revisions.sort(key=lambda event: int(event.get("revision", 0)), reverse=True)
        choices = []
        for event in revisions:
            snapshot = event["after"]
            human = snapshot.get("human_annotation") or {}
            label = str(human.get("class_name") or "Sans classe")
            bbox = human.get("bbox") or snapshot.get("bbox") or []
            timestamp = str(event.get("timestamp") or "").replace("T", " ")[:19]
            action = str(event.get("action") or "modification")
            choices.append(
                f"Révision {int(event.get('revision', 0))} · {label} · "
                f"{action} · {timestamp} · boîte {bbox}"
            )
        selected, accepted = QInputDialog.getItem(
            self, "Historique des annotations",
            "Choisissez la révision à restaurer (une nouvelle révision sera créée) :",
            choices, 0, False,
        )
        if not accepted or selected not in choices:
            return
        selected_event = revisions[choices.index(selected)]
        revision = int(selected_event.get("revision", 0))
        confirm = QMessageBox.question(
            self, "Confirmer la restauration",
            f"Restaurer la révision {revision} ?\n"
            "La révision actuelle sera conservée dans l'historique.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        try:
            record = self.annotation_store.restore_revision(str(annotation_id), revision)
            current_session = str(self.video_handler.session_prefix or "")
            current_frame = int(getattr(self.video_handler, "current_frame_idx", -1))
            if (str(record.get("session_prefix") or "") == current_session
                    and int(record.get("frame_idx", -2)) == current_frame):
                self.viewer.apply_restored_annotation(record)
            self._refresh_views()
            self.app_status.set_ready(
                f"Révision {revision} restaurée · frame {record.get('frame_idx')} · "
                f"nouvelle révision {record.get('revision')}"
            )
        except (OSError, ValueError, TypeError, KeyError) as exc:
            logger.exception("Échec de restauration de la révision %s.", revision)
            QMessageBox.warning(
                self, "Restauration impossible",
                f"La révision n'a pas pu être restaurée.\n{exc}",
            )

    def _show_session_annotation_history(self):
        """Historique global de la session, y compris les faux positifs supprimés."""
        session = str(self.video_handler.session_prefix or "")
        if not session:
            QMessageBox.information(self, "Historique", "Aucune session active.")
            return
        try:
            all_events = self.annotation_store.load_history()
        except (OSError, ValueError):
            logger.exception("Impossible de charger l'historique global des annotations.")
            QMessageBox.warning(self, "Historique indisponible", "Le journal des annotations est illisible.")
            return
        events = [event for event in all_events
                  if isinstance(event, dict)
                  and isinstance(event.get("after"), dict)
                  and str(event["after"].get("session_prefix") or "") == session]
        if not events:
            QMessageBox.information(self, "Historique", "Aucune annotation enregistrée dans cette session.")
            return
        events.sort(key=lambda event: str(event.get("timestamp") or ""), reverse=True)
        choices = []
        for event in events:
            snapshot = event["after"]
            human = snapshot.get("human_annotation") or {}
            annotation_id = str(event.get("annotation_id") or "")
            revision = int(event.get("revision", 0))
            label = str(human.get("class_name") or "Sans classe")
            status = str(human.get("status") or "inconnu")
            action = str(event.get("action") or "modification")
            frame_idx = int(snapshot.get("frame_idx", 0))
            timestamp = str(event.get("timestamp") or "").replace("T", " ")[:19]
            choices.append(
                f"Frame {frame_idx} · {label} · {status} · {action} · "
                f"révision {revision} · {timestamp} · {annotation_id}"
            )
        selected, accepted = QInputDialog.getItem(
            self, "Historique de la session",
            "Sélectionnez une révision à restaurer :", choices, 0, False,
        )
        if not accepted or selected not in choices:
            return
        event = events[choices.index(selected)]
        annotation_id = str(event.get("annotation_id") or "")
        revision = int(event.get("revision", 0))
        answer = QMessageBox.question(
            self, "Confirmer la restauration",
            f"Restaurer l'annotation {annotation_id}, révision {revision} ?\n"
            "La suppression ou les corrections précédentes seront conservées dans le journal.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            record = self.annotation_store.restore_revision(annotation_id, revision)
            current_frame = int(getattr(self.video_handler, "current_frame_idx", -1))
            if (str(record.get("session_prefix") or "") == session
                    and int(record.get("frame_idx", -2)) == current_frame):
                self.viewer.apply_restored_annotation(record)
            self._refresh_views()
            self.app_status.set_ready(
                f"Annotation restaurée · frame {record.get('frame_idx')} · "
                f"nouvelle révision {record.get('revision')}"
            )
        except (OSError, ValueError, TypeError, KeyError) as exc:
            logger.exception("Échec de restauration depuis l'historique global.")
            QMessageBox.warning(self, "Restauration impossible", f"La révision n'a pas pu être restaurée.\n{exc}")

    def _on_import_image_for_annotation(self):
        """Charge une image source sans inférence afin de dessiner ses annotations."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Importer une image à annoter", "",
            "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff);;Tous les fichiers (*.*)",
        )
        if path:
            self._open_image_for_annotation(path)

    def _open_image_for_annotation(self, path: str):
        """Ouvre une image choisie dans l'atelier pour l'annoter manuellement."""
        self._stop_processing()
        self.camera_handler.stop_remote_camera()
        image = cv2.imread(str(path))
        if image is None:
            QMessageBox.critical(self, "Image illisible", f"Impossible de lire : {path}")
            return
        self.video_handler.new_session()
        self.video_handler.current_source_name = os.path.basename(path)
        self.video_handler.current_frame_idx = 0
        self.video_handler.last_frame = image.copy()
        self.video_handler.last_annotated_frame = image.copy()
        self.viewer.set_frame(image)
        self.viewer.set_detection_overlays([])
        self._log_event("INFO", "Image ouverte pour annotation", {"path": str(path)})
        self.app_status.set_ready(
            f"Image prête à annoter : {os.path.basename(path)}. Activez « Annoter »."
        )

    def _show_analytics_dashboard(self):
        """Ouvre le tableau de bord scientifique de la session courante."""
        if not hasattr(self, "analysis_manager"):
            QMessageBox.information(
                self,
                "Analyse",
                "Le gestionnaire d'analyse n'est pas initialisé.",
            )
            return
        if self._analytics_dialog is not None:
            self._analytics_dialog.refresh()
            self._analytics_dialog.show()
            self._analytics_dialog.raise_()
            self._analytics_dialog.activateWindow()
            return
        self._analytics_dialog = AnalyticsDashboard(self.analysis_manager, self)
        self._analytics_dialog.setModal(False)
        self._analytics_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._analytics_dialog.destroyed.connect(
            lambda *_: setattr(self, "_analytics_dialog", None)
        )
        self._analytics_dialog.show()
        self._analytics_dialog.raise_()
        self._analytics_dialog.activateWindow()

    def _show_temporal_analysis(self):
        """Ouvre l'analyse temporelle intégrée au projet."""
        if not hasattr(self, "temporal_analysis_widget"):
            QMessageBox.information(
                self,
                "Analyse temporelle",
                "Le module n'est pas initialisé.",
            )
            return

        self.temporal_analysis_widget.set_theme(self.current_theme)
        self.temporal_analysis_widget.refresh()
        self.temporal_analysis_widget.show()
        self.temporal_analysis_widget.raise_()
        self.temporal_analysis_widget.activateWindow()

    def _save_session(self):
        """Enregistre les pistes uniques de la session, une seule fois.

        Retourne False si la persistance échoue afin qu'un changement de projet
        ou de dossier ne puisse pas effacer silencieusement la session courante.
        """
        registry = self.video_handler.registry
        signature = session_signature(
            registry, self.video_handler.session_prefix
        )
        if not registry.tracks or signature == self._saved_signature:
            return True

        try:
            persist_session_snapshot(
                registry=registry,
                session_prefix=self.video_handler.session_prefix,
                session_history=self.session_history,
                active_project=self.active_project,
                project_manager=self.project_manager,
                stats_builder=lambda summary: to_history_stats(analyse(summary)),
                mode=self.video_handler.current_mode,
            )
            self._saved_signature = signature
            self._log_event("INFO", "Session sauvegardée", {
                "session": self.video_handler.session_prefix,
                "source": registry.source, "track_count": len(registry.tracks),
            })
            self.shell.refresh()
            return True
        except (OSError, ValueError, TypeError):
            logger.exception("Échec d'enregistrement de la session")
            return False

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

        update_worker = getattr(self, "_model_update_worker", None)
        if update_worker is not None and update_worker.isRunning():
            if not update_worker.wait(16000):
                QMessageBox.warning(
                    self,
                    "Vérification des modèles",
                    "La vérification des publications GitHub est toujours en cours. "
                    "Attendez sa fin avant de quitter.",
                )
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
        self._log_event("INFO", "Fermeture de Vision Lab")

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

        handler = getattr(self, "_event_log_handler", None)
        if handler is not None:
            logging.getLogger().removeHandler(handler)
            handler.close()
            self._event_log_handler = None
        event.accept()
