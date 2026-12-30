# Safety and Reversal

Scent is designed so every change it makes can be identified, undone, or
recovered without resetting unrelated desktop configuration.

## Transactions and recovery

- `ControlService` executes settings and managed CSS changes as transactions.
- Before writing, it captures pre-change resource state and records the first
  pre-Scent value of each settings key in the ownership ledger.
- A failed transaction restores the captured resources.
- A transaction journal is written before mutation. If the process crashes or
  rollback fails, the next launch detects and recovers the interrupted
  transaction.
- In-session undo is available for applied settings, preset/profile restores,
  resets, and managed CSS changes.

## Ownership ledger

- Ledger location: `~/.local/state/scent/ownership.json`.
- **Revert Scent Changes** restores only keys recorded in the ledger and
  removes Scent-managed CSS. Values changed outside Scent are not touched.
- **Reset to GNOME Defaults** resets supported available settings and removes
  Scent-managed CSS while preserving unrelated stylesheet content. Scent never
  runs `dconf reset -f`.

## Managed CSS

- GTK 4 CSS is limited to Scent's marked block in
  `~/.config/gtk-4.0/gtk.css`; all content outside the block is preserved.
- A one-time backup of the original stylesheet is stored at
  `~/.local/state/scent/backups/gtk4.css`.
- GTK 3 traffic-light styling uses a separate marked block in
  `~/.config/gtk-3.0/gtk.css`, a separate one-time backup
  (`~/.local/state/scent/backups/gtk3.css`), and the same ownership rules.
- Malformed or conflicting markers are rejected rather than overwritten.
- Application restart may be required for CSS and theme changes to appear.

## Profiles

- Profiles live in `~/.local/share/scent/profiles/` with mode `0600`.
- `.scent` files are validated before import; importing writes a new private
  copy.
- Overwrite and delete require confirmation.
- Format v4 stores control values in `values`, installed asset references in
  `assets`, and enabled extension identifiers in `extensions`. Versions 2 and 3
  still load.
- Unavailable or invalid controls are skipped during restore, preset, and
  reset operations; values for unavailable controls remain stored in profiles.

## Assets and local imports

- Downloads use fixed HTTPS URLs, size limits, and pinned SHA-256 hashes.
  Failed downloads or hash mismatches leave existing state unchanged.
- Archive extraction rejects traversal paths, links, special files, duplicate
  entries, and oversized content.
- Installations are Scent-managed file resources with first-touch backups.
- Cursor aliases that are symlinks upstream are installed as file copies;
  Scent does not create symbolic links.
- Local Apple resources are read only from the folder the user selects when a
  switch is enabled. They are copied into user data directories, recorded in
  the ledger, and never downloaded or added to Scent's source or package.
- Each switch removes only its own installed items.

## Shell extensions and effects

- Scent writes only the folders for its own two bundled extensions under
  `~/.local/share/gnome-shell/extensions/`.
- Disabling an extension removes its own files and enabled-extension entry.
- Shell effect switches change only `shell-config.json`; Scent Shell toggles
  the effect in process. No third-party extension or dconf change is needed.
- See [SHELL_EXTENSIONS.md](SHELL_EXTENSIONS.md).

## Privilege and network boundaries

- Root access is requested only for the opt-in GDM Login Screen Theme and keyd
  shortcut actions, using one fixed shell command per action through `pkexec`.
- No password is stored and no root daemon runs.
- The GDM action backs up the stock resource, installs a Scent-marked resource,
  and adds a small GDM dconf file. The keyd action writes only
  `/etc/keyd/scent-cmd.conf` and removes only that file when disabled.
- Default behavior makes no outbound requests. Network access occurs only for
  user-requested asset downloads, manual update checks, and the explicitly
  enabled Weather widget (open-meteo.com).
- Auto Light/Dark Sync and the helper service use local files and D-Bus only.
