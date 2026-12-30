# Progress

Status date: 2026-12-30

Version remains `0.0.1` with ongoing work recorded under `Unreleased` in
`CHANGELOG.md`.

## Completed

### Earlier feature milestones

- `8f7fa40` Initial Scent desktop customization suite.
- `d8c02fe` Expanded capabilities, generated UI, and GPL-3.0-only licensing.
- `ad095fa` macKali assets, multi-file sound theme, and grouped goal-based
  pages.
- `524a615` Extension-free replacements, monitor page, slideshow, and
  catalogs.
- `8ad9e7e` Scent Shell, helper daemon, and desktop extras.

### Layout rewrite and refactor

- Reorganized core code into domain packages:
  - `scent/core/settings/` for controls, capabilities, GSettings, layout, and
    search.
  - `scent/core/transactions/` for service orchestration, providers, ledger,
    profiles, files, and CSS engine.
  - `scent/core/assets/` for catalogs, downloads, verified installs, local
    Apple assets, and appearance extensions.
  - `scent/core/shell/` for shell config, extension management, effects,
    helper, monitor, and extras.
  - `scent/core/integrations/` for dconf, terminal profile, GDM, keyd,
    slideshow, and appearance sync.
  - `scent/core/diagnostics/` for compatibility and updates.
  - `scent/core/workflows/` for preset orchestration.
- Reorganized UI into `scent/ui/` with `scent/ui/window.py`, shared helpers in
  `scent/ui/common.py`, and pages in `scent/ui/pages/`.
- Removed the obsolete `scent/views/` package and updated all imports,
  runtime module paths, package-data assumptions, and tests.
- Split the former `tests/test_core.py` into focused modules:
  `test_settings.py`, `test_service.py`, `test_profiles.py`,
  `test_assets.py`, `test_diagnostics.py`, `test_shell.py`, and
  `test_integrations.py`, sharing fixtures through `tests/support.py`.
- Improved `PresetApplier` so expected availability failures are reported as
  skipped items, unexpected failures propagate, and partially completed
  extras (assets, shell options, add-ons, terminal profile, and settings) are
  rolled back.
- Ensured the macKali preset, shell options, terminal profile, and pinned
  assets are covered by tests, including rollback behavior.
- Added the `docs/` documentation set indexed by `docs/README.md`.

### Verification

- `python3 -m unittest discover -s tests -t .` passes **115 tests**.
- `bash tests/verify.sh` passes end to end: Python compilation, core tests,
  desktop-entry and icon validation, both GUI smoke modes, wheel/sdist build
  and inspection, temporary wheel install, and isolated entry-point launch.
- All relative Markdown links in `README.md` and `docs/` resolve.

## In progress

- No partial implementation work remains for this refactor/documentation
  phase.

## Known limitations

- Registry and service modules remain large; further splitting should follow
  clear domain boundaries and be covered by tests first.
- Shell effects that depend on GNOME Shell internals are validated by syntax
  and integration tests, not in a live GNOME Shell session in this
  environment.
- Weather requires opt-in network access; sunset and sunrise are local-only.
- Only Scent's own two extensions are managed. Third-party extensions are
  read for compatibility diagnostics and never modified.

## Next steps

1. Review the working-tree diff with the user and commit only when explicitly
   requested.
2. Optionally split the remaining large modules (`registry.py`, `service.py`,
   `extension.js`) along domain boundaries, with tests first, if requested.
