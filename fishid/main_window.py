# fishid/main_window.py
import logging
import sys
import os
import datetime
import cv2
from PySide6.QtWidgets import (
    QMainWindow, QToolButton, QWidget, QVBoxLayout, QSplitter,
    QMessageBox, QFileDialog, QInputDialog, QSizePolicy, QPushButton, QSlider, QLabel, QDialog,
    QVBoxLayout as QVBoxLayoutDlg, QRadioButton, QDialogButtonBox, QProgressDialog, QApplication
)

from PySide6.QtCore import QThread, Qt, QTimer, Signal, Slot, QSize
from PySide6.QtGui import QColor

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
from fishid.ui.camera_dialog import CameraDialog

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


class FishIDApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(load_app_icon())
        self.setWindowTitle("Vision Lab — Analyse et identification des espèces")
        self.setMinimumSize(1040, 680)
        self.resize(1500, 920)
        self.setWindowFlags(Qt.FramelessWindowHint)

        # Charger paramètres
        self.app_settings = load_settings()
        self.current_theme = self.app_settings["theme"]
        self.apply_theme()
        self._update_icons(QColor(icon_color(self.current_theme)))

        # Déterminer output_dir
        if getattr(sys, 'frozen', False):
            appdata = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'Vision Lab')
            default_output = os.path.join(appdata, 'output')
        else:
            default_output = "output"
        output_dir = self.app_settings.get("output_dir", default_output)
        if not output_dir:
            output_dir = default_output

        # Core objects
        self.duplicate_checker = DuplicateChecker(output_dir=output_dir)
        self.session_history = SessionHistory(base_path=output_dir)
        self.model_manager = ModelManager()
        self.model_manager.load_models(use_gpu=self.app_settings["use_gpu"])

        # Création de l'interface (UI)
        self._create_ui()
        self._create_menu_bar()
        if self.model_manager.missing:
            QMessageBox.warning(
                None, "Analyse indisponible",
                "Modèles non chargés : " + ", ".join(self.model_manager.missing)
                + f"\nDossier consulté : {self.model_manager.models_dir}")
        self._create_status_bar()

        # Créer le spinner
        self.spinner = ElegantSpinner(size=60, color="#89B4FA", text="Pré-traitement vidéo...")
        self.spinner.setParent(self.viewer)
        self._center_spinner()

        # Handlers (dépendent des widgets UI)
        self.video_handler = VideoHandler(
            self.model_manager,
            self.duplicate_checker,
            self.session_history,
            spinner=self.spinner,
            video_viewer=self.viewer
        )

        # Appliquer les paramètres du buffer
        self.video_handler.set_buffer_settings(
            self.app_settings.get("buffer_enabled", True),
            self.app_settings.get("buffer_frames", 60)
        )

        # Désactiver le son par défaut (muted = True)
        if hasattr(self.video_handler, 'video_reader_file'):
            self.video_handler.video_reader_file.set_muted(True)

        self.video_handler.set_settings(
            mode=self.app_settings["mode"],
            frame_interval=self.app_settings["frame_interval"],
            conf_threshold=self.app_settings["conf_threshold"],
            anomaly_threshold=self.app_settings["anomaly_threshold"],
            save_predictions=self.app_settings["save_predictions"],
            save_mode=self.app_settings["save_mode"],
            use_gpu=self.app_settings["use_gpu"]
        )

        # Connecter les signaux de buffering
        self.video_handler.buffering_started.connect(self._on_buffering_started)
        self.video_handler.buffering_finished.connect(self._on_buffering_finished)
        self.video_handler.direct_classifier = self.model_manager.get_waste_direct_classifier()
        
        # création de player_controls
        self.player_controls = PlayerControls(self, self.video_handler, lambda: self.current_theme)
        self.timeline = None  # créé après la barre de contrôle
        
        self.analysis_manager = AnalysisDataManager()
        self.temporal_analysis_widget = TemporalAnalysisWidget(self.analysis_manager)
        
        self.video_handler.detections_updated.connect(self._on_detections_updated)

        # Camera handler
        def app_status_msg(msg):
            self.app_status.set_ready(msg)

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
        # L'ordre est important : les callbacks étaient auparavant inversés.
        self.camera_handler = CameraHandler(
            self.video_handler.video_reader_cam,
            app_status_msg,
            start_cb,
            stop_cb
        )

        # Report handler
        self.report_handler = ReportHandler(
            self.duplicate_checker, self.detections_panel,
            lambda: self.app_settings["report_author"],
            lambda: self.video_handler.get_current_source_name()
        )

        # History handler
        self.history_handler = HistoryHandler(self.session_history)

        # Settings handler
        self.settings_handler = SettingsHandler(
            self, self.model_manager, self.duplicate_checker, self.app_settings
        )


        # Connexions des signaux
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
        self.video_handler.error_occurred.connect(lambda msg: self.app_status.set_ready(msg))
        self.video_handler.video_opened.connect(self._on_video_opened)

        self._connect_ui_signals()

        self.setFocusPolicy(Qt.StrongFocus)
        self.tracking_enabled = True
        self.annotations_enabled = True
        self.muted = True
        
    def _center_spinner(self):
        """Centre le spinner sur le viewer quelle que soit sa taille."""
        if hasattr(self, 'spinner') and self.spinner and hasattr(self, 'viewer') and self.viewer:
            viewer_width = self.viewer.width()
            viewer_height = self.viewer.height()
            spinner_width = self.spinner.width()
            spinner_height = self.spinner.height()
            x = (viewer_width - spinner_width) // 2
            y = (viewer_height - spinner_height) // 2
            self.spinner.move(x, y)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._center_spinner()

    def _on_buffering_started(self):
        pass

    def _on_buffering_finished(self):
        pass

    def apply_theme(self):
        if self.current_theme == "dark":
            self.setStyleSheet(DARK_THEME)
        else:
            self.setStyleSheet(LIGHT_THEME)

    def _create_ui(self):
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(2)

        self.viewer = ViewerWidget()
        self.viewer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        # Overwrite resizeEvent du viewer pour recentrer le spinner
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

        self.shell = Shell(central, self.session_history, {
            "Analyse temporelle": lambda: self._show_temporal_analysis(),
            "Historique détaillé": lambda: self._show_history(),
            "Paramètres": lambda: self._show_settings(),
        })
        self.setCentralWidget(self.shell)
        self._update_icons(QColor(icon_color(self.current_theme)))

    def _create_menu_bar(self):
        create_menu_bar(self)

    def _create_status_bar(self):
        self.app_status = AppStatusBar()
        self.setStatusBar(self.app_status)

    def _connect_ui_signals(self):
        self.viewer.capture_requested.connect(self._on_capture)
        self.viewer.mode_change_requested.connect(self._set_mode)
        self.viewer.toggle_tracking_requested.connect(self._toggle_tracking)
        self.viewer.toggle_annotations_requested.connect(self._toggle_annotations)
        self.detections_panel.export_requested.connect(self._on_export)

        # Le curseur ne déclenche le seek qu'au relâchement. Cela évite de
        # lancer des dizaines de seek pendant le déplacement de la souris.
        self._slider_was_playing = False
        self._slider_progress_slot_connected = True
        self.timeline = VideoTimeline(self.position_slider, self.lbl_time, self.video_handler)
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
            self, "Charger une vidéo", "",
            "Vidéos (*.mp4 *.avi *.mov *.mkv *.wmv);;Tous les fichiers (*)"
        )
        if path and self.video_handler.load_video(path):
            self.app_status.set_ready(f"📹 Vidéo chargée : {os.path.basename(path)}. Appuyez sur Lecture pour démarrer.")

    def _start_processing(self):
        self.video_handler.start_processing()

    def _stop_processing(self):
        self.video_handler.stop_processing()

    def _set_mode(self, mode):
        previous_mode = self.app_settings["mode"]

        if mode != previous_mode:
            self.model_manager.unload_classifier(previous_mode)

            self.app_settings["mode"] = mode
            self.video_handler.current_mode = mode
            self.detections_panel.set_mode(mode)

            self.app_status.set_ready(
                f"Mode {mode} sélectionné"
            )

    def _show_history(self):
        self.history_handler.show_history(self)

    def _show_about(self):
        QMessageBox.about(self, "À propos", "Vision Lab v2.0\\nPlateforme d'analyse et d'identification des espèces.\\nChargement de dossiers d'images intégré.")

    def _show_settings(self):
        if self.settings_handler.show():
            buffer_enabled = self.settings_handler.settings_dialog.get_buffer_enabled()
            buffer_frames = self.settings_handler.settings_dialog.get_buffer_frames()
            
            self.app_settings["buffer_enabled"] = buffer_enabled
            self.app_settings["buffer_frames"] = buffer_frames
            
            self.video_handler.set_buffer_settings(buffer_enabled, buffer_frames)
            
            self.detections_panel.set_mode(self.app_settings["mode"])
            self.current_theme = self.app_settings["theme"]
            self.apply_theme()
            color = QColor(icon_color(self.current_theme))
            self._update_icons(color)
            self.app_status.set_ready("⚙️ Paramètres appliqués")

    def _show_settings_dialog(self):
        self._show_settings()

    def _open_manual_review(self):
        from fishid.ui.manual_review import ManualReviewDialog
        if not self.video_handler.session_prefix:
            QMessageBox.warning(self, "Aucune session", "Aucune analyse en cours.")
            return
        class_names = list(self.model_manager.classifier_fish.class_names) + ["Inconnu", "Incertain"]
        dialog = ManualReviewDialog(
            self,
            self.duplicate_checker.output_dir,
            class_names,
            session_prefix=self.video_handler.session_prefix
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
        dlg = QDialog(self)
        dlg.setWindowTitle("Mode de traitement")
        layout = QVBoxLayoutDlg(dlg)
        radio_single = QRadioButton("Objet unique (l'image entière est classifiée)")
        radio_multi = QRadioButton("Plusieurs objets (détection YOLO + classification par objet)")
        radio_multi.setChecked(True)
        layout.addWidget(radio_single)
        layout.addWidget(radio_multi)
        btnbox = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btnbox.accepted.connect(dlg.accept)
        btnbox.rejected.connect(dlg.reject)
        layout.addWidget(btnbox)
        if dlg.exec() != QDialog.Accepted:
            return
        single_object = radio_single.isChecked()
        QMessageBox.information(self, "Fonctionnalité à venir",
                                "Le chargement de dossiers d'images sera bientôt disponible. "
                                "Utilisez une vidéo ou une webcam pour l'instant.")

    def _on_webcam(self):
        self._stop_processing()
        available = []
        for i in range(5):
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap.isOpened():
                available.append(i)
                cap.release()
        if not available:
            QMessageBox.warning(self, "Aucune caméra", "Aucune webcam détectée.")
            return
        if len(available) == 1:
            idx = available[0]
        else:
            items = [f"Caméra {i}" for i in available]
            item, ok = QInputDialog.getItem(
                self,
                "Choisir la webcam",
                "Plusieurs caméras détectées. Sélectionnez celle à utiliser :",
                items,
                0,
                False
            )
            if not ok:
                return
            idx = int(item.split()[-1])
        if self.video_handler.load_webcam(idx):
            self.app_status.set_ready(f"📷 Webcam {idx} activée")
            self.video_handler.start_processing()
        else:
            self.app_status.set_ready("🔴 Impossible d'ouvrir la webcam")

    def _on_browser_camera_requested(self):
        self.camera_handler.start_browser_camera(self)

    def _toggle_play_pause(self):
        self.player_controls.on_play_pause_clicked()

    def _toggle_detections_panel(self):
        self.detections_panel.setVisible(not self.detections_panel.isVisible())

    def _toggle_tracking(self):
        self.tracking_enabled = self.video_handler.toggle_tracking()
        self.app_status.set_ready(f"👁 Tracking {'activé' if self.tracking_enabled else 'désactivé'}")

    def _toggle_annotations(self):
        self.annotations_enabled = self.video_handler.toggle_annotations()
        self.app_status.set_ready(f"🏷 Annotations {'affichées' if self.annotations_enabled else 'masquées'}")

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
        
        if hasattr(self, 'header_bar'):
            self.header_bar.update_icons(color)
        
        if hasattr(self, 'player_controls'):
            self.player_controls.update_play_pause_icon()

    def toggle_theme(self):
        """Bascule entre le thème sombre et clair."""
        if self.current_theme == "dark":
            self.current_theme = "light"
        else:
            self.current_theme = "dark"
        
        self.apply_theme()
        
        self._update_icons(QColor(icon_color(self.current_theme)))
        
        self.app_settings["theme"] = self.current_theme
        save_settings(self.app_settings)
        
        if hasattr(self, 'header_bar'):
            self.header_bar.set_theme(self.current_theme)
        
        self.app_status.set_ready(f"🎨 Thème {self.current_theme} activé")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space:
            self._toggle_play_pause()
        elif event.key() == Qt.Key_Right:
            self.timeline.jump(5000)
        elif event.key() == Qt.Key_Left:
            self.timeline.jump(-5000)
        elif event.key() == Qt.Key_S:
            self._on_capture()
        super().keyPressEvent(event)

    def _volume_changed(self, value):
        volume = value / 100.0
        color = QColor(icon_color(self.current_theme))
        if hasattr(self.video_handler, 'video_reader_file'):
            self.video_handler.video_reader_file.set_volume(volume)
        self.volume_slider.setToolTip(f"Volume : {value}%")
        if value == 0:
            self.btn_volume_icon.setIcon(load_svg_icon("volume_off.svg", color, 24))
        elif value <= 30:
            self.btn_volume_icon.setIcon(load_svg_icon("volume_low.svg", color, 24))
        elif value <= 70:
            self.btn_volume_icon.setIcon(load_svg_icon("volume_medium.svg", color, 24))
        else:
            self.btn_volume_icon.setIcon(load_svg_icon("volume_up.svg", color, 24))

    def _toggle_mute(self):
        if not hasattr(self, 'muted'):
            self.muted = False
        self.muted = not self.muted
        color = QColor(icon_color(self.current_theme))
        if self.muted:
            self.btn_volume_icon.setIcon(load_svg_icon("volume_off.svg", color, 24))
            self.volume_slider.setEnabled(False)
            if hasattr(self.video_handler, 'video_reader_file'):
                self.video_handler.video_reader_file.set_muted(True)
        else:
            current_vol = self.volume_slider.value()
            if current_vol <= 30:
                self.btn_volume_icon.setIcon(load_svg_icon("volume_low.svg", color, 24))
            elif current_vol <= 70:
                self.btn_volume_icon.setIcon(load_svg_icon("volume_medium.svg", color, 24))
            else:
                self.btn_volume_icon.setIcon(load_svg_icon("volume_up.svg", color, 24))
            self.volume_slider.setEnabled(True)
            if hasattr(self.video_handler, 'video_reader_file'):
                self.video_handler.video_reader_file.set_muted(False)

    def _on_process_image_folder(self):
        """Traite toutes les images d'un dossier une par une avec affichage des résultats."""
        self._stop_processing()
        self.camera_handler.stop_remote_camera()
        
        folder = QFileDialog.getExistingDirectory(self, "Choisir un dossier d'images")
        if not folder:
            return
        
        import glob
        image_extensions = ['*.jpg', '*.jpeg', '*.png', '*.bmp', '*.tif', '*.tiff']
        image_files = []
        for ext in image_extensions:
            image_files.extend(glob.glob(os.path.join(folder, ext)))
        image_files.sort()
        
        if not image_files:
            QMessageBox.warning(self, "Aucune image", f"Aucune image trouvée dans {folder}")
            return
        
        self.video_handler.new_session()
        
        batch_started = False
        self.video_handler._batch_mode = True
        try:
            for i, img_path in enumerate(image_files):
                self.app_status.set_ready(
                    f"🖼️ Traitement {i + 1}/{len(image_files)} : {os.path.basename(img_path)}"
                )

                img = cv2.imread(img_path)
                if img is None:
                    print(f"⚠️ Ignoré : {img_path}")
                    continue

                # Une seule réinitialisation au début du lot. Les résultats
                # des images suivantes s'ajoutent au même historique.
                self.video_handler.process_single_image(
                    img,
                    img_path,
                    reset_history=not batch_started,
                )
                batch_started = True
                QApplication.processEvents()
                QThread.msleep(300)
        finally:
            self.video_handler._batch_mode = False

        self.app_status.set_ready(
            f"✅ Traitement terminé : {len(image_files)} images analysées"
        )

    def _on_analyze_single_image(self):
        """Analyse une seule image (déjà assemblée) contenant plusieurs objets."""
        self._stop_processing()
        self.camera_handler.stop_remote_camera()
        
        path, _ = QFileDialog.getOpenFileName(
            self, "Ouvrir une image", "",
            "Images (*.jpg *.jpeg *.png *.bmp);;Tous les fichiers (*.*)"
        )
        
        if not path:
            return
        
        img = cv2.imread(path)
        if img is None:
            QMessageBox.critical(self, "Erreur", f"Impossible de lire l'image : {path}")
            return
        
        self.viewer.set_frame(img)
        self.app_status.set_ready(f"🖼️ Image chargée : {os.path.basename(path)}")
        
        reply = QMessageBox.question(
            self, "Analyser l'image",
            "Voulez-vous analyser cette image avec le pipeline IA ?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
        )
        
        if reply == QMessageBox.Yes:
            self.video_handler.new_session()
            self.video_handler.process_single_image(img, path)
    def _show_temporal_graph(self):
        """Affiche le graphique temporel des espèces."""
        # Vérifications
        if self.analysis_manager is None:
            QMessageBox.information(self, "Données insuffisantes", 
                                    "Aucune donnée d'analyse disponible.")
            return
        
        if not hasattr(self.analysis_manager, 'df_detections') or self.analysis_manager.df_detections is None:
            QMessageBox.information(self, "Données insuffisantes", 
                                    "Aucune donnée de détection disponible.")
            return
        
        if self.analysis_manager.df_detections.empty:
            QMessageBox.information(self, "Données insuffisantes", 
                                    "Aucune détection trouvée. Lancez d'abord une analyse sur une vidéo.")
            return
        
        try:
            from fishid.ui.temporal_analysis_widget import TemporalAnalysisWidget
            from PySide6.QtWidgets import QDialog, QVBoxLayout
            
            # Créer un dialogue
            dialog = QDialog(self)
            dialog.setWindowTitle("📊 Graphique Temporel")
            dialog.setMinimumSize(900, 600)
            dialog.setModal(True)
            
            # Ajouter le widget
            layout = QVBoxLayout(dialog)
            widget = TemporalAnalysisWidget(self.analysis_manager, dialog)
            layout.addWidget(widget)
            
            # Bouton fermer
            from PySide6.QtWidgets import QPushButton, QHBoxLayout
            btn_layout = QHBoxLayout()
            btn_close = QPushButton("Fermer")
            btn_close.clicked.connect(dialog.close)
            btn_layout.addStretch()
            btn_layout.addWidget(btn_close)
            layout.addLayout(btn_layout)
            
            dialog.exec()
            
        except ImportError as e:
            QMessageBox.critical(self, "Erreur", f"Impossible de charger le module d'analyse: {e}")
        except Exception as e:
            QMessageBox.critical(self, "Erreur", f"Erreur lors de l'affichage: {e}")
            
    def _show_heatmap(self):
        """Affiche la carte de densité (heatmap) des détections."""
        # Vérifier que analysis_manager existe
        if self.analysis_manager is None:
            QMessageBox.information(self, "Données insuffisantes", 
                                    "Aucune donnée d'analyse disponible.")
            return
        
        # Vérifier que df_detections existe et n'est pas vide
        if not hasattr(self.analysis_manager, 'df_detections') or self.analysis_manager.df_detections is None:
            QMessageBox.information(self, "Données insuffisantes", 
                                    "Aucune donnée de détection disponible.")
            return
        
        if self.analysis_manager.df_detections.empty:
            QMessageBox.information(self, "Données insuffisantes", 
                                    "Aucune détection trouvée. Lancez d'abord une analyse sur une vidéo.")
            return
        
        try:
            from fishid.ui.heatmap_dialog import HeatmapDialog
            dialog = HeatmapDialog(self, self.analysis_manager)
            dialog.setWindowTitle("🔥 Carte de Densité")
            dialog.resize(900, 700)
            dialog.exec()
        except ImportError as e:
            QMessageBox.critical(self, "Erreur", f"Impossible de charger le module heatmap: {e}")
        except Exception as e:
            QMessageBox.critical(self, "Erreur", f"Erreur lors de l'affichage de la heatmap: {e}")
            
       
    def _schedule_refresh(self, *_):
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _refresh_views(self):
        """Synchronise le panneau et les analyses avec la session en cours."""
        self.detections_panel.set_registry(self.video_handler.registry)
        self.analysis_manager.load_detections(self.video_handler.detections_history)
        if self.temporal_analysis_widget.isVisible():
            self.temporal_analysis_widget.refresh()

    def _on_detections_updated(self, history):
        self._schedule_refresh()

    def _show_analytics_dashboard(self):
        """Ouvre le tableau de bord scientifique de la session courante."""
        if not hasattr(self, "analysis_manager"):
            QMessageBox.information(self, "Analyse", "Le gestionnaire d'analyse n'est pas initialisé.")
            return
        AnalyticsDashboard(self.analysis_manager, self).exec()

    def _show_temporal_analysis(self):
        """Ouvre l'analyse temporelle déjà intégrée au projet."""
        if not hasattr(self, "temporal_analysis_widget"):
            QMessageBox.information(self, "Analyse temporelle", "Le module n'est pas initialisé.")
            return
        self.temporal_analysis_widget.refresh()
        self.temporal_analysis_widget.show()
        self.temporal_analysis_widget.raise_()
        self.temporal_analysis_widget.activateWindow()

    def _save_session(self):
        """Enregistre les pistes uniques de la session, une seule fois."""
        registry = self.video_handler.registry
        signature = (self.video_handler.session_prefix, len(registry.tracks))
        if not registry.tracks or signature == self._saved_signature:
            return
        try:
            self.session_history.add_session(
                registry.source, to_history_stats(analyse(registry.summary())), {})
            self._saved_signature = signature
            self.shell.refresh()
        except (OSError, ValueError):
            logging.getLogger(__name__).exception("Échec d'enregistrement de la session")

    def closeEvent(self, event):
        self._save_session()
        reply = QMessageBox.question(
            self, "Quitter Vision Lab",
            "Voulez-vous vraiment quitter l'application ?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            save_settings(self.app_settings)
            self.video_handler.stop_processing()
            self.camera_handler.stop_remote_camera()
            if hasattr(self.video_handler, 'video_reader_file'):
                self.video_handler.video_reader_file.close()
            if hasattr(self.video_handler, 'video_reader_cam'):
                self.video_handler.video_reader_cam.close()
            event.accept()
        else:
            event.ignore()
