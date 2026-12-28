"""Static contract tests for the Windows delivery configuration."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PackagingContractTests(unittest.TestCase):
    def test_pyinstaller_bundle_uses_model_manager_resources_only(self):
        spec = (ROOT / "VisionLab.spec").read_text(encoding="utf-8")
        self.assertIn('contents_directory="."', spec)
        self.assertIn('"dinov2_backbone.onnx.data"', spec)
        self.assertIn("DINO_DATA_SHA256", spec)
        self.assertIn('collect_tree("assets") + collect_tree("models") + collect_tree("docs")', spec)
        self.assertNotIn('collect_tree("output")', spec)
        self.assertNotIn('collect_tree("history")', spec)
        self.assertNotIn('collect_tree("projects")', spec)

    def test_installer_is_self_contained_and_uses_application_branding(self):
        installer = (ROOT / "VisionLab_Setup.iss").read_text(encoding="utf-8")
        self.assertIn("#pragma code_page 65001", installer)
        self.assertIn("SetupIconFile={#MyAppIcon}", installer)
        self.assertIn("WizardSmallImageFile={#MyAppSmallImage}", installer)
        self.assertIn("WizardImageFile={#MyAppPanelImage}", installer)
        self.assertIn('Source: "dist\\VisionLab\\*"', installer)
        self.assertIn("PrivilegesRequired=lowest", installer)
        self.assertIn("DeleteUserData", installer)
        self.assertIn("RegDeleteKeyIncludingSubkeys(HKCU, 'Software\\VisionLab\\Settings')", installer)
        self.assertIn("RegDeleteKeyIncludingSubkeys(HKCU, 'Software\\VisionLab\\Vision Lab')", installer)
        self.assertNotIn("DownloadTemporaryFile", installer)
        self.assertNotIn("DinoDataURL", installer)

    def test_runtime_settings_use_clean_defaults_for_a_new_installed_profile(self):
        controller = (ROOT / "fishid" / "controllers" / "app_controller.py").read_text(encoding="utf-8")
        self.assertIn('PROFILE_ORGANIZATION = "VisionLab"', controller)
        self.assertIn('PROFILE_APPLICATION = "Vision Lab"', controller)
        self.assertIn('DEVELOPMENT_ORGANIZATION = "VisionLabDevelopment"', controller)
        self.assertIn('"theme": "dark"', controller)
        self.assertIn('"event_gap_frames": 5', controller)
        self.assertIn('"output_dir": ""', controller)
        self.assertIn('"project_library_dir": ""', controller)
        self.assertIn('"active_project_id": ""', controller)
        self.assertIn('value = settings.value(key, default)', controller)
        self.assertNotIn("_migrate_legacy_installed_settings", controller)
        self.assertNotIn("LEGACY_ORGANIZATION", controller)
        self.assertIn("settings.sync()", controller)
        self.assertIn("settings = get_settings_store()", controller[controller.index("def save_settings"):])
        self.assertNotIn("_settings_store()", controller)
        self.assertIn("def get_settings_store()", controller)
        main_window = (ROOT / "fishid" / "main_window.py").read_text(encoding="utf-8")
        self.assertIn("get_settings_store()", main_window)
        self.assertIn('self.app_settings["output_dir"] = configured_output_dir', main_window)
        self.assertIn('self.app_settings["project_library_dir"] = project_library_dir', main_window)
        self.assertNotIn("settings = QSettings()", main_window)

    def test_build_script_cleans_only_build_artifacts_before_packaging(self):
        script = (ROOT / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn('Join-Path $Root "build"', script)
        self.assertIn('Join-Path $Root "dist"', script)
        self.assertIn("Remove-Item -Recurse -Force $Directory", script)
        self.assertIn("SmokeProfileDirectory", script)
        self.assertIn("Remove-Item -Recurse -Force $SmokeModelsDirectory, $SmokeProfileDirectory", script)
        self.assertNotIn('Join-Path $Root "output"', script)
        self.assertNotIn('Join-Path $Root "history"', script)

    def test_installer_artwork_uses_high_resolution_png_and_hidpi_bitmaps(self):
        script = (ROOT / "prepare_installer_assets.ps1").read_text(encoding="utf-8")
        self.assertIn("assets\\logos\\icon.png", script)
        self.assertNotIn("assets\\logos\\icon.ico", script)
        self.assertIn("InterpolationMode]::HighQualityBicubic", script)
        self.assertIn("-Width 768 -Height 768", script)
        self.assertIn("-Width 720 -Height 1377", script)
        build = (ROOT / "build_installer.ps1").read_text(encoding="utf-8")
        self.assertIn("prepare_installer_assets.ps1", build)
        self.assertIn("Toujours régénérer les bitmaps", build)

    def test_splash_screen_uses_a_minimal_professional_layout(self):
        splash = (ROOT / "fishid" / "ui" / "splash_screen.py").read_text(encoding="utf-8")
        self.assertIn("assets/logos/icon.png", splash)
        self.assertIn("POISSONS RÉCIFAUX", splash)
        self.assertIn("DÉCHETS MÉNAGERS", splash)
        self.assertNotIn("QConicalGradient", splash)
        self.assertNotIn("QRadialGradient", splash)
        self.assertNotIn("drawEllipse", splash)

    def test_root_build_script_runs_exe_then_installer(self):
        script = (ROOT / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("build_exe.ps1", script)
        self.assertIn("build_installer.ps1", script)

    def test_build_scripts_pin_python_and_verify_model_assets(self):
        script = (ROOT / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn("3.12", script)
        self.assertIn("88342528", script)
        self.assertIn("Get-FileHash -Algorithm SHA256", script)
        self.assertIn("VisionLab.exe", script)
        self.assertIn("Fish inference: OK", script)
        self.assertIn("Waste inference: OK", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
