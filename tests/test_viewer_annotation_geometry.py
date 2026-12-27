"""Tests d'interaction du redimensionnement des annotations du visualiseur."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication

from fishid.ui.viewer_widget import _VideoCanvas


_APP = QApplication.instance() or QApplication([])


class ViewerAnnotationResizeTests(unittest.TestCase):
    def setUp(self):
        self.canvas = _VideoCanvas()
        self.canvas.resize(800, 600)
        self.canvas.set_pixmap(QPixmap(400, 300))
        self.canvas.set_detection_overlays([
            SimpleNamespace(
                bbox=[50.0, 50.0, 150.0, 150.0],
                prediction_id="prediction:resize-test",
                class_name="Poisson",
                confidence=0.9,
                frame_idx=0,
                timestamp_ms=0,
                frame_width=400,
                frame_height=300,
                source_image_path="",
                class_id=0,
            )
        ])

    def tearDown(self):
        self.canvas.close()
        self.canvas.deleteLater()

    @staticmethod
    def _mouse_event(event_type, point, button, buttons):
        return QMouseEvent(
            event_type, QPointF(*point), button, buttons, Qt.KeyboardModifier.NoModifier
        )

    def test_first_drag_from_bottom_right_handle_resizes_box(self):
        updates = []
        self.canvas.annotation_updated.connect(updates.append)

        # Le premier clic sélectionne la boîte et doit aussi reconnaître sa poignée.
        press = self._mouse_event(
            QEvent.Type.MouseButtonPress, (300.0, 300.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        )
        self.canvas.mousePressEvent(press)
        self.assertEqual(self.canvas._selected_annotation, 0)
        self.assertEqual(self.canvas._drag_action, "resize")
        self.assertEqual(self.canvas._drag_handle, "se")

        move = self._mouse_event(
            QEvent.Type.MouseMove, (340.0, 360.0),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        )
        self.canvas.mouseMoveEvent(move)
        self.assertEqual(
            self.canvas._annotation_boxes[0]["bbox"],
            [50.0, 50.0, 170.0, 180.0],
        )

        release = self._mouse_event(
            QEvent.Type.MouseButtonRelease, (340.0, 360.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        )
        self.canvas.mouseReleaseEvent(release)
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["bbox"], [50.0, 50.0, 170.0, 180.0])
        self.assertEqual(updates[0]["status"], "box_error")
        self.assertIsNone(self.canvas._drag_action)


if __name__ == "__main__":
    unittest.main()
