"""Small UI helpers for running transactional changes with safe feedback."""

from __future__ import annotations

from typing import Any, Callable, Optional

from gi.repository import Adw, GLib, Gtk

from scent.core.settings.registry import choice_options, get_control
from scent.core.transactions.service import ControlService, TransactionResult


def escape_markup(text: object) -> str:
    """Escape dynamic text for Adw row subtitles that parse Pango markup."""
    return GLib.markup_escape_text(str(text))


def show_toast(window: Adw.ApplicationWindow, message: str) -> None:
    toast = Adw.Toast.new(message)
    toast.set_timeout(5)
    window.add_toast(toast)


def apply_availability(
    row: Adw.PreferencesRow, service: ControlService, control_id: str
) -> bool:
    available = service.is_available(control_id)
    row.set_sensitive(available)
    if available:
        row.set_tooltip_text(None)
    else:
        reason = service.availability_reason(control_id) or "Unavailable on this system"
        if hasattr(row, "set_subtitle"):
            row.set_subtitle(escape_markup(f"Unavailable: {reason}"))
        row.set_tooltip_text(reason)
    return available


def set_choice_options(
    row: Adw.ComboRow, service: ControlService, control_id: str
) -> tuple[tuple[Any, str], ...]:
    choices = service.allowed_choices(control_id) or ()
    options = choice_options(control_id, choices)
    row.set_model(Gtk.StringList.new([label for _value, label in options]))
    return options


def update_spin_range(
    row: Adw.SpinRow, service: ControlService, control_id: str
) -> None:
    bounds = service.number_bounds(control_id)
    if bounds is None:
        return
    lower, upper = bounds
    adjustment = row.get_adjustment()
    if lower is not None:
        adjustment.set_lower(lower)
    if upper is not None:
        adjustment.set_upper(upper)
    span = adjustment.get_upper() - adjustment.get_lower()
    if span > 0:
        adjustment.set_step_increment(min(0.05, span / 10))
        adjustment.set_page_increment(min(0.1, span / 5))
    row.set_adjustment(adjustment)


def skipped_message(
    service: ControlService, result: object
) -> Optional[str]:
    if not isinstance(result, TransactionResult) or not result.skipped_controls:
        return None
    labels: list[str] = []
    for control_id in result.skipped_controls:
        try:
            labels.append(get_control(control_id).label)
        except Exception:
            labels.append(control_id)
    return f"Skipped unavailable controls: {', '.join(labels)}."


def run_change(
    window: Adw.ApplicationWindow,
    operation: Callable[[], object],
    *,
    refresh: Optional[Callable[[], None]] = None,
    success_message: Optional[str] = None,
    result_message: Optional[Callable[[object], Optional[str]]] = None,
    error_prefix: str = "Could not apply change",
    history_label: Optional[str] = None,
) -> bool:
    try:
        outcome = operation()
    except Exception as exc:
        if refresh is not None:
            try:
                refresh()
            except Exception:
                pass
        show_toast(window, f"{error_prefix}: {exc}")
        return False
    record = getattr(window, "record_transaction", None)
    if callable(record):
        record(outcome, history_label or success_message or error_prefix)
    if refresh is not None:
        try:
            refresh()
        except Exception as exc:
            show_toast(window, f"Applied change, but could not refresh the interface: {exc}")
            return True
    message = success_message
    if result_message is not None:
        try:
            extra = result_message(outcome)
        except Exception:
            extra = None
        if extra:
            message = f"{message} {extra}" if message else extra
    if message:
        show_toast(window, message)
    return True


def confirm_action(
    parent: Adw.ApplicationWindow,
    *,
    heading: str,
    body: str,
    confirm_label: str,
    on_confirm: Callable[[], None],
    destructive: bool = False,
) -> Adw.AlertDialog:
    dialog = Adw.AlertDialog()
    dialog.set_heading(heading)
    dialog.set_body(body)
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("confirm", confirm_label)
    dialog.set_response_appearance(
        "confirm",
        Adw.ResponseAppearance.DESTRUCTIVE
        if destructive
        else Adw.ResponseAppearance.SUGGESTED,
    )
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def _on_response(_dialog: Adw.AlertDialog, response: str) -> None:
        if response == "confirm":
            on_confirm()

    dialog.connect("response", _on_response)
    dialog.present(parent)
    return dialog


def confirm_reset(
    window: Adw.ApplicationWindow,
    service: ControlService,
    on_changed: Callable[[], None],
) -> Adw.AlertDialog:
    def _reset() -> None:
        run_change(
            window,
            service.reset_all,
            refresh=on_changed,
            success_message="Reset available settings and removed Scent-managed CSS.",
            result_message=lambda result: skipped_message(service, result),
            error_prefix="Could not reset desktop settings",
            history_label="Reset desktop settings",
        )

    return confirm_action(
        window,
        heading="Reset to GNOME defaults?",
        body=(
            "Available desktop settings will return to their schema defaults and "
            "Scent's managed CSS block will be removed. Changes you made outside "
            "Scent are not tracked, and you can revert this reset afterward."
        ),
        confirm_label="Reset",
        on_confirm=_reset,
        destructive=True,
    )
