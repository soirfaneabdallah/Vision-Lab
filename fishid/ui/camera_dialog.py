# fishid/ui/camera_dialog.py
"""Fenêtre QR de caméra distante avec détection automatique du téléphone."""

import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QDialogButtonBox


class CameraDialog(QDialog):
    def __init__(self, parent, prefill_url="", qr_pixmap=None, info_text="", poll_interval=900):
        super().__init__(parent)
        from fishid.utils import add_logo_to_dialog

        add_logo_to_dialog(self)
        self.setWindowTitle("Caméra distante — Vision Lab")
        self.setMinimumWidth(420)
        self.setModal(True)
        self._status_url = prefill_url.rstrip("/") + "/status"
        self._last_frame_count = 0
        self._connected = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(14)

        title = QLabel("Connecter un smartphone")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size:19px;font-weight:700;")
        layout.addWidget(title)

        if info_text:
            info_label = QLabel(info_text)
            info_label.setWordWrap(True)
            info_label.setAlignment(Qt.AlignCenter)
            info_label.setStyleSheet("color:#9AAFC4;font-size:13px;")
            layout.addWidget(info_label)

        if qr_pixmap is not None and not qr_pixmap.isNull():
            qr_label = QLabel()
            qr_label.setPixmap(qr_pixmap)
            qr_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(qr_label)

        instruction = QLabel(
            "1. Scannez le QR code.\n"
            "2. Ouvrez le lien sur votre téléphone.\n"
            "3. Autorisez la caméra.\n\n"
            "Vision Lab détectera automatiquement le flux."
        )
        instruction.setAlignment(Qt.AlignCenter)
        instruction.setWordWrap(True)
        instruction.setStyleSheet("font-size:13px;line-height:1.5;")
        layout.addWidget(instruction)

        self.status_label = QLabel("En attente du smartphone…")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("font-weight:600;color:#D9A441;padding:8px;")
        layout.addWidget(self.status_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("Annuler")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.setInterval(max(500, int(poll_interval)))
        self._timer.timeout.connect(self._check_connection)
        self._timer.start()
        self._check_connection()

    @property
    def connected(self):
        return self._connected

    def _check_connection(self):
        try:
            response = requests.get(self._status_url, timeout=1.2, verify=False)
            response.raise_for_status()
            data = response.json()
            count = int(data.get("frames_received", 0))
            if count > 0:
                self._last_frame_count = count
                self._connected = True
                self.status_label.setText("Caméra détectée — ouverture du flux…")
                self.status_label.setStyleSheet("font-weight:600;color:#28B884;padding:8px;")
                self._timer.stop()
                QTimer.singleShot(250, self.accept)
            else:
                self.status_label.setText("En attente du smartphone…")
        except requests.RequestException:
            self.status_label.setText("Serveur actif · en attente du téléphone…")

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)

    def reject(self):
        if hasattr(self, "_timer"):
            self._timer.stop()
        super().reject()
