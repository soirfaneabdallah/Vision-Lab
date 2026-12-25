# -*- mode: python ; coding: utf-8 -*-
# Construction « dossier » (dist/VisionLab) : démarrage rapide, modèles inclus.
import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(SPECPATH)
ICON = os.path.join(ROOT, "assets", "logos", "icon.ico")
REQUIRED = [
    "yolov8n.onnx", "dinov2_backbone.onnx", "dinov2_backbone.onnx.data",
    "classifier_fish.onnx", "classifier_fish.names", "classifier_waste_direct.onnx",
    "model_det_fish.pkl", "registry.json",
]
missing = [n for n in REQUIRED if not os.path.isfile(os.path.join(ROOT, "models", n))]
if missing:
    raise SystemExit("Construction annulée, fichiers absents de models/ : " + ", ".join(missing))


def tree(folder):
    pairs = []
    for base, dirs, files in os.walk(os.path.join(ROOT, folder)):
        dirs[:] = [d for d in dirs if d not in (".cache", "__pycache__")]
        pairs += [(os.path.join(base, f), os.path.relpath(base, ROOT)) for f in files]
    return pairs


datas, binaries = tree("assets") + tree("models"), []
hiddenimports = [
    "PySide6.QtSvg", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtNetwork",
    "cryptography", "psutil", "pyngrok", "qrcode", "fpdf", "imagehash", "joblib",
]
for package in ("onnxruntime", "supervision", "trackers", "sklearn"):
    d, b, h = collect_all(package)
    datas, binaries, hiddenimports = datas + d, binaries + b, hiddenimports + h

a = Analysis(
    [os.path.join(ROOT, "main.py")], pathex=[ROOT],
    datas=datas, binaries=binaries, hiddenimports=hiddenimports,
    # Inutiles à l'inférence (ONNX Runtime) et très volumineux.
    excludes=["tensorflow", "keras", "tensorboard", "torch", "torchvision", "ultralytics",
              "transformers", "optimum", "onnx", "tf2onnx", "tkinter", "IPython", "notebook", "PyQt5"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="VisionLab", console=False,
          upx=False, icon=ICON if os.path.isfile(ICON) else None)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="VisionLab")
