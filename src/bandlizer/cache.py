"""Local on-disk cache of separated stems.

Layout::

    <cache_dir>/<sha256[:20]>_<model>/
        manifest.json
        drums.flac  bass.flac  ...

Keys are derived from the *content* of the input file, so renaming/moving the
file still hits the cache, while a modified file triggers a new separation.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from bandlizer import __version__
from bandlizer.config import cache_dir

MANIFEST = "manifest.json"
STEM_EXT = "flac"
MAX_CACHED_TRACKS = 5
_LEGACY_PREVIEW_NAME_RE = re.compile(r"^(?:[0-9a-f]{20}|[A-Za-z0-9]{22})\.mp3$")


def file_hash(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


@dataclass
class CachedStems:
    names: list[str]
    stems: np.ndarray  # (n_stems, frames, channels) float32
    sample_rate: int
    directory: Path
    stem_tags: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class CacheEntry:
    directory: Path
    source_name: str
    model: str
    stems: list[str]
    sample_rate: int
    frames: int
    created: str
    sha256: str = ""

    @property
    def duration(self) -> float:
        return self.frames / self.sample_rate if self.sample_rate else 0.0


class StemCache:
    def __init__(self, root: Path | None = None, max_entries: int = MAX_CACHED_TRACKS):
        self.root = Path(root) if root else cache_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_entries = max_entries

    def entry_dir(self, digest: str, model: str) -> Path:
        return self.root / f"{digest[:20]}_{model}"

    def lookup(self, digest: str, model: str) -> Path | None:
        d = self.entry_dir(digest, model)
        manifest = d / MANIFEST
        if not manifest.is_file():
            return None
        try:
            meta = json.loads(manifest.read_text("utf-8"))
            if all((d / f"{n}.{STEM_EXT}").is_file() for n in meta["stems"]):
                return d
        except (OSError, ValueError, KeyError):
            pass
        return None

    def load(self, directory: Path) -> CachedStems:
        meta = json.loads((directory / MANIFEST).read_text("utf-8"))
        arrays = []
        sr = meta["sample_rate"]
        for name in meta["stems"]:
            data, file_sr = sf.read(str(directory / f"{name}.{STEM_EXT}"), dtype="float32", always_2d=True)
            if file_sr != sr:
                raise ValueError(f"Sample-rate mismatch in cache entry {directory}")
            arrays.append(data)
        frames = min(a.shape[0] for a in arrays)
        stems = np.stack([a[:frames] for a in arrays])
        raw_tags = meta.get("stem_tags") or {}
        stem_tags = {str(k): [str(x) for x in v] for k, v in raw_tags.items() if isinstance(v, list)}
        return CachedStems(list(meta["stems"]), np.ascontiguousarray(stems), sr, directory, stem_tags)

    def store(
        self,
        digest: str,
        model: str,
        names: list[str],
        stems: np.ndarray,
        sample_rate: int,
        source_name: str = "",
        stem_tags: dict[str, list[str]] | None = None,
        hidden: bool = False,
    ) -> Path:
        """Atomically write a cache entry (written to a temp dir, then renamed)."""
        final = self.entry_dir(digest, model)
        tmp = final.with_name(final.name + f".tmp{int(time.time() * 1000)}")
        tmp.mkdir(parents=True)
        try:
            for name, data in zip(names, stems):
                # 24-bit FLAC: lossless enough for stems, ~half the size of float WAV.
                sf.write(str(tmp / f"{name}.{STEM_EXT}"), np.clip(data, -1, 1), sample_rate,
                         format="FLAC", subtype="PCM_24")
            meta = {
                "stems": names,
                "sample_rate": sample_rate,
                "model": model,
                "sha256": digest,
                "source_name": source_name,
                "frames": int(stems.shape[1]),
                "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "bandlizer_version": __version__,
                "stem_tags": stem_tags or {},
                "hidden": bool(hidden),
            }
            (tmp / MANIFEST).write_text(json.dumps(meta, indent=2), "utf-8")
            if final.exists():
                shutil.rmtree(final)
            tmp.rename(final)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        if not hidden:
            self.prune()
        return final

    def touch(self, directory: Path) -> None:
        """Mark a cache entry as most-recently-used so LRU pruning keeps it."""
        manifest = directory / MANIFEST
        if manifest.is_file():
            try:
                os.utime(manifest, None)
            except OSError:
                pass

    def remove(self, directory: Path) -> None:
        """Delete a single cache entry directory if it exists."""
        if directory and directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)

    def prune(self, max_entries: int | None = None) -> list[Path]:
        """Keep only the ``max_entries`` most recent regular tracks and purge hidden/Bandle entries."""
        limit = self.max_entries if max_entries is None else max_entries
        removed: list[Path] = []
        if not self.root.is_dir():
            return removed

        # Remove any legacy hidden/Bandle preview entries left on disk
        for d in list(self.root.iterdir()):
            if not d.is_dir() or ".tmp" in d.name:
                continue
            manifest = d / MANIFEST
            if not manifest.is_file():
                continue
            try:
                meta = json.loads(manifest.read_text("utf-8"))
                source_name = meta.get("source_name") or d.name
                if meta.get("hidden") or _LEGACY_PREVIEW_NAME_RE.match(source_name):
                    shutil.rmtree(d, ignore_errors=True)
                    removed.append(d)
            except (OSError, ValueError):
                continue

        if limit is not None and limit >= 0:
            entries = self.list_entries(include_hidden=False)
            for stale in entries[limit:]:
                shutil.rmtree(stale.directory, ignore_errors=True)
                removed.append(stale.directory)
        return removed

    def update_tags(self, directory: Path, stem_tags: dict[str, list[str]]) -> None:
        """Persist detected instrument tags into an existing cache entry's manifest."""
        manifest = directory / MANIFEST
        if not manifest.is_file():
            return
        try:
            meta = json.loads(manifest.read_text("utf-8"))
            meta["stem_tags"] = stem_tags
            manifest.write_text(json.dumps(meta, indent=2), "utf-8")
        except (OSError, ValueError):
            pass

    def size_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())

    def list_entries(self, include_hidden: bool = False) -> list[CacheEntry]:
        """Return valid cache entries sorted newest-first (omitting Bandle/hidden entries by default)."""
        entries: list[tuple[float, CacheEntry]] = []
        if not self.root.is_dir():
            return []
        for d in self.root.iterdir():
            if not d.is_dir() or ".tmp" in d.name:
                continue
            manifest = d / MANIFEST
            if not manifest.is_file():
                continue
            try:
                meta = json.loads(manifest.read_text("utf-8"))
                source_name = meta.get("source_name") or d.name
                if not include_hidden and (
                    meta.get("hidden") or _LEGACY_PREVIEW_NAME_RE.match(source_name)
                ):
                    continue
                stems = list(meta["stems"])
                if not all((d / f"{n}.{STEM_EXT}").is_file() for n in stems):
                    continue
                entry = CacheEntry(
                    directory=d,
                    source_name=source_name,
                    model=meta.get("model", "unknown"),
                    stems=stems,
                    sample_rate=int(meta["sample_rate"]),
                    frames=int(meta.get("frames", 0)),
                    created=str(meta.get("created", "")),
                    sha256=str(meta.get("sha256", "")),
                )
                entries.append((manifest.stat().st_mtime, entry))
            except (OSError, ValueError, KeyError):
                continue
        entries.sort(key=lambda pair: pair[0], reverse=True)
        return [e for _, e in entries]

    def clear(self) -> None:
        for child in self.root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
