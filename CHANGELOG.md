# Changelog

All notable changes to Scent are documented in this file.

## Unreleased

### Added

- Added extension-free replacements for the enabled GNOME Shell extensions:
  power and keep-awake controls (Caffeine), screen blank and lock screen image
  controls (Lockscreen Studio and Customize Clock on Lock Screen), translucent
  GTK 4 windows (Blur my Shell app blur), a live Monitor page with CPU, memory,
  temperature, storage, network, and battery readings (Vitals), and a folder
  wallpaper slideshow that uses a user systemd timer (Wallpaper Slideshow).
- Added stock equivalents for Just Perfection items: auto-maximize, draggable
  border width, always-show-log-out, and GSettings power/idle controls.
- Documented which enabled extensions cannot be replaced without shell
  extensions: top bar hiding and layout, dock, app menu, shell blur, lock
  screen clock styling, touchpad gestures, clipboard history, and auto-tiling.
- Added the pinned MacTahoe Dark and Light GTK themes and the MacTahoe and
  MacTahoe Dark cursor themes to Customize. These are macKali's default
  appearance assets. Each file uses a fixed URL and a SHA-256 hash; cursor
  symlink aliases are stored as file copies.
- Added a ranked fuzzy search engine ported from macKali Settings: a prefix
  trie for candidate lookup, Damerau-Levenshtein edit distance for typos, and
  ordered subsequence matching for abbreviations. Global search and page
  filtering now use it.
- Added the pinned WhiteSur Cursors theme to Customize. It installs its
  250 pinned files to `~/.local/share/icons/WhiteSur-cursors`, stores upstream
  symlink aliases as verified file copies, and selects the cursor theme with
  the `appearance.cursor_theme` control.
- Added the pinned macKali Sound Theme to Customize. It is a multi-file asset:
  Scent downloads each file, checks each SHA-256 hash, installs the theme to
  `~/.local/share/sounds`, and selects it with the new Sound Theme control.
- Added an Appearance Store with a pinned HTTPS asset catalog and SHA-256
  hashes for wallpapers, GTK themes, and the Inter font. Downloads start only
  when the user turns on an asset switch.
- Added safe `.zip` and `.tar.xz` extraction with hash verification, size
  limits, and rejection of traversal paths, links, special files, duplicates,
  and encrypted entries.
- Added an opt-in Extensions page with one switch per extension, including
  macKali's GTK 4 traffic-light window controls as a managed CSS snippet.
  Turning a switch off reverts only that extension.
- Added Pause and Resume in the header bar. Pause stores the current Scent
  state, restores pre-Scent state while keeping the ledger, and blocks edits;
  Resume reapplies the saved state. Interrupted pause transactions recover on
  startup.
- Upgraded profiles to format version 4 with installed asset references and
  enabled extension identifiers. Version 2 and 3 documents still load.
- Added manual Check for Updates with an optional desktop notification and the
  `SCENT_UPDATE_URL` override. Scent never checks at startup.
- Added GTK Theme and Icon Theme controls plus the Traffic Light Window
  Controls CSS control (74 controls total).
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

- Multi-file assets now download each unique source file once, in parallel, and
  copy shared sources to symlink aliases.
- File-backed assets now create missing destination folders before install, so
  themes, fonts, and sounds install on a clean user account.
- Regrouped the sidebar by user task: merged the Appearance Store and Extensions
  pages into one Customize page with one switch per item, split Profiles,
  Recovery, and Updates into separate pages, and moved Traffic Light Window
  Controls out of the Appearance page to avoid duplicate switches.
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
