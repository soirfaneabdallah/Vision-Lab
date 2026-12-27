"""Tests du gestionnaire de projets de recherche."""
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from fishid.core.project_manager import ProjectManager
from fishid.core.session_history import SessionHistory


class ProjectManagerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.manager = ProjectManager(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_create_open_rename_and_list_project(self):
        created = self.manager.create_project(
            "Suivi des poissons", "Campagne scientifique",
            {"institution": "Laboratoire"},
        )
        opened = self.manager.open_project(created["project_id"])
        self.assertEqual(opened["name"], "Suivi des poissons")
        self.assertTrue((Path(opened["path"]) / "datasets").is_dir())
        renamed = self.manager.rename_project(created["project_id"], "Suivi côtier")
        self.assertEqual(renamed["slug"], "suivi-cotier")
        self.assertEqual(len(self.manager.list_projects()), 1)

    def test_register_resource_is_idempotent(self):
        project = self.manager.create_project("Projet A")
        self.manager.register_resource(project["project_id"], "datasets", "D:/data", "Dataset")
        updated = self.manager.register_resource(project["project_id"], "datasets", "D:/data", "Dataset")
        self.assertEqual(len(updated["resources"]["datasets"]), 1)

    def test_archive_contains_manifest_and_project_files(self):
        project = self.manager.create_project("Projet Archive")
        dataset_file = Path(project["path"]) / "datasets" / "notes.txt"
        dataset_file.write_text("contenu", encoding="utf-8")
        archive_path = self.manager.archive_project(project["project_id"])
        with zipfile.ZipFile(archive_path) as archive:
            self.assertIn("project.json", archive.namelist())
            self.assertEqual(archive.read("datasets/notes.txt").decode("utf-8"), "contenu")
        self.assertTrue(Path(project["path"]).is_dir())


    def test_archiving_same_project_twice_keeps_both_snapshots(self):
        project = self.manager.create_project("Archives multiples")
        first = self.manager.archive_project(project["project_id"])
        second = self.manager.archive_project(project["project_id"])
        self.assertNotEqual(first, second)
        self.assertTrue(Path(first).is_file())
        self.assertTrue(Path(second).is_file())

    def test_restore_archive_recovers_project_and_files(self):
        project = self.manager.create_project("Projet à restaurer", "Sauvegarde")
        resource = Path(project["path"]) / "datasets" / "samples.txt"
        resource.write_text("échantillons", encoding="utf-8")
        archive_path = self.manager.archive_project(project["project_id"])
        shutil.rmtree(project["path"])

        restored = self.manager.restore_project_archive(archive_path)

        self.assertEqual(restored["project_id"], project["project_id"])
        self.assertEqual(restored["name"], "Projet à restaurer")
        self.assertEqual(
            (Path(restored["path"]) / "datasets" / "samples.txt").read_text(encoding="utf-8"),
            "échantillons",
        )
        self.assertEqual(len(self.manager.list_projects()), 1)

    def test_restore_accepts_standard_zip_created_by_writestr(self):
        project = self.manager.create_project("Projet externe")
        manifest = json.dumps({
            key: project[key] for key in (
                "schema_version", "project_id", "name", "slug", "description",
                "created_at", "updated_at", "research_metadata", "resources",
            )
        })
        archive_path = Path(self.temporary.name) / "external.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("project.json", manifest)
            archive.writestr("datasets/notes.txt", "archive standard")

        shutil.rmtree(project["path"])
        restored = self.manager.restore_project_archive(archive_path)

        self.assertEqual(restored["project_id"], project["project_id"])
        self.assertEqual(
            (Path(restored["path"]) / "datasets" / "notes.txt").read_text(encoding="utf-8"),
            "archive standard",
        )

    def test_restore_rejects_path_traversal_without_writing_outside(self):
        project = self.manager.create_project("Projet sûr")
        manifest = json.dumps({
            key: project[key] for key in (
                "schema_version", "project_id", "name", "slug", "description",
                "created_at", "updated_at", "research_metadata", "resources",
            )
        })
        malicious = Path(self.temporary.name) / "malicious.zip"
        shutil.rmtree(project["path"])
        with zipfile.ZipFile(malicious, "w") as archive:
            archive.writestr("project.json", manifest)
            archive.writestr("../escape.txt", "intrusion")

        with self.assertRaisesRegex(ValueError, "chemin dangereux"):
            self.manager.restore_project_archive(malicious)
        self.assertFalse((Path(self.temporary.name) / "escape.txt").exists())
        self.assertFalse((self.manager.projects_dir / project["project_id"]).exists())

    def test_restore_rejects_existing_project_id(self):
        project = self.manager.create_project("Projet déjà présent")
        archive_path = self.manager.archive_project(project["project_id"])
        with self.assertRaises(FileExistsError):
            self.manager.restore_project_archive(archive_path)



    def test_open_project_rejects_malformed_resource_manifest(self):
        project = self.manager.create_project("Projet invalide")
        manifest_path = Path(project["path"]) / "project.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["resources"] = ["not-a-resource-map"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "ressources du projet"):
            self.manager.open_project(project["project_id"])

    def test_inspect_resources_distinguishes_missing_files_from_session_references(self):
        project = self.manager.create_project("Projet ressources")
        existing = Path(self.temporary.name) / "dataset.zip"
        existing.write_text("archive", encoding="utf-8")
        self.manager.register_resource(project["project_id"], "datasets", str(existing), "Dataset présent")
        self.manager.register_resource(project["project_id"], "models", "missing/model.onnx", "Modèle absent")
        self.manager.register_resource(project["project_id"], "sessions", "session_001", "Session")
        result = self.manager.inspect_resources(project["project_id"])
        statuses = {item["label"]: item["status"] for item in result["resources"]}
        self.assertEqual(statuses["Dataset présent"], "available")
        self.assertEqual(statuses["Modèle absent"], "missing")
        self.assertEqual(statuses["Session"], "reference")
        self.assertEqual(result["missing_count"], 1)

    def test_inspect_resources_verifies_session_ids_when_history_is_available(self):
        project = self.manager.create_project("Projet sessions")
        history = SessionHistory(project["path"])
        history.add_session(
            "capture.mp4", {"total": 1}, {}, source_session_id="session-exists"
        )
        self.manager.register_resource(
            project["project_id"], "sessions", "session-exists",
            "Session présente", verified=True,
        )
        self.manager.register_resource(
            project["project_id"], "sessions", "session-missing",
            "Session absente", verified=True,
        )

        result = self.manager.inspect_resources(project["project_id"])
        statuses = {item["label"]: item["status"] for item in result["resources"]}
        self.assertEqual(statuses["Session présente"], "available")
        self.assertEqual(statuses["Session absente"], "missing")
        self.assertEqual(result["missing_count"], 1)

    def test_invalid_names_and_unknown_fields_are_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.create_project("   ")
        project = self.manager.create_project("Projet B")
        with self.assertRaises(ValueError):
            self.manager.update_project(project["project_id"], unexpected_field="other")
        with self.assertRaises(ValueError):
            self.manager.open_project("../../outside")

    def test_corrupt_manifests_are_not_listed(self):
        project = self.manager.create_project("Projet C")
        manifest = Path(project["path"]) / "project.json"
        manifest.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.manager.list_projects(), [])


if __name__ == "__main__":
    unittest.main()
