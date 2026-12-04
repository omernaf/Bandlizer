import numpy as np
import pytest

from bandlizer.playback.mixer import Mixer

SR = 1000


def make_mixer(frames=100):
    # stem i is constant (i+1)*0.1 on both channels -> easy to verify sums
    stems = np.stack([np.full((frames, 2), (i + 1) * 0.1, np.float32) for i in range(4)])
    return Mixer(stems, ["drums", "bass", "other", "vocals"], SR)


def test_full_mix_is_sum_of_stems():
    m = make_mixer()
    block, finished = m.render(10)
    assert block.shape == (10, 2)
    np.testing.assert_allclose(block, 1.0, rtol=1e-6)  # 0.1+0.2+0.3+0.4
    assert not finished
    assert m.position == 10


def test_mute_and_volume():
    m = make_mixer()
    m.render(1)  # settle ramp state
    m.set_muted(3, True)
    m.set_volume(0, 0.5)
    m.render(10)  # ramp block
    block, _ = m.render(10)
    np.testing.assert_allclose(block, 0.05 + 0.2 + 0.3, rtol=1e-6)


def test_solo_overrides_others_and_mute_beats_solo():
    m = make_mixer()
    m.set_soloed(1, True)
    m.set_soloed(2, True)
    m.render(5)
    block, _ = m.render(5)
    np.testing.assert_allclose(block, 0.5, rtol=1e-6)
    m.set_muted(2, True)
    m.render(5)
    block, _ = m.render(5)
    np.testing.assert_allclose(block, 0.2, rtol=1e-6)


def test_gain_change_is_ramped_not_stepped():
    m = make_mixer()
    m.render(1)
    m.set_muted(3, True)
    block, _ = m.render(11)
    # first sample still at old gain, last sample at new gain, monotonic in between
    assert block[0, 0] == pytest.approx(1.0, rel=1e-6)
    assert block[-1, 0] == pytest.approx(0.6, rel=1e-6)
    assert np.all(np.diff(block[:, 0]) <= 1e-7)


def test_end_of_material_pads_and_finishes():
    m = make_mixer(frames=15)
    m.render(10)
    block, finished = m.render(10)
    assert finished
    np.testing.assert_allclose(block[5:], 0.0)
    assert m.position == 15


def test_seek_clamps_and_keeps_sync():
    # distinct ramps per stem: all stems must read the same frame index
    frames = 50
    t = np.arange(frames, dtype=np.float32)
    stems = np.stack([np.stack([t * (i + 1)] * 2, axis=1) for i in range(3)])
    m = Mixer(stems / 1000.0, ["a", "b", "c"], SR)
    m.seek(20)
    block, _ = m.render(3)
    expected = (np.arange(20, 23) * 6) / 1000.0
    np.testing.assert_allclose(block[:, 0], expected, rtol=1e-6)
    m.seek(-5)
    assert m.position == 0
    m.seek(10_000)
    assert m.position == frames
    m.seek_seconds(0.01)
    assert m.position == 10


def test_soft_clip_keeps_output_bounded():
    stems = np.full((4, 10, 2), 0.9, np.float32)
    m = Mixer(stems, list("abcd"), SR)
    block, _ = m.render(10)
    assert np.abs(block).max() <= 1.0


def test_mixdown_respects_state():
    m = make_mixer()
    m.set_soloed(0, True)
    mix = m.mixdown()
    assert mix.shape == (100, 2)
    np.testing.assert_allclose(mix, 0.1, rtol=1e-6)


def test_bad_shapes_rejected():
    with pytest.raises(ValueError):
        Mixer(np.zeros((10, 2), np.float32), ["a"], SR)
    with pytest.raises(ValueError):
        Mixer(np.zeros((2, 10, 2), np.float32), ["a"], SR)
