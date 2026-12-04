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
    stem_tags: dict[str, list[str]] = field(default_factory=dict)
    extra: dict = field(default_factory=dict)


class SeparationService:
    def __init__(self, cache: StemCache | None = None, factory: SeparatorFactory | None = None,
                 tagger: object | None = None):
        self.cache = cache or StemCache()
        self._factory = factory or _default_factory
        self._tagger = tagger  # None = lazy InstrumentTagger, False = disabled
        self._separators: dict[tuple[str, str], Separator] = {}  # keep models warm between files

    def _get_tagger(self):
        if self._tagger is False:
            return None
        if self._tagger is None:
            from bandlizer.tagging import InstrumentTagger

            self._tagger = InstrumentTagger()
        return self._tagger

    def _tag_other_stem(
        self,
        names: list[str],
        stems: np.ndarray,
        sample_rate: int,
        device: str,
        report: ProgressCallback,
    ) -> dict[str, list[str]]:
        if "other" not in names:
            return {}
        tagger = self._get_tagger()
        if tagger is None:
            return {}
        try:
            report(None, "Identifying instruments in 'other' stem...")
            idx = names.index("other")
            tags = tagger.detect(stems[idx], sample_rate, device=device)
            return {"other": tags} if tags else {}
        except Exception:  # noqa: BLE001 - tagging is best-effort, never fail separation
            return {}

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
        hidden: bool = False,
        use_cache: bool = True,
    ) -> LoadedTrack:
        path = Path(path)
        report = progress or (lambda f, m: None)
        cancel = cancel or CancelToken()
        t0 = time.perf_counter()

        digest = ""
        if use_cache:
            report(None, "Hashing file...")
            digest = file_hash(path)
            cancel.raise_if_cancelled()

            if not force:
                hit = self.cache.lookup(digest, model)
                if hit is not None:
                    report(None, "Loading cached stems...")
                    cached = self.cache.load(hit)
                    self.cache.touch(hit)
                    stem_tags = cached.stem_tags
                    if not stem_tags and "other" in cached.names:
                        stem_tags = self._tag_other_stem(
                            cached.names, cached.stems, cached.sample_rate, device, report
                        )
                        if stem_tags:
                            self.cache.update_tags(hit, stem_tags)
                    report(1.0, "Loaded from cache")
                    return LoadedTrack(path, model, cached.names, cached.stems, cached.sample_rate,
                                       True, hit, time.perf_counter() - t0, stem_tags=stem_tags)

        report(None, f"Decoding {path.name}...")
        audio, sr = load_audio(path, target_sr=SAMPLE_RATE, channels=2)
        cancel.raise_if_cancelled()

        report(None, f"Loading model '{model}' (first run downloads weights)...")
        separator = self.get_separator(model, device)
        cancel.raise_if_cancelled()

        result = separator.separate(audio, sr, progress=report, cancel=cancel)
        cancel.raise_if_cancelled()

        stem_tags = self._tag_other_stem(result.names, result.stems, result.sample_rate, device, report)
        cancel.raise_if_cancelled()

        entry = Path()
        if use_cache:
            report(None, "Saving stems to cache...")
            entry = self.cache.store(digest, model, result.names, result.stems, result.sample_rate,
                                     source_name=path.name, stem_tags=stem_tags, hidden=hidden)
        report(1.0, "Separation complete")
        return LoadedTrack(path, model, result.names, result.stems, result.sample_rate, False,
                           entry, time.perf_counter() - t0,
                           device=getattr(separator, "device_name", ""),
                           stem_tags=stem_tags)

    def load_cached(self, entry: CacheEntry, progress: ProgressCallback | None = None,
                    device: str = "auto") -> LoadedTrack:
        """Load an already-cached separation directly without needing the original MP3."""
        report = progress or (lambda f, m: None)
        t0 = time.perf_counter()
        report(None, f"Loading {entry.source_name} from cache...")
        cached = self.cache.load(entry.directory)
        self.cache.touch(entry.directory)
        stem_tags = cached.stem_tags
        if not stem_tags and "other" in cached.names:
            stem_tags = self._tag_other_stem(cached.names, cached.stems, cached.sample_rate, device, report)
            if stem_tags:
                self.cache.update_tags(entry.directory, stem_tags)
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
            stem_tags=stem_tags,
        )
