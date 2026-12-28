import multiprocessing
import os
import sys

# Un exécutable sans console n'a ni stdout ni stderr : tout est écrit dans un journal.
if getattr(sys, "frozen", False) and (sys.stdout is None or sys.stderr is None):
    _logs = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Vision Lab", "logs")
    os.makedirs(_logs, exist_ok=True)
    sys.stdout = sys.stderr = open(os.path.join(_logs, "vision_lab.log"), "a", encoding="utf-8", buffering=1)

# main.py
import sys
import time
import traceback
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer
from fishid.main_window import FishIDApp
from fishid.ui.splash_screen import SplashScreen

def main():
    app = QApplication(sys.argv)
    # main.py
    app.setApplicationName("Vision Lab")
    app.setOrganizationName("VisionLab")
    app.setStyle("Fusion")

    # --- Splash screen ---
    splash = SplashScreen()
    splash.show()
    splash.set_message("Chargement des modèles...")
    app.processEvents()

    # Centrer le splash sur l'écran
    screen_geometry = app.primaryScreen().availableGeometry()
    splash.move(screen_geometry.center() - splash.rect().center())

    # Création de la fenêtre principale (chargement des modèles)
    try:
        window = FishIDApp()
    except Exception as e:
        error_msg = (
            f"Une erreur est survenue au lancement :\n\n"
            f"{str(e)}\n\n{traceback.format_exc()}"
        )
        QMessageBox.critical(None, "Erreur de lancement", error_msg)
        splash.close()
        sys.exit(1)

    # S'assurer que le splash reste affiché au moins 5 secondes
    start = time.time()
    elapsed = time.time() - start
    remaining_ms = max(0, int((5.0 - elapsed) * 1000))

    def show_main_window():
        splash.finish(window)   # ferme le splash proprement
        window.show()           # affiche la fenêtre principale
        # Vérification des nouveaux modèles après affichage, sans bloquer le démarrage.
        QTimer.singleShot(2500, window._check_published_model_updates)
        # Le guide de première utilisation ne s'ouvre qu'après l'affichage
        # de la fenêtre principale, et uniquement dans l'application installée.
        QTimer.singleShot(700, window.show_first_run_guide)

    QTimer.singleShot(remaining_ms, show_main_window)

    sys.exit(app.exec())

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--verifier" in sys.argv:
        # Autotest de l'exécutable : charge les modèles et écrit verification.txt.
        from fishid.controllers.model_manager import ModelManager

        manager = ModelManager()
        manager.load_models()
        fish = manager.get_classifier("fish")
        folder = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
        with open(os.path.join(folder, "verification.txt"), "w", encoding="utf-8") as report:
            report.write(f"Modèles : {manager.models_dir}\n")
            report.write(f"Composants : {dict(manager.states)}\n")
            report.write(f"Espèces : {len(getattr(fish, 'class_names', []) or [])}\n")
        sys.exit(0 if all(manager.states.get(k) for k in ("dinov2", "fish", "yolo", "waste_direct", "anomaly")) else 1)
    main()