"""Barre de progression : une seule source (le lecteur), une seule unité (la milliseconde)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QStyle


def _clock(ms: int) -> str:
    minutes, seconds = divmod(max(0, ms) // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


class VideoTimeline(QObject):
    def __init__(self, slider, label, handler) -> None:
        super().__init__(slider)
        self.slider, self.label, self.handler = slider, label, handler
        self.player = handler.video_reader_file.player
        slider.setTracking(True)
        slider.installEventFilter(self)
        slider.sliderMoved.connect(self._show)          # aperçu du temps pendant le glissement
        slider.sliderReleased.connect(lambda: self.seek(slider.value()))
        self.player.durationChanged.connect(lambda _: self.sync_range())
        self.player.positionChanged.connect(self._follow)
        handler.video_opened.connect(lambda *_: self.sync_range())
        handler.progress_updated.connect(lambda *_: self._follow(self.player.position()))

    def _is_file(self) -> bool:
        return self.handler.current_reader is self.handler.video_reader_file

    def sync_range(self) -> None:
        duration = self.player.duration() if self._is_file() else 0
        self.slider.setRange(0, max(0, duration))
        self.slider.setSingleStep(1000)
        self.slider.setPageStep(5000)
        self.slider.setEnabled(duration > 0)
        self.label.setEnabled(duration > 0)
        self._show(self.slider.value())

    def _follow(self, position: int) -> None:
        if self._is_file() and not self.slider.isSliderDown():
            self.slider.setValue(position)
            self._show(position)

    def _show(self, position: int) -> None:
        self.label.setText(f"{_clock(position)} / {_clock(self.slider.maximum())}")

    def seek(self, position_ms: int) -> None:
        if not self._is_file():
            return
        position_ms = max(0, min(position_ms, self.slider.maximum()))
        self.handler.seek(round(position_ms / 1000 * max(self.handler.fps, 1.0)))
        self.slider.setValue(position_ms)
        self._show(position_ms)

    def jump(self, delta_ms: int) -> None:
        self.seek(self.player.position() + delta_ms)

    def eventFilter(self, watched, event) -> bool:
        # Un clic place la poignée sous le curseur ; Qt gère ensuite le glissement.
        if (event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton
                and self.slider.isEnabled()):
            value = QStyle.sliderValueFromPosition(
                0, self.slider.maximum(), int(event.position().x()) - 7, self.slider.width() - 14)
            self.slider.setValue(value)
        return False
