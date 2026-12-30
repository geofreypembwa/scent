# Shell Extensions

Scent ships and manages two of its own GNOME Shell extensions. It never
installs, edits, or removes third-party extensions.

## Bundled extensions

| Extension | ID | Main purpose |
| --- | --- | --- |
| Scent Shell | `scent-monitor@brisk.desktop` | Top bar, Dynamic Island, desktop widgets, dock, Control Center, Spotlight, and effects |
| Clipboard History | `scent-clipboard@brisk.desktop` | Clipboard history and manager |

Source and schemas live in:

- `scent/data/extensions/scent-monitor@brisk.desktop/`
- `scent/data/extensions/scent-clipboard@brisk.desktop/`

Enabling a switch copies the bundled folder to
`~/.local/share/gnome-shell/extensions/<uuid>`, compiles its schema with the
user tool `glib-compile-schemas`, and adds the UUID to
`org.gnome.shell enabled-extensions`. Disabling removes the extension's own
files and enabled entry. No root access or downloads are involved. The Shell
Add-ons page also exposes GNOME's **Allow User Extensions** switch.

## Scent Shell features

- **Menu Bar**: Scent logo menu, focused app name, optional hidden Activities
  label.
- **Dynamic Island**: clock, MPRIS media controls, CPU/memory/battery, VPN,
  listener, call or microphone, download, screenshot indicators, clipboard
  list, Quick Note, and a 5-minute timer.
- **Desktop widgets**: clock/calendar, optional world clocks, opt-in Weather
  (open-meteo.com only while enabled), local Sunset/Sunrise calculation, and
  Widget Gravity with a direction mark.
- **Dock**: centered favorites with hover magnification.
- **Control Center**: Wi-Fi, night light, dark style, Do Not Disturb, lock,
  and settings shortcuts.
- **Spotlight**: search on `Alt+Space`.
- **Effects**: Shell Blur, Liquid Glass, Magic Lamp, Wobbly Windows, and
  Desktop Cube.

Shell option state is stored in `~/.local/state/scent/shell-config.json`.
Effect switches only update that file; Scent Shell observes it and applies or
removes the selected effect without affecting other effects.

On Wayland, a newly enabled extension or option may require logging out and
back in before GNOME Shell loads it.

## Clipboard History features

- History size from 1 to 100 entries.
- `Super+Shift+V` opens the list.
- **Memory Only** removes the history file and keeps entries in memory.
- **Clear on Lock** clears history when the session locks.

The helper stores persistent history in
`~/.local/state/scent/clipboard.json` with mode `0600`.

## Scent Helper service

`scent-helper.service` is a user service that runs while a Scent extension or
appearance sync is active. It serves the session D-Bus interface
`org.brisk.Scent.Helper` for:

- Live system statistics.
- Clipboard history.
- Shell option reads/writes.
- Extra indicators.
- Auto Light/Dark Sync using installed Scent themes and wallpapers.

It does not download files or perform privileged operations.

## Effect code and notices

- **Shell Blur** (`effects/blur.js`) and **Liquid Glass**
  (`effects/glass.js`) are Scent-owned code. Blur applies to the top bar and
  Scent shell surfaces; Liquid Glass adds glass tint, gradient, and edge
  styling with CSS classes.
- **Magic Lamp**, **Wobbly Windows** (including model/parser helpers), and
  **Desktop Cube** (including cube helper modules) are adapted from
  GPL-3.0-or-later sources with copyright and SPDX notices retained.
- Desktop Cube keeps simple default settings such as no custom panorama.
- The effects depend on GNOME Shell internals, so compatibility is validated
  against supported Shell versions and covered by syntax/structure checks
  rather than a live Shell session in CI.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for attribution details.
