---
name: bandlizer-release
description: >-
  Testing, visual UI verification, version bumping, changelog, and release
  workflow for Bandlizer. Load this skill when verifying changes, updating
  versions/changelogs, or preparing a release.
---

# Bandlizer — Testing & Release Workflow

## 1. Running Unit Tests

Always run pytest via the project virtualenv:

```powershell
.\.venv\Scripts\python -m pytest -q
```

- Core tests (`test_audio_io.py`, `test_cache.py`, `test_mixer.py`, `test_service.py`, `test_tagging.py`, `test_spotify.py`, `test_playlist.py`, `test_bandle.py`, `test_desktop.py`) are fast (~1 s) and do not require GPU or network access.
- `pyproject.toml` sets `pythonpath = ["src"]` under `[tool.pytest.ini_options]`.

## 2. Visual & Interactive UI Verification

After any UI layout or stylesheet change, render screenshots offscreen/live with `MainWindow.grab().save(...)` into `<Artifact Directory Path>` and inspect them with `read_file` to catch clipped labels, broken slider handles, or contrast issues.

Use a scratch cache directory (`$env:BANDLIZER_CACHE_DIR = "d:\Projects\Bandlizer\out\cache"`) when running automated GUI smoke tests so the user's real cache stays clean.

## 3. Version Bump & Changelog Checklist

When cutting a new version (e.g. `0.2.0`):

1. Update `__version__` in `src/bandlizer/__init__.py` and `version` in `pyproject.toml` (keep both in sync).
2. Move items from `## [Unreleased]` in `CHANGELOG.md` under a new `## [X.Y.Z] - YYYY-MM-DD` section (Keep a Changelog categories: `Added`, `Changed`, `Fixed`, `Removed`).
3. Update `README.md` if CLI flags, shortcuts, models, or architecture changed.
4. Update `.agents/skills/bandlizer-architecture/SKILL.md` if new modules, invariants, or gotchas were introduced.
5. Verify wheel packaging builds cleanly:
   ```powershell
   .\.venv\Scripts\python -m pip wheel . --no-deps -w out\dist -q
   ```
6. Run `.\.venv\Scripts\python -m pytest -q` and confirm all tests pass before committing.
