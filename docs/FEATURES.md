# Features

Scent is a native GTK 4 and Libadwaita desktop customization suite for GNOME.
All capabilities are driven by a shared registry so labels, descriptions,
choices, availability, and pages stay consistent.

## Registry and generated pages

- 92 registered controls: 86 native GSettings controls and 6 Scent-managed CSS
  controls (GTK 4 and GTK 3).
- Generated capability pages for Windows, Top Bar, Appearance, System, Input,
  Background, Notifications, and Shortcuts.
- Schema introspection supplies choices and numeric bounds, and unsupported
  controls are disabled with a reason instead of failing startup.
- Global ranked header search with prefix-trie, typo-tolerant, and ordered
  subsequence matching; results jump to and filter the matching setting.

## Presets and profiles

- One-click presets: **macKali** (`macos`), **Windows 11 Fluent**
  (`windows11`), **Minimalist Snappy** (`minimalist`), and **Stock GNOME**
  (`gnome_default`).
- Stock GNOME uses the confirmed reset flow.
- Preset application covers pinned assets, settings/CSS, Scent Shell options,
  Scent Shell add-ons, and the Scent terminal profile. Expected unavailable
  items are listed as skipped; unexpected failures roll back completed work.
- Versioned `.scent` profiles: format version 4 is written; versions 2 and 3
  remain readable.
- Save, restore, import, export, overwrite with confirmation, and delete with
  confirmation. Profiles preserve unavailable control values for future use.

## Customize

- **macKali-style appearance**: pinned wallpapers, WhiteSur and MacTahoe GTK
  themes, WhiteSur and MacTahoe cursors, Inter font, and macKali sound theme.
- **Traffic Light Window Controls** with independent GTK 4 and GTK 3 switches.
- **Auto Light/Dark Sync** keeps installed Scent themes and wallpapers aligned
  with GNOME's color scheme.
- **Wallpaper Slideshow** using a folder and user systemd timer; disabling
  removes the timer and restores the previous wallpaper.
- **Local Apple Resources** import from a user-selected local folder: SF Pro
  and SF Mono fonts, Apple app icons, Apple sounds, and Apple wallpapers.
  Scent never downloads or bundles these files.

## Desktop settings

- Window button layout/visibility with lossless special-token handling
  (`icon`, `appmenu`, `menu`), plus titlebar, focus, workspace, overview,
  double-click, edge-tiling, resize, and auto-maximize controls.
- Top bar clock format, date/weekday, seconds, calendar, battery, system
  indicators, and compact styling.
- Color scheme, accent color, typography, antialiasing, hinting, cursor,
  animations, text scaling, rounded corners, outlines, and header padding.
- Input, mouse, touchpad, pointer, keyboard repeat, and window-manager
  shortcuts.
- Background placement/colors/shading, lock screen image and controls, and
  notification settings.
- Screen blanking, dimming, sleep timeouts/actions, and related power controls.

## Monitor and diagnostics

- **Monitor**: live CPU, memory, temperature, storage, network, and battery
  readings from `/proc` and `/sys` with no background service.
- **Compatibility**: read-only GNOME Shell/runtime versions, package-manager
  command, unavailable controls and reasons, enabled extensions with overlap
  and stale-entry notes, and extension-replacement gaps.
- **Updates**: manual update check with optional desktop notification. No
  startup checks and no telemetry.

## Shell add-ons

Scent manages only its own two bundled GNOME Shell extensions:

- **Scent Shell**: menu bar, Dynamic Island, desktop clock/calendar/world
  clocks, opt-in weather, local sunset/sunrise, widget gravity, dock, Control
  Center, Spotlight on `Alt+Space`, and five built-in effects.
- **Clipboard History**: history size 1–100, `Super+Shift+V`, memory-only mode,
  and clear on lock.
- **Scent Helper** user service for system stats, clipboard history, shell
  options, indicators, and appearance sync on the session D-Bus.
- **Shell Effects**: Shell Blur, Liquid Glass, Magic Lamp, Wobbly Windows, and
  Desktop Cube, all inside Scent Shell.

See [SHELL_EXTENSIONS.md](SHELL_EXTENSIONS.md) for implementation details.

## Desktop extras

- **GNOME Terminal Profile**: installs a macOS-style `Scent` profile and makes
  it the default without root.
- **GDM Login Screen Theme**: optional one-time `pkexec` action to back up the
  stock resource, install the current wallpaper theme resource, and add a GDM
  dconf file.
- **Super as Command Shortcuts (keyd)**: optional one-time `pkexec` action to
  install keyd when missing, write `/etc/keyd/scent-cmd.conf`, and reload keyd.
- **Pause and Resume**: temporarily restores pre-Scent settings, CSS, and
  assets while paused, then reapplies saved state on resume.
- **Review Changes**: live comparison of current values against GNOME
  defaults.
- **Undo** for applied transactions, preset/profile restores, resets, and CSS
  changes.
- **Recovery**: per-control reset, confirmed Revert Scent Changes, Reset to
  GNOME Defaults, and startup journal recovery.
- **GNOME Shell Allow User Extensions** switch on Shell Add-ons so extension
  enablement is not silently blocked.
