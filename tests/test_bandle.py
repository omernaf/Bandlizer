import random

import numpy as np

from bandlizer.bandle import (
    BandleRound,
    BandleSession,
    is_matching_guess,
    order_playable_stems,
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
