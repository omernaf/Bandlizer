# Bandlizer

Bandlizer is an offline desktop app that splits a song into instrument stems (drums, bass, vocals, other, and optionally guitar and piano) and plays them back **in sample-accurate sync**, with mute, solo and volume controls for each track.

- **Fully local.** Separation uses Meta's open-source [HTDemucs](https://github.com/facebookresearch/demucs) (MIT licence) through the inference-only [`demucs-infer`](https://github.com/openmirlab/demucs-infer) package. Weights download once (checksum-verified) and everything runs offline after that.
- **Uses your GPU when one is available** (CUDA or Apple MPS), otherwise the CPU. If the GPU runs out of memory, separation falls back to the CPU automatically.
- **Caches results.** Stems are cached by the file's content hash and the model name, so reopening a song loads instantly.
- **Synchronized mixer.** All stems are mixed in a single real-time audio callback that shares one playhead, so they cannot drift apart. Gain changes are ramped to avoid clicks.
- **Export** selected stems, or the current mix, as WAV, FLAC or MP3.
- **Responsive UI.** Separation and export run on worker threads, with progress reporting and a Cancel button.

## Install

Bandlizer needs Python 3.10 or newer.

```bash
pip install .            # from a checkout (or: pip install bandlizer)
```

> **GPU acceleration (NVIDIA):** on Windows and Linux, the default PyPI `torch` wheel may be CPU-only. Install a CUDA build of PyTorch **first**, then Bandlizer:
>
> ```bash
> pip install torch --index-url https://download.pytorch.org/whl/cu128
> pip install .
> ```
> The *Device* drop-down in the app shows which GPUs are available.

No ffmpeg is required: MP3 decoding and encoding use the libsndfile bundled with `soundfile`.

## Use

```bash
bandlizer                 # launch the GUI (or: python -m bandlizer)
bandlizer song.mp3        # launch and open a file
```

Drop an MP3 onto the window, or use **File → Open**. The first separation downloads the model weights (~80 MB for `htdemucs`, ~320 MB for `htdemucs_ft`) to `~/.cache/demucs-infer`.

| Shortcut | Action |
|---|---|
| Space | Play / pause |
| ← / → | Seek −5 s / +5 s |
| Home | Back to start |
| 1–9 | Mute track N |
| Shift + 1–9 | Solo track N |
| Ctrl+O / Ctrl+E | Open / export |

Click or drag on any waveform to seek. Double-click a volume slider to reset it to 100%.

**Solo/mute rules:** if any track is soloed, only soloed tracks are heard. Mute always wins.

### Headless CLI

```bash
bandlizer-split song.mp3 -o stems/ -f flac          # uses and fills the same cache
bandlizer-split song.mp3 -m htdemucs_6s -d cpu --force
```

### Models

| Model | Stems | Notes |
|---|---|---|
| `htdemucs` (default) | drums, bass, other, vocals | fast, good quality |
| `htdemucs_ft` | drums, bass, other, vocals | fine-tuned bag of 4 models; best quality, ~4× slower |
| `htdemucs_6s` | + guitar, piano | piano is experimental |

### Cache

The cache lives in the platform user-cache folder (e.g. `%LOCALAPPDATA%\Bandlizer\Cache\stems` on Windows). You can open or clear it from the **Cache** menu, or move it with the `BANDLIZER_CACHE_DIR` environment variable. Each entry is one folder of 24-bit FLAC stems plus `manifest.json`.

## Architecture

```
src/bandlizer/
  app.py / __main__.py     GUI entry point
  cli.py                   bandlizer-split
  service.py               hash -> cache lookup -> decode -> separate -> store
  cache.py                 content-addressed stem cache (atomic writes)
  audio_io.py              soundfile decode/encode, resampling, waveform peaks
  separation/
    base.py                Separator protocol, progress callback, CancelToken
    demucs_backend.py      HTDemucs via demucs-infer (device pick, progress, OOM fallback)
  playback/
    mixer.py               pure-numpy sample-synced mixer (mute/solo/volume/seek, gain ramps)
    player.py              sounddevice OutputStream driving the mixer
  ui/                      PySide6 widgets: main window, track strips, waveform, workers, export
```

- **Threads:** the Qt UI thread never runs inference. `SeparationWorker` (a `QThread`) reports progress through queued signals. The PortAudio callback thread only calls `Mixer.render()`, which is protected by a lock, and the UI polls the playhead at 30 Hz.
- **Adding another separation backend:** implement `separate(audio, sr, progress, cancel) -> SeparationResult` and pass a factory to `SeparationService`.

## Development

```bash
pip install -e .[dev]
pytest
```
