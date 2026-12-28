# fishid/controllers/camera_handler.py
"""Gestion des webcams locales, caméras IP et smartphones."""

import io
import logging
import os
import re
import sys

import cv2
import requests
from PySide6.QtCore import QThread, QTimer, Qt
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
from fishid.ui.camera_dialog import CameraDialog

logging.getLogger("pyngrok").setLevel(logging.CRITICAL)


class _HiddenSubprocessProxy:
    """Proxy subprocess that forces child console programs to stay invisible."""

    def __init__(self, subprocess_module):
        self._subprocess = subprocess_module

    def __getattr__(self, name):
        return getattr(self._subprocess, name)

    def Popen(self, *args, **kwargs):
        if os.name == "nt":
            kwargs["creationflags"] = (
                int(kwargs.get("creationflags", 0))
                | self._subprocess.CREATE_NO_WINDOW
            )
            startupinfo = kwargs.get("startupinfo")
            if startupinfo is None:
                startupinfo = self._subprocess.STARTUPINFO()
            startupinfo.dwFlags |= self._subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = self._subprocess.SW_HIDE
            kwargs["startupinfo"] = startupinfo
        return self._subprocess.Popen(*args, **kwargs)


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
        self._ngrok_started = False
        self._ngrok_public_url = ""

        # Surveille uniquement les fins explicites de sessions smartphone.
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
                    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(index)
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
            QMessageBox.warning(parent_widget, "Aucune caméra", "Aucune webcam détectée.")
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
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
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
            QMessageBox.warning(parent_widget, "Caméra indisponible", "La webcam n'a pas pu être ouverte.")

    def start_browser_camera(self, parent_widget):
        """Démarre le serveur et attend automatiquement le premier frame du téléphone."""
        if self.remote_server_active:
            self.stop_remote_camera()
            return

        self.stop_callback()
        self.stop_remote_camera()
        self.app_status("Démarrage du serveur de caméra distante…")

        if not self.remote_server.start(timeout=8.0):
            detail = self.remote_server.start_error or "Vérifiez que les ports 5001 et 5443 sont disponibles."
            QMessageBox.critical(parent_widget, "Serveur indisponible", detail)
            return
        self.remote_server_active = True

        try:
            self.video_reader.set_remote_source(self.remote_server)
            self.video_reader.video_path = "Smartphone"
            self.video_reader.total_frames = 1_000_000
            self.video_reader.fps = 30.0
            self.video_reader.is_playing = False
        except Exception as exc:
            QMessageBox.critical(parent_widget, "Erreur du lecteur vidéo", str(exc))
            self.stop_remote_camera()
            return

        public_url = self._create_public_url()
        local_url = f"https://{self.remote_server._get_local_ip()}:{self.remote_server.https_port}"
        if not public_url and not self.remote_server.https_available:
            QMessageBox.critical(
                parent_widget,
                "Connexion sécurisée indisponible",
                "Le serveur HTTPS local n’a pas pu démarrer et aucun tunnel Internet n’est disponible. "
                "Libérez le port 5443 ou vérifiez la connexion Internet et la configuration ngrok.",
            )
            self.stop_remote_camera()
            return
        selected_url = public_url or local_url
        qr_pixmap = self._make_qr(selected_url)

        if public_url:
            info_text = (
                "Scannez ce QR code avec votre téléphone.\n"
                "Le téléphone peut utiliser un autre réseau : la connexion passe par Internet."
            )
        else:
            info_text = (
                "Scannez ce QR code avec votre téléphone.\n"
                "Les deux appareils doivent être connectés au même réseau Wi-Fi.\n"
                "Si le navigateur affiche un avertissement de certificat, ouvrez les options avancées "
                "et continuez vers l'adresse locale."
            )

        dialog = CameraDialog(parent_widget, selected_url, qr_pixmap, info_text)
        result = dialog.exec()
        if result == QDialog.Accepted and dialog.connected:
            self.app_status("Caméra smartphone connectée — démarrage du traitement…")
            self.processing_callback()
            self._remote_stop_timer.start()
        else:
            self.stop_remote_camera()
            self.app_status("Connexion smartphone annulée")

    @staticmethod
    def _hide_ngrok_console():
        """Force le processus ngrok à démarrer sans fenêtre console sous Windows.

        pyngrok 8.x n'ajoute CREATE_NO_WINDOW que lorsqu'il estime que le
        processus parent ne possède pas de console. Une application GUI peut
        toutefois être lancée depuis un terminal de développement : dans ce
        cas, ngrok hérite de la détection du terminal et peut afficher sa
        propre fenêtre. On force donc le chemin silencieux de pyngrok avant
        toute création du tunnel. Cela ne masque pas la fenêtre principale.
        """
        if os.name != "nt":
            return

        try:
            import pyngrok.process as pyngrok_process

            # pyngrok 8.1.x utilise ce test juste avant subprocess.Popen().
            # False entraîne l'ajout de subprocess.CREATE_NO_WINDOW.
            pyngrok_process._has_console = lambda: False
        except (ImportError, AttributeError) as exc:
            logging.getLogger(__name__).warning(
                "Impossible de configurer le lancement silencieux de ngrok : %s",
                exc,
            )

    def _create_public_url(self):
        """Retourne un tunnel HTTPS public si ngrok est configuré et disponible."""
        if not self._check_internet():
            return ""
        try:
            from pyngrok import ngrok, conf
            import pyngrok.process as pyngrok_process
            import subprocess

            self._hide_ngrok_console()
            conf.get_default().log_level = "CRITICAL"

            # Le test _has_console de pyngrok seul n'est pas suffisant dans
            # toutes les configurations Windows/PyInstaller. On enveloppe
            # uniquement le module subprocess utilisé par pyngrok pendant
            # le lancement synchrone du processus, puis on restaure sa valeur.
            original_subprocess = pyngrok_process.subprocess
            pyngrok_process.subprocess = _HiddenSubprocessProxy(subprocess)
            try:
                # Ne pas tuer un tunnel ngrok qui pourrait être utilisé ailleurs.
                tunnel = ngrok.connect(
                    addr=f"127.0.0.1:{self.remote_server.port}",
                    proto="http",
                )
            finally:
                pyngrok_process.subprocess = original_subprocess
            self._ngrok_started = True
            self._ngrok_public_url = tunnel.public_url
            return tunnel.public_url.replace("http://", "https://", 1)
        except Exception as exc:
            logging.getLogger(__name__).info("Tunnel public indisponible : %s", exc)
            return ""

    @staticmethod
    def _make_qr(url):
        try:
            import qrcode
            qr = qrcode.make(url)
            buffer = io.BytesIO()
            qr.save(buffer, format="PNG")
            image = QImage.fromData(buffer.getvalue(), "PNG")
            return QPixmap.fromImage(image).scaled(260, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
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
            return
        try:
            self.video_reader.pause()
        except Exception:
            pass
        self.remote_server.stop()
        self.remote_server_active = False
        if self._ngrok_started:
            try:
                from pyngrok import ngrok
                ngrok.disconnect(self._ngrok_public_url)
            except Exception:
                pass
            self._ngrok_started = False
            self._ngrok_public_url = ""
        try:
            self.video_reader.set_remote_source(None)
        except Exception:
            pass
        self.app_status("Caméra smartphone arrêtée")

    def _check_internet(self):
        try:
            requests.get("https://www.google.com/generate_204", timeout=2.5)
            return True
        except requests.RequestException:
            return False

    @staticmethod
    def _is_valid_url(url):
        return re.match(r"^https?://[^/]+(?::\d+)?(?:/.*)?$", url.strip()) is not None
