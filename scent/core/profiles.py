"""Versioned Scent profiles and their preset integration."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from scent.core.errors import ScentError, StorageError, ValidationError
from scent.core.registry import CSS_CONTROLS, SETTING_CONTROLS
from scent.core.service import ControlService, TransactionResult
from scent.core.storage import atomic_write_json, ensure_dir

PROFILE_FORMAT = "scent-profile"
PROFILE_VERSION = 3
PROFILE_SUFFIX = ".scent"

_SETTING_IDS = {control.id for control in SETTING_CONTROLS}
_CSS_IDS = {control.id for control in CSS_CONTROLS}
_ORDERED_CONTROL_IDS = tuple(
    control.id for control in (*SETTING_CONTROLS, *CSS_CONTROLS)
)


@dataclass(frozen=True)
class Profile:
    name: str
    description: str
    values: Mapping[str, Any]
    path: Optional[Path] = None
    skipped: tuple[str, ...] = ()
    assets: tuple[str, ...] = ()


def slugify_profile_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")
    return slug or "custom"


def _ordered_control_ids(control_ids: Sequence[str]) -> tuple[str, ...]:
    wanted = set(control_ids)
    ordered = [control_id for control_id in _ORDERED_CONTROL_IDS if control_id in wanted]
    for control_id in control_ids:
        if control_id not in ordered:
            ordered.append(control_id)
    return tuple(ordered)


class ProfileManager:
    """Captures, imports, exports, and restores validated Scent profiles."""

    def __init__(self, service: ControlService, profiles_dir: Path):
        self.service = service
        self.profiles_dir = profiles_dir

    def profile_path_for_name(self, name: str) -> Path:
        clean_name = name.strip() or "Custom Desktop"
        return self.profiles_dir / f"{slugify_profile_name(clean_name)}{PROFILE_SUFFIX}"

    def _saved_profile_path(self, path: Path, *, must_exist: bool = True) -> Path:
        raw = Path(path)
        if raw.is_symlink():
            raise ValidationError("Profile paths cannot be symbolic links")
        try:
            resolved = raw.resolve(strict=must_exist)
        except OSError as exc:
            raise ValidationError(f"Could not resolve profile path {path}: {exc}") from exc
        profiles_dir = self.profiles_dir.resolve()
        if resolved.parent != profiles_dir:
            raise ValidationError("Profile path must be directly inside the profiles folder")
        if (
            resolved.suffix != PROFILE_SUFFIX
            or resolved.name == PROFILE_SUFFIX
            or resolved.name.startswith(".")
        ):
            raise ValidationError("Profile files must use a visible .scent filename")
        if must_exist:
            if not resolved.exists():
                raise ValidationError(f"Profile does not exist: {path}")
            if not resolved.is_file():
                raise ValidationError("Profile path must be a regular file")
        return resolved

    @staticmethod
    def _read_json(path: Path) -> object:
        try:
            raw = Path(path).read_text(encoding="utf-8")
            return json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Could not read profile {path}: {exc}") from exc

    def save_profile(
        self, name: str, description: str = "", *, overwrite: bool = False
    ) -> Profile:
        clean_name = name.strip() or "Custom Desktop"
        clean_description = description.strip()
        path = self.profile_path_for_name(clean_name)
        if path.is_symlink():
            raise ValidationError("Refusing to overwrite a symbolic link as a profile")
        if path.exists():
            if not path.is_file():
                raise ValidationError(f"Profile path is not a regular file: {path}")
            if not overwrite:
                raise ValidationError(
                    f"A profile named {clean_name!r} already exists"
                )

        values = self.service.capture_values()
        document = {
            "format": PROFILE_FORMAT,
            "version": PROFILE_VERSION,
            "name": clean_name,
            "description": clean_description,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "values": values,
            "assets": [],
        }
        ensure_dir(self.profiles_dir)
        try:
            atomic_write_json(path, document, mode=0o600)
        except StorageError as exc:
            raise StorageError(f"Could not save profile {path}: {exc}") from exc
        return Profile(
            name=clean_name,
            description=clean_description,
            values=values,
            path=path,
        )

    def load_profile(self, path: Path) -> Profile:
        profile_path = self._saved_profile_path(path)
        data = self._read_json(profile_path)
        return self._profile_from_document(data, profile_path)

    def _profile_from_document(self, data: object, path: Optional[Path]) -> Profile:
        if not isinstance(data, dict):
            raise ValidationError("Profile must be a JSON object")
        if data.get("format") != PROFILE_FORMAT:
            raise ValidationError("Profile has an unsupported format")
        version = data.get("version")
        if version not in (2, PROFILE_VERSION):
            raise ValidationError("Profile has an unsupported version")

        name = data.get("name")
        description = data.get("description", "")
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("Profile is missing a name")
        if not isinstance(description, str):
            raise ValidationError("Profile description must be a string")

        combined: dict[str, Any] = {}
        assets: tuple[str, ...] = ()
        if version == 2:
            raw_settings = data.get("settings")
            raw_css = data.get("css")
            if not isinstance(raw_settings, dict) or not isinstance(raw_css, dict):
                raise ValidationError("Profile settings and css maps must be objects")
            for control_id, value in raw_settings.items():
                if control_id not in _SETTING_IDS:
                    raise ValidationError(f"Unknown profile setting control: {control_id}")
                combined[control_id] = value
            for control_id, value in raw_css.items():
                if control_id not in _CSS_IDS:
                    raise ValidationError(f"Unknown profile CSS control: {control_id}")
                combined[control_id] = value
        else:
            raw_values = data.get("values")
            raw_assets = data.get("assets", [])
            if not isinstance(raw_values, dict):
                raise ValidationError("Profile values must be an object")
            if not isinstance(raw_assets, list) or not all(
                isinstance(asset, str) and asset.strip() for asset in raw_assets
            ):
                raise ValidationError("Profile assets must be a list of references")
            for control_id, value in raw_values.items():
                if control_id not in _SETTING_IDS and control_id not in _CSS_IDS:
                    raise ValidationError(f"Unknown profile control: {control_id}")
                combined[control_id] = value
            assets = tuple(raw_assets)

        available: dict[str, Any] = {}
        skipped: list[str] = []
        for control_id, value in combined.items():
            if self.service.is_available(control_id):
                available[control_id] = value
            else:
                skipped.append(control_id)
        normalized = self.service.validate_values(available)
        ordered_values = {
            control_id: normalized[control_id]
            for control_id in _ORDERED_CONTROL_IDS
            if control_id in normalized
        }
        return Profile(
            name=name.strip(),
            description=description.strip(),
            values=ordered_values,
            path=path,
            skipped=_ordered_control_ids(skipped),
            assets=assets,
        )

    def import_profile(self, source: Path, *, overwrite: bool = False) -> Profile:
        data = self._read_json(Path(source))
        loaded = self._profile_from_document(data, None)
        target = self.profile_path_for_name(loaded.name)
        if target.is_symlink():
            raise ValidationError("Refusing to overwrite a symbolic link as a profile")
        if target.exists():
            if not target.is_file():
                raise ValidationError(f"Profile path is not a regular file: {target}")
            if not overwrite:
                raise ValidationError(
                    f"A profile named {loaded.name!r} already exists"
                )
        ensure_dir(self.profiles_dir)
        try:
            atomic_write_json(target, data, mode=0o600)
        except StorageError as exc:
            raise StorageError(f"Could not import profile {target}: {exc}") from exc
        return self._profile_from_document(data, target)

    def export_profile(
        self, profile: Profile, destination: Path, *, overwrite: bool = False
    ) -> Path:
        if profile.path is None:
            raise ValidationError("Profile has no saved source file to export")
        source = self._saved_profile_path(profile.path)
        data = self._read_json(source)
        self._profile_from_document(data, source)

        destination = Path(destination)
        if destination.suffix != PROFILE_SUFFIX:
            raise ValidationError("Exported profiles must use the .scent extension")
        parent = destination.parent
        if not parent.exists() or not parent.is_dir():
            raise ValidationError(f"Export folder does not exist: {parent}")
        if destination.is_symlink():
            raise ValidationError("Export destination cannot be a symbolic link")
        if destination.exists():
            if not destination.is_file():
                raise ValidationError("Export destination must be a regular file")
            if not overwrite:
                raise ValidationError(f"Export destination already exists: {destination}")
        if destination.resolve(strict=False) == source:
            raise ValidationError("Export destination must differ from the profile file")
        try:
            atomic_write_json(destination, data, mode=0o600)
        except StorageError as exc:
            raise StorageError(f"Could not export profile {destination}: {exc}") from exc
        return destination

    def delete_profile(self, profile: Profile | Path) -> None:
        path = profile.path if isinstance(profile, Profile) else Path(profile)
        if path is None:
            raise ValidationError("Profile has no saved path")
        saved = self._saved_profile_path(path)
        try:
            saved.unlink()
        except OSError as exc:
            raise StorageError(f"Could not delete profile {saved}: {exc}") from exc

    def list_saved_profiles(self) -> tuple[Profile, ...]:
        if not self.profiles_dir.exists():
            return ()
        profiles: list[Profile] = []
        for path in sorted(self.profiles_dir.glob(f"*{PROFILE_SUFFIX}")):
            try:
                profiles.append(self.load_profile(path))
            except (ValidationError, ScentError):
                continue
        return tuple(profiles)

    def apply_profile(self, profile: Profile) -> TransactionResult:
        available_values: dict[str, Any] = {}
        skipped = list(profile.skipped)
        for control_id, value in profile.values.items():
            if self.service.is_available(control_id):
                available_values[control_id] = value
            elif control_id not in skipped:
                skipped.append(control_id)
        result = self.service.apply_values(available_values)
        return TransactionResult(
            changed_controls=result.changed_controls,
            skipped_controls=_ordered_control_ids(skipped),
            before_resources=result.before_resources,
        )

    def restore_profile(self, path: Path) -> TransactionResult:
        return self.apply_profile(self.load_profile(path))
