"""Indicateurs système non bloquants pour le diagnostic des performances."""
from __future__ import annotations
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel


class PerformanceMonitor(QLabel):
    def __init__(self, parent=None, interval_ms=2500):
        super().__init__(parent)
        self.setObjectName("performanceMonitor")
        self.setToolTip("Charge CPU/RAM et mémoire GPU si PyTorch/CUDA sont disponibles.")
        self.setStyleSheet("color:#8FA6C0;padding:0 8px;font-size:10px;")
        self._psutil = None
        self._torch = None
        try:
            import psutil
            self._psutil = psutil
        except Exception:
            pass
        try:
            import torch
            self._torch = torch
        except Exception:
            pass
        self.timer = QTimer(self)
        self.timer.setInterval(interval_ms)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def refresh(self):
        parts=[]
        if self._psutil:
            try:
                cpu=self._psutil.cpu_percent(interval=None)
                mem=self._psutil.virtual_memory().percent
                parts.extend([f"CPU {cpu:.0f}%", f"RAM {mem:.0f}%"])
            except Exception:
                pass
        if self._torch is not None:
            try:
                if self._torch.cuda.is_available():
                    used=self._torch.cuda.memory_allocated()/1024**3
                    total=self._torch.cuda.get_device_properties(0).total_memory/1024**3
                    parts.append(f"GPU {used:.1f}/{total:.1f} Go")
                else:
                    parts.append("GPU non disponible")
            except Exception:
                parts.append("GPU —")
        self.setText("  ·  ".join(parts) if parts else "Monitoring système indisponible")
