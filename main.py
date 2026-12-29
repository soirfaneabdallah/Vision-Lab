from __future__ import annotations

import multiprocessing
import os
import sys
import time
import traceback
from pathlib import Path


def _user_log_directory() -> Path:
    """Return a writable per-user directory for logs and verification reports."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    directory = base / "Vision Lab" / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


# A windowed PyInstaller executable has no console. Preserve diagnostics.
if getattr(sys, "frozen", False) and (sys.stdout is None or sys.stderr is None):
    _log_file = (_user_log_directory() / "vision_lab.log").open(
        "a", encoding="utf-8", buffering=1
    )
    sys.stdout = sys.stderr = _log_file

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from fishid.main_window import FishIDApp
from fishid.ui.splash_screen import SplashScreen


def _verify_packaged_models() -> int:
    """Load and run a tiny CPU inference through both mandatory pipelines.

    Optional components (YOLO and the anomaly detector) are reported but do
    not cause a false failure: they are not required for the two classifiers.
    """
    import cv2
    import numpy as np

    from fishid.controllers.model_manager import ModelManager

    report_path = Path(
        os.environ.get("VISIONLAB_VERIFICATION_PATH")
        or (_user_log_directory() / "verification.txt")
    ).expanduser()
    report_path.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = ["Vision Lab packaged-model verification"]
    failures: list[str] = []
    manager = ModelManager()

    try:
        loaded = manager.load_models(use_gpu=False)
        lines.append(f"Models directory: {manager.models_dir}")
        lines.append(f"Load result: {loaded}")
        lines.append(f"Component states: {dict(manager.states)}")
        lines.append(f"Load errors: {dict(manager.errors)}")

        required = ("dinov2", "fish", "waste_direct")
        missing = [name for name in required if not manager.states.get(name)]
        if not loaded or missing:
            failures.append(
                "Required model components not loaded: "
                + (", ".join(missing) if missing else "load_models returned False")
            )

        sample = np.zeros((256, 256, 3), dtype=np.uint8)

        # Exercise the DINOv2 external-data model and its feature classifier.
        if manager.states.get("dinov2") and manager.states.get("fish"):
            extractor = manager.get_dino_extractor()
            classifier = manager.get_classifier("fish")
            features = extractor.extract_features(sample) if extractor else None
            result = (
                classifier.classify_from_features(features)
                if classifier is not None and features is not None
                else None
            )
            if result is None or "class_id" not in result:
                failures.append("Fish pipeline inference smoke test failed.")
            lines.append(f"Fish inference: {'OK' if result is not None else 'FAILED'}")
        else:
            lines.append("Fish inference: SKIPPED (required components unavailable)")

        # Exercise the bundled direct waste classifier using its declared input.
        waste = manager.get_waste_direct_classifier()
        waste_result = None
        if waste is not None:
            try:
                if getattr(waste, "input_type", None) == "image":
                    waste_result = waste.classify_image(sample)
                elif getattr(waste, "input_type", None) == "features":
                    shape = waste.session.get_inputs()[0].shape
                    dimension = next(
                        (int(value) for value in reversed(shape)
                         if isinstance(value, int) and value > 0),
                        0,
                    )
                    if dimension:
                        waste_result = waste.classify_from_features(
                            np.zeros((dimension,), dtype=np.float32)
                        )
            except Exception as exc:
                lines.append(f"Waste inference error: {exc}")
        if waste_result is None:
            failures.append("Waste pipeline inference smoke test failed.")
        lines.append(f"Waste inference: {'OK' if waste_result is not None else 'FAILED'}")

        detector = manager.get_yolo_detector()
        yolo_ok = bool(
            detector is not None
            and getattr(detector, "session", None) is not None
        )
        if yolo_ok:
            try:
                detector.detect_objects(sample)
            except Exception as exc:
                yolo_ok = False
                lines.append(f"YOLO detection error: {exc}")
        if not yolo_ok:
            failures.append("YOLO detector could not be loaded or executed.")
        lines.append(f"YOLO detection: {'OK' if yolo_ok else 'FAILED'}")
        lines.append(f"YOLO model path: {manager.get_active_detector_path()}")
        lines.append(f"Optional YOLO loaded: {bool(manager.states.get('yolo'))}")
        lines.append(
            f"Optional anomaly component loaded: {bool(manager.states.get('anomaly'))}"
        )
        lines.append(f"Species labels loaded: {bool(getattr(manager, 'species_names_loaded', False))}")
        lines.append(f"Failures: {failures or 'None'}")
    except Exception as exc:
        failures.append(f"Unexpected verification error: {exc}")
        lines.append(f"Unexpected verification error: {exc}")
        lines.append(traceback.format_exc())
    finally:
        try:
            manager.unload_all()
        except Exception:
            lines.append("Warning: failed to unload all model sessions.")

    try:
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"Cannot write verification report {report_path}: {exc}", file=sys.stderr)
        return 2

    print("\n".join(lines))
    print(f"Verification report: {report_path}")
    return 0 if not failures else 1


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Vision Lab")
    app.setOrganizationName("VisionLab")
    app.setStyle("Fusion")

    splash = SplashScreen()
    splash.show()
    splash.set_message("Chargement des modèles...")
    app.processEvents()

    screen = app.primaryScreen()
    if screen is not None:
        geometry = screen.availableGeometry()
        splash.move(geometry.center() - splash.rect().center())

    try:
        window = FishIDApp()
    except Exception as exc:
        error_msg = (
            f"Une erreur est survenue au lancement :\n\n"
            f"{exc}\n\n{traceback.format_exc()}"
        )
        QMessageBox.critical(None, "Erreur de lancement", error_msg)
        splash.close()
        return 1

    started_at = time.monotonic()
    remaining_ms = max(0, int((5.0 - (time.monotonic() - started_at)) * 1000))

    def show_main_window() -> None:
        splash.finish(window)
        window.show()
        # Online release checks never block application startup.
        QTimer.singleShot(2500, window._check_published_model_updates)
        QTimer.singleShot(700, window.show_first_run_guide)

    QTimer.singleShot(remaining_ms, show_main_window)
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--verifier" in sys.argv:
        raise SystemExit(_verify_packaged_models())
    raise SystemExit(main())
