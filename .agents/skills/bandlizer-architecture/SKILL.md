---
name: bandlizer-architecture
description: >-
  Architectural map, module conventions, threading invariants, UI design tokens,
  and Windows/Qt gotchas for developing Bandlizer. Load this skill whenever
  working on features, bug fixes, or refactors in the Bandlizer codebase.
---

# Bandlizer — Codebase & Architecture Skill

Bandlizer is a pip-installable PySide6 desktop application (`src/` layout, Hatchling build backend, Python >=3.10) for local HTDemucs stem separation, sample-synced multi-track mixing, AST instrument tagging, Spotify track loading, and Bandle playlist guessing.

## Module Map

| Path | Responsibility |
|---|---|
| `src/bandlizer/app.py` | Main `bandlizer` CLI (`argparse`) & GUI bootstrap; attaches Windows parent console for CLI-only flags (`--help`, `--install-desktop`, etc.). |
| `src/bandlizer/cli.py` | Headless `bandlizer-split` CLI sharing `SeparationService` and `StemCache`. |
| `src/bandlizer/config.py` | `SAMPLE_RATE = 44100`, `MODELS` catalog, `cache_dir()` (`BANDLIZER_CACHE_DIR` override), `downloads_dir()`. |
| `src/bandlizer/desktop.py` | Pure-Python `.ico` packer + Windows Start Menu `.lnk` (with `System.AppUserModel.ID = Bandlizer.Desktop.App`) & Linux `.desktop` installer/uninstaller. |
| `src/bandlizer/audio_io.py` | `load_audio`, `save_audio`, `resample` (`scipy.signal.resample_poly`), `compute_peaks`. Uses `soundfile` (bundled libsndfile with MP3 support — no ffmpeg needed for local I/O). |
| `src/bandlizer/cache.py` | Content-addressed `StemCache` (`<sha256[:20]>_<model>/manifest.json` + 24-bit `*.flac`) with `stem_tags` and 5-track LRU pruning (`max_entries=5`, `touch()`, `prune()`). |
| `src/bandlizer/service.py` | `SeparationService`: orchestrates hash → cache lookup → decode → separate → AST tag `other` → atomic cache store, plus `load_cached(entry)`. |
| `src/bandlizer/separation/` | `base.py` (`Separator` protocol, `CancelToken`, `SeparationCancelled`) and `demucs_backend.py` (`DemucsSeparator` via `demucs-infer` with segment progress callbacks and CUDA OOM → CPU fallback). |
| `src/bandlizer/tagging.py` | Lazy-loaded offline `InstrumentTagger` (`MIT/ast-finetuned-audioset-10-10-0.4593` via `transformers`) with curated AudioSet instrument whitelist and parent-label suppression. Best-effort: failures never break separation. |
| `src/bandlizer/spotify.py` | Single Spotify track URL parser, `Artist - Track` metadata lookup (`HTMLParser` on `music:musician_description` / `og:title` + oEmbed fallback), and in-process `yt-dlp` + `imageio-ffmpeg` downloader (with `CREATE_NO_WINDOW`). |
| `src/bandlizer/playlist.py` | Zero-auth playlist/album extractor (Spotify embed `__NEXT_DATA__`, Deezer API, Apple Music, YouTube) and 30-second MP3 preview resolver (Spotify `audioPreview` → Deezer public Search API fallback). |
| `src/bandlizer/bandle.py` | Pure-Python `BandleRound` & `BandleSession` state machine, autocomplete `rank_suggestions`, and `make_muffled_vocals` (FFT-YIN pitch-tracked pure warm-tone resynthesizer so zero voice/lyrics are heard). |
| `src/bandlizer/playback/` | `mixer.py` (pure-numpy lock-protected `Mixer` with single shared `position` playhead and click-free gain ramps) and `player.py` (`sounddevice.OutputStream` kept running continuously, fading to silence on pause). |
| `src/bandlizer/ui/` | PySide6 UI: `theme.py` (Obsidian Studio QSS), `icon.py` (official 4-bar logo & Windows AppUserModelID), `main_window.py`, `landing_page.py`, `bandle_page.py`, `guess_input.py`, `track_strip.py`, `waveform.py`, `workers.py`, `export_dialog.py`. |

## Critical Invariants & Design Rules

1. **Threading:**
   - Never run inference, downloads, playlist HTTP calls, or disk I/O on the Qt UI thread. Use `QThread` workers in `ui/workers.py`.
   - The PortAudio audio callback (`Player._callback`) must ONLY touch lock-protected `Mixer` state — never Qt widgets. UI playhead updates run on a 30 Hz `QTimer` polling `player.position_seconds`.
   - Audio-finished notification crosses from PortAudio thread to Qt UI thread via a `Qt.ConnectionType.QueuedConnection` signal.
2. **Bandle Mode Rules:**
   - Never leak the mystery song's filename/title in progress text, window title, or Recent Separations (`use_cache=False` in `SeparationService.process`, and delete temporary preview MP3 immediately after loading into RAM).
   - `Muffled Vocals` is inserted right before `Vocals` (`UNLOCK_PRIORITY`: `muffled vocals = 9`, `vocals = 10`), and `Vocals` is always last. Once `Vocals` unlocks (or round finishes), `Muffled Vocals` automatically mutes in `unlocked_stem_indices` so vocals don't double up.
   - `Open in Studio Mixer` uses the original clean `prepared.loaded` stems (without `muffled vocals`).
   - Do not mention "preview" on the Landing Page.
3. **Solo (`S`) Button Behavior:**
   - `S` on `TrackStrip` is an action button (not a latched toggle): clicking `S` on track `i` unmutes track `i` and force-mutes (`M` checked) all other tracks.
4. **UI Design Tokens ("Obsidian Studio"):**
   - Surfaces: `#0f1117` (window), `#13161f` (header/transport dock), `#161922` (cards), `#0b0d12` (waveform/recessed well), `#222736` (borders).
   - Accents: `#6366f1` → `#7c3aed` (primary indigo/violet), `#1db954` (Spotify), `#f59e0b` → `#f43f5e` (Bandle).
   - Stem colors (`STEM_COLORS`): drums `#f43f5e`, bass `#a855f7`, vocals `#fbbf24`, muffled vocals `#fb923c`, other `#38bdf8`, guitar `#34d399`, piano `#22d3ee`.

## Solved Windows / Qt Gotchas (Do Not Regress!)

- **Silent `ffmpeg` conversion:** `_convert_to_mp3` in `spotify.py` uses `imageio_ffmpeg.get_ffmpeg_exe()` with `CREATE_NO_WINDOW` on Windows so converting `yt-dlp` downloads never flashes a console window.
- **Skip button & search dropdown:** Keep `Skip` on the top horizontal row next to `Guess` (above `GuessInput.popup`), never below the popup — otherwise `FocusOut` collapses the popup before `mouseRelease` and swallows the click.
- **Qt `&` mnemonics:** Escape literal ampersands in `QPushButton` labels as `&&` (e.g. `"Give Up && Reveal"`).
- **Windows CLI vs GUI scripts:** `bandlizer` lives under `[project.scripts]` (console-attached so `--help`, `--version`, `--install-desktop` print natively in PowerShell/cmd), while `bandlizer-gui` lives under `[project.gui-scripts]` and is targeted by Start Menu shortcuts (`desktop.py`) so desktop launches have zero terminal window.
- **`.venv` live imports:** `.venv\Lib\site-packages\_bandlizer.pth` uses `import sys; sys.path.insert(0, r"D:\Projects\Bandlizer\src")` so edits under `src/` take effect immediately even if `bandlizer.exe` is running.
- **Worker chaining:** When chaining `PlaylistLoadWorker` → `BandleRoundWorker`, set a flag (`_pending_bandle_start`) and start the next worker inside `_on_worker_finished` (not `QTimer.singleShot(0)` from `succeeded`) to avoid a race where `self.worker` is not yet cleared.
