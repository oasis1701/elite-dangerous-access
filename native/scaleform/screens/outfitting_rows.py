"""Outfitting: the rows of the shop and of the slot list, and what the whole screen adds to the focused item.

The rows are known by their class, because the same ones stand on other screens.
"""
from __future__ import annotations

import re
from typing import Any

from native.menu_discovery import DiscoveryPacket
from native.scaleform._i18n import _pick, _t
from native.scaleform.blocks import as_toggle
from native.scaleform.dom import _MODULE_CLASS_RE
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_field_fast, _read_fields_fast, _read_string_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import panel_details
from native.scaleform.screens.outfitting import (
    _peek_shop_item_details, _peek_slots_screen_state, _resolve_outfitting_section_context,
)
from native.scaleform.screens.outfitting_helpers import (
    _BARE_AMOUNT_RE, _format_outfitting_compatibility, _is_zero_transfer_time, _peek_outfitting_group_label,
    _read_outfitting_group_or_category_texts, outfitting_window,
)
from native.scaleform.screens.outfitting_reading import (
    group_state, lines_or_note, popup_reading, ship_specs, shop_section, slot_texts, stat_lines,
    store_button, store_row, stored_only, swap_texts, with_mount, without_icons,
)


def _tile_price(graph: DiscoveryPacket, obj: dict, cache: UISessionCache | None, is_merc: Any) -> str | None:
    """The price in credits that the tile itself knows, before the panel beside the list has caught up."""
    cost = _read_field_fast(graph, obj, '_cost', 'int32', cache)
    stored = _read_field_fast(graph, obj, '_isStored', 'boolean', cache)
    return f'{cost:,} Cr' if type(cost) is int and cost > 0 and stored is False and is_merc is False else None


def _fits_nowhere(graph: DiscoveryPacket, obj: dict, cache: UISessionCache | None) -> bool:
    """Whether the game counts no slot for this module. The tile knows it before the panel says why.

    For a module stored at another station (``_storageStatus`` 1) the count is always 0 and means nothing.
    """
    return (_read_field_fast(graph, obj, '_availableItemSlots', 'uint32', cache) == 0
            and not _read_field_fast(graph, obj, '_storageStatus', 'uint32', cache)
            and _read_field_fast(graph, obj, '_isEquipped', 'boolean', cache) is False)


def _quick_shop_details(
    graph: DiscoveryPacket, ancestors: tuple[tuple[dict, str | None], ...],
    cache: UISessionCache | None, name: str | None, price: str | None,
) -> dict[str, Any]:
    """What the spoken line needs, without the stats, and without the panel when the tile knows the price."""
    if price:
        details = _peek_shop_item_details(graph, ancestors, cache=cache, panel=False)
        if details.get('slot_size') is not None:
            return details
    return _peek_shop_item_details(graph, ancestors, cache=cache, expected_item_name=name, with_stats=False)


def shop_item(focus: Focus, reading: Reading) -> None:
    """A module for sale or in storage: price, whether it fits, where it is stored, and its stats."""
    if not reading.texts:
        return
    graph, obj, ancestors, cache = focus.graph, focus.obj, focus.ancestors, focus.cache
    if len(reading.texts) >= 2 and re.fullmatch(r'\d+[A-Za-z]', reading.texts[-1]):
        reading.texts = (reading.texts[-1],) + reading.texts[:-1]
    mod_cls_txt = reading.texts[0] if reading.texts and _MODULE_CLASS_RE.match(reading.texts[0]) else None
    expected_shop_name = next(
        (tok for tok in reading.texts if not _MODULE_CLASS_RE.match(tok)),
        None,
    )
    is_merc_item = _read_field_fast(graph, obj, '_isMercCoinsActive', 'boolean', cache)
    price = _tile_price(graph, obj, cache, is_merc_item)
    details = panel_details(
        cache, (obj.get('as3'), reading.texts),
        quick=lambda: _quick_shop_details(graph, ancestors, cache, expected_shop_name, price),
        full=lambda: _peek_shop_item_details(
            graph, ancestors, cache=cache, include_slot_info=True, expected_item_name=expected_shop_name),
    )
    cost_txt = details.get('cost') or price
    if cost_txt and is_merc_item is True and _BARE_AMOUNT_RE.match(cost_txt.strip()):
        cost_txt = _t('{} 머크 코인', '{} Merc Coins', cost_txt.strip())
    if cost_txt and cost_txt not in reading.texts:
        reading.texts = reading.texts + (cost_txt,)
    slot_unavail = details.get('slot_unavailable')
    if not slot_unavail and details.get('slot_size') is not None and _fits_nowhere(graph, obj, cache):
        slot_unavail = _pick('호환되지 않는 슬롯', 'Incompatible slot')
    compat_tags = _format_outfitting_compatibility(
        mod_cls_txt,
        slot_size=details.get('slot_size'),
        cost_text=(None if is_merc_item is True else details.get('cost') or price),
        credits_text=details.get('credits'),
        cost_desc=details.get('cost_desc'),
        slot_unavailable=slot_unavail,
    )
    for tag in compat_tags:
        if tag not in reading.texts:
            reading.texts = reading.texts + (tag,)
    if slot_unavail:
        already_incompat = any(
            ('장착 불가' in t or 'Too large' in t or slot_unavail.lower() in t.lower())
            for t in reading.texts
        )
        if not already_incompat:
            reading.texts = reading.texts + (slot_unavail,)
    elif details.get('slot_availability'):
        sa_txt = details['slot_availability']
        if sa_txt not in reading.texts:
            reading.texts = reading.texts + (sa_txt,)
    stored_here_tok = any(t.strip().lower() == 'stored here' for t in reading.texts)
    tr_time_val = details.get('transfer_time')
    if stored_here_tok:  # nothing has to be moved, so 'Free transfer' says nothing
        reading.texts = tuple(t for t in reading.texts if t.strip().lower() != 'free transfer')
    redundant_local_storage = stored_here_tok and _is_zero_transfer_time(tr_time_val)
    if details.get('storage_system') and not redundant_local_storage:
        loc_tag = _t('보관 위치 {}', 'Stored at {}', details['storage_system'])
        if loc_tag not in reading.texts:
            reading.texts = reading.texts + (loc_tag,)
    if tr_time_val and not redundant_local_storage:
        tt_tag = _t('이송 {}', 'Transfer {}', tr_time_val)
        if tt_tag not in reading.texts:
            reading.texts = reading.texts + (tt_tag,)
    desc_chunks: list[str] = []
    if details.get('stats'):
        desc_chunks.append(_pick('스펙: ', 'Specs: ') + ', '.join(details['stats']))
    if details.get('extra'):
        desc_chunks.append(details['extra'])
    elif details.get('item_desc'):
        desc_chunks.append(details['item_desc'])
    if reading.description and reading.description not in desc_chunks:
        desc_chunks.append(reading.description)
    if desc_chunks:
        reading.description = '. '.join(desc_chunks)
    if focus.root_class == 'Outfitting3App':
        reading.lines = stat_lines(reading.texts[:2], details, cache)
        reading.texts = with_mount(graph, focus.node, reading.texts, cache)


def item_slot(focus: Focus, reading: Reading) -> None:
    """A slot of the ship: what is in it, or while a module waits to be fitted, whether it goes there."""
    if len(reading.texts) >= 2 and reading.texts[0] == 'Class' and reading.texts[1].isdigit():
        reading.texts = (f'Class {reading.texts[1]}',) + reading.texts[2:]
    if focus.root_class != 'Outfitting3App':
        return
    graph, obj, ancestors, cache = focus.graph, focus.obj, focus.ancestors, focus.cache
    slot_fields = _read_fields_fast(
        graph, obj,
        (
            ('_slotID', 'int32'),
            ('_slotSize', 'int32'),
            ('_slotEnabled', 'boolean'),
            ('_itemID', 'int32'),
            ('_itemCategoryID', 'int32'),
            ('_equipItemID', 'int32'),
            ('_equipItemCategoryID', 'int32'),
        ),
        cache,
    )
    slot_id_raw = slot_fields.get('_slotID')
    outfitting_slot_id = slot_id_raw if (type(slot_id_raw) is int and slot_id_raw >= 0) else None
    slot_name_raw = _clean_text_token(_read_string_field_fast(graph, obj, '_slotName', cache))
    slot_size_raw = slot_fields.get('_slotSize')
    slot_enabled_raw = slot_fields.get('_slotEnabled')
    slot_disabled_raw = (
        _clean_text_token(_read_string_field_fast(graph, obj, '_slotDisabledText', cache))
        if slot_enabled_raw is False
        else None
    )
    slot_item_id = slot_fields.get('_itemID')
    slot_equip_item_id = slot_fields.get('_equipItemID')
    slot_equip_cat_id = slot_fields.get('_equipItemCategoryID')
    in_equip_mode = (
        (type(slot_equip_item_id) is int and slot_equip_item_id >= 0)
        or (type(slot_equip_cat_id) is int and slot_equip_cat_id >= 0)
    )
    known_normal_mode = (
        type(slot_equip_item_id) is int and slot_equip_item_id < 0
        and type(slot_equip_cat_id) is int and slot_equip_cat_id < 0
    )

    outfitting_slot_enabled: bool | None = None
    outfitting_slots_state: dict[str, Any] | None = None
    slot_details: dict[str, Any] | None = None
    if in_equip_mode:
        slot_is_empty = type(slot_item_id) is int and slot_item_id < 0
        outfitting_slots_state = _peek_slots_screen_state(
            graph, ancestors, cache, need_item_title=(not slot_is_empty),
        )
        cur_mod_title = None if slot_is_empty else outfitting_slots_state.get('current_item_title')
        eq_action = outfitting_slots_state.get('equip_action_text')
        eq_disabled = outfitting_slots_state.get('equip_disabled_text')
        slot_cls_tok = (
            f'Class {slot_size_raw}'
            if (type(slot_size_raw) is int and slot_size_raw > 0)
            else next((t for t in reading.texts if re.fullmatch(r'Class\s+\d+', t, re.IGNORECASE)), None)
        )
        rebuilt: list[str] = []
        if slot_name_raw and (not cur_mod_title or slot_name_raw.lower() not in cur_mod_title.lower()):
            rebuilt.append(slot_name_raw)
        if slot_cls_tok:
            rebuilt.append(slot_cls_tok)
        if slot_is_empty:
            rebuilt.append(_pick('비어 있음', 'Empty'))
            if slot_enabled_raw is False:
                rebuilt.append(slot_disabled_raw or eq_disabled or _pick('장착 불가', 'Incompatible'))
            else:
                rebuilt.append(_pick('장착 가능', 'Install here'))
            if slot_enabled_raw is not False and not reading.description and eq_action:
                reading.description = eq_action
        else:
            rebuilt.append(_t('현재 {}', 'Current {}', cur_mod_title) if cur_mod_title else _pick('점유됨', 'Occupied'))
            if slot_enabled_raw is False:
                rebuilt.append(slot_disabled_raw or eq_disabled or _pick('장착 불가', 'Incompatible'))
            else:
                rebuilt.append(_pick('교체', 'Replace'))
            if not reading.description:
                s_chunks: list[str] = []
                if cur_mod_title:
                    slot_details = _peek_shop_item_details(
                        graph, ancestors, cache=cache, include_slot_info=False,
                        expected_item_name=None, only_panel='itemDetails',
                    )
                    if slot_details.get('stats'):
                        s_chunks.append(_pick('스펙: ', 'Specs: ') + ', '.join(slot_details['stats']))
                    if slot_details.get('extra'):
                        s_chunks.append(slot_details['extra'])
                    elif slot_details.get('item_desc'):
                        s_chunks.append(slot_details['item_desc'])
                if slot_enabled_raw is not False and eq_action and eq_action not in s_chunks:
                    s_chunks.append(eq_action)
                if s_chunks:
                    reading.description = '. '.join(s_chunks)
        reading.texts = tuple(rebuilt)
    else:
        slot_is_empty_normal = type(slot_item_id) is int and slot_item_id < 0
        if slot_is_empty_normal and len(reading.texts) >= 2:
            cleaned_empty = tuple(t for t in reading.texts if t.strip().lower() != 'browse')
            if cleaned_empty:
                reading.texts = cleaned_empty
        if type(slot_size_raw) is int and slot_size_raw > 0:
            if not any(re.fullmatch(r'Class\s+\d+', t, re.IGNORECASE) for t in reading.texts):
                reading.texts = (f'Class {slot_size_raw}',) + reading.texts
        prepended_slot_name = False
        if slot_name_raw and not any(slot_name_raw.lower() in t.lower() for t in reading.texts):
            reading.texts = (slot_name_raw,) + reading.texts
            prepended_slot_name = True
        if slot_is_empty_normal and not any(('empty' in t.lower() or '비어' in t) for t in reading.texts):
            reading.texts = reading.texts + (_pick('비어 있음', 'Empty'),)
        if slot_enabled_raw is False:
            if slot_disabled_raw:
                if not any(slot_disabled_raw.lower() in t.lower() for t in reading.texts):
                    reading.texts = reading.texts + (slot_disabled_raw,)
            else:
                outfitting_slot_enabled = False
        if not reading.description and not slot_is_empty_normal:
            expected_slot_mod = next(
                (
                    tok for tok in reading.texts
                    if not re.fullmatch(r'Class\s+\d+', tok, re.IGNORECASE)
                    and not _MODULE_CLASS_RE.match(tok)
                    and (not prepended_slot_name or tok != slot_name_raw)
                    and tok != slot_disabled_raw
                ),
                None,
            )
            slot_details = panel_details(
                cache, (obj.get('as3'), reading.texts), quick=dict,
                full=lambda: _peek_shop_item_details(
                    graph, ancestors, cache=cache, include_slot_info=False, expected_item_name=expected_slot_mod),
            )
            s_chunks = []
            if slot_details.get('stats'):
                s_chunks.append(_pick('스펙: ', 'Specs: ') + ', '.join(slot_details['stats']))
            if slot_details.get('extra'):
                s_chunks.append(slot_details['extra'])
            elif slot_details.get('item_desc'):
                s_chunks.append(slot_details['item_desc'])
            if s_chunks:
                reading.description = '. '.join(s_chunks)

    if outfitting_slot_enabled is False:
        reading.enabled = False
    reading.slot_id = outfitting_slot_id
    reading.found['empty_slot'] = type(slot_item_id) is int and slot_item_id < 0
    reading.found['slots'] = {
        'slots_state': outfitting_slots_state, 'force_equip_mode': in_equip_mode, 'known_normal_mode': known_normal_mode}
    reading.lines = stat_lines(reading.texts, slot_details, cache)
    reading.texts = with_mount(graph, focus.node, (swap_texts if in_equip_mode else slot_texts)(reading.texts), cache)


def button_with_description(_focus: Focus, reading: Reading) -> None:
    """The title first. A long text above it is a description."""
    if len(reading.texts) == 2:
        first, title = reading.texts
        if len(first) > 24 and not reading.description:
            reading.texts, reading.description = (title,), first
        else:
            reading.texts = (title, first)


def group_or_category(focus: Focus, reading: Reading) -> None:
    reading.texts = _read_outfitting_group_or_category_texts(
        focus.graph, focus.node, focus.obj, focus.short_cls, reading.texts, focus.cache)


def outfitting(focus: Focus, reading: Reading) -> None:
    """The window about a module, and the part of the screen the focus is in."""
    graph, ancestors, cache, short_cls = focus.graph, focus.ancestors, focus.cache, focus.short_cls
    if short_cls == 'SortOnComboBox' or focus.name == 'sortOnComboBox' and short_cls not in OUTFITTING_ROWS:
        named = tuple(text for text in ('Sort', _pick('콤보상자', 'Combo box')) if text not in reading.texts)
        reading.texts = named + reading.texts
    outfitting_window(focus, reading)
    if reading.popup_label is not None and focus.name == 'sellButton' and any(
            'required module' in text.lower() for text in reading.texts):
        reading.enabled = False
    window, lines = popup_reading(graph, ancestors, cache)
    if window:
        reading.popup_label, reading.lines = window, lines
    if not reading.texts:
        reading.texts = _peek_outfitting_group_label(graph, ancestors, cache)
    if reading.section_name is None and reading.popup_label is None:
        name, label = _resolve_outfitting_section_context(
            graph, ancestors, short_cls, focus.name, cache, **reading.found.get('slots', {}))
        if not name:
            name, label = shop_section(graph, short_cls, ancestors, cache)
        if name and label:
            reading.section_name, reading.section_label = name, label


def outfitting_wording(focus: Focus, reading: Reading) -> None:
    """What the rows say about themselves, once the shared readers have found their texts, and the page of Ship Specs."""
    graph, obj, ancestors, cache, short_cls = focus.graph, focus.obj, focus.ancestors, focus.cache, focus.short_cls
    if short_cls in ('ItemSlotGroupButton', 'ShopGroupButton'):
        reading.texts = group_state(graph, short_cls, reading.texts, ancestors, cache)
    if short_cls in ('ShopGroupButton', 'ShopCategoryItem'):
        reading.texts = stored_only(graph, ancestors, reading.texts, cache)
    if short_cls == 'StorageTreeItemRenderer':
        reading.texts, reading.can_open = store_row(graph, obj, reading.texts, cache)
    elif short_cls == 'StoreMultipleButton':
        reading.texts = store_button(reading.texts)
    elif short_cls == 'SwitchButton':
        reading.texts = as_toggle(reading.texts)
    ship_specs(focus, reading)
    reading.lines = tuple(map(without_icons, lines_or_note(short_cls, reading.lines)))
    reading.texts = tuple(map(without_icons, reading.texts))
    reading.description, reading.popup_label, reading.section_label = map(
        without_icons, (reading.description, reading.popup_label, reading.section_label))


OUTFITTING_ROWS = {
    'ShopItem': shop_item, 'ItemSlot': item_slot, 'ButtonWithDescription': button_with_description,
    'ShopGroupButton': group_or_category, 'ShopCategoryItem': group_or_category,
}
