# Compatibility

## Supported environment

- GNOME 48 through GNOME 51.
- Python 3.10 or newer.
- PyGObject 3.46 or newer.
- GTK 4.10 or newer and Libadwaita 1.5 or newer.
- Linux desktop session (X11 or Wayland); Shell integration follows GNOME
  Shell's extension and D-Bus APIs.

Validated against GNOME Shell 51.2 on Fedora 45 and against a simulated
reduced-capability environment with a missing accent-color schema key,
missing pointer-speed key, and a titlebar double-click choice list without
`menu`.

## Capability detection

- Every registered GSettings schema and key is introspected; tests do this
  against a real schema source on the build machine.
- Missing schemas or keys do not crash startup. The affected controls stay
  visible but disabled with an explanatory reason and are skipped by presets,
  profiles, and resets.
- Available choices and numeric limits come from the installed schema, so new
  choices from schema updates appear automatically.
- The Compatibility page reports system facts and extension overlap but never
  modifies settings or extensions.

## What native settings and CSS can cover

Scent covers native GSettings, GTK 4 managed CSS, and a bounded GTK 3 block for
traffic-light controls. Managed CSS does not restyle GNOME Shell itself, and
some theme overrides can change the visible result of a CSS tweak. Restarting
affected applications may be needed.

## GNOME Shell extension replacements

Scent does not replace every behavior of a full shell extension. The table
describes the current coverage.

| Extension category | Scent coverage | Still needs the extension |
| --- | --- | --- |
| Caffeine | Screen blank toggle/delay, AC/battery sleep timeout/action, idle dim | Fullscreen/media auto-trigger, timer, quick toggle |
| Vitals | Monitor page and Scent Shell top bar stats | Detailed graphs and extra graph options |
| Wallpaper Slideshow | Folder slideshow with user systemd timer | Online daily wallpaper downloads, quick settings entry |
| Blur my Shell | Translucent GTK 4 windows; Scent Shell Shell Blur and Liquid Glass | Detailed panel, overview, dash, and lock screen blur styling |
| Just Perfection | Auto-maximize, draggable border width, always-show-log-out, animations, hot corner, clock options | Top bar/quick settings visibility, panel size, menu layout |
| Lockscreen Studio / lock clock | Lock screen image, placement, opacity, user name, blank/lock delay | Lock screen clock style, text, blur, font size |
| Dash to Dock | Scent Shell centered dock with favorites and hover magnify | Dash relocation, autohide, side positions, click actions, hotkeys |
| Clipboard Indicator | Scent's Clipboard History extension and helper | Image history and non-text formats |
| Edge tiling extensions | Native edge tiling and tiling shortcuts | Automatic tiling layouts |
| ArcMenu / Hide Top Bar / Top Bar Organizer | Not replaced | Full application menu, hiding/reordering top bar items |
| Gesture customization | Native touchpad settings | Three- and four-finger gesture actions |
| macKali Shell / MacOs-CC-Gnome | Scent Shell menu bar, Dynamic Island, widgets, dock, Control Center, Spotlight | Animated weather art, full 3D widget gravity, complete MacTahoe shell styling |

Stale enabled-extension entries are reported by Compatibility and never
modified.

## Known limits

- Only registered controls and presets are supported; Scent is not an
  arbitrary GSettings editor or CSS editor.
- Downloaded assets are limited to pinned catalog entries. Local Apple
  resources must be supplied by the user.
- Shell effects depend on GNOME Shell internals and may need updates for new
  GNOME Shell releases.
- Weather is opt-in and limited to temperature/condition text plus location;
  Sunset/Sunrise is computed locally.
- Widget Gravity is a fall/bounce animation with a direction mark, not a full
  desktop physics simulation.
- GDM theming changes the login background to the current wallpaper while
  keeping the stock GNOME Shell style.
- Multi-user deployment, remote sync, and telemetry are out of scope.
