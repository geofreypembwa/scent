"""Builders for declarative GSettings and managed CSS controls."""

from __future__ import annotations

from typing import Optional

from scent.core.settings.capabilities import ControlDefinition
from scent.core.settings.gsettings import SettingTarget


def setting_control(
    control_id: str,
    label: str,
    description: str,
    schema_id: str,
    key: str,
    *,
    group: str,
    ui_kind: str = "auto",
    category: Optional[str] = None,
) -> ControlDefinition:
    category = category or control_id.split(".", 1)[0]
    return ControlDefinition(
        id=control_id,
        label=label,
        description=description,
        target=SettingTarget(schema_id, key),
        category=category,
        group=group,
        ui_kind=ui_kind,
    )


def css_control(
    control_id: str,
    label: str,
    description: str,
    css_feature: str,
    *,
    group: str,
    category: Optional[str] = None,
) -> ControlDefinition:
    category = category or control_id.split(".", 1)[0]
    return ControlDefinition(
        id=control_id,
        label=label,
        description=description,
        css_feature=css_feature,
        category=category,
        group=group,
    )
