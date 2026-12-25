# fishid/utils.py
import sys, os
from PySide6.QtCore import Qt, QFile
from PySide6.QtGui import QPixmap, QIcon, QPainter, QColor
from PySide6.QtSvg import QSvgRenderer

def resource_path(relative_path):
    try:
        base = sys._MEIPASS
    except AttributeError:
        base = os.path.abspath(".")
    return os.path.join(base, relative_path)

def installed_path(relative_path):
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), relative_path)
    else:
        return os.path.join(os.path.abspath("."), relative_path)

def find_asset_path(subpath):
    # 1. Dossier installé (Inno Setup)
    if getattr(sys, 'frozen', False):
        path = os.path.join(os.path.dirname(sys.executable), subpath)
        if os.path.exists(path):
            return path
        path = resource_path(subpath)
        if os.path.exists(path):
            return path
    else:
        path = resource_path(subpath)
        if os.path.exists(path):
            return path
    return None

def load_svg_icon(name: str, color: QColor = QColor("#FFFFFF"), size: int = 24) -> QIcon:
    svg_path = find_asset_path(f"assets/icons/{name}")
    if svg_path is None:
        return QIcon()
    file = QFile(svg_path)
    if file.open(QFile.ReadOnly):
        data = file.readAll()
        renderer = QSvgRenderer(data)
        if renderer.isValid():
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            image = pixmap.toImage()
            for y in range(image.height()):
                for x in range(image.width()):
                    pixel = image.pixelColor(x, y)
                    if pixel.alpha() > 0:
                        image.setPixelColor(x, y, color)
            return QIcon(QPixmap.fromImage(image))
    return QIcon()

def load_app_icon(name="logos/icon.png") -> QIcon:
    """Icône application multi‑taille (16…256 px)."""
    path = find_asset_path(f"assets/{name}")
    if path is None:
        return QIcon()
    icon = QIcon()
    pix = QPixmap(path)
    if pix.isNull():
        return QIcon()
    for size in [1024]:
        icon.addPixmap(pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return icon

def add_logo_to_dialog(dialog):
    dialog.setWindowIcon(load_app_icon())