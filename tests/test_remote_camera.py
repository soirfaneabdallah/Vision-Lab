import os
import ssl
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
    def test_ngrok_console_is_forced_hidden_on_windows(self):
        from pyngrok import process as pyngrok_process

        with patch("fishid.controllers.camera_handler.os.name", "nt"):
            CameraHandler._hide_ngrok_console()

        self.assertFalse(pyngrok_process._has_console())

    def test_public_tunnel_uses_pyngrok_native_subprocess(self):
        handler = CameraHandler.__new__(CameraHandler)
        handler.remote_server = SimpleNamespace(port=5761)
        handler._ngrok_started = False
        handler._ngrok_public_url = ""

        tunnel = SimpleNamespace(public_url="http://visionlab-test.ngrok-free.app")
        connect = Mock(return_value=tunnel)
        fake_ngrok = SimpleNamespace(connect=connect)
        config = SimpleNamespace(log_level="INFO")
        fake_conf = SimpleNamespace(get_default=Mock(return_value=config))

        fake_pyngrok = ModuleType("pyngrok")
        fake_pyngrok.ngrok = fake_ngrok
        fake_pyngrok.conf = fake_conf
        fake_process = ModuleType("pyngrok.process")
        original_subprocess = object()
        fake_process.subprocess = original_subprocess

        with (
            patch.dict(sys.modules, {
                "pyngrok": fake_pyngrok,
                "pyngrok.process": fake_process,
            }),
            patch.object(CameraHandler, "_check_internet", return_value=True),
            patch.object(CameraHandler, "_hide_ngrok_console") as hide_console,
        ):
            public_url = handler._create_public_url()

        self.assertEqual(public_url, "https://visionlab-test.ngrok-free.app")
        connect.assert_called_once_with(addr="127.0.0.1:5761", proto="http")
        hide_console.assert_called_once_with()
        self.assertIs(fake_process.subprocess, original_subprocess)
        self.assertTrue(handler._ngrok_started)
        self.assertEqual(handler._ngrok_public_url, tunnel.public_url)
        self.assertEqual(handler._public_tunnel_error, "")

    def test_public_tunnel_failure_is_preserved_for_diagnostics(self):
        handler = CameraHandler.__new__(CameraHandler)
        handler.remote_server = SimpleNamespace(port=5761)
        handler._ngrok_started = False
        handler._ngrok_public_url = ""

        fake_ngrok = SimpleNamespace(
            connect=Mock(side_effect=RuntimeError("ngrok authentication failed"))
        )
        fake_pyngrok = ModuleType("pyngrok")
        fake_pyngrok.ngrok = fake_ngrok
        fake_pyngrok.conf = SimpleNamespace(
            get_default=Mock(return_value=SimpleNamespace(log_level="INFO"))
        )
        fake_process = ModuleType("pyngrok.process")

        with (
            patch.dict(sys.modules, {
                "pyngrok": fake_pyngrok,
                "pyngrok.process": fake_process,
            }),
            patch.object(CameraHandler, "_check_internet", return_value=True),
            patch.object(CameraHandler, "_hide_ngrok_console"),
        ):
            public_url = handler._create_public_url()

        self.assertEqual(public_url, "")
        self.assertIn("authentication failed", handler._public_tunnel_error)
        self.assertFalse(handler._ngrok_started)

    def test_remote_camera_browser_requests_include_ngrok_bypass_header(self):
        import asyncio

        server = RemoteCameraServer(host="127.0.0.1", port=0, https_port=0)
        response = asyncio.run(server.handle_index(None))
        html = response.text

        self.assertIn('"ngrok-skip-browser-warning": "1"', html)
        self.assertIn('fetch("/frame"', html)
        self.assertIn('fetch("/stop"', html)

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
