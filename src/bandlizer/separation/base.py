"""Separator interface shared by all separation backends."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Protocol

import numpy as np

# progress(fraction in [0,1] or None for indeterminate, status message)
ProgressCallback = Callable[[float | None, str], None]


class SeparationCancelled(Exception):
    """Raised inside a backend when the user cancels."""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise SeparationCancelled()


@dataclass
class SeparationResult:
    names: list[str]
    stems: np.ndarray  # (n_stems, frames, channels) float32
    sample_rate: int


class Separator(Protocol):
    sample_rate: int

    def separate(
        self,
        audio: np.ndarray,
        sample_rate: int,
        progress: ProgressCallback | None = None,
        cancel: CancelToken | None = None,
    ) -> SeparationResult:
        """Separate ``(frames, channels)`` float32 audio into stems."""
        ...
