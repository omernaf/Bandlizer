"""Audio decoding/encoding helpers built on soundfile (libsndfile, MP3 capable).

All in-memory audio uses float32 arrays shaped ``(frames, channels)``.
"""

from __future__ import annotations

from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SUPPORTED_EXPORT_FORMATS = {
    "wav": {"format": "WAV", "subtype": "PCM_16"},
    "flac": {"format": "FLAC", "subtype": "PCM_16"},
    "mp3": {"format": "MP3", "subtype": "MPEG_LAYER_III"},
}

READ_EXTENSIONS = (".mp3", ".wav", ".flac", ".ogg", ".aiff", ".aif")


def load_audio(path: str | Path, target_sr: int | None = None, channels: int | None = 2) -> tuple[np.ndarray, int]:
    """Decode an audio file to float32 ``(frames, channels)``.

    ``channels=2`` up-mixes mono / down-mixes >2 channels to stereo.
    ``target_sr`` resamples when the file rate differs.
    """
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    if channels is not None and data.shape[1] != channels:
        data = _convert_channels(data, channels)
    if target_sr is not None and sr != target_sr:
        data = resample(data, sr, target_sr)
        sr = target_sr
    return np.ascontiguousarray(data, dtype=np.float32), sr


def _convert_channels(data: np.ndarray, channels: int) -> np.ndarray:
    if data.shape[1] == 1:
        return np.repeat(data, channels, axis=1)
    if channels == 1:
        return data.mean(axis=1, keepdims=True)
    if data.shape[1] > channels:
        return data[:, :channels]
    # pad by repeating last channel
    extra = np.repeat(data[:, -1:], channels - data.shape[1], axis=1)
    return np.concatenate([data, extra], axis=1)


def resample(data: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return data
    g = gcd(sr_in, sr_out)
    return resample_poly(data, sr_out // g, sr_in // g, axis=0).astype(np.float32)


def save_audio(path: str | Path, data: np.ndarray, sr: int, fmt: str | None = None) -> Path:
    """Write ``(frames, channels)`` float audio. Format is inferred from the extension if not given."""
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    if fmt not in SUPPORTED_EXPORT_FORMATS:
        raise ValueError(f"Unsupported export format: {fmt!r}")
    opts = SUPPORTED_EXPORT_FORMATS[fmt]
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(data, -1.0, 1.0)
    sf.write(str(path), clipped, sr, format=opts["format"], subtype=opts["subtype"])
    return path


def mp3_supported() -> bool:
    return "MP3" in sf.available_formats()


def compute_peaks(data: np.ndarray, buckets: int = 2000) -> np.ndarray:
    """Downsample audio to ``buckets`` peak values in [0, 1] for waveform display."""
    mono = np.abs(data).max(axis=1) if data.ndim == 2 else np.abs(data)
    n = len(mono)
    if n == 0:
        return np.zeros(buckets, dtype=np.float32)
    buckets = min(buckets, n)
    usable = (n // buckets) * buckets
    peaks = mono[:usable].reshape(buckets, -1).max(axis=1)
    return peaks.astype(np.float32)
