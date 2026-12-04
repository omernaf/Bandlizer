"""Offline instrument detection for the 'other' stem using MIT AST (AudioSet).

Weights (~340 MB) download automatically on first use to the Hugging Face cache
and run locally on GPU or CPU afterwards. Failure (e.g. offline on first run)
is non-fatal and simply returns an empty tag list.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

from bandlizer.audio_io import resample
from bandlizer.separation.demucs_backend import resolve_device

AST_MODEL_ID = "MIT/ast-finetuned-audioset-10-10-0.4593"
TARGET_SR = 16000
WINDOW_SECONDS = 10.0
MAX_WINDOWS = 4

# Curated AudioSet label -> clean display name for melodic/harmonic instruments
# commonly found inside HTDemucs's "other" stem.
INSTRUMENT_MAP: dict[str, str] = {
    # Guitars & plucked strings
    "Electric guitar": "Electric Guitar",
    "Acoustic guitar": "Acoustic Guitar",
    "Guitar": "Guitar",
    "Steel guitar, slide guitar": "Slide Guitar",
    "Banjo": "Banjo",
    "Mandolin": "Mandolin",
    "Ukulele": "Ukulele",
    "Harp": "Harp",
    "Sitar": "Sitar",
    "Zither": "Zither",
    "Harpsichord": "Harpsichord",
    # Keys & synths
    "Piano": "Piano",
    "Electric piano": "Electric Piano",
    "Organ": "Organ",
    "Electronic organ": "Organ",
    "Hammond organ": "Hammond Organ",
    "Synthesizer": "Synthesizer",
    "Sampler": "Synth / Sampler",
    "Keyboard (musical)": "Keys",
    "Accordion": "Accordion",
    "Mellotron": "Mellotron",
    # Strings
    "Violin, fiddle": "Violin",
    "Cello": "Cello",
    "Double bass": "Double Bass",
    "Pizzicato": "Strings",
    "Bowed string instrument": "Strings",
    "Orchestra": "Strings / Orch",
    # Brass & woodwinds
    "Brass instrument": "Brass",
    "Trumpet": "Trumpet",
    "Trombone": "Trombone",
    "French horn": "French Horn",
    "Saxophone": "Saxophone",
    "Flute": "Flute",
    "Clarinet": "Clarinet",
    "Harmonica": "Harmonica",
    "Oboe": "Oboe",
    "Bassoon": "Bassoon",
    "Bagpipes": "Bagpipes",
    "Wind instrument, woodwind instrument": "Woodwinds",
    # Tuned percussion & pads
    "Marimba, xylophone": "Marimba",
    "Glockenspiel": "Glockenspiel",
    "Vibraphone": "Vibraphone",
    "Steelpan": "Steelpan",
    "Bell": "Bells",
    "Chime": "Chimes",
    "Tubular bells": "Tubular Bells",
    "Choir": "Choir / Pads",
}

# If a specific instrument is detected, suppress its broader parent label.
PARENT_SUPPRESS: dict[str, set[str]] = {
    "Guitar": {"Electric Guitar", "Acoustic Guitar", "Slide Guitar"},
    "Keys": {"Piano", "Electric Piano", "Organ", "Hammond Organ", "Synthesizer"},
    "Strings": {"Violin", "Cello", "Double Bass"},
    "Strings / Orch": {"Violin", "Cello"},
    "Brass": {"Trumpet", "Trombone", "French Horn"},
    "Woodwinds": {"Flute", "Clarinet", "Saxophone", "Oboe", "Bassoon"},
}


def filter_instrument_scores(
    scores: dict[str, float],
    threshold: float = 0.12,
    max_tags: int = 4,
) -> list[str]:
    """Map raw AudioSet label->probability dict to clean, deduplicated instrument names."""
    best: dict[str, float] = {}
    for raw_label, prob in scores.items():
        if prob < threshold:
            continue
        clean = INSTRUMENT_MAP.get(raw_label)
        if clean is None:
            continue
        if prob > best.get(clean, 0.0):
            best[clean] = float(prob)

    # Drop generic parents when a specific child is already present
    detected = set(best)
    for parent, children in PARENT_SUPPRESS.items():
        if parent in best and (detected & children):
            best.pop(parent, None)

    ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
    return [name for name, _ in ranked[:max_tags]]


def _extract_windows(mono_16k: np.ndarray, max_windows: int = MAX_WINDOWS) -> list[np.ndarray]:
    win = int(TARGET_SR * WINDOW_SECONDS)
    n = len(mono_16k)
    if n == 0:
        return []
    if n <= win:
        return [mono_16k]
    starts = np.linspace(0, n - win, num=max_windows, dtype=int)
    windows = [mono_16k[s:s + win] for s in starts]
    # Prefer non-silent windows
    audible = [w for w in windows if float(np.sqrt(np.mean(w ** 2))) > 1e-4]
    return audible or windows[:1]


@dataclass
class _LoadedAST:
    extractor: object
    model: object
    device: str


class InstrumentTagger:
    """Lazy-loaded local AST instrument tagger."""

    def __init__(self, model_id: str = AST_MODEL_ID):
        self.model_id = model_id
        self._loaded: _LoadedAST | None = None
        self._lock = threading.Lock()

    def _ensure_loaded(self, device: str) -> _LoadedAST:
        resolved = resolve_device(device)
        if self._loaded is not None and self._loaded.device == resolved:
            return self._loaded
        from transformers import ASTFeatureExtractor, ASTForAudioClassification

        extractor = ASTFeatureExtractor.from_pretrained(self.model_id)
        model = ASTForAudioClassification.from_pretrained(self.model_id)
        model.eval()
        model.to(resolved)
        self._loaded = _LoadedAST(extractor, model, resolved)
        return self._loaded

    def detect(
        self,
        audio: np.ndarray,
        sample_rate: int,
        device: str = "auto",
        threshold: float = 0.12,
        max_tags: int = 4,
    ) -> list[str]:
        """Return detected instrument names for ``(frames, channels)`` float32 audio."""
        import torch

        mono = audio.mean(axis=1) if audio.ndim == 2 else audio
        if mono.size == 0 or float(np.sqrt(np.mean(mono ** 2))) < 1e-4:
            return []

        mono_16k = resample(mono[:, None], sample_rate, TARGET_SR)[:, 0] if sample_rate != TARGET_SR else mono
        windows = _extract_windows(np.ascontiguousarray(mono_16k, dtype=np.float32))
        if not windows:
            return []

        with self._lock:
            loaded = self._ensure_loaded(device)
            inputs = loaded.extractor(windows, sampling_rate=TARGET_SR, return_tensors="pt")
            inputs = {k: v.to(loaded.device) for k, v in inputs.items()}
            with torch.no_grad():
                logits = loaded.model(**inputs).logits
                probs = torch.sigmoid(logits).max(dim=0).values.cpu().numpy()

        id2label = loaded.model.config.id2label
        raw_scores = {id2label[i]: float(probs[i]) for i in range(len(probs))}
        return filter_instrument_scores(raw_scores, threshold=threshold, max_tags=max_tags)
