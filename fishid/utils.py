"""Utilitaires de résolution et de chargement des ressources de Vision Lab."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QFile, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


def application_root() -> Path:
    """Retourne la racine du projet ou le dossier de l'application installée."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def resource_path(relative_path: str | os.PathLike[str]) -> str:
    """Résout une ressource embarquée par PyInstaller ou présente dans le projet."""
    relative = Path(relative_path)

    if relative.is_absolute():
        return str(relative)

    candidates: list[Path] = []

    # PyInstaller peut placer les données dans _internal (one-dir récent)
    # ou directement dans _MEIPASS selon la configuration de construction.
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / relative)

    candidates.append(application_root() / relative)

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)

    # Conserver un chemin déterministe pour les diagnostics des appelants.
    return str(candidates[0] if candidates else application_root() / relative)


def installed_path(relative_path: str | os.PathLike[str]) -> str:
    """Résout un chemin destiné à être placé à côté de l'exécutable."""
    return str(application_root() / Path(relative_path))


def find_asset_path(subpath: str | os.PathLike[str]) -> Optional[str]:
    """Recherche un fichier d'interface dans les emplacements supportés."""
    relative = Path(subpath)
    if relative.is_absolute():
        return str(relative) if relative.is_file() else None

    candidates: list[Path] = []

    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / relative)

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / relative)

    candidates.append(application_root() / relative)

    seen: set[str] = set()
    for candidate in candidates:
        normalized = str(candidate.resolve())
        if normalized in seen:
            continue
        seen.add(normalized)
        if Path(normalized).is_file():
            return normalized

    return None


def load_svg_icon(
    name: str,
    color: QColor | str = QColor("#FFFFFF"),
    size: int = 24,
) -> QIcon:
    """Charge une icône SVG et applique une teinte monochrome."""
    if size <= 0:
        raise ValueError("La taille d'une icône doit être strictement positive.")

    svg_path = find_asset_path(Path("assets") / "icons" / name)
    if svg_path is None:
        return QIcon()

    renderer = QSvgRenderer(svg_path)
    if not renderer.isValid():
        return QIcon()

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    try:
        renderer.render(painter)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), QColor(color))
    finally:
        painter.end()

    return QIcon(pixmap)


def load_app_icon(name: str = "logos/icon.png") -> QIcon:
    """Charge l'icône de l'application avec plusieurs résolutions."""
    path = find_asset_path(Path("assets") / name)
    if path is None:
        return QIcon()

    source = QPixmap(path)
    if source.isNull():
        return QIcon()

    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        scaled = source.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        icon.addPixmap(scaled)

    return icon


def add_logo_to_dialog(dialog) -> None:
    """Applique l'icône Vision Lab à une boîte de dialogue."""
    dialog.setWindowIcon(load_app_icon())
