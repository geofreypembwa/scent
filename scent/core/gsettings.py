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
SCHEMA_DASH_TO_DOCK = "org.gnome.shell.extensions.dash-to-dock"

SUPPORTED_TYPES = ("b", "s", "d", "i")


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


def _type_label(value_type: str) -> str:
    return {
        "b": "boolean",
        "s": "string",
        "d": "number",
        "i": "integer",
    }.get(value_type, value_type)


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
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidSettingError(f"{type_name} expects a number")
        result = float(value)
        if not math.isfinite(result):
            raise InvalidSettingError(f"{type_name} must be a finite number")
        if spec.minimum is not None and result < spec.minimum:
            raise InvalidSettingError(f"{type_name} must be at least {spec.minimum}")
        if spec.maximum is not None and result > spec.maximum:
            raise InvalidSettingError(f"{type_name} must be at most {spec.maximum}")
        return result

    if spec.value_type == "i":
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidSettingError(f"{type_name} expects an integer")
        if spec.minimum is not None and value < spec.minimum:
            raise InvalidSettingError(f"{type_name} must be at least {spec.minimum}")
        if spec.maximum is not None and value > spec.maximum:
            raise InvalidSettingError(f"{type_name} must be at most {spec.maximum}")
        return value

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
