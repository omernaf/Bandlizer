# Bandlizer

Bandlizer is a local, pip-installable desktop application that splits songs into individual instrument stems (`drums`, `bass`, `vocals`, `other`, and optionally `guitar` and `piano`), plays them back in **sample-accurate sync**, automatically identifies the instruments inside `other`, and includes a built-in **Bandle** playlist guessing game.

## Highlights

- **Local AI Stem Separation:** Runs Meta's open-source [HTDemucs](https://github.com/facebookresearch/demucs) (MIT licence) locally via [`demucs-infer`](https://github.com/openmirlab/demucs-infer). Weights download once and run offline afterwards on GPU (CUDA / Apple MPS) with automatic CPU fallback on out-of-memory.
- **Automatic Instrument Detection on `Other`:** Uses MIT's Audio Spectrogram Transformer ([AST](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593)) locally to tag the melodic instruments inside the `other` stem (e.g. *Electric Guitar*, *Synthesizer*, *Strings*) and caches the tags alongside the stems.
- **Sample-Locked Multi-Track Studio Mixer:** All stems mix inside a single real-time `sounddevice` callback sharing one playhead, with ramped gain changes (no clicks), interactive bar waveforms, mute (`M`), mute-others solo (`S`), per-track & master volume, **Reset Mix**, and export to WAV, FLAC, or MP3.
- **Multiple Ways to Load Music:**
  - Drag-and-drop or open local audio files (MP3, WAV, FLAC, OGG, AIFF — no system ffmpeg required).
  - Paste a **Spotify track link** directly on the Home screen (downloaded locally via `spotdl` with silent background subprocesses).
  - Reopen any previously separated track instantly from **Recent Separations** (content-hashed local FLAC cache).
- **Bandle Game Mode:** Paste any public **Spotify**, **Deezer**, **Apple Music**, or **YouTube / YouTube Music** playlist or album link (zero API keys required). Bandlizer picks a mystery track, separates it locally, and unlocks instruments one by one — including a pure-tone pitch-tracked **Muffled Vocals** stage right before **Vocals** — with searchable playlist autocomplete, streak tracking, album art reveal, and one-click handoff to the **Studio Mixer**.
- **Desktop Integration:** Register Bandlizer in your Start Menu (and pin it to your Windows Taskbar with its official icon) with a single CLI command (`bandlizer --install-desktop`).

---

## Install

Bandlizer requires Python 3.10 or newer (3.11+ for the optional `spotify` extra).

```bash
pip install .                      # core app (local files, Studio Mixer, Bandle mode)
pip install ".[spotify]"           # also enable single Spotify track links via spotdl
```

> **GPU acceleration (NVIDIA):** on Windows and Linux, the default PyPI `torch` wheel may be CPU-only. Install a CUDA build of PyTorch **first**, then Bandlizer:
>
> ```bash
> pip install torch --index-url https://download.pytorch.org/whl/cu128
> pip install ".[spotify]"
> ```
> The **Device** selector in the header shows available GPUs.

### Register as a Desktop App (Start Menu & Taskbar)

```bash
bandlizer --install-desktop                    # Start Menu shortcut + official icon (pinnable to Taskbar)
bandlizer --install-desktop --desktop-shortcut # also add a Desktop shortcut
bandlizer --uninstall-desktop                  # remove shortcuts & icon
```

*(On Windows you can also run `python -m bandlizer --install-desktop`.)*

---

## Usage

### Desktop App & CLI

```bash
bandlizer                                      # launch on the Landing Page
bandlizer --help                               # show all CLI options
bandlizer song.mp3                             # open & separate a local file
bandlizer https://open.spotify.com/track/...   # load a Spotify track
bandlizer --bandle <playlist-url>              # jump straight into Bandle mode
bandlizer song.mp3 -m htdemucs_6s -d cuda:0    # override model/device on launch
```

- **Landing Page (`Home`):** Drop an audio file, paste a Spotify track link, launch **Bandle Game Mode** from a playlist link (or recent playlists), or reopen any cached track from **Recent Separations**. You can return to **Home** anytime (`Ctrl+H` or the **Home | Mixer | Bandle** switcher) without losing your active session.
- **First-run weights:** Model weights download automatically on first use — HTDemucs (~80 MB for `htdemucs`, ~320 MB for `htdemucs_ft`) to `~/.cache/demucs-infer`, and AST instrument tagging (~340 MB) to `~/.cache/huggingface`.

### Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Space` | Play / pause |
| `←` / `→` | Seek −5 s / +5 s |
| `Home` | Return to 0:00 |
| `1`–`9` | Mute / unmute track N |
| `Shift` + `1`–`9` | Solo track N (unmutes N, mutes all others) |
| `Ctrl+H` | Return to Home / Landing Page |
| `Ctrl+O` | Open local audio file |
| `Ctrl+L` | Open Spotify track link |
| `Ctrl+B` | Start Bandle game from a playlist link |
| `Ctrl+E` | Export stems / current mix |

Click or drag on any waveform to seek. Double-click a track's volume slider to reset it to 100%.

### Headless Stem-Splitting CLI

```bash
bandlizer-split song.mp3 -o stems/ -f flac          # shares the same stem cache as the GUI
bandlizer-split song.mp3 -m htdemucs_6s -d cpu --force
```

### Models

| Model | Stems | Notes |
|---|---|---|
| `htdemucs` (default) | drums, bass, other, vocals | fast, strong quality |
| `htdemucs_ft` | drums, bass, other, vocals | fine-tuned 4-model bag; best quality, ~4× slower |
| `htdemucs_6s` | drums, bass, guitar, piano, other, vocals | 6-stem separation (great for Bandle mode) |

### Cache

Separated stems are stored as 24-bit FLAC files plus `manifest.json` (including detected instrument tags) under the platform cache folder (e.g. `%LOCALAPPDATA%\Bandlizer\Cache\stems` on Windows), keyed by the input file's SHA-256 hash and model name. Bandle rounds are cached privately so they don't clutter **Recent Separations**. You can open or clear the cache from the **Cache** menu, or override its path with `BANDLIZER_CACHE_DIR`.

---

## Architecture

```
src/bandlizer/
  app.py / __main__.py     argparse CLI & GUI entry point (bandlizer)
  cli.py                   headless splitter CLI (bandlizer-split)
  config.py                paths (platformdirs), sample rate, model catalog
  desktop.py               Start Menu / .desktop registration & .ico generator
  service.py               hash -> cache -> decode -> separate -> tag -> store
  cache.py                 content-addressed FLAC stem cache with atomic writes
  audio_io.py              soundfile MP3/WAV/FLAC I/O, resampling, waveform peaks
  tagging.py               offline MIT AST instrument detector for the 'other' stem
  spotify.py               Spotify track URL parser, metadata lookup & silent spotdl wrapper
  playlist.py              zero-auth Spotify/Deezer/Apple/YouTube playlist & preview fetcher
  bandle.py                Bandle game state machine & FFT-YIN pure-tone Muffled Vocals DSP
  separation/
    base.py                Separator protocol, progress callback, CancelToken
    demucs_backend.py      HTDemucs via demucs-infer (GPU/CPU select, progress, OOM fallback)
  playback/
    mixer.py               pure-numpy sample-synced mixer with click-free gain ramps
    player.py              sounddevice OutputStream driving the mixer
  ui/
    theme.py               Obsidian Studio dark stylesheet
    icon.py                official 4-bar vector app icon & Windows AppUserModelID
    main_window.py         header navigation, mixer, Bandle controller, transport dock
    landing_page.py        Home screen (drop card, Spotify bar, Bandle launcher, recent library)
    bandle_page.py         Bandle game view (stage chips, composite waveform, reveal card)
    guess_input.py         searchable playlist autocomplete with inline Guess & Skip
    track_strip.py         per-stem row (accent bar, instrument tags, M/S, volume, waveform)
    waveform.py            bar-style mirrored peak waveform with hover scrub guide
    workers.py             QThread workers (separation, cache load, Spotify, playlist, Bandle, export)
    export_dialog.py       stem & mixdown export dialog (WAV / FLAC / MP3)
```

- **Threading model:** All heavy operations (separation, AST tagging, downloads, playlist extraction, export) run on `QThread` workers reporting via Qt signals. The PortAudio callback thread only calls lock-protected `Mixer.render()`, and the UI polls the playhead at 30 Hz.
- **Pluggable backends:** Implement `separate(audio, sr, progress, cancel) -> SeparationResult` and pass a factory to `SeparationService`.

---

## Development

```bash
pip install -e ".[dev,spotify]"
pytest
```
