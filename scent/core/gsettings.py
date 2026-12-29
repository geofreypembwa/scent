"""Typed, validating access to system GSettings."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional

from gi.repository import Gio, GLib

from scent.core.errors import (
    InvalidSettingError,
    SettingWriteError,
    SettingsUnavailableError,
    ScentError,
    ValidationError,
)

SCHEMA_WM_PREF = "org.gnome.desktop.wm.preferences"
SCHEMA_INTERFACE = "org.gnome.desktop.interface"
SCHEMA_TOUCHPAD = "org.gnome.desktop.peripherals.touchpad"
SCHEMA_MUTTER = "org.gnome.mutter"
SCHEMA_SHELL = "org.gnome.shell"
SCHEMA_WM_KEYBINDINGS = "org.gnome.desktop.wm.keybindings"
SCHEMA_MOUSE = "org.gnome.desktop.peripherals.mouse"
SCHEMA_KEYBOARD = "org.gnome.desktop.peripherals.keyboard"
SCHEMA_BACKGROUND = "org.gnome.desktop.background"
SCHEMA_SCREENSAVER = "org.gnome.desktop.screensaver"
SCHEMA_INPUT_SOURCES = "org.gnome.desktop.input-sources"
SCHEMA_CALENDAR = "org.gnome.desktop.calendar"
SCHEMA_DATETIME = "org.gnome.desktop.datetime"
SCHEMA_NOTIFICATIONS = "org.gnome.desktop.notifications"
SCHEMA_SOUND = "org.gnome.desktop.sound"
SCHEMA_SESSION = "org.gnome.desktop.session"
SCHEMA_POWER = "org.gnome.settings-daemon.plugins.power"

SUPPORTED_TYPES = (
    "b",
    "s",
    "d",
    "i",
    "u",
    "x",
    "t",
    "as",
    "ai",
    "au",
    "ad",
    "a(ss)",
)


@dataclass(frozen=True)
class SettingTarget:
    schema_id: str
    key: str

    @property
    def identifier(self) -> str:
        return f"{self.schema_id}:{self.key}"


@dataclass(frozen=True)
class SettingSpec:
    schema_id: str
    key: str
    value_type: str
    default: Any
    choices: Optional[tuple[Any, ...]] = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None


@dataclass(frozen=True)
class SettingState:
    value: Any
    user_set: bool

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "user_set": self.user_set}

    @classmethod
    def from_dict(cls, data: Any) -> "SettingState":
        if not isinstance(data, dict) or "value" not in data or "user_set" not in data:
            raise ValidationError("Invalid stored setting state")
        if not isinstance(data["user_set"], bool):
            raise ValidationError("Stored setting state has invalid user_set flag")
        return cls(value=data["value"], user_set=data["user_set"])


_INTEGER_TYPES: dict[str, tuple[int, int]] = {
    "i": (-(2**31), 2**31 - 1),
    "u": (0, 2**32 - 1),
    "x": (-(2**63), 2**63 - 1),
    "t": (0, 2**64 - 1),
}
_SEQUENCE_TYPES = ("as", "ai", "au", "ad", "a(ss)")


def _type_label(value_type: str) -> str:
    return {
        "b": "boolean",
        "s": "string",
        "d": "number",
        "i": "integer",
        "u": "unsigned integer",
        "x": "64-bit integer",
        "t": "64-bit unsigned integer",
        "as": "string list",
        "ai": "integer list",
        "au": "unsigned integer list",
        "ad": "number list",
        "a(ss)": "string pair list",
    }.get(value_type, value_type)


def _checked_number(
    type_name: str,
    value: Any,
    spec: SettingSpec,
    *,
    as_float: bool,
) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidSettingError(f"{type_name} expects a number")
    result = float(value) if as_float else int(value)
    if as_float and not math.isfinite(result):
        raise InvalidSettingError(f"{type_name} must be a finite number")
    if not as_float and isinstance(value, float) and not value.is_integer():
        raise InvalidSettingError(f"{type_name} expects an integer")
    if spec.minimum is not None and result < spec.minimum:
        raise InvalidSettingError(f"{type_name} must be at least {spec.minimum}")
    if spec.maximum is not None and result > spec.maximum:
        raise InvalidSettingError(f"{type_name} must be at most {spec.maximum}")
    return result


def _checked_integer(type_name: str, value: Any, spec: SettingSpec) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidSettingError(f"{type_name} expects an integer")
    low, high = _INTEGER_TYPES[spec.value_type]
    low = max(low, int(spec.minimum)) if spec.minimum is not None else low
    high = min(high, int(spec.maximum)) if spec.maximum is not None else high
    if value < low:
        raise InvalidSettingError(f"{type_name} must be at least {low}")
    if value > high:
        raise InvalidSettingError(f"{type_name} must be at most {high}")
    return value


def coerce_value(spec: SettingSpec, value: Any) -> Any:
    """Validate and normalize a Python value against a GSettings schema key."""
    type_name = f"{spec.schema_id}:{spec.key}"

    if spec.value_type == "b":
        if type(value) is not bool:
            raise InvalidSettingError(f"{type_name} expects a boolean")
        return value

    if spec.value_type == "s":
        if not isinstance(value, str):
            raise InvalidSettingError(f"{type_name} expects a string")
        if spec.choices is not None and value not in spec.choices:
            allowed = ", ".join(repr(choice) for choice in spec.choices)
            raise InvalidSettingError(f"{type_name} must be one of: {allowed}")
        return value

    if spec.value_type == "d":
        return _checked_number(type_name, value, spec, as_float=True)

    if spec.value_type in _INTEGER_TYPES:
        return _checked_integer(type_name, value, spec)

    if spec.value_type in _SEQUENCE_TYPES:
        if not isinstance(value, (list, tuple)):
            raise InvalidSettingError(f"{type_name} expects a list")
        if spec.value_type == "as":
            if not all(isinstance(item, str) for item in value):
                raise InvalidSettingError(f"{type_name} expects a list of strings")
            return list(value)
        if spec.value_type in ("ai", "au"):
            low, high = _INTEGER_TYPES["i" if spec.value_type == "ai" else "u"]
            items: list[int] = []
            for item in value:
                if isinstance(item, bool) or not isinstance(item, int):
                    raise InvalidSettingError(
                        f"{type_name} expects a list of integers"
                    )
                if not low <= item <= high:
                    raise InvalidSettingError(
                        f"{type_name} contains an out-of-range integer: {item}"
                    )
                items.append(item)
            return items
        if spec.value_type == "ad":
            items = []
            for item in value:
                if isinstance(item, bool) or not isinstance(item, (int, float)):
                    raise InvalidSettingError(f"{type_name} expects a list of numbers")
                number = float(item)
                if not math.isfinite(number):
                    raise InvalidSettingError(
                        f"{type_name} must contain only finite numbers"
                    )
                items.append(number)
            return items
        pairs: list[tuple[str, str]] = []
        for item in value:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise InvalidSettingError(
                    f"{type_name} expects a list of two-string tuples"
                )
            if not all(isinstance(part, str) for part in item):
                raise InvalidSettingError(
                    f"{type_name} expects a list of two-string tuples"
                )
            pairs.append((item[0], item[1]))
        return pairs

    raise InvalidSettingError(
        f"{type_name} uses unsupported GSettings type {_type_label(spec.value_type)!r}"
    )


class SettingsBackend(ABC):
    """Interface used by the transaction engine; fake backends are used in tests."""

    @abstractmethod
    def describe(self, schema_id: str, key: str) -> SettingSpec:
        raise NotImplementedError

    @abstractmethod
    def get(self, schema_id: str, key: str) -> Any:
        raise NotImplementedError

    def validate(self, schema_id: str, key: str, value: Any) -> Any:
        return coerce_value(self.describe(schema_id, key), value)

    @abstractmethod
    def set(self, schema_id: str, key: str, value: Any) -> None:
        raise NotImplementedError

    @abstractmethod
    def reset(self, schema_id: str, key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def capture(self, schema_id: str, key: str) -> SettingState:
        raise NotImplementedError

    def restore(self, schema_id: str, key: str, state: SettingState) -> None:
        if state.user_set:
            self.set(schema_id, key, state.value)
        else:
            self.reset(schema_id, key)

    def connect_changed(
        self, schema_id: str, key: str, callback: Callable[[Any, str], None]
    ) -> Optional[int]:
        return None


class GioSettingsBackend(SettingsBackend):
    """GSettings backend using Gio.Settings with schema introspection."""

    def __init__(self, schema_source: Optional[Gio.SettingsSchemaSource] = None):
        self._schema_source = schema_source or Gio.SettingsSchemaSource.get_default()
        self._schemas: dict[str, Optional[Gio.SettingsSchema]] = {}
        self._settings: dict[str, Optional[Gio.Settings]] = {}
        self._specs: dict[tuple[str, str], SettingSpec] = {}

    def _schema(self, schema_id: str) -> Gio.SettingsSchema:
        if schema_id in self._schemas:
            schema = self._schemas[schema_id]
        else:
            schema = (
                self._schema_source.lookup(schema_id, True)
                if self._schema_source is not None
                else None
            )
            self._schemas[schema_id] = schema
        if schema is None:
            raise SettingsUnavailableError(f"GSettings schema {schema_id!r} is not installed")
        return schema

    def _settings_for(self, schema_id: str) -> Gio.Settings:
        schema = self._schema(schema_id)
        if schema_id not in self._settings:
            try:
                self._settings[schema_id] = Gio.Settings.new(schema_id)
            except Exception as exc:
                self._settings[schema_id] = None
                raise SettingsUnavailableError(
                    f"Could not open GSettings schema {schema_id!r}: {exc}"
                ) from exc
        settings = self._settings[schema_id]
        if settings is None:
            raise SettingsUnavailableError(f"Could not open GSettings schema {schema_id!r}")
        return settings

    def describe(self, schema_id: str, key: str) -> SettingSpec:
        cache_key = (schema_id, key)
        if cache_key in self._specs:
            return self._specs[cache_key]

        schema = self._schema(schema_id)
        if not schema.has_key(key):
            raise SettingsUnavailableError(f"GSettings key {schema_id}:{key} does not exist")
        schema_key = schema.get_key(key)
        value_type = schema_key.get_value_type().dup_string()
        if value_type not in SUPPORTED_TYPES:
            raise SettingsUnavailableError(
                f"GSettings key {schema_id}:{key} has unsupported type {value_type!r}"
            )

        choices = None
        minimum = None
        maximum = None
        try:
            range_info = schema_key.get_range()
            range_kind = range_info[0]
            if range_kind == "enum":
                choices = tuple(range_info[1])
            elif range_kind == "range":
                minimum, maximum = range_info[1]
        except Exception:
            choices = None
            minimum = None
            maximum = None

        spec = SettingSpec(
            schema_id=schema_id,
            key=key,
            value_type=value_type,
            default=schema_key.get_default_value().unpack(),
            choices=choices,
            minimum=minimum,
            maximum=maximum,
        )
        self._specs[cache_key] = spec
        return spec

    def _variant(self, spec: SettingSpec, value: Any) -> GLib.Variant:
        if spec.value_type == "b":
            return GLib.Variant.new_boolean(value)
        if spec.value_type == "s":
            return GLib.Variant.new_string(value)
        if spec.value_type == "d":
            return GLib.Variant.new_double(value)
        if spec.value_type == "i":
            return GLib.Variant.new_int32(value)
        if spec.value_type == "u":
            return GLib.Variant.new_uint32(value)
        if spec.value_type in SUPPORTED_TYPES:
            return GLib.Variant(spec.value_type, value)
        raise InvalidSettingError(f"Unsupported GSettings type {spec.value_type!r}")

    def get(self, schema_id: str, key: str) -> Any:
        self.describe(schema_id, key)
        try:
            return self._settings_for(schema_id).get_value(key).unpack()
        except ScentError:
            raise
        except Exception as exc:
            raise SettingsUnavailableError(
                f"Could not read {schema_id}:{key}: {exc}"
            ) from exc

    def set(self, schema_id: str, key: str, value: Any) -> None:
        spec = self.describe(schema_id, key)
        normalized = coerce_value(spec, value)
        try:
            applied = self._settings_for(schema_id).set_value(
                key, self._variant(spec, normalized)
            )
        except ScentError:
            raise
        except Exception as exc:
            raise SettingWriteError(f"Could not write {schema_id}:{key}: {exc}") from exc
        if applied is False:
            raise SettingWriteError(f"GSettings rejected {schema_id}:{key}")

    def reset(self, schema_id: str, key: str) -> None:
        self.describe(schema_id, key)
        try:
            self._settings_for(schema_id).reset(key)
        except ScentError:
            raise
        except Exception as exc:
            raise SettingWriteError(f"Could not reset {schema_id}:{key}: {exc}") from exc

    def capture(self, schema_id: str, key: str) -> SettingState:
        self.describe(schema_id, key)
        settings = self._settings_for(schema_id)
        try:
            user_value = settings.get_user_value(key)
            current_value = settings.get_value(key).unpack()
        except Exception as exc:
            raise SettingsUnavailableError(
                f"Could not snapshot {schema_id}:{key}: {exc}"
            ) from exc
        return SettingState(value=current_value, user_set=user_value is not None)

    def connect_changed(
        self, schema_id: str, key: str, callback: Callable[[Any, str], None]
    ) -> Optional[int]:
        self.describe(schema_id, key)
        try:
            return self._settings_for(schema_id).connect(f"changed::{key}", callback)
        except Exception as exc:
            raise SettingsUnavailableError(
                f"Could not watch {schema_id}:{key}: {exc}"
            ) from exc
