"""Tests de sélection et d'activation des détecteurs métier Vision Lab."""

import json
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

        self.specialized_path = (
            self.root / "fish_detector" / "fish_detector.onnx"
        )
        self.specialized_path.parent.mkdir(parents=True)
        self.specialized_path.write_bytes(b"onnx")
        (self.specialized_path.parent / "visionlab_model.json").write_text(
            json.dumps({"detector_kind": "fish_specialized"}),
            encoding="utf-8",
        )

        self.generic_path = self.root / "generic" / "yolo26n.onnx"
        self.generic_path.parent.mkdir(parents=True)
        self.generic_path.write_bytes(b"onnx")
        (self.generic_path.parent / "visionlab_model.json").write_text(
            json.dumps({"detector_kind": "generic_pretrained"}),
            encoding="utf-8",
        )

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

    def test_configured_specialized_detector_is_used_on_startup(self):
        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
            active_detector_path="fish_detector/fish_detector.onnx",
        )
        self.assertEqual(
            Path(manager._model_path("yolo")).resolve(),
            self.specialized_path.resolve(),
        )
        self.assertEqual(
            manager.get_active_detector_relative_path(),
            "fish_detector/fish_detector.onnx",
        )

    def test_generic_detector_is_rejected_at_startup(self):
        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
            active_detector_path="generic/yolo26n.onnx",
        )
        self.assertEqual(manager.get_active_detector_relative_path(), "")
        self.assertNotEqual(
            Path(manager._model_path("yolo")).resolve(),
            self.generic_path.resolve(),
        )

    def test_specialized_detector_activation_succeeds(self):
        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
        )
        self.assertTrue(
            manager.activate_detector(self.specialized_path, use_gpu=False)
        )
        self.assertFalse(manager.generic_detector)
        self.assertEqual(
            manager.get_active_detector_relative_path(),
            "fish_detector/fish_detector.onnx",
        )
        self.assertTrue(manager.states["yolo"])

    def test_generic_detector_activation_is_rejected(self):
        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
        )
        self.assertFalse(
            manager.activate_detector(self.generic_path, use_gpu=False)
        )
        self.assertFalse(manager.states["yolo"])
        self.assertIn("spécialisés", manager.errors["yolo"])

    def test_unmanifested_onnx_activation_is_rejected(self):
        unmanifested = self.root / "unmanifested.onnx"
        unmanifested.write_bytes(b"onnx")
        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
        )
        self.assertFalse(manager.activate_detector(unmanifested, use_gpu=False))

    def test_failed_activation_keeps_previous_detector(self):
        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
        )
        previous = _FakeDetector(str(self.root / "previous.onnx"))
        previous.session = object()
        manager.yolo_detector = previous
        manager.states["yolo"] = True
        _FakeDetector.next_load_result = False

        self.assertFalse(
            manager.activate_detector(self.specialized_path, use_gpu=False)
        )
        self.assertIs(manager.yolo_detector, previous)
        self.assertFalse(previous.unloaded)
        self.assertTrue(manager.states["yolo"])

    def test_paths_outside_user_model_directory_are_rejected(self):
        manager = ModelManager(
            models_dir=str(self.root / "models"),
            user_models_dir=str(self.root / "user"),
        )
        self.assertFalse(
            manager.activate_detector(self.specialized_path, use_gpu=False)
        )


    def test_local_yolov9t_is_used_as_guarded_generic_fallback(self):
        directory = self.root / "ultralytics" / "yolov9t"
        directory.mkdir(parents=True)
        model_path = directory / "yolov9t.onnx"
        model_path.write_bytes(b"onnx")
        (directory / "yolov9t.names").write_text(
            "\\n".join(f"class_{index}" for index in range(80)),
            encoding="utf-8",
        )
        (directory / "visionlab_model.json").write_text(
            json.dumps({
                "task": "detect",
                "detector_kind": "generic_pretrained",
            }),
            encoding="utf-8",
        )

        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
        )

        self.assertEqual(
            Path(manager._model_path("yolo")).resolve(),
            model_path.resolve(),
        )
        self.assertTrue(manager._detector_is_generic(model_path))

    def test_local_yolov9t_fallback_requires_manifest_and_names(self):
        directory = self.root / "ultralytics" / "yolov9t"
        directory.mkdir(parents=True)
        model_path = directory / "yolov9t.onnx"
        model_path.write_bytes(b"onnx")

        manager = ModelManager(
            models_dir=str(self.root),
            user_models_dir=str(self.root),
        )

        self.assertNotEqual(
            Path(manager._model_path("yolo")).resolve(),
            model_path.resolve(),
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)
