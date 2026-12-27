"""XDG-aware paths and test overrides for Scent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _xdg_root(env_name: str, fallback: Path) -> Path:
    value = os.environ.get(env_name)
    if value:
        candidate = Path(value).expanduser()
        if candidate.is_absolute():
            return candidate
    return fallback


def _path_override(env_name: str, fallback: Path) -> Path:
    value = os.environ.get(env_name)
    if value:
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        return candidate
    return fallback


@dataclass(frozen=True)
class AppPaths:
    config_dir: Path
    data_dir: Path
    state_dir: Path
    profiles_dir: Path
    backups_dir: Path
    css_file: Path
    css_backup_file: Path
    ledger_file: Path
    journal_file: Path
    lock_file: Path

    @classmethod
    def from_environment(cls) -> "AppPaths":
        home = Path.home()
        config_root = _xdg_root("XDG_CONFIG_HOME", home / ".config")
        data_root = _xdg_root("XDG_DATA_HOME", home / ".local" / "share")
        state_root = _xdg_root("XDG_STATE_HOME", home / ".local" / "state")

        config_dir = config_root / "scent"
        data_dir = data_root / "scent"
        state_dir = state_root / "scent"

        css_file = _path_override(
            "SCENT_GTK4_CSS_PATH",
            config_root / "gtk-4.0" / "gtk.css",
        )
        profiles_dir = _path_override(
            "SCENT_PROFILES_DIR",
            data_dir / "profiles",
        )
        backups_dir = data_dir / "backups"

        return cls(
            config_dir=config_dir,
            data_dir=data_dir,
            state_dir=state_dir,
            profiles_dir=profiles_dir,
            backups_dir=backups_dir,
            css_file=css_file,
            css_backup_file=state_dir / "backups" / "gtk4.css",
            ledger_file=state_dir / "ownership.json",
            journal_file=state_dir / "transaction.json",
            lock_file=state_dir / "scent.lock",
        )
