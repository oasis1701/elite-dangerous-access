"""Where an SRV has a clear shot at a target, and the way there (wished for by the owner, 2026-12-27).

The game has no known value that says whether something is in the way, so this looks along the lines from the gun to the target, past the
boxes of the buildings and over the ground. All numbers here are our own choices.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any, Iterator

from ..vectors import Vec3
from .route import Point, Route, plan_route
from .walls import DATALINK, Walls

GUN_M = 2.8  # above the ground. The middle of the SRV is at 2.4
ENOUGH = 0.5  # how much of the target has to be free
BESIDE_M, ENOUGH_BESIDE = 6.0, 0.4  # nobody stops on the meter, so the places around have to be good too
ROOMS_M = (12.0, BESIDE_M, 3.0)  # the same for the end of a way, so that the shot is clear a little before it. The first that is found counts
FAR_M = (36.0, 40.0, 44.0, 48.0, 60.0, 75.0, 90.0, 110.0, 130.0, 150.0)  # from the target
COVERED_M = 0.5  # a cover that begins this much before the target takes the shot
SIDES = 36
GROUND_STEP_M = 6.0
MOST_WAYS, MOST_TRIES = 3, 4  # ways that are found and tried before the shortest is taken
FAR_ROUND, ROUND_M = 3.0, 150.0  # a longer way round is not looked for
ALIKE_M = 45.0  # a place this near to one that can't be reached is left out
# With the generator selected, the gun aimed at 0.4 above its middle, as a share of half its height. The points lie around that one.
AIM_UP = 0.4
FARTHEST_M = 300.0  # our own choice. The gun hit a turret at 229 meters
_POINTS = tuple((a, b, c) for b in (0.55, 0.4, 0.25) for a in (-0.4, 0.0, 0.4) for c in (-0.4, 0.4))


class Shot:
    def __init__(self, field: Any, walls: Walls, target: Vec3, farthest_m: float = FARTHEST_M, entity: int | None = None) -> None:
        """``farthest_m`` is how near the SRV has to be for the game to select the target, and ``entity`` the target itself, when it is known."""
        self.field, self.walls, self.target, self.farthest_m = field, walls, target, min(farthest_m, FARTHEST_M)
        own = walls.of(target, entity)
        # A terminal is scanned at its head, which is the smallest of its boxes. Lower down the scanner of the training did nothing.
        parts = [b for b in walls.boxes if b.owner == own.owner] if own is not None and own.kind == DATALINK else []
        own = min(parts, key=lambda b: math.prod(b.half), default=own)
        self.own = own
        self._shares: dict[tuple[float, float], float] = {}
        self.aim: Vec3 = target
        self.without: set = set()
        self.covers: list = []
        self.points: list[Vec3] = [(target[0], target[1] + up, target[2]) for up in (1.5, 0.0)]
        if own is not None:
            # The shield of a generator stands around it and is open on one side, where the generator sticks out of it.
            self.without = {b for b in walls.boxes if (own.holds(b.middle, 0.0) or b.holds(target, 0.0)) and b.radius <= 1.5 * own.radius}
            self.covers = [b for b in self.without if b is not own and b.radius > 0.5 * own.radius]
            if parts:
                self.without, self.covers = set(parts), []
            self.points = [own.at(point) for point in _upright(own, _POINTS)]
            self.aim = own.at(_upright(own, ((0.0, AIM_UP, 0.0),))[0])

    def share(self, x: float, z: float, y: float | None = None) -> float:
        """How much of the target can be hit from here, from 0 to 1. ``y`` is the height of the gun."""
        if y is None:
            ground = self.field.height(x, z)
            if ground is None:
                return 0.0
            y = ground + GUN_M
        gun = (x, y, z)
        return sum(self._free(gun, p) for p in self.points) / len(self.points)

    def reaches(self, gun: Vec3) -> bool:
        """Whether nothing is between the gun and the point it aims at."""
        return self._free(gun, self.aim)

    def _free(self, gun: Vec3, point: Vec3) -> bool:
        if self.walls.cut(gun, point, 0.0, self.without) or self._is_covered(gun, point):
            return False
        steps = int(math.dist(gun, point) / GROUND_STEP_M)
        for n in range(1, steps):
            x, y, z = (a + (b - a) * n / steps for a, b in zip(gun, point))
            ground = self.field.height(x, z)
            if ground is None or ground > y:
                return False  # nobody knows what is there, or a hill is
        return True

    def _is_covered(self, gun: Vec3, point: Vec3) -> bool:
        if not self.covers:
            return False
        way, size = tuple(b - a for a, b in zip(gun, point)), math.dist(gun, point)
        hit = self.own.meets(gun, way, size)
        return any(at is not None and (hit is None or at * size < hit * size - COVERED_M) for at in (c.meets(gun, way, size) for c in self.covers))

    def _has(self, x: float, z: float, wanted: float) -> bool:
        """Whether at least this much of the target can be hit from here. Each place is looked at once."""
        key = round(x, 1), round(z, 1)
        if key not in self._shares:
            ground, hits, left = self.field.height(x, z), 0, len(self.points)
            if ground is not None:
                for p in self.points:
                    if (hits + left) / len(self.points) < ENOUGH_BESIDE:
                        break  # it can't be enough any more
                    hits, left = hits + self._free((x, ground + GUN_M, z), p), left - 1
            self._shares[key] = hits / len(self.points)
        return self._shares[key] >= wanted

    def is_open(self, x: float, z: float, beside_m: float = BESIDE_M) -> bool:
        """Whether this is a good place to shoot from, also a few meters off."""
        if math.dist((x, z), (self.target[0], self.target[2])) > self.farthest_m + 1.0:
            return False
        return self._has(x, z, ENOUGH) and all(
            self._has(x + dx * beside_m, z + dz * beside_m, ENOUGH_BESIDE) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))

    def places(self, start: Point) -> Iterator[Point]:
        """Places around the target that may do, the nearest to ``start`` first."""
        x, _y, z = self.target
        around = [(x + far * math.cos(2 * math.pi * n / SIDES), z + far * math.sin(2 * math.pi * n / SIDES)) for far in FAR_M if far <= self.farthest_m
                  for n in range(SIDES)]
        return iter(sorted(around, key=lambda p: math.dist(p, start)))


def _upright(box: Any, points: tuple[Vec3, ...]) -> list[Vec3]:
    """The points to look at, with the second number along the axis that is most upright."""
    up = max(range(3), key=lambda i: abs(box.axes[i][1]))
    sign = 1.0 if box.axes[up][1] >= 0.0 else -1.0
    out = []
    for a, b, c in points:
        sides = [a, c]
        out.append(tuple(sign * b if i == up else sides.pop(0) for i in range(3)))
    return out


def find_way(shot: Shot, start: Point, gravity_g: float | None, stop: threading.Event | None = None) -> Route | None:
    """The shortest of a few ways to a place with a clear shot. None when there is none, or when it was stopped. Takes up to a few seconds."""
    beyond: list[Point] = []
    for room in ROOMS_M:
        best = _find_way(shot, start, gravity_g, stop, room, beyond)
        if best is not None or (stop is not None and stop.is_set()):
            return best
    return None


def _find_way(shot: Shot, start: Point, gravity_g: float | None, stop: threading.Event | None, room_m: float, beyond: list[Point]) -> Route | None:
    """``beyond`` gathers the places that can't be reached."""
    best: Route | None = None
    found = 0
    for place in shot.places(start):
        if stop is not None and stop.is_set():
            return None
        time.sleep(0.0005)  # other threads get a turn
        if found >= MOST_WAYS or len(beyond) >= MOST_TRIES or (best is not None and math.dist(place, start) >= best.length_m):
            break
        if shot.field.height(*place) is None or not shot.is_open(*place, room_m):
            continue
        if any(math.dist(place, other) < ALIKE_M for other in beyond):
            continue
        route = plan_route(shot.field, start, place, gravity_g, stop, walls=shot.walls, most=FAR_ROUND * math.dist(place, start) + ROUND_M)
        if route is None or not route.complete:
            beyond.append(place)
            continue
        found += 1
        if shot.share(*route.points[-1]) >= ENOUGH and (best is None or route.length_m < best.length_m):
            best = route
    return best
