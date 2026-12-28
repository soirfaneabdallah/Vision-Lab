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
    def test_ngrok_creates_public_https_url_using_stable_flow(self):
        from fishid.controllers.camera_handler import CameraHandler

        handler = object.__new__(CameraHandler)
        handler.remote_server = SimpleNamespace(port=5001)
        handler._ngrok_error = ""
        handler._ngrok_started = False
        handler._ngrok_public_url = ""

        fake_ngrok = SimpleNamespace(
            connect=Mock(return_value=SimpleNamespace(
                public_url="http://vision-lab.ngrok-free.app"
            ))
        )
        fake_conf = SimpleNamespace(
            get_default=Mock(return_value=SimpleNamespace(log_level=None))
        )
        fake_package = ModuleType("pyngrok")
        fake_package.ngrok = fake_ngrok
        fake_package.conf = fake_conf

        with patch.dict(sys.modules, {"pyngrok": fake_package}), patch.object(
            CameraHandler, "_check_internet", return_value=True
        ):
            url = handler._create_public_url()

        self.assertEqual(url, "https://vision-lab.ngrok-free.app")
        fake_ngrok.connect.assert_called_once_with(
            addr="127.0.0.1:5001",
            proto="http",
        )
        self.assertTrue(handler._ngrok_started)
        self.assertEqual(handler._ngrok_public_url, "http://vision-lab.ngrok-free.app")

    def test_ngrok_requires_internet_and_does_not_fall_back_to_local_wifi(self):
        from fishid.controllers.camera_handler import CameraHandler

        handler = object.__new__(CameraHandler)
        handler.remote_server = SimpleNamespace(port=5001)
        handler._ngrok_error = ""
        handler._ngrok_started = False
        handler._ngrok_public_url = ""

        with patch.object(CameraHandler, "_check_internet", return_value=False):
            url = handler._create_public_url()

        self.assertEqual(url, "")
        self.assertIn("Aucune connexion Internet", handler._ngrok_error)
        self.assertFalse(handler._ngrok_started)

    def test_ngrok_tunnel_is_disconnected_when_camera_stops(self):
        from fishid.controllers.camera_handler import CameraHandler

        handler = object.__new__(CameraHandler)
        handler._remote_stop_timer = Mock()
        handler.remote_server_active = False
        handler._ngrok_started = True
        handler._ngrok_public_url = "http://vision-lab.ngrok-free.app"
        handler.video_reader = Mock()
        handler.remote_server = Mock()
        handler.app_status = Mock()

        fake_ngrok = SimpleNamespace(disconnect=Mock())
        fake_package = ModuleType("pyngrok")
        fake_package.ngrok = fake_ngrok

        with patch.dict(sys.modules, {"pyngrok": fake_package}):
            handler.stop_remote_camera()

        fake_ngrok.disconnect.assert_called_once_with(
            "http://vision-lab.ngrok-free.app"
        )
        self.assertFalse(handler._ngrok_started)
        self.assertEqual(handler._ngrok_public_url, "")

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
