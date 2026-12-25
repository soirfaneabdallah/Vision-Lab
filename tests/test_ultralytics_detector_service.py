"""Tests du téléchargement et de la préparation des détecteurs Ultralytics."""

import json
import tempfile
import threading
import unittest
from pathlib import Path

from fishid.core.model_downloader import DownloadCancelled
from fishid.services.ultralytics_detector_service import (
    UltralyticsDetectorError,
    UltralyticsDetectorService,
)


class _FakeDownloader:
    def __init__(self, models_dir, **_kwargs):
        self.models_dir = Path(models_dir)

    def download(
        self,
        artifact,
        cancel_event=None,
        progress_callback=None,
        expected_size=None,
        overwrite=True,
    ):
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("cancelled")
        target = self.models_dir / artifact.filename
        target.write_bytes(b"fake-weights")
        if progress_callback:
            progress_callback(len(b"fake-weights"), expected_size)
        return target


class _FakeYOLO:
    task = "detect"
    names = {0: "class_zero", 1: "class_one"}

    def __init__(self, checkpoint_path):
        self.checkpoint_path = checkpoint_path
        self.export_arguments = None

    def export(self, **kwargs):
        self.export_arguments = kwargs
        result = Path(self.checkpoint_path).with_suffix(".onnx")
        result.write_bytes(b"fake-onnx-graph")
        return str(result)


class _FakeSignal:
    def __init__(self):
        self._callbacks = []

    def connect(self, callback):
        self._callbacks.append(callback)

    def emit(self, value):
        for callback in self._callbacks:
            callback(value)


class _FakeOutput:
    shape = [1, 300, 6]


class _FakeSession:
    def get_outputs(self):
        return [_FakeOutput()]


class _FakeRuntimeDetector:
    def __init__(self, model_path):
        self.model_path = model_path
        self.session = None
        self.error_occurred = _FakeSignal()
        self.unloaded = False

    def load_model(self, use_gpu=False):
        if not Path(self.model_path).is_file():
            return False
        self.session = _FakeSession()
        return True

    def detect_objects(self, frame):
        return []

    def unload_model(self):
        self.unloaded = True
        self.session = None


class _TestService(UltralyticsDetectorService):
    def _fetch_latest_release(self):
        return {
            "tag_name": "v-test",
            "html_url": "https://github.com/ultralytics/assets/releases/tag/v-test",
            "published_at": "2026-01-01T00:00:00Z",
            "assets": [
                {
                    "name": "yolo26n.pt",
                    "size": len(b"fake-weights"),
                    "digest": "sha256:" + "a" * 64,
                    "browser_download_url": (
                        "https://github.com/ultralytics/assets/releases/download/"
                        "v-test/yolo26n.pt"
                    ),
                }
            ],
        }


class TestUltralyticsDetectorService(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.yolo = _FakeYOLO("unused")
        self.runtime_detectors = []

        def make_yolo(path):
            self.yolo = _FakeYOLO(path)
            return self.yolo

        def make_runtime(path):
            runtime = _FakeRuntimeDetector(path)
            self.runtime_detectors.append(runtime)
            return runtime

        self.service = _TestService(
            models_dir=self.root,
            downloader_factory=_FakeDownloader,
            yolo_factory=make_yolo,
            runtime_detector_factory=make_runtime,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_only_known_detection_checkpoints_are_accepted(self):
        self.assertTrue(
            self.service.is_supported_detection_checkpoint("yolo26n.pt")
        )
        self.assertTrue(
            self.service.is_supported_detection_checkpoint("yolov8x.pt")
        )
        self.assertFalse(
            self.service.is_supported_detection_checkpoint("yolo26n-seg.pt")
        )
        self.assertFalse(
            self.service.is_supported_detection_checkpoint("../yolo26n.pt")
        )
        self.assertFalse(
            self.service.is_supported_detection_checkpoint("random.pt")
        )

    def test_release_asset_requires_official_https_url_and_digest(self):
        release = self.service._fetch_latest_release()
        asset = self.service.asset_from_release(release, "yolo26n.pt")
        self.assertEqual(asset["release_tag"], "v-test")
        self.assertEqual(asset["sha256"], "a" * 64)
        self.assertEqual(asset["size_bytes"], len(b"fake-weights"))

        release["assets"][0]["browser_download_url"] = (
            "https://example.com/yolo26n.pt"
        )
        with self.assertRaises(UltralyticsDetectorError):
            self.service.asset_from_release(release, "yolo26n.pt")

    def test_release_asset_requires_sha256_digest(self):
        release = self.service._fetch_latest_release()
        release["assets"][0]["digest"] = None
        with self.assertRaises(UltralyticsDetectorError):
            self.service.asset_from_release(release, "yolo26n.pt")

    def test_download_export_runtime_validation_and_atomic_install(self):
        progress = []
        result = self.service.prepare_detector(
            "yolo26n.pt",
            progress_callback=progress.append,
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["checkpoint"], "yolo26n.pt")
        self.assertEqual(result["release_tag"], "v-test")
        self.assertTrue(Path(result["onnx_path"]).is_file())
        self.assertTrue(Path(result["manifest_path"]).is_file())
        self.assertTrue((Path(result["onnx_path"]).parent / "yolo26n.pt").is_file())
        self.assertTrue((Path(result["onnx_path"]).parent / "yolo26n.names").is_file())

        names = (
            Path(result["onnx_path"]).parent / "yolo26n.names"
        ).read_text(encoding="utf-8").splitlines()
        self.assertEqual(names, ["class_zero", "class_one"])

        manifest = json.loads(
            Path(result["manifest_path"]).read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["task"], "detect")
        self.assertEqual(manifest["detector_kind"], "generic_pretrained")
        self.assertTrue(manifest["runtime_validation"]["success"])
        self.assertEqual(manifest["export"]["nms"], True)
        self.assertEqual(manifest["names"], names)
        self.assertEqual(self.yolo.export_arguments["format"], "onnx")
        self.assertEqual(self.yolo.export_arguments["device"], "cpu")
        self.assertEqual(self.yolo.export_arguments["nms"], True)
        self.assertEqual(self.runtime_detectors[-1].unloaded, True)
        self.assertEqual(progress[-1]["stage"], "complete")
        self.assertTrue(result["relative_onnx_path"].startswith("ultralytics/"))

    def test_cancelled_download_does_not_publish_a_model(self):
        cancel = threading.Event()
        cancel.set()

        with self.assertRaises(DownloadCancelled):
            self.service.prepare_detector(
                "yolo26n.pt",
                cancel_event=cancel,
            )

        self.assertFalse((self.root / "ultralytics" / "yolo26n").exists())

    def test_wrong_task_is_rejected_before_export(self):
        self.yolo.task = "classify"
        service = _TestService(
            models_dir=self.root / "other",
            downloader_factory=_FakeDownloader,
            yolo_factory=lambda path: type(
                "FakeClassificationModel",
                (),
                {"task": "classify", "names": {0: "x"}},
            )(),
            runtime_detector_factory=_FakeRuntimeDetector,
        )

        with self.assertRaises(UltralyticsDetectorError):
            service.prepare_detector("yolo26n.pt")

    def test_exported_graph_with_incompatible_output_is_rejected(self):
        class WrongOutput:
            shape = [1, 84, 8400]

        class WrongSession:
            def get_outputs(self):
                return [WrongOutput()]

        class WrongRuntime(_FakeRuntimeDetector):
            def load_model(self, use_gpu=False):
                self.session = WrongSession()
                return True

        service = _TestService(
            models_dir=self.root / "wrong",
            downloader_factory=_FakeDownloader,
            yolo_factory=lambda path: _FakeYOLO(path),
            runtime_detector_factory=WrongRuntime,
        )

        with self.assertRaises(UltralyticsDetectorError):
            service.prepare_detector("yolo26n.pt")

        self.assertFalse(
            (self.root / "wrong" / "ultralytics" / "yolo26n").exists()
        )


if __name__ == "__main__":
    unittest.main()
