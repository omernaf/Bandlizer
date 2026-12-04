import pytest

from bandlizer.playlist import (
    PlaylistError,
    PlaylistTrack,
    clean_track_title,
    parse_spotify_embed_json,
    resolve_playlist_url,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Bohemian Rhapsody - Remastered 2011", "Bohemian Rhapsody"),
        ("Blinding Lights (Official Audio)", "Blinding Lights"),
        ("Uptown Funk (feat. Bruno Mars)", "Uptown Funk"),
        ("Hotel California [Live at Tokyo]", "Hotel California"),
        ("Smells Like Teen Spirit", "Smells Like Teen Spirit"),
    ],
)
def test_clean_track_title(raw, expected):
    assert clean_track_title(raw) == expected


def test_resolve_spotify_uris():
    assert resolve_playlist_url("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M") == (
        "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
    )
    assert resolve_playlist_url("spotify:album:1234567890123456789012") == (
        "https://open.spotify.com/album/1234567890123456789012"
    )
    with pytest.raises(PlaylistError):
        resolve_playlist_url("   ")


def test_parse_spotify_embed_json():
    payload = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {
                        "entity": {
                            "name": "Test Hits",
                            "subtitle": "Spotify",
                            "coverArt": {"sources": [{"url": "https://img/cover.jpg"}]},
                            "trackList": [
                                {
                                    "uri": "spotify:track:1111111111111111111111",
                                    "title": "Song A",
                                    "subtitle": "Artist\xa0One",
                                    "audioPreview": {"url": "https://p.scdn.co/mp3-preview/aaa"},
                                },
                                {
                                    "uri": "spotify:track:2222222222222222222222",
                                    "title": "Song A",
                                    "subtitle": "Artist One",  # duplicate -> deduplicated
                                },
                                {
                                    "uri": "spotify:track:3333333333333333333333",
                                    "title": "Song B",
                                    "subtitle": "Artist Two",
                                    "audioPreview": None,
                                },
                            ],
                        }
                    }
                }
            }
        }
    }
    pl = parse_spotify_embed_json(payload, "https://open.spotify.com/playlist/xyz")
    assert pl.name == "Test Hits"
    assert pl.owner == "Spotify"
    assert pl.thumbnail_url == "https://img/cover.jpg"
    assert len(pl.tracks) == 2
    assert pl.tracks[0] == PlaylistTrack(
        title="Song A",
        artist="Artist One",
        preview_url="https://p.scdn.co/mp3-preview/aaa",
        cover_url="https://img/cover.jpg",
        track_id="1111111111111111111111",
    )
    assert pl.tracks[1].preview_url is None
