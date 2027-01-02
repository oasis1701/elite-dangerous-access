"""Engineers: a row of the list says who it is, and the arrows read the page about the engineer.

Build b1e9c86c, recorded on 2026-12-26 with five locked engineers. ``engineerDetails`` is the page of the row under the focus. It has
the name and the home at the top and then sections, each with a heading and texts, steps with a tick, or the way to unlock the engineer
as a bar. A step without a tick has not happened yet, although its text says 'You gained access'. The page of an engineer that is
unlocked has not been seen.
"""
from __future__ import annotations

from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick, _t
from native.scaleform.blocks import KINDS, page_lines
from native.scaleform.cuts import spoken_part
from native.scaleform.dom import _collect_named_texts, _find_ancestor
from native.scaleform.memory import _read_dynamic_object_strings, _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import _find_class, panel_details, parts_by_name, text_below, texts_below

_ACCESS = {'locked': ('잠김', 'locked'), 'invite': ('초대됨', 'invited'), 'unlock': ('해제됨', 'unlocked')}  # names of the icons
_HEADER_LINES = 4  # name, specialisations, allegiance and home


def _data(graph: Any, obj: dict | None, cache: UISessionCache | None, *names: str) -> dict[str, Any]:
    return _read_dynamic_object_strings(graph, obj, '_data', names, cache, scalars=True) if obj is not None else {}


def _level(data: dict[str, Any]) -> str:
    """The rank with an engineer is a row of boxes."""
    level = data.get('accessLevel')
    return _t('접근 등급 {}', 'access level {}', level) if type(level) is int and level > 0 else ''


def _heading(graph: Any, node: dict, obj: dict, cache: UISessionCache | None) -> str:
    data = _data(graph, obj, cache, 'accessLevel', 'isNew')
    return ', '.join(part for part in (text_below(graph, node), _level(data), _pick('신규', 'new') if data.get('isNew') is True else '') if part)


def _step(graph: Any, node: dict, obj: dict, cache: UISessionCache | None) -> str:
    text = text_below(graph, node)
    return _t('아직 아님: {}', 'Not yet: {}', text) if text and _data(graph, obj, cache, 'ticked').get('ticked') is False else text


def _progress(graph: Any, node: dict, _obj: dict, cache: UISessionCache | None) -> list[str]:
    """'Unlock: Max Distance from Start, Current 12.0/300 Ly, 4%'. The percentage is the bar between the texts."""
    names = ('topLeft', 'bottomLeft', 'topRight', 'bottomRight')
    parts = parts_by_name(graph, node, names, depth=8)
    title, *facts = (text_below(graph, parts[name]) if name in parts else '' for name in names)
    for _bar, bar in _find_class(graph, node, 'ProgressBar', cache, depth=8)[:1] if parts else ():
        done = _read_field_fast(graph, bar, '_progress', 'number', cache)
        if isinstance(done, float) and 0 <= done <= 1:
            facts.append(f'{int(done * 100 + 0.001)}%')
    known = {text_below(graph, part) for part in parts.values()}
    line = ': '.join(part for part in (title, ', '.join(fact for fact in facts if fact)) if part)
    return [line, *(text for text in texts_below(graph, node) if text not in known)]


_KINDS = {**KINDS, 'DetailsHeading': _heading, 'DetailsCheck': _step, 'DetailsProgress': _progress,
          'DetailsText': lambda graph, node, *_more: split_lines(text_below(graph, node))}


def engineers(focus: Focus, reading: Reading) -> None:
    """A row of the list, or the page beside it."""
    graph, cache = focus.graph, focus.cache
    screen = _find_ancestor(focus.ancestors, classes=('Engineers',))
    if screen is None:
        return
    page = parts_by_name(graph, screen[0], ('engineerDetails',), skip=('knownEngineersList',), depth=5).get('engineerDetails')

    def read() -> dict[str, Any]:
        return {'lines': page_lines(graph, page, cache, kinds=_KINDS, strict=False)}

    if focus.short_cls == 'KnownEngineersListItem':
        shown = parts_by_name(graph, focus.node, ('engineerName', 'specialisations'), depth=16)
        name = text_below(graph, shown['engineerName']) if 'engineerName' in shown else ''
        if not name:
            return
        access = _read_dynamic_object_strings(graph, focus.obj, '_data', ('accessIcon',), cache).get('accessIcon') or ''
        raw = '\n'.join(text for _name, text in _collect_named_texts(graph, shown['specialisations'])) if 'specialisations' in shown else ''
        skills = ', '.join(line.strip() for line in raw.replace('\r', '\n').split('\n') if line.strip())
        reading.texts = tuple(part for part in (
            name, _pick(*_ACCESS[access]) if access in _ACCESS else access, _level(_data(graph, focus.obj, cache, 'accessLevel')), skills)
            if part)

        lines = panel_details(cache, ('engineer', name), quick=dict, full=read).get('lines') or ()
        same = bool(lines) and lines[0].casefold() == name.casefold()  # the page can still belong to the row before
        reading.lines = lines if same else (_pick('아직 정보 없음', 'No details shown yet'),)
    elif page is not None and _find_ancestor(focus.ancestors, classes=('EngineerDetails',)):
        lines = panel_details(cache, ('engineer page', focus.node['address']), quick=read, full=read)['lines']
        if lines and 'Button' not in focus.short_cls:
            reading.texts, reading.description = spoken_part(graph, lines, _HEADER_LINES), None
        reading.lines = lines
