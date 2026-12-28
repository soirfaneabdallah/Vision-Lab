"""Static contract tests for the Windows delivery configuration."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PackagingContractTests(unittest.TestCase):
    def test_pyinstaller_bundle_uses_the_model_manager_resource_layout(self):
        spec = (ROOT / "VisionLab.spec").read_text(encoding="utf-8")
        self.assertIn('contents_directory="."', spec)
        self.assertIn('"dinov2_backbone.onnx.data"', spec)
        self.assertIn("DINO_DATA_SHA256", spec)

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
        self.assertNotIn("Software\\\\VisionLab", installer)
        self.assertNotIn("DownloadTemporaryFile", installer)
        self.assertNotIn("DinoDataURL", installer)

    def test_professional_installer_artwork_is_generated_from_application_logo(self):
        script = (ROOT / "prepare_installer_assets.ps1").read_text(encoding="utf-8")
        self.assertIn("assets\\logos\\icon.ico", script)
        self.assertIn("installer-small.bmp", script)
        self.assertIn("installer-panel.bmp", script)
        build = (ROOT / "build_installer.ps1").read_text(encoding="utf-8")
        self.assertIn("prepare_installer_assets.ps1", build)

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
