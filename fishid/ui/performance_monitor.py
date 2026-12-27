"""Indicateurs discrets des ressources, affichés dans la barre d'état."""
from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel

logger = logging.getLogger(__name__)


class PerformanceMonitor(QLabel):
    """Une ligne « CPU · RAM · GPU », masquée tant que la surveillance est désactivée."""

    def __init__(self, parent=None, interval_ms: int = 2000) -> None:
        super().__init__(parent)
        self._psutil = None
        self._torch = None
        self._enabled = False
        self._inference_latency_ms = None
        self._inference_fps = None
        self.setStyleSheet("padding:0 10px;color:#8A9BB5")
        self.timer = QTimer(self)
        self.timer.setInterval(max(1000, int(interval_ms)))
        self.timer.timeout.connect(self.update_metrics)
        self.hide()

    def apply(self, enabled: bool) -> None:
        """Applique le réglage enregistré (la case cochée vaut consentement)."""
        if enabled:
            self.start_monitoring(consent=True)
        else:
            self.stop_monitoring()

    def is_monitoring(self) -> bool:
        return self._enabled and self.timer.isActive()

    def start_monitoring(self, consent: bool = False) -> bool:
        if consent is not True:
            self.stop_monitoring()
            return False
        try:
            import psutil
            self._psutil = psutil
            psutil.cpu_percent(interval=None)  # la première mesure sert de référence
        except ImportError:
            self._psutil = None
        try:
            import torch
            self._torch = torch
        except (ImportError, OSError):
            self._torch = None
        self._enabled = True
        self.update_metrics()
        self.timer.start()
        self.show()
        return True

    def set_inference_metrics(self, latency_ms: float, fps: float) -> None:
        """Reçoit les mesures du pipeline sans lancer d'inférence supplémentaire."""
        try:
            latency = float(latency_ms)
            rate = float(fps)
        except (TypeError, ValueError):
            return
        if latency < 0 or rate < 0:
            return
        # Le pipeline peut émettre plusieurs mesures par seconde : le rendu
        # des ressources reste cadencé par le timer pour éviter les appels GPU
        # et psutil à chaque frame.
        self._inference_latency_ms = latency
        self._inference_fps = rate

    def stop_monitoring(self) -> None:
        self.timer.stop()
        self._enabled = False
        self.clear()
        self.hide()

    def update_metrics(self) -> None:
        if not self._enabled:
            return
        parts, details = [], []
        if self._psutil is None:
            parts.append("CPU/RAM indisponibles")
            details.append("Installez psutil : pip install psutil")
        else:
            try:
                memory = self._psutil.virtual_memory()
                parts.append(f"CPU {self._psutil.cpu_percent(interval=None):.0f} %")
                parts.append(f"RAM {memory.percent:.0f} %")
                details.append(f"RAM : {memory.used / 1024 ** 3:.1f} / {memory.total / 1024 ** 3:.1f} Go")
            except Exception:
                logger.exception("Lecture CPU/RAM impossible")
                parts.append("CPU/RAM indisponibles")
        try:
            if self._torch is not None and self._torch.cuda.is_available():
                try:
                    free_bytes, total_bytes = self._torch.cuda.mem_get_info(0)
                    used_bytes = total_bytes - free_bytes
                    parts.append(f"VRAM {used_bytes / 1024 ** 3:.1f}/{total_bytes / 1024 ** 3:.1f} Go")
                except Exception:
                    allocated = self._torch.cuda.memory_allocated(0)
                    total = self._torch.cuda.get_device_properties(0).total_memory
                    parts.append(f"GPU {allocated / 1024 ** 3:.1f}/{total / 1024 ** 3:.1f} Go")
                details.append("VRAM : mémoire utilisée par le périphérique CUDA ; les allocations ONNX peuvent varier selon le fournisseur.")
        except Exception:
            logger.exception("Lecture GPU impossible")
        if self._inference_latency_ms is not None:
            parts.append(f"Inférence {self._inference_latency_ms:.1f} ms")
            details.append(f"Débit moyen d'inférence : {self._inference_fps:.1f} FPS (fenêtre glissante de 30 frames)")
        self.setText("  ·  ".join(parts))
        self.setToolTip("\n".join(details))

    def closeEvent(self, event) -> None:
        self.stop_monitoring()
        super().closeEvent(event)
