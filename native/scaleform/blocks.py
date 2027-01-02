"""Reads any page of the game by the blocks it is built from, one line for each block, in the order they are drawn.

The game puts its pages together from a small set of parts, and the class of a part says what it is. ``ROWS`` are a label with its
values, ``GROUPS`` a name with rows below it, and ``KINDS`` has a function for every row, also for those that say something with a picture. A ``Label`` stands alone, and one
without a name is the caption of the next one. Buttons are left out, because the player reaches them with the focus. Everything else
only arranges other parts. Text anywhere else means a block that is not known yet. Then the page has no lines at all, so that nothing
is said wrongly, and the session log gets its class as ``ui_read_limit``.

``_collect_structured_texts`` in ``dom.py`` is older. It does not look at classes, so it has to guess what belongs together.
To read a new page, add the class around it to ``PAGES`` and the blocks it lacks to the lists. Build b1e9c86c, recorded on 2026-12-26.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Any

from elite_access.native_client import NativeReadError
from native.as3_catalog import BUILD_ID
from native.menu_watch_probe import PacketAnchorChanged
from native.movie_timeline import read_movie_timeline
from native.scaleform._i18n import _pick, _t
from native.scaleform.cuts import note_limit
from native.scaleform.dom import _find_ancestor
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.labels import _split_words
from native.scaleform.memory import _read_fields_fast
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import (
    _batch_from_display, _children, _class_of, _find_class, named_texts, panel_details, texts_below, texts_by_name,
)

PAGES = ('HomePanel', 'StatusPanel', 'CargoPanel', 'CommanderScreen')
LABELS = frozenset({'Label', 'TextArea'})
ROWS = frozenset({'StaticInfo', 'TableRow', 'TableRowLarge', 'TableRowText', 'Heading', 'FactionInfoBlock', 'Statistic', 'StatLine',
                  'MultiStatLine'})
GROUPS = frozenset({'FactionInfo', 'CargoDefaultSubPanel', 'RefineryPanel', 'CargoMaterialsPanel', 'CargoEncodedDataPanel', 'CargoCabinPanel'})
EMPTY = frozenset({'Asset', 'Image', 'HRule', 'Spacer'})  # pictures, lines and gaps
LISTS = frozenset({'VerticleScrollingList'})  # the player reaches their rows with the focus
_HEADS = ('columnHeaders', 'header')  # captions of the columns of such a list
_ROW_LABELS = ('label', 'title', 'labelField')
_MAX_PARTS = 1500  # Home has about 170


_TRENDS = {'up': ('상승', 'rising'), 'positive': ('상승', 'rising'), 'down': ('하락', 'falling'), 'negative': ('하락', 'falling')}

# The arrow beside a stat, compared with the module in the slot now. The sign says better or worse, and 2 that less of it is better.
_HIGHER, _LOWER, _BETTER, _WORSE = ('높음', 'higher'), ('낮음', 'lower'), ('좋아짐', 'better'), ('나빠짐', 'worse')
_CHANGES = {1: (_HIGHER, _BETTER), -1: (_LOWER, _WORSE), 2: (_LOWER, _BETTER), -2: (_HIGHER, _WORSE)}

_FACTION_MARKS = (('chosenFactionIcon', '선택한 세력', 'chosen faction'), ('opponentFactionIcon', '상대 세력', 'opponent faction'))


class _NotKnown(Exception):
    """A page that can't be read whole."""


@dataclass(slots=True)
class _Page:
    kinds: dict[str, Any]
    strict: bool
    labels: bool
    hidden: bool
    parts: int = 0


def frame_label(graph: Any, node: dict) -> str | None:
    """The name of the frame a picture stands on, such as 'Boom' for the icon of a state. All pictures of a kind share their names."""
    address, slot = node['address'], node['owner_slot']
    known = getattr(graph, 'frame_labels', None)
    if known is None:
        known = graph.frame_labels = {}  # the graph lives for one reading, so nothing here gets old
    try:
        definition, _state, frame = struct.unpack('<QII', graph.io.read(address + 0x110, 16, slot, address, 0x120))
        if definition not in known:
            known[definition] = read_movie_timeline(
                graph.io.read, build_id=BUILD_ID, module_base=graph.base, display=address, display_owner_slot=slot)['labels']
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return None
    passed = [row['label'] for row in known[definition] if row['frame_zero_based'] <= frame]
    return passed[-1] if passed else None


def _shown(graph: Any, node: dict | None) -> dict[str, dict]:
    """The visible parts right inside a part, by name."""
    kids = _children(graph, node) if node is not None and node.get('kind') == 'container' else ()
    return {kid.get('name') or '': kid for kid in kids if kid.get('own_visible') is not False}


def _trend(graph: Any, arrow: dict | None) -> list[str]:
    words = _TRENDS.get(frame_label(graph, arrow) or '') if arrow is not None else None
    return [_pick(*words)] if words else []


def row_line(graph: Any, node: dict, *_more: Any) -> str:
    """'Rebuy cost: 377 Cr'. The label can be drawn after its values."""
    label, values = '', []
    for name, text in named_texts(graph, node):
        if name in _ROW_LABELS and not label:
            label = text
        elif name == 'mercCoinsLabel':  # a number behind a line, with a coin beside it
            values.append(_t('{} 머크 코인', '{} Merc Coins', text.lstrip('| ')))
        else:
            values.append(text)
    if not label and len(values) > 1:  # where the texts have no names, the label comes first
        label = values.pop(0)
    parts = _shown(graph, node)
    values += _trend(graph, parts.get('arrow') or _shown(graph, parts.get('bar')).get('arrow'))
    return ': '.join(part for part in (label, ', '.join(values)) if part)


def with_change(line: str, benefit: Any) -> str:
    """'Optimised mass: 585.0 t, higher, better'. A stat without a number, such as 'Available', is only better or worse."""
    words = _CHANGES.get(benefit) if type(benefit) is int else None
    if not line or not words:
        return line
    has_number = any(sign.isdigit() for sign in line)
    return ', '.join((line, *(_pick(*word) for word in (words if has_number else words[1:]))))


def as_toggle(texts: tuple[str, ...]) -> tuple[str, ...]:
    """'Store current module, toggle'. The name of a SwitchButton is the choice that is set and changes with it.

    So 'off' behind 'Store current module' would say the opposite.
    """
    return (*texts, _pick('전환 버튼', 'toggle')) if texts else texts


def changed_lines(lines: Any) -> tuple[str, ...]:
    """The lines to which ``with_change`` added something."""
    endings = tuple(f', {_pick(*word)}' for word in (_BETTER, _WORSE))
    return tuple(line for line in lines if line.endswith(endings))


def _stat_line(graph: Any, node: dict, obj: dict, cache: UISessionCache | None) -> str:
    return with_change(row_line(graph, node), _read_fields_fast(graph, obj, (('_benefit', 'int32'),), cache).get('_benefit'))


def _rank(graph: Any, node: dict, obj: dict, cache: UISessionCache | None) -> str:
    """'Trade rank: Peddler, 97%'. The progress is a bar, and a locked rank has a picture in place of both."""
    drawn = texts_by_name(graph, node)
    parts = _shown(graph, node)
    fields = _read_fields_fast(graph, obj, (('_locked', 'boolean'), ('_progress', 'number')), cache)
    values = [drawn.get('rankLabel')]
    if fields.get('_locked') is True:
        values.append(_pick('잠김', 'locked'))
        if 'odysseyContent' in parts:
            values.append(_pick('오디세이 콘텐츠', 'Odyssey content'))
    elif 'progressBar' in parts and isinstance(progress := fields.get('_progress'), float) and 0 <= progress <= 1:
        values.append(f'{int(progress * 100 + 0.001)}%')  # rounded down like in the journal, but 0.32 is stored as 0.3199999
    return f"{drawn.get('titleLabel', '')}: {', '.join(value for value in values if value)}"


def _state(graph: Any, icon: dict) -> str:
    """'Civil Unrest'. The game has these names on the frames of the icon and nowhere as a text."""
    name = frame_label(graph, icon)
    return _split_words(name.removeprefix('Pseudo_')).replace('_', ' ') if name else _pick('알 수 없음', 'not known')


def _faction_bar(graph: Any, bar: dict | None, cache: UISessionCache | None) -> list[str]:
    """The state that a bar stands on, and where it is heading."""
    if bar is None:
        return []
    states = [_state(graph, icon) for icon, _obj in _find_class(graph, bar, 'FactionStateIcon', cache, depth=1)]
    return states + [word for arrow, _obj in _find_class(graph, bar, 'TrendIcon', cache, depth=1) for word in _trend(graph, arrow)]


def faction_texts(graph: Any, node: dict, cache: UISessionCache | None) -> tuple[str, ...]:
    """The name of a faction and its five columns. The captions have no names, so they are said in our words."""
    drawn, parts = texts_by_name(graph, node), _shown(graph, node)
    states = parts.get('currentStatesIconContainer')
    facts = (
        (_pick('평판', 'Reputation'), [drawn.get('reputation', '')]),
        (_pick('현재 상태', 'Current States'), [
            _state(graph, icon) for icon in (_children(graph, states) if states else ()) if icon.get('own_visible') is not False]),
        (_pick('영향력', 'Influence'), [drawn.get('influenceField', ''), *_trend(graph, parts.get('influenceTrendIcon'))]),
        (_pick('치안', 'Security'), _faction_bar(graph, parts.get('securityBar'), cache)),
        (_pick('경제', 'Economy'), _faction_bar(graph, parts.get('economyBar'), cache)),
    )
    marks = [_pick(ko, en) for name, ko, en in _FACTION_MARKS if name in parts]
    return tuple(text for text in (
        drawn.get('label', ''), *marks, *(f"{label}: {', '.join(values)}" for label, values in facts if values and values[0])) if text)


def _faction(graph: Any, node: dict, _obj: dict, cache: UISessionCache | None) -> str:
    return ', '.join(faction_texts(graph, node, cache))


def system_faction(focus: Focus, reading: Reading) -> None:
    """A row of System Factions. The arrows read its facts one at a time."""
    texts = faction_texts(focus.graph, focus.node, focus.cache)
    if len(texts) > 1:
        reading.texts, reading.lines, reading.description = texts, texts, None


def _footer(graph: Any, node: dict, *_more: Any) -> list[str]:
    """'Cargo capacity: 0/4' and what is written beside it."""
    drawn = texts_by_name(graph, node)
    total = ': '.join(drawn.pop(name) for name in ('totalsLabel', 'totalsText') if name in drawn)
    return [total, *drawn.values()]


def module_row(focus: Focus, reading: Reading) -> None:
    """'Thrusters, 2E, Eng, Health: 100%, Power: 28%, Priority 1', and the use of power of the whole ship for the arrows."""
    graph = focus.graph
    around = _find_ancestor(focus.ancestors, classes=('PowerListRow',))
    row = _shown(graph, focus.node if focus.short_cls == 'PowerListRow' else around[0] if around else None)

    def text(name: str) -> str:
        return ' '.join(texts_below(graph, row.get(name)))

    if not text('label'):
        return
    named = ((_pick('내구도 {}', 'Health: {}'), text('healthField')), (_pick('전력 {}', 'Power: {}'), text('powerField')),
             (_pick('우선순위 {}', 'Priority {}'), text('priority')))
    reading.texts = tuple(part for part in (
        text('label'), text('classRatingIcon'), text('typeField'), *(words.format(value) for words, value in named if value)) if part)
    panel = _find_ancestor(focus.ancestors, classes=('ModuleManagementPanel',))
    drawn = texts_by_name(graph, _shown(graph, panel[0] if panel else None).get('powerUsageIndicator'))
    reading.lines = tuple(f'{drawn[label]}: {drawn[value]}' for label, value in (
        ('usageField', 'usageValueField'), ('outputField', 'outputValueField')) if label in drawn and value in drawn)


KINDS = {**dict.fromkeys(ROWS, row_line), 'StatLine': _stat_line, 'MultiStatLine': _stat_line, 'RankIndicator': _rank, 'SystemFaction': _faction,
         'CargoListFooter': _footer, 'RefineryFooter': _footer}


def _lines(graph: Any, node: dict, cls: str, cache: UISessionCache | None, page: _Page) -> list[str]:
    kids = [kid for kid in _children(graph, node) if page.hidden or kid.get('own_visible') is not False]
    page.parts += len(kids)
    if page.parts > _MAX_PARTS:
        note_limit('page_blocks', node, _MAX_PARTS)
        raise _NotKnown
    boxes = [kid for kid in kids if kid.get('kind') == 'container']
    objects = {box['address']: obj for box, obj in zip(boxes, _batch_from_display(graph, boxes))}
    own: list[str] = []
    lines: list[str] = []
    caption = ''
    for kid in kids:
        if kid.get('kind') == 'text':
            text = _clean_text_token(graph.menu.text(kid))
            if text and cls not in GROUPS:
                note_limit('unknown_block', {'name': cls}, 0)
                if page.strict:
                    raise _NotKnown
                continue
            if kid.get('name'):  # without a name it is the title of the page, which the button of the page has said
                own.append(text or '')
        if kid['address'] not in objects:
            continue
        obj = objects[kid['address']]
        kind = _class_of(graph, obj, cache)
        read = page.kinds.get(kind)
        if read is None and (kind in EMPTY or kind in LISTS or 'Button' in kind or (not kind and kid.get('name') in _HEADS) or (kind in LABELS and not page.labels)):
            continue
        if read is None and kind in LABELS:
            text, name = ' '.join(texts_below(graph, kid)), kid.get('name') or ''
            if text and (not name or name.startswith('instance')):
                lines.append(caption)
                caption = text
            elif text:
                lines.append(f'{caption}: {text}' if caption else text)
                caption = ''
            continue
        lines.append(caption)
        caption = ''
        if read is None:
            lines += _lines(graph, kid, kind or cls, cache, page)
        else:
            said = read(graph, kid, obj, cache)
            lines += [said] if isinstance(said, str) else said
    return [line for line in (*own, *lines, caption) if line]


def page_lines(
    graph: Any, page: dict | None, cache: UISessionCache | None = None, *, kinds: dict[str, Any] = KINDS,
    strict: bool = True, labels: bool = True, hidden: bool = False,
) -> tuple[str, ...]:
    """All blocks below ``page``, or nothing if one of them is not known.

    A screen with blocks of its own gives them as ``kinds``, each with a function that returns a line or several. Without ``strict``
    an unknown text is only noted in the log. ``labels=False`` leaves out texts that stand alone, and ``hidden`` reads closed rows too.
    """
    if page is None:
        return ()
    try:
        return tuple(_lines(graph, page, '', cache, _Page(kinds, strict, labels, hidden)))
    except _NotKnown:
        return ()


def page_around(focus: Focus, reading: Reading) -> None:
    """The page around the focus for Left Alt and the arrows, where no other reader has anything for them."""
    if reading.lines or getattr(focus.graph, 'cut_texts', ()) or getattr(focus.graph, 'cut_lines', ()):
        return
    page = _find_ancestor(focus.ancestors, classes=PAGES)
    if page is None:
        return
    found = panel_details(
        focus.cache, ('page', page[0]['address'], focus.node.get('address'), reading.texts),
        quick=lambda: {'lines': (_pick('아직 정보 없음', 'No details shown yet'),)},
        full=lambda: {'lines': page_lines(focus.graph, page[0], focus.cache)},
    )
    lines = tuple(found['lines'])
    if lines and reading.texts and lines[0].casefold() == reading.texts[0].casefold():
        lines = lines[1:]  # the title of the page, which was just spoken
    reading.lines = lines
