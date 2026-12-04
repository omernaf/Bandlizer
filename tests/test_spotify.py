import pytest

from bandlizer.spotify import (
    SpotifyDownloadError,
    download_spotify_track,
    parse_spotify_track_url,
)

TRACK_ID = "4cOdK2wGLETKBW3PvgPWqT"


@pytest.mark.parametrize(
    "raw",
    [
        f"https://open.spotify.com/track/{TRACK_ID}",
        f"https://open.spotify.com/track/{TRACK_ID}?si=abc123def",
        f"https://open.spotify.com/intl-en/track/{TRACK_ID}?si=xyz",
        f"open.spotify.com/track/{TRACK_ID}",
        f"spotify:track:{TRACK_ID}",
    ],
)
def test_parse_valid_track_urls(raw):
    tid, canonical = parse_spotify_track_url(raw)
    assert tid == TRACK_ID
    assert canonical == f"https://open.spotify.com/track/{TRACK_ID}"


@pytest.mark.parametrize(
    "raw,expected_hint",
    [
        ("", "paste"),
        ("https://open.spotify.com/album/1234567890123456789012", "album"),
        ("https://open.spotify.com/playlist/1234567890123456789012", "playlist"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ", "Unrecognized"),
    ],
)
def test_parse_invalid_urls(raw, expected_hint):
    with pytest.raises(SpotifyDownloadError, match=expected_hint):
        parse_spotify_track_url(raw)


def test_download_uses_cached_mp3(tmp_path):
    track_dir = tmp_path / TRACK_ID
    track_dir.mkdir()
    cached_mp3 = track_dir / "Artist - Song.mp3"
    cached_mp3.write_bytes(b"fake mp3")

    got = download_spotify_track(f"https://open.spotify.com/track/{TRACK_ID}", output_root=tmp_path)
    assert got == cached_mp3
