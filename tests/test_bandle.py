import random

import numpy as np

from bandlizer.bandle import (
    MUFFLED_VOCALS_NAME,
    BandleRound,
    BandleSession,
    is_matching_guess,
    make_muffled_vocals,
    order_playable_stems,
    prepare_bandle_stems,
    rank_suggestions,
)
from bandlizer.playlist import PlaylistData, PlaylistTrack


def _tracks():
    return [
        PlaylistTrack("Bohemian Rhapsody - Remastered 2011", "Queen"),
        PlaylistTrack("Billie Jean", "Michael Jackson"),
        PlaylistTrack("Beat It", "Michael Jackson"),
        PlaylistTrack("Smells Like Teen Spirit", "Nirvana"),
    ]


def test_order_playable_stems_skips_silent():
    names = ["vocals", "drums", "piano", "bass", "guitar", "other"]
    stems = np.zeros((6, 100, 2), dtype=np.float32)
    for i in (0, 1, 3, 4, 5):  # piano (idx 2) left silent
        stems[i] = 0.2
    order = order_playable_stems(names, stems)
    assert [names[i] for i in order] == ["drums", "bass", "guitar", "other", "vocals"]


def test_guess_matching_and_progression():
    ans = _tracks()[0]
    rnd = BandleRound(ans, ["drums", "bass", "other", "vocals"], [0, 1, 2, 3])
    assert rnd.unlocked_stem_indices == [0]
    assert rnd.current_stage_stem == "drums"

    # Wrong guess unlocks bass
    a1 = rnd.submit_guess("Billie Jean - Michael Jackson")
    assert not a1.correct and not rnd.finished
    assert rnd.unlocked_stem_indices == [0, 1]
    assert rnd.current_stage_stem == "bass"

    # Skip unlocks other
    a2 = rnd.skip()
    assert a2.kind == "skip" and not rnd.finished
    assert rnd.unlocked_stem_indices == [0, 1, 2]

    # Correct guess (even cleaned title) finishes and unlocks all stems
    a3 = rnd.submit_guess("Bohemian Rhapsody")
    assert a3.correct and rnd.won and rnd.finished
    assert rnd.unlocked_stem_indices == [0, 1, 2, 3]


def test_exhausting_all_stages_loses_and_unlocks_all():
    ans = _tracks()[1]
    rnd = BandleRound(ans, ["drums", "bass"], [0, 1])
    rnd.skip()
    assert not rnd.finished
    rnd.submit_guess("Beat It - Michael Jackson")
    assert rnd.finished and not rnd.won
    assert rnd.unlocked_stem_indices == [0, 1]


def test_give_up():
    ans = _tracks()[2]
    rnd = BandleRound(ans, ["drums", "bass", "vocals"], [0, 1, 2])
    att = rnd.give_up()
    assert att.kind == "giveup"
    assert rnd.finished and not rnd.won
    assert rnd.unlocked_stem_indices == [0, 1, 2]


def test_session_no_repeat_and_streak():
    pl = PlaylistData("Mix", "Me", "https://example.com", _tracks())
    sess = BandleSession(pl, rng=random.Random(42))
    seen = set()
    for _ in range(len(pl.tracks)):
        cands = sess.pick_candidates(limit=1)
        assert cands[0].unique_key not in seen
        seen.add(cands[0].unique_key)
        sess.mark_played(cands[0])
    # Pool resets cleanly once exhausted
    assert len(sess.pick_candidates(limit=2)) == 2

    sess.record_result(True)
    sess.record_result(True)
    assert sess.streak == 2 and sess.best_streak == 2
    sess.record_result(False)
    assert sess.streak == 0 and sess.best_streak == 2 and sess.rounds_played == 3 and sess.rounds_won == 2


def test_rank_suggestions_and_matching():
    tracks = _tracks()
    res = rank_suggestions(tracks, "beat")
    assert res[0].title == "Beat It"
    res2 = rank_suggestions(tracks, "michael")
    assert len(res2) == 2
    assert is_matching_guess("Billie Jean - Michael Jackson", tracks[1])
    assert is_matching_guess("Michael Jackson - Billie Jean", tracks[1])


def test_muffled_vocals_stage_inserted_before_vocals_and_swapped_off():
    sr = 44100
    t = np.arange(sr // 2) / sr
    # Vocals containing a 200 Hz fundamental + 3000 Hz high consonant energy
    low = 0.3 * np.sin(2 * np.pi * 200 * t)
    high = 0.3 * np.sin(2 * np.pi * 3000 * t)
    voc = np.stack([low + high, low + high], axis=1).astype(np.float32)

    muf = make_muffled_vocals(voc, sr)
    assert muf.shape == voc.shape and muf.dtype == np.float32
    # High-frequency energy at 3 kHz should be strongly attenuated compared to 200 Hz
    spec = np.abs(np.fft.rfft(muf[:, 0]))
    freqs = np.fft.rfftfreq(len(muf), 1 / sr)
    low_e = spec[np.argmin(np.abs(freqs - 200))]
    high_e = spec[np.argmin(np.abs(freqs - 3000))]
    assert high_e < low_e * 0.05

    stems = np.stack([voc * 0.5, voc * 0.5, voc * 0.5, voc], axis=0)
    names, out_stems, order = prepare_bandle_stems(["drums", "bass", "other", "vocals"], stems, sr)
    stage_names = [names[i] for i in order]
    assert stage_names == ["drums", "bass", "other", MUFFLED_VOCALS_NAME, "vocals"]
    assert stage_names[-1] == "vocals"

    rnd = BandleRound(_tracks()[0], names, order)
    # Skip to muffled vocals stage (stage 4 of 5)
    for _ in range(3):
        rnd.skip()
    assert rnd.current_stage_stem == MUFFLED_VOCALS_NAME
    assert MUFFLED_VOCALS_NAME in [names[i] for i in rnd.unlocked_stem_indices]
    assert "vocals" not in [names[i] for i in rnd.unlocked_stem_indices]

    # Skip to final vocals stage (stage 5 of 5): muffled vocals swaps off, vocals turns on!
    rnd.skip()
    assert rnd.current_stage_stem == "vocals"
    active_names = [names[i] for i in rnd.unlocked_stem_indices]
    assert "vocals" in active_names
    assert MUFFLED_VOCALS_NAME not in active_names


def test_same_artist_guess_flag():
    tracks = _tracks()  # tracks[1]=Billie Jean (MJ), tracks[2]=Beat It (MJ), tracks[3]=Nirvana
    rnd = BandleRound(tracks[1], ["drums", "bass", "vocals"], [0, 1, 2], playlist_tracks=tracks)
    a1 = rnd.submit_guess("Beat It - Michael Jackson")
    assert not a1.correct and a1.same_artist
    a2 = rnd.submit_guess("Smells Like Teen Spirit - Nirvana")
    assert not a2.correct and not a2.same_artist
