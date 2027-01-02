"""Shipyard: what the screen shows about the ship under the focus, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``shipText`` has the description and ``shipDetails`` the vessel bay,
the seats and the landing pad. ``shipStats`` is a page that the game's own key ('Show details') brings up. It
follows the focused ship while it is hidden too: it held the numbers of the Cobra without having been opened.
An icon in front of a number compares it with the ship the player flies now.
"""
from __future__ import annotations

import re
from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick, _t
from native.scaleform.blocks import as_toggle, page_lines
from native.scaleform.dom import _find_ancestor, _read_ref_or_child_node
from native.scaleform.memory import _read_dynamic_object_strings, _read_fields_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import panel_details, parts_by_name, texts_below

_ARROW_RE = re.compile(r'^\[Arrow(Up|Down)?\w*\]\s*')


def _value(text: str) -> str:
    arrow = _ARROW_RE.match(text)
    if not arrow:
        return text
    text = text[arrow.end():]
    if arrow[1] == 'Up':
        return _t('{}, 현재 함선보다 높음', '{}, more than your ship', text)
    if arrow[1] == 'Down':
        return _t('{}, 현재 함선보다 낮음', '{}, less than your ship', text)
    return text


def _stat(graph: Any, row: dict, *_more: Any) -> str:
    """'Top speed: 282m/s, more than your ship'."""
    texts = texts_below(graph, row)
    return f'{texts[0]}: {_value(" ".join(texts[1:]))}' if len(texts) > 1 else ''


def _slider(graph: Any, row: dict, obj: dict, cache: UISessionCache | None) -> str:
    """'Manoeuvrability: 5 of 10' from a bar."""
    texts = texts_below(graph, row)
    if len(texts) != 1:
        return _stat(graph, row)
    bar, _node = _read_ref_or_child_node(graph, obj, row, 'valueBar', cache, max_depth=2)
    size = _read_fields_fast(graph, bar, (('_current', 'int32'), ('_max', 'int32')), cache) if bar else {}
    if type(size.get('_current')) is not int or type(size.get('_max')) is not int:
        return ''
    return _t('{0}: {2} 중 {1}', '{}: {} of {}', texts[0], size['_current'], size['_max'])


# The headings between the rows are left out.
_KINDS = {'ShipDetail': _stat, 'LandingPadSizeDetail': _stat, 'ShipStat': _stat, 'ShipSliderStat': _slider}


def _ship_facts(graph: Any, area: dict, ship: str, cache: UISessionCache | None) -> dict[str, Any]:
    panels = parts_by_name(graph, area, ('shipText', 'shipStatus', 'shipStats'), depth=2, hidden=True)
    about = parts_by_name(graph, panels['shipText'], ('shipModelName', 'shipDescription'), depth=2) if 'shipText' in panels else {}
    if ' '.join(texts_below(graph, about.get('shipModelName'))).casefold() != ship.casefold():
        return {}  # the panels still belong to the ship before
    details = parts_by_name(graph, area, ('shipDetails',), skip=('shipSelection',), depth=7).get('shipDetails')
    return {'lines': (
        *texts_below(graph, panels.get('shipStatus')),
        *(line for panel in (details, panels.get('shipStats'))
          for line in page_lines(graph, panel, cache, kinds=_KINDS, strict=False, labels=False)),
        *split_lines(' '.join(texts_below(graph, about.get('shipDescription')))),
    )}


def ship_shop(focus: Focus, reading: Reading) -> None:
    """A row says with the price that a ship can't be bought here, and the arrows read all facts about it.

    There is always a line for the arrows, or the game would take the arrow and move the focus.
    """
    reading.lines = _lines(focus, reading)
    if focus.short_cls == 'ShipMenuItem' and reading.texts:
        row = _read_dynamic_object_strings(focus.graph, focus.obj, '_data', ('shipAvailable',), focus.cache, scalars=True)
        if row.get('shipAvailable') is False:
            reading.texts = (*reading.texts, _pick('구매 불가', 'unavailable'))
    elif focus.name in ('toggleButton', 'exitOptionsButton'):
        reading.description = None  # the costs belong to the purchase button, and the arrows still read them here
        if focus.short_cls == 'SwitchButton':
            reading.texts = as_toggle(reading.texts)


def _lines(focus: Focus, reading: Reading) -> tuple[str, ...]:
    nothing = (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    if focus.short_cls != 'ShipMenuItem' or not reading.texts:
        return (reading.description,) if reading.description else nothing
    area = _find_ancestor(focus.ancestors, names=('screenArea',))
    if area is None:
        return nothing
    details = panel_details(focus.cache, ('shipyard', reading.texts), quick=dict,
                            full=lambda: _ship_facts(focus.graph, area[0], reading.texts[0], focus.cache))
    return tuple(details.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
