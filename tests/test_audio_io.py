import numpy as np
import pytest

from bandlizer import audio_io


def tone(sr=44100, seconds=1.0, freq=440.0, channels=2):
    t = np.arange(int(sr * seconds)) / sr
    mono = 0.5 * np.sin(2 * np.pi * freq * t).astype(np.float32)
    return np.stack([mono] * channels, axis=1)


@pytest.mark.parametrize("fmt", ["wav", "flac"])
def test_roundtrip_lossless(tmp_path, fmt):
    data = tone()
    p = audio_io.save_audio(tmp_path / f"t.{fmt}", data, 44100)
    back, sr = audio_io.load_audio(p)
    assert sr == 44100
    assert back.shape == data.shape
    np.testing.assert_allclose(back, data, atol=1e-3)


@pytest.mark.skipif(not audio_io.mp3_supported(), reason="libsndfile without MP3")
def test_mp3_roundtrip(tmp_path):
    data = tone()
    p = audio_io.save_audio(tmp_path / "t.mp3", data, 44100)
    back, sr = audio_io.load_audio(p, target_sr=44100)
    assert sr == 44100 and back.shape[1] == 2
    assert abs(back.shape[0] - data.shape[0]) < 44100 * 0.1  # encoder padding


def test_mono_upmix_and_resample(tmp_path):
    data = tone(sr=22050, channels=1)
    p = audio_io.save_audio(tmp_path / "m.wav", data, 22050)
    back, sr = audio_io.load_audio(p, target_sr=44100, channels=2)
    assert sr == 44100
    assert back.shape == (44100, 2)
    assert back.dtype == np.float32


def test_unsupported_format(tmp_path):
    with pytest.raises(ValueError):
        audio_io.save_audio(tmp_path / "x.xyz", tone(), 44100)


def test_peaks():
    peaks = audio_io.compute_peaks(tone(), buckets=100)
    assert peaks.shape == (100,)
    assert 0.45 < peaks.max() <= 0.5
