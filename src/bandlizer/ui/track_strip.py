"""Per-stem control row: colored accent, name, mute/solo, volume, waveform."""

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
    "drums": QColor("#f43f5e"),
    "bass": QColor("#a855f7"),
    "vocals": QColor("#fbbf24"),
    "muffled vocals": QColor("#fb923c"),
    "other": QColor("#38bdf8"),
    "guitar": QColor("#34d399"),
    "piano": QColor("#22d3ee"),
}
FALLBACK_COLORS = [QColor("#fb923c"), QColor("#c084fc"), QColor("#94a3b8")]


def color_for(name: str, index: int) -> QColor:
    return STEM_COLORS.get(name, FALLBACK_COLORS[index % len(FALLBACK_COLORS)])


class TrackStrip(QFrame):
    muteToggled = Signal(int, bool)
    soloRequested = Signal(int)
    volumeChanged = Signal(int, float)
    seekRequested = Signal(float)

    def __init__(self, index: int, name: str, peaks: np.ndarray, reference: float | None = None,
                 tags: list[str] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.index = index
        self.name = name
        color = color_for(name, index)
        self.setObjectName("TrackStrip")
        self.setMinimumHeight(82)

        # Colored left accent bar
        accent = QFrame()
        accent.setFixedWidth(4)
        accent.setStyleSheet(f"background: {color.name()}; border-radius: 2px;")

        # Top row: stem name + shortcut hint
        title = QLabel(name.capitalize())
        title.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {color.name()};")

        key_hint = QLabel(f"#{index + 1}")
        key_hint.setStyleSheet("font-size: 10px; color: #5b6378; font-weight: 600;")
        key_hint.setToolTip(f"Press {index + 1} to mute, Shift+{index + 1} to solo")

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.addWidget(title)
        hdr.addStretch(1)
        if index < 9:
            hdr.addWidget(key_hint)

        # Controls row: M, S, volume slider, %
        self.mute_btn = QPushButton("M")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setToolTip(f"Mute ({index + 1})" if index < 9 else "Mute")
        self.mute_btn.setObjectName("MuteButton")
        self.mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.solo_btn = QPushButton("S")
        self.solo_btn.setCheckable(False)
        self.solo_btn.setToolTip(
            f"Solo — mute all other tracks (Shift+{index + 1})" if index < 9
            else "Solo — mute all other tracks"
        )
        self.solo_btn.setObjectName("SoloButton")
        self.solo_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        for b in (self.mute_btn, self.solo_btn):
            b.setFixedSize(28, 26)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 150)
        self.volume.setValue(100)
        self.volume.setMinimumWidth(88)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.setToolTip("Double-click to reset to 100%")

        self.vol_label = QLabel("100%")
        self.vol_label.setFixedWidth(38)
        self.vol_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.vol_label.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11px; color: #8b93a7;'
        )

        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(6)
        ctrl_row.addWidget(self.mute_btn)
        ctrl_row.addWidget(self.solo_btn)
        ctrl_row.addSpacing(4)
        ctrl_row.addWidget(self.volume, 1)
        ctrl_row.addWidget(self.vol_label)

        left = QVBoxLayout()
        left.setContentsMargins(0, 4, 0, 4)
        left.setSpacing(6 if tags else 8)
        left.addLayout(hdr)
        if tags:
            tag_text = " · ".join(tags)
            tags_lbl = QLabel(tag_text)
            tags_lbl.setStyleSheet("font-size: 11px; color: #8b93a7;")
            tags_lbl.setWordWrap(True)
            tags_lbl.setToolTip(f"Detected in {name}: {', '.join(tags)}")
            left.addWidget(tags_lbl)
        left.addLayout(ctrl_row)
        left_w = QWidget()
        left_w.setLayout(left)
        left_w.setFixedWidth(220)

        self.wave = WaveformView(color)
        self.wave.set_peaks(peaks, reference)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(12)
        row.addWidget(accent)
        row.addWidget(left_w)
        row.addWidget(self.wave, 1)

        self.mute_btn.toggled.connect(lambda on: self.muteToggled.emit(self.index, on))
        self.solo_btn.clicked.connect(lambda: self.soloRequested.emit(self.index))
        self.volume.valueChanged.connect(self._on_volume)
        self.volume.mouseDoubleClickEvent = lambda _e: self.volume.setValue(100)
        self.wave.seekRequested.connect(self.seekRequested)

    def _on_volume(self, value: int) -> None:
        self.vol_label.setText(f"{value}%")
        self.volumeChanged.emit(self.index, value / 100.0)

    def set_audible(self, audible: bool) -> None:
        self.wave.set_dimmed(not audible)

    def reset(self) -> None:
        self.mute_btn.setChecked(False)
        self.volume.setValue(100)
