"""Tests du gestionnaire de projets de recherche."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from fishid.core.project_manager import ProjectManager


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
