"""CLI & GUI entry point (``bandlizer`` / ``python -m bandlizer``)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from bandlizer import APP_NAME, __version__
from bandlizer.config import MODELS

_CLI_ONLY_FLAGS = {"-h", "--help", "-V", "--version", "--install-desktop", "--uninstall-desktop"}


def _attach_windows_console_if_needed(argv: list[str]) -> None:
    """When ``bandlizer.exe`` (a Windows GUI script) is run from a terminal with CLI flags
    like ``--help`` or ``--install-desktop``, attach to the parent console so output prints."""
    if sys.platform != "win32":
        return
    if sys.stdout is not None and hasattr(sys.stdout, "fileno"):
        try:
            sys.stdout.fileno()
            return
        except Exception:  # noqa: BLE001
            pass
    if not any(a in _CLI_ONLY_FLAGS for a in argv):
        return
    try:
        import ctypes

        if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    except Exception:  # noqa: BLE001
        pass


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="bandlizer",
        description=(
            "Bandlizer — Offline stem separator, synchronized multi-track studio, "
            "and Bandle playlist guessing game."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  bandlizer                                  Launch the desktop app\n"
            "  bandlizer song.mp3                         Open & separate a local audio file\n"
            "  bandlizer https://open.spotify.com/track/… Load a Spotify track\n"
            "  bandlizer --bandle <playlist-url>          Start Bandle game mode on a playlist\n"
            "  bandlizer --install-desktop                Register in Start Menu (pinnable to Taskbar)\n"
            "  bandlizer --uninstall-desktop              Remove Start Menu / Desktop shortcuts\n"
        ),
    )
    ap.add_argument(
        "target",
        nargs="?",
        help="optional audio file path, Spotify track URL, or playlist URL to open on launch",
    )
    ap.add_argument(
        "--bandle",
        metavar="PLAYLIST_URL",
        help="launch directly into Bandle game mode with a Spotify, Deezer, Apple Music, or YouTube playlist",
    )
    ap.add_argument(
        "-m",
        "--model",
        choices=list(MODELS),
        help="override separation model on launch",
    )
    ap.add_argument(
        "-d",
        "--device",
        help="override inference device on launch (auto | cpu | cuda | cuda:0 | mps)",
    )
    ap.add_argument(
        "--install-desktop",
        action="store_true",
        help="register Bandlizer as a desktop app (Start Menu shortcut + official icon, pinnable to Taskbar)",
    )
    ap.add_argument(
        "--desktop-shortcut",
        action="store_true",
        help="with --install-desktop, also create a shortcut on the Desktop",
    )
    ap.add_argument(
        "--uninstall-desktop",
        action="store_true",
        help="remove Bandlizer desktop/Start Menu registration",
    )
    ap.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    _attach_windows_console_if_needed(raw_argv)

    parser = build_parser()
    args = parser.parse_args(raw_argv)

    if args.install_desktop:
        from bandlizer.desktop import install_desktop

        created = install_desktop(desktop_shortcut=args.desktop_shortcut)
        print(f"Registered {APP_NAME} as a desktop app:")
        for p in created:
            print(f"  - {p}")
        if sys.platform == "win32":
            print("You can now launch Bandlizer from the Start Menu and pin it to your Taskbar.")
        return 0

    if args.uninstall_desktop:
        from bandlizer.desktop import uninstall_desktop

        removed = uninstall_desktop()
        if removed:
            print(f"Removed {APP_NAME} desktop registration:")
            for p in removed:
                print(f"  - {p}")
        else:
            print(f"No {APP_NAME} desktop shortcuts were found.")
        return 0

    from bandlizer.ui.main_window import run_app

    return run_app(
        [sys.argv[0]],
        initial_target=args.target,
        initial_bandle=args.bandle,
        initial_model=args.model,
        initial_device=args.device,
    )


if __name__ == "__main__":
    raise SystemExit(main())
