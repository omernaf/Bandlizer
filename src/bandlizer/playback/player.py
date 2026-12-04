"""Real-time playback of a :class:`Mixer` through a sounddevice output stream."""

from __future__ import annotations

import threading
from typing import Callable

import numpy as np

from bandlizer.playback.mixer import Mixer

try:  # PortAudio may be missing on exotic systems; keep the app importable.
    import sounddevice as sd
except (OSError, ImportError) as exc:  # pragma: no cover
    sd = None
    _SD_ERROR = exc
else:
    _SD_ERROR = None


class Player:
    """Transport (play/pause/stop/seek) around a Mixer.

    The output stream runs continuously while a mixer is loaded and emits
    silence when paused; this avoids PortAudio stop/start latency and lets
    pause fade out cleanly. The audio callback only touches the mixer (which
    is lock-protected); the UI polls :attr:`position_seconds`.
    """

    BLOCKSIZE = 1024

    def __init__(self, on_finished: Callable[[], None] | None = None):
        self.mixer: Mixer | None = None
        self._stream = None
        self._playing = False
        self._fade_out = False
        self._on_finished = on_finished
        self._lock = threading.Lock()

    # ----- lifecycle ----------------------------------------------------
    @staticmethod
    def available() -> tuple[bool, str]:
        if sd is None:
            return False, f"Audio output unavailable: {_SD_ERROR}"
        return True, ""

    def load(self, mixer: Mixer) -> None:
        self.close()
        self.mixer = mixer
        if sd is None:
            return
        self._stream = sd.OutputStream(
            samplerate=mixer.sample_rate,
            channels=mixer.channels,
            dtype="float32",
            blocksize=self.BLOCKSIZE,
            latency="low",
            callback=self._callback,
        )
        self._stream.start()

    def close(self) -> None:
        with self._lock:
            self._playing = False
            stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

    # ----- transport ----------------------------------------------------
    @property
    def playing(self) -> bool:
        return self._playing

    def play(self) -> None:
        if self.mixer is None:
            return
        if self.mixer.position >= self.mixer.n_frames:
            self.mixer.seek(0)
        with self._lock:
            self._fade_out = False
            self._playing = True

    def pause(self) -> None:
        with self._lock:
            if self._playing:
                self._fade_out = True  # callback renders one faded block
            self._playing = False

    def toggle(self) -> None:
        self.pause() if self._playing else self.play()

    def stop(self) -> None:
        self.pause()
        if self.mixer is not None:
            self.mixer.seek(0)

    def seek_seconds(self, seconds: float) -> None:
        if self.mixer is not None:
            self.mixer.seek_seconds(seconds)

    @property
    def position_seconds(self) -> float:
        if self.mixer is None:
            return 0.0
        return self.mixer.position / self.mixer.sample_rate

    @property
    def duration(self) -> float:
        return self.mixer.duration if self.mixer else 0.0

    # ----- audio thread -------------------------------------------------
    def _callback(self, outdata: np.ndarray, frames: int, time_info, status) -> None:
        mixer = self.mixer
        if mixer is None:
            outdata.fill(0)
            return
        if not self._playing:
            if self._fade_out:
                # short fade so pausing doesn't click; playhead isn't advanced
                self._fade_out = False
                block, _ = mixer.render(frames, advance=False)
                outdata[:] = block * np.linspace(1.0, 0.0, frames, dtype=np.float32)[:, None]
            else:
                outdata.fill(0)
            return
        block, finished = mixer.render(frames)
        outdata[:] = block
        if finished:
            self._playing = False
            if self._on_finished is not None:
                self._on_finished()
