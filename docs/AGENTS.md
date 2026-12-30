# Scent Repository Guide

This file defines how contributors and automated agents should work in this
repository. Read it before changing code, tests, packaging, or documentation.

## Project identity

- Distribution name: `scent-desktop`
- Python package: `scent`
- CLI command: `scent`
- Application ID: `com.brisk.desktop.scent`
- Version: `0.0.1` while changes accumulate under `Unreleased` in
  `CHANGELOG.md`
- License: `GPL-3.0-only`

Do not bump the version or prepare a release unless explicitly asked.

## Compatibility contracts

Keep these stable unless the user explicitly requests a breaking change:

- The `scent` CLI and `scent.app:main` entry point.
- The application ID, desktop entry name, and icon name.
- XDG config, data, and state locations defined in `scent/core/paths.py`.
- `.scent` profile formats v2 through v4, with v4 as the current writer.
- Ownership ledger and transaction journal formats, including v1/v2 loading.
- `scent` package data paths used by packaged installs.
- GPL notices and SPDX headers in adapted third-party effect files.

## Architecture rules

- Put settings definitions and capabilities in `scent/core/settings/`.
- Put transactional storage, profiles, providers, and recovery in
  `scent/core/transactions/`.
- Put verified downloads, catalogs, and appearance extension assets in
  `scent/core/assets/`.
- Put GNOME Shell integration in `scent/core/shell/`.
- Put desktop, terminal, GDM, dconf, keyd, and slideshow integrations in
  `scent/core/integrations/`.
- Put compatibility/update checks in `scent/core/diagnostics/`.
- Put multi-step orchestration such as presets in `scent/core/workflows/`.
- Keep GTK/Libadwaita code in `scent/ui/`; pages live in `scent/ui/pages/`.
- Core modules must not import from `scent.ui`.
- Move or remove modules cleanly; do not add compatibility shims for old
  internal paths unless a documented external contract requires them.

## Safety invariants

- All user-facing GSettings and managed CSS writes go through
  `ControlService` transactions and the ownership ledger.
- Failed transactions roll back; interrupted transactions recover on startup.
- Preset extras roll back when an unexpected error occurs after partial work.
- Tests must use the fake settings backend and temporary XDG paths. Never
  write to the developer's real desktop settings, GTK stylesheets, or home
  directories.
- Asset downloads require fixed HTTPS URLs, size limits, and pinned SHA-256
  hashes. Archive extraction must keep traversal, link, special-file,
  duplicate, and size protections.
- Root work is limited to the opt-in GDM Login Screen Theme and keyd
  shortcuts through one fixed `pkexec` command per action. Never store
  passwords or run a root daemon.
- Network access is opt-in only: user-requested asset downloads, manual update
  checks, and the enabled Weather widget. Do not add startup telemetry or
  background catalog requests.

## Code conventions

- Target Python 3.10+ syntax and keep imports grouped standard library,
  third-party, then local.
- Use `ScentError` subclasses for expected failures. Catch broad `Exception`
  only at UI or cleanup boundaries where the error is re-raised or reported.
- Use `pathlib.Path` for filesystem work and `atomic_write_*` helpers for
  Scent-owned state files.
- Keep GTK work on the main thread; run blocking core operations through the
  existing UI worker helpers.
- Add focused tests for new behavior, validation failures, and rollback paths.
- Do not add comments that merely repeat code; docstrings should explain
  module purpose and non-obvious contracts.

## Commands

```bash
python3 -m compileall -q scent tests
python3 -m unittest discover -s tests -t .
python3 tests/gui_smoke.py
python3 tests/gui_smoke.py --real-backend
bash tests/verify.sh
```

`tests/gui_smoke.py` needs a display. `tests/verify.sh` skips GUI checks when
no display is available and skips package builds when `uv` is unavailable.

## Documentation discipline

- Update `docs/PROGRESS.md` after completing a meaningful work phase.
- Update `docs/FEATURES.md`, `README.md`, and `CHANGELOG.md` when user-visible
  behavior, counts, paths, or feature claims change.
- Keep documentation links in `docs/README.md` current.
- Never claim features that are not implemented or tested by the repository.
