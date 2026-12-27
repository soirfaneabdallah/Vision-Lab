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

    def test_human_overlay_keeps_correction_metadata(self):
        self.canvas._selected_annotation = 0
        self.canvas.set_detection_overlays([{
            "id": "annotation-1",
            "prediction_id": "prediction-1",
            "bbox": [20, 30, 120, 130],
            "class_name": "Corail",
            "label": "Corail",
            "human_label": "Corail",
            "source": "human",
            "status": "class_error",
            "model_prediction": {
                "class_id": 0, "class_name": "Poisson",
                "confidence": 0.8, "bbox": [10, 20, 110, 120],
            },
        }])
        item = self.canvas._annotation_boxes[0]
        self.assertEqual(item["source"], "human")
        self.assertEqual(item["status"], "class_error")
        self.assertEqual(item["label"], "Corail")
        self.assertEqual(item["model_prediction"]["class_name"], "Poisson")

    def test_all_eight_resize_handles_update_the_expected_edge(self):
        cases = [
            ((100.0, 100.0), (80.0, 80.0), [40.0, 40.0, 150.0, 150.0]),
            ((200.0, 100.0), (200.0, 80.0), [50.0, 40.0, 150.0, 150.0]),
            ((300.0, 100.0), (320.0, 80.0), [50.0, 40.0, 160.0, 150.0]),
            ((300.0, 200.0), (320.0, 200.0), [50.0, 50.0, 160.0, 150.0]),
            ((300.0, 300.0), (320.0, 320.0), [50.0, 50.0, 160.0, 160.0]),
            ((200.0, 300.0), (200.0, 320.0), [50.0, 50.0, 150.0, 160.0]),
            ((100.0, 300.0), (80.0, 320.0), [40.0, 50.0, 150.0, 160.0]),
            ((100.0, 200.0), (80.0, 200.0), [40.0, 50.0, 150.0, 150.0]),
        ]
        for press_point, move_point, expected in cases:
            with self.subTest(handle=press_point):
                self.canvas._selected_annotation = -1
                self.canvas.set_detection_overlays([
                    SimpleNamespace(
                        bbox=[50.0, 50.0, 150.0, 150.0],
                        prediction_id="prediction:resize-test",
                        class_name="Poisson", confidence=0.9, frame_idx=0,
                        timestamp_ms=0, frame_width=400, frame_height=300,
                        source_image_path="", class_id=0,
                    )
                ])
                self.canvas.mousePressEvent(self._mouse_event(
                    QEvent.Type.MouseButtonPress, press_point,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                ))
                self.assertEqual(self.canvas._drag_action, "resize")
                self.canvas.mouseMoveEvent(self._mouse_event(
                    QEvent.Type.MouseMove, move_point,
                    Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                ))
                self.assertEqual(self.canvas._annotation_boxes[0]["bbox"], expected)
                self.canvas.mouseReleaseEvent(self._mouse_event(
                    QEvent.Type.MouseButtonRelease, move_point,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                ))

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
