"""The list of what is around the ship: categories, range, moving through it, and how an object is spoken.

It knows nothing about the game. runtime/object_tracking.py feeds it and handles the keys.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from .i18n import pick, t
from .star_avoidance import format_radar_distance

# These numbers are our own choices.
RANGES_M: tuple[float | None, ...] = (1_000.0, 3_000.0, 10_000.0, None)  # None is everything
LIGHT_SECOND_M = 299_792_458.0
LIGHT_YEAR_M = 9.4607304725808e15
FAR_RANGES_M: tuple[float | None, ...] = (10 * LIGHT_SECOND_M, 100 * LIGHT_SECOND_M, 1_000 * LIGHT_SECOND_M, None)  # in supercruise
SORT_AGAIN_S = 5.0  # without a key for this long, the nearest comes first again, as the owner chose
SIDE = 0.26  # an object counts as right, above or behind from about 15 degrees on
ROCK_SIZES_M = (100.0, 250.0)  # from the middle to the surface


def range_name(most: float) -> str:
    if most >= LIGHT_SECOND_M:
        return t('{n:,.0f}광초', '{n:,.0f} light seconds', n=most / LIGHT_SECOND_M)
    return pick(f'{most / 1000:g}km', f'{most / 1000:g} km')


def distance_text(distance_m: float) -> str:
    """A distance in the units that the game uses for it: megameters below a tenth of a light second, light seconds above, and light years to other stars."""
    if distance_m >= 0.1 * LIGHT_YEAR_M:
        years = distance_m / LIGHT_YEAR_M
        return t('{n}광년', '{n} light years', n=f'{years:.{2 if years < 10 else 1}f}')
    if distance_m < 1_000_000:
        return format_radar_distance(distance_m)
    seconds = distance_m / LIGHT_SECOND_M
    if seconds < 0.1:
        return t('{n:.1f}메가미터', '{n:.1f} megameters', n=distance_m / 1_000_000)
    places = 2 if seconds < 1 else 1 if seconds < 10 else 0
    return t('{n}광초', '{n} light seconds', n=f'{seconds:,.{places}f}')


def is_hostile(o: Any) -> bool:
    return o.kind == 'ship' and o.affiliation == 'hostile_red'


BODIES = ('star', 'planet', 'moon')
PARTS = ('terminal', 'structure', 'building')  # of a settlement
INDOORS = ('gate', 'lift')  # what somebody on foot walks to


@dataclass(frozen=True)
class Category:
    name: str
    title: Callable[[], str]
    holds: Callable[[Any], bool]


CATEGORIES: tuple[Category, ...] = (
    Category('all', lambda: pick('전체', 'Everything'), lambda o: True),
    Category('hostile', lambda: pick('적대 함선', 'Hostile ships'), is_hostile),
    Category('combat', lambda: pick('교전 중인 함선', 'Ships in combat'), lambda o: o.fighting),
    Category('ships', lambda: pick('기타 함선', 'Other ships'), lambda o: o.kind == 'ship' and not is_hostile(o)),
    Category('stations', lambda: pick('정거장', 'Stations'), lambda o: o.kind == 'station'),
    Category('settlement', lambda: pick('정착지', 'Settlement'), lambda o: o.kind in PARTS),
    Category('indoors', lambda: pick('문과 승강기', 'Gates and lifts'), lambda o: o.kind in INDOORS),
    Category('bodies', lambda: pick('항성과 행성', 'Stars and planets'), lambda o: o.kind in BODIES),
    Category('cargo', lambda: pick('화물', 'Cargo'), lambda o: o.kind in ('cargo', 'material')),
    Category('chunks', lambda: pick('채굴 조각', 'Mining Fragments'), lambda o: o.kind == 'chunk'),
    Category('rocks', lambda: pick('소행성', 'Rocks'), lambda o: o.kind == 'rock'),
    Category('limpets', lambda: pick('림펫', 'Limpets'), lambda o: o.kind == 'limpet'),
    Category('wakes', lambda: pick('웨이크', 'Wakes'), lambda o: o.kind == 'wake'),
    Category('other', lambda: pick('기타 물체', 'Other objects'), lambda o: o.kind == 'unknown'),
)


def limpet_name(kind: str | None) -> str:
    return {
        'hatch_breaker': pick('해치 브레이커 림펫', 'Hatch Breaker Limpet'), 'fuel_transfer': pick('연료 전송 림펫', 'Fuel Transfer Limpet'),
        'collector': pick('수집 림펫', 'Collector Limpet'), 'prospector': pick('탐사 림펫', 'Prospector Limpet'),
        'repair': pick('수리 림펫', 'Repair Limpet'), 'research': pick('연구 림펫', 'Research Limpet'),
        'decontamination': pick('오염 제거 림펫', 'Decontamination Limpet'), 'recon': pick('정찰 림펫', 'Recon Limpet'),
    }.get(kind or '') or pick('림펫', 'Limpet')


def part_name(kind: str, model: str | None) -> str:
    """What a part of a settlement is called when the game has no name for it."""
    return {
        'generator': pick('발전기', 'Generator'), 'shield': pick('발전기 보호막', 'Generator shield'), 'hatch': pick('해치', 'Hatch'),
        'canister': pick('캐니스터', 'Canister'), 'silos': pick('저장고', 'Silos'), 'crates': pick('상자', 'Crates'),
        'turret': pick('포탑', 'Turret'),
    }.get(model or '') or {'terminal': pick('단말기', 'Terminal'), 'building': pick('건물', 'Building')}.get(kind) or pick('구조물', 'Structure')


def label(o: Any) -> str:
    """What an object is called, such as "Hostile Eagle" or "Large rock"."""
    if o.own:
        return pick('내 함선', 'Your ship')
    if o.kind == 'ship':
        if o.affiliation == 'unresolved':  # the scanner has noticed it but does not know the type yet, and neither does a sighted pilot
            return pick('미식별 함선', 'Unidentified ship')
        name = o.model or pick('함선', 'Ship')
        if o.police:
            name = t('경찰 {name}', 'Police {name}', name=name if o.model else pick('함선', 'ship'))
        return t('적대 {name}', 'Hostile {name}', name=name if o.model else pick('함선', 'ship')) if is_hostile(o) else name
    if o.kind == 'rock':
        small, medium = ROCK_SIZES_M
        name = (pick('소행성', 'Rock') if o.size_m is None else pick('작은 소행성', 'Small rock') if o.size_m < small
                else pick('중간 소행성', 'Medium rock') if o.size_m < medium else pick('큰 소행성', 'Large rock'))
        return t('고갈된 {name}', 'Depleted {name}', name=pick(name, name.lower())) if o.depleted else name
    if o.kind == 'chunk':
        name = pick('채굴 조각', 'Mining Fragment')
        return f'{name}, {o.model}' if o.model else name
    if o.kind == 'cargo':
        name = pick('캐니스터', 'Canister')
        return name if not o.name else o.name if o.own_name else f'{name} ({o.name})'
    if o.kind == 'material':
        name = pick('재료', 'Material')
        return f'{name} ({o.name})' if o.name else name
    if o.kind == 'wake' and o.model in ('high', 'low') and o.name:
        return t('하이 웨이크: {name}', 'High Wake: {name}', name=o.name) if o.model == 'high' else t('로우 웨이크: {name}', 'Low Wake: {name}', name=o.name)
    if o.kind == 'wake' and o.model in ('high', 'low'):
        return pick('고에너지 FSD 웨이크', 'High Energy FSD Wake') if o.model == 'high' else pick('저에너지 FSD 웨이크', 'Low Energy FSD Wake')
    if o.kind == 'limpet':
        return limpet_name(o.model)
    if o.kind in BODIES:
        kind = {'star': pick('항성', 'star'), 'planet': pick('행성', 'planet')}.get(o.kind) or pick('위성', 'moon')
        return f'{o.name}, {kind}' if o.name else kind[:1].upper() + kind[1:]
    if o.name:
        return o.name
    if o.kind in PARTS:
        return part_name(o.kind, o.model)
    return {
        'station': pick('정거장', 'Station'), 'wake': pick('웨이크', 'Wake'),
        'gate': pick('격납고 문', 'Hangar gate'), 'lift': pick('승강기', 'Lift'),
    }.get(o.kind) or pick('미확인 물체', 'Unknown object')


def scanned_pilot(event: dict[str, Any]) -> str | None:
    """The pilot's name from a "ShipTargeted" event. The game shows it from the third stage of a scan on."""
    name, stage = event.get('PilotName'), event.get('ScanStage')
    if event.get('TargetLocked') is not True or type(stage) is not int or stage < 3 or not isinstance(name, str):
        return None
    name = name.partition('#name=')[2].removesuffix(';') if name.startswith('$') else name
    return name.strip() or None


def direction(unit_ruf: Sequence[float] | None) -> str | None:
    """Roughly where an object is, such as "ahead, right and above". The beacon and Left Alt+G are for the exact way."""
    if unit_ruf is None:
        return None
    right, up, forward = unit_ruf
    side = pick('오른쪽', 'right') if right > SIDE else pick('왼쪽', 'left') if right < -SIDE else None
    height = pick('위', 'above') if up > SIDE else pick('아래', 'below') if up < -SIDE else None
    along = pick('앞', 'ahead') if forward > SIDE else pick('뒤', 'behind') if forward < -SIDE else None
    beside = pick(' ', ' and ').join(p for p in (side, height) if p)
    return ', '.join(p for p in (along, beside) if p) or None


def fight_words(o: Any) -> str | None:
    """Whom a ship fights, in a few words. An attack on the pilot comes first."""
    if o.attacks is not None and o.attacks.own:
        return pick('나를 공격 중', 'attacking you')
    if o.hit_by is not None:
        if o.hit_by.own:
            return pick('내가 명중시킴', 'hit by you')
        return pick('경찰에게 피격', 'hit by police') if o.hit_by.police else t('{name}에게 피격', 'hit by {name}', name=label(o.hit_by))
    if o.attacks is not None:
        return t('{name} 공격 중', 'attacking {name}', name=label(o.attacks))
    return pick('피격 중', 'under fire') if o.fighting else None


def describe(o: Any, *, tracked: bool = False, fight: bool = False) -> str:
    seen = o.affiliation != 'unresolved' and not o.own
    parts = [label(o), pick('플레이어', 'player') if seen and o.human else None, o.pilot if seen else None, fight_words(o) if fight else None, distance_text(o.distance_m), direction(o.unit_ruf)]
    if o.is_target:
        parts.append(pick('표적', 'your target'))
    if tracked:
        parts.append(pick('추적 중', 'tracked'))
    return ', '.join(p for p in parts if p)


class ObjectList:
    """Where the pilot is in the list. The order stays fixed while they step through it."""

    def __init__(self) -> None:
        self.category, self.ranges = 0, RANGES_M
        self.own_first = False  # on foot the way back to the ship comes before everything else
        self._last_range = {steps: len(steps) - 1 for steps in (RANGES_M, FAR_RANGES_M)}
        self.chosen: tuple | None = None
        self._order: list[tuple] = []
        self._last_key = -1e9

    @property
    def range(self) -> int:
        return self._last_range[self.ranges]

    def in_supercruise(self, there: bool) -> None:
        """Normal space and supercruise have their own steps, and each keeps the last one."""
        ranges = FAR_RANGES_M if there else RANGES_M
        if ranges is not self.ranges:
            self.ranges, self.chosen, self._order = ranges, None, []

    def _in_range(self, objects: Sequence[Any]) -> list[Any]:
        most = self.ranges[self.range]
        return [o for o in objects if most is None or o.distance_m <= most]

    def _shown(self, objects: Sequence[Any]) -> list[Any]:
        holds = CATEGORIES[self.category].holds
        return [o for o in self._in_range(objects) if holds(o)]

    def _sort(self, objects: Sequence[Any]) -> list[Any]:
        fights = self._in_combat()
        shown = sorted(self._shown(objects), key=lambda o: (
            not (self.own_first and o.own), fights and not (o.hit_by is not None and o.hit_by.police), o.distance_m))
        self._order = [o.key for o in shown]
        return shown

    def _describe(self, found: Any, tracked: tuple | None) -> str:
        return describe(found, tracked=found.key == tracked, fight=self._in_combat())

    def _in_combat(self) -> bool:
        return CATEGORIES[self.category].name == 'combat'

    def current(self, objects: Sequence[Any]) -> Any | None:
        return next((o for o in objects if o.key == self.chosen), None)

    def step(self, objects: Sequence[Any], by: int, now: float, tracked: tuple | None = None) -> str:
        """Move to the next or the previous object and say it."""
        fresh = now - self._last_key >= SORT_AGAIN_S or not self._order
        self._last_key = now
        there = {o.key: o for o in self._shown(objects)}
        if fresh:
            self._sort(objects)
        place = self._order.index(self.chosen) if self.chosen in self._order else None
        # What has gone since the list was sorted is passed over, also when it is where the pilot was.
        after = range(len(self._order)) if place is None else (range(place + 1, len(self._order)) if by > 0 else range(place - 1, -1, -1))
        goal = next((i for i in after if self._order[i] in there), None)
        if goal is None and self.chosen not in there:
            self._sort(objects)
            goal = 0 if self._order else None
        if goal is not None:
            self.chosen = self._order[goal]
        found = there.get(self.chosen)
        if found is None:
            return self._nothing(objects)
        left = [k for k in self._order if k in there]
        return t('{what}, {total}개 중 {at}번째', '{what}, {at} of {total}', what=self._describe(found, tracked),
                 at=left.index(found.key) + 1, total=len(left))

    def change_category(self, objects: Sequence[Any], by: int, now: float, tracked: tuple | None = None) -> str:
        """Go to the next category that is not empty. "Everything" is always there."""
        self._last_key = now
        near = self._in_range(objects)
        for i in range(1, len(CATEGORIES) + 1):
            self.category = (self.category + by) % len(CATEGORIES)
            if self.category == 0 or any(CATEGORIES[self.category].holds(o) for o in near):
                break
        return self._from_the_top(objects, CATEGORIES[self.category].title(), tracked)

    def change_range(self, objects: Sequence[Any], by: int, now: float, tracked: tuple | None = None) -> str:
        self._last_key = now
        self._last_range[self.ranges] = max(0, min(len(self.ranges) - 1, self.range + by))
        self._sort(objects)
        if self.chosen not in self._order:
            self.chosen = None
        most = self.ranges[self.range]
        name = pick('전체 범위', 'All in range') if most is None else t('범위 {far}', 'Range {far}', far=range_name(most))
        n = len(self._order)
        return t('{name}, {n}개', '{name}, {n} objects' if n != 1 else '{name}, 1 object', name=name, n=n) if n else f'{name}. {self._nothing(objects)}'

    def _from_the_top(self, objects: Sequence[Any], title: str, tracked: tuple | None) -> str:
        shown = self._sort(objects)
        self.chosen = shown[0].key if shown else None
        if not shown:
            return f'{title}. {self._nothing(objects)}'
        return f'{title}, {len(shown)}. {self._describe(shown[0], tracked)}'

    def _nothing(self, objects: Sequence[Any]) -> str:
        self.chosen = None
        most, holds = self.ranges[self.range], CATEGORIES[self.category].holds
        if most is None:
            return pick('주변에 아무것도 없습니다', 'Nothing around')
        farther = sum(1 for o in objects if holds(o) and o.distance_m > most)
        near = t('{far} 안에 없음', 'Nothing within {far}', far=range_name(most))
        return t('{near}, 더 멀리 {n}개', '{near}, {n} farther away', near=near, n=farther) if farther else near
