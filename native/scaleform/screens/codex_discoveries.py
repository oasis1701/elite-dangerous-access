"""Codex, Discoveries: the map of regions, the kinds of discoveries and the window about one of them.

Build b1e9c86c, recorded on 2026-12-26. Each kind has a count for confirmed and one for reported discoveries,
and some have rumoured ones, each beside an icon. The page names the selected region for every focus, also while
the player is on another one. The name of a region on the map fades in after the focus, so it is read hidden.
Space on a region selects it and moves the focus to its counts.
In the window each variety is a row that opens. Its facts are there while it is closed.
"""
from __future__ import annotations

from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick
from native.scaleform.blocks import page_lines, row_line
from native.scaleform.dom import _find_ancestor
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import panel_details, parts_by_name, text_below, texts_below, texts_by_name

_COUNTS = (('confirmedLabel', '확인됨', 'confirmed'), ('rumouredLabel', '소문', 'rumoured'), ('reportedLabel', '보고됨', 'reported'))
_SUMS = (('discoveriesValue', '확인됨', 'Confirmed'), ('rumouredValue', '소문', 'Rumoured'), ('reportedValue', '보고됨', 'Reported'))
_LISTS = ('menu', 'mainContent', 'collectionMenu', 'regionMap', 'datapane', '_skinContainer')
_COUNT_CLASSES = ('GalacticRegionsCategoryButton', 'CollectionButton')


def _count_texts(graph: Any, node: dict) -> tuple[str, ...]:
    """'Astronomical Bodies', '2 confirmed', '87 reported'. No rumours is not worth a number."""
    drawn = texts_by_name(graph, node)
    if 'labelField' not in drawn:
        return ()
    counts = [f'{drawn[field]} {_pick(ko, en)}' for field, ko, en in _COUNTS
              if field in drawn and not (field == 'rumouredLabel' and drawn[field] == '0')]
    return (drawn['labelField'], *counts)


def _page_lines(graph: Any, screen: dict) -> tuple[str, ...]:
    """The region that the page is about, and its sums."""
    parts = parts_by_name(graph, screen, ('regionLabel', 'regionStat', *(field for field, _ko, _en in _SUMS)), skip=_LISTS)
    lines: list[str] = []
    region = text_below(graph, parts.get('regionLabel'))
    if region:
        lines.append(f"{_pick('선택한 지역', 'Selected region')}: {region}")
    if 'regionStat' in parts:
        lines.append(': '.join(texts_below(graph, parts['regionStat'])))
    lines += [f'{_pick(ko, en)}: {value}' for field, ko, en in _SUMS if (value := text_below(graph, parts.get(field)))]
    return tuple(line for line in lines if line)


def _region_texts(graph: Any, node: dict, selected: str) -> tuple[str, ...]:
    label = parts_by_name(graph, node, ('locationField',), depth=4, hidden=True).get('locationField')
    name = _clean_text_token(graph.menu.text(label)) if label is not None else None
    if not name:
        return ()
    marker = parts_by_name(graph, node, ('locationMarker',), depth=3).get('locationMarker')
    out = [name]
    if marker is not None:
        out.append(_pick('현재 위치', 'your location'))
    if name.casefold() == selected.casefold():
        out.append(_pick('선택됨', 'selected'))
    return tuple(out)


# A row of the window has its own facts below it, and a closed row holds them too.
_KINDS = {'InfoValueButton': row_line, 'InfoDropDownItem': lambda *_row: '',
          'TextSectionItemRenderer': lambda graph, part, *_more: split_lines(text_below(graph, part))}


def _facts(graph: Any, node: dict, cache: UISessionCache | None) -> tuple[str, ...]:
    return page_lines(graph, node, cache, kinds=_KINDS, strict=False, labels=False, hidden=True)


def _window(focus: Focus, reading: Reading, popup: dict) -> None:
    """The window about one kind. Its title comes with the number of varieties."""
    graph, cache = focus.graph, focus.cache
    parts = parts_by_name(graph, popup, ('title', 'varietiesValue'), skip=_LISTS)
    title, varieties = text_below(graph, parts.get('title')), text_below(graph, parts.get('varietiesValue'))
    label = ', '.join(part for part in (title, f"{_pick('종류', 'Varieties')}: {varieties}" if varieties else '') if part)
    if focus.short_cls == 'InfoValueButton':
        fact = row_line(graph, focus.node)
        reading.texts = (fact,) if fact else reading.texts
    elif focus.short_cls == 'DropDownButton' and reading.texts:
        is_open = focus.obj is not None and _read_field_fast(graph, focus.obj, '_toggled', 'boolean', cache) is True
        reading.texts = (*reading.texts, _pick('열림', 'open') if is_open else _pick('닫힘', 'closed'))
    row = _find_ancestor(focus.ancestors, classes=('InfoDropDownItem',))
    page = panel_details(cache, ('codex_window', title, reading.texts), quick=dict, full=lambda: {
        'lines': (_facts(graph, row[0], cache) if row is not None else ()) + _facts(graph, popup, cache)})
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
    reading.popup_label, reading.description = label or None, None


def discoveries(focus: Focus, reading: Reading) -> bool:
    """The Discoveries pages: a kind with its counts, a region of the map, or the window about one kind."""
    graph, ancestors, cache = focus.graph, focus.ancestors, focus.cache
    popup = _find_ancestor(ancestors, classes=('CollectionPopup',), names=('collectionPopup',))
    if popup is not None:
        _window(focus, reading, popup[0])
        return True
    screen = _find_ancestor(ancestors, classes=('GalacticRegionsScreen', 'CollectionScreen'))
    if screen is None:
        return False
    region = text_below(graph, parts_by_name(graph, screen[0], ('regionLabel',), skip=_LISTS).get('regionLabel'))
    if focus.short_cls in _COUNT_CLASSES:
        reading.texts = _count_texts(graph, focus.node) or reading.texts
        if focus.short_cls == 'GalacticRegionsCategoryButton' and region:
            reading.section_name, reading.section_label = f'codex_region:{region}', region
    elif _find_ancestor(ancestors, classes=('GalacticRegionsContainer',), names=('regionMap', 'regionContainer')):
        reading.texts = _region_texts(graph, focus.node, region) or reading.texts
        reading.section_name, reading.section_label = 'codex_map', _pick('지역 지도', 'Map of regions')
    page = panel_details(cache, ('codex_discoveries', region, reading.texts), quick=dict,
                         full=lambda: {'lines': _page_lines(graph, screen[0])})
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
    reading.description = None
    return True
