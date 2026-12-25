
import tempfile
import threading
import unittest

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fishid.core.model_installer import (
    ModelInstaller,
    ModelInstallationError,
)


@dataclass
class FakeArtifact:
    filename: str
    location: str
    provider: str = "local"
    sha256: str | None = None


class FakeValidator:
    def __init__(self, valid=True):
        self.valid = valid

    def validate_model(self, model, file_paths=None):
        if self.valid:
            return SimpleNamespace(
                valid=True,
                errors=[],
                warnings=[],
            )

        return SimpleNamespace(
            valid=False,
            errors=["Validation synthétique échouée."],
            warnings=[],
        )


class TestModelInstaller(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.models_dir = self.root / "models"
        self.sources_dir = self.root / "sources"

        self.models_dir.mkdir()
        self.sources_dir.mkdir()

        self.validator = FakeValidator()

        self.installer = ModelInstaller(
            models_dir=self.models_dir,
            validator=self.validator,
        )

    def tearDown(self):
        self.temp.cleanup()

    def create_source(self, filename, content=b"model-content"):
        path = self.sources_dir / filename
        path.write_bytes(content)

        return FakeArtifact(
            filename=filename,
            location=str(path),
        )

    def create_model(self, filenames):
        return {
            "id": "test_model",
            "name": "Test model",
            "files": [
                {
                    "filename": filename,
                    "required": True,
                    "role": "model",
                }
                for filename in filenames
            ],
        }

    def test_install_single_local_file(self):
        artifact = self.create_source("model.onnx")
        model = self.create_model(["model.onnx"])

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
        )

        self.assertTrue(result.success)
        self.assertIn("model.onnx", result.installed_files)
        self.assertTrue(
            (self.models_dir / "model.onnx").is_file()
        )

    def test_install_multiple_local_files(self):
        artifacts = [
            self.create_source("backbone.onnx", b"backbone"),
            self.create_source("backbone.onnx.data", b"external-data"),
        ]

        model = self.create_model([
            "backbone.onnx",
            "backbone.onnx.data",
        ])

        result = self.installer.install_model(
            model=model,
            artifacts=artifacts,
        )

        self.assertTrue(result.success)

        for filename in (
            "backbone.onnx",
            "backbone.onnx.data",
        ):
            self.assertTrue(
                (self.models_dir / filename).is_file()
            )

    def test_missing_required_artifact(self):
        model = self.create_model([
            "model.onnx",
            "weights.onnx.data",
        ])

        artifact = self.create_source("model.onnx")

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
        )

        self.assertFalse(result.success)
        self.assertTrue(result.errors)

        self.assertFalse(
            (self.models_dir / "model.onnx").exists()
        )

    def test_validation_failure_preserves_existing_file(self):
        destination = self.models_dir / "model.onnx"
        destination.write_bytes(b"original-model")

        artifact = self.create_source(
            "model.onnx",
            b"new-model",
        )

        model = self.create_model(["model.onnx"])

        self.validator.valid = False

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
        )

        self.assertFalse(result.success)

        self.assertEqual(
            destination.read_bytes(),
            b"original-model",
        )

    def test_overwrite_false_preserves_existing_file(self):
        destination = self.models_dir / "model.onnx"
        destination.write_bytes(b"original-model")

        artifact = self.create_source(
            "model.onnx",
            b"new-model",
        )

        model = self.create_model(["model.onnx"])

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
            overwrite=False,
        )

        self.assertFalse(result.success)

        self.assertEqual(
            destination.read_bytes(),
            b"original-model",
        )

    def test_cancelled_installation_does_not_modify_files(self):
        destination = self.models_dir / "model.onnx"
        destination.write_bytes(b"original-model")

        artifact = self.create_source(
            "model.onnx",
            b"new-model",
        )

        model = self.create_model(["model.onnx"])

        cancel_event = threading.Event()
        cancel_event.set()

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
            cancel_event=cancel_event,
        )

        self.assertFalse(result.success)

        self.assertEqual(
            destination.read_bytes(),
            b"original-model",
        )

    def test_rollback_restores_previous_file(self):
        first_destination = self.models_dir / "first.onnx"
        second_destination = self.models_dir / "second.onnx"

        first_destination.write_bytes(b"old-first")
        second_destination.write_bytes(b"old-second")

        artifacts = [
            self.create_source("first.onnx", b"new-first"),
            self.create_source("second.onnx", b"new-second"),
        ]

        model = self.create_model([
            "first.onnx",
            "second.onnx",
        ])

        import fishid.core.model_installer as installer_module

        original_replace = installer_module.os.replace
        failure_triggered = False

        def controlled_replace(source, destination):
            nonlocal failure_triggered

            source_path = Path(source)
            destination_path = Path(destination)

            # Simule une panne lors du remplacement du deuxième fichier.
            if (
                destination_path.resolve() == second_destination.resolve()
                and source_path.name.casefold() == "second.onnx"
                and not failure_triggered
            ):
                failure_triggered = True
                raise OSError("Erreur de remplacement simulée.")

            return original_replace(source, destination)

        with patch.object(
            installer_module.os,
            "replace",
            side_effect=controlled_replace,
        ):
            result = self.installer.install_model(
                model=model,
                artifacts=artifacts,
            )

        self.assertTrue(
            failure_triggered,
            "La panne simulée sur second.onnx n'a pas été déclenchée.",
        )
        self.assertFalse(result.success)

        self.assertEqual(
            first_destination.read_bytes(),
            b"old-first",
        )

        self.assertEqual(
            second_destination.read_bytes(),
            b"old-second",
        )

    def test_temporary_directory_is_cleaned(self):
        artifact = self.create_source("model.onnx")
        model = self.create_model(["model.onnx"])

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
        )

        self.assertTrue(result.success)

        remaining = list(
            self.models_dir.glob(".install-*")
        )

        self.assertEqual(remaining, [])

    def test_unknown_artifact_is_rejected(self):
        artifact = self.create_source("unknown.onnx")
        model = self.create_model(["model.onnx"])

        result = self.installer.install_model(
            model=model,
            artifacts=[artifact],
        )

        self.assertFalse(result.success)
        self.assertTrue(result.errors)

        self.assertFalse(
            (self.models_dir / "unknown.onnx").exists()
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
