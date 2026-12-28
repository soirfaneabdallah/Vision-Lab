"""Runtime path resolution tests for selected model versions."""
import json
import tempfile
import unittest
from pathlib import Path

from fishid.controllers.model_manager import ModelManager


class VersionedRuntimePathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store_root = self.root / "user_models"
        self.store_root.mkdir()
        self.manager = ModelManager(
            models_dir=str(self.root / "bundled"),
            user_models_dir=str(self.store_root),
        )

    def tearDown(self):
        self.temp.cleanup()

    def add_version(self, pipeline, version, components):
        directory = self.store_root / "versions" / pipeline / version
        directory.mkdir(parents=True)
        for filename in components.values():
            (directory / filename).write_bytes(b"model")
        (directory / "visionlab_model.json").write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": pipeline,
            "version": version,
            "components": components,
        }), encoding="utf-8")
        self.manager.version_store.set_active(pipeline, version)
        return directory

    def test_fish_backbone_and_classifier_resolve_to_active_version(self):
        directory = self.add_version(
            "fish", "2.0.0",
            {"dinov2": "dinov2_backbone.onnx", "fish": "classifier_fish.onnx", "fish_labels": "classifier_fish.names"},
        )
        backbone_path = Path(self.manager._model_path("dinov2"))
        classifier_path = Path(self.manager._model_path("fish"))
        self.assertEqual(backbone_path.name, "dinov2_backbone.onnx")
        self.assertEqual(classifier_path.name, "classifier_fish.onnx")
        self.assertEqual(backbone_path.parent.name, "2.0.0")
        self.assertEqual(classifier_path.parent.name, "2.0.0")
        names_path = Path(self.manager.version_store.get_component_path("fish", "fish_labels"))
        self.assertEqual(names_path.name, "classifier_fish.names")
        self.assertEqual(names_path.parent.name, "2.0.0")

    def test_waste_direct_classifier_resolves_to_active_version(self):
        directory = self.add_version(
            "waste", "3.0.0",
            {"waste_direct": "classifier_waste_direct.onnx"},
        )
        selected_path = Path(self.manager._model_path("waste_direct"))
        self.assertEqual(selected_path.name, "classifier_waste_direct.onnx")
        self.assertEqual(selected_path.parent.name, "3.0.0")
        self.assertNotEqual(
            Path(self.manager._model_path("waste")).parent.name,
            "3.0.0",
        )

    def test_bundled_model_remains_fallback_without_selection(self):
        self.assertEqual(
            Path(self.manager._model_path("fish")),
            Path(self.manager.models_dir) / "classifier_fish.onnx",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
