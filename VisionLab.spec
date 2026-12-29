# -*- mode: python ; coding: utf-8 -*-
# Construction « dossier » autonome : toutes les ressources d'exécution,
# y compris les données externes DINOv2, sont placées à côté de l'application.
from __future__ import annotations

import hashlib
import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(SPECPATH)
ICON = os.path.join(ROOT, "assets", "logos", "icon.ico")
MODELS_DIR = os.path.join(ROOT, "models")

DINO_DATA_FILENAME = "dinov2_backbone.onnx.data"
DINO_DATA_SIZE = 88342528
DINO_DATA_SHA256 = "be262910b67687076ec54b9d21c08d4dd3a96a62478eeecc6c68082ce07611cc"

# Liste blanche stricte : uniquement les poids et métadonnées de modèles
# livrés par Vision Lab. Aucun modèle entraîné localement, checkpoint,
# historique ou artefact utilisateur ne doit entrer dans l'exécutable.
BUNDLED_MODEL_FILES = [
    "dinov2_backbone.onnx",
    DINO_DATA_FILENAME,
    "classifier_fish.onnx",
    "classifier_fish.names",
    "classifier_waste_direct.onnx",
    "classifier_waste_direct.json",
    "model_det_fish.pkl",
    "registry.json",
    "ultralytics/yolov9t/yolov9t.onnx",
    "ultralytics/yolov9t/yolov9t.names",
    "ultralytics/yolov9t/visionlab_model.json",
]
REQUIRED = BUNDLED_MODEL_FILES

missing = [
    name for name in REQUIRED
    if not os.path.isfile(os.path.join(MODELS_DIR, name))
]
if missing:
    raise SystemExit(
        "Construction annulée, fichiers absents de models/ : "
        + ", ".join(missing)
        + ". Lancez d'abord build_exe.ps1."
    )

data_path = os.path.join(MODELS_DIR, DINO_DATA_FILENAME)
if os.path.getsize(data_path) != DINO_DATA_SIZE:
    raise SystemExit(
        f"Construction annulée : taille incorrecte pour {DINO_DATA_FILENAME}."
    )
with open(data_path, "rb") as model_data:
    digest = hashlib.sha256()
    for chunk in iter(lambda: model_data.read(1024 * 1024), b""):
        digest.update(chunk)
if digest.hexdigest().lower() != DINO_DATA_SHA256:
    raise SystemExit(
        f"Construction annulée : SHA-256 incorrect pour {DINO_DATA_FILENAME}."
    )


EXCLUDED_RUNTIME_DIRS = {
    ".cache",
    "__pycache__",
    "output",
    "history",
    "projects",
    "experiments",
    "annotations",
    "logs",
    "sessions",
    "datasets",
    "runs",
    "checkpoints",
    "tensorboard",
    "versions",
}
EXCLUDED_RUNTIME_FILES = {
    "session_history.json",
    "events.jsonl",
    "experiments.json",
    "annotations.json",
    "active_model_versions.json",
}


def collect_tree(folder: str) -> list[tuple[str, str]]:
    """Collecte les ressources statiques en excluant toute donnée de travail."""
    root = os.path.join(ROOT, folder)
    if not os.path.isdir(root):
        raise SystemExit(f"Dossier requis absent : {root}")

    collected: list[tuple[str, str]] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(
            name for name in dirs
            if name.casefold() not in EXCLUDED_RUNTIME_DIRS
        )
        for filename in sorted(files):
            if filename.casefold() in EXCLUDED_RUNTIME_FILES:
                continue
            if filename.lower().endswith((".log", ".jsonl", ".db", ".sqlite", ".sqlite3", ".tmp")):
                continue
            source = os.path.join(base, filename)
            destination = os.path.relpath(base, ROOT)
            collected.append((source, destination))
    return collected


def collect_model_assets() -> list[tuple[str, str]]:
    """Collecte exclusivement la liste blanche des ressources de modèles."""
    return [
        (
            os.path.join(MODELS_DIR, filename),
            os.path.join("models", os.path.dirname(filename).replace("/", os.sep)),
        )
        for filename in BUNDLED_MODEL_FILES
    ]


datas = collect_tree("assets") + collect_model_assets() + collect_tree("docs")
binaries: list[tuple[str, str]] = []
hiddenimports = [
    "PySide6.QtSvg",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "cryptography",
    "psutil",
    "qrcode",
    "fpdf",
    "imagehash",
    "joblib",
    "pyngrok",
]

# Dépendances chargées dynamiquement ou contenant des ressources natives.
for package in ("onnxruntime", "supervision", "trackers", "sklearn", "pyngrok"):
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
    # L'application livrée est une édition d'inférence ONNX.
    # Les frameworks d'entraînement ne sont pas embarqués dans cet EXE.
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
    # Le code runtime et les ressources restent sous dist/VisionLab/,
    # conformément aux chemins utilisés par ModelManager et Inno Setup.
    contents_directory=".",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="VisionLab",
)
