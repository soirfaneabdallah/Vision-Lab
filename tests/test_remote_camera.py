import os
import ssl
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import urllib.request

import cv2
import numpy as np

from fishid.core.remote_camera import RemoteCameraServer
from fishid.controllers.camera_handler import CameraHandler


class RemoteCameraTest(unittest.TestCase):
    def _handler(self):
        handler = object.__new__(CameraHandler)
        handler.remote_server = SimpleNamespace(port=5001)
        handler._tunnel_error = ""
        handler._tunnel_process = None
        handler._tunnel_log_path = ""
        return handler

    def test_cloudflare_quick_tunnel_returns_https_url_without_account(self):
        handler = self._handler()
        fake_process = Mock()
        fake_process.poll.return_value = None

        def fake_popen(command, **kwargs):
            self.assertIn("tunnel", command)
            self.assertIn("--no-autoupdate", command)
            self.assertIn("http://127.0.0.1:5001", command)
            kwargs["stdout"].write(
                "INF | Your quick Tunnel has been created! "
                "https://calm-fish.trycloudflare.com\\n"
            )
            kwargs["stdout"].flush()
            return fake_process

        with patch.object(CameraHandler, "_check_internet", return_value=True), \\
             patch.object(CameraHandler, "_cloudflared_path", return_value="C:/VisionLab/cloudflared.exe"), \\
             patch("fishid.controllers.camera_handler.subprocess.Popen", side_effect=fake_popen):
            url = handler._create_public_url()

        self.assertEqual(url, "https://calm-fish.trycloudflare.com")
        self.assertIs(handler._tunnel_process, fake_process)
        handler._stop_tunnel()
        fake_process.terminate.assert_called_once()

    def test_cloudflare_tunnel_requires_internet(self):
        handler = self._handler()
        with patch.object(CameraHandler, "_check_internet", return_value=False):
            url = handler._create_public_url()
        self.assertEqual(url, "")
        self.assertIn("Aucune connexion Internet", handler._tunnel_error)
        self.assertIsNone(handler._tunnel_process)

    def test_cloudflare_tunnel_reports_missing_bundled_binary(self):
        handler = self._handler()
        with patch.object(CameraHandler, "_check_internet", return_value=True), \\
             patch.object(CameraHandler, "_cloudflared_path", side_effect=FileNotFoundError("cloudflared absent")):
            url = handler._create_public_url()
        self.assertEqual(url, "")
        self.assertIn("cloudflared absent", handler._tunnel_error)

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
