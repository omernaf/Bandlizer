"""GUI entry point (``bandlizer`` command)."""

from __future__ import annotations

import sys


def main() -> int:
    from bandlizer.ui.main_window import run_app

    return run_app(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
