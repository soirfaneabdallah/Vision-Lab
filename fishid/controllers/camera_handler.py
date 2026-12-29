# fishid/controllers/camera_handler.py
"""Gestion des webcams locales, caméras IP et smartphones."""

import io
import logging
import os
import re
import subprocess
import sys
import tempfile
import time

import cv2
import requests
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
        self._tunnel_process = None
        self._tunnel_log_path = ""
        self._tunnel_error = ""

        self._remote_stop_timer = QTimer()
        self._remote_stop_timer.setInterval(250)
        self._remote_stop_timer.timeout.connect(self._check_remote_session_stop)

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
        if not public_url:
            detail = self._tunnel_error or (
                "Cloudflare Quick Tunnel n'a pas fourni d'adresse HTTPS publique."
            )
            self.stop_remote_camera()
            QMessageBox.critical(
                parent_widget,
                "Connexion Internet indisponible",
                "Impossible de créer le lien Internet de la caméra. "
                "Vision Lab ne basculera pas vers une adresse Wi-Fi locale.\n\n"
                + detail[:1200],
            )
            self.app_status("Échec de la connexion caméra en ligne")
            return

        qr_pixmap = self._make_qr(public_url)
        info_text = (
            "Scannez ce QR code avec votre téléphone.\n"
            "Le téléphone peut utiliser un autre réseau : la connexion passe par Internet."
        )

        dialog = CameraDialog(parent_widget, public_url, qr_pixmap, info_text)
        result = dialog.exec()
        if result == QDialog.Accepted and dialog.connected:
            self.app_status("Caméra smartphone connectée — démarrage du traitement…")
            self.processing_callback()
            self._remote_stop_timer.start()
        else:
            self.stop_remote_camera()
            self.app_status("Connexion smartphone annulée")

    def _cloudflared_path(self):
        """Retourne le binaire cloudflared embarqué dans l'installation Windows."""
        candidates = []
        if getattr(sys, "frozen", False):
            candidates.extend([
                os.path.join(os.path.dirname(sys.executable), "assets", "tools", "cloudflared.exe"),
                os.path.join(getattr(sys, "_MEIPASS", ""), "assets", "tools", "cloudflared.exe"),
            ])
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        candidates.append(os.path.join(project_root, "assets", "tools", "cloudflared.exe"))
        for candidate in candidates:
            if candidate and os.path.isfile(candidate):
                return candidate
        raise FileNotFoundError("Le composant cloudflared est absent de cette installation. Réinstallez Vision Lab avec son installateur complet.")

    def _create_public_url(self):
        """Crée une URL HTTPS temporaire avec Cloudflare Quick Tunnel, sans compte."""
        self._tunnel_error = ""
        if not self._check_internet():
            self._tunnel_error = "Aucune connexion Internet détectée sur cet ordinateur."
            return ""
        try:
            executable = self._cloudflared_path()
            log_file = tempfile.NamedTemporaryFile(prefix="visionlab-cloudflared-", suffix=".log", delete=False, mode="w", encoding="utf-8")
            self._tunnel_log_path = log_file.name
            command = [executable, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self.remote_server.port}", "--loglevel", "info"]
            try:
                self._tunnel_process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log_file, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), cwd=os.path.dirname(executable))
            finally:
                log_file.close()
            deadline = time.monotonic() + 35.0
            url_pattern = re.compile(r"https://[a-z0-9-]+[.]trycloudflare[.]com", re.I)
            while time.monotonic() < deadline:
                if self._tunnel_process.poll() is not None:
                    break
                try:
                    with open(self._tunnel_log_path, "r", encoding="utf-8", errors="replace") as stream:
                        output = stream.read()
                except OSError:
                    output = ""
                match = url_pattern.search(output)
                if match:
                    return match.group(0)
                time.sleep(0.25)
            try:
                with open(self._tunnel_log_path, "r", encoding="utf-8", errors="replace") as stream:
                    output = stream.read()
            except OSError:
                output = ""
            self._tunnel_error = output[-1600:].strip() or "Le tunnel Cloudflare n'a pas démarré dans le délai prévu."
            self._stop_tunnel()
            return ""
        except Exception as exc:
            self._tunnel_error = str(exc).strip() or exc.__class__.__name__
            self._stop_tunnel()
            logging.getLogger(__name__).exception("Impossible de créer le tunnel Cloudflare de la caméra.")
            return ""

    def _stop_tunnel(self):
        """Arrête cloudflared et supprime son journal temporaire."""
        process = self._tunnel_process
        self._tunnel_process = None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except Exception:
                try:
                    process.kill()
                    process.wait(timeout=3)
                except Exception:
                    pass
        log_path = self._tunnel_log_path
        self._tunnel_log_path = ""
        if log_path:
            try:
                os.remove(log_path)
            except OSError:
                pass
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
        if not self.remote_server_active and self._tunnel_process is None:
            return

        if self.remote_server_active:
            try:
                self.video_reader.pause()
            except Exception:
                pass
            self.remote_server.stop()
            self.remote_server_active = False

            try:
                self.video_reader.set_remote_source(None)
            except Exception:
                pass

        self._stop_tunnel()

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
