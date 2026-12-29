"""Shell effects that run inside Scent Shell. No downloads and no root.

Each effect is one switch in Scent's shell options file. The Scent Shell
extension reads the same file and turns its own built-in effect code on or off.
"""

from __future__ import annotations

from dataclasses import dataclass

from scent.core.errors import ScentError
from scent.core.paths import AppPaths
from scent.core.shell_config import load_config, save_config


@dataclass(frozen=True)
class Effect:
    id: str
    name: str
    description: str
    icon: str


EFFECTS: tuple[Effect, ...] = (
    Effect(
        id="blur",
        name="Shell Blur",
        description=(
            "Blur the top bar and give Scent Shell panels a frosted glass "
            "look. Runs inside Scent Shell. No download."
        ),
        icon="applications-graphics-symbolic",
    ),
    Effect(
        id="liquid_glass",
        name="Liquid Glass",
        description=(
            "Add a glass tint, soft gradient, and bright edges to Scent "
            "Shell panels and widgets. Runs inside Scent Shell. No download."
        ),
        icon="preferences-desktop-theme-symbolic",
    ),
    Effect(
        id="magic_lamp",
        name="Magic Lamp (Genie Effect)",
        description=(
            "Minimize and restore windows with a genie lamp animation that "
            "runs inside Scent Shell. Adapted from the GPL-3.0-or-later "
            "Compiz alike magic lamp effect by Mauro Pepe."
        ),
        icon="window-minimize-symbolic",
    ),
    Effect(
        id="wobbly_windows",
        name="Wobbly Windows",
        description=(
            "Make windows wobble and stretch while you move them. Runs "
            "inside Scent Shell. Adapted from the GPL-3.0-or-later Compiz "
            "windows effect by Mauro Pepe."
        ),
        icon="window-move-symbolic",
    ),
    Effect(
        id="desktop_cube",
        name="Desktop Cube",
        description=(
            "Show workspaces as faces of a 3D cube when you switch. Runs "
            "inside Scent Shell. Adapted from the GPL-3.0-or-later Desktop "
            "Cube extension by Simon Schneegans."
        ),
        icon="view-grid-symbolic",
    ),
)

_BY_ID = {effect.id: effect for effect in EFFECTS}


def get_effect(effect_id: str) -> Effect:
    try:
        return _BY_ID[effect_id]
    except KeyError as exc:
        raise ScentError(f"Unknown shell effect: {effect_id}") from exc


class EffectManager:
    """Turns Scent Shell's built-in effects on or off in the shell options."""

    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths

    def _config(self):
        return load_config(self.paths.shell_config_file)

    def is_enabled(self, effect_id: str) -> bool:
        get_effect(effect_id)
        return bool(getattr(self._config(), effect_id))

    def enabled_effects(self) -> tuple[str, ...]:
        config = self._config()
        return tuple(
            effect.id
            for effect in EFFECTS
            if bool(getattr(config, effect.id))
        )

    def set_enabled(self, effect_id: str, enabled: bool) -> None:
        effect = get_effect(effect_id)
        config = self._config().updated({effect.id: bool(enabled)})
        save_config(self.paths.shell_config_file, config)
