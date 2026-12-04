"""Application paths and defaults."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_cache_dir

from bandlizer import APP_NAME

SAMPLE_RATE = 44100  # HTDemucs native rate; all stems are stored/played at this rate.
DEFAULT_MODEL = "htdemucs"

# name -> human description
MODELS: dict[str, str] = {
    "htdemucs": "HTDemucs - 4 stems (fast, default)",
    "htdemucs_ft": "HTDemucs fine-tuned - 4 stems (best, ~4x slower)",
    "htdemucs_6s": "HTDemucs 6 stems (+ guitar, piano)",
}


def cache_dir() -> Path:
    """Root directory for cached separations (override with BANDLIZER_CACHE_DIR)."""
    override = os.environ.get("BANDLIZER_CACHE_DIR")
    path = Path(override) if override else Path(user_cache_dir(APP_NAME, appauthor=False)) / "stems"
    path.mkdir(parents=True, exist_ok=True)
    return path


def downloads_dir() -> Path:
    """Directory for downloaded audio files (e.g. via spotdl)."""
    path = cache_dir().parent / "downloads"
    path.mkdir(parents=True, exist_ok=True)
    return path
