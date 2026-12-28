"""Tests du classifieur direct déchets et de son contrat JSON."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from fishid.core.classifier_direct import DirectClassifier


class _Node:
    def __init__(self, name, shape):
        self.name = name
        self.shape = shape


class _FakeSession:
    output_values = np.asarray([[0.1, 0.2, 0.3, 0.15, 0.25]], dtype=np.float32)

    def __init__(self, *_args, **_kwargs):
        self.input = _Node("input_image", [1, 224, 224, 3])
        self.output = _Node("dense_3", [1, 5])
        self.last_feed = None

    def get_inputs(self):
        return [self.input]

    def get_outputs(self):
        return [self.output]

    def run(self, _names, feed):
        self.last_feed = feed
        return [self.output_values.copy()]


class TestDirectClassifier(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.model_path = self.root / "classifier_waste_direct.onnx"
        self.model_path.write_bytes(b"fake-onnx")
        self.config_path = self.root / "classifier_waste_direct.json"
        self.config = {
            "task": "image_classification",
            "input": {
                "name": "input_image",
                "shape": [1, 224, 224, 3],
                "layout": "NHWC",
                "color_space": "RGB",
                "dtype": "float32",
                "normalization": {"type": "unknown", "range": "unknown"},
            },
            "output": {
                "name": "dense_3",
                "shape": [1, 5],
                "classes": 5,
                "activation": "unknown",
            },
            "classes": ["Canette", "Organique", "Plastique", "Textile", "Verre"],
        }
        self.write_config()
        self.session_patch = patch(
            "fishid.core.classifier_direct.ort.InferenceSession",
            _FakeSession,
        )
        self.session_patch.start()
        _FakeSession.output_values = np.asarray(
            [[0.1, 0.2, 0.3, 0.15, 0.25]], dtype=np.float32
        )

    def tearDown(self):
        self.session_patch.stop()
        self.temp.cleanup()

    def write_config(self):
        self.config_path.write_text(
            json.dumps(self.config), encoding="utf-8"
        )

    def make_classifier(self):
        return DirectClassifier(str(self.model_path))

    def test_loads_classes_and_layout_from_json(self):
        classifier = self.make_classifier()
        self.assertTrue(classifier.load_model())
        self.assertEqual(classifier.class_names, self.config["classes"])
        self.assertEqual(classifier.input_format, "NHWC")
        self.assertEqual(classifier.input_type, "image")
        self.assertEqual(classifier.output_name, "dense_3")

    def test_gpu_session_failure_retries_with_cpu_provider(self):
        classifier = self.make_classifier()
        with patch(
            "fishid.core.classifier_direct.ort.InferenceSession",
            side_effect=[RuntimeError("CUDA provider unavailable"), _FakeSession()],
        ) as session_factory:
            self.assertTrue(classifier.load_model(use_gpu=True))

        self.assertEqual(session_factory.call_count, 2)
        self.assertEqual(
            session_factory.call_args_list[0].kwargs["providers"],
            ["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.assertEqual(
            session_factory.call_args_list[1].kwargs["providers"],
            ["CPUExecutionProvider"],
        )
        self.assertIsNotNone(classifier.session)

    def test_unknown_normalization_preserves_legacy_0_255_scale(self):
        classifier = self.make_classifier()
        self.assertTrue(classifier.load_model())
        image = np.zeros((32, 32, 3), dtype=np.uint8)
        image[:, :, 0] = 10  # B
        image[:, :, 1] = 20  # G
        image[:, :, 2] = 30  # R

        batch = classifier._preprocess_image(image)

        self.assertEqual(batch.shape, (1, 224, 224, 3))
        self.assertEqual(batch.dtype, np.float32)
        self.assertEqual(batch[0, 0, 0].tolist(), [30.0, 20.0, 10.0])

    def test_declared_rescale_is_applied(self):
        self.config["input"]["normalization"] = {
            "type": "divide_by_255",
            "range": "0_1",
        }
        self.write_config()
        classifier = self.make_classifier()
        self.assertTrue(classifier.load_model())
        image = np.full((8, 8, 3), 255, dtype=np.uint8)

        batch = classifier._preprocess_image(image)

        self.assertTrue(np.allclose(batch, 1.0))

    def test_probability_output_is_not_softmaxed_again(self):
        classifier = self.make_classifier()
        self.assertTrue(classifier.load_model())
        result = classifier.classify_image(
            np.zeros((32, 32, 3), dtype=np.uint8)
        )

        self.assertEqual(result["class_name"], "Plastique")
        self.assertAlmostEqual(result["confidence"], 0.3, places=6)
        self.assertAlmostEqual(sum(result["all_probs"]), 1.0, places=6)

    def test_unknown_activation_converts_logits_with_softmax(self):
        classifier = self.make_classifier()
        self.assertTrue(classifier.load_model())
        _FakeSession.output_values = np.asarray(
            [[0.0, 0.0, 8.0, 0.0, 0.0]], dtype=np.float32
        )
        result = classifier.classify_image(
            np.zeros((32, 32, 3), dtype=np.uint8)
        )

        self.assertEqual(result["class_name"], "Plastique")
        self.assertGreater(result["confidence"], 0.99)

    def test_rejects_class_count_mismatch(self):
        self.config["classes"] = ["Canette", "Organique"]
        self.write_config()
        classifier = self.make_classifier()

        self.assertFalse(classifier.load_model())
        self.assertIsNone(classifier.session)

    def test_rejects_unsupported_normalization_instead_of_guessing(self):
        classifier = self.make_classifier()
        self.assertTrue(classifier.load_model())
        classifier.normalization = {"type": "invented_normalization"}

        with self.assertRaises(ValueError):
            classifier._preprocess_image(
                np.zeros((16, 16, 3), dtype=np.uint8)
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
