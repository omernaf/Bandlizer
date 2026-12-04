"""Sample-accurate multi-stem mixer.

All stems share one playhead (``position``), so they are always in perfect
sample sync. The mixer is pure numpy and independent of any audio device,
which keeps it unit-testable; :mod:`bandlizer.playback.player` drives it
from a real-time sounddevice callback.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np


@dataclass
class TrackState:
    name: str
    volume: float = 1.0
    muted: bool = False
    soloed: bool = False


class Mixer:
    def __init__(self, stems: np.ndarray, names: list[str], sample_rate: int):
        if stems.ndim != 3:
            raise ValueError("stems must be shaped (n_stems, frames, channels)")
        if len(names) != stems.shape[0]:
            raise ValueError("names/stems length mismatch")
        self.stems = np.ascontiguousarray(stems, dtype=np.float32)
        self.sample_rate = sample_rate
        self.tracks = [TrackState(n) for n in names]
        self.master = 1.0
        self.position = 0
        self._lock = threading.Lock()
        # gains actually applied during the previous block (for click-free ramps)
        self._last_gains = self.target_gains()

    # ----- properties -------------------------------------------------
    @property
    def n_frames(self) -> int:
        return self.stems.shape[1]

    @property
    def channels(self) -> int:
        return self.stems.shape[2]

    @property
    def duration(self) -> float:
        return self.n_frames / self.sample_rate

    # ----- controls (thread-safe) ---------------------------------------
    def set_volume(self, idx: int, volume: float) -> None:
        with self._lock:
            self.tracks[idx].volume = float(max(0.0, volume))

    def set_muted(self, idx: int, muted: bool) -> None:
        with self._lock:
            self.tracks[idx].muted = bool(muted)

    def set_soloed(self, idx: int, soloed: bool) -> None:
        with self._lock:
            self.tracks[idx].soloed = bool(soloed)

    def set_master(self, volume: float) -> None:
        with self._lock:
            self.master = float(max(0.0, volume))

    def seek(self, frame: int) -> None:
        with self._lock:
            self.position = int(min(max(0, frame), self.n_frames))

    def seek_seconds(self, seconds: float) -> None:
        self.seek(int(round(seconds * self.sample_rate)))

    # ----- mixing -------------------------------------------------------
    def target_gains(self) -> np.ndarray:
        """Effective per-track gains after applying mute/solo rules."""
        any_solo = any(t.soloed for t in self.tracks)
        g = [
            0.0 if t.muted or (any_solo and not t.soloed) else t.volume
            for t in self.tracks
        ]
        return np.asarray(g, dtype=np.float32)

    def render(self, n: int, advance: bool = True) -> tuple[np.ndarray, bool]:
        """Render ``n`` frames from the current position.

        Returns ``(block, finished)``; ``block`` is always ``(n, channels)``
        (zero padded past the end) and ``finished`` is True once the end of
        the material is reached.
        """
        with self._lock:
            start = self.position
            end = min(start + n, self.n_frames)
            count = end - start
            gains = self.target_gains() * self.master
            prev = self._last_gains
            self._last_gains = gains
            if advance:
                self.position = end
        out = np.zeros((n, self.channels), dtype=np.float32)
        if count > 0:
            seg = self.stems[:, start:end, :]  # (S, count, C)
            if np.array_equal(prev, gains):
                out[:count] = np.tensordot(gains, seg, axes=(0, 0))
            else:
                # linear gain ramp across the block avoids zipper noise/clicks
                ramp = np.linspace(0.0, 1.0, count, dtype=np.float32)[None, :]
                g = prev[:, None] + (gains - prev)[:, None] * ramp  # (S, count)
                out[:count] = np.einsum("sf,sfc->fc", g, seg)
            # gentle soft clip only when needed
            peak = np.abs(out[:count]).max(initial=0.0)
            if peak > 1.0:
                np.tanh(out[:count], out=out[:count])
        return out, end >= self.n_frames

    def mixdown(self) -> np.ndarray:
        """Full-length mix honoring the current mute/solo/volume settings."""
        with self._lock:
            gains = self.target_gains() * self.master
        mix = np.tensordot(gains, self.stems, axes=(0, 0))
        peak = np.abs(mix).max(initial=0.0)
        if peak > 1.0:
            mix /= peak
        return mix.astype(np.float32)
