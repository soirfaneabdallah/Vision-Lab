"""Aide intégrée de Vision Lab, alimentée par le guide utilisateur Markdown."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
)


def _guide_path() -> Path:
    """Résout le guide en développement comme dans la distribution PyInstaller."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        root = Path(__file__).resolve().parents[2]
    return root / "docs" / "GUIDE_UTILISATEUR.md"


def _split_sections(markdown: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_title = "Présentation"
    current_lines: list[str] = []
    for line in markdown.splitlines():
        if line.startswith("## "):
            if current_lines:
                sections.append((current_title, "\n".join(current_lines).strip()))
            current_title = line[3:].strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_lines:
        sections.append((current_title, "\n".join(current_lines).strip()))
    return [(title, body) for title, body in sections if body]


class HelpDialog(QDialog):
    """Guide lisible, organisé par thèmes et consultable depuis le menu Aide."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Guide d'utilisation — Vision Lab")
        self.setMinimumSize(900, 620)
        self.resize(1120, 760)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        intro = QLabel(
            "Retrouvez les explications de l'interface, les gestes de la souris, "
            "les menus du clic droit et les raccourcis clavier."
        )
        intro.setWordWrap(True)
        intro.setObjectName("helpIntro")
        layout.addWidget(intro)

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Rechercher dans la rubrique :"))
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Saisir un mot ou une expression…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(self._find_text)
        search_row.addWidget(self.search_edit, 1)
        layout.addLayout(search_row)

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)

        guide_file = _guide_path()
        try:
            markdown = guide_file.read_text(encoding="utf-8")
        except OSError:
            QMessageBox.warning(
                self,
                "Guide indisponible",
                "Le fichier docs/GUIDE_UTILISATEUR.md est introuvable. "
                "Réinstallez l'application ou vérifiez le dossier du programme.",
            )
            markdown = (
                "# Guide indisponible\n\n"
                "Le guide utilisateur n'a pas pu être chargé depuis le dossier de l'application."
            )

        for title, body in _split_sections(markdown):
            browser = QTextBrowser(self.tabs)
            browser.setOpenExternalLinks(True)
            browser.setReadOnly(True)
            browser.setMarkdown(body)
            browser.setObjectName("helpTextBrowser")
            self.tabs.addTab(browser, title)

        buttons = QDialogButtonBox(QDialogButtonBox.Close, parent=self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _find_text(self):
        browser = self.tabs.currentWidget()
        if not isinstance(browser, QTextBrowser):
            return
        query = self.search_edit.text().strip()
        if not query:
            return
        if not browser.find(query):
            cursor = browser.textCursor()
            cursor.movePosition(cursor.Start)
            browser.setTextCursor(cursor)
            if not browser.find(query):
                self.search_edit.setToolTip("Aucun résultat dans cette rubrique.")
                return
        self.search_edit.setToolTip("Résultat trouvé.")
