"""Service pipeline tests with a fake (torch-free) separator."""

import numpy as np
import pytest

from bandlizer.audio_io import save_audio
from bandlizer.cache import StemCache
from bandlizer.config import SAMPLE_RATE
from bandlizer.separation.base import CancelToken, SeparationCancelled, SeparationResult
from bandlizer.service import SeparationService


class FakeSeparator:
    sample_rate = SAMPLE_RATE
    calls = 0

    def __init__(self, model, device):
        self.device_name = "fake"

    def separate(self, audio, sr, progress=None, cancel=None):
        FakeSeparator.calls += 1
        for i in range(4):
            if cancel:
                cancel.raise_if_cancelled()
            if progress:
                progress((i + 1) / 4, "sep")
        # split into 2 "stems": left-ish and the remainder, which sum back to the mix
        a = audio * 0.25
        return SeparationResult(["a", "b"], np.stack([a, audio - a]), sr)


@pytest.fixture
def song(tmp_path):
    t = np.arange(SAMPLE_RATE // 2) / SAMPLE_RATE
    data = np.stack([0.3 * np.sin(2 * np.pi * 220 * t)] * 2, axis=1).astype(np.float32)
    return save_audio(tmp_path / "song.wav", data, SAMPLE_RATE)


def test_process_then_cache_hit(tmp_path, song):
    FakeSeparator.calls = 0
    svc = SeparationService(StemCache(tmp_path / "c"), factory=FakeSeparator)
    events = []
    t1 = svc.process(song, "m", progress=lambda f, m: events.append((f, m)))
    assert not t1.from_cache and FakeSeparator.calls == 1
    assert t1.stems.shape[0] == 2
    assert any(f == 1.0 for f, _ in events)

    t2 = svc.process(song, "m")
    assert t2.from_cache and FakeSeparator.calls == 1  # no re-inference
    np.testing.assert_allclose(t2.stems, t1.stems, atol=1e-5)
    np.testing.assert_allclose(t2.stems.sum(0)[:100], (t1.stems.sum(0))[:100], atol=1e-5)

    svc.process(song, "m", force=True)
    assert FakeSeparator.calls == 2

    # load_cached loads directly from a CacheEntry without re-running separation
    entries = svc.cache.list_entries()
    assert len(entries) == 1
    t3 = svc.load_cached(entries[0])
    assert t3.from_cache and FakeSeparator.calls == 2
    assert t3.source.name == "song.wav"
    np.testing.assert_allclose(t3.stems, t1.stems, atol=1e-5)


def test_cancel(tmp_path, song):
    svc = SeparationService(StemCache(tmp_path / "c"), factory=FakeSeparator)
    tok = CancelToken()
    tok.cancel()
    with pytest.raises(SeparationCancelled):
        svc.process(song, "m", cancel=tok)
    assert not any(svc.cache.root.iterdir())  # nothing half-written


def test_process_without_cache_writes_nothing(tmp_path, song):
    FakeSeparator.calls = 0
    svc = SeparationService(StemCache(tmp_path / "c"), factory=FakeSeparator, tagger=False)
    tr = svc.process(song, "m", use_cache=False)
    assert not tr.from_cache and FakeSeparator.calls == 1
    assert not any(svc.cache.root.iterdir())
