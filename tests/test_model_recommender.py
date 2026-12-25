"""Tests for hardware-aware YOLO model recommendations."""

import unittest

from fishid.core.model_recommender import recommend_yolo_models


class TestModelRecommender(unittest.TestCase):

    def test_refuses_to_recommend_without_hardware_consent(self):
        result = recommend_yolo_models({"authorized": False})
        self.assertFalse(result["authorized"])
        self.assertEqual(result["models"], [])

    def test_gpu_recommendations_respect_vram_and_onnx_provider(self):
        hardware = {
            "authorized": True,
            "cpu": {"physical_cores": 8},
            "memory": {"total_gb": 32, "available_gb": 20},
            "gpu": {
                "cuda_available": True,
                "devices": [{"total_vram_gb": 16}],
            },
            "onnx_runtime": {
                "available_providers": ["CPUExecutionProvider", "CUDAExecutionProvider"]
            },
        }

        result = recommend_yolo_models(hardware)
        statuses = {model["id"]: model["status"] for model in result["models"]}

        self.assertEqual(statuses["yolo26n"], "recommended")
        self.assertEqual(statuses["yolo26s"], "recommended")
        self.assertEqual(statuses["yolo26m"], "recommended")
        self.assertEqual(statuses["yolo26l"], "recommended")
        self.assertEqual(statuses["yolo26x"], "not_recommended")
        self.assertFalse(result["models"][0]["runtime_compatible"])

    def test_gpu_without_onnx_gpu_provider_is_not_marked_recommended(self):
        hardware = {
            "authorized": True,
            "memory": {"total_gb": 32, "available_gb": 24},
            "gpu": {
                "cuda_available": True,
                "devices": [{"total_vram_gb": 24}],
            },
            "onnx_runtime": {"available_providers": ["CPUExecutionProvider"]},
        }

        result = recommend_yolo_models(hardware)
        self.assertTrue(
            all(model["status"] == "possible" for model in result["models"])
        )

    def test_detected_nvidia_gpu_can_be_recommended_without_torch_cuda(self):
        hardware = {
            "authorized": True,
            "cpu": {"physical_cores": 8},
            "memory": {"total_gb": 32, "available_gb": 20},
            "gpu": {
                "cuda_available": False,
                "device_detected": True,
                "devices": [{
                    "total_vram_gb": 16,
                    "detection_source": "nvidia-smi",
                }],
            },
            "onnx_runtime": {
                "available_providers": ["CPUExecutionProvider", "CUDAExecutionProvider"]
            },
        }

        result = recommend_yolo_models(hardware)
        statuses = {model["id"]: model["status"] for model in result["models"]}
        self.assertEqual(statuses["yolo26n"], "recommended")
        self.assertEqual(statuses["yolo26l"], "recommended")
        self.assertEqual(statuses["yolo26x"], "not_recommended")

    def test_cpu_fallback_uses_ram_and_core_count(self):
        hardware = {
            "authorized": True,
            "cpu": {"physical_cores": 8},
            "memory": {"total_gb": 16, "available_gb": 10},
            "gpu": {"cuda_available": False, "devices": []},
            "onnx_runtime": {"available_providers": ["CPUExecutionProvider"]},
        }

        result = recommend_yolo_models(hardware)
        statuses = {model["id"]: model["status"] for model in result["models"]}

        self.assertEqual(statuses["yolo26n"], "possible")
        self.assertEqual(statuses["yolo26s"], "possible")
        self.assertEqual(statuses["yolo26m"], "possible")
        self.assertEqual(statuses["yolo26l"], "not_recommended")
        self.assertEqual(statuses["yolo26x"], "not_recommended")

    def test_accepts_full_diagnostics_wrapper(self):
        result = recommend_yolo_models({
            "hardware": {
                "authorized": True,
                "cpu": {"logical_cores": 4},
                "memory": {"total_gb": 8, "available_gb": 4},
                "gpu": {"cuda_available": False, "devices": []},
                "onnx_runtime": {"available_providers": ["CPUExecutionProvider"]},
            }
        })

        self.assertTrue(result["authorized"])
        self.assertEqual(len(result["models"]), 5)
        self.assertIn("hardware_summary", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
