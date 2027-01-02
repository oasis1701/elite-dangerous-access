"""Rows of the External Panel: what the Navigation and Contacts tabs show only as icons and colours, or beside the list."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform._i18n import _pick, _t
from native.scaleform.blocks import row_line
from native.scaleform.cuts import note_limit
from native.scaleform.dom import _find_ancestor, _safe_from_display
from native.scaleform.labels import _short_class_name
from native.scaleform.memory import (
    _MAX_LIST_ROWS, _SCALARS, _STRINGS, _array_object, _read_as3_array, _read_dynamic_object_strings, _read_dynamic_objects,
    _read_plain_ref_ptr,
)
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import panel_details, parts_by_name

# LocationRow._data.type is an icon number. Build b1e9c86c picks it from the location type in the
# function at RVA 0x4700370. Its case order matches the $TDType_* names chosen at RVA 0x2b0a0xx.
# Left out on purpose: 5 and 13 cover several kinds of place, and 21, 23 and 24 are places whose row
# name already says what they are. Star systems are named because only "Ly" set them apart from the
# star of the current system, and a system out of range shows "EXCESS MASS" with no distance.
_LOCATION_TYPES: dict[int, tuple[str, str]] = {
    0: ('성계', 'star system'),
    1: ('항성', 'star'),
    2: ('행성 또는 위성', 'planet or moon'),
    3: ('소행성 벨트', 'asteroid belt'),
    7: ('전초기지', 'outpost'),
    8: ('정착지', 'settlement'),
    9: ('행성 항구', 'planetary port'),
    12: ('엔지니어 기지', 'engineer base'),
    14: ('소행성 기지', 'asteroid base'),
    15: ('메가쉽 스테이션', 'megaship station'),
    18: ('버널 스피어 스테이션', 'Bernal sphere station'),
    19: ('오닐 스테이션', "O'Neill station"),
    20: ('코리올리 스테이션', 'Coriolis station'),
    22: ('관광 비컨', 'tourist beacon'),
    26: ('메가쉽', 'megaship'),
    27: ('시설', 'installation'),
    28: ('착륙 가능한 행성 또는 위성', 'landable planet or moon'),
    29: ('성계', 'star system'),
    32: ('함대 항공모함', 'fleet carrier'),
    44: ('함대 항공모함', 'fleet carrier'),
    46: ('정착지', 'settlement'),
    47: ('정착지', 'settlement'),
    48: ('성계', 'star system'),
    49: ('비행대대 항공모함', 'squadron carrier'),
    50: ('비행대대 항공모함', 'squadron carrier'),
    51: ('도데카헤드론 스테이션', 'dodecahedron station'),
}


# A settlement has up to three pluses after its name for its size, and a shield for its security. The size words are ours, because the
# game has none. On 2026-12-30 securityLevel was compared with the drawn shield, whose pictures are called LowSecurity, MediumSecurity
# and HighSecurity, on about 100 rows of 14 settlements. Every other kind of place had 0 and no shield.
_SETTLEMENT_TYPES = frozenset({8, 46, 47})
_SETTLEMENT_SIZES = {1: ('소형 정착지', 'small settlement'), 2: ('중형 정착지', 'medium settlement'), 3: ('대형 정착지', 'large settlement')}
_SECURITY = {1: ('보안 낮음', 'low security'), 2: ('보안 중간', 'medium security'), 3: ('보안 높음', 'high security')}
_PLUSES = re.compile(r'\s*(\++)$')


# The game has one icon for planets and moons. The row it is nested under tells them apart.
_STAR_TYPES = frozenset({1})
_BODY_TYPES = frozenset({2, 28})
_BODY_NAMES: dict[tuple[int, bool], tuple[str, str]] = {
    (2, False): ('행성', 'planet'),
    (2, True): ('위성', 'moon'),
    (28, False): ('착륙 가능한 행성', 'landable planet'),
    (28, True): ('착륙 가능한 위성', 'landable moon'),
}


def _list_array(graph: DiscoveryPacket, list_obj: dict, count: int | None, cache: UISessionCache | None) -> tuple[int, int, bytes] | None:
    """The array behind the list, also with the rows that are not on screen."""
    array = _read_plain_ref_ptr(
        graph, list_obj['as3'], list_obj['owner_slot'], list_obj['traits'], '_filteredItems', cache,
    )
    if array is None:
        return None
    base = getattr(graph, 'base', 0) or (cache.module_base if cache is not None else 0)
    return _read_as3_array(graph.io, base, *array, count)


def _list_row_reader(graph: DiscoveryPacket, list_obj: dict, count: int, cache: UISessionCache | None):
    """Return a function giving (type, depth) for one of the first ``count`` list rows, or None."""
    io = getattr(graph, 'io', None)
    if io is None or not hasattr(graph, 'ensure_catalog'):
        rows = (list_obj.get('values') or {}).get('_filteredItems')
        return (lambda i: rows[i]) if isinstance(rows, list) and len(rows) >= count else None
    try:
        found = _list_array(graph, list_obj, count, cache)
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        # A read that cannot be made, such as one over the session's size limit, must not silence the row.
        return None
    if found is None:
        return None

    def read_row(i: int) -> dict:
        ref = _array_object(found[0], found[2], i)
        return {} if ref is None else _read_dynamic_object_strings(graph, list_obj, '', ('type', 'depth'), cache, scalars=True, obj_ref=ref)

    return read_row


def _is_moon(
    graph: DiscoveryPacket, ancestors: tuple[tuple[dict, str | None], ...], index: int | None, depth: object,
    cache: UISessionCache | None,
) -> bool | None:
    """True for a body nested under a planet, False under a star, None when the list does not say."""
    if type(index) is not int or type(depth) is not int or not 0 < index < _MAX_LIST_ROWS or depth < 1:
        return None
    list_obj = _location_list(graph, ancestors)
    read_row = _list_row_reader(graph, list_obj, index, cache) if list_obj is not None else None
    return None if read_row is None else _under_a_planet(read_row, index, depth)


def _location_list(graph: DiscoveryPacket, ancestors: tuple[tuple[dict, str | None], ...]) -> dict | None:
    node = next((n for n, cls in reversed(ancestors) if _short_class_name(cls) == 'VLocationList'), None)
    return _safe_from_display(graph, node) if node is not None else None


def _under_a_planet(read_row: Callable[[int], dict], index: int, depth: int) -> bool | None:
    for i in range(index - 1, -1, -1):
        row = read_row(i)
        level = row.get('depth')
        if type(level) is not int:
            return None
        if level < depth:
            # A gap in the levels means a filter has hidden the real parent.
            if level != depth - 1:
                return None
            kind = row.get('type')
            return True if kind in _BODY_TYPES else False if kind in _STAR_TYPES else None
    return None


def _kind_words(kind: object, name: str, moon: Callable[[], bool | None]) -> str | None:
    names = _LOCATION_TYPES.get(kind) if type(kind) is int else None
    if kind in _BODY_TYPES:
        names = _BODY_NAMES.get((kind, moon()), names)
    elif kind in _SETTLEMENT_TYPES and (pluses := _PLUSES.search(name)):
        names = _SETTLEMENT_SIZES.get(len(pluses[1]), names)
    return _pick(*names) if names else None


def _security_words(kind: object, level: object) -> str | None:
    return _pick(*_SECURITY[level]) if kind in _SETTLEMENT_TYPES and type(level) is int and level in _SECURITY else None


def without_size(name: str) -> str:
    """The name of a settlement without the pluses, which the kind says in words."""
    return _PLUSES.sub('', name) or name


@dataclass(frozen=True, slots=True)
class NavRow:
    """One place of the Navigation tab. ``name`` is a code such as $MULTIPLAYER_SCENARIO14_TITLE; for most signals."""

    id: int | None  # stays the same while the row moves through the list. None when the row can't be read
    name: str
    kind: str | None = None
    security: str | None = None
    metres: float | None = None
    mission: bool = False
    locked: bool = False


@dataclass(frozen=True, slots=True)
class NavList:
    """The whole list. In the Details window there are no rows, but the name of the place it is about."""

    rows: tuple[NavRow, ...] = ()
    focused: int | None = None
    title: str | None = None


_LIST_TEXTS, _LIST_FACTS = ('label', 'distance'), ('id', 'type', 'depth', 'securityLevel', 'isMissionObjective', 'isTargetLocation')
_METRES = re.compile(r'\$DISTANCE:#value=(\d+(?:\.\d+)?)')
_MARKUP = re.compile(r'[\x00-\x1f]+')  # the game switches the font inside the names of fleet carriers


def place_name(raw: str) -> str:
    return ' '.join(_MARKUP.sub(' ', raw).split())


def read_navigation_list(focus: Focus, reading: Reading) -> NavList | None:
    """Every row for the search. A row that can't be read keeps its place without a name."""
    graph, cache = focus.graph, focus.cache
    list_obj = _location_list(graph, focus.ancestors)
    found = _list_array(graph, list_obj, None, cache) if list_obj is not None else None
    if found is None:
        return None
    values, count, raw = found
    refs = [_array_object(values, raw, i) for i in range(count)]
    if None in refs:
        return None
    base = getattr(graph, 'base', 0) or cache.module_base
    items = _read_dynamic_objects(graph.io, base, refs, (*_LIST_TEXTS, *_LIST_FACTS), _SCALARS | _STRINGS)
    rows = []
    for i, item in enumerate(items):
        number, name, depth = item.get('id'), item.get('label'), item.get('depth')
        if type(number) is not int or not name:
            rows.append(NavRow(None, ''))
            continue
        far = _METRES.match(str(item.get('distance') or ''))
        moon = lambda i=i, depth=depth: _under_a_planet(items.__getitem__, i, depth) if type(depth) is int and depth >= 1 else None
        name, kind = place_name(name), item.get('type')
        rows.append(NavRow(number, name, _kind_words(kind, name, moon), _security_words(kind, item.get('securityLevel')),
                           float(far[1]) if far else None, item.get('isMissionObjective') is True, item.get('isTargetLocation') is True))
    return NavList(tuple(rows), reading.focused_index)


def navigation_row(focus: Focus, reading: Reading) -> None:
    """Return the row texts with type and mission cues, and True when it is the locked destination."""
    graph, obj, cache, ancestors = focus.graph, focus.obj, focus.cache, focus.ancestors
    if getattr(cache, 'nav_list_wanted', False):
        cache.nav_list = read_navigation_list(focus, reading)
    data = _read_dynamic_object_strings(
        graph, obj, '_data', ('isTargetLocation', 'isMissionObjective', 'type', 'depth', 'securityLevel'),
        cache, scalars=True,
    )
    if reading.texts:
        kind, name = data.get('type'), reading.texts[0]
        label = _kind_words(kind, name, lambda: _is_moon(graph, ancestors, reading.focused_index, data.get('depth'), cache))
        name = without_size(name) if kind in _SETTLEMENT_TYPES else name
        label = label if label and label.casefold() not in name.casefold() else None
        reading.texts = (name, *filter(None, (label, _security_words(kind, data.get('securityLevel')))), *reading.texts[1:])
        if data.get('isMissionObjective') is True:
            reading.texts = (*reading.texts, _pick('임무 목표', 'mission objective'))
    # LocationRow never sets _toggled, so the locked destination has to come from the row data.
    reading.toggled = True if data.get('isTargetLocation') is True else None


# The Contacts tab. Build b1e9c86c, recorded on 2026-12-26. The details beside the list follow the ship under the focus a moment later.
# Until then its own data has most of them. Hostile, wanted and targeted contacts have not been recorded.
_RELATIONS = {0: ('우호적', 'friendly'), 1: None, 3: None}  # 1 is neutral, 3 are things such as wakes
_COMBAT_RANKS = (('무해함', 'Harmless'), ('대체로 무해함', 'Mostly Harmless'), ('초보자', 'Novice'), ('유능함', 'Competent'), ('전문가', 'Expert'),
                 ('달인', 'Master'), ('위험함', 'Dangerous'), ('치명적', 'Deadly'), ('엘리트', 'Elite'))
_BESIDE = ('target', 'shipType', 'shipName', 'shipID', 'faction', 'rank', 'status', 'hull', 'shields', 'squadronName', 'notorietyField')


def _contact_facts(focus: Focus) -> tuple[tuple[str, ...], tuple[str, ...], int | None]:
    """What follows the name on the row, all facts as lines, and the game's number of the ship or thing."""
    graph, obj, cache = focus.graph, focus.obj, focus.cache
    flags = _read_dynamic_object_strings(graph, obj, '_data', ('relationship', 'targetLock', 'targetType'), cache, scalars=True)
    names = _read_dynamic_object_strings(graph, obj, '_data', ('shipName', 'shipID', 'faction'), cache)
    found = _read_dynamic_object_strings(graph, obj, '_data', ('listData',), cache, objects=True).get('listData')
    more: dict = {}
    if isinstance(found, dict):  # a stand-in for the game
        more = found
    elif found:
        for how in ({'scalars': True}, {}, {'raw_text': True}):
            wanted = ('rank',) if 'raw_text' in how else ('bounty', 'faction')
            more.update(_read_dynamic_object_strings(graph, obj, '_data', wanted, cache, obj_ref=found, **how))
    relation, bounty = flags.get('relationship'), more.get('bounty')
    if relation is not None and relation not in _RELATIONS:
        note_limit('contact_relation', {'name': str(relation)}, 0)
    number = _read_dynamic_object_strings(graph, obj, '_data', ('id',), cache, objects=True).get('id')
    if number and not isinstance(number, dict):
        number = _read_dynamic_object_strings(graph, obj, '_data', ('high', 'low'), cache, scalars=True, obj_ref=number)
    halves = [(number or {}).get(half) for half in ('high', 'low')]
    number = None if None in halves else (halves[0] & 0xFFFFFFFF) << 32 | halves[1] & 0xFFFFFFFF
    is_human = number is not None and number in getattr(cache, 'human_ships', ())
    has_bounty = type(bounty) in (int, float) and bounty > 0
    after = (
        _pick('플레이어', 'player') if is_human else '',
        _pick('타겟', 'targeted') if flags.get('targetLock') is True else '',
        _pick(*_RELATIONS[relation]) if _RELATIONS.get(relation) else '',
        _t('현상금 {} 크레딧', 'bounty {} credits', f'{int(bounty):,}') if has_bounty else '')
    rank = str(more.get('rank') or '')
    place = int(rank[len('$Rank_Type1_'):-1]) if rank.startswith('$Rank_Type1_') and rank[len('$Rank_Type1_'):-1].isdigit() else -1
    facts = (
        (_pick('함선 이름', 'Ship name'), names.get('shipName')), ('ID', (names.get('shipID') or '').lstrip('&')),
        (_pick('세력', 'Faction'), more.get('faction') or names.get('faction')),
        (_pick('등급', 'Rank'), _pick(*_COMBAT_RANKS[place]) if 0 <= place < len(_COMBAT_RANKS) else ''),
        (_pick('현상금', 'Bounty'), '' if bounty is None else f'{int(bounty):,} Cr' if has_bounty else _pick('기록 없음', 'No record')))
    return tuple(text for text in after if text), tuple(f'{label}: {value}' for label, value in facts if value), number


def _details_beside(focus: Focus) -> dict[str, str]:
    """The details that the game shows beside the list, each by the name of its part."""
    panel = _find_ancestor(focus.ancestors, classes=('TargetListPanel',))
    details = parts_by_name(focus.graph, panel[0], ('detailsContainer',), skip=('_list',), depth=4).get('detailsContainer') if panel else None
    parts = parts_by_name(focus.graph, details, _BESIDE, depth=2) if details is not None else {}
    drawn = {name: row_line(focus.graph, part) for name, part in parts.items()}
    named = {'shipName': _pick('함선 이름', 'Ship name'), 'shipID': 'ID'}
    return {name: f'{named[name]}: {drawn[name]}' if name in named else drawn[name].replace(' | ', ': ') for name in _BESIDE if drawn.get(name)}


def contact(focus: Focus, reading: Reading) -> None:
    """A row of the Contacts tab, or a button beside it once Space has opened the contact."""
    # The row is spoken before the details are read.
    beside = dict(panel_details(focus.cache, ('contact', focus.node.get('address'), reading.texts), quick=dict, full=lambda: _details_beside(focus)))
    if focus.short_cls == 'TargetListRow':
        after, facts, number = _contact_facts(focus)
        if number is not None:  # the game sorts the list again and again, so the ship itself counts and not its place
            reading.slot_id, reading.focused_index = number, None
        reading.lines = facts
        if beside.get('shipID') in facts:
            beside.pop('shipType', None)  # the row says it
            reading.lines = tuple(beside.values())
        reading.texts = (*reading.texts, *after)
    else:
        reading.focused_index = None  # a button is no list
        reading.lines = tuple(beside.values())
    reading.lines = reading.lines or (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
