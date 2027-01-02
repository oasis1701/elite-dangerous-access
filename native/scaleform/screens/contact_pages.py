"""Station contacts: the administrative contact, combat bonds, Search and Rescue, Universal Cartographics and Advanced
Maintenance.

Build b1e9c86c, recorded on 2026-12-26. Both pages have icons without a text on the left and the page of the opened icon beside them.
The icon's name is the name of its frame. The administrative contact shows a name beside an icon only while it is not the opened one.
The greeting in the header is the only place that mentions a fine before its page is open. Combat Bond Contact is built the same way.

Universal Cartographics has a list of systems, and a page for each with its bodies. Data can only be sold 20 light years away from its
system. The list marks the others with a drawing (``_tooClose``), and the page says it in a sentence (``warning``).

Advanced Maintenance has eight icons. Its page for damaged or used up modules has not been recorded, so the buttons there keep what
``station_contact`` says about them. In the window for limpets, recorded on 2026-12-27, the focus stays on Confirm while left and right
change the amount, so Confirm says the amount and the price.
"""
from __future__ import annotations

from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick, _t
from native.scaleform.blocks import KINDS, page_lines, row_line
from native.scaleform.cuts import spoken_part
from native.scaleform.dom import _find_ancestor
from native.scaleform.labels import _short_class_name, _split_words
from native.scaleform.memory import _read_boxed_string_fast, _read_field_fast
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import _find_class, panel_details, parts_by_name, text_below, texts_by_name

_MAINTENANCE = 'AdvancedMaintenanceLayout'
_LAYOUTS = ('AuthorityLayout', 'SearchAndRescuePanel', 'CartographicsHomeLayout', 'CartographicsSystemLayout',
            _MAINTENANCE)
_TABS = ('CategoryTabButton', 'TogglableDisabledCategoryTab')
# Frames that are called something else than the text beside the icon. The others only need spaces.
_NAMES = {'fines': ('1단계 범죄 기록', 'Tier 1 criminal records'), 'contact_combat': ('2단계 범죄 기록', 'Tier 2 criminal records'),
          'surrender': ('자수', 'Hand yourself in'), 'ship': ('함선 수리', 'Ship Repairs'), 'internal': ('내부 수리', 'Internal Repairs'),
          'external': ('외부 수리', 'External Repairs'), 'restock': ('모듈 보급', 'Restock Modules'), 'vehicle': ('차량 보급', 'Restock Vehicles'),
          'fighter': ('함재기 보급', 'Restock Vessel'), 'limpet': ('림펫 보급', 'Restock Limpets')}
_SPOKEN_ROWS = 3


def _sentences(graph: Any, node: dict, *_more: Any) -> tuple[str, ...]:
    # Those without a name are heads of columns, and the other two repeat the repair under the focus.
    return split_lines(text_below(graph, node)) if node.get('name') not in (None, '', 'repairLabel', 'costLabel') else ()


def _percent(graph: Any, node: dict, *_more: Any) -> str:
    """'Hull: 100%'. A copy of the number with leading zeros stands behind it."""
    drawn = texts_by_name(graph, node)
    return ': '.join(drawn[name] for name in ('label', 'valueLabel') if name in drawn)


def _fuel(graph: Any, node: dict, *_more: Any) -> list[str]:
    drawn = texts_by_name(graph, node)
    return [f'{drawn[name + "Label"]}: {drawn[name]}' for name in ('canisterCapacity', 'jumpValues') if name in drawn and name + 'Label' in drawn]


_KINDS = {**KINDS, 'ShipRepair': _percent, 'ShipRepairRight': _percent, 'LabelProgressBar': _percent, 'FuelManagementStats': _fuel,
          'HangarItem': row_line, 'JurisdictionButton': row_line, 'HeadingItem': row_line, 'BodyDataItem': row_line, 'WarningItem': row_line, 'Label': _sentences, 'TextArea': _sentences}


def _tab_name(focus: Focus, layout: dict) -> tuple[str, ...]:
    """The text beside the icon, sometimes with an explanation, or the name of the icon while there is none."""
    beside = parts_by_name(focus.graph, layout, ('tabToolTip',), skip=('categories', 'content'), depth=5).get('tabToolTip')
    if beside is not None:
        parts = parts_by_name(focus.graph, beside, ('titleContainer', 'subtitleContainer'), depth=4)
        title, more = (text_below(focus.graph, parts.get(name)) for name in ('titleContainer', 'subtitleContainer'))
        if title:
            return (title, more) if more and more.rstrip('.').casefold() != title.casefold() else (title,)
    frame = _read_boxed_string_fast(focus.graph, focus.obj, '_iconFrame', focus.cache) or ''
    if frame in _NAMES:
        return (_pick(*_NAMES[frame]),)
    return (_split_words(frame[:1].upper() + frame[1:]).replace('_', ' '),) if frame else ()


def _open_page(focus: Focus, layout: dict) -> tuple[str, ...]:
    """What the opened page is about in a few words: who wants how much, what the repair costs, or that there is nothing."""
    graph = focus.graph
    rows = [row_line(graph, row) for row, _obj in _find_class(graph, layout, 'JurisdictionButton', focus.cache, depth=16)]
    if rows:
        return spoken_part(graph, rows, _SPOKEN_ROWS)
    facts = ('emptyHeader', 'progressBar', 'repairAllBtn', 'allBtn')
    parts = parts_by_name(graph, layout, facts, skip=('categories', 'repairButtons', 'schematic'))
    part = next((parts[name] for name in facts if name in parts), None)
    text = (_percent if part is parts.get('progressBar') else row_line)(graph, part) if part is not None else ''
    return (text,) if text else ()


def _limpet_order(graph: Any, window: dict) -> tuple[str, ...]:
    """'8 of 18' and '808 Cr' in the window for limpets. Empty while a part is missing."""
    names = ('currentValueFieldContainer', 'maxvalueFieldContainer', 'labelFieldContainer')
    parts = parts_by_name(graph, window, names)
    amount, most, price = (text_below(graph, parts.get(name)) for name in names)
    most = most.lstrip('/ ')
    if not amount.isdigit() or not most.isdigit():
        return ()
    return (_t('{1} 중 {0}', '{} of {}', amount, most), *((price,) if price else ()))


def contact_page(focus: Focus, reading: Reading) -> None:
    """An icon, Back or a button of the page. The arrows read the greeting, the page and the balance. Runs after station_contact."""
    graph, cache = focus.graph, focus.cache
    layout = _find_ancestor(focus.ancestors, classes=_LAYOUTS)
    if layout is None:
        return
    around = _find_ancestor(focus.ancestors, classes=('BasicPanel',))
    header = parts_by_name(graph, around[0], ('header',), skip=('content',), depth=3).get('header') if around else None
    drawn = texts_by_name(graph, header)
    greeting = drawn.get('quoteField', '')
    balance = ': '.join(drawn[field] for field in ('balanceTitleField', 'balanceField') if field in drawn)
    # The icons, Back and the page count as one part of the screen, so the greeting is said once.
    reading.section_name, news = 'station_contact', greeting
    if _short_class_name(layout[1]) == 'CartographicsSystemLayout':  # the page of a system opens from the list, after the greeting
        reading.section_name = 'cartographics_system'
        news = text_below(graph, parts_by_name(graph, layout[0], ('warning',), skip=('hBox',), depth=5).get('warning'))
    reading.section_label = '. '.join(part for part in (reading.section_label, news.rstrip('.')) if part) or None
    selectable = _read_field_fast(graph, focus.obj, '_selectable', 'boolean', cache) if focus.obj is not None else None
    if focus.name == '_back':
        reading.texts = (_pick('뒤로', 'Back'),)
    elif focus.short_cls in _TABS:
        is_open = _read_field_fast(graph, focus.obj, '_toggled', 'boolean', cache) is True
        reading.texts = _tab_name(focus, layout[0])
        if is_open and selectable is not False:
            reading.texts = (*reading.texts, *_open_page(focus, layout[0]))
    elif focus.short_cls == 'SystemButton' and _read_field_fast(graph, focus.obj, '_tooClose', 'boolean', cache) is True:
        reading.texts = (*reading.texts, _pick('판매하기엔 너무 가까움', 'too close to sell'))
    elif focus.short_cls == 'SubLabelButton' and selectable is False:
        drawn = texts_by_name(graph, focus.node)
        reading.texts = tuple(drawn[field] for field in ('labelField', 'valueField') if field in drawn) or reading.texts
    elif focus.short_cls == 'DataStoreButton' and focus.name != 'cancelButton':
        window = _find_ancestor(focus.ancestors, classes=('ConfirmationDataDisplay',))
        if window is not None:
            reading.texts = (*reading.texts, *_limpet_order(graph, window[0]))
    kind = _short_class_name(layout[1])
    if selectable is False and kind != _MAINTENANCE:  # there the button says 'Complete' itself
        reading.enabled = False
    if kind != _MAINTENANCE or focus.name == '_back' or focus.short_cls in _TABS or _find_ancestor(
            focus.ancestors, classes=('ShipRepairPanel', 'RefuelPanel')):
        reading.description = None

    def read() -> dict[str, Any]:
        page = page_lines(graph, layout[0], cache, kinds=_KINDS, strict=False)
        return {'lines': (*split_lines(greeting), *page, *((balance,) if balance else ()))}

    reading.lines = panel_details(cache, ('contact', focus.node.get('address'), reading.texts), quick=read, full=read)['lines']
