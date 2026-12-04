"""Headless CLI: ``bandlizer-split song.mp3 -o out/``.

Shares the separation pipeline and cache with the GUI.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from bandlizer import __version__
from bandlizer.audio_io import save_audio
from bandlizer.config import DEFAULT_MODEL, MODELS
from bandlizer.service import SeparationService


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bandlizer-split", description="Split audio into stems offline (HTDemucs).")
    ap.add_argument("input", type=Path, help="input audio file (MP3, WAV, FLAC, ...)")
    ap.add_argument("-o", "--out", type=Path, help="export stems to this folder (default: only cache)")
    ap.add_argument("-m", "--model", default=DEFAULT_MODEL, choices=list(MODELS))
    ap.add_argument("-d", "--device", default="auto", help="auto | cpu | cuda | cuda:N | mps")
    ap.add_argument("-f", "--format", default="wav", choices=["wav", "flac", "mp3"])
    ap.add_argument("--force", action="store_true", help="ignore cache and re-run separation")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args(argv)

    if not args.input.is_file():
        ap.error(f"file not found: {args.input}")

    last = [""]

    def progress(frac, msg):
        line = msg if frac is None else f"[{frac * 100:5.1f}%] {msg}"
        if line != last[0]:
            print(f"\r{line:<80}", end="", file=sys.stderr, flush=True)
            last[0] = line

    service = SeparationService()
    track = service.process(args.input, args.model, args.device, progress=progress, force=args.force)
    print(file=sys.stderr)
    origin = "cache" if track.from_cache else track.device
    print(f"{len(track.names)} stems ({', '.join(track.names)}) from {origin} in {track.elapsed:.1f}s")
    print(f"cache: {track.cache_dir}")
    if args.out:
        for name, data in zip(track.names, track.stems):
            p = save_audio(args.out / f"{args.input.stem} - {name}.{args.format}", data, track.sample_rate)
            print(f"wrote {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
