"""Tests for versioned model storage and hardware warnings."""
import json
import tempfile
import unittest
from pathlib import Path

from fishid.core.model_version_store import (
    ModelVersionError,
    ModelVersionStore,
    assess_hardware_compatibility,
)


class ModelVersionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = ModelVersionStore(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def install_fixture(self, pipeline="fish", version="1.0.0", components=None):
        directory = self.store.version_dir(pipeline, version)
        directory.mkdir(parents=True)
        components = components or {"dinov2": "backbone.onnx", "fish": "classifier.onnx", "fish_labels": "fish.names"}
        for filename in components.values():
            (directory / filename).write_bytes(b"model")
        (directory / self.store.MANIFEST_NAME).write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": pipeline,
            "version": version,
            "name": f"{pipeline} {version}",
            "components": components,
        }), encoding="utf-8")
        return directory

    def test_lists_installed_versions_and_component_paths(self):
        directory = self.install_fixture()
        items = self.store.list_installed("fish")
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["installed"])
        self.store.set_active("fish", "1.0.0")
        self.assertEqual(self.store.get_component_path("fish", "fish"), directory / "classifier.onnx")

    def test_activation_rejects_missing_model_files(self):
        directory = self.store.version_dir("waste", "2.0")
        directory.mkdir(parents=True)
        (directory / self.store.MANIFEST_NAME).write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": "waste",
            "version": "2.0",
            "components": {"waste_direct": "missing.onnx"},
        }), encoding="utf-8")
        with self.assertRaises(ModelVersionError):
            self.store.set_active("waste", "2.0")

    def test_manifest_rejects_component_from_other_pipeline(self):
        directory = self.store.version_dir("waste", "1.0")
        directory.mkdir(parents=True)
        (directory / self.store.MANIFEST_NAME).write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": "waste",
            "version": "1.0",
            "components": {"fish": "classifier.onnx"},
        }), encoding="utf-8")
        with self.assertRaises(ModelVersionError):
            self.store.read_manifest("waste", "1.0")

    def test_manifest_rejects_path_traversal(self):
        directory = self.store.version_dir("fish", "1.0")
        directory.mkdir(parents=True)
        (directory / self.store.MANIFEST_NAME).write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": "fish",
            "version": "1.0",
            "components": {"fish": "../outside.onnx"},
        }), encoding="utf-8")
        with self.assertRaises(ModelVersionError):
            self.store.read_manifest("fish", "1.0")

    def test_selection_is_persistent_per_pipeline(self):
        self.install_fixture("fish", "1.0")
        self.install_fixture("waste", "2.0", {"waste_direct": "waste.onnx"})
        self.store.set_active("fish", "1.0")
        self.store.set_active("waste", "2.0")
        self.assertEqual(self.store.get_selection(), {"fish": "1.0", "waste": "2.0"})

    def test_missing_auxiliary_file_marks_version_incomplete(self):
        directory = self.store.version_dir("fish", "1.2")
        directory.mkdir(parents=True)
        (directory / "backbone.onnx").write_bytes(b"model")
        (directory / self.store.MANIFEST_NAME).write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": "fish",
            "version": "1.2",
            "components": {"dinov2": "backbone.onnx", "fish": "classifier.onnx", "fish_labels": "fish.names"},
            "files": ["backbone.onnx", "classifier.onnx", "fish.names", "backbone.onnx.data"],
        }), encoding="utf-8")
        result = self.store.list_installed("fish")[0]
        self.assertFalse(result["installed"])
        self.assertIn("classifier.onnx", result["missing_files"])
        self.assertIn("backbone.onnx.data", result["missing_files"])

    def test_fish_version_requires_version_matched_class_labels(self):
        directory = self.store.version_dir("fish", "4.0")
        directory.mkdir(parents=True)
        for filename in ("backbone.onnx", "classifier.onnx"):
            (directory / filename).write_bytes(b"model")
        (directory / self.store.MANIFEST_NAME).write_text(json.dumps({
            "schema_version": "1.0",
            "pipeline": "fish",
            "version": "4.0",
            "components": {
                "dinov2": "backbone.onnx",
                "fish": "classifier.onnx",
            },
        }), encoding="utf-8")
        with self.assertRaises(ModelVersionError):
            self.store.read_manifest("fish", "4.0")

    def test_invalid_pipeline_is_rejected(self):
        with self.assertRaises(ModelVersionError):
            self.store.version_dir("../fish", "1.0")


class HardwareCompatibilityTests(unittest.TestCase):
    def test_warns_but_keeps_override_available(self):
        result = assess_hardware_compatibility(
            {"ram_gb": 16, "disk_gb": 10, "vram_gb": 8, "gpu": True},
            {
                "memory": {"available_gb": 4},
                "disk": {"free_gb": 20},
                "gpu": {"devices": [{"total_vram_gb": 4}]},
                "onnx_runtime": {
                    "cuda_provider_available": False,
                    "tensorrt_provider_available": False,
                },
            },
        )
        self.assertFalse(result["compatible"])
        self.assertTrue(result["can_override"])
        self.assertEqual(len(result["warnings"]), 3)
        self.assertTrue(any("ONNX Runtime" in warning for warning in result["warnings"]))


    def test_gpu_card_without_onnx_acceleration_is_reported_as_unknown(self):
        result = assess_hardware_compatibility(
            {"gpu": True},
            {"gpu": {"devices": [{"total_vram_gb": 8}]}},
        )
        self.assertTrue(result["compatible"])
        self.assertIn("Fournisseur GPU ONNX", result["unknown"])

    def test_unknown_hardware_is_not_misreported_as_failure(self):
        result = assess_hardware_compatibility({"ram_gb": 8}, {})
        self.assertTrue(result["compatible"])
        self.assertEqual(result["unknown"], ["RAM"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
