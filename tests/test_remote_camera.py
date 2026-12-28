import os
import ssl
import tempfile
import time
import unittest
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

    def test_ngrok_subprocess_proxy_forces_hidden_windows_creation(self):
        from types import SimpleNamespace
        from fishid.controllers.camera_handler import _HiddenSubprocessProxy

        startup_info = SimpleNamespace(dwFlags=0, wShowWindow=0)
        popen = Mock(return_value="process")
        subprocess_module = SimpleNamespace(
            CREATE_NO_WINDOW=0x08000000,
            STARTF_USESHOWWINDOW=1,
            SW_HIDE=0,
            STARTUPINFO=Mock(return_value=startup_info),
            Popen=popen,
        )
        proxy = _HiddenSubprocessProxy(subprocess_module)

        with patch("fishid.controllers.camera_handler.os.name", "nt"):
            result = proxy.Popen(["ngrok", "http", "5001"], creationflags=0)

        self.assertEqual(result, "process")
        kwargs = popen.call_args.kwargs
        self.assertEqual(kwargs["creationflags"], 0x08000000)
        self.assertEqual(kwargs["startupinfo"].dwFlags, 1)
        self.assertEqual(kwargs["startupinfo"].wShowWindow, 0)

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
