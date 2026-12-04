"""Download a Spotify track locally via ``spotdl`` so Bandlizer can separate it."""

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


class SpotifyDownloadError(RuntimeError):
    """Raised when a Spotify URL is invalid or spotdl fails to download it."""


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


def spotdl_available() -> bool:
    return importlib.util.find_spec("spotdl") is not None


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


def fetch_spotify_title(canonical_url: str, timeout: float = 3.0) -> str | None:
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


def _subprocess_kwargs() -> dict:
    kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kwargs


def _has_ffmpeg() -> bool:
    if shutil.which("ffmpeg"):
        return True
    spotdl_dir = Path.home() / ".spotdl"
    return (spotdl_dir / "ffmpeg.exe").is_file() or (spotdl_dir / "ffmpeg").is_file()


_WIN_QUIET_SPOTDL = (
    "import asyncio, runpy, subprocess, sys\n"
    "_FLAG = subprocess.CREATE_NO_WINDOW\n"
    "_orig_popen = subprocess.Popen\n"
    "class _QuietPopen(_orig_popen):\n"
    "    def __init__(self, *a, **kw):\n"
    "        kw['creationflags'] = kw.get('creationflags', 0) | _FLAG\n"
    "        super().__init__(*a, **kw)\n"
    "subprocess.Popen = _QuietPopen\n"
    "_orig_exec = asyncio.create_subprocess_exec\n"
    "async def _quiet_exec(*a, **kw):\n"
    "    kw['creationflags'] = kw.get('creationflags', 0) | _FLAG\n"
    "    return await _orig_exec(*a, **kw)\n"
    "asyncio.create_subprocess_exec = _quiet_exec\n"
    "sys.argv = ['spotdl', *sys.argv[1:]]\n"
    "runpy.run_module('spotdl', run_name='__main__')\n"
)


def _run_spotdl(
    args: list[str],
    progress: ProgressCallback,
    cancel: CancelToken,
    status_prefix: str,
) -> list[str]:
    if sys.platform == "win32":
        # Patch subprocess.Popen inside spotdl so nested ffmpeg/yt-dlp calls
        # also inherit CREATE_NO_WINDOW and never flash a console window.
        cmd = [sys.executable, "-c", _WIN_QUIET_SPOTDL, *args]
    else:
        cmd = [sys.executable, "-m", "spotdl", *args]
    proc = subprocess.Popen(cmd, **_subprocess_kwargs())
    lines: list[str] = []
    assert proc.stdout is not None
    try:
        for raw_line in proc.stdout:
            if cancel.cancelled:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise SeparationCancelled()
            line = raw_line.strip()
            if line:
                lines.append(line)
                # Surface concise, readable status lines to the progress card
                if any(k in line.lower() for k in ("found", "download", "skip", "convert", "ffmpeg")):
                    progress(None, f"{status_prefix}: {line[:90]}")
        rc = proc.wait()
    except BaseException:
        if proc.poll() is None:
            proc.terminate()
        raise

    cancel.raise_if_cancelled()
    if rc != 0:
        tail = "\n".join(lines[-6:]) if lines else f"spotdl exited with code {rc}"
        raise SpotifyDownloadError(f"spotdl failed:\n{tail}")
    return lines


def download_spotify_track(
    url: str,
    output_root: Path | None = None,
    progress: ProgressCallback | None = None,
    cancel: CancelToken | None = None,
    force: bool = False,
) -> Path:
    """Download a Spotify track via spotdl and return the local MP3 path."""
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

    if not spotdl_available():
        raise SpotifyDownloadError(
            "spotdl is not installed in this environment.\n"
            'Install it with:  pip install "bandlizer[spotify]"'
        )

    cancel.raise_if_cancelled()
    if not _has_ffmpeg():
        report(None, "Setting up audio converter (first time only)...")
        _run_spotdl(["--download-ffmpeg"], report, cancel, "Setup")

    report(None, "Fetching track from Spotify...")
    _run_spotdl(
        ["download", canonical_url, "--output", str(track_dir), "--format", "mp3"],
        report,
        cancel,
        "Downloading",
    )

    mp3s = sorted(track_dir.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not mp3s:
        raise SpotifyDownloadError(
            "spotdl finished without producing an MP3 file. "
            "The track may be unavailable or region-restricted."
        )
    return mp3s[0]
