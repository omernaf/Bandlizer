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
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from bandlizer import __version__
from bandlizer.config import cache_dir

MANIFEST = "manifest.json"
STEM_EXT = "flac"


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


class StemCache:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else cache_dir()
        self.root.mkdir(parents=True, exist_ok=True)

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
        return CachedStems(list(meta["stems"]), np.ascontiguousarray(stems), sr, directory)

    def store(
        self,
        digest: str,
        model: str,
        names: list[str],
        stems: np.ndarray,
        sample_rate: int,
        source_name: str = "",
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
            }
            (tmp / MANIFEST).write_text(json.dumps(meta, indent=2), "utf-8")
            if final.exists():
                shutil.rmtree(final)
            tmp.rename(final)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        return final

    def size_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())

    def clear(self) -> None:
        for child in self.root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
