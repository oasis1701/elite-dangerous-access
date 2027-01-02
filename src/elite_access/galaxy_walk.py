"""Walking from star to star on the Galaxy Map, in six directions that never turn (agreed 2026-12-26).

The directions are those of somebody who faces the centre of the galaxy, however the picture on screen is turned. Every other star lies in
exactly one of them, the one it is farthest along. So when B is up from A, then A is down from B. The way back along the trail is kept,
because the nearest star the other way can be a different one.
"""
from __future__ import annotations

import math
from typing import Any

from .dashboard import SCOOPABLE_STAR_CLASSES
from .i18n import pick, t

Place = tuple[float, float, float]
# Axis of the game's coordinates (x right, y up, z toward the centre) and sign.
DIRECTIONS: dict[str, tuple[int, int]] = {
    'centre': (2, 1), 'rim': (2, -1), 'right': (0, 1), 'left': (0, -1), 'up': (1, 1), 'down': (1, -1),
}
OPPOSITE = {'centre': 'rim', 'rim': 'centre', 'right': 'left', 'left': 'right', 'up': 'down', 'down': 'up'}
ALSO = 0.4  # our own choice: a second direction is worth a word from this share of the main one
REACH_LY = 20.0  # our own choice, agreed 2026-12-26: a step is never longer
MOST_STEPS = 500  # our own choice


def direction_name(way: str) -> str:
    return {
        'centre': pick('은하 중심 쪽', 'toward the centre'), 'rim': pick('은하 외곽 쪽', 'away from the centre'),
        'right': pick('오른쪽', 'right'), 'left': pick('왼쪽', 'left'), 'up': pick('위', 'up'), 'down': pick('아래', 'down'),
    }[way]


def ways(start: Place, end: Place) -> list[str]:
    """The directions from one place to another, the main one first, without those that hardly count."""
    steps = sorted(((abs(end[axis] - start[axis]), way) for way, (axis, sign) in DIRECTIONS.items()
                    if (end[axis] - start[axis]) * sign > 0), key=lambda s: -s[0])
    return [way for size, way in steps if size >= ALSO * steps[0][0]]


def _joined(names: list[str]) -> str:
    return pick(', ', ' and ').join(names) if len(names) < 3 else ', '.join(names[:-1]) + pick(', ', ' and ') + names[-1]


def _star_type(star: Any) -> str:
    if not star.star_class:
        return ''
    if star.star_class in SCOOPABLE_STAR_CLASSES:
        return t('{c}형, 연료 보급 가능', 'class {c}, can refuel', c=star.star_class)
    return t('{c}형, 연료 보급 불가', 'class {c}, no fuel', c=star.star_class)


class GalaxyWalk:
    """Where the walk is, how it got there, and the stars within reach."""

    def __init__(self) -> None:
        self.at: Any = None
        self.stars: tuple = ()  # around ``at``
        self.all_loaded = False
        self.trail: list[tuple[Any, str]] = []  # the stars that were left, and which way
        self.ship: Any = None
        self._ship_address: int | None = None
        self._picked: int | None = None

    def wanted(self) -> dict[str, Any]:
        """What has to be read before the next step."""
        return {'around': self.at.star_pos if self.at is not None else None, 'radius': REACH_LY}

    def _start_at(self, star: Any) -> None:
        self.at, self.trail = star, []

    def see(self, snapshot: Any) -> bool:
        """Take in a reading. Picking a system in the game moves the walk there, and so does a jump of the ship.

        Returns whether the stars around the place are known now. After a move they have to be read again.
        """
        systems = {s.system_address: s for s in snapshot.systems}
        self.ship = systems.get(snapshot.ship_system)
        if snapshot.ship_system and snapshot.ship_system != self._ship_address:
            self._ship_address, self.at = snapshot.ship_system, None
        picked = snapshot.camera.selected_system_address
        if picked in systems and picked != self._picked:
            self._start_at(systems[picked])
        self._picked = picked
        if self.at is None and self.ship is not None:
            self._start_at(self.ship)
        if self.at is None or snapshot.around != self.at.star_pos:
            return False
        self.stars, self.all_loaded = snapshot.stars, snapshot.all_loaded
        return True

    def follow(self, snapshot: Any, star: Any) -> None:
        """The player flew the map to a star, so the walk goes on from there."""
        self.see(snapshot)  # first, because the first reading puts the walk at the ship
        if self.at is None or self.at.system_address != star.system_address:
            self._start_at(star)

    def _nearest(self, way: str) -> Any:
        axis, sign = DIRECTIONS[way]
        here, best, best_distance = self.at.star_pos, None, math.inf
        for star in self.stars:
            step = [b - a for a, b in zip(here, star.star_pos)]
            along = step[axis] * sign
            # A star between two directions belongs to the first axis, so that it is in one of them and never in both.
            if along <= 0 or any(abs(step[i]) > along or (abs(step[i]) == along and i < axis) for i in range(3) if i != axis):
                continue
            distance = math.hypot(*step)
            if distance < best_distance:
                best, best_distance = star, distance
        return best

    def move(self, way: str) -> str:
        left = self.at
        back = bool(self.trail) and self.trail[-1][1] == OPPOSITE[way]
        star = self.trail[-1][0] if back else self._nearest(way)
        if star is None:
            text = t('{here}에서 {way}으로 {far}광년 안에 별 없음', 'No star {way} from {here} within {far} light years',
                     way=direction_name(way), here=left.star_system, far=round(REACH_LY))
            # The game loads space as the map moves, so here it may only look empty.
            return text if self.all_loaded else text + pick(', 아직 다 불러오지 않음', ', but the map has not loaded all of it yet')
        if back:
            self.trail.pop()
        else:
            self.trail = [*self.trail, (left, way)][-MOST_STEPS:]
        self.at = star
        also = [w for w in ways(left.star_pos, star.star_pos) if w != way]
        far = t('{here}에서 {far}', '{far} from {here}', here=left.star_system, far=_distance_text(math.dist(left.star_pos, star.star_pos)))
        parts = [star.star_system, far, _star_type(star)]
        if back:
            parts.insert(1, pick('되돌아옴', 'back'))
        elif also:
            parts.append(t('또한 {ways}', 'also {ways}', ways=_joined([direction_name(w) for w in also])))
        if self.ship is not None and star.system_address == self.ship.system_address:
            parts.append(pick('내 함선 위치', 'your ship is here'))
        return ', '.join(p for p in parts if p)

    def where(self) -> str:
        """The star the walk is at, and the way back to the ship."""
        here, ship = ', '.join(p for p in (self.at.star_system, _star_type(self.at)) if p), self.ship
        if ship is None:
            return t('{here}. 함선 위치를 알 수 없음', '{here}. The way to your ship is not known', here=here)
        if ship.system_address == self.at.system_address:
            return t('{here}. 내 함선 위치', '{here}. Your ship is here', here=here)
        return t('{here}. 내 함선은 {ship}, {far}, {ways}', '{here}. Your ship is at {ship}, {far}, {ways}', here=here, ship=ship.star_system,
                 far=_distance_text(math.dist(self.at.star_pos, ship.star_pos)),
                 ways=_joined([direction_name(w) for w in ways(self.at.star_pos, ship.star_pos)]))

    def to_ship(self) -> str:
        if self.ship is None:
            return pick('함선이 있는 성계를 알 수 없음', "Your ship's system is not known")
        self.at, self.trail = self.ship, []
        return self.where()


def _distance_text(distance: float) -> str:
    return t('{d:.1f}광년', '{d:.1f} light years', d=distance)


def under_centre(star: Any, walk: GalaxyWalk | None) -> str:
    """The star under the centre of the map, which Space opens."""
    parts = [star.star_system, _star_type(star)]
    if walk is not None and walk.at is not None and star.system_address == walk.at.system_address and walk.trail:
        parts.append(pick('걸어온 별', 'the star you walked to'))
    return ', '.join(p for p in parts if p)


def unreadable() -> str:
    return pick('지도의 별을 읽을 수 없음', 'The stars of the map can not be read')
