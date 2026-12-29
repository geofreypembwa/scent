# Scent

Scent is a native GNOME desktop customization application built with GTK 4,
Libadwaita, and Python. It changes supported GSettings keys and a bounded block
in your GTK 4 stylesheet without installing JavaScript extensions or running as
root. Downloads are optional and start only when you pick an item.

## Features

- Native GTK 4 and Libadwaita settings window with Presets, Customize,
  generated capability pages for Windows, Top Bar, Appearance, System, Input,
  Background, Notifications, and Shortcuts, plus Profiles, Recovery, and
  Updates.
- 90 registered controls: 85 native GSettings controls and 5 GTK 4
  stylesheet controls. Controls are rendered from shared registry metadata so
  labels, groups, descriptions, choices, and pages stay consistent.
- **Monitor** page with live CPU, memory, temperature, storage, network, and
  battery readings. It replaces the Vitals top bar extension without a shell
  extension or background service.
- **Wallpaper Slideshow** on Customize: rotate images from a folder with a user
  systemd timer. Turning the switch off removes the timer and restores the
  previous wallpaper.
- Keep-awake and power controls (dim on idle, screen blank delay, AC and battery
  sleep timeouts and actions), lock screen image, opacity, placement, and name
  controls, auto-maximize, draggable border width, always-show-log-out, and
  translucent GTK 4 window backgrounds. These cover part of Caffeine, Just
  Perfection, Blur my Shell, and the lock screen extensions without extensions.
- **Customize** page for all macKali-style content in one place: traffic-light
  window controls, pinned wallpapers, GTK themes (WhiteSur and MacTahoe),
  WhiteSur and MacTahoe cursors, the Inter font, and the macKali sound theme.
  Each item
  has one switch and one shared state, so an item is not repeated on other
  pages. Turning a switch off reverts only that item. Scent works fully with all
  switches off. Downloads start only when you turn a switch on. Every file uses
  a fixed HTTPS URL and is checked against its SHA-256 hash before install.
- **Pause and Resume** in the header bar. Pausing temporarily restores the
  pre-Scent settings, stylesheet, and asset state while Scent is paused, then
  reapplies them on resume. The ownership ledger is kept.
- Manual **Check for Updates** on the Updates page with an optional desktop
  notification. Scent never checks for updates at startup.
- Global header search across every capability page. The ranked search engine
  is ported from macKali Settings: it uses a prefix trie, typo-tolerant
  Damerau-Levenshtein matching, and ordered subsequence matching. Search
  results navigate directly to the matching settings page and filter it to
  the match.
- Live **Review Changes** dialog showing current values versus GNOME defaults.
- In-session Undo for applied settings, preset and profile restores, resets, and
  managed CSS changes using pre-transaction resource snapshots.
- Per-control reset with confirmation, plus confirmed **Revert Scent Changes**
  and **Reset to GNOME Defaults** actions on the Recovery page.
- One-click presets for common desktop layouts. The Stock GNOME preset uses the
  same confirmed reset flow as Reset to GNOME Defaults.
- Window button placement and visibility while preserving special layout tokens
  such as `icon`, `appmenu`, and `menu`; titlebar, focus, workspace, overview,
  double-click, edge-tiling, and resize controls.
- Top bar clock format, date/weekday, seconds, calendar, battery, system
  indicators, and compact header styling.
- Color scheme, accent color, fonts and typography, antialiasing, hinting,
  cursor size/theme/blink, animations, text scaling, and managed rounded
  corners, window outlines, and compact header padding.
- Native input, mouse, touchpad, pointer, keyboard repeat, and window-manager
  shortcut controls, including schema-provided dynamic choice lists and bounds.
- Desktop background placement, colors, shading, lock screen, and notification
  controls.
- Versioned `.scent` profiles (format version 4) for saving, restoring, importing,
  and exporting supported settings, managed CSS, installed assets, and enabled
  extensions. Version 2 and 3 profile documents still load and are saved in
  version 4 format.
- Transaction rollback, multi-resource journal recovery, first-touch ownership
  records, and startup recovery for interrupted changes.
- Capability detection: missing GSettings schemas, keys, choices, and unavailable
  controls are disabled with a reason and skipped instead of crashing.

## Safety and Reversal

- Scent preserves all content outside its managed block in
  `~/.config/gtk-4.0/gtk.css` and writes a one-time backup of the original
  stylesheet before its first modification.
- A transaction that fails partway through restores the settings and stylesheet
  captured before it started. A journal left by a crash or failed rollback is
  recovered on the next launch.
- The ownership ledger in `~/.local/state/scent/ownership.json` records the
  first pre-Scent value of every settings key Scent touches.
- **Revert Scent Changes** restores only values recorded in that ledger and
  removes Scent-managed CSS. Changes made outside Scent are not touched.
- **Reset to GNOME Defaults** resets all available supported settings, removes
  Scent-managed CSS, and keeps other stylesheet content. It does not use
  `dconf reset -f` or reset unrelated desktop settings.
- Profiles are stored as private (`0600`) files in
  `~/.local/share/scent/profiles/`. Import validates `.scent` JSON before
  writing a new private copy; exported copies preserve the complete raw profile.
  Overwrite and delete actions require confirmation. Profile version 4 records
  control values in `values`, installed asset references in `assets`, and
  enabled extension identifiers in `extensions`; version 2 and 3 documents
  remain readable.
- Profiles preserve values for controls unavailable on the current machine, but
  restore, presets, and reset only apply controls that are available and valid
  for the installed schema.
- Asset downloads use HTTPS only, have size limits, and are checked against a
  pinned SHA-256 hash. A failed download or hash mismatch changes nothing.
  Archives are extracted with checks that reject traversal paths, links,
  special files, duplicates, and oversized content.
- Asset downloads are stored under Scent's asset folder, `~/.local/share/themes`,
  `~/.local/share/icons`, and `~/.local/share/fonts` for the matching categories.
  Each install is a Scent-managed file resource that can be removed, undone, or
  reverted from first-touch backups. Multi-file assets download each pinned
  file and check each SHA-256 hash before install. The macKali sound theme
  installs to `~/.local/share/sounds`. The WhiteSur cursor theme installs to
  `~/.local/share/icons/WhiteSur-cursors`; its upstream symlink aliases are
  installed as file copies, so Scent never creates symbolic links. The
  MacTahoe Dark and Light GTK themes install to
  `~/.local/share/themes/MacTahoe-Dark` and `MacTahoe-Light`. The MacTahoe and
  MacTahoe Dark cursor themes install to
  `~/.local/share/icons/MacTahoe-cursors` and `MacTahoe-dark-cursors`, also
  with aliases stored as file copies.
- Pausing Scent restores pre-Scent state without clearing the ownership ledger.
  Changes are blocked while paused; Resume reapplies the saved state.
- Scent never installs GNOME Shell extensions, edits extension files, changes
  permissions, or asks for root access.

## Compatibility

- Target range: GNOME 48 through GNOME 51 with Python 3.10+, PyGObject 3.46+,
  GTK 4.10+, and Libadwaita 1.5+.
- Validated against GNOME Shell 51.2 on Fedora 45 and against a simulated
  reduced capability set (missing accent-color schema key, missing pointer-speed
  key, and a titlebar double-click choice list without `menu`). Every registered
  GSettings schema and key is introspected during tests on a real schema source.
- Missing settings are shown as unavailable rather than treated as fatal. Choice
  lists and numeric limits come from the installed GSettings schema, so new
  schema choices appear automatically.
- Managed CSS targets GTK 4 applications. It does not style GTK 3 applications
  or GNOME Shell itself, and application restart may be required for changes to
  appear. Theme overrides can affect the visible result of a CSS tweak.

### System Packages

Install the GTK, Libadwaita, and PyGObject runtime libraries with your system
package manager before installing Scent. For example:

```bash
# Fedora
sudo dnf install python3-gobject gtk4 libadwaita

# Ubuntu 24.04
sudo apt install python3-gobject gir1.2-gtk-4.0 gir1.2-adw-1
```

## Running Scent

From the project root without installing:

```bash
python3 main.py
```

Or as a module:

```bash
python3 -m scent
```

After installing the wheel, launch the `scent` command or the installed
`com.brisk.desktop.scent.desktop` entry.

## Building and Installing

The project uses setuptools through `uv build`:

```bash
uv build
```

This writes a wheel and source distribution to `dist/`. The wheel includes the
`scent` console script, the desktop entry, and the scalable application icon.
A local installation into an isolated environment that can see the system
GTK/PyGObject libraries looks like:

```bash
python3 -m venv --system-site-packages .venv
uv pip install --python .venv/bin/python dist/scent_desktop-0.0.1-py3-none-any.whl
.venv/bin/scent
```

The desktop entry uses `Exec=scent` and `Icon=com.brisk.desktop.scent`. Make
sure the environment's `bin` directory is on your `PATH` and its `share`
directory is in `XDG_DATA_DIRS` if you want desktop-shell integration from a
custom prefix. Distribution package builds should install the wheel's data
files under the standard `/usr` or `/usr/local` prefix.

## Data Locations

| Purpose | Default location |
| --- | --- |
| Profiles | `~/.local/share/scent/profiles/` |
| Ownership ledger | `~/.local/state/scent/ownership.json` |
| Transaction journal | `~/.local/state/scent/transaction.json` |
| CSS backup | `~/.local/state/scent/backups/gtk4.css` |
| Managed CSS | `~/.config/gtk-4.0/gtk.css` |

The XDG environment variables `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, and
`XDG_STATE_HOME` are respected. `SCENT_GTK4_CSS_PATH` and
`SCENT_PROFILES_DIR` can override the stylesheet and profiles paths for testing.

## Uninstalling

1. Run **Revert Scent Changes** or **Reset to GNOME Defaults** on the Recovery
   page before removing Scent.
2. Remove the installed environment or package.
3. Remove Scent's data directories if they are no longer needed:
   `~/.local/share/scent` and `~/.local/state/scent`.
4. Do not delete `~/.config/gtk-4.0/gtk.css` wholesale; it is your stylesheet
   and may contain content created outside Scent.

## Testing and Verification

Core tests use an isolated fake settings backend and temporary XDG paths. They
do not change desktop settings or your GTK stylesheet:

```bash
python3 -m compileall -q scent tests
python3 -m unittest discover -s tests -t . -v
```

GUI smoke tests are display-gated and use isolated temporary paths. The
simulated reduced-capability test uses the fake backend; the real-backend test
only reads settings and does not write to your desktop configuration:

```bash
python3 tests/gui_smoke.py
python3 tests/gui_smoke.py --real-backend
```

`tests/verify.sh` runs the release checks, including desktop-file validation,
Python compilation, unit tests, both GUI smoke modes when a display is
available, and package build checks when `uv` is available. Some commands
require GTK, Libadwaita, PyGObject, and `glib-compile-schemas` to be installed.

## License

Scent is free software licensed under the GNU General Public License,
version 3 only (`GPL-3.0-only`). See `LICENSE` for the full terms.

## Limitations

- Scent supports only the capabilities and presets registered in
  `scent/core/registry.py` and grouped by `scent/core/capabilities.py`; it is
  not an arbitrary CSS editor or a general extension manager.
- It does not install GNOME Shell extensions. Downloaded assets are limited to
  the pinned catalog in `scent/core/catalog.py`: macKali wallpapers, WhiteSur
  and MacTahoe GTK themes, WhiteSur and MacTahoe cursors, the Inter font, and
  the macKali sound theme.
- It does not include remote update feeds, a network catalog, or public signing
  keys, and it makes no outbound requests by default.
- It does not use `org.gnome.Shell.Eval`, root access, GDM/login-screen
  customization, or compositor/shell-chrome features.

## GNOME Shell Extension Replacements

Scent replaces what native settings and GTK CSS can do without shell
extensions. Some enabled extensions change GNOME Shell itself and cannot be
replaced without a shell extension or a background process:

| Extension | Scent replacement | Still needs the extension |
| --- | --- | --- |
| Caffeine | Screen blank toggle and delay, AC/battery sleep timeout and action, idle dim | Fullscreen and media auto-trigger, timer and quick toggle |
| Vitals | Monitor page with live CPU, memory, temperature, storage, network, and battery | Top bar indicator |
| Wallpaper Slideshow (azwallpaper) | Folder slideshow with user systemd timer and toggle | Bing daily downloads and quick settings entry |
| Blur my Shell | Translucent GTK 4 window backgrounds | Shell panel, overview, dash, and lock screen blur |
| Just Perfection | Auto-maximize, draggable border width, always-show-log-out, animations, hot corner, clock options | Top bar and quick settings visibility, panel size, menu layout |
| Lockscreen Studio / Customize Clock on Lock Screen | Lock screen image, placement, opacity, user name; screen blank and lock delay | Lock screen clock style, text, blur, font size |
| Dash to Dock | Dock favorites | Moving the dash out of the overview, autohide, click actions, hotkeys |
| ArcMenu | None | Application menu in the top bar |
| Hide Top Bar | None | Hiding the top bar |
| Top Bar Organizer | None (stale entry, not installed) | Reordering top bar items |
| Touchpad Gesture Customization | Native touchpad settings already in Input | Three- and four-finger gesture actions |
| Clipboard Indicator | None | Clipboard history without a running process |
| O-tiling | Edge tiling and tiling shortcuts already in Windows and Shortcuts | Automatic window tiling layouts |
| lockscreen-extension@pratap.fastmail.fm | None (stale entry, not installed) | Lock screen clock |

Scent never installs or edits GNOME Shell extensions. You can keep an
extension on only for the items listed in the last column.
- It cannot change settings whose GSettings schemas are absent from the running
  system; those controls remain visible but disabled with an explanatory reason.
- Multi-user configuration deployment, remote sync, and telemetry are out of
  scope for this release.
