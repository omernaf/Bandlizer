"""Background workers so heavy work never blocks the Qt event loop."""

from __future__ import annotations

import traceback
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QThread, Signal

from bandlizer.cache import CacheEntry
from bandlizer.playlist import PlaylistData, PlaylistTrack
from bandlizer.separation.base import CancelToken, SeparationCancelled
from bandlizer.service import LoadedTrack, SeparationService


class SeparationWorker(QThread):
    """Runs cache lookup + (if needed) model inference on a worker thread."""

    progress = Signal(object, str)  # fraction (float or None), message
    succeeded = Signal(object)  # LoadedTrack
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, service: SeparationService, path: Path, model: str, device: str,
                 force: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.service = service
        self.path = Path(path)
        self.model = model
        self.device = device
        self.force = force
        self.token = CancelToken()

    def cancel(self) -> None:
        self.token.cancel()

    def run(self) -> None:  # executes in the worker thread
        try:
            track = self.service.process(
                self.path, self.model, self.device,
                progress=lambda f, m: self.progress.emit(f, m),
                cancel=self.token, force=self.force,
            )
        except SeparationCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - surface everything to the UI
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(track)


class CacheLoadWorker(QThread):
    """Loads an already-cached entry off the UI thread."""

    progress = Signal(object, str)
    succeeded = Signal(object)  # LoadedTrack
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, service: SeparationService, entry: CacheEntry, device: str = "auto",
                 parent: QObject | None = None):
        super().__init__(parent)
        self.service = service
        self.entry = entry
        self.device = device

    def cancel(self) -> None:
        pass

    def run(self) -> None:
        try:
            track = self.service.load_cached(
                self.entry,
                progress=lambda f, m: self.progress.emit(f, m),
                device=self.device,
            )
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(track)


class SpotifySeparationWorker(QThread):
    """Downloads a Spotify track, then separates it on a worker thread."""

    progress = Signal(object, str)
    titleChanged = Signal(str)
    succeeded = Signal(object)  # LoadedTrack
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, service: SeparationService, url: str, model: str, device: str,
                 force: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.service = service
        self.url = url
        self.model = model
        self.device = device
        self.force = force
        self.token = CancelToken()

    def cancel(self) -> None:
        self.token.cancel()

    def run(self) -> None:
        from bandlizer.spotify import download_spotify_track, fetch_spotify_title

        try:
            report = lambda f, m: self.progress.emit(f, m)  # noqa: E731
            title = fetch_spotify_title(self.url)
            if title:
                self.titleChanged.emit(title)
            self.token.raise_if_cancelled()
            mp3_path = download_spotify_track(self.url, progress=report, cancel=self.token)
            self.titleChanged.emit(mp3_path.stem)
            self.token.raise_if_cancelled()
            track = self.service.process(
                mp3_path, self.model, self.device,
                progress=report, cancel=self.token, force=self.force,
            )
        except SeparationCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(track)


@dataclass
class BandlePreparedRound:
    track: PlaylistTrack
    loaded: LoadedTrack
    cover_bytes: bytes | None = None


class PlaylistLoadWorker(QThread):
    """Fetches a playlist's tracks + thumbnail off the UI thread."""

    progress = Signal(object, str)
    succeeded = Signal(object, object)  # PlaylistData, thumbnail bytes | None
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, url: str, parent: QObject | None = None):
        super().__init__(parent)
        self.url = url
        self.token = CancelToken()

    def cancel(self) -> None:
        self.token.cancel()

    def run(self) -> None:
        from bandlizer.playlist import _http_get, extract_playlist

        try:
            self.progress.emit(None, "Loading playlist tracks...")
            playlist = extract_playlist(self.url)
            self.token.raise_if_cancelled()
            thumb_bytes = None
            if playlist.thumbnail_url:
                try:
                    thumb_bytes, _ = _http_get(playlist.thumbnail_url, timeout=5.0)
                except Exception:  # noqa: BLE001
                    thumb_bytes = None
            self.token.raise_if_cancelled()
        except SeparationCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(playlist, thumb_bytes)


class BandleRoundWorker(QThread):
    """Picks the first candidate with a 30s preview, downloads & separates it (spoiler-free)."""

    progress = Signal(object, str)
    succeeded = Signal(object)  # BandlePreparedRound
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        service: SeparationService,
        candidates: list[PlaylistTrack],
        model: str,
        device: str,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.service = service
        self.candidates = list(candidates)
        self.model = model
        self.device = device
        self.token = CancelToken()

    def cancel(self) -> None:
        self.token.cancel()

    def run(self) -> None:
        from bandlizer.playlist import PreviewUnavailableError, fetch_preview_mp3

        try:
            preview = None
            for attempt, cand in enumerate(self.candidates, 1):
                self.token.raise_if_cancelled()
                self.progress.emit(None, f"Finding 30-second preview (try {attempt}/{len(self.candidates)})...")
                try:
                    preview = fetch_preview_mp3(cand)
                    break
                except PreviewUnavailableError:
                    continue

            if preview is None:
                raise PreviewUnavailableError(
                    "Could not find a 30-second preview for any sampled track in this playlist."
                )

            self.token.raise_if_cancelled()

            def safe_report(frac, msg: str) -> None:
                # Never leak the mystery track's filename while separating!
                if "Decoding" in msg:
                    msg = "Decoding 30-second preview..."
                self.progress.emit(frac, msg)

            try:
                loaded = self.service.process(
                    preview.audio_path,
                    self.model,
                    self.device,
                    progress=safe_report,
                    cancel=self.token,
                    use_cache=False,
                )
            finally:
                # Bandle previews are temporary — delete immediately once loaded into RAM
                preview.audio_path.unlink(missing_ok=True)
            # Attach clean display path for Mixer handoff later (only revealed after round ends)
            loaded.source = preview.audio_path.with_name(f"{preview.track.artist} - {preview.track.title}.mp3")
        except SeparationCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(BandlePreparedRound(preview.track, loaded, preview.cover_bytes))


@dataclass
class ExportJob:
    directory: Path
    base_name: str
    fmt: str
    stems: dict[str, np.ndarray]  # file label -> audio
    sample_rate: int


class ExportWorker(QThread):
    progress = Signal(int, int, str)  # done, total, filename
    succeeded = Signal(list)
    failed = Signal(str)

    def __init__(self, job: ExportJob, parent: QObject | None = None):
        super().__init__(parent)
        self.job = job

    def run(self) -> None:
        from bandlizer.audio_io import save_audio

        written: list[str] = []
        try:
            total = len(self.job.stems)
            for i, (label, data) in enumerate(self.job.stems.items()):
                name = f"{self.job.base_name} - {label}.{self.job.fmt}"
                self.progress.emit(i, total, name)
                save_audio(self.job.directory / name, data, self.job.sample_rate, self.job.fmt)
                written.append(str(self.job.directory / name))
            self.progress.emit(total, total, "")
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(written)


__all__ = [
    "SeparationWorker",
    "CacheLoadWorker",
    "SpotifySeparationWorker",
    "PlaylistLoadWorker",
    "BandleRoundWorker",
    "BandlePreparedRound",
    "ExportWorker",
    "ExportJob",
    "LoadedTrack",
]
