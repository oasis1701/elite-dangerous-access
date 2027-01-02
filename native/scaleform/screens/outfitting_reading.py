"""Outfitting: which group is open, what the shop is filling, module stats line by line, and Ship Specs.

Build b1e9c86c, recorded on 2026-12-26. Moving through the groups on the left changes nothing. Space opens
the focused group, and ``groupName`` holds the open one, in the slot list as well as in the shop. The panel
beside a list changes its title before its stats, so the first reading of a new module still has the stats
of the one before. ``LoadoutStats`` is the panel for the whole ship, with pages that the game turns with its
own keys (C and Z in the preset), wherever the focus is.
"""
from __future__ import annotations

import re
import time
from typing import Any

from native.scaleform._i18n import _is_korean, _pick, _plural_en, _t
from native.scaleform.blocks import changed_lines, with_change
from native.scaleform.dom import (
    _MODULE_CLASS_RE, _collect_named_texts, _find_ancestor, _find_visible_child, _read_ref_or_child_node, _read_ref_or_child_text, _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.labels import POPUP_LABELS, _short_class_name
from native.scaleform.memory import _read_field_fast, _read_fields_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Ancestors, Focus, Reading
from native.scaleform.screens._batch import (
    _LIVE_ERRORS, _OLD_STATS_SECONDS, _batch_from_display, _children, _class_of, panel_details, parts_by_name,
)
from native.scaleform.screens.outfitting import _peek_shop_item_details

# Outfitting is read several times a second while it is open, so a longer gap means that it was left.
_LEFT_SCREEN_SECONDS = 1.5
_CLASS_RE = re.compile(r'^Class\s+(\d+)$', re.IGNORECASE)
_CURRENT_RE, _CLASS_AND_NAME_RE = re.compile(r'^(?:Current|현재) (.+)$'), re.compile(r'^(\d[A-Z]) (.+)$')
_FOR_SALE_RE = re.compile(r'^(?:\d+ available for |크레딧 \d|머크 코인 \d)')
_PAGE_RE = re.compile(r'^(\d+)\s*/\s*(\d+)$')
_MOUNT_ICON_RE = re.compile(r'^WeaponMode(\w+?)Icon(?:Owned)?$')
# 'Gimballed' and 'Fixed' are the game's words. The icon for turrets was not recorded, so that name is expected only.
_MOUNTS = {'Gimbal': ('짐벌', 'Gimballed'), 'Fixed': ('고정', 'Fixed'), 'Turret': ('터렛', 'Turreted')}
_EMPTY_COMPARTMENT = 'empty internal compartment'
_GROUP_SCREENS = {'ItemSlotGroupButton': 'SlotsScreen', 'ShopGroupButton': 'ShopCategoriesScreen'}


def without_icons(text: str | None) -> str | None:
    """Say the game's icon for engineering, which its texts hold as '[mod]', as a word where it adds something."""
    if not text or '[mod' not in text:
        return text
    text = re.sub(r'\s*(\(Pre-Engineered\))\s*\[mod(?:_owned)?\]', r' \1', text)
    text = re.sub(r'^\[mod(?:_owned)?\]\s*', '', text)
    return re.sub(r'\s*\[mod(?:_owned)?\]', _pick(', 개조됨', ', modified'), text)


def slot_texts(texts: tuple[str, ...]) -> tuple[str, ...]:
    """'Class 2', 'Power Plant', '2E' as the module first and the size of its slot last."""
    size = next((found[1] for found in map(_CLASS_RE.match, texts) if found), None)
    out = [_pick('비어 있음', 'Empty') if text.lower() == _EMPTY_COMPARTMENT else text
           for text in texts if not _CLASS_RE.match(text)]
    if size:
        out.append(_t('클래스 {} 슬롯', 'class {} slot', size))
    return tuple(out)


def swap_texts(texts: tuple[str, ...]) -> tuple[str, ...]:
    """'Class 1', 'Current 1G Pulse Laser', 'Replace' in the order of a normal slot, with what happens last."""
    size = next((found[1] for found in map(_CLASS_RE.match, texts) if found), None)
    out: list[str] = []
    for text in (text for text in texts if not _CLASS_RE.match(text)):
        current = _CURRENT_RE.match(text)
        module = current and _CLASS_AND_NAME_RE.match(current[1])
        out += [module[2], module[1]] if module else [current[1] if current else text]
    if size and out:
        out.insert(-1, _t('클래스 {} 슬롯', 'class {} slot', size))
    return tuple(out)


def with_mount(graph: Any, node: dict, texts: tuple[str, ...], cache: UISessionCache | None) -> tuple[str, ...]:
    """Add how a weapon is mounted, which its row or tile shows only as an icon, behind the name of the weapon."""
    icons = _find_visible_child(graph, node, ('moduleIcons',), max_depth=4)
    size = next((index for index, text in enumerate(texts) if _MODULE_CLASS_RE.match(text)), None)
    if icons is None or size is None:
        return texts
    level = [icons]
    for _depth in range(5):
        level = [kid for part in level for kid in _children(graph, part)
                 if kid.get('kind') == 'container' and kid.get('own_visible') is not False]
        for obj in _batch_from_display(graph, level) if level else ():
            found = _MOUNT_ICON_RE.match(_class_of(graph, obj, cache) or '')
            if found and found[1] in _MOUNTS:
                place = size if size else 2  # a slot says its module before the class, and the shop after it
                return (*texts[:place], _pick(*_MOUNTS[found[1]]), *texts[place:])
    return texts


def group_state(graph: Any, short_cls: str, texts: tuple[str, ...], ancestors: Ancestors,
                cache: UISessionCache | None) -> tuple[str, ...]:
    """The name of a group with 'open' or 'closed' behind it. Unknown stays unsaid."""
    screen = _find_ancestor(ancestors, classes=(_GROUP_SCREENS[short_cls],)) if texts else None
    if screen is None:
        return texts
    shown = _read_ref_or_child_text(graph, _safe_from_display(graph, screen[0]), screen[0], 'groupName', cache)
    if not shown:
        return texts
    is_open = shown.casefold() == texts[0].casefold()
    return (texts[0], _pick('열림', 'open') if is_open else _pick('닫힘', 'closed'), *texts[1:])


def stored_only(graph: Any, ancestors: Ancestors, texts: tuple[str, ...], cache: UISessionCache | None) -> tuple[str, ...]:
    """Leave out how many modules are for sale while the screen lists only the stored ones."""
    screen = _find_ancestor(ancestors, classes=('ShopCategoriesScreen',))
    obj = _safe_from_display(graph, screen[0]) if screen is not None else None
    if obj is None or _read_field_fast(graph, obj, '_showStoredItemsOnly', 'boolean', cache) is not True:
        return texts
    return tuple(text for text in texts if not _FOR_SALE_RE.match(text))


def shop_section(graph: Any, short_cls: str, ancestors: Ancestors,
                 cache: UISessionCache | None) -> tuple[str | None, str | None]:
    """Name the side of the shop the focus is on, with the open group and the slot that is being filled."""
    if short_cls not in ('ShopGroupButton', 'ShopCategoryItem'):
        return None, None
    screen = _find_ancestor(ancestors, classes=('ShopCategoriesScreen',))
    if screen is None:
        return None, None
    obj = _safe_from_display(graph, screen[0])
    stored = obj is not None and _read_field_fast(graph, obj, '_showStoredItemsOnly', 'boolean', cache) is True
    if short_cls == 'ShopGroupButton':
        label = _pick('보관 모듈 그룹', 'Stored module groups') if stored else _pick('상점 그룹', 'Shop groups')
        return f'outfitting_shop_groups:{stored}', label
    parts = [_pick('보관 모듈', 'Stored modules') if stored else _pick('상점', 'Shop'), _read_ref_or_child_text(graph, obj, screen[0], 'groupName', cache)]
    slot, node = _read_ref_or_child_node(graph, obj, screen[0], 'selectedSlotInfo', cache)
    size = _read_ref_or_child_text(graph, slot, node, 'slotSizeLabel', cache) if slot or node else None
    if size and size.isdigit():
        parts.append(_t('클래스 {} 슬롯용', 'for class {} slot', size))
    label = ', '.join(part for part in parts if part)
    return f'outfitting_shop_types:{label}', label


def _no_stats_yet() -> str:
    return _pick('아직 정보 없음', 'No stats shown yet')


def lines_or_note(short_cls: str, lines: tuple[str, ...]) -> tuple[str, ...]:
    """Always something for Left Alt and the arrows. Without it the game would take the arrow and move the focus."""
    if lines:
        return lines
    if short_cls in ('ShopItem', 'ItemSlot'):
        return (_no_stats_yet(),)
    return (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)


def stat_lines(name: tuple[str, ...], details: dict[str, Any] | None, cache: UISessionCache | None) -> tuple[str, ...]:
    """The stats and the description of the focused module, one a line, once they belong to it."""
    if not details:
        return ()
    stats = tuple(details.get('stats') or ())
    lines = stats + tuple(text for text in (details.get('extra'), details.get('item_desc')) if text)
    if cache is None:
        return lines
    kept, now = cache.outfitting_stats, time.monotonic()
    if kept is None or kept[0] != name:
        cache.outfitting_stats = (name, now, stats)
        return ()
    if stats and stats == kept[2] and 0 <= now - kept[1] < _OLD_STATS_SECONDS:
        return ()
    return lines


def _changes_behind(graph: Any, ancestors: Ancestors, name: str | None, cache: UISessionCache | None) -> tuple[str, ...]:
    """What the module in the window for buying changes: first the open page of Ship Specs, then the module's own stats.

    The game shows both only behind the window, where they stay as they were on the module's tile.
    """
    content = _find_ancestor(ancestors, classes=('Content',))
    if content is None:
        return ()
    obj = _safe_from_display(graph, content[0])
    specs, node = _read_ref_or_child_node(graph, obj, content[0], 'loadoutStats', cache)
    lines = _specs_page(graph, specs, node, cache) if specs is not None else ()
    _shop, shop = _read_ref_or_child_node(graph, obj, content[0], 'shopBrowserScreen', cache, max_depth=6)
    if shop is not None:
        lines += tuple(_peek_shop_item_details(
            graph, ((shop, 'screens::ShopBrowserScreen'),), cache=cache, include_slot_info=False, expected_item_name=name)['stats'])
    return changed_lines(lines)


def popup_reading(graph: Any, ancestors: Ancestors, cache: UISessionCache | None) -> tuple[str | None, tuple[str, ...]]:
    """The name of the window for one module, with the module in it, and what the window shows about it.

    The name is spoken once when the window opens. The rest is for Left Alt and the arrows.
    """
    found = _find_ancestor(ancestors, classes=('ShopItemPopup', 'EquippedItemPopup'))
    if found is None:
        return None, ()
    node = found[0]
    popup = _safe_from_display(graph, node)

    def text(field: str) -> str | None:
        return _read_ref_or_child_text(graph, popup, node, field, cache)

    module = ' '.join(part for part in (text('moduleClass'), text('itemName')) if part)
    if not module:
        return None, ()
    bought = _short_class_name(found[1]) == 'ShopItemPopup'
    title = (text('title') if bought else None) or POPUP_LABELS[_short_class_name(found[1])]
    _obj, icons = _read_ref_or_child_node(graph, popup, node, 'moduleIconDetails', cache)
    marks = _collect_named_texts(graph, icons) if icons else []  # such as the mount of a weapon
    changes = panel_details(
        cache, ('changes', node['address'], module), quick=lambda: {'lines': ()},
        full=lambda: {'lines': _changes_behind(graph, ancestors, text('itemName'), cache)})['lines'] if bought else ()
    lines = [module, *(_clean_text_token(mark) for _name, mark in marks), *changes, text('itemDescription')]
    for box, label, value in (('itemCost', 'descriptionLabel', 'costLabel'), ('balance', None, 'creditsLabel')):
        obj, part = _read_ref_or_child_node(graph, popup, node, box, cache)
        amount = _read_ref_or_child_text(graph, obj, part, value, cache) if obj or part else None
        if amount:
            what = _read_ref_or_child_text(graph, obj, part, label, cache) if label else _pick('잔액', 'Balance')
            lines.append(f'{what}: {amount}' if what else amount)
    return f'{title}, {module}', tuple(line for line in lines if line)


def store_row(graph: Any, obj: dict, texts: tuple[str, ...], cache: UISessionCache | None) -> tuple[tuple[str, ...], bool]:
    """A row of Store Multiple with its tick box, and whether it is a group that can be opened.

    A single module counts as collapsed in the game too, although there is nothing in it. A ticked row
    gets 'selected' like any other control, so only the empty box needs a word here.
    """
    fields = _read_fields_fast(graph, obj, (
        ('_hasChildren', 'boolean'), ('_numChildNodes', 'int32'), ('_toggled', 'boolean')), cache)
    is_group, count = fields.get('_hasChildren') is not False, fields.get('_numChildNodes')
    if is_group and type(count) is int and count > 0:
        texts = (*texts, _t('모듈 {}개', '{}', count if _is_korean() else _plural_en(count, 'module')))
    if fields.get('_toggled') is False:
        texts = (*texts, _pick('선택 안 됨', 'not selected'))
    return texts, is_group


def store_button(texts: tuple[str, ...]) -> tuple[str, ...]:
    """'0 modules selected', 'Store', '2/600' with the name of the button first."""
    if len(texts) != 3 or not _PAGE_RE.match(texts[2]):
        return texts
    held = _PAGE_RE.match(texts[2])
    return texts[1], texts[0], _t('보관함 {1} 중 {0}', 'storage {} of {}', held[1], held[2])


# Ship Specs


def _named_values(label: str, value: str) -> str:
    """'Speed (top | boost)' and '221 | 322m/s' as 'Speed: top 221, boost 322m/s'."""
    values = [part.strip() for part in value.split('|')]
    if len(values) < 2:
        return f'{label}: {value}'
    title, names = '', []
    found = re.match(r'^(.*?)\s*\((.+)\)$', label)
    if found:
        title, names = found[1], [part.strip() for part in found[2].split('|')]
    elif '/' in label:
        title, _space, first = label.split('/')[0].rpartition(' ')
        names = [first, *(part.strip() for part in label.split('/')[1:])]
    if len(names) == len(values):
        pairs = ', '.join(f'{name} {part}' for name, part in zip(names, values))
        return f'{title}: {pairs}' if title else pairs
    if len(values) == 2:  # Total Mass has the mass now and the most that the thrusters can move
        return f'{label}: ' + _t('{1} 중 {0}', '{} of {}', *values)
    return f'{label}: {", ".join(values)}'


def _stat_changes(graph: Any, stat: dict, obj: dict | None, cache: UISessionCache | None) -> dict[str, Any]:
    """What the arrows of a stat say, by the names the game has for them. The box for the power has three of them."""
    if obj is None:
        return {}
    if _class_of(graph, obj, cache) != 'PowerConsumptionStats':
        return _read_fields_fast(graph, obj, (('_benefit', 'int32'),), cache)
    found = _read_fields_fast(graph, obj, (('_powerAvailableBenefit', 'int32'),), cache)
    readout = parts_by_name(graph, stat, ('readout',)).get('readout')
    drawn = _safe_from_display(graph, readout) if readout is not None else None
    if drawn is not None:
        found |= _read_fields_fast(
            graph, drawn, (('_powerDrawRetractedBenefit', 'int32'), ('_powerDrawDeployedBenefit', 'int32')), cache)
    return found


def _specs_lines(texts: list[tuple[str, str]], changes: dict[str, Any]) -> list[str]:
    fields = {name: text for name, text in texts}
    if 'retractedLabel' in fields:  # the box for the power, whose title and maximum have no names of their own
        rest = [text for name, text in texts if not name.startswith(('retracted', 'deployed'))]
        lines = [with_change(' '.join(sorted(rest, key=lambda text: text[:1].isdigit())), changes.get('_powerAvailableBenefit'))]
        for state in ('retracted', 'deployed'):
            value = fields.get(f'{state}OverdrawnValueField') or fields.get(f'{state}ValueField')
            if value and fields.get(f'{state}Label'):
                lines.append(with_change(f'{fields[f"{state}Label"]} {value}', changes.get(f'_powerDraw{state.title()}Benefit')))
        return [line for line in lines if line]
    lines, value = [], None
    for name, text in texts:
        if name == 'valueField':
            value = text
        elif name == 'labelField' and value is not None:
            lines.append(with_change(_named_values(text, value), changes.get('_benefit')))
            value = None
    return lines


def _stat_nodes(graph: Any, column: dict) -> list[dict]:
    """The stats of one column. They lie in the content of the only part in the column's content."""
    level = column
    for depth in range(4):
        filled = [kid for kid in graph.menu.children(level)
                  if kid.get('own_visible') is not False and kid.get('kind') == 'container'
                  and _collect_named_texts(graph, kid, max_nodes=64)]
        if depth == 3 or len(filled) != 1:
            return filled
        level = filled[0]
    return []


def _specs_page(graph: Any, specs: dict, node: dict | None, cache: UISessionCache | None) -> tuple[str, ...]:
    """The open page, one fact a line below its title, or nothing while the game is still drawing it."""
    try:
        title = _read_ref_or_child_text(graph, specs, node, 'pageTitle', cache)
        _obj, indicator = _read_ref_or_child_node(graph, specs, node, 'pageIndicator', cache)
        drawn = [_clean_text_token(text) for _name, text in _collect_named_texts(graph, indicator)] if indicator else []
        page = next((found for found in map(_PAGE_RE.match, filter(None, drawn)) if found), None)
        head = ', '.join(part for part in (
            title, _t('{1}쪽 중 {0}쪽', 'page {} of {}', page[1], page[2]) if page else None) if part)
        lines = []
        for side in ('statsLeft', 'statsRight'):
            _obj, column = _read_ref_or_child_node(graph, specs, node, side, cache)
            stats = _stat_nodes(graph, column) if column is not None else []
            for stat, obj in zip(stats, _batch_from_display(graph, stats) if stats else ()):
                texts = [(name, _clean_text_token(text)) for name, text in _collect_named_texts(graph, stat, max_nodes=64)]
                lines += _specs_lines([(name, text) for name, text in texts if text], _stat_changes(graph, stat, obj, cache))
    except _LIVE_ERRORS:
        raise
    except Exception:
        return ()  # the focused line is still spoken
    return (head, *lines) if head and lines else ()


def ship_specs(focus: Focus, reading: Reading) -> None:
    """The page of Ship Specs. It is spoken when the player turns it, and the arrows read it.

    On a module the arrows read the module, until the player turns a page there. Everything that has no lines of its own reads the
    open page. With a module of the shop in focus, the page shows the ship as it would be with that module.
    """
    graph, cache = focus.graph, focus.cache
    content = _find_ancestor(focus.ancestors, classes=('Content',)) if cache is not None else None
    if content is None:
        return
    specs, node = _read_ref_or_child_node(graph, _safe_from_display(graph, content[0]), content[0], 'loadoutStats', cache)
    page = _read_field_fast(graph, specs, '_currentPage', 'int32', cache) if specs is not None else None
    if type(page) is not int:
        return
    turned = _turned_page(graph, specs, node, page, (focus.node.get('address'), reading.texts[:2]), cache)
    if turned:
        reading.lines = turned
    elif not reading.lines and not (focus.short_cls == 'ShopItem' or focus.short_cls == 'ItemSlot' and not reading.found.get('empty_slot')):
        reading.lines = panel_details(cache, ('ship specs', page), quick=lambda: {'lines': (_no_stats_yet(),)},
                                      full=lambda: {'lines': _specs_page(graph, specs, node, cache)})['lines']
    spoken = cache.ship_specs[2]
    reading.aside = '. '.join(spoken) if spoken else None


def _turned_page(graph: Any, specs: dict, node: dict | None, page: int, item: tuple, cache: UISessionCache) -> tuple[str, ...]:
    """The lines of the page if the player turned to it on this very item. The page turned last stays in ``cache.ship_specs``.

    A page counts only after two equal readings, because a reading in the middle of the change mixes two pages.
    """
    kept, now = cache.ship_specs, time.monotonic()
    seen, cache.ship_specs_seen = cache.ship_specs_seen, now
    # The game goes back to the first page when Outfitting opens again. Nobody turned that one.
    if kept is None or kept[0] != specs['as3'] or not 0 <= now - seen < _LEFT_SCREEN_SECONDS:
        cache.ship_specs, cache.ship_specs_turned = (specs['as3'], page, None, None), (page, None)
        return ()
    if page != cache.ship_specs_turned[0]:
        cache.ship_specs_turned = (page, item)
    elif item != cache.ship_specs_turned[1]:  # the focus moved, so the arrows go back to what each item has
        cache.ship_specs_turned = (page, None)
    if page != kept[1]:
        lines = _specs_page(graph, specs, node, cache)
        if not lines or lines != kept[3]:
            cache.ship_specs = (*kept[:3], lines)
            return ()
        kept = cache.ship_specs = (kept[0], page, lines, None)
    return kept[2] or () if cache.ship_specs_turned[1] == item else ()
