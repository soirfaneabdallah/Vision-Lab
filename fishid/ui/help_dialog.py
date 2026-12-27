"""Aide intégrée de Vision Lab, avec navigation par rubriques et recherche globale."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QPalette, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


def _guide_path() -> Path:
    """Résout le guide en développement comme dans la distribution PyInstaller."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        root = Path(__file__).resolve().parents[2]
    return root / "docs" / "GUIDE_UTILISATEUR.md"


def _split_sections(markdown: str) -> list[tuple[str, str]]:
    """Sépare le manuel selon ses titres de niveau 2."""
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
    """Manuel intégré : recherche transversale, navigation et lecture confortable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Centre d'aide — Vision Lab")
        self.setMinimumSize(920, 640)
        self.resize(1180, 780)
        self.setObjectName("helpDialog")

        self._sections: list[tuple[str, str]] = []
        self._visible_indices: list[int] = []
        self._current_index = -1

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        header = QFrame(self)
        header.setObjectName("helpHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(18, 15, 18, 15)
        header_layout.setSpacing(5)

        title = QLabel("Centre d'aide")
        title.setObjectName("helpTitle")
        subtitle = QLabel(
            "Manuel de Vision Lab : prise en main, analyse, annotations, données et dépannage."
        )
        subtitle.setObjectName("helpSubtitle")
        subtitle.setWordWrap(True)
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        search_layout = QHBoxLayout()
        search_label = QLabel("Rechercher")
        search_label.setObjectName("helpSearchLabel")
        search_layout.addWidget(search_label)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText(
            "Ex. : charger une vidéo, déplacer une boîte, exporter un dataset…"
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._filter_sections)
        self.search_edit.returnPressed.connect(self._find_next)
        self.search_edit.setToolTip(
            "La recherche filtre les rubriques et permet de retrouver un terme dans la rubrique ouverte."
        )
        search_layout.addWidget(self.search_edit, 1)

        self.previous_button = QPushButton("Précédent")
        self.previous_button.setObjectName("helpSearchButton")
        self.previous_button.setToolTip("Occurrence précédente (Maj + F3)")
        self.previous_button.clicked.connect(self._find_previous)
        search_layout.addWidget(self.previous_button)

        self.next_button = QPushButton("Suivant")
        self.next_button.setObjectName("helpSearchButton")
        self.next_button.setToolTip("Occurrence suivante (Entrée / F3)")
        self.next_button.clicked.connect(self._find_next)
        search_layout.addWidget(self.next_button)
        root.addLayout(search_layout)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)

        navigation_panel = QFrame(splitter)
        navigation_panel.setObjectName("helpNavigationPanel")
        navigation_layout = QVBoxLayout(navigation_panel)
        navigation_layout.setContentsMargins(10, 12, 10, 12)
        navigation_layout.setSpacing(8)

        navigation_title = QLabel("RUBRIQUES")
        navigation_title.setObjectName("helpPanelCaption")
        navigation_layout.addWidget(navigation_title)

        self.section_list = QListWidget(navigation_panel)
        self.section_list.setObjectName("helpSectionList")
        self.section_list.setUniformItemSizes(False)
        self.section_list.currentRowChanged.connect(self._on_section_changed)
        navigation_layout.addWidget(self.section_list, 1)

        self.section_count = QLabel("")
        self.section_count.setObjectName("helpMuted")
        navigation_layout.addWidget(self.section_count)
        splitter.addWidget(navigation_panel)

        content_panel = QFrame(splitter)
        content_panel.setObjectName("helpContentPanel")
        content_layout = QVBoxLayout(content_panel)
        content_layout.setContentsMargins(16, 14, 16, 14)
        content_layout.setSpacing(8)

        self.section_heading = QLabel("Bienvenue")
        self.section_heading.setObjectName("helpSectionHeading")
        self.section_heading.setWordWrap(True)
        content_layout.addWidget(self.section_heading)

        self.browser = QTextBrowser(content_panel)
        self.browser.setObjectName("helpTextBrowser")
        self.browser.setOpenExternalLinks(True)
        self.browser.setReadOnly(True)
        self.browser.setLineWrapMode(QTextBrowser.LineWrapMode.WidgetWidth)
        content_layout.addWidget(self.browser, 1)
        splitter.addWidget(content_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([265, 850])
        root.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.status_label = QLabel("Sélectionnez une rubrique ou recherchez un sujet.")
        self.status_label.setObjectName("helpMuted")
        footer.addWidget(self.status_label, 1)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        close_box.rejected.connect(self.reject)
        close_box.accepted.connect(self.accept)
        footer.addWidget(close_box)
        root.addLayout(footer)

        self._apply_help_style()
        self._load_guide()

        self._next_shortcut = QShortcut(QKeySequence("F3"), self)
        self._next_shortcut.activated.connect(self._find_next)
        self._previous_shortcut = QShortcut(QKeySequence("Shift+F3"), self)
        self._previous_shortcut.activated.connect(self._find_previous)
        self._escape_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._escape_shortcut.activated.connect(self.reject)

    def _apply_help_style(self) -> None:
        """Applique un style soigné en respectant la palette claire ou sombre."""
        palette = self.palette()
        window = palette.color(QPalette.ColorRole.Window).name()
        base = palette.color(QPalette.ColorRole.Base).name()
        alternate = palette.color(QPalette.ColorRole.AlternateBase).name()
        text = palette.color(QPalette.ColorRole.Text).name()
        muted = palette.color(QPalette.ColorRole.PlaceholderText).name()
        border = palette.color(QPalette.ColorRole.Mid).name()
        accent = palette.color(QPalette.ColorRole.Highlight).name()
        highlighted_text = palette.color(QPalette.ColorRole.HighlightedText).name()

        self.setStyleSheet(f"""
            QFrame#helpHeader {{
                background: {alternate};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#helpTitle {{
                color: {text};
                font-size: 21px;
                font-weight: 700;
            }}
            QLabel#helpSubtitle, QLabel#helpMuted {{
                color: {muted};
            }}
            QLabel#helpSearchLabel, QLabel#helpPanelCaption {{
                color: {muted};
                font-weight: 700;
            }}
            QFrame#helpNavigationPanel, QFrame#helpContentPanel {{
                background: {base};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QLabel#helpSectionHeading {{
                color: {text};
                font-size: 16px;
                font-weight: 700;
                padding: 2px 2px 6px 2px;
            }}
            QListWidget#helpSectionList, QTextBrowser#helpTextBrowser {{
                background: {base};
                color: {text};
                border: none;
                selection-background-color: {accent};
                selection-color: {highlighted_text};
            }}
            QListWidget#helpSectionList {{
                outline: none;
            }}
            QListWidget#helpSectionList::item {{
                padding: 8px 9px;
                margin: 2px 0;
                border-radius: 6px;
            }}
            QLineEdit {{
                min-height: 34px;
                padding: 3px 9px;
                border: 1px solid {border};
                border-radius: 7px;
                background: {base};
                color: {text};
            }}
            QPushButton#helpSearchButton {{
                min-height: 34px;
                padding: 3px 12px;
                border: 1px solid {border};
                border-radius: 7px;
                background: {alternate};
                color: {text};
            }}
            QPushButton#helpSearchButton:hover {{
                border-color: {accent};
            }}
            QDialogButtonBox QPushButton {{
                min-width: 92px;
                min-height: 32px;
            }}
        """)

    def _load_guide(self) -> None:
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
                "Le manuel n'a pas pu être chargé depuis le dossier de l'application."
            )

        self._sections = _split_sections(markdown)
        self._populate_sections(list(range(len(self._sections))))
        if self.section_list.count():
            self.section_list.setCurrentRow(0)

    def _populate_sections(self, indices: list[int]) -> None:
        self._visible_indices = indices
        self.section_list.blockSignals(True)
        self.section_list.clear()
        for index in indices:
            title, _body = self._sections[index]
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setToolTip(title)
            self.section_list.addItem(item)
        self.section_list.blockSignals(False)
        self.section_count.setText(
            f"{len(indices)} rubrique(s) affichée(s) sur {len(self._sections)}"
        )

    def _filter_sections(self, query: str) -> None:
        needle = query.strip().casefold()
        if not needle:
            indices = list(range(len(self._sections)))
        else:
            indices = [
                index
                for index, (title, body) in enumerate(self._sections)
                if needle in title.casefold() or needle in body.casefold()
            ]
        self._populate_sections(indices)
        if indices:
            self.section_list.setCurrentRow(0)
            self.status_label.setText(
                f"{len(indices)} rubrique(s) correspondent à « {query.strip()} »."
                if needle
                else "Sélectionnez une rubrique ou recherchez un sujet."
            )
        else:
            self._current_index = -1
            self.section_heading.setText("Aucun résultat")
            self.browser.clear()
            self.status_label.setText(
                f"Aucune rubrique ne contient « {query.strip()} »."
            )

    def _on_section_changed(self, row: int) -> None:
        if row < 0 or row >= len(self._visible_indices):
            return
        index = self._visible_indices[row]
        self._current_index = index
        title, body = self._sections[index]
        self.section_heading.setText(title)
        self.browser.setMarkdown(body)
        query = self.search_edit.text().strip()
        if query:
            self._find_from_start(query)
        else:
            self.status_label.setText(title)

    def _find_from_start(self, query: str) -> bool:
        cursor = self.browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.browser.setTextCursor(cursor)
        found = self.browser.find(query)
        self.status_label.setText(
            f"Terme trouvé dans « {self.section_heading.text()} »."
            if found
            else f"Rubrique correspondante ; terme non localisé dans le texte affiché."
        )
        return found

    def _find_next(self) -> None:
        query = self.search_edit.text().strip()
        if not query or not isinstance(self.browser, QTextBrowser):
            return
        if not self.browser.find(query):
            self._find_from_start(query)

    def _find_previous(self) -> None:
        query = self.search_edit.text().strip()
        if not query or not isinstance(self.browser, QTextBrowser):
            return
        if not self.browser.find(query, QTextDocument.FindFlag.FindBackward):
            cursor = self.browser.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.browser.setTextCursor(cursor)
            self.browser.find(query, QTextDocument.FindFlag.FindBackward)
