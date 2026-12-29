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
        self.assertIn('for package in ("onnxruntime", "supervision", "trackers", "sklearn")', spec)
        self.assertNotIn("pyngrok", spec)
        self.assertIn("cloudflared.exe", (ROOT / "assets" / "tools" / "cloudflared.exe").as_posix())
        self.assertIn('collect_tree("assets") + collect_model_assets() + collect_tree("docs")', spec)
        self.assertIn("BUNDLED_MODEL_FILES", spec)
        self.assertIn("EXCLUDED_RUNTIME_DIRS", spec)
        self.assertIn("EXCLUDED_RUNTIME_FILES", spec)
        self.assertIn('"classifier_waste_direct.json"', spec)
        self.assertIn('"ultralytics/yolov9t/yolov9t.onnx"', spec)
        self.assertIn('"ultralytics/yolov9t/yolov9t.names"', spec)
        self.assertIn('"ultralytics/yolov9t/visionlab_model.json"', spec)
        self.assertIn('os.path.dirname(filename)', spec)
        self.assertNotIn('collect_tree("models")', spec)
        self.assertNotIn('collect_tree("output")', spec)
        self.assertNotIn('collect_tree("history")', spec)
        self.assertNotIn('collect_tree("projects")', spec)

    def test_runtime_user_data_is_ignored_by_git(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for directory in (
            "/output/", "/history/", "/projects/", "/experiments/",
            "/annotations/", "/logs/", "/models/versions/",
        ):
            self.assertIn(directory, ignored)
        self.assertIn("/models/active_model_versions.json", ignored)

    def test_installer_is_self_contained_and_uses_application_branding(self):
        installer = (ROOT / "VisionLab_Setup.iss").read_text(encoding="utf-8")
        self.assertIn("#pragma code_page 65001", installer)
        self.assertIn("SetupIconFile={#MyAppIcon}", installer)
        self.assertIn("WizardSmallImageFile={#MyAppSmallImage}", installer)
        self.assertIn("WizardSizePercent=100", installer)
        self.assertIn("WizardImageFile={#MyAppPanelImage}", installer)
        self.assertIn("WizardImageFileDynamicDark={#MyAppPanelImage}", installer)
        self.assertIn("WizardImageBackColor=none", installer)
        self.assertIn("WizardSmallImageFile={#MyAppSmallImage}", installer)
        self.assertIn("WizardSmallImageFileDynamicDark={#MyAppSmallImage}", installer)
        self.assertNotIn("installer-small-dark.bmp", installer)
        self.assertIn("installer-panel.bmp", installer)
        self.assertIn("#define MyAppPanelImage", installer)
        self.assertIn("#ifnexist \"assets\\logos\\installer-panel.bmp\"", installer)
        self.assertIn("WizardForm.AdjustLabelHeight(WizardForm.ReadyLabel)", installer)
        self.assertIn("WizardForm.AdjustLabelHeight(WizardForm.FinishedLabel)", installer)
        self.assertNotIn("Font.Size := 16", installer)
        self.assertIn('Source: "dist\\VisionLab\\*"', installer)
        self.assertIn("PrivilegesRequired=lowest", installer)
        self.assertNotIn("DisableTasksPage", installer)
        self.assertIn("[Tasks]", installer)
        self.assertRegex(installer, r'Name: "desktopicon";[^\n]*Flags: unchecked')
        self.assertIn('Tasks: desktopicon', installer)
        self.assertIn("raccourci sur le Bureau (facultatif)", installer)
        self.assertIn("desktop shortcut (optional)", installer)
        self.assertIn("DeleteUserData", installer)
        self.assertRegex(
            installer,
            r"RegDeleteKeyIncludingSubkeys\s*\(\s*HKCU\s*,\s*'Software\\VisionLab\\Settings'\s*\)",
        )
        self.assertRegex(
            installer,
            r"RegDeleteKeyIncludingSubkeys\s*\(\s*HKCU\s*,\s*'Software\\VisionLab\\Vision Lab'\s*\)",
        )
        self.assertNotIn("DownloadTemporaryFile", installer)
        self.assertNotIn("DinoDataURL", installer)

    def test_installer_rebuilds_when_application_executable_is_missing(self):
        script = (ROOT / "build_installer.ps1").read_text(encoding="utf-8")
        self.assertIn("$NeedsBuild = $Rebuild -or -not (Test-Path -LiteralPath $ExecutablePath -PathType Leaf)", script)
        self.assertIn("cloudflared", script.lower())

    def test_runtime_settings_use_clean_defaults_for_a_new_installed_profile(self):
        controller = (ROOT / "fishid" / "controllers" / "app_controller.py").read_text(encoding="utf-8")
        self.assertIn('PROFILE_ORGANIZATION = "VisionLab"', controller)
        self.assertIn('PROFILE_APPLICATION = "Vision Lab"', controller)
        self.assertIn('DEVELOPMENT_ORGANIZATION = "VisionLabDevelopment"', controller)
        self.assertIn('"theme": "dark"', controller)
        self.assertIn('"mode": "fish"', controller)
        self.assertIn('"conf_threshold": 0.4', controller)
        self.assertIn('"report_author": "Vision Lab"', controller)
        self.assertIn('"event_gap_frames": 5', controller)
        self.assertIn('"output_dir": ""', controller)
        self.assertIn('"project_library_dir": ""', controller)
        self.assertIn('"active_project_id": ""', controller)
        self.assertIn("value = settings.value(key, default)", controller)
        self.assertNotIn("_migrate_legacy_installed_settings", controller)
        self.assertNotIn("LEGACY_ORGANIZATION", controller)
        self.assertIn("settings.sync()", controller)
        self.assertIn("settings = get_settings_store()", controller[controller.index("def save_settings"):])
        self.assertNotRegex(controller, r"(?<!get)_settings_store\(")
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

        # Le nettoyage doit cibler explicitement build/ et dist/, sans
        # imposer une syntaxe PowerShell particulière (boucle ou fonction sûre).
        self.assertIn("Remove-Item", script)
        self.assertTrue(
            "$Directory" in script or "$TargetFullPath" in script,
            "Le nettoyage doit utiliser une cible de répertoire explicitement contrôlée.",
        )
        self.assertIn("SmokeProfileDirectory", script)
        self.assertIn("SmokeModelsDirectory", script)
        self.assertIn("$UnexpectedModelEntries", script)
        self.assertIn("$ForbiddenRuntimeDirectories", script)
        self.assertIn("$ForbiddenRuntimeFiles", script)
        self.assertNotIn('Join-Path $Root "output"', script)
        self.assertNotIn('Join-Path $Root "history"', script)

    def test_installer_artwork_uses_high_resolution_png_and_hidpi_bitmaps(self):
        script = (ROOT / "prepare_installer_assets.ps1").read_text(encoding="utf-8")
        self.assertIn("$EmblemPath = Join-Path $LogoDirectory 'emblem.png'", script)
        self.assertIn("$FallbackLogoPath = Join-Path $LogoDirectory 'icon.png'", script)
        self.assertNotIn("assets\\logos\\icon.ico", script)
        self.assertIn("InterpolationMode]::HighQualityBicubic", script)
        self.assertIn("$width = 492", script)
        self.assertIn("$height = 942", script)
        self.assertIn("Version $Version", script)
        self.assertIn("#3B82F6", script)
        self.assertIn("#121D31", script)
        self.assertNotIn("-Width 720 -Height 1377", script)
        build = (ROOT / "build_installer.ps1").read_text(encoding="utf-8")
        self.assertIn("prepare_installer_assets.ps1", build)
        self.assertIn("Toujours régénérer les bitmaps", build)
        self.assertIn("$SmallArtwork", build)
        self.assertIn("$PanelArtwork", build)
        self.assertIn("& $ArtworkScript -Version $Version", build)

    def test_splash_screen_preserves_the_approved_editorial_layout(self):
        splash = (ROOT / "fishid" / "ui" / "splash_screen.py").read_text(encoding="utf-8")
        self.assertIn("WIDTH, HEIGHT = 500, 360", splash)
        self.assertIn("SIDE = 180", splash)
        self.assertIn("self.setFixedSize(WIDTH, HEIGHT)", splash)
        self.assertIn("left, width = SIDE + 36, WIDTH - SIDE - 72", splash)
        self.assertIn("splash.move(geometry.center() - splash.rect().center())", (ROOT / "main.py").read_text(encoding="utf-8"))
        self.assertIn('find_asset_path("assets/logos/emblem.png")', splash)
        self.assertIn('find_asset_path("assets/logos/icon.png")', splash)
        self.assertIn('QFont("Segoe UI")', splash)
        self.assertIn("Classification des déchets", splash)
        self.assertIn("ménagers et assimilés", splash)
        self.assertIn("Détection, identification et suivi", splash)
        self.assertIn("Déchets ménagers et poissons récifaux", splash)
        self.assertNotIn("déchets aquatiques", splash.lower())
        self.assertIn("Détection et suivi", splash)
        self.assertIn("Identification", splash)
        self.assertIn("Indicateurs écologiques", splash)
        self.assertIn("Sessions et rapports", splash)
        self.assertIn("Chargement des modèles…", splash)
        self.assertIn("self._timer.start(16)", splash)
        self.assertNotIn("QConicalGradient", splash)
        self.assertNotIn("QRadialGradient", splash)
        self.assertNotIn("_resolve_display_font", splash)

    def test_startup_does_not_write_a_fake_event_history_entry(self):
        main_window = (ROOT / "fishid" / "main_window.py").read_text(encoding="utf-8")
        self.assertNotIn("Journal d'événements initialisé", main_window)
        self.assertNotIn("Fermeture de Vision Lab", main_window)
        self.assertIn('"Projet activé"', main_window)

    def test_root_build_script_runs_exe_then_installer(self):
        script = (ROOT / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("build_exe.ps1", script)
        self.assertIn("build_installer.ps1", script)

    def test_build_scripts_pin_python_and_verify_model_assets(self):
        script = (ROOT / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn("3.12", script)
        self.assertIn("3.13", script)
        self.assertIn("88342528", script)
        self.assertIn("Get-FileHash -Algorithm SHA256", script)
        self.assertIn("VisionLab.exe", script)
        self.assertIn('ultralytics/yolov9t/yolov9t.onnx', script)
        self.assertIn('ultralytics/yolov9t/yolov9t.names', script)
        self.assertIn('ultralytics/yolov9t/visionlab_model.json', script)
        self.assertIn("YOLO detection: OK", script)
        self.assertIn("$CloudflaredSha256", script)
        self.assertIn("cloudflared-windows-amd64.exe", script)
        requirements = (ROOT / "requirements-build.txt").read_text(encoding="utf-8")
        self.assertNotIn("pyngrok", requirements)
        self.assertIn("Fish inference: OK", script)
        self.assertIn("Waste inference: OK", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
