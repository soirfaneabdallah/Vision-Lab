"""Tests for published model release validation and installation."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fishid.services.model_release_service import (
    ModelReleaseError,
    _validate_manifest_model,
    download_model_version,
)


class _Response:
    def __init__(self, data):
        self.data = data
        self.sent = False

    def geturl(self):
        return "https://github.com/owner/repo/releases/download/v2/model.onnx"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _size=-1):
        if self.sent:
            return b""
        self.sent = True
        return self.data


class PublishedModelReleaseTests(unittest.TestCase):
    def test_manifest_resolves_only_assets_in_the_release(self):
        data = b"onnx-data"
        model = {
            "pipeline": "waste",
            "version": "2.1.0",
            "components": {"waste_direct": "waste.onnx"},
            "files": [{
                "filename": "waste.onnx",
                "asset_name": "waste-v2.onnx",
                "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data),
            }],
        }
        release = {
            "tag_name": "waste-v2.1.0",
            "assets": [{
                "name": "waste-v2.onnx",
                "size": len(data),
                "browser_download_url": "https://github.com/owner/repo/releases/download/v2/waste-v2.onnx",
            }],
        }
        result = _validate_manifest_model(model, release)
        self.assertEqual(result["pipeline"], "waste")
        self.assertEqual(result["files"][0]["url"], release["assets"][0]["browser_download_url"])

    def test_manifest_rejects_asset_not_attached_to_release(self):
        model = {
            "pipeline": "waste",
            "version": "2.1.0",
            "components": {"waste_direct": "waste.onnx"},
            "files": [{
                "filename": "waste.onnx",
                "asset_name": "missing.onnx",
                "sha256": "a" * 64,
                "size_bytes": 10,
            }],
        }
        with self.assertRaises(ModelReleaseError):
            _validate_manifest_model(model, {"tag_name": "v2", "assets": []})

    def test_download_verifies_hash_and_installs_complete_version(self):
        data = b"verified-model"
        model = {
            "pipeline": "waste",
            "version": "2.0.0",
            "name": "Waste 2",
            "components": {"waste_direct": "waste.onnx"},
            "files": [{
                "filename": "waste.onnx",
                "url": "https://github.com/owner/repo/releases/download/v2/waste.onnx",
                "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data),
            }],
        }
        with tempfile.TemporaryDirectory() as tmp, patch(
            "urllib.request.urlopen", return_value=_Response(data)
        ):
            result = download_model_version(model, tmp)
            installed = Path(result["directory"])
            self.assertTrue((installed / "waste.onnx").is_file())
            self.assertTrue((installed / "visionlab_model.json").is_file())

    def test_fish_release_requires_labels_from_the_same_version(self):
        model = {
            "pipeline": "fish",
            "version": "3.0.0",
            "components": {
                "dinov2": "backbone.onnx",
                "fish": "classifier.onnx",
            },
            "files": [],
        }
        with self.assertRaises(ModelReleaseError):
            _validate_manifest_model(model, {"tag_name": "v3", "assets": []})

    def test_download_rejects_untrusted_redirect_target(self):
        data = b"verified-model"

        class _RedirectedResponse(_Response):
            def geturl(self):
                return "https://attacker.example/collect"

        model = {
            "pipeline": "waste",
            "version": "3.0.0",
            "components": {"waste_direct": "waste.onnx"},
            "files": [{
                "filename": "waste.onnx",
                "url": "https://github.com/owner/repo/releases/download/v3/waste.onnx",
                "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data),
            }],
        }
        with tempfile.TemporaryDirectory() as tmp, patch(
            "urllib.request.urlopen", return_value=_RedirectedResponse(data)
        ):
            with self.assertRaises(ModelReleaseError):
                download_model_version(model, tmp)
            self.assertFalse(
                (Path(tmp) / "versions" / "waste" / "3.0.0").exists()
            )

    def test_hash_mismatch_does_not_leave_an_installed_version(self):
        data = b"bad-model"
        model = {
            "pipeline": "waste",
            "version": "2.0.0",
            "components": {"waste_direct": "waste.onnx"},
            "files": [{
                "filename": "waste.onnx",
                "url": "https://github.com/owner/repo/releases/download/v2/waste.onnx",
                "sha256": "0" * 64,
                "size_bytes": len(data),
            }],
        }
        with tempfile.TemporaryDirectory() as tmp, patch(
            "urllib.request.urlopen", return_value=_Response(data)
        ):
            with self.assertRaises(ModelReleaseError):
                download_model_version(model, tmp)
            self.assertFalse((Path(tmp) / "versions" / "waste" / "2.0.0").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
