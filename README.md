# Scent

Scent is a native GNOME desktop customization application built with GTK 4,
Libadwaita, and Python. It changes supported GSettings keys and a bounded block
in your GTK 4 stylesheet without running as root. Scent also ships two small
optional GNOME Shell extensions of its own for the top bar. They are off by
default, carry no downloads, and Scent writes and removes their files itself.
Downloads are optional and start only when you pick an item. Three optional
extras (GDM login screen theme and Super as Command shortcuts) ask for the
administrator password through the system dialog on the one action you pick.

## Features

- Native GTK 4 and Libadwaita settings window with Presets, Customize,
  generated capability pages for Windows, Top Bar, Appearance, System, Input,
  Background, Notifications, and Shortcuts, plus Monitor, Shell Add-ons,
  Compatibility, Profiles, Recovery, and Updates.
- 91 registered controls: 85 native GSettings controls and 6 managed
  stylesheet controls (GTK 4 and GTK 3). Controls are rendered from shared
  registry metadata so labels, groups, descriptions, choices, and pages stay
  consistent.
- **Compatibility** page that only reads system facts: the GNOME Shell
  version, runtime library versions, the Fedora package command with a copy
  button, available and unavailable controls with reasons, enabled GNOME Shell
  extensions with overlap notes and stale entries, and the desktop parts that
  still need a shell extension. It never changes settings or extensions.
- **Monitor** page with live CPU, memory, temperature, storage, network, and
  battery readings. It reads Linux proc and sys files directly and needs no
  service. For the same readings in the top bar, turn on Scent's own Top Bar
  Monitor extension on the Shell Add-ons page.
- **Shell Add-ons** page for Scent's own two GNOME Shell extensions: **Scent
  Shell** and **Clipboard History**. Each switch copies the bundled extension
  files to `~/.local/share/gnome-shell/extensions`, compiles its small
  settings schema with the user tool `glib-compile-schemas`, and adds or
  removes its id in `org.gnome.shell enabled-extensions`. No root and no
  downloads. Turning an extension off removes its files. The page also shows
  and changes the GNOME `Allow User Extensions` switch, because GNOME loads no
  user extensions while it is blocked.
- **Scent Shell** options on the Shell Add-ons page (each has its own switch):
  **Menu Bar** with a Scent logo menu, focused app name, and optional hidden
  Activities label; **Dynamic Island** pill with clock, MPRIS media controls,
  live CPU/memory/battery, VPN, listener, call or microphone, download, and
  screenshot indicators, clipboard list, Quick Note, and a 5 minute timer;
  **Desktop Clock and Calendar Widgets** with optional world clocks, a live
  **Weather** widget (uses open-meteo.com only while its switch is on; city
  name or latitude and longitude), a local **Sunset and Sunrise** widget (no
  network; Scent computes the times from latitude and longitude), and
  **Widget Gravity** (the desktop widget falls and bounces to the bottom
  edge with a small `↓ Gravity` mark); a centered **Dock** with your
  favourites and hover magnify; a **Control Center** with Wi-Fi, night light,
  dark style, Do Not Disturb, lock, and settings links; and **Spotlight
  Search** on `Alt+Space`. On Wayland, a new extension or option loads after
  you log out and back in.
- **Shell Effects and Animations** group on Shell Add-ons with one switch each
  for **Shell Blur**, **Liquid Glass**, **Magic Lamp**, **Wobbly Windows**,
  and **Desktop Cube**. The code for all five lives inside Scent's own shell
  extension, so no third-party extension download is needed. Blur and Liquid
  Glass are Scent's own code. Magic Lamp, Wobbly Windows, and Desktop Cube are
  adapted from their GPL-3.0-or-later sources with notices kept. Each switch
  only sets one option in `shell-config.json`; Scent Shell turns the effect on
  or off within about five seconds, and turning it off restores only that
  effect.
- **Desktop Extras** group on Shell Add-ons: **GNOME Terminal Profile** adds a
  macOS-style `Scent` profile and makes it the default with no root; Auto
  Light/Dark Sync keeps its colors in step with Light and Dark mode. **GDM
  Login Screen Theme** sets the login screen background to the current
  wallpaper: Scent builds the theme resource as your user, then asks for the
  administrator password once through `pkexec` to back up the stock file,
  install the new one, and add a small GDM dconf file. **Super as Command
  Shortcuts (keyd)** installs `keyd` when missing, writes
  `/etc/keyd/scent-cmd.conf`, and reloads keyd with the same one-time
  administrator sign-in. Turning it off removes only that file.
- **Clipboard History** options: history size 1–100, `Super+Shift+V` to open
  the list, **Memory Only** (removes the history file and keeps items in
  memory), and **Clear on Lock**.
- **Scent Helper** user service (`scent-helper.service`) that runs while a
  Scent extension or appearance sync is on. It serves live system stats,
  clipboard history (private `0600` file in
  `~/.local/state/scent/clipboard.json`), shell options, and extra indicators
  on the session D-Bus (`org.brisk.Scent.Helper`). It also runs **Auto
  Light/Dark Sync**: when GNOME changes color scheme, it selects installed
  Scent themes and wallpapers that match. It never downloads files.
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
  Each item has one switch and one shared state, so an item is not repeated on
  other pages. Turning a switch off reverts only that item. Scent works fully
  with all switches off. Downloads start only when you turn a switch on. Every
  file uses a fixed HTTPS URL and is checked against its SHA-256 hash before
  install.   **Traffic Light Window Controls** has two switches: one for GTK 4
  and one for GTK 3 apps (including GNOME Terminal). **Auto Light/Dark Sync**
  sits on the same page.
- **Local Apple Resources** group on Customize. Point Scent at a local folder
  such as `~/Downloads/apple` and turn on any item: **SF Pro and SF Mono
  Fonts**, **Apple App Icons** (builds and selects an `AppleLocal` icon theme),
  **Apple Sound Theme** (builds and selects an `AppleLocal` sound theme), and
  each Apple wallpaper (light and dark pairs are selected together). Scent
  copies only the chosen local folder into your user data directories and
  records it in the shared ledger. It never downloads these files and never
  puts them in Scent's package or source tree. Each switch removes its own
  item again.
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
- The GTK 3 traffic-light switch manages only Scent's marked block in
  `~/.config/gtk-3.0/gtk.css`, with its own one-time backup
  (`~/.local/state/scent/backups/gtk3.css`). Content outside the block is kept.
- Local Apple resources stay in the folder you choose. Scent reads that folder
  only when you turn a switch on, installs files with the normal file-asset
  ledger rules, and does not copy Apple files into its package. Apple's local
  files are for your personal use; check `SOURCES.txt` in your folder before
  you share them.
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
- Scent writes and removes only its own two bundled GNOME Shell extension
  folders itself. Shell Effects are part of Scent Shell: their switches only
  change Scent's own `shell-config.json`. Scent needs no third-party shell
  extension and no dconf changes for them.
- Terminal Profile, GDM Login Screen Theme, and Super as Command shortcuts keep
  their own small state files in `~/.local/state/scent/`. The two root-level
  extras run one fixed shell command through `pkexec` only when you turn their
  switch on or off; the system asks for the administrator password. No daemon
  runs as root, and no password is stored.
- The GDM theme shows the current wallpaper on the login screen. It keeps the
  stock GNOME Shell style and adds a Scent marker to the theme resource.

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
- Managed CSS targets GTK 4 applications and a separate bounded GTK 3 block
  for traffic-light window controls. It does not style GNOME Shell itself, and
  application restart may be required for changes to appear. Theme overrides
  can affect the visible result of a CSS tweak.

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
| CSS backup (GTK 4) | `~/.local/state/scent/backups/gtk4.css` |
| CSS backup (GTK 3) | `~/.local/state/scent/backups/gtk3.css` |
| Managed CSS (GTK 4) | `~/.config/gtk-4.0/gtk.css` |
| Managed CSS (GTK 3) | `~/.config/gtk-3.0/gtk.css` |
| Shell options | `~/.local/state/scent/shell-config.json` |
| Shell effect state | `~/.local/state/scent/shell-effects.json` |
| Terminal profile state | `~/.local/state/scent/terminal-profile.json` |
| GDM login theme state | `~/.local/state/scent/gdm-theme.json` |
| keyd shortcuts state | `~/.local/state/scent/keyd-shortcuts.json` |
| Clipboard history | `~/.local/state/scent/clipboard.json` |
| Local Apple folder state | `~/.local/state/scent/local-assets.json` |
| Imported Apple fonts | `~/.local/share/fonts/apple/` |
| Imported Apple icons | `~/.local/share/icons/AppleLocal/` |
| Imported Apple sounds | `~/.local/share/sounds/AppleLocal/` |
| Imported Apple wallpapers | `~/.local/share/scent/assets/local-apple-*/` |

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
- Its own two extensions are bundled. It does not install third-party GNOME
  Shell extensions; the five Shell Effects run inside Scent Shell. Downloaded
  assets are limited to the pinned catalog in `scent/core/catalog.py` (macKali
  wallpapers, WhiteSur and MacTahoe GTK themes, WhiteSur and MacTahoe cursors,
  the Inter font, and the macKali sound theme).
- It does not include remote update feeds, a network catalog, or public signing
  keys, and it makes no outbound requests by default. The Weather widget sends
  requests to open-meteo.com only while its switch is on.
- It does not use `org.gnome.Shell.Eval`. It asks for root through `pkexec`
  only for the opt-in GDM Login Screen Theme and keyd shortcuts, one command
  per switch click.

## GNOME Shell Extension Replacements

Scent replaces what native settings and GTK CSS can do without shell
extensions. Some enabled extensions change GNOME Shell itself and cannot be
replaced without a shell extension or a background process:

| Extension | Scent replacement | Still needs the extension |
| --- | --- | --- |
| Caffeine | Screen blank toggle and delay, AC/battery sleep timeout and action, idle dim | Fullscreen and media auto-trigger, timer and quick toggle |
| Vitals | Monitor page with live CPU, memory, temperature, storage, network, and battery; Scent Shell adds live top bar stats | More detailed top bar graph options |
| Wallpaper Slideshow (azwallpaper) | Folder slideshow with user systemd timer and toggle | Bing daily downloads and quick settings entry |
| Blur my Shell | Translucent GTK 4 window backgrounds; optional Shell Blur and Liquid Glass switches on Shell Add-ons use Scent Shell's own blur and glass code | Panel, overview, dash, and lock screen blur details |
| Just Perfection | Auto-maximize, draggable border width, always-show-log-out, animations, hot corner, clock options | Top bar and quick settings visibility, panel size, menu layout |
| Lockscreen Studio / Customize Clock on Lock Screen | Lock screen image, placement, opacity, user name; screen blank and lock delay | Lock screen clock style, text, blur, font size |
| Dash to Dock | Dock favorites | Moving the dash out of the overview, autohide, click actions, hotkeys |
| ArcMenu | None | Application menu in the top bar |
| Hide Top Bar | None | Hiding the top bar |
| Top Bar Organizer | None (stale entry, not installed) | Reordering top bar items |
| Touchpad Gesture Customization | Native touchpad settings already in Input | Three- and four-finger gesture actions |
| Clipboard Indicator | Scent's own Clipboard History extension with the Scent helper service, sizes 1–100, `Super+Shift+V`, memory-only mode, and clear on lock | Image history and other clipboard formats |
| O-tiling | Edge tiling and tiling shortcuts already in Windows and Shortcuts | Automatic window tiling layouts |
| lockscreen-extension@pratap.fastmail.fm | None (stale entry, not installed) | Lock screen clock |
| GlideDock / Dash to Dock | Scent Shell has a simple centered dock with hover magnify | Autohide, side positions, dock layout options |
| MacOs-CC-Gnome | Scent Shell has a Control Center and Spotlight on `Alt+Space` | Full Control Center styling and glass notifications |
| macKali Shell | Scent Shell has a logo menu, focused app name, Dynamic Island (clock, media, stats, clipboard, Quick Note, timer, VPN, listener, call/mic, download, and screenshot indicators), desktop clock/calendar widgets with world clocks, weather, sunset/sunrise, and gravity, dock, Control Center, and Spotlight | Animated weather art, 360° widget gravity with desktop icon avoidance, and full MacTahoe styling |

Scent installs only its own two bundled extensions from the Shell Add-ons
page. It never edits or removes other extensions. You can keep an extension
on only for the items listed in the last column.

### Limits of the macKali gap close

- Scent does not download or bundle Apple resources. Use **Local Apple
  Resources** on Customize with a folder such as `~/Downloads/apple` to import
  SF Pro and SF Mono fonts, Apple app icons, alert sounds, and Apple
  wallpapers locally. Inter stays the pinned downloadable font.
- Shell blur, Liquid Glass, Magic Lamp, wobbly windows, and the 3D cube are
  built into Scent Shell. The switches change Scent's own shell options and
  need no download, no admin rights, and no third-party extension. Scent's
  blur covers the top bar and frosted Scent panels; the cube keeps simple
  default settings (no custom panorama).
- The Weather widget fetches a simple temperature and condition text from
  open-meteo.com while its switch is on; it has no animated weather art. The
  Sunset and Sunrise widget is computed locally and needs no network.
- Widget Gravity is a simple fall-and-bounce with a direction mark; it does
  not avoid desktop icons or rotate the whole desktop.
- The GDM Login Screen Theme changes the login background to the current
  wallpaper and keeps the stock GNOME Shell style. It does not replace the
  login screen's full stylesheet.
- Super as Command shortcuts need the `keyd` package. Scent can install it
  through the system package manager during the same administrator sign-in.
- It cannot change settings whose GSettings schemas are absent from the running
  system; those controls remain visible but disabled with an explanatory reason.
- Multi-user configuration deployment, remote sync, and telemetry are out of
  scope for this release.
