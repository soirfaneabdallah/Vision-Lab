"""Tests du journal d'expériences et des comparaisons reproductibles."""
import tempfile
import unittest
from types import SimpleNamespace

import pandas as pd

from fishid.core.experiment_store import ExperimentStore


class ExperimentStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.store = ExperimentStore(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def _analysis(self):
        return SimpleNamespace(
            evaluation_summary={"n_samples": 4, "accuracy": 0.75,
                "macro_precision": 0.8, "macro_recall": 0.7,
                "macro_f1_score": 0.74, "weighted_f1_score": 0.75},
            classification_metrics=pd.DataFrame([{
                "class_name": "Poisson", "support": 4,
                "precision": 0.8, "recall": 0.7, "f1_score": 0.74,
            }]),
            confusion_matrix=pd.DataFrame([[3, 1], [0, 0]],
                index=["Poisson", "Corail"], columns=["Poisson", "Corail"]),
            df_evaluation=pd.DataFrame([
                {"y_true": "Poisson", "y_pred": "Poisson"},
                {"y_true": "Poisson", "y_pred": "Corail"},
            ]),
        )

    def test_records_full_evaluation_and_reloads_atomically(self):
        record = self.store.record_evaluation(
            "Baseline A", self._analysis(),
            {"dataset": {"id": "dataset-1", "name": "Dataset 1"},
             "model": {"name": "YOLO A"}, "configuration": {"confidence": 0.25}},
        )
        reloaded = self.store.get_experiment(record["experiment_id"])
        self.assertEqual(reloaded["metrics"]["n_samples"], 4)
        self.assertEqual(reloaded["model"]["name"], "YOLO A")
        self.assertEqual(reloaded["per_class_metrics"][0]["class_name"], "Poisson")
        self.assertEqual(reloaded["confusion_matrix"]["values"][0], [3, 1])
        self.assertEqual(reloaded["classification_errors"][0]["count"], 1)

    def test_compare_marks_same_dataset_and_returns_metric_deltas(self):
        context = {
            "dataset": {"id": "same-dataset", "name": "Dataset"},
            "configuration": {"confidence": 0.25, "frame_interval": 1},
        }
        first = self.store.record_evaluation("A", self._analysis(), context)
        second_analysis = self._analysis()
        second_analysis.evaluation_summary = {**second_analysis.evaluation_summary,
            "accuracy": 0.9, "macro_f1_score": 0.88}
        second = self.store.record_evaluation("B", second_analysis, context)
        comparison = self.store.compare(first["experiment_id"], second["experiment_id"])
        self.assertTrue(comparison["same_dataset"])
        self.assertTrue(comparison["same_configuration"])
        self.assertAlmostEqual(comparison["deltas"]["accuracy"]["delta"], 0.15)

    def test_different_datasets_are_flagged(self):
        first = self.store.record_evaluation("A", self._analysis(), {"dataset": {"id": "a"}})
        second = self.store.record_evaluation("B", self._analysis(), {"dataset": {"id": "b"}})
        comparison = self.store.compare(first["experiment_id"], second["experiment_id"])
        self.assertFalse(comparison["same_dataset"])
        self.assertIsNotNone(comparison["warning"])

    def test_missing_dataset_identity_is_not_marked_comparable(self):
        first = self.store.record_evaluation("A", self._analysis(), {})
        second = self.store.record_evaluation("B", self._analysis(), {})
        comparison = self.store.compare(first["experiment_id"], second["experiment_id"])
        self.assertFalse(comparison["same_dataset"])
        self.assertIn("identité", comparison["warning"].lower())

    def test_configuration_mismatch_is_reported(self):
        first = self.store.record_evaluation(
            "A", self._analysis(),
            {"dataset": {"id": "dataset-sha256"}, "configuration": {"confidence": 0.25}},
        )
        second = self.store.record_evaluation(
            "B", self._analysis(),
            {"dataset": {"id": "dataset-sha256"}, "configuration": {"confidence": 0.5}},
        )
        comparison = self.store.compare(first["experiment_id"], second["experiment_id"])
        self.assertTrue(comparison["same_dataset"])
        self.assertFalse(comparison["same_configuration"])
        self.assertEqual(
            comparison["configuration_differences"]["confidence"],
            {"first": 0.25, "second": 0.5},
        )
        self.assertIn("configurations", comparison["warning"].lower())

    def test_environment_mismatch_is_reported(self):
        first = self.store.record_evaluation(
            "A", self._analysis(),
            {"dataset": {"id": "dataset-sha256"}, "configuration": {"confidence": 0.25}},
        )
        second = self.store.record_evaluation(
            "B", self._analysis(),
            {"dataset": {"id": "dataset-sha256"}, "configuration": {"confidence": 0.25}},
        )
        records = self.store._load()
        records[0]["environment"] = {"python": "3.12"}
        records[1]["environment"] = {"python": "3.13"}
        self.store._save(records)
        comparison = self.store.compare(first["experiment_id"], second["experiment_id"])
        self.assertFalse(comparison["same_environment"])
        self.assertIn("python", comparison["environment_differences"])
        self.assertIn("environnements", comparison["warning"].lower())

    def test_different_models_can_be_compared_without_a_protocol_warning(self):
        context_a = {
            "dataset": {"id": "dataset-sha256"},
            "configuration": {"confidence": 0.25},
            "model": {"name": "Model A"},
        }
        context_b = {
            "dataset": {"id": "dataset-sha256"},
            "configuration": {"confidence": 0.25},
            "model": {"name": "Model B"},
        }
        first = self.store.record_evaluation("A", self._analysis(), context_a)
        second = self.store.record_evaluation("B", self._analysis(), context_b)
        comparison = self.store.compare(first["experiment_id"], second["experiment_id"])
        self.assertFalse(comparison["same_model"])
        self.assertTrue(comparison["same_dataset"])
        self.assertTrue(comparison["same_configuration"])
        self.assertIsNone(comparison["warning"])

    def test_empty_human_evaluation_cannot_be_saved_as_benchmark(self):
        analysis = SimpleNamespace(evaluation_summary={"n_samples": 0})
        with self.assertRaisesRegex(ValueError, "Aucune évaluation humaine"):
            self.store.record_evaluation("Sans données", analysis)


if __name__ == "__main__":
    unittest.main()
