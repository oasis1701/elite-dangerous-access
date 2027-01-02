"""Leading the pilot onto flat ground: when to search, where the beacon points, and what is said on the last meters.

It was agreed with the owner on 27 December 2026. The mod picks the place, the beacon leads there, and near it speech takes over.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
from typing import Callable, Iterable

from ..ground_map import Grid, Ground, GroundView, Pose, Vec3
from ..i18n import pick, t
from ..object_list import direction
from ..vectors import dot
from .flat import CLEAR_M, Ball, find_flat, is_clear, slope_at
from .square import TOO_STEEP_DEG, LandingReading, Rock, Square, slope_text

CELL_M, REACH_M = 4.0, 8.0  # our own choice, for points of the ground that are 4 to 6 meters apart
# These numbers were agreed with the owner.
NEAR_M, OVER_M, OFF_M = 25.0, 3.0, 5.0
CHANGE_M, SAY_EVERY_S = 2.0, 2.0
REFUSED_S = 5.0
NEXT_WITHIN_S = 10.0
SAY_HEIGHT_FROM_M = 5.0
# These are our own choices.
FAR_AGAIN_M = 35.0  # the beacon comes back only beyond this, so that it does not come and go at the edge
LEAST_PART_M = 1.5  # a smaller part of a correction is not worth a word
FRESH_S = 1.0
ALL_READ_WITHIN_S = 4.0  # then the search goes on with the ground that is there
UNKNOWN_AFTER_S = 6.0
SLOW_S = 1.0
AGAIN_M, AGAIN_S, SAME_AGAIN_S = 1.0, 6.0, 15.0  # a pilot who has stopped short of the place hears where it is once more
OVER_THE_GROUND_M = 20.0  # the beacon stays this far above the ground on the way
WAY_STEP_M = 10.0
DOWN_M = 2.5  # so near to the ground the ship lies on it or nearly does. It was 1.5 to 1.9 while it lay beside a rock
SETTLES_M = 0.5  # while the ship still slides or sinks by more than this, the game may change its mind
STICKS_OUT_M = 1.5  # over the ground. The game took the ship over rocks of 1.5 meters now and then, and never with one of 3 meters under the hull
LEAP_M = 300.0  # the ship is somewhere else, or its coordinates are new
ROCKS_AROUND_M = 50.0
STILL_M = 0.5  # between two readings. The square is read a moment later than the place, which makes it wrong in flight
USUAL_SQUARE = Square(0.0, 0.0, 21.0, 20.0)  # of the ship in the training, until the game has measured the ground under this one


@dataclass(frozen=True)
class Place:
    serial: int
    position: Vec3  # in the coordinates of the ship's position, which the game does not move
    slope_deg: float


@dataclass(frozen=True)
class Aim:
    distance_m: float  # along the ground
    unit_ruf: Vec3  # right, up and forward as seen from the ship
    quiet: bool  # speech has taken over, or the ground has refused the ship


@dataclass(frozen=True)
class _Found:
    ticket: object
    position: Vec3 | None
    slope_deg: float
    higher_m: float | None  # than the ground right below the ship
    square: Square
    searched_m: float
    others: bool  # whether places were left out that the pilot knows already
    rocks: tuple[Rock, ...] = ()  # those the search knew


def _meters(n: int) -> str:
    return t('{n}미터', '{n} meters', n=n)


def correction(right_m: float, ahead_m: float) -> str:
    """How far to slide, such as "8 meters left, 3 forward". The larger part comes first."""
    parts = [(abs(right_m), pick('오른쪽', 'right') if right_m > 0 else pick('왼쪽', 'left')), (abs(ahead_m), pick('앞', 'forward') if ahead_m > 0 else pick('뒤', 'back'))]
    parts = sorted((p for p in parts if p[0] >= LEAST_PART_M), key=lambda p: -p[0])
    first, *others = [(round(far), way) for far, way in parts]
    return ', '.join([t('{way} {far}미터', '{far} meters {way}', far=first[0], way=first[1]), *(t('{way} {far}', '{far} {way}', far=far, way=way) for far, way in others)])


class FlatGuide:
    """``feed`` and ``aim`` belong to the thread that reads the game, and ``ask`` and ``lines`` to the one that speaks. ``aside`` runs slow work."""

    def __init__(self, aside: Callable[[Callable[[], None]], None]) -> None:
        self._aside, self._lock = aside, threading.RLock()
        self._ground = Ground(CELL_M, REACH_M)
        self._reading: LandingReading | None = None
        self._read_at = -math.inf
        self._square: Square | None = None
        self._serial = 0
        self._rocks: tuple[Rock, ...] | None = None
        self._refused: list[Vec3] = []
        self._forget_place()
        self._offered: list[Vec3] = []
        self._answered_at = -math.inf
        self._stop_asking()

    def _forget_place(self) -> None:
        self.place: Place | None = None
        self._judged: Square | None = None  # the square that the place was judged with
        self._near = self._over = self._resting = False
        self._over_said: bool | None = None  # whether the gear was down when it was said
        self._said: tuple[float, float] | None = None
        self._said_at = -math.inf
        self._down: tuple[float, Vec3] | None = None  # since when the ship has not moved near the ground, and where
        self._judged_rocks: frozenset[Rock] | None = None  # those around the place

    def _stop_asking(self) -> None:
        self._asked_at: float | None = None
        self._ticket: object | None = None  # of the search that is under way
        self._found: _Found | None = None
        self._slow_said = False
        self._for_rocks = False  # the mod itself asks, because there are rocks at the place

    @property
    def busy(self) -> bool:
        """Whether the pilot waits for a place or is led to one."""
        return self.place is not None or self._asked_at is not None

    @property
    def asking(self) -> bool:
        return self._asked_at is not None

    @property
    def asks_by_itself(self) -> bool:
        """Whether the mod looks for another place because of rocks, and not the pilot."""
        return self._asked_at is not None and self._for_rocks

    def ask(self, now: float) -> None:
        """Look for a place. Soon after the last answer it is another one."""
        with self._lock:
            if now - self._answered_at > NEXT_WITHIN_S:
                self._offered = []
            self._stop_asking()
            self._asked_at = now

    def end(self) -> None:
        with self._lock:
            self._forget_place()
            self._stop_asking()

    def forget(self) -> None:
        """The ship is somewhere else, so nothing that is known holds any longer."""
        with self._lock:
            self.end()
            self._ground.forget()
            self._reading, self._rocks, self._refused, self._offered = None, None, [], []

    def reading(self, now: float) -> LandingReading | None:
        return self._reading if now - self._read_at <= FRESH_S else None

    def feed(self, reading: LandingReading | None, grids: Iterable[Grid], now: float) -> bool:
        """Take in one reading. True when all grids have to be read again."""
        if reading is None:
            return False
        with self._lock:
            before = self._reading if now - self._read_at <= FRESH_S else None
            moved = math.dist(before.pose.position, reading.pose.position) if before is not None else 0.0
            if moved > LEAP_M or (self._reading is not None and self._reading.pose.entity != reading.pose.entity):
                self.forget()
                self._square = None
            if reading.square is not None and (self._square is None or moved <= STILL_M):
                self._square = reading.square
            self._reading, self._read_at = reading, now
            if reading.rocks is not None:
                self._rocks = reading.rocks
        return self._ground.take(reading.pose, grids, self._aside)

    # --- where the place is -----------------------------------------------------------------------------------

    def _away(self, reading: LandingReading) -> tuple[float, float]:
        """How far the ship has to slide to the right and ahead, so that its square is over the place."""
        square = self._square or USUAL_SQUARE
        way = tuple(a - b for a, b in zip(self.place.position, reading.pose.position))
        return dot(way, reading.right) - square.right_m, dot(way, reading.ahead) - square.ahead_m

    def aim(self, now: float) -> Aim | None:
        """Where the beacon points. None without a place or a fresh reading."""
        with self._lock:
            reading = self.reading(now)
            if self.place is None or reading is None:
                return None
            right_m, ahead_m = self._away(reading)
            far = math.hypot(right_m, ahead_m)
            quiet = self._resting or self._is_near(far)
            up_m = 0.0 if quiet else self._climb(reading.pose)
            pose, size = reading.pose, math.hypot(far, up_m)
            if size < 0.01:
                return Aim(far, (0.0, 0.0, 1.0), quiet)
            way = tuple((right_m * r + ahead_m * a + up_m * u) / size for r, a, u in zip(reading.right, reading.ahead, pose.up))
            return Aim(far, (dot(way, pose.right), dot(way, pose.roof), dot(way, pose.nose)), quiet)

    def _is_near(self, far: float) -> bool:
        self._near = far <= (FAR_AGAIN_M if self._near else NEAR_M)
        return self._near

    def _climb(self, pose: Pose) -> float:
        """How much higher than the ship the beacon has to be, so that the way there stays above the ground."""
        view = self._ground.view()
        if view is None:
            return 0.0
        (x, y, z), (to_x, _y, to_z) = view.to_grid.point(pose.position), view.to_grid.point(self.place.position)
        steps = max(1, math.ceil(math.hypot(to_x - x, to_z - z) / WAY_STEP_M))
        heights = [view.field.height(x + (to_x - x) * n / steps, z + (to_z - z) * n / steps) for n in range(steps + 1)]
        known = [h for h in heights if h is not None]
        return max(0.0, max(known) + OVER_THE_GROUND_M - y) if known else 0.0

    # --- the search -------------------------------------------------------------------------------------------

    def _balls(self, view: GroundView) -> list[Ball]:
        """The rocks that stick out of the ground far enough to be in the way."""
        balls = []
        for rock in self._rocks or ():
            x, y, z = view.to_grid.point(rock.middle)
            height = view.field.height(x, z)
            if height is None or y + rock.radius - height > STICKS_OUT_M:
                balls.append((x, z, rock.radius))
        return balls

    def _start_search(self, view: GroundView, reading: LandingReading) -> None:
        ticket = self._ticket = object()
        square, turn = self._square or USUAL_SQUARE, view.to_grid
        middle = tuple(p + square.right_m * r + square.ahead_m * a for p, r, a in zip(reading.pose.position, reading.right, reading.ahead))
        x, _y, z = turn.point(middle)
        dx, _dy, dz = turn.direction(reading.ahead)
        rocks = self._balls(view)
        skip = [(p[0], p[2]) for p in map(turn.point, (*self._offered, *self._refused))]

        used = self._rocks or ()

        def search() -> None:
            try:
                spot, far = find_flat(view.field, x, z, dx, dz, square, skip, rocks)
            except Exception:  # without an answer the key would stay silent for good
                spot, far = None, 0.0
            if spot is None:
                found = _Found(ticket, None, 0.0, None, square, far, bool(skip), used)
            else:
                here = view.field.height(x, z)
                found = _Found(ticket, turn.back((spot.x, spot.height, spot.z)), spot.slope_deg, None if here is None else spot.height - here, square, far, bool(skip), used)
            with self._lock:
                if self._ticket is ticket:
                    self._found = found
        self._aside(search)

    def _search_lines(self, reading: LandingReading | None, now: float) -> list[str]:
        if self._asked_at is None:
            return []
        waited = now - self._asked_at
        view = self._ground.view()
        if self._ticket is None and reading is not None and view is not None and ((self._ground.all_read and self._rocks is not None) or waited >= ALL_READ_WITHIN_S):
            self._start_search(view, reading)
        found = self._found
        if found is not None and reading is not None:
            for_rocks, _ = self._for_rocks, self._stop_asking()
            self._answered_at = now
            text = self._take(found, reading, now)
            if for_rocks:
                self._resting = found.position is None
                text = t('그곳에 바위 있음. {text}', 'Rocks there. {text}', text=text)
            return [text]
        if self._ticket is None and waited >= UNKNOWN_AFTER_S:
            self._stop_asking()
            return [pick('여기 지형 알 수 없음', 'Ground not known here')]
        if waited >= SLOW_S and not self._slow_said and not self._for_rocks:
            self._slow_said = True
            return [pick('찾는 중', 'Searching')]
        return []

    def _take(self, found: _Found, reading: LandingReading, now: float) -> str:
        if found.position is None:
            if found.searched_m < 100.0:
                return pick('여기 지형 알 수 없음', 'Ground not known here')
            far = round(found.searched_m)
            return (t('{far}미터 이내에 다른 평지 없음', 'No other flat ground within {far} meters', far=far) if found.others
                    else t('{far}미터 이내에 평지 없음', 'No flat ground within {far} meters', far=far))
        self._forget_place()
        self._serial += 1
        self.place, self._judged, self._judged_rocks = Place(self._serial, found.position, found.slope_deg), found.square, None
        self._judged_rocks = self._rocks_around(found.rocks)  # those that came during the search are still to be looked at
        self._offered.append(found.position)
        right_m, ahead_m = self._away(reading)
        far = math.hypot(right_m, ahead_m)
        self._said, self._said_at = (right_m, ahead_m), now
        if far <= OVER_M:
            return ', '.join((pick('바로 아래 평지', 'Flat ground right below'), slope_text(found.slope_deg)))
        name = pick('평지', 'Flat ground')
        if far <= NEAR_M:  # the beacon is quiet there, so the pilot needs the exact way at once
            parts = [name, correction(right_m, ahead_m)]
        else:
            parts = [name, _meters(round(far) if far < 100.0 else 10 * round(far / 10.0)), direction((right_m / far, 0.0, ahead_m / far))]
        if found.higher_m is not None and abs(found.higher_m) >= SAY_HEIGHT_FROM_M:
            height = round(abs(found.higher_m))
            parts.append(t('{n}미터 높음', '{n} meters higher', n=height) if found.higher_m > 0 else t('{n}미터 낮음', '{n} meters lower', n=height))
        return ', '.join(p for p in (*parts, slope_text(found.slope_deg)) if p)

    # --- the last meters --------------------------------------------------------------------------------------

    def lines(self, now: float, gear_down: bool) -> list[str]:
        """What is to be said now."""
        with self._lock:
            reading = self.reading(now)
            said = self._search_lines(reading, now)
            if said or reading is None or self.place is None or self._resting:
                return said
            if self._does_not_fit(reading):
                return self._rest(pick('이 함선에는 너무 가파름, Left Alt N으로 다음 장소', 'Too steep there for this ship, Left Alt N for the next place'))
            if self._asked_at is None and not self._over and self._has_rocks(reading):
                self._ask_again(now)
            if self._for_rocks:  # the place is no good any more, and the answer with the next one comes in a moment
                return said
            right_m, ahead_m = self._away(reading)
            far = math.hypot(right_m, ahead_m)
            if not self._is_near(far):
                self._said, self._over, self._over_said, self._down = None, False, None, None
                return []
            if self._is_refused(reading, now) and far < OFF_M:  # beside the place it says nothing about the place
                return self._rest(pick('여기는 착륙 불가, Left Alt N으로 다음 장소', 'Unsuitable here, Left Alt N for the next place'))
            self._over = far < (OFF_M if self._over else OVER_M)
            if self._over:
                return self._over_line(gear_down, now)
            self._over_said = None
            return self._slide_line(right_m, ahead_m, now)

    def _over_line(self, gear_down: bool, now: float) -> list[str]:
        if self._over_said is gear_down or (self._over_said and not gear_down):
            return []
        self._over_said, self._said, self._said_at = gear_down, None, now
        return [pick('평지 위, F로 하강', 'Over flat ground, sink with F') if gear_down else pick('평지 위, 착륙 장치 수납됨', 'Over flat ground, landing gear up')]

    def _slide_line(self, right_m: float, ahead_m: float, now: float) -> list[str]:
        if self._said is not None:
            changed = max(abs(right_m - self._said[0]), abs(ahead_m - self._said[1]))
            quiet_s = now - self._said_at
            if not (changed >= CHANGE_M and quiet_s >= SAY_EVERY_S or changed >= AGAIN_M and quiet_s >= AGAIN_S or quiet_s >= SAME_AGAIN_S):
                return []
        self._said, self._said_at = (right_m, ahead_m), now
        return [correction(right_m, ahead_m)]

    def _is_refused(self, reading: LandingReading, now: float) -> bool:
        """The ship lies on the ground or hangs just above it, and the game does not let it land."""
        footing, at = reading.footing, reading.pose.position
        if footing is None or footing.suitable or footing.lowest_m > DOWN_M:
            self._down = None
            return False
        if self._down is None or math.dist(self._down[1], at) > SETTLES_M:
            self._down = now, at
        return now - self._down[0] >= REFUSED_S

    def _has_rocks(self, reading: LandingReading) -> bool:
        """The game knows rocks only near the ship, so some show up when the ship is on its way."""
        view, around = self._ground.view(), self._rocks_around()
        if view is None or around == self._judged_rocks:
            return False
        self._judged_rocks = around
        x, _y, z = view.to_grid.point(self.place.position)
        dx, _dy, dz = view.to_grid.direction(reading.ahead)
        right_m, ahead_m = self._away(reading)
        far = math.hypot(right_m, ahead_m)
        if far > NEAR_M:  # the ship will arrive with its nose towards the place
            from_x, _y, from_z = view.to_grid.point(reading.pose.position)
            size = math.hypot(x - from_x, z - from_z) or 1.0
            dx, dz = (x - from_x) / size, (z - from_z) / size
        return not is_clear(self._balls(view), x, z, dx, dz, self._square or USUAL_SQUARE, CLEAR_M / 2.0)  # less strict than the search, so that a place holds

    def _rocks_around(self, rocks: tuple[Rock, ...] | None = None) -> frozenset[Rock]:
        return frozenset(r for r in (self._rocks if rocks is None else rocks) or () if math.dist(r.middle, self.place.position) < ROCKS_AROUND_M)

    def _ask_again(self, now: float) -> None:
        """Look for another place, also right beside this one."""
        self._offered = [p for p in self._offered if p != self.place.position]
        self._stop_asking()
        self._asked_at, self._for_rocks = now, True

    def _does_not_fit(self, reading: LandingReading) -> bool:
        """The game tells how large the square is only near the ground, and for a large ship the place may be too steep after all."""
        square, judged, view = self._square, self._judged, self._ground.view()
        if square is None or judged is None or view is None or max(abs(square.width_m - judged.width_m), abs(square.length_m - judged.length_m)) < CHANGE_M:
            return False
        self._judged, self._judged_rocks = square, None  # the rocks have to be looked at again too
        x, _y, z = view.to_grid.point(self.place.position)
        dx, _dy, dz = view.to_grid.direction(reading.ahead)
        slope = slope_at(view.field, x, z, dx, dz, square)
        return slope is not None and slope > TOO_STEEP_DEG

    def _rest(self, line: str) -> list[str]:
        """The place is no good. The beacon stays quiet until the pilot decides, because they may be on the ground."""
        self._resting = True
        self._refused.append(self.place.position)
        return [line]
