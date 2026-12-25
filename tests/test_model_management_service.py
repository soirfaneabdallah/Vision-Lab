
"""Tests unitaires du service de gestion des modèles Vision Lab."""

import tempfile
import threading
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fishid.services.model_management_service import (
    ModelManagementService,
    ModelManagementResult,
    ModelNotFoundError,
    ModelResolutionError,
)


class FakeArtifact:
    def __init__(
        self,
        filename,
        location,
        is_remote=False,
        sha256=None,
    ):
        self.filename = filename
        self.location = str(location)
        self.provider = "local"
        self.is_remote = is_remote
        self.sha256 = sha256


class FakeSourceFactory:

    artifacts = {}

    @classmethod
    def resolve(cls, model, file_info, models_dir):
        filename = file_info["filename"]

        if filename not in cls.artifacts:
            raise FileNotFoundError(filename)

        return cls.artifacts[filename]


class TestModelManagementService(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.models_dir = self.root / "models"
        self.models_dir.mkdir()

        self.registry = Mock()
        self.validator = Mock()
        self.installer = Mock()

        self.model = {
            "id": "test_model",
            "name": "Test model",
            "files": [
                {
                    "filename": "model.onnx",
                    "required": True,
                    "role": "model",
                }
            ],
            "dependencies": [],
        }

        self.registry.load_registry.return_value = {
            "models": {}
        }

        self.registry.get_model.return_value = self.model

        self.registry.get_catalog_info.return_value = {
            "name": "Vision Lab Model Registry",
            "version": "1.0.0",
        }

        self.registry.list_models.return_value = [
            self.model
        ]

        self.registry.get_dependencies.return_value = []

        self.registry.check_dependencies_installed.return_value = {
            "valid": True,
            "dependencies": [],
            "missing": [],
        }

        self.registry.get_model_installation_status.return_value = {
            "installed": True,
            "missing_files": [],
        }

        self.registry.list_installation_status.return_value = [
            {
                "model_id": "test_model",
                "installed": True,
            }
        ]

        self.artifact_path = self.root / "source.onnx"
        self.artifact_path.write_bytes(b"fake-model")

        self.artifact = FakeArtifact(
            "model.onnx",
            self.artifact_path,
        )

        FakeSourceFactory.artifacts = {
            "model.onnx": self.artifact,
        }

        self.service = ModelManagementService(
            models_dir=self.models_dir,
            registry_manager=self.registry,
            validator=self.validator,
            installer=self.installer,
            source_factory=FakeSourceFactory,
        )

    def tearDown(self):
        FakeSourceFactory.artifacts = {}
        self.temp.cleanup()

    # --------------------------------------------------
    # INITIALISATION
    # --------------------------------------------------

    def test_service_initialization_loads_registry(self):
        self.registry.load_registry.assert_called_once()

    def test_service_rejects_missing_models_directory(self):
        missing_dir = self.root / "missing"

        with self.assertRaises(Exception):
            ModelManagementService(
                models_dir=missing_dir,
                registry_manager=self.registry,
            )

    # --------------------------------------------------
    # CATALOGUE
    # --------------------------------------------------

    def test_get_catalog(self):
        result = self.service.get_catalog()

        self.assertEqual(
            result["name"],
            "Vision Lab Model Registry",
        )

        self.registry.get_catalog_info.assert_called_once()

    def test_list_models(self):
        result = self.service.list_models()

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], "test_model")

    def test_get_model(self):
        result = self.service.get_model("test_model")

        self.assertEqual(result["id"], "test_model")

    def test_unknown_model_raises_error(self):
        self.registry.get_model.return_value = None

        with self.assertRaises(ModelNotFoundError):
            self.service.get_model("unknown_model")

    def test_get_model_details(self):
        result = self.service.get_model_details("test_model")

        self.assertIn("model", result)
        self.assertIn("installation", result)
        self.assertIn("dependencies", result)

    # --------------------------------------------------
    # INSTALLATION STATUS
    # --------------------------------------------------

    def test_get_model_installation_status(self):
        result = self.service.get_installation_status(
            "test_model"
        )

        self.assertTrue(result["installed"])

    def test_get_global_installation_status(self):
        result = self.service.get_installation_status()

        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["installed"])

    # --------------------------------------------------
    # DEPENDENCIES
    # --------------------------------------------------

    def test_get_dependencies(self):
        self.registry.get_dependencies.return_value = [
            "dinov2_backbone"
        ]

        result = self.service.get_dependencies("test_model")

        self.assertEqual(
            result,
            ["dinov2_backbone"],
        )

    def test_check_dependencies_valid(self):
        self.registry.check_dependencies_installed.return_value = {
            "valid": True,
            "dependencies": [],
            "missing": [],
        }

        result = self.service.check_dependencies("test_model")

        self.assertTrue(result["valid"])

    def test_check_dependencies_invalid(self):
        self.registry.get_dependencies.return_value = [
            "dinov2_backbone"
        ]

        self.registry.check_dependencies_installed.return_value = {
            "valid": False,
            "dependencies": ["dinov2_backbone"],
            "missing": ["dinov2_backbone"],
        }

        self.registry.get_model_installation_status.return_value = {
            "installed": False,
            "missing_files": ["dinov2_backbone.onnx"],
        }

        result = self.service.check_dependencies("test_model")

        # Le service doit respecter le champ valid du registre.
        self.assertFalse(result["valid"])

    # --------------------------------------------------
    # SOURCE RESOLUTION
    # --------------------------------------------------

    def test_resolve_local_model(self):
        result = self.service.resolve_model("test_model")

        self.assertEqual(len(result), 1)
        self.assertEqual(
            result[0].filename,
            "model.onnx",
        )

    def test_resolve_model_without_optional_files(self):
        model = {
            "id": "optional_model",
            "files": [
                {
                    "filename": "model.onnx",
                    "required": True,
                    "role": "model",
                },
                {
                    "filename": "labels.txt",
                    "required": False,
                    "role": "labels",
                },
            ],
        }

        self.registry.get_model.return_value = model

        self.artifact_path.write_bytes(b"fake-model")

        result = self.service.resolve_model(
            "optional_model",
            include_optional=False,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].filename, "model.onnx")

    def test_missing_required_source_raises_error(self):
        FakeSourceFactory.artifacts = {}

        with self.assertRaises(ModelResolutionError):
            self.service.resolve_model("test_model")

    def test_remote_artifact_can_be_resolved_without_download(self):
        remote_artifact = FakeArtifact(
            "remote.onnx",
            "https://example.invalid/remote.onnx",
            is_remote=True,
            sha256="a" * 64,
        )

        FakeSourceFactory.artifacts = {
            "model.onnx": remote_artifact,
        }

        result = self.service.resolve_model("test_model")

        self.assertEqual(len(result), 1)
        self.assertTrue(result[0].is_remote)

    # --------------------------------------------------
    # VALIDATION
    # --------------------------------------------------

    def test_validate_model(self):
        installed_file = self.models_dir / "model.onnx"
        installed_file.write_bytes(b"installed-model")

        validation_result = SimpleNamespace(
            valid=True,
            errors=[],
            warnings=[],
        )

        self.validator.validate_model.return_value = (
            validation_result
        )

        result = self.service.validate_model("test_model")

        self.assertTrue(result.valid)

        self.validator.validate_model.assert_called_once()

    # --------------------------------------------------
    # INSTALLATION
    # --------------------------------------------------

    def test_install_model_success(self):
        installation_result = SimpleNamespace(
            success=True,
            message="Installation réussie.",
            installed_files=["model.onnx"],
            skipped_files=[],
            errors=[],
            warnings=[],
            rolled_back=False,
            backup_path=None,
        )

        self.installer.install_model.return_value = (
            installation_result
        )

        result = self.service.install_model("test_model")

        self.assertTrue(result.success)
        self.assertEqual(
            result.installed_files,
            ["model.onnx"],
        )

        self.installer.install_model.assert_called_once()

    def test_install_model_dependency_failure(self):
        self.registry.check_dependencies_installed.return_value = {
            "valid": False,
            "dependencies": ["missing_dependency"],
            "missing": ["missing_dependency"],
        }

        self.registry.get_dependencies.return_value = [
            "missing_dependency"
        ]

        self.registry.get_model_installation_status.return_value = {
            "installed": False,
            "missing_files": ["missing.onnx"],
        }

        result = self.service.install_model("test_model")

        self.assertFalse(result.success)
        self.assertTrue(result.errors)

        self.installer.install_model.assert_not_called()

    def test_install_model_cancelled_before_installation(self):
        cancel_event = threading.Event()
        cancel_event.set()

        result = self.service.install_model(
            "test_model",
            cancel_event=cancel_event,
        )

        self.assertFalse(result.success)

        self.installer.install_model.assert_not_called()

    def test_install_model_overwrite_parameter(self):
        installation_result = SimpleNamespace(
            success=True,
            message="OK",
            installed_files=["model.onnx"],
            skipped_files=[],
            errors=[],
            warnings=[],
            rolled_back=False,
            backup_path=None,
        )

        self.installer.install_model.return_value = (
            installation_result
        )

        self.service.install_model(
            "test_model",
            overwrite=False,
        )

        kwargs = self.installer.install_model.call_args.kwargs

        self.assertFalse(kwargs["overwrite"])

    def test_installer_failure_is_returned(self):
        installation_result = SimpleNamespace(
            success=False,
            message="Échec.",
            installed_files=[],
            skipped_files=[],
            errors=["Erreur simulée."],
            warnings=[],
            rolled_back=True,
            backup_path=None,
        )

        self.installer.install_model.return_value = (
            installation_result
        )

        result = self.service.install_model("test_model")

        self.assertFalse(result.success)
        self.assertIn("Erreur simulée.", result.errors)

    def test_model_management_result_conversion(self):
        installation_result = SimpleNamespace(
            success=True,
            message="OK",
            installed_files=["model.onnx"],
            skipped_files=[],
            errors=[],
            warnings=["Avertissement"],
            rolled_back=False,
            backup_path=None,
        )

        result = ModelManagementResult.from_installation_result(
            "test_model",
            installation_result,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.model_id, "test_model")
        self.assertEqual(result.warnings, ["Avertissement"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
