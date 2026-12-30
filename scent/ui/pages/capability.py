"""Generated capability pages built from the shared control registry."""

from __future__ import annotations

from typing import Any, Callable, Optional

from gi.repository import Adw, Gtk

from scent.core.settings.capabilities import (
    CAPABILITY_PAGES,
    ControlDefinition,
    PageDefinition,
    page_definition,
)
from scent.core.settings.layout import build_button_layout, window_button_state
from scent.core.settings.registry import CONTROLS, choice_options
from scent.core.settings.search import SearchIndex
from scent.core.transactions.service import ControlService
from scent.ui.common import (
    apply_availability,
    confirm_action,
    run_change,
    set_choice_options,
    show_toast,
)

INTEGER_TYPES = {"i", "u", "x", "t"}
NUMERIC_TYPES = INTEGER_TYPES | {"d"}
ARRAY_TYPES = {"as", "ai", "au", "ad"}


def _display_value(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return str(value)


def _parse_entry_value(value_type: Optional[str], text: str) -> Any:
    text = text.strip()
    if value_type in ARRAY_TYPES:
        return [part.strip() for part in text.split(",") if part.strip()]
    return text


class CapabilityPage(Adw.PreferencesPage):
    def __init__(
        self,
        page: PageDefinition,
        service: ControlService,
        window: Adw.ApplicationWindow,
        on_changed: Callable[[], None],
    ):
        super().__init__()
        self.page = page
        self.service = service
        self.window = window
        self.on_changed = on_changed
        self._updating = False
        self._rows: dict[str, tuple[ControlDefinition, Adw.PreferencesRow, Adw.PreferencesGroup, Any]] = {}
        self._groups: dict[str, Adw.PreferencesGroup] = {}
        self._query = ""

        self.set_title(page.title)
        self.set_icon_name(page.icon_name)

        self._build_page()
        self._search = self._build_search_index()
        self.reload()

    def _build_page(self) -> None:
        controls = [
            control
            for control in CONTROLS.values()
            if control.category == self.page.id
        ]
        for control in controls:
            group = self._groups.get(control.group)
            if group is None:
                group = Adw.PreferencesGroup()
                group.set_title(control.group)
                self._groups[control.group] = group
                self.add(group)
            self._build_control(control, group)

    def _build_control(
        self,
        control: ControlDefinition,
        group: Adw.PreferencesGroup,
    ) -> None:
        if control.ui_kind == "window_buttons":
            widget, state = self._build_button_layout(control)
        elif control.is_css:
            widget, state = self._build_switch(control)
        else:
            value_type = self.service.value_type(control.id)
            choices = self.service.allowed_choices(control.id)
            if value_type == "b":
                widget, state = self._build_switch(control)
            elif value_type in NUMERIC_TYPES:
                widget, state = self._build_spin(control, value_type)
            elif choices is not None:
                widget, state = self._build_combo(control)
            else:
                widget, state = self._build_entry(control, value_type)

        reset_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        reset_button.set_tooltip_text("Reset to default")
        reset_button.set_valign(Gtk.Align.CENTER)
        reset_button.add_css_class("flat")
        reset_button.connect("clicked", self._on_reset_clicked, control.id)
        widget.add_suffix(reset_button)

        group.add(widget)
        self._rows[control.id] = (control, widget, group, state)

    def _base_row(self, control: ControlDefinition, row_type: type) -> Adw.PreferencesRow:
        row = row_type()
        row.set_title(control.label)
        if hasattr(row, "set_subtitle"):
            row.set_subtitle(control.description)
        else:
            row.set_tooltip_text(control.description)
        return row

    def _build_switch(
        self, control: ControlDefinition
    ) -> tuple[Adw.PreferencesRow, Adw.SwitchRow]:
        row = self._base_row(control, Adw.SwitchRow)
        row.connect("notify::active", self._on_switch_changed, control)
        return row, row

    def _build_spin(
        self, control: ControlDefinition, value_type: str
    ) -> tuple[Adw.PreferencesRow, Adw.SpinRow]:
        row = self._base_row(control, Adw.SpinRow)
        is_integer = value_type in INTEGER_TYPES
        bounds = self.service.number_bounds(control.id) or (None, None)
        lower = bounds[0] if bounds[0] is not None else (0.0 if is_integer else -100.0)
        upper = bounds[1] if bounds[1] is not None else (100.0 if is_integer else 100.0)
        span = upper - lower
        step = min(1.0 if is_integer else 0.05, span / 10) if span > 0 else 0.05
        adjustment = Gtk.Adjustment.new(
            lower, lower, upper, step, min(step * 5, span if span > 0 else step), 0
        )
        row.set_adjustment(adjustment)
        row.set_digits(0 if is_integer else 2)
        row.connect("notify::value", self._on_spin_changed, control, value_type)
        return row, row

    def _build_combo(
        self, control: ControlDefinition
    ) -> tuple[Adw.PreferencesRow, Adw.ComboRow]:
        row = self._base_row(control, Adw.ComboRow)
        options = set_choice_options(row, self.service, control.id)
        row.connect("notify::selected", self._on_combo_changed, control, options)
        return row, row

    def _build_entry(
        self, control: ControlDefinition, value_type: Optional[str]
    ) -> tuple[Adw.PreferencesRow, Adw.EntryRow]:
        row = self._base_row(control, Adw.EntryRow)
        row.set_show_apply_button(True)
        if control.ui_kind == "shortcut":
            row.set_title(f"{control.label} (comma-separated)")
        row.connect("apply", self._on_entry_apply, control, value_type)
        return row, row

    def _build_button_layout(
        self, control: ControlDefinition
    ) -> tuple[Adw.PreferencesRow, tuple[Adw.ComboRow, Adw.SwitchRow, Adw.SwitchRow, Adw.SwitchRow]]:
        expander = Adw.ExpanderRow()
        expander.set_title(control.label)
        expander.set_subtitle(control.description)
        expander.set_expanded(False)

        placement_row = Adw.ComboRow()
        placement_row.set_title("Placement")
        placement_row.set_model(Gtk.StringList.new(["Right", "Left"]))
        expander.add_row(placement_row)

        close_row = Adw.SwitchRow()
        close_row.set_title("Show Close Button")
        expander.add_row(close_row)

        minimize_row = Adw.SwitchRow()
        minimize_row.set_title("Show Minimize Button")
        expander.add_row(minimize_row)

        maximize_row = Adw.SwitchRow()
        maximize_row.set_title("Show Maximize Button")
        expander.add_row(maximize_row)

        for row in (placement_row, close_row, minimize_row, maximize_row):
            signal = "notify::selected" if row is placement_row else "notify::active"
            row.connect(signal, self._on_button_layout_changed, control)

        return expander, (placement_row, close_row, minimize_row, maximize_row)

    def _apply_control(self, control: ControlDefinition, value: Any) -> None:
        run_change(
            self.window,
            lambda: self.service.set_value(control.id, value),
            refresh=self.on_changed,
            error_prefix=f"Could not change {control.label}",
            history_label=f"Change {control.label}",
        )

    def _on_switch_changed(self, row: Adw.SwitchRow, _pspec, control: ControlDefinition) -> None:
        if self._updating or not self.service.is_available(control.id):
            return
        self._apply_control(control, row.get_active())

    def _on_spin_changed(
        self,
        row: Adw.SpinRow,
        _pspec,
        control: ControlDefinition,
        value_type: str,
    ) -> None:
        if self._updating or not self.service.is_available(control.id):
            return
        value = row.get_value()
        if value_type in INTEGER_TYPES:
            self._apply_control(control, int(round(value)))
        else:
            self._apply_control(control, round(float(value), 4))

    def _on_combo_changed(
        self,
        row: Adw.ComboRow,
        _pspec,
        control: ControlDefinition,
        options: tuple[tuple[Any, str], ...],
    ) -> None:
        if self._updating or not self.service.is_available(control.id):
            return
        selected = row.get_selected()
        if 0 <= selected < len(options):
            self._apply_control(control, options[selected][0])

    def _on_entry_apply(
        self,
        row: Adw.EntryRow,
        control: ControlDefinition,
        value_type: Optional[str],
    ) -> None:
        if self._updating or not self.service.is_available(control.id):
            return
        value = _parse_entry_value(value_type, row.get_text())
        self._apply_control(control, value)

    def _on_button_layout_changed(
        self,
        _row: Adw.PreferencesRow,
        _pspec,
        control: ControlDefinition,
    ) -> None:
        if self._updating or not self.service.is_available(control.id):
            return
        _definition, _widget, _group, state = self._rows[control.id]
        placement_row, close_row, minimize_row, maximize_row = state
        current = self.service.get_value(control.id)
        current_state = window_button_state(str(current))
        layout = build_button_layout(
            "left" if placement_row.get_selected() == 1 else "right",
            close_row.get_active(),
            minimize_row.get_active(),
            maximize_row.get_active(),
            current_state.left_specials,
            current_state.right_specials,
        )
        self._apply_control(control, layout)

    def _on_reset_clicked(self, _button: Gtk.Button, control_id: str) -> None:
        control = CONTROLS[control_id]

        def _reset() -> None:
            run_change(
                self.window,
                lambda: self.service.reset_control(control_id),
                refresh=self.on_changed,
                success_message=f"Reset {control.label} to default",
                error_prefix=f"Could not reset {control.label}",
                history_label=f"Reset {control.label}",
            )

        confirm_action(
            self.window,
            heading=f"Reset {control.label}?",
            body=(
                "This control will return to its default value. You can undo "
                "this change afterward."
            ),
            confirm_label="Reset",
            on_confirm=_reset,
            destructive=True,
        )

    def reload(self) -> None:
        self._updating = True
        try:
            css_values = self.service.get_css_values()
            for control_id, (control, widget, _group, state) in self._rows.items():
                available = apply_availability(widget, self.service, control_id)
                if not available:
                    continue
                if control.is_css:
                    if control.css_feature is None:
                        continue
                    state.set_active(bool(css_values.get(control.id, False)))
                    continue
                value = self.service.get_value(control_id)
                value_type = self.service.value_type(control_id)
                if control.ui_kind == "window_buttons":
                    placement_row, close_row, minimize_row, maximize_row = state
                    button_state = window_button_state(str(value))
                    placement_row.set_selected(
                        0 if button_state.placement == "right" else 1
                    )
                    close_row.set_active(button_state.close)
                    minimize_row.set_active(button_state.minimize)
                    maximize_row.set_active(button_state.maximize)
                elif isinstance(state, Adw.SwitchRow):
                    state.set_active(bool(value))
                elif isinstance(state, Adw.SpinRow):
                    state.set_value(float(value))
                elif isinstance(state, Adw.ComboRow):
                    options = self.service.allowed_choices(control_id) or ()
                    mapped = choice_options(control_id, options)
                    selected = next(
                        (
                            index
                            for index, (option, _label) in enumerate(mapped)
                            if option == value
                        ),
                        0,
                    )
                    state.set_selected(selected)
                elif isinstance(state, Adw.EntryRow):
                    state.set_text(_display_value(value))
        finally:
            self._updating = False
        self._apply_filter()

    def _build_search_index(self) -> SearchIndex:
        index = SearchIndex()
        for control, _widget, _group, _state in self._rows.values():
            index.add(
                control.id,
                control.label,
                page=self.page.title,
                group=control.group,
                keywords=(control.description, control.id),
            )
        return index

    def filter(self, query: str) -> list[ControlDefinition]:
        self._query = query.strip().lower()
        return self._apply_filter()

    def _apply_filter(self) -> list[ControlDefinition]:
        matches: list[ControlDefinition] = []
        group_visibility: dict[str, bool] = {}
        matched_ids = {
            hit.id for hit in self._search.search(self._query)
        } if self._query else None
        for control, widget, group, _state in self._rows.values():
            visible = matched_ids is None or control.id in matched_ids
            widget.set_visible(visible)
            group_visibility[control.group] = group_visibility.get(control.group, False) or visible
            if visible:
                matches.append(control)
        for group_name, group in self._groups.items():
            group.set_visible(group_visibility.get(group_name, False))
        return matches


class SearchView(Adw.PreferencesPage):
    def __init__(self, window: "ScentWindow"):
        super().__init__()
        self.window = window
        self.set_title("Search")
        self.set_icon_name("system-search-symbolic")
        self._group = Adw.PreferencesGroup()
        self._group.set_title("Matching Settings")
        self.add(self._group)
        self._rows: list[Gtk.Widget] = []
        self._matches: list[tuple[PageDefinition, ControlDefinition]] = []
        self._index = SearchIndex()
        self._by_id: dict[str, tuple[PageDefinition, ControlDefinition]] = {}
        for page in CAPABILITY_PAGES:
            for control in CONTROLS.values():
                if control.category != page.id:
                    continue
                self._by_id[control.id] = (page, control)
                self._index.add(
                    control.id,
                    control.label,
                    page=page.title,
                    group=control.group,
                    keywords=(control.description, control.id),
                )

    def set_query(self, query: str) -> None:
        for row in self._rows:
            self._group.remove(row)
        self._rows.clear()
        self._matches.clear()

        if not query.strip():
            return
        for hit in self._index.search(query):
            page, control = self._by_id[hit.id]
            self._matches.append((page, control))
            row = Adw.ActionRow()
            row.set_title(control.label)
            row.set_subtitle(f"{page.title}  {control.group}")
            row.set_activatable(True)
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.connect("activated", self._on_activated, page.id)
            self._group.add(row)
            self._rows.append(row)

        if not self._matches:
            row = Adw.ActionRow()
            row.set_title("No settings found")
            row.set_subtitle("Try a different name or description.")
            self._group.add(row)
            self._rows.append(row)

    def _on_activated(self, _row: Adw.ActionRow, page_id: str) -> None:
        self.window.open_search_page(page_id)


class CapabilityViews:
    @staticmethod
    def create(
        service: ControlService,
        window: Adw.ApplicationWindow,
        on_changed: Callable[[], None],
    ) -> dict[str, CapabilityPage]:
        return {
            page.id: CapabilityPage(page, service, window, on_changed)
            for page in CAPABILITY_PAGES
        }
