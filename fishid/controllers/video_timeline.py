"""Barre de progression : une seule source (le lecteur), une seule unité (la milliseconde)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QStyle


def _clock(ms: int) -> str:
    minutes, seconds = divmod(max(0, ms) // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


def frame_to_milliseconds(frame_index: int, fps: float) -> int:
    """Convertit un index de frame en timestamp, sans troncature cumulative."""
    rate = float(fps)
    if rate <= 0:
        raise ValueError("La fréquence d'images doit être strictement positive.")
    return max(0, int(round(max(0, int(frame_index)) * 1000.0 / rate)))


def milliseconds_to_frame(position_ms: int, fps: float) -> int:
    """Retourne la frame la plus proche du timestamp demandé."""
    rate = float(fps)
    if rate <= 0:
        raise ValueError("La fréquence d'images doit être strictement positive.")
    return max(0, int(round(max(0, int(position_ms)) * rate / 1000.0)))


def _pause_playback_for_frame_step(handler) -> bool:
    """Suspend la lecture avant une inspection image par image."""
    if not bool(getattr(handler, "is_playing", False)):
        return True
    pause = getattr(handler, "pause_processing", None)
    return bool(callable(pause) and pause())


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
        self.handler.seek_position_ms(position_ms)
        self.slider.setValue(position_ms)
        self._show(position_ms)

    def jump(self, delta_ms: int) -> None:
        self.seek(self.player.position() + delta_ms)

    def step_frame(self, delta: int) -> None:
        """Avance ou recule d'une frame, uniquement sur un fichier vidéo."""
        if not self._is_file() or not self.slider.isEnabled():
            return
        # Une inspection image par image doit être stable : suspendre d'abord
        # le pipeline et conserver la session afin que la lecture ne reparte
        # pas automatiquement après le déplacement.
        was_playing = bool(getattr(self.handler, "is_playing", False))
        if not _pause_playback_for_frame_step(self.handler):
            return
        if was_playing:
            window = self.slider.window()
            controls = getattr(window, "player_controls", None)
            if controls is not None:
                controls.update_play_pause_icon()
        fps = float(self.handler.fps or 0.0)
        if fps <= 0:
            return
        total_frames = int(getattr(self.handler.video_reader_file, "total_frames", 0) or 0)
        reader = self.handler.video_reader_file
        current = int(getattr(reader, "current_frame_idx", milliseconds_to_frame(self.player.position(), fps)))
        target = max(0, current + int(delta))
        if total_frames > 0:
            target = min(target, total_frames - 1)
        if self.handler.seek_frame(target):
            position_ms = frame_to_milliseconds(target, fps)
            self.slider.setValue(position_ms)
            self._show(position_ms)

    def eventFilter(self, watched, event) -> bool:
        # Un clic place la poignée sous le curseur ; Qt gère ensuite le glissement.
        if (event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton
                and self.slider.isEnabled()):
            value = QStyle.sliderValueFromPosition(
                0, self.slider.maximum(), int(event.position().x()) - 7, self.slider.width() - 14)
            self.slider.setValue(value)
        return False
