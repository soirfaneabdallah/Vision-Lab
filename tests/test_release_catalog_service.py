"""Tests for the read-only GitHub Releases inventory."""
import json
import unittest
from unittest.mock import patch

from fishid.services.release_catalog_service import (
    RELEASES_API,
    REPOSITORY,
    fetch_vision_lab_releases,
)


class _Response:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class TestReleaseCatalogService(unittest.TestCase):
    @patch("urllib.request.urlopen")
    def test_returns_only_actual_public_release_assets(self, mocked_open):
        mocked_open.return_value = _Response([
            {
                "tag_name": "v1.0.0",
                "name": "Vision Lab 1.0",
                "draft": False,
                "published_at": "2026-01-01T00:00:00Z",
                "html_url": "https://github.com/example/release",
                "assets": [
                    {
                        "name": "classifier_fish.onnx",
                        "size": 1024,
                        "download_count": 3,
                        "content_type": "application/octet-stream",
                        "browser_download_url": "https://github.com/example/file",
                    }
                ],
            },
            {"tag_name": "draft", "draft": True, "assets": []},
        ])

        result = fetch_vision_lab_releases()
        self.assertEqual(result["repository"], REPOSITORY)
        self.assertEqual(len(result["releases"]), 1)
        self.assertEqual(
            result["releases"][0]["assets"][0]["name"],
            "classifier_fish.onnx",
        )
        mocked_open.assert_called_once()
        self.assertEqual(mocked_open.call_args.args[0].full_url, RELEASES_API)

    @patch("urllib.request.urlopen")
    def test_rejects_unexpected_api_payload(self, mocked_open):
        mocked_open.return_value = _Response({"message": "not a list"})
        with self.assertRaises(RuntimeError):
            fetch_vision_lab_releases()


if __name__ == "__main__":
    unittest.main(verbosity=2)
