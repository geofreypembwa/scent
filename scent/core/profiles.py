"""Versioned Scent profiles and their preset integration."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from scent.core.errors import StorageError, ValidationError
from scent.core.registry import CSS_CONTROLS, SETTING_CONTROLS
from scent.core.service import ControlService, TransactionResult
from scent.core.storage import atomic_write_json, ensure_dir

PROFILE_FORMAT = "scent-profile"
PROFILE_VERSION = 2
PROFILE_SUFFIX = ".scent"

_SETTING_IDS = {control.id for control in SETTING_CONTROLS}
_CSS_IDS = {control.id for control in CSS_CONTROLS}


@dataclass(frozen=True)
class Profile:
    name: str
    description: str
    values: Mapping[str, Any]
    path: Optional[Path] = None


def slugify_profile_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")
    return slug or "custom"


class ProfileManager:
    """Captures and restores validated, versioned Scent profiles."""

    def __init__(self, service: ControlService, profiles_dir: Path):
        self.service = service
        self.profiles_dir = profiles_dir

    def save_profile(self, name: str, description: str = "") -> Profile:
        clean_name = name.strip() or "Custom Desktop"
        values = self.service.capture_values()
        settings = {
            control_id: value
            for control_id, value in values.items()
            if control_id in _SETTING_IDS
        }
        css = {
            control_id: value
            for control_id, value in values.items()
            if control_id in _CSS_IDS
        }
        document = {
            "format": PROFILE_FORMAT,
            "version": PROFILE_VERSION,
            "name": clean_name,
            "description": description.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "settings": settings,
            "css": css,
        }
        ensure_dir(self.profiles_dir)
        path = self.profiles_dir / f"{slugify_profile_name(clean_name)}{PROFILE_SUFFIX}"
        try:
            atomic_write_json(path, document, mode=0o600)
        except StorageError as exc:
            raise StorageError(f"Could not save profile {path}: {exc}") from exc
        return Profile(
            name=clean_name,
            description=description.strip(),
            values=dict(values),
            path=path,
        )

    def load_profile(self, path: Path) -> Profile:
        try:
            raw = Path(path).read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Could not read profile {path}: {exc}") from exc
        return self._profile_from_document(data, Path(path))

    def _profile_from_document(self, data: object, path: Optional[Path]) -> Profile:
        if not isinstance(data, dict):
            raise ValidationError("Profile must be a JSON object")
        if data.get("format") != PROFILE_FORMAT:
            raise ValidationError("Profile has an unsupported format")
        if data.get("version") != PROFILE_VERSION:
            raise ValidationError("Profile has an unsupported version")

        name = data.get("name")
        description = data.get("description", "")
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("Profile is missing a name")
        if not isinstance(description, str):
            raise ValidationError("Profile description must be a string")

        raw_settings = data.get("settings")
        raw_css = data.get("css")
        if not isinstance(raw_settings, dict) or not isinstance(raw_css, dict):
            raise ValidationError("Profile settings and css maps must be objects")

        combined: dict[str, Any] = {}
        for control_id, value in raw_settings.items():
            if control_id not in _SETTING_IDS:
                raise ValidationError(f"Unknown profile setting control: {control_id}")
            combined[control_id] = value
        for control_id, value in raw_css.items():
            if control_id not in _CSS_IDS:
                raise ValidationError(f"Unknown profile CSS control: {control_id}")
            combined[control_id] = value

        normalized = self.service.validate_values(combined)
        return Profile(
            name=name.strip(),
            description=description.strip(),
            values=normalized,
            path=path,
        )

    def list_saved_profiles(self) -> tuple[Profile, ...]:
        if not self.profiles_dir.exists():
            return ()
        profiles: list[Profile] = []
        for path in sorted(self.profiles_dir.glob(f"*{PROFILE_SUFFIX}")):
            try:
                profiles.append(self.load_profile(path))
            except (ValidationError, OSError):
                continue
        return tuple(profiles)

    def apply_profile(self, profile: Profile) -> TransactionResult:
        return self.service.apply_values(profile.values)

    def restore_profile(self, path: Path) -> TransactionResult:
        return self.apply_profile(self.load_profile(path))
