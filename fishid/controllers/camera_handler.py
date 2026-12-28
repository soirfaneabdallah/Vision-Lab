# fishid/controllers/camera_handler.py
"""Gestion des webcams locales, caméras IP et smartphones."""

import io
import logging
import os
import re
import sys

import cv2
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from fishid.core.remote_camera import RemoteCameraServer
from fishid.core.cloudflare_tunnel import CloudflareTunnel
from fishid.ui.camera_dialog import CameraDialog


class CameraHandler:
    def __init__(
        self,
        video_reader,
        app_status,
        processing_callback,
        stop_callback,
        session_finished_callback=None,
    ):
        self.video_reader = video_reader
        self.app_status = app_status
        self.processing_callback = processing_callback
        self.stop_callback = stop_callback
        self.session_finished_callback = session_finished_callback
        self.remote_server = RemoteCameraServer()
        self.remote_server_active = False
        self._cloudflare_tunnel = CloudflareTunnel()
        self._public_tunnel_error = ""

        self._remote_stop_timer = QTimer()
        self._remote_stop_timer.setInterval(250)
        self._remote_stop_timer.timeout.connect(
            self._check_remote_session_stop
        )

    def _get_available_cameras(self, max_index=5):
        available = []
        for index in range(max_index):
            old_stderr = sys.stderr
            cap = None
            try:
                with open(os.devnull, "w") as sink:
                    sys.stderr = sink
                    cap = (
                        cv2.VideoCapture(index, cv2.CAP_DSHOW)
                        if os.name == "nt"
                        else cv2.VideoCapture(index)
                    )
                if cap.isOpened():
                    ret, _ = cap.read()
                    if ret:
                        available.append((index, f"Caméra {index}"))
            finally:
                sys.stderr = old_stderr
                if cap is not None:
                    cap.release()
        return available

    def start_webcam(self, parent_widget):
        self.stop_callback()
        self.stop_remote_camera()
        cameras = self._get_available_cameras()
        if not cameras:
            QMessageBox.warning(
                parent_widget,
                "Aucune caméra",
                "Aucune webcam détectée.",
            )
            return

        if len(cameras) == 1:
            index = cameras[0][0]
        else:
            dialog = QDialog(parent_widget)
            dialog.setWindowTitle("Choisir une webcam")
            layout = QVBoxLayout(dialog)
            camera_list = QListWidget()
            for index, name in cameras:
                camera_list.addItem(QListWidgetItem(f"{name} (index {index})"))
            camera_list.setCurrentRow(0)
            layout.addWidget(camera_list)
            buttons = QDialogButtonBox(
                QDialogButtonBox.Ok | QDialogButtonBox.Cancel
            )
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            if dialog.exec() != QDialog.Accepted or camera_list.currentRow() < 0:
                return
            index = cameras[camera_list.currentRow()][0]

        if self.video_reader.open_webcam(index):
            self.app_status(f"Caméra locale {index} activée")
            self.processing_callback()
        else:
            self.app_status("Impossible d'ouvrir la webcam")
            QMessageBox.warning(
                parent_widget,
                "Caméra indisponible",
                "La webcam n'a pas pu être ouverte.",
            )

    def start_browser_camera(self, parent_widget):
        """Démarre la caméra et impose une URL publique accessible par Internet."""
        if self.remote_server_active:
            self.stop_remote_camera()
            return

        self.stop_callback()
        self.stop_remote_camera()
        self.app_status("Démarrage de la caméra distante en ligne…")

        if not self.remote_server.start(timeout=8.0):
            detail = (
                self.remote_server.start_error
                or "Vérifiez que le port 5001 est disponible."
            )
            QMessageBox.critical(
                parent_widget,
                "Serveur indisponible",
                detail,
            )
            return

        self.remote_server_active = True

        try:
            self.video_reader.set_remote_source(self.remote_server)
            self.video_reader.video_path = "Smartphone"
            self.video_reader.total_frames = 1_000_000
            self.video_reader.fps = 30.0
            self.video_reader.is_playing = False
        except Exception as exc:
            QMessageBox.critical(
                parent_widget,
                "Erreur du lecteur vidéo",
                str(exc),
            )
            self.stop_remote_camera()
            return

        public_url = self._create_public_url()
        if not public_url:
            detail = self._public_tunnel_error or (
                "Cloudflare n'a pas fourni d'adresse publique."
            )
            self.stop_remote_camera()
            QMessageBox.critical(
                parent_widget,
                "Connexion Internet indisponible",
                "Vision Lab n'a pas pu établir le tunnel Internet sécurisé. "
                "La caméra n'utilisera pas une fausse adresse locale.\n\n"
                + detail[:1200],
            )
            self.app_status("Échec de la connexion caméra en ligne")
            return

        qr_pixmap = self._make_qr(public_url)
        info_text = (
            "Scannez ce QR code avec votre téléphone.\\n"
            "La caméra fonctionne via Internet : les deux appareils peuvent "
            "utiliser des réseaux différents.\\n"
            "Autorisez l'accès à la caméra lorsque le navigateur le demande."
        )

        dialog = CameraDialog(
            parent_widget,
            public_url,
            qr_pixmap,
            info_text,
        )
        result = dialog.exec()

        if result == QDialog.Accepted and dialog.connected:
            self.app_status(
                "Caméra smartphone connectée — démarrage du traitement…"
            )
            self.processing_callback()
            self._remote_stop_timer.start()
        else:
            self.stop_remote_camera()
            self.app_status("Connexion smartphone annulée")

    def _create_public_url(self):
        """Crée une adresse HTTPS publique temporaire avec Cloudflare."""
        self._public_tunnel_error = ""
        try:
            return self._cloudflare_tunnel.start(
                f"http://127.0.0.1:{self.remote_server.port}"
            )
        except Exception as exc:
            self._public_tunnel_error = (
                str(exc).strip() or exc.__class__.__name__
            )
            logging.getLogger(__name__).exception(
                "Impossible de créer le tunnel Internet de la caméra."
            )
            return ""

    @staticmethod
    def _make_qr(url):
        try:
            import qrcode

            qr = qrcode.make(url)
            buffer = io.BytesIO()
            qr.save(buffer, format="PNG")
            image = QImage.fromData(buffer.getvalue(), "PNG")
            return QPixmap.fromImage(image).scaled(
                260,
                260,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        except Exception:
            return None

    def _check_remote_session_stop(self):
        """Arrête l'analyse lorsque le téléphone demande la fin de session."""
        if not self.remote_server_active:
            self._remote_stop_timer.stop()
            return

        if not self.remote_server.consume_stop_request():
            return

        self._remote_stop_timer.stop()
        self.stop_callback()
        self.stop_remote_camera()

        if callable(self.session_finished_callback):
            self.session_finished_callback()

    def stop_remote_camera(self):
        self._remote_stop_timer.stop()
        if not self.remote_server_active:
            self._cloudflare_tunnel.stop()
            return

        try:
            self.video_reader.pause()
        except Exception:
            pass

        self.remote_server.stop()
        self.remote_server_active = False
        self._cloudflare_tunnel.stop()

        try:
            self.video_reader.set_remote_source(None)
        except Exception:
            pass

        self.app_status("Caméra smartphone arrêtée")

    @staticmethod
    def _is_valid_url(url):
        return re.match(
            r"^https?://[^/]+(?::\\d+)?(?:/.*)?$",
            url.strip(),
        ) is not None
