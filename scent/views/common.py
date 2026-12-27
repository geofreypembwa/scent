"""Small UI helpers for running transactional changes with safe feedback."""

from __future__ import annotations

from typing import Callable, Optional

from gi.repository import Adw


def show_toast(window: Adw.PreferencesWindow, message: str) -> None:
    window.add_toast(Adw.Toast.new(message))


def run_change(
    window: Adw.PreferencesWindow,
    operation: Callable[[], object],
    *,
    refresh: Optional[Callable[[], None]] = None,
    success_message: Optional[str] = None,
    error_prefix: str = "Could not apply change",
) -> bool:
    try:
        operation()
    except Exception as exc:
        if refresh is not None:
            try:
                refresh()
            except Exception:
                pass
        show_toast(window, f"{error_prefix}: {exc}")
        return False
    if refresh is not None:
        try:
            refresh()
        except Exception as exc:
            show_toast(window, f"Applied change, but could not refresh the interface: {exc}")
            return True
    if success_message:
        show_toast(window, success_message)
    return True
