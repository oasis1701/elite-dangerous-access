"""A way over the ground that keeps off edges, steep climbs, buildings and rocks, and following it.

Rocks are known only up to a few hundred meters away, so a long way is planned again when new ones turn up on it. All numbers here are our
own choices.
"""
from __future__ import annotations

from dataclasses import dataclass
import heapq
import math
import threading
import time
from typing import Any, Callable

from .terrain import EDGE_DEG, edges, fall_that_hurts

from .walls import Walls

Point = tuple[float, float]  # x and z in the coordinates of the ground

CELL_M = 4.0
COMFORT_DEG = 15.0  # at this slope a meter costs as much as two level ones
HILLSIDE = 0.4  # how much of that comes from the hillside itself, whichever way it is crossed. Without it the way would zigzag
BESIDE_AN_EDGE = 4.0
ROOM_M = 2.8  # from the middle of the SRV to a wall. It is about 4 meters wide
LEAVE_M, LEAVING = 12.0, 20.0  # this near to the start the way may lead out of the room of a wall, at this price
MOST_CELLS = 200_000
CLOSE_ENOUGH_M = 20.0  # the mod says "Reached" from here on
END_LOOKS_M = (12.0, 40.0)  # where the ground has to be missing before a place counts as its end
NO_NEARER_M = 60.0  # near the goal, this much more way without coming nearer ends the search
AIM_M = 25.0  # agreed with the owner
NEARER_AIMS_M = (17.0, 11.0, 6.0, 3.0)  # where the straight line to the first one cuts a corner
BACK_M, ON_M = 20.0, 80.0  # how far from the last place on the route the next one is looked for
LEAST_CLIMB_DEG, MOST_CLIMB_DEG = 25.0, 55.0  # the owner climbed 53 degrees at 0.10 G without slowing down. Nobody has tried it at 1 G
_AROUND = tuple((i, k, math.hypot(i, k)) for i in (-1, 0, 1) for k in (-1, 0, 1) if i or k)
FINE_CELL_M, FINE_WITHIN_M = 2.0, 250.0  # between walls, for goals up to this far away
WIDE_ROOM_M, NARROW = 4.0, 2.0  # nearer to a wall than this a meter costs more
_REST_EVERY = 500  # cells, after which other threads get a turn


@dataclass(frozen=True)
class Route:
    points: tuple[Point, ...]
    length_m: float
    complete: bool  # False when it only leads to the end of the known ground


def steepest_climb(gravity_g: float | None) -> float:
    """The steepest way up that is planned, in degrees. An unknown gravity counts as 1 G."""
    lightness = 1.0 / min(1.0, max(0.1, 1.0 if gravity_g is None else gravity_g))  # 1 at 1 G and 10 at 0.1 G
    return LEAST_CLIMB_DEG + (MOST_CLIMB_DEG - LEAST_CLIMB_DEG) * (lightness - 1.0) / 9.0


class _Planner:
    def __init__(self, field: Any, start: Point, goal: Point, gravity_g: float | None, walls: Walls | None = None, most: float = math.inf) -> None:
        self.most = most
        self.field, self.start, self.goal, self.walls = field, start, goal, walls
        self.cell_m = FINE_CELL_M if walls is not None and walls.boxes and math.dist(start, goal) <= FINE_WITHIN_M else CELL_M
        self.around = tuple((i, k, self.cell_m * far) for i, k, far in _AROUND)
        self.narrow: dict[tuple[int, int], bool] = {}
        self.walled: dict[tuple[int, int], bool] = {}
        self.has_step = getattr(field, 'has_step', None)  # only ground with ramps and platforms on it has steps
        self.up, self.down = math.tan(math.radians(steepest_climb(gravity_g))), math.tan(math.radians(EDGE_DEG))
        self.hurts = fall_that_hurts(gravity_g)
        self.heights: dict[tuple[int, int], float | None] = {}
        self.beside: dict[tuple[int, int], bool] = {}
        self.tilts: dict[tuple[int, int], float] = {}

    def place(self, cell: tuple[int, int]) -> Point:
        return self.start[0] + cell[0] * self.cell_m, self.start[1] + cell[1] * self.cell_m

    def height(self, cell: tuple[int, int]) -> float | None:
        if cell not in self.heights:
            self.heights[cell] = self.field.height(*self.place(cell))
        return self.heights[cell]

    def in_a_wall(self, cell: tuple[int, int]) -> bool:
        if self.walls is None:
            return False
        if cell not in self.walled:
            (x, z), ground = self.place(cell), self.height(cell)
            self.walled[cell] = ground is not None and self.walls.near((x, ground, z), ROOM_M)
        return self.walled[cell]

    def is_narrow(self, cell: tuple[int, int]) -> bool:
        if self.walls is None:
            return False
        if cell not in self.narrow:
            (x, z), ground = self.place(cell), self.height(cell)
            self.narrow[cell] = ground is not None and self.walls.near((x, ground, z), WIDE_ROOM_M)
        return self.narrow[cell]

    def close_enough(self, last: tuple[int, int]) -> float:
        """How near to the goal the way has to end. That is not 0 when the goal is inside a building."""
        if not self.in_a_wall(last):
            return 0.0
        for far in range(1, 40):
            ring = [(last[0] + i, last[1] + k) for i in range(-far, far + 1) for k in (range(-far, far + 1) if abs(i) == far else (-far, far))]
            free = [math.dist(self.place(c), self.goal) for c in ring if self.height(c) is not None and not self.in_a_wall(c)]
            if free:
                return min(free) + self.cell_m
        return 0.0

    def tilt(self, cell: tuple[int, int]) -> float:
        """How steep the hillside is in its steepest direction, as rise over length."""
        if cell not in self.tilts:
            here, slopes = self.height(cell), []
            for i, k in ((1, 0), (0, 1)):
                sides = [self.height((cell[0] + i * way, cell[1] + k * way)) for way in (-1, 1)]
                low, high = (here if side is None else side for side in sides)
                slopes.append((high - low) / (self.cell_m * max(1, sum(side is not None for side in sides))))
            self.tilts[cell] = math.hypot(*slopes)
        return self.tilts[cell]

    def far(self, cell: tuple[int, int]) -> float:
        return math.dist(self.place(cell), self.goal)

    def is_edge(self, cell: tuple[int, int], i: int, k: int, size: float, rise: float) -> bool:
        """Whether a step down goes over an edge."""
        if -rise <= self.down * size:
            return False
        if -rise >= self.hurts:
            return True
        x, z = self.place(cell)
        way = self.cell_m / size
        return next(edges(self.field, x, z, i * way, k * way, size, self.hurts), None) is not None

    def beside_an_edge(self, cell: tuple[int, int]) -> bool:
        if cell not in self.beside:
            here = self.height(cell)
            self.beside[cell] = any(
                there is not None and self.is_edge(cell, i, k, size, there - here)
                for i, k, size in self.around for there in (self.height((cell[0] + i, cell[1] + k)),))
        return self.beside[cell]

    def ground_ends(self, cell: tuple[int, int]) -> bool:
        """Whether nothing is known from here towards the goal."""
        x, z = self.place(cell)
        far = max(1e-6, self.far(cell))
        dx, dz = (self.goal[0] - x) / far, (self.goal[1] - z) / far
        return all(self.field.height(x + dx * d, z + dz * d) is None for d in END_LOOKS_M)

    def find(self, stop: threading.Event | None) -> Route | None:
        first = (0, 0)
        if self.height(first) is None:
            return None
        last = tuple(round((g - s) / self.cell_m) for g, s in zip(self.goal, self.start))
        known = self.height(last) is not None
        enough = self.close_enough(last) if known else 0.0
        cost, came = {first: 0.0}, {first: first}
        done: set[tuple[int, int]] = set()
        waiting = [(self.far(first), first)]
        nearest = first
        near_since: float | None = None  # what the way cost when it came nearer the last time
        while waiting and len(done) < MOST_CELLS:
            guess, cell = heapq.heappop(waiting)
            if guess > self.most or (near_since is not None and guess > near_since + NO_NEARER_M):
                break
            if cell in done:
                continue
            done.add(cell)
            if len(done) % _REST_EVERY == 1:
                if stop is not None and stop.is_set():
                    return None
                time.sleep(0.0005)
            if self.far(cell) < self.far(nearest):
                nearest = cell
                if known and self.far(cell) <= CLOSE_ENOUGH_M:
                    near_since = guess
            if cell == last or self.far(cell) <= enough:
                return self.route(came, cell, complete=True)
            if not known and self.far(cell) < self.far(first) and self.ground_ends(cell):
                return self.route(came, cell, complete=False)
            here = self.height(cell)
            for i, k, size in self.around:
                other = (cell[0] + i, cell[1] + k)
                there = self.height(other) if other not in done else None
                if there is None or self.has_step is not None and self.has_step(self.place(cell), self.place(other), here, there):
                    continue
                rise = there - here
                tilt = self.tilt(other)
                # Up a hillside that is too steep there is no way, not even across it.
                if (rise > 0.0 and max(rise / size, tilt) > self.up) or self.is_edge(cell, i, k, size, rise):
                    continue
                steep, hill = (math.degrees(math.atan(slope)) / COMFORT_DEG for slope in (abs(rise) / size, tilt))
                room = NARROW if self.is_narrow(other) else 1.0
                if self.in_a_wall(other):
                    if not self.in_a_wall(cell) or math.dist(self.place(other), self.start) > LEAVE_M:
                        continue
                    room = LEAVING
                price = cost[cell] + room * size * (1.0 + (1.0 - HILLSIDE) * steep * steep + HILLSIDE * hill * hill) * (BESIDE_AN_EDGE if self.beside_an_edge(other) else 1.0)
                if price < cost.get(other, math.inf):
                    cost[other], came[other] = price, cell
                    heapq.heappush(waiting, (price + self.far(other), other))
        if known:
            return self.route(came, nearest, complete=True) if self.far(nearest) <= max(enough, CLOSE_ENOUGH_M) else None
        return self.route(came, nearest, complete=False) if nearest != first else None

    def route(self, came: dict, cell: tuple[int, int], *, complete: bool) -> Route:
        points = [self.place(cell)]
        while came[cell] != cell:
            cell = came[cell]
            points.append(self.place(cell))
        points.reverse()
        if complete and math.dist(points[-1], self.goal) < self.cell_m:
            points[-1] = tuple(self.goal)
        return Route(tuple(points), sum(map(math.dist, points, points[1:])), complete)


def plan_route(field: Any, start: Point, goal: Point, gravity_g: float | None, stop: threading.Event | None = None,
               walls: Walls | None = None, most: float = math.inf) -> Route | None:
    """The cheapest way over known ground. None when there is none, when it was stopped, or when it costs more than ``most``. A level meter
    costs 1.

    This takes up to a few seconds, so it belongs on a thread of its own."""
    return _Planner(field, start, goal, gravity_g, walls, most).find(stop)


class RouteFollower:
    """Where the SRV is on a route. It goes on from the last place, so that a way that comes back beside itself is not cut short."""

    def __init__(self, route: Route) -> None:
        self.route = route
        self._at = [0.0]  # how far along the route each point is
        for a, b in zip(route.points, route.points[1:]):
            self._at.append(self._at[-1] + math.dist(a, b))
        self._along = 0.0

    def _nearest(self, x: float, z: float, low: float, high: float) -> tuple[float, float]:
        """The distance to the nearest place between two places on the route, and how far along it is."""
        best = (math.inf, self._along)
        points = self.route.points
        for i in range(len(points) - 1):
            if self._at[i + 1] < low or self._at[i] > high:
                continue
            (ax, az), (bx, bz) = points[i], points[i + 1]
            size = self._at[i + 1] - self._at[i]
            share = min(1.0, max(0.0, ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / (size * size))) if size > 0.0 else 0.0
            best = min(best, (math.hypot(ax + (bx - ax) * share - x, az + (bz - az) * share - z), self._at[i] + size * share))
        return best

    def _follow(self, x: float, z: float) -> float:
        off, self._along = self._nearest(x, z, self._along - BACK_M, self._along + ON_M)
        return off

    def aim(self, x: float, z: float, is_free: Callable[[Point, Point], bool] | None = None) -> Point:
        """The point on the route to steer for. ``is_free`` says whether the straight line between two points is."""
        self._follow(x, z)
        point = self._ahead(AIM_M)
        for far in NEARER_AIMS_M if is_free is not None else ():
            if is_free((x, z), point):
                break
            point = self._ahead(far)
        return point

    def coming(self, far: float) -> list[Point]:
        """The points of the route from here on, up to this far."""
        return [p for p, at in zip(self.route.points, self._at) if self._along < at <= self._along + far]

    def _ahead(self, far: float) -> Point:
        goal = self._along + far
        points = self.route.points
        for i in range(len(points) - 1):
            if self._at[i + 1] >= goal:
                share = (goal - self._at[i]) / (self._at[i + 1] - self._at[i])
                return tuple(a + (b - a) * share for a, b in zip(points[i], points[i + 1]))
        return points[-1]

    def off_by(self, x: float, z: float) -> float:
        return self._follow(x, z)

    def left_m(self, x: float, z: float) -> float:
        self._follow(x, z)
        return self._at[-1] - self._along
