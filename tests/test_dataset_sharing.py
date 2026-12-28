from __future__ import annotations

import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from PIL import Image

from fishid.core.dataset_builder import build_dataset_archive, inspect_dataset_archive
from fishid.core.dataset_sharing import (
    list_shareable_files, create_selected_share_archive,
    publish_dataset_github_release, send_dataset_email,
)


class DatasetSharingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.reviews = {}
        for index in range(4):
            image = self.root / f"frame_{index}.png"
            Image.new("RGB", (40, 30), (index * 20, 30, 50)).save(image)
            self.reviews[str(index)] = {
                "prediction_id": str(index),
                "source_image_path": str(image),
                "frame_idx": index,
                "model_prediction": {"class_name": "fish", "confidence": 0.8, "bbox": [1, 1, 20, 20]},
                "human_annotation": {
                    "class_name": "fish", "bbox": [2, 2, 22, 22], "status": "correct"
                },
            }
        self.source = self.root / "source.zip"
        build_dataset_archive(
            self.reviews, str(self.source), task="detection",
            validation_ratio=0, test_ratio=0,
            research_metadata={"institution": "Private Lab"},
            project="Sensitive campaign",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_lists_files_for_individual_selection(self):
        files = list_shareable_files(str(self.source))
        self.assertTrue(any(item["category"] == "images" for item in files))
        self.assertTrue(any(item["path"] == "annotations.json" for item in files))

    def test_selected_archive_excludes_unselected_and_can_remove_metadata(self):
        files = list_shareable_files(str(self.source))
        selected = [item["path"] for item in files if item["category"] in {"images", "annotations", "documentation"}]
        target = self.root / "filtered.zip"
        manifest = create_selected_share_archive(
            str(self.source), str(target), selected,
            include_model_predictions=False, include_research_metadata=False,
        )
        self.assertIn("annotations.json", manifest["shared_files"])
        self.assertEqual(manifest["project"], "")
        self.assertEqual(manifest["research_metadata"], {})
        self.assertFalse(manifest["model_predictions_preserved"])
        self.assertTrue(inspect_dataset_archive(str(target)))
        with zipfile.ZipFile(target) as package:
            self.assertIn("annotations.json", package.namelist())
            import json
            rows = json.loads(package.read("annotations.json").decode("utf-8"))
            self.assertTrue(rows)
            self.assertNotIn("model_prediction", rows[0])
            readme = package.read("README.md").decode("utf-8")
            self.assertNotIn("Sensitive campaign", readme)
            self.assertNotIn("Private Lab", readme)
            self.assertIn("excluded from this shared package", readme)
            self.assertIn("manifest.json", package.namelist())

    def test_empty_or_unknown_selection_is_rejected(self):
        with self.assertRaises(ValueError):
            create_selected_share_archive(str(self.source), str(self.root / "empty.zip"), [])
        with self.assertRaises(ValueError):
            create_selected_share_archive(
                str(self.source), str(self.root / "unknown.zip"), ["../../secret.txt"]
            )

    def test_annotations_can_be_excluded_explicitly(self):
        files = list_shareable_files(str(self.source))
        selected = [item["path"] for item in files if item["path"].startswith("images/")]
        target = self.root / "images_without_annotations.zip"
        manifest = create_selected_share_archive(
            str(self.source), str(target), selected,
            include_model_predictions=False, include_research_metadata=False,
        )
        self.assertNotIn("annotations.json", manifest["shared_files"])
        self.assertTrue(inspect_dataset_archive(str(target)))

    def test_github_release_upload_streams_the_filtered_zip(self):
        release = {
            "html_url": "https://github.com/example/data/releases/tag/v1",
            "upload_url": "https://uploads.github.com/repos/example/data/releases/1/assets{?name,label}",
            "assets": [],
        }
        upload_response = patch(
            "fishid.core.dataset_sharing.requests.post"
        )
        with patch("fishid.core.dataset_sharing._github_request", return_value=release), upload_response as post:
            post.return_value.raise_for_status.return_value = None
            post.return_value.json.return_value = {
                "name": self.source.name,
                "browser_download_url": "https://github.com/example/data/releases/download/v1/source.zip",
            }
            result = publish_dataset_github_release(
                str(self.source), "example/data", "v1", "test-token"
            )
        self.assertEqual(result["repository"], "example/data")
        self.assertTrue(result["download_url"].endswith("source.zip"))
        self.assertTrue(hasattr(post.call_args.kwargs["data"], "read"))

    def test_email_sends_zip_through_starttls(self):
        with patch("fishid.core.dataset_sharing.smtplib.SMTP") as smtp:
            server = smtp.return_value.__enter__.return_value
            result = send_dataset_email(
                str(self.source), "receiver@example.org", "smtp.example.org", 587,
                "sender@example.org", "dummy-password", max_attachment_mb=1,
            )
            server.starttls.assert_called_once()
            server.login.assert_called_once_with("sender@example.org", "dummy-password")
            server.send_message.assert_called_once()
            message = server.send_message.call_args.args[0]
            attachments = list(message.iter_attachments())
        self.assertEqual(result["recipient"], "receiver@example.org")
        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments[0].get_content_type(), "application/zip")

    def test_github_rejects_invalid_repository_before_network_access(self):
        with self.assertRaises(ValueError):
            publish_dataset_github_release(
                str(self.source), "not-a-repository", "v1", "dummy-token"
            )

    def test_email_rejects_invalid_recipient_before_network_access(self):
        with self.assertRaises(ValueError):
            send_dataset_email(
                str(self.source), "not-an-email", "smtp.example.org", 587,
                "sender@example.org", "not-a-real-password",
            )

    def test_original_archive_is_not_modified(self):
        before = self.source.read_bytes()
        files = list_shareable_files(str(self.source))
        selected = [item["path"] for item in files if item["category"] == "images"]
        create_selected_share_archive(
            str(self.source), str(self.root / "images_only.zip"), selected,
            include_model_predictions=False,
        )
        self.assertEqual(self.source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
