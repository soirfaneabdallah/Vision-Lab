# -*- mode: python ; coding: utf-8 -*-
# Construction « dossier » (dist/VisionLab) : modèles inclus,
# à l'exception des poids externes DINOv2 téléchargés par l'installateur.
from __future__ import annotations

import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(SPECPATH)
ICON = os.path.join(ROOT, "assets", "logos", "icon.ico")
MODELS_DIR = os.path.join(ROOT, "models")

REQUIRED = [
    "yolov8n.onnx",
    "coco.names",
    "dinov2_backbone.onnx",
    "classifier_fish.onnx",
    "classifier_fish.names",
    "classifier_waste_direct.onnx",
    "model_det_fish.pkl",
    "registry.json",
]
missing = [
    name for name in REQUIRED
    if not os.path.isfile(os.path.join(MODELS_DIR, name))
]
if missing:
    raise SystemExit(
        "Construction annulée, fichiers absents de models/ : "
        + ", ".join(missing)
    )


def collect_tree(folder: str) -> list[tuple[str, str]]:
    """Collecte un dossier en conservant son arborescence.

    Le fichier DINOv2 external data est volontairement exclu :
    il est téléchargé et vérifié par VisionLab_Setup.iss.
    """
    root = os.path.join(ROOT, folder)
    if not os.path.isdir(root):
        raise SystemExit(f"Dossier requis absent : {root}")

    collected: list[tuple[str, str]] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(
            name for name in dirs
            if name not in {".cache", "__pycache__"}
        )
        for filename in sorted(files):
            if (
                folder == "models"
                and filename.casefold() == "dinov2_backbone.onnx.data"
            ):
                continue

            source = os.path.join(base, filename)
            destination = os.path.relpath(base, ROOT)
            collected.append((source, destination))
    return collected


datas = collect_tree("assets") + collect_tree("models")
binaries: list[tuple[str, str]] = []
hiddenimports = [
    "PySide6.QtSvg",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "cryptography",
    "psutil",
    "pyngrok",
    "qrcode",
    "fpdf",
    "imagehash",
    "joblib",
]

# Dépendances chargées dynamiquement ou contenant des ressources natives.
for package in ("onnxruntime", "supervision", "trackers", "sklearn"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    # Les modèles sont exécutés via ONNX Runtime dans l'application distribuée.
    # Les frameworks d'entraînement ne sont donc pas embarqués.
    excludes=[
        "tensorflow",
        "keras",
        "tensorboard",
        "torch",
        "torchvision",
        "ultralytics",
        "transformers",
        "optimum",
        "onnx",
        "tf2onnx",
        "tkinter",
        "IPython",
        "notebook",
        "PyQt5",
    ],
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VisionLab",
    console=False,
    upx=False,
    icon=ICON if os.path.isfile(ICON) else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="VisionLab",
)
