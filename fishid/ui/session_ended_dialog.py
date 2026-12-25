"""Écran de confirmation affiché après la fermeture d'une caméra distante."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


class SessionEndedDialog(QDialog):
    """Page de fin dédiée aux sessions lancées depuis un smartphone."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Session terminée — Vision Lab")
        self.setModal(True)
        self.setMinimumSize(520, 390)
        self.setStyleSheet(
            """
            QDialog {
                background: #0b1422;
                color: #edf4ff;
            }
            QFrame#sessionCard {
                background: #111f32;
                border: 1px solid #263b55;
                border-radius: 20px;
            }
            QLabel#sessionIcon {
                color: #35d69b;
                background: #12392f;
                border: 1px solid #246b55;
                border-radius: 32px;
                font-size:  thirty;
                font-weight: 800;
                min-width: 64px;
                max-width: 64px;
                min-height: 64px;
                max-height: 64px;
            }
            QLabel#sessionTitle {
                color: #f4f8ff;
                font-size: 24px;
                font-weight: 750;
            }
            QLabel#sessionText {
                color: #a9bbd0;
                font-size: 13px;
                line-height: 1.5;
            }
            QLabel#sessionStatus {
                color: #35d69b;
                font-size: 12px;
                font-weight: 700;
                padding: 10px;
                background: #102b28;
                border: 1px solid #1d5146;
                border-radius: 10px;
            }
            QPushButton#sessionClose {
                color: white;
                background: #2479c7;
                border: 0;
                border-radius: 10px;
                padding: 12px 24px;
                font-size: 13px;
                font-weight: 700;
            }
            QPushButton#sessionClose:hover {
                background: #3291e5;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.addStretch(1)

        card = QFrame()
        card.setObjectName("sessionCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(34, 34, 34, 30)
        layout.setSpacing(16)

        icon = QLabel("✓")
        icon.setObjectName("sessionIcon")
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon, 0, Qt.AlignHCenter)

        title = QLabel("Session terminée")
        title.setObjectName("sessionTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        description = QLabel(
            "La caméra du téléphone a été déconnectée. "
            "La diffusion vers Vision Lab est arrêtée et les ressources "
            "de la caméra distante ont été libérées."
        )
        description.setObjectName("sessionText")
        description.setAlignment(Qt.AlignCenter)
        description.setWordWrap(True)
        layout.addWidget(description)

        status = QLabel("DIFFUSION ARRÊTÉE  ·  SESSION CLÔTURÉE")
        status.setObjectName("sessionStatus")
        status.setAlignment(Qt.AlignCenter)
        layout.addWidget(status)

        close_button = QPushButton("Retour à Vision Lab")
        close_button.setObjectName("sessionClose")
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

        root.addWidget(card)
        root.addStretch(1)
