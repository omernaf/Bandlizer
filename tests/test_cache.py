import numpy as np

from bandlizer.cache import StemCache, file_hash


def test_store_lookup_load(tmp_path):
    src = tmp_path / "song.mp3"
    src.write_bytes(b"fake audio bytes")
    digest = file_hash(src)
    cache = StemCache(tmp_path / "cache")
    assert cache.lookup(digest, "htdemucs") is None

    rng = np.random.default_rng(0)
    stems = (rng.standard_normal((4, 1000, 2)) * 0.1).astype(np.float32)
    names = ["drums", "bass", "other", "vocals"]
    d = cache.store(digest, "htdemucs", names, stems, 44100, source_name="song.mp3")

    assert cache.lookup(digest, "htdemucs") == d
    assert cache.lookup(digest, "htdemucs_6s") is None  # model is part of the key
    loaded = cache.load(d)
    assert loaded.names == names
    assert loaded.sample_rate == 44100
    np.testing.assert_allclose(loaded.stems, stems, atol=1e-5)  # 24-bit FLAC
    assert cache.size_bytes() > 0
    cache.clear()
    assert cache.lookup(digest, "htdemucs") is None


def test_hash_is_content_based(tmp_path):
    a = tmp_path / "a.mp3"
    b = tmp_path / "renamed.mp3"
    a.write_bytes(b"x" * 5000)
    b.write_bytes(b"x" * 5000)
    assert file_hash(a) == file_hash(b)
    b.write_bytes(b"x" * 4999 + b"y")
    assert file_hash(a) != file_hash(b)


def test_incomplete_entry_is_a_miss(tmp_path):
    cache = StemCache(tmp_path)
    stems = np.zeros((2, 10, 2), np.float32)
    d = cache.store("ab" * 32, "m", ["x", "y"], stems, 44100)
    (d / "y.flac").unlink()
    assert cache.lookup("ab" * 32, "m") is None
    assert cache.list_entries() == []


def test_list_entries_returns_valid_entries(tmp_path):
    cache = StemCache(tmp_path)
    stems = np.zeros((2, 44100, 2), np.float32)
    cache.store("aa" * 32, "htdemucs", ["drums", "bass"], stems, 44100, source_name="first.mp3")
    cache.store("bb" * 32, "htdemucs_6s", ["drums", "bass"], stems, 44100, source_name="second.mp3")
    entries = cache.list_entries()
    assert len(entries) == 2
    names = {e.source_name for e in entries}
    assert names == {"first.mp3", "second.mp3"}
    assert all(e.duration == 1.0 for e in entries)


def test_hidden_and_legacy_preview_entries_pruned(tmp_path):
    cache = StemCache(tmp_path)
    stems = np.zeros((2, 44100, 2), np.float32)
    cache.store("aa" * 32, "htdemucs", ["drums", "bass"], stems, 44100, source_name="normal.mp3")
    cache.store("bb" * 32, "htdemucs", ["drums", "bass"], stems, 44100, source_name="bandle.mp3", hidden=True)
    assert [e.source_name for e in cache.list_entries()] == ["normal.mp3"]
    assert len(cache.list_entries(include_hidden=True)) == 2
    # prune() deletes hidden Bandle entries from disk
    removed = cache.prune()
    assert len(removed) == 1
    assert [e.source_name for e in cache.list_entries(include_hidden=True)] == ["normal.mp3"]


def test_lru_pruning_keeps_five_most_recent(tmp_path):
    import os

    cache = StemCache(tmp_path, max_entries=5)
    stems = np.zeros((2, 100, 2), np.float32)
    dirs = []
    for i in range(7):
        d = cache.store(f"{i:02x}" * 32, "htdemucs", ["drums", "bass"], stems, 44100, source_name=f"s{i}.mp3")
        # Assign distinct increasing mtimes so ordering is deterministic
        os.utime(d / "manifest.json", (1000 + i * 10, 1000 + i * 10))
        dirs.append(d)
    cache.prune()
    kept = [e.source_name for e in cache.list_entries()]
    assert kept == ["s6.mp3", "s5.mp3", "s4.mp3", "s3.mp3", "s2.mp3"]
    assert not dirs[0].exists() and not dirs[1].exists()

    # Touching s2 bumps it to newest, so adding s7 evicts s3 instead of s2
    os.utime(dirs[2] / "manifest.json", (2000, 2000))
    d7 = cache.store("77" * 32, "htdemucs", ["drums", "bass"], stems, 44100, source_name="s7.mp3")
    os.utime(d7 / "manifest.json", (2010, 2010))
    cache.prune()
    kept2 = [e.source_name for e in cache.list_entries()]
    assert kept2 == ["s7.mp3", "s2.mp3", "s6.mp3", "s5.mp3", "s4.mp3"]
    assert not dirs[3].exists()
