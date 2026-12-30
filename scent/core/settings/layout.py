"""Lossless parsing and rebuilding of GNOME's button-layout setting."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from scent.core.errors import LayoutError

BUTTON_NAMES = ("close", "minimize", "maximize")
LEFT_BUTTON_ORDER = ("close", "minimize", "maximize")
RIGHT_BUTTON_ORDER = ("minimize", "maximize", "close")


@dataclass(frozen=True)
class ParsedButtonLayout:
    left: tuple[str, ...]
    right: tuple[str, ...]

    def render(self) -> str:
        return f"{','.join(self.left)}:{','.join(self.right)}"


@dataclass(frozen=True)
class WindowButtonState:
    placement: str
    close: bool
    minimize: bool
    maximize: bool
    left_specials: tuple[str, ...] = ()
    right_specials: tuple[str, ...] = ()


def _tokens(side: str) -> tuple[str, ...]:
    return tuple(token.strip() for token in side.split(",") if token.strip())


def parse_button_layout(value: str) -> ParsedButtonLayout:
    if not isinstance(value, str):
        raise LayoutError("Window button layout must be a string")
    if ":" in value:
        left, right = value.split(":", 1)
    else:
        left, right = value, ""
    return ParsedButtonLayout(_tokens(left), _tokens(right))


def window_button_state(value: str) -> WindowButtonState:
    parsed = parse_button_layout(value)
    left_buttons = [token for token in parsed.left if token in BUTTON_NAMES]
    right_buttons = [token for token in parsed.right if token in BUTTON_NAMES]

    if left_buttons and len(left_buttons) >= len(right_buttons):
        placement = "left"
    elif right_buttons:
        placement = "right"
    else:
        placement = "right"

    buttons = set(left_buttons) | set(right_buttons)
    return WindowButtonState(
        placement=placement,
        close="close" in buttons,
        minimize="minimize" in buttons,
        maximize="maximize" in buttons,
        left_specials=tuple(token for token in parsed.left if token not in BUTTON_NAMES),
        right_specials=tuple(token for token in parsed.right if token not in BUTTON_NAMES),
    )


def build_button_layout(
    placement: str,
    show_close: bool,
    show_minimize: bool,
    show_maximize: bool,
    left_specials: Iterable[str] = (),
    right_specials: Iterable[str] = (),
) -> str:
    if placement not in ("left", "right"):
        raise LayoutError(f"Unknown window button placement: {placement!r}")

    selected = {
        "close": bool(show_close),
        "minimize": bool(show_minimize),
        "maximize": bool(show_maximize),
    }
    left = [str(token) for token in left_specials]
    right = [str(token) for token in right_specials]

    if placement == "left":
        left.extend(name for name in LEFT_BUTTON_ORDER if selected[name])
    else:
        right.extend(name for name in RIGHT_BUTTON_ORDER if selected[name])

    return ParsedButtonLayout(tuple(left), tuple(right)).render()


def state_to_button_layout(state: WindowButtonState) -> str:
    return build_button_layout(
        placement=state.placement,
        show_close=state.close,
        show_minimize=state.minimize,
        show_maximize=state.maximize,
        left_specials=state.left_specials,
        right_specials=state.right_specials,
    )


def preserve_window_specials(target_layout: str, current_layout: str) -> str:
    """Apply target placement/buttons while retaining current non-button tokens."""
    target = window_button_state(target_layout)
    current = window_button_state(current_layout)
    merged = replace(
        target,
        left_specials=target.left_specials or current.left_specials,
        right_specials=target.right_specials or current.right_specials,
    )
    return state_to_button_layout(merged)
