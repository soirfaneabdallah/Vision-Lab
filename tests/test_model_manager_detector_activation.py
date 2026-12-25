"""Tests de sélection et d'activation d'un détecteur ONNX utilisateur."""

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from fishid.controllers.model_manager import ModelManager


class _FakeDetector:
    instances = []
    next_load_result = True

    def __init__(self, model_path):
        self.model_path = model_path
        self.conf_threshold = 0.2
        self.nms_threshold = 0.1
        self.session = None
        self.unloaded = False
        type(self).instances.append(self)

    def load_model(self, use_gpu=False):
        if type(self).next_load_result:
            self.session = object()
            return True
        return False

    def unload_model(self):
        self.unloaded = True
        self.session = None


class TestModelManagerDetectorActivation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.onnx_path = (
            self.root / "ultralytics" / "yolo26n" / "yolo26n.onnx"
        )
        self.onnx_path.parent.mkdir(parents=True)
        self.onnx_path.write_bytes(b"onnx")
        _FakeDetector.instances = []
        _FakeDetector.next_load_result = True

        fake_module = types.ModuleType("fishid.core.object_detector_yolov8")
        fake_module.YOLOv8Detector = _FakeDetector
        self.module_patch = patch.dict(
            sys.modules,
            {"fishid.core.object_detector_yolov8": fake_module},
        )
        self.module_patch.start()

    def tearDown(self):
        self.module_patch.stop()
        self.temp.cleanup()

    def test_configured_relative_detector_is_used_on_startup(self):
        manager = ModelManager(
            models_dir=str(self.root),
            active_detector_path="ultralytics/yolo26n/yolo26n.onnx",
        )
        self.assertEqual(
            Path(manager._model_path("yolo")).resolve(),
            self.onnx_path.resolve(),
        )
        self.assertEqual(
            manager.get_active_detector_relative_path(),
            "ultralytics/yolo26n/yolo26n.onnx",
        )

    def test_activation_swaps_only_after_successful_load(self):
        manager = ModelManager(models_dir=str(self.root))
        previous = _FakeDetector(str(self.root / "old.onnx"))
        previous.session = object()
        manager.yolo_detector = previous
        manager.states["yolo"] = True

        manifest = self.onnx_path.parent / "visionlab_model.json"
        manifest.write_text(
            '{"detector_kind":"generic_pretrained"}',
            encoding="utf-8",
        )
        self.assertTrue(manager.activate_detector(self.onnx_path, use_gpu=False))
        self.assertTrue(manager.generic_detector)
        self.assertIsNot(manager.yolo_detector, previous)
        self.assertTrue(previous.unloaded)
        self.assertEqual(
            manager.get_active_detector_relative_path(),
            "ultralytics/yolo26n/yolo26n.onnx",
        )
        self.assertTrue(manager.states["yolo"])

    def test_failed_activation_keeps_previous_detector(self):
        manager = ModelManager(models_dir=str(self.root))
        previous = _FakeDetector(str(self.root / "old.onnx"))
        previous.session = object()
        manager.yolo_detector = previous
        manager.states["yolo"] = True
        _FakeDetector.next_load_result = False

        self.assertFalse(manager.activate_detector(self.onnx_path, use_gpu=False))
        self.assertIs(manager.yolo_detector, previous)
        self.assertFalse(previous.unloaded)
        self.assertEqual(manager.get_active_detector_relative_path(), "")
        self.assertTrue(manager.states["yolo"])

    def test_paths_outside_user_model_directory_are_rejected(self):
        manager = ModelManager(models_dir=str(self.root))
        outside_temp = tempfile.TemporaryDirectory()
        outside = Path(outside_temp.name) / "outside.onnx"
        outside.write_bytes(b"onnx")
        try:
            self.assertFalse(manager.activate_detector(outside, use_gpu=False))
        finally:
            outside_temp.cleanup()

    def test_pt_file_cannot_be_activated_directly(self):
        manager = ModelManager(models_dir=str(self.root))
        pt_path = self.root / "ultralytics" / "yolo26n" / "weights.pt"
        pt_path.write_bytes(b"pt")
        self.assertFalse(manager.activate_detector(pt_path, use_gpu=False))


if __name__ == "__main__":
    unittest.main()
