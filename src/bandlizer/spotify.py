"""Download a Spotify track locally via Spotify metadata + ``yt-dlp``."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from bandlizer.config import downloads_dir
from bandlizer.separation.base import CancelToken, ProgressCallback, SeparationCancelled

_TRACK_URL_RE = re.compile(
    r"^(?:https?://)?open\.spotify\.com/(?:intl-[a-z-]+/)?track/([A-Za-z0-9]{22})(?:[/?#].*)?$",
    re.IGNORECASE,
)
_TRACK_URI_RE = re.compile(r"^spotify:track:([A-Za-z0-9]{22})$", re.IGNORECASE)
_COLLECTION_RE = re.compile(r"open\.spotify\.com/(?:intl-[a-z-]+/)?(album|playlist|artist)/", re.IGNORECASE)
_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


class SpotifyDownloadError(RuntimeError):
    """Raised when a Spotify URL is invalid or audio download fails."""


def parse_spotify_track_url(raw: str) -> tuple[str, str]:
    """Validate a Spotify track URL/URI and return ``(track_id, canonical_url)``."""
    text = (raw or "").strip()
    if not text:
        raise SpotifyDownloadError("Please paste a Spotify track link.")
    m = _TRACK_URL_RE.match(text) or _TRACK_URI_RE.match(text)
    if m:
        track_id = m.group(1)
        return track_id, f"https://open.spotify.com/track/{track_id}"
    col = _COLLECTION_RE.search(text)
    if col:
        raise SpotifyDownloadError(
            f"That looks like a Spotify {col.group(1)} link. Please paste a single track link instead."
        )
    raise SpotifyDownloadError(
        "Unrecognized Spotify link. Expected a track URL like:\n"
        "https://open.spotify.com/track/..."
    )


def ytdlp_available() -> bool:
    return importlib.util.find_spec("yt_dlp") is not None


class _SpotifyMetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        d = dict(attrs)
        key = d.get("property") or d.get("name")
        val = d.get("content")
        if key and val and key not in self.meta:
            self.meta[key] = val.strip()


def fetch_spotify_title(canonical_url: str, timeout: float = 4.0) -> str | None:
    """Best-effort lookup of ``Artist - Track`` from Spotify's public track metadata."""
    try:
        req = urllib.request.Request(canonical_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            page = resp.read().decode("utf-8", errors="replace")
        parser = _SpotifyMetaParser()
        parser.feed(page)
        title = parser.meta.get("og:title", "")
        artist = parser.meta.get("music:musician_description", "")
        if not artist:
            desc = parser.meta.get("og:description", "")
            if "·" in desc:
                artist = desc.split("·", 1)[0].strip()
        if artist and title:
            return f"{artist} - {title}"
        if title:
            return title
    except Exception:  # noqa: BLE001
        pass

    # Fallback: oEmbed (returns track title only)
    try:
        endpoint = f"https://open.spotify.com/oembed?url={urllib.parse.quote(canonical_url, safe='')}"
        req = urllib.request.Request(endpoint, headers={"User-Agent": "Bandlizer"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        title = str(data.get("title", "")).strip()
        return title or None
    except Exception:  # noqa: BLE001
        return None


def _sanitize_filename(name: str) -> str:
    clean = _INVALID_FILENAME_RE.sub(" ", name).strip(" .")
    return re.sub(r"\s+", " ", clean) or "track"


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise SpotifyDownloadError(
            "Audio converter (ffmpeg) not found. Install imageio-ffmpeg:\n"
            "  pip install imageio-ffmpeg"
        ) from exc


def _convert_to_mp3(src: Path, dst: Path) -> None:
    ffmpeg = _find_ffmpeg()
    tmp = dst.with_suffix(".tmp.mp3")
    kwargs: dict = {"capture_output": True, "text": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(
        [ffmpeg, "-y", "-i", str(src), "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(tmp)],
        **kwargs,
    )
    if res.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        err = (res.stderr or res.stdout or "").strip().splitlines()
        tail = "\n".join(err[-4:]) if err else f"ffmpeg exited with code {res.returncode}"
        raise SpotifyDownloadError(f"Failed to convert audio to MP3:\n{tail}")
    tmp.replace(dst)


def download_spotify_track(
    url: str,
    output_root: Path | None = None,
    progress: ProgressCallback | None = None,
    cancel: CancelToken | None = None,
    force: bool = False,
) -> Path:
    """Resolve a Spotify track's title/artist and download audio locally via ``yt-dlp``."""
    report = progress or (lambda f, m: None)
    cancel = cancel or CancelToken()

    track_id, canonical_url = parse_spotify_track_url(url)
    root = Path(output_root) if output_root else downloads_dir()
    track_dir = root / track_id
    track_dir.mkdir(parents=True, exist_ok=True)

    if not force:
        existing = sorted(track_dir.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
        if existing:
            report(None, f"Using cached download: {existing[0].name}")
            return existing[0]

    if not ytdlp_available():
        raise SpotifyDownloadError(
            "yt-dlp is not installed in this environment.\n"
            "Install it with:  pip install yt-dlp"
        )

    cancel.raise_if_cancelled()
    report(None, "Looking up track on Spotify...")
    display_name = fetch_spotify_title(canonical_url)
    if not display_name:
        raise SpotifyDownloadError(
            "Could not fetch track details from Spotify. Check your internet connection and link."
        )

    safe_name = _sanitize_filename(display_name)
    final_mp3 = track_dir / f"{safe_name}.mp3"

    import yt_dlp

    def on_hook(d: dict) -> None:
        cancel.raise_if_cancelled()
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            if total > 0:
                frac = min(max(done / total, 0.0), 0.99)
                report(frac, f"Downloading audio... {frac * 100:.0f}%")
            else:
                report(None, "Downloading audio...")
        elif status == "finished":
            report(None, "Converting audio to MP3...")

    raw_template = str(track_dir / "_raw.%(ext)s")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": raw_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [on_hook],
    }

    report(None, f"Searching audio for {display_name}...")
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch1:{display_name} audio", download=True)
    except SeparationCancelled:
        for p in track_dir.glob("_raw.*"):
            p.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001
        for p in track_dir.glob("_raw.*"):
            p.unlink(missing_ok=True)
        raise SpotifyDownloadError(f"Audio download failed: {exc}") from exc

    cancel.raise_if_cancelled()
    raw_files = sorted(track_dir.glob("_raw.*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not raw_files:
        raise SpotifyDownloadError("No matching audio was downloaded for this track.")

    raw_file = raw_files[0]
    try:
        if raw_file.suffix.lower() == ".mp3":
            raw_file.replace(final_mp3)
        else:
            report(None, "Converting audio to MP3...")
            _convert_to_mp3(raw_file, final_mp3)
    finally:
        for p in track_dir.glob("_raw.*"):
            p.unlink(missing_ok=True)

    return final_mp3
