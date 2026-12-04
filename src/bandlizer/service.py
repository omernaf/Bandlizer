"""Separation pipeline shared by the GUI and the CLI.

``process()`` = hash file -> cache lookup -> (decode -> separate -> store) -> load.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from bandlizer.audio_io import load_audio
from bandlizer.cache import CacheEntry, StemCache, file_hash
from bandlizer.config import SAMPLE_RATE
from bandlizer.separation.base import CancelToken, ProgressCallback, Separator

SeparatorFactory = Callable[[str, str], Separator]


def _default_factory(model: str, device: str) -> Separator:
    from bandlizer.separation.demucs_backend import DemucsSeparator  # heavy import (torch)

    return DemucsSeparator(model, device)


@dataclass
class LoadedTrack:
    source: Path
    model: str
    names: list[str]
    stems: np.ndarray  # (n_stems, frames, channels)
    sample_rate: int
    from_cache: bool
    cache_dir: Path
    elapsed: float = 0.0
    device: str = ""
    extra: dict = field(default_factory=dict)


class SeparationService:
    def __init__(self, cache: StemCache | None = None, factory: SeparatorFactory | None = None):
        self.cache = cache or StemCache()
        self._factory = factory or _default_factory
        self._separators: dict[tuple[str, str], Separator] = {}  # keep models warm between files

    def get_separator(self, model: str, device: str) -> Separator:
        key = (model, device)
        if key not in self._separators:
            self._separators.clear()  # only one model resident at a time (VRAM)
            self._separators[key] = self._factory(model, device)
        return self._separators[key]

    def process(
        self,
        path: str | Path,
        model: str,
        device: str = "auto",
        progress: ProgressCallback | None = None,
        cancel: CancelToken | None = None,
        force: bool = False,
    ) -> LoadedTrack:
        path = Path(path)
        report = progress or (lambda f, m: None)
        cancel = cancel or CancelToken()
        t0 = time.perf_counter()

        report(None, "Hashing file...")
        digest = file_hash(path)
        cancel.raise_if_cancelled()

        if not force:
            hit = self.cache.lookup(digest, model)
            if hit is not None:
                report(None, "Loading cached stems...")
                cached = self.cache.load(hit)
                report(1.0, "Loaded from cache")
                return LoadedTrack(path, model, cached.names, cached.stems, cached.sample_rate,
                                   True, hit, time.perf_counter() - t0)

        report(None, f"Decoding {path.name}...")
        audio, sr = load_audio(path, target_sr=SAMPLE_RATE, channels=2)
        cancel.raise_if_cancelled()

        report(None, f"Loading model '{model}' (first run downloads weights)...")
        separator = self.get_separator(model, device)
        cancel.raise_if_cancelled()

        result = separator.separate(audio, sr, progress=report, cancel=cancel)
        cancel.raise_if_cancelled()

        report(None, "Saving stems to cache...")
        entry = self.cache.store(digest, model, result.names, result.stems, result.sample_rate,
                                 source_name=path.name)
        report(1.0, "Separation complete")
        return LoadedTrack(path, model, result.names, result.stems, result.sample_rate, False,
                           entry, time.perf_counter() - t0,
                           device=getattr(separator, "device_name", ""))

    def load_cached(self, entry: CacheEntry, progress: ProgressCallback | None = None) -> LoadedTrack:
        """Load an already-cached separation directly without needing the original MP3."""
        report = progress or (lambda f, m: None)
        t0 = time.perf_counter()
        report(None, f"Loading {entry.source_name} from cache...")
        cached = self.cache.load(entry.directory)
        report(1.0, "Loaded from cache")
        return LoadedTrack(
            source=Path(entry.source_name),
            model=entry.model,
            names=cached.names,
            stems=cached.stems,
            sample_rate=cached.sample_rate,
            from_cache=True,
            cache_dir=entry.directory,
            elapsed=time.perf_counter() - t0,
        )
