# Changelog

All notable changes to Scent are documented in this file.

## Unreleased

### Added

- Added multi-resource transaction support with version 2 ledger and journal
  formats, transparent loading of version 1 files, reverse-order rollback, and
  startup recovery for interrupted settings and CSS changes.
- Added GSettings and managed-CSS resource providers with capture, apply,
  verify, and restore actions.
- Expanded the registry to 71 controls across 8 generated capability pages,
  including typography, cursors, windows and workspaces, top bar and calendar,
  input, background and lock screen, notifications, and window-manager
  shortcuts. Every registered schema/key is checked against real GSettings
  introspection during tests.
- Extended GSettings validation to integer, unsigned, 64-bit integer, and list
  types, including `as`, `ai`, `au`, `ad`, and `a(ss)`.
- Added generated capability pages with global header search, result
  navigation, a live differences-from-defaults review dialog, per-control reset
  confirmation, in-session undo using pre-transaction snapshots, and a custom
  window-button layout editor that preserves special layout tokens.
- Upgraded profiles to format version 3 with value and non-downloaded asset
  references, retaining loading compatibility for version 2 documents.

### Changed

- Relicensed Scent under `GPL-3.0-only` and added the full license text plus
  setuptools license metadata.
- Preserved legacy control IDs for profile and preset compatibility while
  assigning controls to capability pages and groups from shared metadata.
- Updated core and GUI smoke tests for generated views, search, undo, resets,
  profile version 3, new GSettings types, providers, and ledger/journal
  migrations.

## 0.0.1 - 2026-12-28

### Added

- Native GTK 4 and Libadwaita settings window with a left sidebar for Presets,
  Windows, Top Bar, Appearance, System, and Backup and Profiles.
- Twenty registered controls covering GSettings preferences and a bounded
  managed GTK 4 stylesheet block, including lossless titlebar button layout.
- Transactional settings/CSS writes with security-scoped temp files, ownership
  ledger snapshots, rollback, and startup recovery for interrupted changes.
- One-click desktop presets and a confirmed Stock GNOME reset flow.
- Versioned `.scent` profiles with safe private saving, restore, import, export,
  overwrite confirmation, delete confirmation, and skipped-field reporting.
- Capability detection for missing schemas, keys, and schema choices, with
  deterministic labels, dynamic choice lists, dynamic numeric bounds, and
  disabled controls that explain why they are unavailable.
- Visible safety and recovery actions for reverting Scent-owned changes and
  resetting available settings to GNOME defaults.
- Isolated core tests, display-gated GUI smoke tests for simulated GNOME 46
  capabilities and the real Gio settings backend, and a release verification
  script.
- Scalable application icon, desktop entry, package metadata, and build/install
  documentation.
