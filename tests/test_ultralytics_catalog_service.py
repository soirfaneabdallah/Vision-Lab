"""Tests for the official Ultralytics model index parser."""
import unittest

from fishid.services.ultralytics_catalog_service import (
    CATALOG_URL,
    parse_ultralytics_model_index,
)


class TestUltralyticsCatalogService(unittest.TestCase):
    def test_parses_multiple_families_and_tasks(self):
        html = """
        <html><body><table>
        <tr><th>Model</th><th>Tasks</th><th>Modes</th><th>Choose it for</th></tr>
        <tr><td><a href="/models/yolo26">YOLO26 🚀 NEW</a></td><td>Detect, Segment, Classify</td><td>Train, Predict, Export</td><td>New projects</td></tr>
        <tr><td><a href="/models/yolo11">YOLO11</a></td><td>Detect, Segment, Classify</td><td>Train, Predict, Export</td><td>Stable workloads</td></tr>
        <tr><td><a href="/models/yolov10">YOLOv10</a></td><td>Detect</td><td>Train, Predict, Export</td><td>NMS-free detector</td></tr>
        <tr><td><a href="/models/yolov9">YOLOv9</a></td><td>Detect, Segment</td><td>Train, Predict, Export</td><td>PGI detector</td></tr>
        <tr><td><a href="/models/rtdetr">RT-DETR</a></td><td>Detect</td><td>Train, Predict, Export</td><td>Transformer detector</td></tr>
        </table></body></html>
        """
        result = parse_ultralytics_model_index(html)
        self.assertEqual(result["model_count"], 5)
        self.assertEqual(result["models"][0]["name"], "YOLO26")
        self.assertIn("Classify", result["models"][0]["tasks"])
        self.assertEqual(
            result["models"][0]["detection_checkpoints"],
            ["yolo26n.pt", "yolo26s.pt", "yolo26m.pt", "yolo26l.pt", "yolo26x.pt"],
        )
        self.assertIn("AGPL-3.0", result["models"][0]["license_note"])
        self.assertEqual(
            result["models"][2]["detection_checkpoints"],
            ["yolov10n.pt", "yolov10s.pt", "yolov10m.pt", "yolov10b.pt", "yolov10l.pt", "yolov10x.pt"],
        )
        self.assertEqual(
            result["models"][3]["detection_checkpoints"],
            ["yolov9t.pt", "yolov9s.pt", "yolov9m.pt", "yolov9c.pt", "yolov9e.pt"],
        )
        self.assertEqual(result["models"][4]["id"], "rt-detr")
        self.assertEqual(result["source_url"], CATALOG_URL)

    def test_future_preview_is_not_marked_downloadable(self):
        html = """
        <html><body>
        <h2>YOLO27 — Coming Soon</h2>
        <p>YOLO27 weights are unavailable.</p>
        <table>
        <tr><th>Model</th><th>Tasks</th><th>Modes</th><th>Choose it for</th></tr>
        <tr><td>YOLO26</td><td>Detect</td><td>Train, Predict</td><td>Released model</td></tr>
        </table></body></html>
        """
        result = parse_ultralytics_model_index(html)
        self.assertEqual(result["models"][0]["availability"], "preview")
        self.assertEqual(result["models"][0]["name"], "YOLO27")
        self.assertTrue(any(item["name"] == "YOLO26" for item in result["models"]))
        self.assertFalse(result["models"][0]["runtime_compatible"])

    def test_rejects_missing_official_table(self):
        with self.assertRaises(ValueError):
            parse_ultralytics_model_index("<html><body>Nothing here</body></html>")


if __name__ == "__main__":
    unittest.main(verbosity=2)
