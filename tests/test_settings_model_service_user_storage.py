"""The legacy model catalogue must install into writable user storage."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fishid.controllers.settings_handler import SettingsHandler


class SettingsModelServiceStorageTests(unittest.TestCase):
    def test_packaged_catalogue_is_copied_to_user_writable_directory(self):
        repository_root = Path(__file__).resolve().parents[1]
        bundled_models = repository_root / "models"

        with tempfile.TemporaryDirectory() as temporary:
            user_models = Path(temporary) / "Vision Lab" / "models"
            manager = SimpleNamespace(
                models_dir=str(bundled_models),
                user_models_dir=user_models,
            )
            handler = SettingsHandler(
                parent=None,
                model_manager=manager,
                duplicate_checker=None,
                app_settings={},
            )

            self.assertTrue(handler._ensure_model_management_service())
            self.assertIsNotNone(handler.model_management_service)
            self.assertEqual(
                handler.model_management_service.models_dir.resolve(),
                user_models.resolve(),
            )

            self.assertTrue((user_models / "registry.json").is_file())
            self.assertTrue((user_models / "classifier_fish.onnx").is_file())
            self.assertTrue((user_models / "classifier_fish.names").is_file())
            self.assertTrue((user_models / "classifier_waste_direct.onnx").is_file())
            self.assertTrue((user_models / "classifier_waste_direct.json").is_file())

            # The large DINOv2 sidecar is fetched through its verified source,
            # not duplicated automatically in every user's writable store.
            self.assertFalse((user_models / "dinov2_backbone.onnx.data").exists())

            self.assertGreaterEqual(
                len(handler.model_management_service.list_models()),
                1,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
