"""Readers for every screen: what stands in when the focused item has no text of its own, and what is added to every row.

They run in the order of ``SHARED``, after the readers of the screen. Most of them only act while there is no text yet.
"""
from __future__ import annotations

from native.scaleform._i18n import _pick
from native.scaleform.cuts import spoken_part
from native.scaleform.dom import (
    _collect_named_texts, _collect_structured_texts, _find_icon_labels, _label_from_slot_metadata,
)
from native.scaleform.focus_format import _clean_text_token, _order_and_clean_texts, _resolve_section_or_popup
from native.scaleform.focus_list import _resolve_scrolling_list_index
from native.scaleform.labels import POPUP_LABELS, _ROW_CLASS_HINTS, _control_fallback_label, _short_class_name
from native.scaleform.memory import _read_fields_fast
from native.scaleform.reading import Focus, Reader, Reading
from native.scaleform.screens._batch import _children, _read_string_fields_fast, parts_by_name
from native.scaleform.screens.cockpit_panels import _peek_dialog_panel_shim, _peek_role_panel_screen_title
from native.scaleform.screens.location_details import location_details
from native.scaleform.screens.missions_and_codex import _MISSION_DETAILS_CLASSES, _collect_mission_details_texts
from native.scaleform.screens.station_services import _peek_ship_services_status
from native.scaleform.screens.widgets import (
    _LOCATION_BTN_TO_LABEL, _peek_location_panel_button_label, _peek_subpanel_active_title, _peek_subpanel_empty_notice,
)

_LAYOUT_CLASSES = ('Box', 'VBox', 'HBox', 'Canvas')


def has_own_label(focus: Focus, reading: Reading) -> bool:
    """Whether labels.py has a name for this control, which is said when nothing on the screen names it."""
    return _control_fallback_label(
        focus.node.get('name'), root_class=focus.root_class, section_name=reading.section_name,
    ) is not None


def nameless(focus: Focus, reading: Reading) -> bool:
    return not reading.texts and not has_own_label(focus, reading)


def add_description(reading: Reading, text: str | None) -> None:
    if text and not reading.description:
        reading.description = text


def combo_box(focus: Focus, reading: Reading) -> None:
    """Whether the list of a combo box is open, and its prompt while nothing is chosen.

    With two choices the game hides the arrow and just switches between them, so there is no list to speak of.
    """
    if focus.short_cls not in ('ComboBox', 'ComboBoxItemRenderer'):
        return
    names = ('{}', 'core.components:ComboBox::{}')
    if reading.expanded is None:
        fields = [name.format('_menuVisible') for name in names]
        shown = _read_fields_fast(focus.graph, focus.obj, tuple((name, 'boolean') for name in fields), focus.cache)
        value = next((shown[name] for name in fields if shown.get(name) is not None), None)
        arrow = parts_by_name(focus.graph, focus.node, ('arrow',), depth=4, hidden=True).get('arrow') if value is False else None
        if isinstance(value, bool) and not (arrow and arrow.get('own_visible') is False):
            reading.expanded = value
    if not reading.texts:
        fields = [name.format('_defaultPrompt') for name in names]
        prompts = _read_string_fields_fast(focus.graph, focus.obj, tuple(fields), focus.cache)
        prompt = _clean_text_token(prompts.get(fields[0]) or prompts.get(fields[1]))
        if prompt:
            reading.texts = (prompt,)


def message_button(focus: Focus, reading: Reading) -> None:
    """The icon buttons beside a message of the Comms panel, with the message."""
    if focus.short_cls == 'DialogPanelButton' and not reading.texts:
        texts, body = _peek_dialog_panel_shim(focus.graph, focus.ancestors)
        reading.texts = texts or reading.texts
        add_description(reading, body)


def service_button(focus: Focus, reading: Reading) -> None:
    """Outfitting, Livery and so on are icons. The panel beside them names the focused one and says if it is unavailable."""
    if focus.short_cls == 'DSStationButton' and not reading.texts:
        heading, notice = _peek_ship_services_status(focus.graph, focus.ancestors, focus.cache)
        if heading:
            reading.texts = (heading, notice) if notice else (heading,)


def named_beside(focus: Focus, reading: Reading) -> None:
    """Icons of the cockpit panels whose name stands somewhere else on the panel."""
    graph, ancestors, cache = focus.graph, focus.ancestors, focus.cache
    if not reading.texts and focus.name in _LOCATION_BTN_TO_LABEL:
        label = _peek_location_panel_button_label(graph, ancestors, focus.name, cache)
        reading.texts = (label,) if label else ()
    if not reading.texts and focus.root_class == 'RolePanel3App' and focus.short_cls == 'VerticalTab':
        title = _peek_role_panel_screen_title(graph, ancestors)
        reading.texts = (title,) if title else ()
    if not reading.texts and focus.root_class in (None, 'CockpitInternalPanelApp'):
        title = _peek_subpanel_active_title(graph, ancestors, cache)
        if title:
            notice = _peek_subpanel_empty_notice(graph, ancestors)
            reading.texts = (title, notice) if notice else (title,)


def icon_name(focus: Focus, reading: Reading) -> None:
    """The name in the fields of the item, or that of a known icon. A name made from an icon's class waits for the end."""
    if nameless(focus, reading):
        label = _label_from_slot_metadata(focus.graph, focus.obj, focus.cache)
        reading.texts = (label,) if label else ()
    if nameless(focus, reading):
        exact, reading.icon_label = _find_icon_labels(focus.graph, focus.node, focus.cache)
        if exact:
            notice = _peek_subpanel_empty_notice(focus.graph, focus.ancestors)
            reading.texts = (exact, notice) if notice else (exact,)


def mission_briefing(focus: Focus, reading: Reading) -> None:
    """The briefing of the mission around the focus. On the left panel the first focus is its Close button."""
    on_close = (focus.root_class == 'CockpitExternalPanelApp' and not reading.description
                and bool(reading.texts) and reading.texts[0].lower() == 'close')
    if not on_close and not nameless(focus, reading):
        return
    panel = next((node for node, cls in reversed(focus.ancestors) if _short_class_name(cls) in _MISSION_DETAILS_CLASSES), None)
    if panel is None:
        return
    texts, body = _collect_mission_details_texts(focus.graph, panel, focus.cache)
    if not reading.texts and texts:
        reading.texts = spoken_part(focus.graph, texts, 16)
        add_description(reading, body)
    elif reading.texts and (texts or body):
        reading.description = ', '.join([*texts, body] if body else texts)


def _popup_name(cls: str | None) -> str | None:
    short = _short_class_name(cls)
    if short in POPUP_LABELS or 'Popup' in short or 'Dialog' in short:
        return POPUP_LABELS.get(short, POPUP_LABELS['InfoPopup'])
    return None


def label_nearby(focus: Focus, reading: Reading) -> None:
    """A label that stands beside the item or around it, as for the icon buttons of the cockpit menu and of small windows."""
    if not nameless(focus, reading):
        return
    graph = focus.graph
    for around, cls in reversed(focus.ancestors):
        for part in _children(graph, around)[:24] if around.get('kind') == 'container' else ():
            name = (part.get('name') or '').lower()
            if (part['address'] == focus.node['address'] or part.get('own_visible') is False
                    or 'label' not in name or 'back' in name):
                continue
            texts, body = _order_and_clean_texts(_collect_named_texts(graph, part, max_nodes=32))
            if texts:
                reading.texts = texts
                add_description(reading, body)
                if reading.popup_label is None:
                    reading.popup_label = next(filter(None, (_popup_name(c) for _node, c in reversed(focus.ancestors))), None)
                return
        window = _popup_name(cls)
        if window is not None:
            texts, body = _order_and_clean_texts(_collect_named_texts(graph, around, max_nodes=96))
            if texts:
                reading.texts = texts
                add_description(reading, body)
                if reading.popup_label is None:
                    reading.popup_label = window
                return


def details_window(focus: Focus, reading: Reading) -> None:
    """The Details window of the left panel. It needs the caption of the focused button, so it runs after label_nearby."""
    if focus.root_class == 'CockpitExternalPanelApp' and reading.texts:
        location_details(focus, reading)


def icon_class_name(_focus: Focus, reading: Reading) -> None:
    if not reading.texts and reading.icon_label:
        reading.texts = (reading.icon_label,)


def section_summary(focus: Focus, reading: Reading) -> None:
    """All texts of the section when the focus is on a part that only arranges others, such as a summary."""
    if (not nameless(focus, reading) or reading.is_wait_state or reading.section_label is None
            or focus.short_cls in ('LHSMenuButton', 'RHSMenuButton')):  # their names fade in a moment later
        return
    for node, cls in reversed(focus.ancestors):
        name, short = node.get('name') or '', _short_class_name(cls)
        if focus.root_class == 'MapUIApp' and (
                name in ('leftHandPanel', 'rightHandPanel') or short in ('LeftHandPanel', 'RightHandPanel')):
            continue
        label, _window = _resolve_section_or_popup(node.get('name'), cls, root_class=focus.root_class)
        if label is not None and short not in _MISSION_DETAILS_CLASSES:
            texts, body = _collect_structured_texts(focus.graph, node, max_nodes=240)
            if texts:
                reading.texts = spoken_part(focus.graph, texts, 12)
                add_description(reading, body)
            else:
                reading.texts = (_pick('항목 없음', 'No items'),)
            return


def row_around(focus: Focus, reading: Reading) -> None:
    """The name of the row for a control inside it."""
    if focus.name not in ('active', 'toggle', 'checkbox'):
        return
    row = next((node for node, cls in reversed(focus.ancestors[-3:])
                if any(hint in _short_class_name(cls) for hint in _ROW_CLASS_HINTS)), None)
    if row is None:
        return
    texts, _body = _order_and_clean_texts(_collect_named_texts(focus.graph, row, max_nodes=32))
    merged = list(dict.fromkeys(text for text in texts if text not in reading.texts))
    merged += [text for text in reading.texts if text not in merged]
    if merged:
        reading.texts = tuple(merged)


def list_index(focus: Focus, reading: Reading) -> None:
    if reading.focused_index is None and focus.ancestors:
        reading.focused_index = _resolve_scrolling_list_index(focus.graph, focus.node, focus.short_cls, focus.ancestors, focus.cache)


def says_something(focus: Focus, reading: Reading) -> bool:
    """A part that only arranges others and has nothing to say is no focus of its own."""
    return bool(reading.is_text_input or reading.is_wait_state or reading.texts or has_own_label(focus, reading)
                or focus.short_cls not in _LAYOUT_CLASSES)


SHARED: tuple[Reader, ...] = (
    combo_box, message_button, service_button, named_beside, icon_name, mission_briefing, label_nearby, details_window,
    icon_class_name, section_summary, row_around, list_index,
)
