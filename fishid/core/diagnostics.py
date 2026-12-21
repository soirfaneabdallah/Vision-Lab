"""Diagnostic d'environnement FishID, utilisable avant le lancement graphique."""
from __future__ import annotations
import importlib.util, platform, sys


def collect_diagnostics() -> dict:
    modules = ["PySide6", "cv2", "numpy", "pandas", "torch", "torchvision", "onnxruntime", "ultralytics", "PIL", "matplotlib", "fpdf", "psutil"]
    status = {name: importlib.util.find_spec(name) is not None for name in modules}
    report = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "modules": status,
        "cuda": "non vérifié"
    }
    if status.get("torch"):
        try:
            import torch
            report["torch_version"] = torch.__version__
            report["cuda"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "indisponible"
        except Exception as exc:
            report["cuda"] = f"erreur de détection : {exc}"
    return report


def format_diagnostics() -> str:
    data = collect_diagnostics()
    lines = ["FISHID — DIAGNOSTIC ENVIRONNEMENT", "=" * 42,
             f"Python : {data['python']}", f"Système : {data['platform']}",
             f"CUDA : {data['cuda']}", "", "Dépendances :"]
    lines.extend(f"  [{'OK' if ok else 'ABSENT'}] {name}" for name, ok in data["modules"].items())
    return "\n".join(lines)
