"""HTDemucs separation backend (via the inference-only ``demucs-infer`` package).

Model weights are downloaded automatically on first use (official Meta
checkpoints, checksum verified) to ``~/.cache/demucs-infer`` and reused offline
afterwards.
"""

from __future__ import annotations

import math
import threading

import numpy as np

from bandlizer.separation.base import (
    CancelToken,
    ProgressCallback,
    SeparationCancelled,
    SeparationResult,
)


def resolve_device(device: str = "auto") -> str:
    import torch

    if device and device != "auto":
        return device
    if torch.cuda.is_available():
        return "cuda"
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        return "mps"
    return "cpu"


def describe_device(device: str) -> str:
    import torch

    if device.startswith("cuda"):
        idx = torch.device(device).index or 0
        return f"GPU ({torch.cuda.get_device_name(idx)})"
    if device == "mps":
        return "Apple GPU (MPS)"
    return "CPU"


class DemucsSeparator:
    def __init__(self, model_name: str = "htdemucs", device: str = "auto", shifts: int = 1,
                 overlap: float = 0.25):
        import torch
        from demucs_infer.pretrained import get_model

        self.model_name = model_name
        self.device = resolve_device(device)
        self.device_name = describe_device(self.device)
        self.shifts = shifts
        self.overlap = overlap
        self.model = get_model(model_name)  # downloads weights on first use
        self.model.eval()
        self.sample_rate: int = int(self.model.samplerate)
        self.sources: list[str] = list(self.model.sources)
        self.audio_channels: int = int(self.model.audio_channels)
        self._torch = torch
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def _count_segments(self, length: int) -> int:
        """Total number of model forward passes apply_model will perform (for progress %)."""
        subs = getattr(self.model, "models", [self.model])
        total = 0
        # random shift pads the input by up to 0.5 s; use the upper bound
        padded = length + (int(0.5 * self.sample_rate) if self.shifts else 0)
        for sub in subs:
            seg_len = int(sub.samplerate * float(sub.segment))
            stride = max(1, int((1 - self.overlap) * seg_len))
            total += math.ceil(padded / stride) * max(1, self.shifts)
        return max(total, 1)

    def separate(
        self,
        audio: np.ndarray,
        sample_rate: int,
        progress: ProgressCallback | None = None,
        cancel: CancelToken | None = None,
    ) -> SeparationResult:
        if sample_rate != self.sample_rate:
            raise ValueError(f"Expected {self.sample_rate} Hz audio, got {sample_rate} Hz")
        try:
            return self._separate_on(self.device, audio, progress, cancel)
        except self._torch.cuda.OutOfMemoryError:
            if not self.device.startswith("cuda"):
                raise
            self._torch.cuda.empty_cache()
            if progress:
                progress(None, "GPU out of memory - retrying on CPU (slower)...")
            self.device, self.device_name = "cpu", "CPU (GPU out of memory)"
            self.model.to("cpu")
            return self._separate_on("cpu", audio, progress, cancel)

    def _separate_on(self, device: str, audio: np.ndarray, progress: ProgressCallback | None,
                     cancel: CancelToken | None) -> SeparationResult:
        from demucs_infer.apply import apply_model

        torch = self._torch
        report = progress or (lambda f, m: None)
        cancel = cancel or CancelToken()

        # (frames, channels) -> (1, channels, frames); mix stays on CPU, chunks go to device.
        wav = torch.from_numpy(np.ascontiguousarray(audio.T)).float()
        if wav.shape[0] != self.audio_channels:
            wav = wav.mean(0, keepdim=True).expand(self.audio_channels, -1).contiguous()
        ref = wav.mean(0)
        mean, std = ref.mean(), ref.std().clamp_min(1e-8)
        wav = (wav - mean) / std

        total = self._count_segments(wav.shape[-1])
        done = 0
        label = f"Separating on {self.device_name}"
        report(0.0, f"{label}... 0%")

        def on_event(info: dict) -> None:
            nonlocal done
            cancel.raise_if_cancelled()
            if info.get("state") == "end":
                done += 1
                frac = min(done / total, 0.99)
                report(frac, f"{label}... {frac * 100:.0f}%")

        with self._lock, torch.no_grad():
            out = apply_model(
                self.model, wav[None], device=device, shifts=self.shifts, split=True,
                overlap=self.overlap, progress=False, callback=on_event,
            )[0]
        cancel.raise_if_cancelled()
        out = out * std + mean  # (sources, channels, frames)
        stems = out.permute(0, 2, 1).contiguous().cpu().numpy().astype(np.float32)
        if device.startswith("cuda"):
            torch.cuda.empty_cache()
        return SeparationResult(self.sources, stems, self.sample_rate)


__all__ = ["DemucsSeparator", "resolve_device", "SeparationCancelled"]
