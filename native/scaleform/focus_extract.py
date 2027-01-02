"""Turn the focused item into a reading: run its readers, then read its states."""
from __future__ import annotations

from dataclasses import fields, replace
from typing import Any

from native.menu_discovery import DiscoveryPacket
from native.scaleform.cuts import note_limit
from native.scaleform.dom import _find_ancestor, _safe_from_display
from native.scaleform.memory import _read_fields_fast
from native.scaleform.models import UISessionCache
from native.scaleform.readers import readers_for, state_readers_for
from native.scaleform.reading import Ancestors, Focus, Reader, Reading
from native.scaleform.screens.fallbacks import says_something
from native.scaleform.screens.text_input import _is_text_input_control

_MAP_FIELDS = ('searchField', 'nameField')
_FIELD_CLASSES = ('InputField', 'SearchInputField', 'PixelLimitInputField', 'PixelLimitInputfield')


def _extract_focused_node_hit(
    graph: DiscoveryPacket,
    node: dict,
    obj: dict,
    cls: str | None,
    *,
    cache: UISessionCache | None = None,
    root_class: str | None = None,
    section_name: str | None = None,
    section_label: str | None = None,
    popup_label: str | None = None,
    focused_index: int | None = None,
    ancestors: Ancestors = (),
) -> dict[str, Any] | None:
    """What to say about a focused item. None for a part that only arranges others and has nothing to say."""
    is_text_input = _is_text_input_control(graph, node, obj, cls, cache)
    if root_class == 'MapUIApp' and node.get('name') not in _MAP_FIELDS:
        # Typing on the map can move the focus into the field. The field itself stays the item then.
        around = _find_ancestor(ancestors, classes=_FIELD_CLASSES, names=_MAP_FIELDS)
        field = _safe_from_display(graph, around[0]) if around is not None else None
        if field is not None:
            node, obj, cls, is_text_input = around[0], field, around[1] or cls, True
    focus = Focus(graph, node, obj, cls, ancestors, root_class, cache)
    reading = Reading(section_name=section_name, section_label=section_label, popup_label=popup_label,
                      focused_index=focused_index, is_text_input=is_text_input)
    for reader in readers_for(focus, reading):
        _run(reader, focus, reading)
    if not says_something(focus, reading):
        return None
    _read_states(focus, reading)
    for reader in state_readers_for(focus):
        _run(reader, focus, reading)
    return {
        'section_name': reading.section_name,
        'section_label': reading.section_label,
        'popup_label': reading.popup_label,
        'control_name': node.get('name'),
        'control_class': cls,
        'texts': reading.texts,
        'description': reading.description,
        'focused_index': reading.focused_index,
        'enabled': reading.enabled,
        'toggled': reading.toggled,
        'expanded': reading.expanded,
        'is_text_input': reading.is_text_input,
        'input_value': reading.input_value,
        'is_editing': reading.is_editing,
        'slot_id': reading.slot_id,
        'is_wait_state': reading.is_wait_state,
        'reader_lines': reading.lines,
        'aside': reading.aside,
    }


def _run(reader: Reader, focus: Focus, reading: Reading) -> None:
    """A fault in one reader must not silence the line. What the others found is still said, and the session log names the reader.

    Faults of the memory itself go on to the caller, which reads the screen again.
    """
    before = replace(reading, states=dict(reading.states), found=dict(reading.found))
    try:
        reader(focus, reading)
    except (TypeError, AttributeError, KeyError, IndexError) as fault:
        for field in fields(reading):
            setattr(reading, field.name, getattr(before, field.name))
        note_limit('reader_failed', {'name': f'{reader.__name__}: {type(fault).__name__}'}, 0)


def _state_fields(focus: Focus, reading: Reading) -> tuple[tuple[str, str], ...]:
    """Only the fields that are still open."""
    names = ['_enabled']
    if focus.root_class == 'StationMenu2App' and 'Button' in focus.short_cls:
        names.append('_selectable')
    if not reading.is_text_input:
        if reading.toggled is None:
            names += ['_toggleable', '_toggled']
        if reading.expanded is None:
            names.append('_expanded')
    return tuple((name, 'boolean') for name in names)


def _read_states(focus: Focus, reading: Reading) -> None:
    """What a reader has set stays. A control that can't be toggled says 'selected' only while it is."""
    states = reading.states = _read_fields_fast(focus.graph, focus.obj, _state_fields(focus, reading), focus.cache)
    if reading.enabled is None:
        reading.enabled = states.get('_enabled')
    if reading.toggled is None and (states.get('_toggleable') is True or states.get('_toggled') is True):
        reading.toggled = states.get('_toggled')
    if reading.expanded is None and reading.can_open:
        reading.expanded = states.get('_expanded')
