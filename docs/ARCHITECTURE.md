# Architecture

Scent separates settings metadata, transactional core behavior, desktop
integrations, multi-step workflows, and the GTK/Libadwaita interface.

```text
scent/
  app.py                     Adw.Application lifecycle and app actions
  __main__.py                python -m scent entry point
  core/
    errors.py                Shared exception hierarchy
    paths.py                 XDG-aware AppPaths and test overrides
    storage.py               Atomic writes and process lock
    settings/
      registry.py            Controls, presets, CSS snippets
      capabilities.py        Capability metadata for controls/pages
      gsettings.py           Gio backend and schema introspection
      layout.py              Lossless window-button layout handling
      search.py              Ranked fuzzy search index
    transactions/
      service.py             Transaction execution, recovery, pause/resume
      providers.py           GSettings and CSS resource providers
      ledger.py              First-touch ownership records
      profiles.py            Versioned .scent profile documents
      files.py               Safe file-tree snapshots, extraction, hashing
      file_provider.py       File resource install/restore/remove
      css_engine.py          Bounded managed CSS blocks
    assets/
      catalog.py             Pinned catalog, extended by cursor/macTahoe files
      manager.py             Download, verify, install, activate, remove
      download.py            HTTPS download limits and hash checks
      extensions.py          Appearance "extension" bundles/catalog logic
      local.py               Local Apple resource imports
    shell/
      config.py              Shared shell-config.json model
      extensions.py          Scent Shell/Clipboard add-on management
      effects.py             Shell effect metadata
      helper.py              Session D-Bus helper daemon
      monitor.py             /proc and /sys statistics collection
      extras.py              Indicator/extras payloads
    integrations/
      dconf.py               dconf command wrapper
      terminal_profile.py    GNOME Terminal profile install/restore
      gdm.py                 Opt-in pkexec GDM login theme resource
      keyd.py                Opt-in pkexec keyd shortcut configuration
      slideshow.py           User systemd timer wallpaper rotation
      appearance_sync.py     Light/dark theme and wallpaper sync
    diagnostics/
      compatibility.py       Read-only environment and extension report
      updates.py             Manual update manifest check
    workflows/
      presets.py             Preset application and rollback orchestration
  ui/
    window.py                Main Adw window and header controls
    common.py                Shared GTK helpers, workers, dialogs
    pages/                   Capability views and task pages
  data/
    *.css                    Bundled CSS for traffic-light controls
    extensions/
      scent-monitor@brisk.desktop/
      scent-clipboard@brisk.desktop/
```

## Dependency direction

- `core` modules must not import from `ui`.
- `settings` defines metadata and backend access. `transactions` depends on
  settings metadata/providers. Higher-level asset, workflow, and integration
  modules may depend on `transactions`.
- `ui` composes managers and views. Long-running manager calls are executed
  through UI worker helpers rather than blocking the GTK main loop.
- `scent/app.py` only wires the application lifecycle and launches
  `scent.ui.window.ScentWindow`.

## Settings flow

1. `scent/core/settings/registry.py` declares `ControlDefinition` entries,
   presets, and grouped CSS snippets.
2. `capabilities.py` describes pages/groups and control availability rules.
3. `ControlService` in `transactions/service.py` validates values through
   `GSettingsBackend`, captures before snapshots, and performs transactional
   writes via resource providers.
4. The ledger records first-touch ownership; journals allow recovery after an
   interrupted write.
5. `scent/ui/pages/capability.py` renders available controls and submits
   changes to the service.

## Preset flow

`PresetApplier` in `workflows/presets.py` composes:

1. Pinned asset installs (when assets are supplied).
2. GSettings/CSS settings through `ControlService.apply_preset`.
3. Scent Shell option updates in `shell-config.json`.
4. Scent Shell add-on enablement.
5. GNOME Terminal profile activation.

Expected `ScentError` failures mark the relevant item as skipped. Unexpected
failures trigger rollback of completed extras and restoration of settings
from captured before-resources.

## Assets flow

`AssetManager` stages each pinned file or archive, validates hashes and
archive contents, installs through the file resource provider, and activates
optional GSettings values. Removing an asset deactivates those values and
removes only Scent-owned files. Local Apple resources follow the same file
resource rules but copy from a user-selected folder without downloading.

## Shell integration flow

- `ShellAddonManager` copies Scent's bundled extension folders into the user
  extension directory, compiles their schemas, updates
  `org.gnome.shell enabled-extensions`, and manages the Scent helper service.
- `scent/core/shell/helper.py` runs as a user service and exposes stats,
  clipboard, shell options, and extras on the session bus.
- Shell configuration is shared through `shell-config.json`; extension and
  effect code reads that file and updates within a short polling interval.

## UI layout

`scent/ui/pages/` contains:

- Generated capability pages via `capability.py`.
- `customize.py` for appearance assets, local Apple resources, traffic
  lights, slideshow, and appearance sync.
- `monitor.py`, `shell_addons.py`, `presets.py`, `profiles.py`,
  `recovery.py`, `compatibility.py`, and `updates.py`.
