import os
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
import urllib.request

import cv2
import numpy as np

from fishid.core.remote_camera import RemoteCameraServer
from fishid.controllers.camera_handler import CameraHandler


class RemoteCameraTest(unittest.TestCase):
    def test_cloudflare_extracts_quick_tunnel_url(self):
        from fishid.core.cloudflare_tunnel import _URL_PATTERN
        match = _URL_PATTERN.search("Your quick Tunnel has been created! https://quiet-river.trycloudflare.com")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(0), "https://quiet-river.trycloudflare.com")

    def test_cloudflare_starts_silently_and_returns_public_url(self):
        from fishid.core.cloudflare_tunnel import CloudflareTunnel
        import io
        fake_process = Mock()
        fake_process.stdout = io.StringIO("INF Starting tunnel\nhttps://vision-lab-test.trycloudflare.com\n")
        fake_process.poll.return_value = None
        fake_process.terminate = Mock()
        fake_process.wait = Mock()
        with patch("fishid.core.cloudflare_tunnel.subprocess.Popen", return_value=fake_process) as popen:
            with patch.object(CloudflareTunnel, "resolve_executable", return_value="C:/tools/cloudflared.exe"):
                tunnel = CloudflareTunnel(startup_timeout=2)
                url = tunnel.start("http://127.0.0.1:5001")
                self.assertEqual(url, "https://vision-lab-test.trycloudflare.com")
                args, kwargs = popen.call_args
                self.assertEqual(args[0], ["C:/tools/cloudflared.exe", "--no-autoupdate", "tunnel", "--url", "http://127.0.0.1:5001"])
                self.assertIn("creationflags", kwargs)
                tunnel.stop()
                fake_process.terminate.assert_called_once()

    def test_windows_launch_options_hide_console(self):
        from fishid.core.cloudflare_tunnel import CloudflareTunnel

        if os.name != "nt":
            self.skipTest("Le masquage de console est spécifique à Windows.")

        options = CloudflareTunnel._popen_options()
        self.assertEqual(
            options["creationflags"],
            subprocess.CREATE_NO_WINDOW,
        )
        startup_info = options["startupinfo"]
        self.assertTrue(
            startup_info.dwFlags & subprocess.STARTF_USESHOWWINDOW
        )
        self.assertEqual(startup_info.wShowWindow, subprocess.SW_HIDE)

    def test_cloudflare_missing_binary_reports_actionable_error(self):
        from fishid.core.cloudflare_tunnel import CloudflareTunnel
        tunnel = CloudflareTunnel(executable="missing-cloudflared.exe")
        with self.assertRaises(FileNotFoundError):
            tunnel.start("http://127.0.0.1:5001")

    def test_cloudflare_automatically_prepares_missing_binary(self):
        from fishid.core.cloudflare_tunnel import CloudflareTunnel

        with patch(
            "fishid.core.cloudflare_tunnel.Path.is_file",
            return_value=False,
        ), patch(
            "fishid.core.cloudflare_tunnel.shutil.which",
            return_value=None,
        ), patch.object(
            CloudflareTunnel,
            "_download_cloudflared",
            return_value="C:/Users/test/AppData/Local/Vision Lab/tools/cloudflared.exe",
        ) as download:
            executable = CloudflareTunnel.resolve_executable()

        self.assertTrue(executable.endswith("cloudflared.exe"))
        download.assert_called_once_with()

    def test_cloudflare_download_checks_hash_before_installing(self):
        import hashlib
        import io
        from fishid.core import cloudflare_tunnel

        if os.name != "nt":
            self.skipTest("Le téléchargement automatique est spécifique à Windows.")

        payload = b"MZVisionLabTestBinary"
        expected_hash = hashlib.sha256(payload).hexdigest()

        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"LOCALAPPDATA": directory}), patch(
                "fishid.core.cloudflare_tunnel._CLOUDFLARED_SHA256",
                expected_hash,
            ), patch(
                "fishid.core.cloudflare_tunnel.urllib.request.urlopen",
                return_value=io.BytesIO(payload),
            ):
                executable = cloudflare_tunnel.CloudflareTunnel._download_cloudflared()

            with open(executable, "rb") as downloaded:
                self.assertEqual(downloaded.read(), payload)

    def test_https_frame_upload(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
        server = RemoteCameraServer(host="127.0.0.1", port=5761, https_port=5762)
        server.start()
        time.sleep(2)
        try:
            jpeg = cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))[1].tobytes()
            context = ssl._create_unverified_context()
            for url in ("https://127.0.0.1:5762", "http://127.0.0.1:5761"):
                reply = urllib.request.urlopen(url + "/frame", data=jpeg, context=context, timeout=5)
                self.assertEqual(reply.status, 204)
            self.assertEqual(server.get_frame().shape, (48, 64, 3))

            stop_request = urllib.request.Request(
                "http://127.0.0.1:5761/stop",
                data=b"",
                method="POST",
            )
            with urllib.request.urlopen(stop_request, timeout=5) as reply:
                self.assertEqual(reply.status, 200)

            self.assertTrue(server.consume_stop_request())
            self.assertFalse(server.consume_stop_request())
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
