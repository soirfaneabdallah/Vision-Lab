"""Tests des diagnostics GPU et du parseur nvidia-smi."""
import unittest

from fishid.core.diagnostics import _parse_nvidia_smi_output


class NvidiaSmiParserTests(unittest.TestCase):
    def test_parses_vram_and_gpu_utilization(self):
        devices = _parse_nvidia_smi_output("0, NVIDIA RTX, 16384, 4096, 12288, 42")
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["index"], 0)
        self.assertEqual(devices[0]["total_vram_gb"], 16.0)
        self.assertEqual(devices[0]["used_vram_gb"], 4.0)
        self.assertEqual(devices[0]["free_vram_gb"], 12.0)
        self.assertEqual(devices[0]["utilization_percent"], 42.0)

    def test_ignores_unavailable_or_malformed_rows(self):
        output = "0, NVIDIA RTX, N/A, N/A, N/A, N/A\nmalformed"
        self.assertEqual(_parse_nvidia_smi_output(output), [])


if __name__ == "__main__":
    unittest.main()
