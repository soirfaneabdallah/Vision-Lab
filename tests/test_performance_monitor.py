"""Tests du monitoring matériel et du fallback NVIDIA."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from fishid.ui.performance_monitor import (
    PerformanceMonitor,
    _parse_nvidia_smi_metrics,
)


_APP = QApplication.instance() or QApplication([])


class PerformanceMonitorTests(unittest.TestCase):
    def test_parser_reads_gpu_utilization_and_vram(self):
        metrics = _parse_nvidia_smi_metrics("62, 8192, 16384")
        self.assertEqual(metrics["utilization_percent"], 62.0)
        self.assertEqual(metrics["used_vram_gb"], 8.0)
        self.assertEqual(metrics["total_vram_gb"], 16.0)

    def test_parser_rejects_invalid_rows(self):
        self.assertIsNone(_parse_nvidia_smi_metrics("N/A, N/A, N/A"))
        self.assertIsNone(_parse_nvidia_smi_metrics("101, 10, 16"))
        self.assertIsNone(_parse_nvidia_smi_metrics("20, 20, 16"))

    def test_nvidia_smi_fallback_works_without_cuda_pytorch(self):
        monitor = PerformanceMonitor(interval_ms=1000)
        self.addCleanup(monitor.deleteLater)
        monitor._enabled = True
        monitor._psutil = None
        monitor._torch = None
        monitor._nvidia_smi_path = "nvidia-smi"
        completed = SimpleNamespace(
            returncode=0, stdout="62, 8192, 16384", stderr=""
        )
        with patch("fishid.ui.performance_monitor.subprocess.run", return_value=completed):
            monitor.update_metrics()
        self.assertIn("GPU 62 %", monitor.text())
        self.assertIn("VRAM 8.0/16.0 Go", monitor.text())


if __name__ == "__main__":
    unittest.main()
