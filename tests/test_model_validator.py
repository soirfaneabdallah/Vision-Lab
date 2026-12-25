
"""Tests du validateur de modèles Vision Lab."""

import hashlib
import tempfile
import unittest

from pathlib import Path

from fishid.core.model_validator import ModelValidator


class TestModelValidator(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.models_dir = Path(self.temp_dir.name)

        self.validator = ModelValidator(
            models_dir=self.models_dir,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_file(self, filename, content):
        path = self.models_dir / filename
        path.write_bytes(content)
        return path

    def test_valid_file_without_sha256(self):
        content = b"fake-onnx-model-content"

        self.create_file(
            "model.onnx",
            content,
        )

        result = self.validator.validate_file(
            self.models_dir / "model.onnx",
            {
                "filename": "model.onnx",
                "required": True,
                "role": "model",
            },
        )

        self.assertTrue(result.valid)
        self.assertTrue(result.exists)
        self.assertFalse(result.hash_verified)
        self.assertTrue(result.warnings)

    def test_valid_sha256(self):
        content = b"fake-onnx-model-content"

        self.create_file(
            "model.onnx",
            content,
        )

        expected_hash = hashlib.sha256(content).hexdigest()

        result = self.validator.validate_file(
            self.models_dir / "model.onnx",
            {
                "filename": "model.onnx",
                "required": True,
                "role": "model",
                "sha256": expected_hash,
                "size_bytes": len(content),
            },
        )

        self.assertTrue(result.valid)
        self.assertTrue(result.hash_verified)

    def test_invalid_sha256(self):
        self.create_file(
            "model.onnx",
            b"fake-model",
        )

        result = self.validator.validate_file(
            self.models_dir / "model.onnx",
            {
                "filename": "model.onnx",
                "role": "model",
                "sha256": "0" * 64,
            },
        )

        self.assertFalse(result.valid)
        self.assertTrue(
            any("SHA-256 incorrect" in error for error in result.errors)
        )

    def test_invalid_size(self):
        content = b"fake-model"

        self.create_file(
            "model.onnx",
            content,
        )

        result = self.validator.validate_file(
            self.models_dir / "model.onnx",
            {
                "filename": "model.onnx",
                "role": "model",
                "size_bytes": 999,
            },
        )

        self.assertFalse(result.valid)

    def test_missing_required_file(self):
        result = self.validator.validate_file(
            self.models_dir / "missing.onnx",
            {
                "filename": "missing.onnx",
                "required": True,
                "role": "model",
            },
        )

        self.assertFalse(result.valid)
        self.assertFalse(result.exists)

    def test_optional_file(self):
        model = {
            "id": "test_model",
            "name": "Test model",
            "files": [
                {
                    "filename": "model.onnx",
                    "required": True,
                    "role": "model",
                },
                {
                    "filename": "labels.names",
                    "required": False,
                    "role": "labels",
                },
            ],
        }

        self.create_file(
            "model.onnx",
            b"fake-model",
        )

        result = self.validator.validate_model(model)

        self.assertTrue(result.valid)
        self.assertEqual(result.files_missing, 0)
        self.assertEqual(result.optional_files_missing, 1)

    def test_multiple_files_model(self):
        model_content = b"fake-model"
        data_content = b"fake-external-data"

        self.create_file(
            "dinov2_backbone.onnx",
            model_content,
        )

        self.create_file(
            "dinov2_backbone.onnx.data",
            data_content,
        )

        model = {
            "id": "dinov2_backbone",
            "name": "DINOv2 Backbone",
            "files": [
                {
                    "filename": "dinov2_backbone.onnx",
                    "required": True,
                    "role": "model",
                    "sha256": hashlib.sha256(
                        model_content
                    ).hexdigest(),
                },
                {
                    "filename": "dinov2_backbone.onnx.data",
                    "required": True,
                    "role": "data",
                    "sha256": hashlib.sha256(
                        data_content
                    ).hexdigest(),
                },
            ],
        }

        result = self.validator.validate_model(model)

        self.assertTrue(result.valid)
        self.assertEqual(result.files_checked, 2)
        self.assertEqual(result.files_valid, 2)

    def test_path_traversal_rejected(self):
        result = self.validator.validate_file(
            self.models_dir / "outside.onnx",
            {
                "filename": "../outside.onnx",
                "role": "model",
            },
        )

        self.assertFalse(result.valid)
        self.assertTrue(result.errors)

    def test_strict_hash_required(self):
        self.create_file(
            "model.onnx",
            b"fake-model",
        )

        result = self.validator.validate_file(
            self.models_dir / "model.onnx",
            {
                "filename": "model.onnx",
                "role": "model",
            },
            strict_hash=True,
        )

        self.assertFalse(result.valid)

    def test_pickle_is_not_loaded(self):
        content = b"this is not a real pickle"

        self.create_file(
            "model.pkl",
            content,
        )

        expected_hash = hashlib.sha256(content).hexdigest()

        result = self.validator.validate_file(
            self.models_dir / "model.pkl",
            {
                "filename": "model.pkl",
                "role": "model",
                "sha256": expected_hash,
            },
        )

        self.assertTrue(result.valid)
        self.assertTrue(result.hash_verified)


if __name__ == "__main__":
    unittest.main(verbosity=2)
