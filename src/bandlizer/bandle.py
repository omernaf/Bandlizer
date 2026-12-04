"""Pure-Python Bandle guessing game state machine."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import butter, sosfiltfilt

from bandlizer.playlist import PlaylistData, PlaylistTrack, clean_track_title

# Classic Bandle reveal order: rhythm section -> harmonic instruments -> muffled vocals -> vocals last.
UNLOCK_PRIORITY: dict[str, int] = {
    "drums": 0,
    "bass": 1,
    "piano": 2,
    "guitar": 3,
    "other": 4,
    "muffled vocals": 9,
    "vocals": 10,
}

MUFFLED_VOCALS_NAME = "muffled vocals"


def _yin_frame_pitch(frame: np.ndarray, sr: int, min_hz: float = 80.0, max_hz: float = 950.0,
                     threshold: float = 0.22) -> tuple[float, float]:
    """Estimate fundamental frequency (Hz) and voicing confidence [0..1] via FFT-YIN."""
    n = len(frame)
    tau_min = max(2, int(sr / max_hz))
    tau_max = min(n // 2 - 1, int(sr / min_hz))
    if tau_max <= tau_min:
        return 0.0, 0.0

    # FFT autocorrelation -> YIN difference function d(tau)
    w = n // 2
    x = frame[:w]
    fft_len = 1 << (n - 1).bit_length()
    fx = np.fft.rfft(frame, n=fft_len)
    acf = np.fft.irfft(fx * np.conj(fx), n=fft_len)[: tau_max + 1]
    csum = np.concatenate(([0.0], np.cumsum(frame * frame)))
    # Energy of window [0..w) + shifted window [tau..tau+w) - 2*cross
    e0 = csum[w]
    taus = np.arange(tau_max + 1)
    # Cross-correlation for exact [0..w) against [tau..tau+w)
    fx0 = np.fft.rfft(x, n=fft_len)
    cross = np.fft.irfft(np.conj(fx0) * fx, n=fft_len)[: tau_max + 1]
    e_tau = csum[taus + w] - csum[taus]
    diff = np.maximum(e0 + e_tau - 2.0 * cross, 0.0)

    # Cumulative mean normalized difference function (CMNDF)
    cmndf = np.ones_like(diff)
    running = np.cumsum(diff[1:])
    idx = np.arange(1, len(diff))
    valid = running > 1e-12
    cmndf[1:][valid] = diff[1:][valid] * idx[valid] / running[valid]

    # Pick first local minimum below threshold in [tau_min, tau_max]
    seg = cmndf[tau_min : tau_max + 1]
    below = np.where(seg < threshold)[0]
    if below.size:
        i = int(below[0])
        while i + 1 < len(seg) and seg[i + 1] < seg[i]:
            i += 1
        tau = tau_min + i
        dip = float(seg[i])
    else:
        i = int(np.argmin(seg))
        tau = tau_min + i
        dip = float(seg[i])
        if dip > 0.45:
            return 0.0, 0.0

    # Parabolic interpolation around tau for smooth sub-sample pitch
    if 1 <= tau < tau_max:
        y0, y1, y2 = cmndf[tau - 1], cmndf[tau], cmndf[tau + 1]
        denom = 2.0 * (2.0 * y1 - y0 - y2)
        if abs(denom) > 1e-12:
            tau = tau + (y0 - y2) / denom

    freq = float(sr / tau) if tau > 0 else 0.0
    conf = float(np.clip(1.0 - dip, 0.0, 1.0))
    return freq, conf


def make_muffled_vocals(vocals: np.ndarray, sample_rate: int) -> np.ndarray:
    """Resynthesize vocals as a pure warm melodic hum/tone (zero voice or lyrics).

    Tracks the vocal pitch contour and amplitude envelope via YIN, then drives
    a soft sine-based oscillator so only the melody and phrasing are heard in
    exact sample sync with the rest of the band.
    """
    if vocals.size == 0 or sample_rate <= 0:
        return vocals.astype(np.float32, copy=True)
    n_samples = vocals.shape[0]
    n_channels = vocals.shape[1] if vocals.ndim == 2 else 1
    mono = vocals.mean(axis=1).astype(np.float64) if vocals.ndim == 2 else vocals.astype(np.float64)

    # Pre-bandpass mono into vocal pitch range (75-1200 Hz) to improve pitch tracking
    if n_samples < 64:
        return np.zeros_like(vocals, dtype=np.float32)
    nyq = sample_rate * 0.5
    sos_bp = butter(2, [min(75.0 / nyq, 0.45), min(1200.0 / nyq, 0.95)], btype="band", output="sos")
    tracked = sosfiltfilt(sos_bp, mono)

    win = min(2048, max(256, 1 << int(np.round(np.log2(sample_rate * 0.046)))))
    hop = max(64, int(sample_rate * 0.010))  # 10 ms frame step
    n_frames = max(1, 1 + max(0, n_samples - win) // hop)

    freqs = np.zeros(n_frames, dtype=np.float64)
    envs = np.zeros(n_frames, dtype=np.float64)
    noise_floor = max(float(np.sqrt(np.mean(mono * mono))) * 0.12, 2e-3)

    for fi in range(n_frames):
        s = fi * hop
        frame = tracked[s : s + win]
        if len(frame) < win:
            frame = np.pad(frame, (0, win - len(frame)))
        rms = float(np.sqrt(np.mean(mono[s : s + win] ** 2)))
        if rms < noise_floor:
            continue
        f0, conf = _yin_frame_pitch(frame, sample_rate)
        if f0 > 0.0 and conf > 0.55:
            freqs[fi] = f0
            envs[fi] = rms * min(1.0, (conf - 0.55) / 0.25)

    # Smooth pitch across voiced frames (removes single-frame octave glitches)
    voiced = freqs > 0
    if np.any(voiced):
        # Fill unvoiced gaps with nearest voiced pitch so phase never jumps during fades
        v_idx = np.where(voiced)[0]
        filled = np.interp(np.arange(n_frames), v_idx, freqs[v_idx])
        if n_frames >= 5:
            filled = median_filter(filled, size=5)
        freqs = filled
    else:
        return np.zeros_like(vocals, dtype=np.float32)

    # Interpolate frame-rate frequency & envelope smoothly to sample rate
    frame_centers = np.minimum(np.arange(n_frames) * hop + win * 0.5, n_samples - 1)
    sample_idx = np.arange(n_samples, dtype=np.float64)
    f_sig = np.interp(sample_idx, frame_centers, freqs)
    e_sig = np.interp(sample_idx, frame_centers, envs)

    # Smooth the amplitude envelope (~20 Hz) for soft, click-free note attacks/releases
    sos_env = butter(2, min(20.0 / nyq, 0.45), btype="low", output="sos")
    e_sig = np.maximum(sosfiltfilt(sos_env, e_sig), 0.0)

    # Warm pure tone: fundamental sine + tiny soft 2nd harmonic (no vocal formants or words)
    phase = 2.0 * np.pi * np.cumsum(f_sig) / sample_rate
    tone = (0.85 * np.sin(phase) + 0.15 * np.sin(2.0 * phase)) * e_sig

    # Match vocal loudness cleanly so the tone sits nicely in the mix
    orig_rms = float(np.sqrt(np.mean(mono * mono)))
    tone_rms = float(np.sqrt(np.mean(tone * tone)))
    if tone_rms > 1e-6 and orig_rms > 1e-6:
        tone *= min(orig_rms / tone_rms * 0.75, 2.5)

    tone = np.clip(tone, -0.95, 0.95).astype(np.float32)
    if vocals.ndim == 2:
        return np.repeat(tone[:, None], n_channels, axis=1)
    return tone


def prepare_bandle_stems(
    names: list[str],
    stems: np.ndarray,
    sample_rate: int,
    min_rms: float = 2e-3,
) -> tuple[list[str], np.ndarray, list[int]]:
    """Build Bandle stem arrays (inserting muffled vocals before vocals) and stage order."""
    out_names = list(names)
    out_stems = stems
    lower_names = [n.lower() for n in out_names]
    if "vocals" in lower_names and MUFFLED_VOCALS_NAME not in lower_names:
        v_idx = lower_names.index("vocals")
        if float(np.sqrt(np.mean(stems[v_idx] ** 2))) >= min_rms:
            muffled = make_muffled_vocals(stems[v_idx], sample_rate)
            out_names.append(MUFFLED_VOCALS_NAME)
            out_stems = np.concatenate([stems, muffled[None, ...]], axis=0)
    stage_indices = order_playable_stems(out_names, out_stems, min_rms=min_rms)
    return out_names, np.ascontiguousarray(out_stems, dtype=np.float32), stage_indices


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


_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|&|\bfeat\.?|\bft\.?|\bx\b|\band\b)\s*", re.IGNORECASE)


def _artist_tokens(artist: str) -> set[str]:
    parts = _ARTIST_SPLIT_RE.split(artist or "")
    return {_norm(p) for p in parts if _norm(p)}


def is_same_artist_guess(
    guess: str,
    answer: PlaylistTrack,
    playlist_tracks: list[PlaylistTrack] | None = None,
) -> bool:
    """Return True if a wrong guess is by the same artist as ``answer``."""
    ans_artists = _artist_tokens(answer.artist)
    if not ans_artists:
        return False
    g = _norm(guess)
    if not g:
        return False

    # First check exact match against the playlist tracks to get the canonical artist
    if playlist_tracks:
        for tr in playlist_tracks:
            if _norm(tr.display) == g or _norm(tr.title) == g:
                return bool(ans_artists & _artist_tokens(tr.artist))

    # Fallback: split "Title - Artist" and check the artist part
    if " - " in guess:
        lhs, rhs = guess.split(" - ", 1)
        if ans_artists & (_artist_tokens(rhs) | _artist_tokens(lhs)):
            return True
    return False


@dataclass
class BandleAttempt:
    kind: Literal["guess", "skip", "giveup"]
    stage_stem: str
    text: str = ""
    correct: bool = False
    same_artist: bool = False


@dataclass
class BandleRound:
    answer: PlaylistTrack
    stem_names: list[str]
    stage_indices: list[int]
    unlocked_count: int = 1
    attempts: list[BandleAttempt] = field(default_factory=list)
    finished: bool = False
    won: bool = False
    playlist_tracks: list[PlaylistTrack] = field(default_factory=list)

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
        """Stem indices currently unlocked (excludes muffled vocals once clear vocals unlock)."""
        raw = list(range(len(self.stem_names))) if self.finished else list(self.stage_indices[: self.unlocked_count])
        unlocked_names = {self.stem_names[i].lower() for i in raw}
        if "vocals" in unlocked_names and MUFFLED_VOCALS_NAME in unlocked_names:
            raw = [i for i in raw if self.stem_names[i].lower() != MUFFLED_VOCALS_NAME]
        return raw

    @property
    def revealed_stage_indices(self) -> set[int]:
        """All stage stem indices unlocked so far (including muffled vocals chip after vocals unlock)."""
        if self.finished:
            return set(self.stage_indices)
        return set(self.stage_indices[: self.unlocked_count])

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

        same_artist = is_same_artist_guess(guess_text, self.answer, self.playlist_tracks)
        att = BandleAttempt("guess", stem, guess_text.strip(), correct=False, same_artist=same_artist)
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
