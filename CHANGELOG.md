# Changelog

All notable changes to **Bandlizer** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.4] - 2026-12-04

### Added
- Bandle mode now highlights wrong guesses by the same artist in orange with `"Same artist!"` feedback instead of a red `✕`.

### Changed
- Moved the version label into the top-left **Bandlizer** Home button.
- Renamed Bandle's `"Next Mystery Song →"` button to `"Play Next →"`.
- Stem cache now retains only the **5 most recently used** regular tracks (LRU eviction); Bandle round audio and stems are kept in memory only and cleaned up automatically after each round.

### Fixed
- Fixed Bandle's Skip button & search dropdown interaction (`GuessInput.clear()` no longer re-opens the dropdown while focused, and `FocusOut` delays hiding briefly so clicks never miss).

## [0.1.3] - 2026-12-04

### Added
- Displayed the app version (`v0.1.3`) under the Bandlizer logo on the Landing Page.

### Fixed
- Moved `bandlizer` from `[project.gui-scripts]` to `[project.scripts]` and added `bandlizer-gui` under `[project.gui-scripts]` (used by `--install-desktop` Start Menu shortcuts). Running `bandlizer` in a terminal now stays attached to the console and all CLI flags (`--help`, `--version`, `--install-desktop`, `--bandle`, etc.) work reliably on Windows, while Start Menu / Taskbar launches remain console-free.

## [0.1.2] - 2026-12-04

### Changed
- Replaced `spotdl` with `yt-dlp` + `imageio-ffmpeg` for Spotify track link loading — cuts ~35 transitive dependencies, removes `rich<14` / `uvicorn<0.24` dependency conflicts, restores Python 3.10+ compatibility, and adds real download percentage progress with zero Windows console flashes.

## [0.1.1] - 2026-12-04

### Changed
- Included `spotdl` in core dependencies by default so `pip install bandlizer` works with Spotify track links out of the box (removed the `[spotify]` extra; minimum Python version is now 3.11).

## [0.1.0] - 2026-12-04

Initial release of Bandlizer — an offline, pip-installable desktop stem splitter, synchronized multi-track player, and Bandle playlist guessing game.

### Added

#### Stem Separation & Instrument Tagging
- Local offline stem separation via Meta's **HTDemucs** (`demucs-infer`), supporting `htdemucs` (4 stems), `htdemucs_ft` (fine-tuned 4 stems), and `htdemucs_6s` (6 stems: drums, bass, guitar, piano, other, vocals).
- Automatic hardware acceleration (CUDA GPU / Apple MPS) with automatic CPU fallback on GPU out-of-memory errors.
- Automatic offline instrument detection on the `other` stem using **MIT Audio Spectrogram Transformer (AST / AudioSet)** (`bandlizer.tagging`), displaying detected instrument tags on the `Other` strip and in Bandle mode.
- Content-addressed local stem cache (`StemCache`) storing atomic 24-bit FLAC stems and `manifest.json` metadata (including detected instrument tags) keyed by SHA-256 hash and model name.
- Pure-Python MP3/WAV/FLAC/OGG/AIFF decoding and encoding via `soundfile` (bundled libsndfile — no system `ffmpeg` required for local files).

#### Synchronized Multi-Track Studio Mixer
- Sample-accurate real-time audio mixer (`Mixer` + `sounddevice` `Player`) sharing a single playhead across all stems with click-free linear gain ramps, pause fade-out, and soft clipping.
- Per-track controls: color-coded left accent bar, `#1–#9` shortcut badges, mute (`M`), mute-others solo (`S`), double-click-to-reset volume slider, and **Reset Mix**.
- Bar-style mirrored peak waveforms (`WaveformView`) with shared loudness scaling, gradient played fill, hover scrub guide, and click/drag seeking.
- Background stem and current-mix export dialog supporting WAV, FLAC, and MP3.

#### Desktop UI & Landing Page
- **Obsidian Studio** dark theme with official 4-bar vector **Bandlizer** app icon (`icon.py`) in the window title bar, Alt+Tab switcher, and Windows taskbar (`AppUserModelID`).
- Always-accessible **Landing Page (`Home`)** with segmented **Home | Mixer | Bandle** navigation, drag-and-drop audio card, **Recent Separations** library, **Recent Playlists** chips, and an active-session **Resume** banner.
- Non-blocking `QThread` workers for separation, cache loading, Spotify downloads, playlist extraction, Bandle rounds, and export, with progress card and cancellation support.

#### Spotify & Bandle Game Mode
- Load single **Spotify track links** directly from the Home screen or `File → Open Spotify Link...` (`Ctrl+L`) using `spotdl` (optional `[spotify]` extra), with silent Windows subprocess wrapping (no terminal flashes), cached downloads, and `Artist - Track` display while loading.
- Built-in **Bandle Game Mode** (`Ctrl+B` or Landing Page launcher):
  - Zero-auth playlist/album extraction for public **Spotify**, **Deezer**, **Apple Music**, and **YouTube / YouTube Music** links.
  - Automatic 30-second preview fetching (Spotify embed previews with Deezer public Search API fallback) and album artwork retrieval.
  - Progressive per-instrument unlocking (`Drums → Bass → Piano → Guitar → Other → Muffled Vocals → Vocals`, skipping near-silent stems) with upfront `Other` instrument hints.
  - Pure-tone FFT-YIN pitch-tracked **Muffled Vocals** stage (`make_muffled_vocals`) right before **Vocals**, automatically swapping off when clear vocals unlock.
  - Live composite waveform of unlocked stems, searchable playlist autocomplete with inline **Guess** and **Skip →** buttons, attempt log, session streak & win counter, album art reveal card, and one-click **Open in Studio Mixer** handoff.
  - Bandle preview separations cached privately (`hidden=True`) so they don't clutter **Recent Separations**.

#### CLI & Desktop Integration
- Full `argparse` CLI on `bandlizer` / `python -m bandlizer`: `--help`, `--version`, positional file/track/playlist target, `--bandle`, `-m/--model`, `-d/--device`, `--install-desktop`, `--desktop-shortcut`, and `--uninstall-desktop`.
- Native desktop registration (`bandlizer.desktop`) generating a multi-resolution `.ico`/`.png` and Start Menu shortcut (with Windows `System.AppUserModel.ID` for Taskbar pinning) or Linux `.desktop` entry.
- Headless stem-splitting CLI (`bandlizer-split`) sharing the same separation service and cache.
