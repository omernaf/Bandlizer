"""Pure-Python Bandle guessing game state machine."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from bandlizer.playlist import PlaylistData, PlaylistTrack, clean_track_title

# Classic Bandle reveal order: rhythm section -> harmonic instruments -> vocals last.
UNLOCK_PRIORITY: dict[str, int] = {
    "drums": 0,
    "bass": 1,
    "piano": 2,
    "guitar": 3,
    "other": 4,
    "vocals": 10,
}


def order_playable_stems(
    names: list[str],
    stems: np.ndarray,
    min_rms: float = 2e-3,
) -> list[int]:
    """Return stem indices sorted in Bandle reveal order, skipping near-silent stems."""
    ordered = sorted(range(len(names)), key=lambda i: (UNLOCK_PRIORITY.get(names[i].lower(), 5), i))
    audible = [i for i in ordered if float(np.sqrt(np.mean(stems[i] ** 2))) >= min_rms]
    return audible or ordered


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def is_matching_guess(guess: str, answer: PlaylistTrack) -> bool:
    """Return True if ``guess`` matches the mystery track (full display or title)."""
    g = _norm(guess)
    if not g:
        return False
    candidates = {
        _norm(answer.display),
        _norm(answer.title),
        _norm(clean_track_title(answer.title)),
    }
    if answer.artist:
        candidates.add(_norm(f"{answer.artist} - {answer.title}"))
        candidates.add(_norm(f"{clean_track_title(answer.title)} - {answer.artist}"))
    candidates.discard("")
    return g in candidates


def rank_suggestions(tracks: list[PlaylistTrack], query: str, limit: int = 50) -> list[PlaylistTrack]:
    """Filter and rank playlist tracks for autocomplete."""
    q = _norm(query)
    if not q:
        return tracks[:limit]
    scored: list[tuple[int, str, PlaylistTrack]] = []
    for t in tracks:
        disp = _norm(t.display)
        title = _norm(t.title)
        artist = _norm(t.artist)
        if disp == q or title == q:
            rank = 0
        elif title.startswith(q) or disp.startswith(q):
            rank = 1
        elif artist.startswith(q):
            rank = 2
        elif q in disp:
            rank = 3
        else:
            continue
        scored.append((rank, disp, t))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [t for _, _, t in scored[:limit]]


@dataclass
class BandleAttempt:
    kind: Literal["guess", "skip", "giveup"]
    stage_stem: str
    text: str = ""
    correct: bool = False


@dataclass
class BandleRound:
    answer: PlaylistTrack
    stem_names: list[str]
    stage_indices: list[int]
    unlocked_count: int = 1
    attempts: list[BandleAttempt] = field(default_factory=list)
    finished: bool = False
    won: bool = False

    def __post_init__(self) -> None:
        if not self.stage_indices:
            self.stage_indices = list(range(len(self.stem_names)))
        self.unlocked_count = max(1, min(self.unlocked_count, len(self.stage_indices)))

    @property
    def total_stages(self) -> int:
        return len(self.stage_indices)

    @property
    def current_stage_index(self) -> int:
        return min(self.unlocked_count - 1, self.total_stages - 1)

    @property
    def current_stage_stem(self) -> str:
        return self.stem_names[self.stage_indices[self.current_stage_index]]

    @property
    def unlocked_stem_indices(self) -> list[int]:
        if self.finished:
            return list(range(len(self.stem_names)))
        return list(self.stage_indices[: self.unlocked_count])

    @property
    def stage_stem_names(self) -> list[str]:
        return [self.stem_names[i] for i in self.stage_indices]

    def submit_guess(self, guess_text: str) -> BandleAttempt:
        if self.finished:
            raise RuntimeError("Round is already finished")
        stem = self.current_stage_stem
        if is_matching_guess(guess_text, self.answer):
            att = BandleAttempt("guess", stem, guess_text.strip(), correct=True)
            self.attempts.append(att)
            self.won = True
            self.finished = True
            self.unlocked_count = self.total_stages
            return att

        att = BandleAttempt("guess", stem, guess_text.strip(), correct=False)
        self.attempts.append(att)
        self._advance_after_miss()
        return att

    def skip(self) -> BandleAttempt:
        if self.finished:
            raise RuntimeError("Round is already finished")
        att = BandleAttempt("skip", self.current_stage_stem, "Skipped", correct=False)
        self.attempts.append(att)
        self._advance_after_miss()
        return att

    def give_up(self) -> BandleAttempt:
        if self.finished:
            raise RuntimeError("Round is already finished")
        att = BandleAttempt("giveup", self.current_stage_stem, "Gave up", correct=False)
        self.attempts.append(att)
        self.finished = True
        self.won = False
        self.unlocked_count = self.total_stages
        return att

    def _advance_after_miss(self) -> None:
        if self.unlocked_count < self.total_stages:
            self.unlocked_count += 1
        else:
            self.finished = True
            self.won = False


class BandleSession:
    """Manages anti-repeat song selection and score stats across a playlist."""

    def __init__(self, playlist: PlaylistData, rng: random.Random | None = None):
        self.playlist = playlist
        self._rng = rng or random.Random()
        self.played_keys: set[str] = set()
        self.rounds_played = 0
        self.rounds_won = 0
        self.streak = 0
        self.best_streak = 0

    def pick_candidates(self, limit: int = 6) -> list[PlaylistTrack]:
        """Return up to ``limit`` shuffled unplayed tracks (resets pool once exhausted)."""
        unplayed = [t for t in self.playlist.tracks if t.unique_key not in self.played_keys]
        if not unplayed:
            self.played_keys.clear()
            unplayed = list(self.playlist.tracks)
        self._rng.shuffle(unplayed)
        return unplayed[:limit]

    def mark_played(self, track: PlaylistTrack) -> None:
        self.played_keys.add(track.unique_key)

    def record_result(self, won: bool) -> None:
        self.rounds_played += 1
        if won:
            self.rounds_won += 1
            self.streak += 1
            self.best_streak = max(self.best_streak, self.streak)
        else:
            self.streak = 0
