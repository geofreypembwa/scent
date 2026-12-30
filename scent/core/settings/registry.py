"""Public control and preset registry shared across Scent."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from scent.core.errors import UnknownControlError
from scent.core.settings.capabilities import ControlDefinition
from scent.core.settings.choices import CHOICE_OPTIONS, choice_label, choice_options
from scent.core.settings.controls import CSS_CONTROLS, SETTING_CONTROLS
from scent.core.settings.css_snippets import (
    CSS_COMPACT_HEADERS,
    CSS_GTK3_FEATURES,
    CSS_GTK3_RESOURCE,
    CSS_GTK4_RESOURCE,
    CSS_ROUNDED_CORNERS,
    CSS_SNIPPETS,
    CSS_SUBTLE_BORDERS,
    CSS_TRAFFIC_LIGHTS,
    CSS_TRAFFIC_LIGHTS_GTK3,
    CSS_TRANSLUCENT_WINDOWS,
    css_resource_for_feature,
)
from scent.core.settings.gsettings import SettingTarget
from scent.core.settings.presets import PRESETS, Preset

CONTROLS: dict[str, ControlDefinition] = {
    control.id: control for control in (*SETTING_CONTROLS, *CSS_CONTROLS)
}
CONTROLS_BY_TARGET: dict[str, ControlDefinition] = {
    control.target.identifier: control
    for control in SETTING_CONTROLS
    if control.target is not None
}


def css_control_ids_for_resource(resource_id: str) -> tuple[str, ...]:
    return tuple(
        control.id
        for control in CSS_CONTROLS
        if css_resource_for_feature(control.css_feature) == resource_id
    )


def get_control(control_id: str) -> ControlDefinition:
    try:
        return CONTROLS[control_id]
    except KeyError as exc:
        raise UnknownControlError(f"Unknown control: {control_id}") from exc


def setting_targets() -> tuple[SettingTarget, ...]:
    return tuple(
        control.target for control in SETTING_CONTROLS if control.target is not None
    )


def css_control_ids() -> tuple[str, ...]:
    return tuple(control.id for control in CSS_CONTROLS)


def render_css_for_values(values: Mapping[str, Any]) -> list[tuple[str, str]]:
    features: list[tuple[str, str]] = []
    for control in CSS_CONTROLS:
        feature = control.css_feature
        if feature is None:
            continue
        if values.get(control.id) is True:
            features.append((feature, CSS_SNIPPETS[feature]))
    return features


def validate_preset_settings(preset: Preset) -> tuple[tuple[str, Any], ...]:
    return tuple(preset.settings.items())


def preset_values(preset: Preset) -> dict[str, Any]:
    return dict(validate_preset_settings(preset))


def list_presets() -> Sequence[Preset]:
    return tuple(PRESETS.values())


def preset_asset_ids(preset: Preset) -> tuple[str, ...]:
    return tuple(preset.assets)


__all__ = [
    "CHOICE_OPTIONS",
    "CONTROLS",
    "CONTROLS_BY_TARGET",
    "CSS_COMPACT_HEADERS",
    "CSS_CONTROLS",
    "CSS_GTK3_FEATURES",
    "CSS_GTK3_RESOURCE",
    "CSS_GTK4_RESOURCE",
    "CSS_ROUNDED_CORNERS",
    "CSS_SNIPPETS",
    "CSS_SUBTLE_BORDERS",
    "CSS_TRAFFIC_LIGHTS",
    "CSS_TRAFFIC_LIGHTS_GTK3",
    "CSS_TRANSLUCENT_WINDOWS",
    "PRESETS",
    "SETTING_CONTROLS",
    "Preset",
    "choice_label",
    "choice_options",
    "css_control_ids",
    "css_control_ids_for_resource",
    "css_resource_for_feature",
    "get_control",
    "list_presets",
    "preset_asset_ids",
    "preset_values",
    "render_css_for_values",
    "setting_targets",
    "validate_preset_settings",
]
