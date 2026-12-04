"""Per-stem control row: name, mute/solo, volume, waveform."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from bandlizer.ui.waveform import WaveformView

STEM_COLORS = {
    "drums": QColor(239, 83, 80),
    "bass": QColor(171, 71, 188),
    "vocals": QColor(255, 202, 40),
    "other": QColor(66, 165, 245),
    "guitar": QColor(102, 187, 106),
    "piano": QColor(38, 198, 218),
}
FALLBACK_COLORS = [QColor(255, 138, 101), QColor(141, 110, 99), QColor(120, 144, 156)]


def color_for(name: str, index: int) -> QColor:
    return STEM_COLORS.get(name, FALLBACK_COLORS[index % len(FALLBACK_COLORS)])


class TrackStrip(QFrame):
    muteToggled = Signal(int, bool)
    soloToggled = Signal(int, bool)
    volumeChanged = Signal(int, float)
    seekRequested = Signal(float)

    def __init__(self, index: int, name: str, peaks: np.ndarray, reference: float | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.index = index
        self.name = name
        color = color_for(name, index)
        self.setObjectName("TrackStrip")
        self.setFrameShape(QFrame.Shape.StyledPanel)

        title = QLabel(name.capitalize())
        title.setStyleSheet(f"font-weight: 600; font-size: 13px; color: {color.name()};")

        self.mute_btn = QPushButton("M")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setToolTip("Mute")
        self.mute_btn.setObjectName("MuteButton")
        self.solo_btn = QPushButton("S")
        self.solo_btn.setCheckable(True)
        self.solo_btn.setToolTip("Solo")
        self.solo_btn.setObjectName("SoloButton")
        for b in (self.mute_btn, self.solo_btn):
            b.setFixedSize(30, 26)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 150)
        self.volume.setValue(100)
        self.volume.setFixedWidth(120)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.vol_label = QLabel("100%")
        self.vol_label.setFixedWidth(40)
        self.vol_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        buttons = QHBoxLayout()
        buttons.addWidget(self.mute_btn)
        buttons.addWidget(self.solo_btn)
        buttons.addStretch(1)
        vol_row = QHBoxLayout()
        vol_row.addWidget(self.volume)
        vol_row.addWidget(self.vol_label)

        left = QVBoxLayout()
        left.addWidget(title)
        left.addLayout(buttons)
        left.addLayout(vol_row)
        left_w = QWidget()
        left_w.setLayout(left)
        left_w.setFixedWidth(190)

        self.wave = WaveformView(color)
        self.wave.set_peaks(peaks, reference)

        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        row.addWidget(left_w)
        row.addWidget(self.wave, 1)

        self.mute_btn.toggled.connect(lambda on: self.muteToggled.emit(self.index, on))
        self.solo_btn.toggled.connect(lambda on: self.soloToggled.emit(self.index, on))
        self.volume.valueChanged.connect(self._on_volume)
        self.volume.mouseDoubleClickEvent = lambda _e: self.volume.setValue(100)
        self.wave.seekRequested.connect(self.seekRequested)

    def _on_volume(self, value: int) -> None:
        self.vol_label.setText(f"{value}%")
        self.volumeChanged.emit(self.index, value / 100.0)

    def set_audible(self, audible: bool) -> None:
        self.wave.set_dimmed(not audible)
