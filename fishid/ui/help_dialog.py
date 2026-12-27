"""Aide intégrée de Vision Lab, avec navigation par rubriques et recherche globale."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor, QTextDocument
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
        self.search_edit.setObjectName("helpSearchEdit")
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

        # Le dialogue hérite du thème global de la fenêtre principale.
        # Les couleurs sont définies dans fishid/ui/theme.py, pas localement ici.
        self._load_guide()

        self._next_shortcut = QShortcut(QKeySequence("F3"), self)
        self._next_shortcut.activated.connect(self._find_next)
        self._previous_shortcut = QShortcut(QKeySequence("Shift+F3"), self)
        self._previous_shortcut.activated.connect(self._find_previous)
        self._escape_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._escape_shortcut.activated.connect(self.reject)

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

    def _navigate_search(self, direction: int) -> None:
        """Parcourt les occurrences dans toutes les rubriques, avec retour circulaire."""
        query = self.search_edit.text().strip()
        if not query:
            self.status_label.setText("Saisissez un terme avant de lancer la recherche.")
            self.search_edit.setFocus()
            return

        rows = self.section_list.count()
        if rows == 0:
            self.status_label.setText(f"Aucun résultat pour « {query} ».")
            return

        backward = direction < 0
        find_flags = (
            QTextDocument.FindFlag.FindBackward if backward
            else QTextDocument.FindFlag(0)
        )

        # Première tentative : poursuivre dans la rubrique actuellement affichée.
        if self.browser.find(query, find_flags):
            self.status_label.setText(
                f"Occurrence précédente dans « {self.section_heading.text()} »."
                if backward else
                f"Occurrence suivante dans « {self.section_heading.text()} »."
            )
            return

        current_row = self.section_list.currentRow()
        if current_row < 0:
            current_row = 0

        # Puis parcourir les autres rubriques correspondantes, sans perdre le terme.
        for step in range(1, rows + 1):
            target_row = (current_row + direction * step) % rows
            if target_row != self.section_list.currentRow():
                self.section_list.setCurrentRow(target_row)
            else:
                # Une seule rubrique : repartir de l'extrémité opposée.
                cursor = self.browser.textCursor()
                cursor.movePosition(
                    QTextCursor.MoveOperation.End if backward
                    else QTextCursor.MoveOperation.Start
                )
                self.browser.setTextCursor(cursor)

            if backward:
                cursor = self.browser.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self.browser.setTextCursor(cursor)
            else:
                # Le changement de rubrique sélectionne déjà sa première occurrence.
                selected = self.browser.textCursor().selectedText()
                if query.casefold() in selected.casefold():
                    self.status_label.setText(
                        f"Occurrence trouvée dans « {self.section_heading.text()} »."
                    )
                    return

            if self.browser.find(query, find_flags):
                self.status_label.setText(
                    f"Occurrence trouvée dans « {self.section_heading.text()} »."
                )
                return

        self.status_label.setText(f"Aucune occurrence exploitable pour « {query} ».")

    def _find_next(self) -> None:
        self._navigate_search(1)

    def _find_previous(self) -> None:
        self._navigate_search(-1)
