"""Zero-auth playlist extraction and 30-second MP3 preview fetching.

Supports public Spotify, Deezer, Apple Music, and YouTube / YouTube Music
playlists and albums without requiring any API keys. Previews use Spotify's
embedded 30-second preview URLs when available and fall back to Deezer's free
public search API (inspired by SpotifySongless).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from bandlizer.config import downloads_dir

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

DEEZER_SEARCH_API = "https://api.deezer.com/search"


class PlaylistError(RuntimeError):
    """Raised when a playlist URL cannot be parsed or loaded."""


class PreviewUnavailableError(RuntimeError):
    """Raised when no 30-second preview can be found for a track."""


@dataclass(frozen=True)
class PlaylistTrack:
    title: str
    artist: str
    preview_url: str | None = None
    cover_url: str | None = None
    track_id: str = ""

    @property
    def display(self) -> str:
        return f"{self.title} - {self.artist}" if self.artist else self.title

    @property
    def unique_key(self) -> str:
        return f"{self.title.strip().lower()}::{self.artist.strip().lower()}"


@dataclass
class PlaylistData:
    name: str
    owner: str
    url: str
    tracks: list[PlaylistTrack]
    thumbnail_url: str | None = None


@dataclass
class PreviewDownload:
    track: PlaylistTrack
    audio_path: Path
    cover_bytes: bytes | None = None


# ------------------------------------------------------------------ HTTP helpers
def _http_get(url: str, timeout: float = 10.0, extra_headers: dict[str, str] | None = None) -> tuple[bytes, str]:
    headers = dict(_HEADERS)
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.geturl()


def _http_get_json(url: str, timeout: float = 10.0) -> dict:
    raw, _ = _http_get(url, timeout=timeout)
    return json.loads(raw.decode("utf-8", errors="replace"))


def _http_get_text(url: str, timeout: float = 12.0, extra_headers: dict[str, str] | None = None) -> tuple[str, str]:
    raw, final_url = _http_get(url, timeout=timeout, extra_headers=extra_headers)
    return raw.decode("utf-8", errors="replace"), final_url


# ------------------------------------------------------------------ Title cleaning
def clean_track_title(title: str) -> str:
    """Strip Spotify/YouTube metadata noise (remaster, feat., live, official video)."""
    if not title:
        return ""
    cleaned = re.sub(
        r"[\(\[\-]\s*(?:feat\.?|ft\.?|with|prod\.?)\b[^\)\]\-]*[\)\]]?",
        "",
        title,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"[\(\[\-]\s*(?:\d{4}\s*)?(?:remaster(?:ed)?|mix(?:ed)?|live|bonus track|deluxe|"
        r"version|edit|mono|stereo|anniversary|expanded|re-recorded|soundtrack|"
        r"official\s*(?:music\s*)?(?:audio|video)?|lyric\s*video|lyrics?|visualizer|mv|4k|hd)"
        r"[^\)\]\-]*[\)\]]?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s*-\s*$", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _clean_youtube_title(title: str, artist: str = "") -> str:
    if not title:
        return ""
    if " - " in title:
        _, rhs = title.split(" - ", 1)
        title = rhs
    return clean_track_title(title)


# ------------------------------------------------------------------ URL resolution
def resolve_playlist_url(raw: str) -> str:
    """Normalize URIs and follow redirects for shortened share links."""
    url = (raw or "").strip()
    if not url:
        raise PlaylistError("Please paste a playlist or album link.")

    if url.startswith("spotify:playlist:"):
        return f"https://open.spotify.com/playlist/{url.split(':')[-1]}"
    if url.startswith("spotify:album:"):
        return f"https://open.spotify.com/album/{url.split(':')[-1]}"
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if any(d in host for d in ("open.spotify.com", "deezer.com", "music.apple.com", "youtube.com", "youtu.be")):
        return url

    # Shortened links (spotify.link, spoti.fi, deezer.page.link, etc.)
    try:
        text, final_url = _http_get_text(url, timeout=10.0)
        if any(k in final_url for k in ("/playlist/", "/album/", "list=")):
            return final_url
        for pat in (
            r"https?://open\.spotify\.com/(?:intl-[a-z-]+/)?(?:playlist|album)/[A-Za-z0-9]+",
            r"https?://(?:www\.)?deezer\.com/(?:[a-z]{2}/)?(?:playlist|album)/\d+",
        ):
            m = re.search(pat, text)
            if m:
                return m.group(0)
        return final_url
    except Exception:  # noqa: BLE001
        return url


# ------------------------------------------------------------------ Spotify embed
_SPOTIFY_COLLECTION_RE = re.compile(
    r"open\.spotify\.com/(?:intl-[a-z-]+/)?(playlist|album)/([A-Za-z0-9]{22})",
    re.IGNORECASE,
)


def parse_spotify_embed_json(data: dict, url: str) -> PlaylistData:
    """Parse ``__NEXT_DATA__`` JSON from ``open.spotify.com/embed/(playlist|album)/<id>``."""
    entity = (
        data.get("props", {})
        .get("pageProps", {})
        .get("state", {})
        .get("data", {})
        .get("entity", {})
    )
    if not entity or not entity.get("trackList"):
        raise PlaylistError("No playable tracks found in this Spotify playlist/album (it may be private or empty).")

    name = str(entity.get("name") or entity.get("title") or "Spotify Playlist").strip()
    owner = str(entity.get("subtitle") or "").strip()

    # Cover art
    thumb = None
    vi_imgs = entity.get("visualIdentity", {}).get("image") or []
    if isinstance(vi_imgs, list) and vi_imgs:
        thumb = vi_imgs[0].get("url")
    if not thumb:
        cover_sources = entity.get("coverArt", {}).get("sources") or []
        if cover_sources:
            thumb = cover_sources[0].get("url")

    tracks: list[PlaylistTrack] = []
    seen: set[str] = set()
    for item in entity.get("trackList", []):
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        # Subtitle often uses non-breaking spaces around commas
        artist = str(item.get("subtitle") or "").replace("\xa0", " ").strip()
        if not artist and owner:
            artist = owner
        preview_obj = item.get("audioPreview") or {}
        preview_url = preview_obj.get("url") if isinstance(preview_obj, dict) else None
        uri = str(item.get("uri") or "")
        track_id = uri.split(":")[-1] if uri.startswith("spotify:track:") else ""
        t = PlaylistTrack(title=title, artist=artist, preview_url=preview_url, cover_url=thumb, track_id=track_id)
        if t.unique_key not in seen:
            seen.add(t.unique_key)
            tracks.append(t)

    if not tracks:
        raise PlaylistError("Could not extract any tracks from this Spotify link.")
    return PlaylistData(name=name, owner=owner, url=url, tracks=tracks, thumbnail_url=thumb)


def _extract_spotify_collection(kind: str, collection_id: str, orig_url: str) -> PlaylistData:
    embed_url = f"https://open.spotify.com/embed/{kind}/{collection_id}"
    html_text, _ = _http_get_text(embed_url, timeout=12.0)
    m = re.search(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', html_text, re.DOTALL)
    if not m:
        raise PlaylistError("Could not read Spotify playlist metadata. Make sure the playlist is public.")
    return parse_spotify_embed_json(json.loads(m.group(1)), orig_url)


# ------------------------------------------------------------------ Deezer
_DEEZER_RE = re.compile(r"deezer\.com/(?:[a-z]{2}/)?(playlist|album)/(\d+)", re.IGNORECASE)


def _extract_deezer_collection(kind: str, item_id: str, orig_url: str) -> PlaylistData:
    meta = _http_get_json(f"https://api.deezer.com/{kind}/{item_id}")
    if "error" in meta:
        raise PlaylistError(f"Deezer error: {meta['error'].get('message', 'unknown error')}")
    name = str(meta.get("title") or f"Deezer {kind.capitalize()}")
    if kind == "playlist":
        owner = str(meta.get("creator", {}).get("name") or "")
        thumb = meta.get("picture_medium") or meta.get("picture_big") or meta.get("picture_small")
        raw_tracks = []
        next_url: str | None = f"https://api.deezer.com/playlist/{item_id}/tracks?limit=100"
        while next_url and len(raw_tracks) < 1000:
            page = _http_get_json(next_url)
            if "error" in page:
                break
            items = page.get("data") or []
            if not items:
                break
            raw_tracks.extend(items)
            next_url = page.get("next")
            if next_url:
                time.sleep(0.04)
    else:
        owner = str(meta.get("artist", {}).get("name") or "")
        thumb = meta.get("cover_medium") or meta.get("cover_big") or meta.get("cover_small")
        raw_tracks = meta.get("tracks", {}).get("data") or []

    tracks: list[PlaylistTrack] = []
    seen: set[str] = set()
    for tr in raw_tracks:
        title = str(tr.get("title") or "").strip()
        if not title:
            continue
        artist = str(tr.get("artist", {}).get("name") or owner or "").strip()
        cover = tr.get("album", {}).get("cover_big") or tr.get("album", {}).get("cover_medium") or thumb
        t = PlaylistTrack(
            title=title,
            artist=artist,
            preview_url=tr.get("preview") or None,
            cover_url=cover,
            track_id=str(tr.get("id") or ""),
        )
        if t.unique_key not in seen:
            seen.add(t.unique_key)
            tracks.append(t)

    if not tracks:
        raise PlaylistError("No tracks found in this Deezer playlist/album.")
    return PlaylistData(name=name, owner=owner, url=orig_url, tracks=tracks, thumbnail_url=thumb)


# ------------------------------------------------------------------ Apple Music
def _extract_apple_music(url: str) -> PlaylistData:
    html_text, _ = _http_get_text(url, timeout=12.0)
    thumb = None
    og = re.search(r'<meta[^>]*property=["\']og:image["\'][^>]*content=["\']([^"\']+)["\']', html_text)
    if og:
        thumb = og.group(1)

    m = re.search(r'<script[^>]*id=["\']serialized-server-data["\'][^>]*>([\s\S]*?)</script>', html_text)
    if not m:
        raise PlaylistError("Could not extract playlist data from this Apple Music link.")
    data = json.loads(m.group(1).strip())
    sections = data.get("data", [{}])[0].get("data", {}).get("sections", [])
    name = "Apple Music"
    tracks: list[PlaylistTrack] = []
    seen: set[str] = set()
    for sec in sections:
        sid = sec.get("id", "")
        if "header" in sid and sec.get("items"):
            name = sec["items"][0].get("title", name)
        if "track-list" in sid or sid.startswith("track-"):
            for it in sec.get("items", []):
                title = str(it.get("title") or "").strip()
                artist = str(it.get("artistName") or "").strip()
                if not artist and it.get("subtitleLinks"):
                    artist = str(it["subtitleLinks"][0].get("title") or "").strip()
                if not title:
                    continue
                t = PlaylistTrack(title=title, artist=artist)
                if t.unique_key not in seen:
                    seen.add(t.unique_key)
                    tracks.append(t)
    if not tracks:
        raise PlaylistError("No tracks found in this Apple Music link.")
    return PlaylistData(name=name, owner="Apple Music", url=url, tracks=tracks, thumbnail_url=thumb)


# ------------------------------------------------------------------ YouTube
def _extract_youtube(url: str) -> PlaylistData:
    parsed = urllib.parse.urlparse(url)
    list_id = urllib.parse.parse_qs(parsed.query).get("list", [None])[0]
    fetch_url = f"https://www.youtube.com/playlist?list={list_id}" if list_id else url
    html_text, _ = _http_get_text(
        fetch_url,
        timeout=12.0,
        extra_headers={"Cookie": "CONSENT=YES+cb.20210328-17-p0.en+FX+111;"},
    )
    m = re.search(r"ytInitialData\s*=\s*({[\s\S]+?});\s*</script>", html_text)
    if not m:
        raise PlaylistError("Could not extract tracks from this YouTube playlist.")
    data = json.loads(m.group(1))
    name = (
        data.get("metadata", {}).get("playlistMetadataRenderer", {}).get("title")
        or data.get("microformat", {}).get("microformatDataRenderer", {}).get("title")
        or "YouTube Playlist"
    )

    found: list[tuple[str, str]] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            if "playlistVideoRenderer" in node:
                v = node["playlistVideoRenderer"]
                t = v.get("title", {}).get("runs", [{}])[0].get("text") or v.get("title", {}).get("simpleText")
                a = (
                    v.get("shortBylineText", {}).get("runs", [{}])[0].get("text")
                    or v.get("shortBylineText", {}).get("simpleText")
                    or ""
                )
                if t and t not in ("[Deleted video]", "[Private video]"):
                    found.append((_clean_youtube_title(t, a), a.replace(" - Topic", "").strip()))
            for val in node.values():
                walk(val)
        elif isinstance(node, list):
            for it in node:
                walk(it)

    walk(data)
    tracks: list[PlaylistTrack] = []
    seen: set[str] = set()
    for title, artist in found:
        if not title:
            continue
        t = PlaylistTrack(title=title, artist=artist)
        if t.unique_key not in seen:
            seen.add(t.unique_key)
            tracks.append(t)
    if not tracks:
        raise PlaylistError("No playable videos found in this YouTube playlist.")
    return PlaylistData(name=name, owner="YouTube", url=url, tracks=tracks)


# ------------------------------------------------------------------ Universal entry point
def extract_playlist(url: str) -> PlaylistData:
    """Extract a public playlist or album from Spotify, Deezer, Apple Music, or YouTube."""
    resolved = resolve_playlist_url(url)
    lower = resolved.lower()

    sp_m = _SPOTIFY_COLLECTION_RE.search(resolved)
    if sp_m:
        return _extract_spotify_collection(sp_m.group(1).lower(), sp_m.group(2), url)

    dz_m = _DEEZER_RE.search(resolved)
    if dz_m:
        return _extract_deezer_collection(dz_m.group(1).lower(), dz_m.group(2), url)

    if "music.apple.com" in lower and ("/playlist/" in lower or "/album/" in lower):
        return _extract_apple_music(resolved)

    if any(h in lower for h in ("youtube.com", "youtu.be")) and ("list=" in lower or "/playlist" in lower):
        return _extract_youtube(resolved)

    raise PlaylistError(
        "Unsupported playlist link. Paste a public Spotify, Deezer, Apple Music, "
        "or YouTube playlist/album URL."
    )


# ------------------------------------------------------------------ 30-second preview fetcher
def search_deezer_preview(artist: str, title: str) -> tuple[str | None, str | None]:
    """Query Deezer's free public API for a 30s MP3 preview URL and album cover URL."""
    clean_t = clean_track_title(title)
    # Use primary artist when multiple comma-separated artists are listed
    primary_artist = artist.split(",")[0].strip() if artist else ""
    queries: list[str] = []
    if primary_artist and clean_t:
        queries.append(f'artist:"{primary_artist}" track:"{clean_t}"')
    if primary_artist and title and title != clean_t:
        queries.append(f'artist:"{primary_artist}" track:"{title.strip()}"')
    if primary_artist and clean_t:
        queries.append(f"{primary_artist} {clean_t}")
    if clean_t and clean_t not in queries:
        queries.append(clean_t)

    for q in queries:
        params = urllib.parse.urlencode({"q": q, "limit": 5})
        url = f"{DEEZER_SEARCH_API}?{params}"
        for _attempt in range(2):
            try:
                data = _http_get_json(url, timeout=6.0)
            except Exception:  # noqa: BLE001
                break
            if "error" in data:
                if data["error"].get("code") == 4:
                    time.sleep(0.25)
                    continue
                break
            for item in data.get("data") or []:
                prev = item.get("preview")
                if prev:
                    cover = item.get("album", {}).get("cover_big") or item.get("album", {}).get("cover_medium")
                    return prev, cover
            break
    return None, None


def _preview_cache_path(track: PlaylistTrack, cache_root: Path | None = None) -> Path:
    root = (Path(cache_root) if cache_root else downloads_dir()) / "previews"
    root.mkdir(parents=True, exist_ok=True)
    key = track.track_id or hashlib.sha256(track.unique_key.encode("utf-8")).hexdigest()[:20]
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", key)
    return root / f"{safe}.mp3"


def fetch_preview_mp3(track: PlaylistTrack, cache_root: Path | None = None) -> PreviewDownload:
    """Download (or reuse cached) 30-second MP3 preview + optional album cover bytes."""
    audio_path = _preview_cache_path(track, cache_root)
    cover_url = track.cover_url
    preview_url = track.preview_url

    # Grab cover art / fallback preview from Deezer if needed
    need_audio = not (audio_path.is_file() and audio_path.stat().st_size > 4096)
    if need_audio or not cover_url:
        dz_preview, dz_cover = search_deezer_preview(track.artist, track.title)
        if not preview_url and dz_preview:
            preview_url = dz_preview
        if dz_cover:
            cover_url = dz_cover  # Deezer track-specific album art beats playlist thumbnail

    if need_audio:
        if not preview_url:
            raise PreviewUnavailableError(f"No 30-second preview available for {track.display}")
        raw_audio, _ = _http_get(preview_url, timeout=12.0)
        if len(raw_audio) < 4096:
            raise PreviewUnavailableError(f"Preview audio for {track.display} was empty.")
        tmp = audio_path.with_suffix(".tmp")
        tmp.write_bytes(raw_audio)
        tmp.replace(audio_path)

    cover_bytes: bytes | None = None
    if cover_url:
        try:
            cover_bytes, _ = _http_get(cover_url, timeout=6.0)
        except Exception:  # noqa: BLE001
            cover_bytes = None

    return PreviewDownload(track=track, audio_path=audio_path, cover_bytes=cover_bytes)
