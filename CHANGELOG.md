# Changelog

All notable changes to Scent are documented in this file.

## Unreleased

### Added

- Changed the first preset to **macKali**. Applying it now sets up the
  macKali v2 desktop shown in the macKali GitHub picture: MacTahoe Dark GTK
  theme, MacTahoe cursors, Alpine Meadow wallpaper, macKali sound theme,
  dark mode with blue accent, left traffic lights for GTK 4 and GTK 3,
  rounded corners, a bottom dock, Dynamic Island, menu bar, desktop widgets,
  Control Center, Spotlight, Blur, Liquid Glass, Magic Lamp, Wobbly Windows,
  Desktop Cube, and the Scent terminal profile. The pinned assets download
  only when the user presses Apply.
- Added **Shell Effects and Animations** on the Shell Add-ons page with one
  switch each for **Shell Blur**, **Liquid Glass**, **Magic Lamp**, **Wobbly
  Windows**, and **Desktop Cube**. The code for all five runs inside Scent
  Shell (`effects/` modules) with no third-party download, no admin rights,
  and no dconf changes. Blur and Liquid Glass are Scent's own code; Magic
  Lamp, Wobbly Windows, and Desktop Cube are adapted from their
  GPL-3.0-or-later sources with notices kept. Each switch sets one option in
  `shell-config.json`, and Scent Shell applies it within about five seconds.
- Added **Desktop Extras** on the Shell Add-ons page: **GNOME Terminal
  Profile** (macOS-style `Scent` profile with saved and restored dconf keys,
  light/dark follow through appearance sync), **GDM Login Screen Theme**
  (builds the theme resource as the user from the stock resource, sets the
  current wallpaper as login background, one `pkexec` step with backup and
  revert), and **Super as Command Shortcuts** (keyd config written through one
  `pkexec` step, installs keyd when missing, clean removal).
- Added **Weather**, **Sunset and Sunrise**, and **Widget Gravity** options to
  Scent Shell desktop widgets. Weather is opt-in and uses open-meteo.com only
  while enabled; sunset/sunrise is computed locally from latitude and
  longitude with no network; gravity gives the desktop widget a fall-and-bounce
  with a `↓ Gravity` mark.

- Added **Local Apple Resources** on Customize. Scent imports SF Pro and SF
  Mono fonts, Apple app icons (building an `AppleLocal` icon theme), Apple
  alert sounds (building an `AppleLocal` sound theme), and Apple wallpapers
  from a user-chosen local folder such as `~/Downloads/apple`. Files are copied
  only from that folder into user data directories and stay out of Scent's
  package. Every item has one reversible switch.
- Extended Scent Shell with desktop widget world clocks and Dynamic Island
  indicators for VPN, listeners, call or microphone, downloads, and screenshots.
  The helper now serves these indicators with its `GetExtras` D-Bus method.
- Upgraded Scent's own shell extension into **Scent Shell** with optional
  switches on the Shell Add-ons page: menu bar (Scent logo menu, focused app
  name, hidden Activities), Dynamic Island (clock, MPRIS media controls, live
  stats, clipboard, Quick Note, 5 minute timer), desktop clock and calendar
  widgets, centered Dock with hover magnify, Control Center (Wi-Fi, night
  light, dark style, Do Not Disturb, lock, settings), and Spotlight app search
  on `Alt+Space`. The extension now includes compiled GSettings schemas.
- Added clipboard options: history size 1–100, `Super+Shift+V` shortcut,
  Memory Only mode (no history file on disk), and Clear on Lock. Scent Helper
  exposes `GetConfig` and `SetConfig` on the session D-Bus.
- Added GTK 3 traffic-light window controls as a separate managed CSS block
  with its own backup and revert, covering GTK 3 apps such as GNOME Terminal.
- Added **Auto Light/Dark Sync** on Customize. The Scent helper watches GNOME
  color scheme changes and selects installed Scent themes and wallpapers that
  match. It never downloads files.

- Added a **Shell Add-ons** page with Scent's own two small GNOME Shell
  extensions: **Top Bar Monitor** and **Clipboard History**. Each switch
  copies the bundled extension files to
  `~/.local/share/gnome-shell/extensions`, adds or removes its id in
  `org.gnome.shell enabled-extensions`, and removes its files when turned off.
  The page also shows the GNOME `Allow User Extensions` switch and the helper
  service status. No root and no downloads.
- Added the **Scent Helper** user service (`scent-helper.service`). It starts
  only while a Scent extension is on and serves live system stats and a
  25-item text clipboard history on the session D-Bus
  (`org.brisk.Scent.Helper`). Clipboard history is stored in a private `0600`
  file in `~/.local/state/scent/clipboard.json`.
- Added a read-only **Compatibility** page. It shows the GNOME Shell version,
  runtime library versions, the Fedora install command with a copy button,
  how many registered controls are available, missing controls with reasons,
  the enabled GNOME Shell extensions with overlap notes and stale entries, and
  the features that still need a shell extension. It never changes settings,
  installs extensions, or asks for root.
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

- Reorganized the codebase into domain packages under `scent/core/`
  (`settings`, `transactions`, `assets`, `shell`, `integrations`,
  `diagnostics`, and `workflows`) and moved the UI to `scent/ui/` with pages
  under `scent/ui/pages/`. The old `scent/views/` package was removed and
  package-relative data paths were corrected for the new layout.
- Split the former monolithic test module into focused settings, service,
  profile, asset, diagnostics, shell, and integration test modules with shared
  fixtures in `tests/support.py`.
- Preset application now reports expected unavailable assets, terminal
  profile, add-ons, or shell options as skipped and rolls back completed
  extras, shell configuration, terminal state, and settings when an
  unexpected failure occurs.
- Added a `docs/` documentation set covering architecture, features, safety,
  Shell extensions, compatibility, testing, development, packaging, progress,
  repository rules, and third-party notices, and shortened the README around
  those references.
- Fixed Scent Shell for GNOME Shell 51: desktop widgets and Spotlight use
  `Clutter.Orientation.VERTICAL`, Spotlight lists installed apps through the
  GNOME 51 app-system API, and feature build errors are logged instead of
  hidden. The Dynamic Island now hides the duplicate native date menu while it
  is on and restores it when turned off.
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
