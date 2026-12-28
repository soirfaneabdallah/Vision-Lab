"""Fresh-install contract: defaults are populated, user history starts empty."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fishid.controllers.app_controller import load_settings
from fishid.core.annotation_store import AnnotationStore
from fishid.core.event_log import EventLogStore
from fishid.core.experiment_store import ExperimentStore
from fishid.core.model_version_store import ModelVersionStore
from fishid.core.project_manager import ProjectManager
from fishid.core.session_history import SessionHistory


class _EmptySettings:
    """Emulate a brand-new QSettings profile without stored user overrides."""

    @staticmethod
    def value(key, default):
        return default


class FreshInstallStateTests(unittest.TestCase):
    def test_first_run_uses_product_defaults_not_null_settings(self):
        with patch(
            "fishid.controllers.app_controller.get_settings_store",
            return_value=_EmptySettings(),
        ):
            settings = load_settings()

        self.assertEqual(settings["report_author"], "Vision Lab")
        self.assertEqual(settings["mode"], "fish")
        self.assertEqual(settings["theme"], "dark")
        self.assertEqual(settings["conf_threshold"], 0.4)
        self.assertEqual(settings["anomaly_threshold"], 0.9)
        self.assertEqual(settings["frame_interval"], 10)
        self.assertFalse(settings["save_predictions"])
        self.assertFalse(settings["use_gpu"])
        # Empty strings are sentinels; FishIDApp resolves them to writable
        # per-user workspace paths on first launch.
        self.assertEqual(settings["output_dir"], "")
        self.assertEqual(settings["project_library_dir"], "")
        self.assertEqual(settings["active_project_id"], "")

    def test_all_user_history_stores_start_without_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            sessions = SessionHistory(base_path=str(root))
            self.assertEqual(sessions.load(), [])
            self.assertFalse(Path(sessions.history_path).exists())

            experiments = ExperimentStore(root)
            self.assertEqual(experiments.list_experiments(), [])
            self.assertFalse(experiments.path.exists())

            events = EventLogStore(root)
            self.assertEqual(events.read(), [])
            self.assertFalse(events.path.exists())

            annotations = AnnotationStore(str(root))
            self.assertFalse(annotations.records_path.exists())
            self.assertFalse(annotations.history_path.exists())
            self.assertFalse(annotations.class_map_path.exists())

            projects = ProjectManager(root)
            self.assertEqual(projects.list_projects(), [])

            model_versions = ModelVersionStore(root / "user-models")
            self.assertEqual(model_versions.list_installed(), [])
            self.assertEqual(model_versions.get_selection(), {})
            self.assertFalse(model_versions.selection_path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
