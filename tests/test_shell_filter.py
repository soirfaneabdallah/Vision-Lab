"""Tests des filtres et du compteur de la page Sessions."""
import unittest
from types import SimpleNamespace

from PySide6.QtCore import Qt

from fishid.ui.shell import Shell


class FakeItem:
    def __init__(self, text, mode=None):
        self._text = text
        self._mode = mode

    def text(self):
        return self._text

    def data(self, role):
        return self._mode if role == Qt.UserRole else None


class FakeTable:
    def __init__(self, rows):
        self.rows = rows
        self.hidden = [False] * len(rows)

    def rowCount(self):
        return len(self.rows)

    def columnCount(self):
        return len(self.rows[0]) if self.rows else 0

    def item(self, row, column):
        return self.rows[row][column]

    def setRowHidden(self, row, hidden):
        self.hidden[row] = hidden


class FakeLabel:
    def __init__(self):
        self.value = ""
        self.visible = True

    def setText(self, value):
        self.value = value

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


class FakeButton:
    def __init__(self):
        self.enabled = True

    def setEnabled(self, value):
        self.enabled = value


class SessionFilterTests(unittest.TestCase):
    def setUp(self):
        rows = [
            [FakeItem("2026-12-27"), FakeItem("video-poissons.mp4"),
             FakeItem("Poissons", "fish")],
            [FakeItem("2026-12-28"), FakeItem("video-dechets.mp4"),
             FakeItem("Déchets", "waste")],
        ]
        self.shell = SimpleNamespace(
            table=FakeTable(rows),
            mode_filter=SimpleNamespace(currentData=lambda: "all"),
            session_search=SimpleNamespace(text=lambda: ""),
            session_count=FakeLabel(),
            export_sessions_button=FakeButton(),
            sessions_empty=FakeLabel(),
        )

    def test_mode_filter_updates_visible_count_even_without_search_text(self):
        self.shell.mode_filter.currentData = lambda: "waste"

        Shell._filter_sessions(self.shell, "")

        self.assertEqual(self.shell.session_count.value, "1 / 2 session(s)")
        self.assertEqual(self.shell.table.hidden, [True, False])
        self.assertTrue(self.shell.export_sessions_button.enabled)
        self.assertFalse(self.shell.sessions_empty.visible)

    def test_unfiltered_count_shows_total_only(self):
        Shell._filter_sessions(self.shell, "")

        self.assertEqual(self.shell.session_count.value, "2 session(s)")
        self.assertEqual(self.shell.table.hidden, [False, False])

    def test_search_and_mode_filters_are_combined(self):
        self.shell.mode_filter.currentData = lambda: "waste"

        Shell._filter_sessions(self.shell, "poissons")

        self.assertEqual(self.shell.session_count.value, "0 / 2 session(s)")
        self.assertEqual(self.shell.table.hidden, [True, True])
        self.assertFalse(self.shell.export_sessions_button.enabled)
        self.assertTrue(self.shell.sessions_empty.visible)


if __name__ == "__main__":
    unittest.main()
