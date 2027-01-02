"""Walking through the places on the System Map (agreed 2026-12-30).

The map draws a line from each star with everything that goes around it, and below each planet what belongs to that. So "out" and "in" go
along the line, and "down" and "up" through what belongs to a place on it, a moon's own things after the moon and the ground at the end.
This knows nothing about keys or memory.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterator

from .i18n import pick, t

STARS = ('star', 'centre')
GROUND = ('port', 'settlement', 'depot')
GROUPS = ('carriers', 'squadrons')
MOST_NAMED = 3  # our own choice: with more on the ground, the line of a planet only counts them


@dataclass(frozen=True)
class Stop:
    """A place with the one it belongs to."""

    place: Any
    around: Any = None
    on_ground: bool = False


def kind_name(kind: str) -> str:
    return {
        'star': pick('항성', 'star'), 'centre': pick('항성들의 중심', 'centre of the stars'), 'planet': pick('행성', 'planet'), 'moon': pick('위성', 'moon'),
        'belt': pick('소행성대', 'belt'), 'station': pick('정거장', 'station'), 'installation': pick('시설', 'installation'),
        'carrier': pick('플릿 캐리어', 'fleet carrier'), 'squadron': pick('비행대 캐리어', 'squadron carrier'), 'port': pick('행성 항구', 'planetary port'),
        'megaship': pick('메가십', 'megaship'), 'titan': pick('타르고이드 타이탄', 'Thargoid Titan'), 'settlement': pick('정착지', 'settlement'),
        'colony_ship': pick('성계 개척선', 'system colonisation ship'), 'construction': pick('건설 현장', 'construction site'),
        'depot': pick('건설 현장', 'construction site'), 'slot': pick('빈 건설 부지', 'free slot'),
    }.get(kind, pick('알 수 없는 장소', 'unknown place'))


def _below(place: Any) -> Iterator[Stop]:
    for child in place.children:
        yield Stop(child, place)
        yield from _below(child)
    for site in place.ground:
        yield Stop(site, place, True)


def _starry(place: Any) -> bool:
    """A star, or something that stars go around."""
    return place.kind in STARS or place.kind == 'unknown' and any(_starry(p) for p in place.children)


def _lines(place: Any) -> Iterator[list[Stop]]:
    """One line for each star, and one for a common centre that planets go around."""
    along = [Stop(p, place) for p in place.children if not _starry(p)]
    inner = [line for p in place.children if _starry(p) for line in _lines(p)]
    own = [[Stop(place), *along]] if place.kind in ('star', 'unknown') or along or not inner else []
    yield from (own + inner if place.kind == 'star' else inner + own)


def _carriers(group: Any) -> str:
    return (t('비행대 캐리어 {n}대', '{n} squadron carriers', n=group.count) if group.kind == 'squadrons'
            else t('플릿 캐리어 {n}대', '{n} fleet carriers', n=group.count))


def _all_names(names: list[str]) -> str:
    return ', '.join(names) if len(names) < 2 else ', '.join(names[:-1]) + pick(', ', ' and ') + names[-1]


def _inside(place: Any) -> str:
    """The names of the carriers in a group, which the map draws as one."""
    names = [p.name for p in place.inside if p.name]
    left = place.count - len(names)
    return _all_names(names + ([t('외 {n}대', '{n} more', n=left)] if left > 0 else [])) if names else ''


def _on_the_ground(kind: str, n: int, more: bool) -> str:
    ko, en = {'port': ('항구', 'port'), 'depot': ('건설 현장', 'construction site')}.get(kind) or (kind_name(kind),) * 2
    return t('지상 {ko} {n}개{more}', '{n}{more_en} {en} on the ground', ko=ko, n=n, more=' 더' if more else '', more_en=' more' if more else '', en=en if n == 1 else en + 's')


def _belongs(place: Any) -> str:
    """What hangs directly on a planet or moon, in the order of the map."""
    said, slots = [], sum(p.kind == 'slot' for p in place.children)
    for p in place.children:
        kind = kind_name(p.kind)
        if p.kind in GROUPS:
            said.append(_carriers(p))
        elif p.kind == 'slot':
            continue
        elif p.name:
            said.append(f'{kind} {p.name}' if p.kind in ('carrier', 'squadron') else p.name)  # a callsign is only letters and digits
        else:
            said.append(t('{kind} 1개', '{a} {kind}', a='an' if kind[0] in 'aeiou' else 'a', kind=kind))
    if slots:
        said.append(t('빈 건설 부지 {n}개', '{n} free slots', n=slots) if slots > 1 else pick('빈 건설 부지 1개', '1 free slot'))
    known = [p for p in place.ground if p.name] if len(place.ground) <= MOST_NAMED else []
    said += [p.name for p in known]
    for kind in dict.fromkeys((*GROUND, *(p.kind for p in place.ground))):
        n = sum(p.kind == kind for p in place.ground) - sum(p.kind == kind for p in known)
        if n:
            said.append(_on_the_ground(kind, n, any(p.kind == kind for p in known)))
    return _all_names(said)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def describe(stop: Stop) -> str:
    place, kind = stop.place, kind_name(stop.place.kind)
    around = stop.around.name if stop.around is not None else None
    if place.kind in GROUPS:
        return t('{around}의 {what}', '{what} at {around}', what=_carriers(place), around=around) if around else _carriers(place)
    if stop.on_ground:
        if place.name:
            return t('{name}, {around}의 {kind}', '{name}, {kind} on {around}', name=place.name, kind=kind, around=around or '?')
        if place.kind == 'unknown':
            return t('{around}의 {kind}', '{kind} on {around}', kind=_capital(kind), around=around or '?')
        return t('{around}의 {kind}, 이름 알 수 없음', '{kind} on {around}, name not known', kind=_capital(kind), around=around or '?')
    if not place.name:
        return t('{around}의 {kind}', '{kind} at {around}', kind=_capital(kind), around=around) if around else _capital(kind)
    return ', '.join(filter(None, (place.name, kind, _belongs(place) if place.kind not in STARS else '')))


def _in_full(stop: Stop, *more: str) -> str:
    return ', '.join(filter(None, (describe(stop), *more, _inside(stop.place))))


def rows(snapshot: Any) -> tuple[Any, ...]:
    """Every place with a name, for the search of the Navigation tab. The carriers of a group are in it one by one."""
    from native.scaleform.screens.navigation import NavRow

    stops = [Stop(snapshot.top), *_below(snapshot.top)]
    return tuple(NavRow(p.key, p.name, ', '.join(filter(None, (
        kind_name(p.kind), s.around.name if s.around is not None and s.around.kind not in STARS else None)))) for s in stops for p in (s.place, *s.place.inside) if p.name)


class SystemWalk:
    """Where the walk is on the map that was seen last."""

    def __init__(self) -> None:
        self._map: Any = None
        self._lines: list[list[Stop]] = []
        self._line = self._along = self._deep = 0

    def _column(self) -> list[Stop]:
        """The place on the line, and what belongs to it. A star's own things are the line."""
        head = self._lines[self._line][self._along]
        return [head] if _starry(head.place) else [head, *_below(head.place)]

    @property
    def stop(self) -> Stop:
        return self._column()[self._deep]

    @property
    def at(self) -> Any:
        return self.stop.place if self._lines else None

    def _find(self, fits: Any) -> bool:
        for i, line in enumerate(self._lines):
            for j, head in enumerate(line):
                for k, stop in enumerate([head] if _starry(head.place) else [head, *_below(head.place)]):
                    if fits(stop.place):
                        self._line, self._along, self._deep = i, j, k
                        return True
        return False

    def see(self, snapshot: Any) -> None:
        """Take in a reading. The place of the walk stays, also when the map was closed in between and everything has new keys."""
        before = self.at if self._map is not None and self._map.system == snapshot.system else None
        if self._map is not None and snapshot.top == self._map.top:
            self._map = snapshot
            return
        self._map, self._lines = snapshot, list(_lines(snapshot.top))
        self._line = self._along = self._deep = 0
        if before is not None and not self._find(lambda p: p.key == before.key and (p.name == before.name or not (p.name and before.name))) and before.name:
            self._find(lambda p: p.name == before.name and p.kind == before.kind)

    def go_to(self, key: int) -> bool:
        """Go to a place, or to the group that this carrier is in."""
        return self._find(lambda p: p.key == key or any(c.key == key for c in p.inside))

    def place(self, key: int) -> Any:
        return next((s.place for s in (Stop(self._map.top), *_below(self._map.top)) if s.place.key == key), None)

    def unknown(self) -> list[str]:
        """The types of the places that the mod doesn't know, for the log."""
        return sorted({s.place.type for s in (Stop(self._map.top), *_below(self._map.top)) if s.place.type})

    def opened(self) -> str:
        n = sum(s.place.kind != 'centre' for s in (Stop(self._map.top), *_below(self._map.top)))
        count = pick('장소 1곳', '1 place') if n == 1 else t('장소 {n}곳', '{n} places', n=n)
        more = pick(' 이상', ' or more') if self._map.cut else ''
        return ', '.join(filter(None, (pick('궤도 보기', 'Orrery View') if self._map.view == 'orrery' else pick('성계 지도', 'System Map'), self._map.name, count + more)))

    def move(self, way: str) -> str:
        if way in ('next_star', 'previous_star'):
            return self._to_star(1 if way == 'next_star' else -1)
        if way in ('out', 'in'):
            by, at, most, self._deep = 1 if way == 'out' else -1, self._along, len(self._lines[self._line]), 0
            new = self._along = min(max(at + by, 0), most - 1)
        else:
            by, at, most = 1 if way == 'down' else -1, self._deep, len(self._column())
            new = self._deep = min(max(at + by, 0), most - 1)
        end = pick('마지막', 'last') if by > 0 and new == most - 1 else pick('처음', 'first') if by < 0 and new == at else ''
        return _in_full(self.stop, end)

    def _to_star(self, by: int) -> str:
        new = self._line + by
        if len(self._lines) == 1:
            return pick('다른 항성 없음', 'No other star')
        if not 0 <= new < len(self._lines):
            return pick('더 이상 항성 없음', 'No further star')
        return self.first(new)

    def first(self, line: int = 0) -> str:
        self._line, self._along, self._deep = line, 0, 0
        return _in_full(self.stop)

    def where(self) -> str:
        stop = self.stop
        around = stop.around.name if stop.around is not None else None
        text = _in_full(stop)
        return text if not around or around in text else t('{text}, {around}에 속함', '{text}, at {around}', text=text, around=around)

    def name_of(self, number: int, only_station: bool = False) -> str | None:
        """The name of the star, planet, moon or station with this number on the map. What is at a planet has the planet's number too."""
        stops = (Stop(self._map.top), *_below(self._map.top)) if self._map is not None else ()
        return next((s.place.name for s in stops if s.place.number == number and s.place.name and s.place.kind not in (*GROUND, 'installation')
                     and (s.place.kind == 'station' or not only_station)), None)
