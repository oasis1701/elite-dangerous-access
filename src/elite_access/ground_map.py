"""The ground around the ship or the SRV as a height field.

The game gives the place of the SRV in two coordinate systems. ``Pose.position`` does not jump while the SRV drives. ``Pose.place`` is the
same point in the system of the ground grids, where y points up, and the game moves the origin of that one every few hundred meters. The
game holds the turn between the two as well. The ground read before such a move therefore stays in use until the new grids are there.

In a drive on 27 December 2026 the game moved the origin to the SRV itself, up to three times within 0.2 seconds. It changed the first
grids 0.05 seconds before the place and the last ones 0.1 seconds after it. A grid therefore counts only when two more poses came without a
move, and what is read right after a move is read again.

Plain functions of numbers, without memory or sound.
"""
from __future__ import annotations

from array import array
from dataclasses import dataclass
import math
import time
from typing import Callable, Iterable

from .vectors import Vec3, dot

CELL_M = 2.0  # our own choice, close to the 2 to 3 meters between the points of a fine grid around the SRV
REACH_M = 3.5  # our own choice of how far a point of the ground counts for the height next to it
SAME_ORIGIN_M = 0.05  # over 839 readings of a drive the turn was off by less than 0.001 meters while the origin stood still
QUIET_POSES = 2
LEAP_M = 100.0  # our own choice: after a step this long across a moved origin, the old ground is of no use
AHEAD_M = (0.0, 12.0, 60.0, 150.0)  # where new ground has to be known before it replaces the old
FARTHEST_POINT_M = 1e5
_ROW = 1_000_003  # more than there are cells from one side to the other


@dataclass(frozen=True)
class Grid:
    address: int
    points: array  # 'f', x y z x y z ...
    left: int | None = None  # how many grids are still to be read after this one


@dataclass(frozen=True)
class Turn:
    """From the coordinates of the pose to those of the grids."""

    rows: tuple[Vec3, Vec3, Vec3]
    shift: Vec3

    def point(self, p: Vec3) -> Vec3:
        return tuple(dot(row, p) + s for row, s in zip(self.rows, self.shift))

    def direction(self, v: Vec3) -> Vec3:
        return tuple(dot(row, v) for row in self.rows)

    def back(self, p: Vec3) -> Vec3:
        """From the coordinates of the grids to those of the pose."""
        away = [a - s for a, s in zip(p, self.shift)]
        return tuple(sum(row[i] * a for row, a in zip(self.rows, away)) for i in range(3))


@dataclass(frozen=True)
class Pose:
    """Where the ship or the SRV is and which way it points."""

    entity: int
    position: Vec3
    right: Vec3  # its own three axes, which lean with the ground or in a turn
    roof: Vec3
    nose: Vec3
    up: Vec3  # away from the planet, not the roof of the SRV
    forward_ms: float  # below 0 in reverse. Always 0 for the ship, whose speed is not read here
    place: Vec3  # the same point as position, in grid coordinates, y up
    turn: Turn | None  # None in the instant in which the game changes these numbers
    gun: tuple[Vec3, Vec3] | None = None  # where the gun of the SRV is and which way it points
    solids: tuple | None = None  # buildings, rocks and vehicles around the SRV, in the readings that have them

    def at(self, vector: Vec3, far: float) -> Vec3:
        """The place this far away in a direction that counts right, forward and up of the SRV."""
        return tuple(p + far * (vector[0] * r + vector[1] * n + vector[2] * u)
                     for p, r, n, u in zip(self.position, self.right, self.nose, self.roof))


class HeightField:
    """Points of the ground, gathered in cells. Points of several grids in one cell are averaged.

    There are about 300,000 cells around the SRV, so each is a number that leads to its place in one long row of floats."""

    def __init__(self, cell_m: float = CELL_M, reach_m: float = REACH_M) -> None:
        """The points within ``reach_m`` count for a height, which has to be less than twice ``cell_m`` and more than the gap between points."""
        self.cell_m, self.reach_m = cell_m, reach_m
        self._cells: dict[int, int] = {}
        self._sums = array('d')  # for each cell the number of points and the sums of x, z and y

    def add(self, grid: Grid) -> None:
        cells, sums, points, cell = self._cells, self._sums, grid.points, self.cell_m
        for n in range(0, len(points) - 2, 3):
            x, y, z = points[n], points[n + 1], points[n + 2]
            # A comparison with nan is never true, so broken numbers fall out here too.
            if not (-FARTHEST_POINT_M < x < FARTHEST_POINT_M and -FARTHEST_POINT_M < y < FARTHEST_POINT_M
                    and -FARTHEST_POINT_M < z < FARTHEST_POINT_M):
                continue
            key = int(x // cell) * _ROW + int(z // cell)
            at = cells.get(key)
            if at is None:
                at = len(sums)
                sums.extend((1.0, x, z, y))
                cells[key] = at  # last, because another thread may be looking
            else:
                n, sx, sz, sy = sums[at:at + 4]
                sums[at:at + 4] = array('d', (n + 1.0, sx + x, sz + z, sy + y))  # all at once, for the same reason

    def height(self, x: float, z: float) -> float | None:
        """The height at a point, by the plane through the points around it. None where no grid was read."""
        i, k = math.floor(x / self.cell_m - 0.5), math.floor(z / self.cell_m - 0.5)
        cells, sums, reach = self._cells, self._sums, self.reach_m
        w = wx = wz = wy = wxx = wzz = wxz = wxy = wzy = 0.0
        for a in range(i - 1, i + 3):
            for b in range(k - 1, k + 3):
                at = cells.get(a * _ROW + b)
                if at is None:
                    continue
                n, dx, dz, y = sums[at:at + 4]
                dx, dz, y = dx / n - x, dz / n - z, y / n
                near = 1.0 - math.sqrt(dx * dx + dz * dz) / reach
                if near <= 0.0:
                    continue
                w += near
                wx += near * dx
                wz += near * dz
                wy += near * y
                wxx += near * dx * dx
                wzz += near * dz * dz
                wxz += near * dx * dz
                wxy += near * dx * y
                wzy += near * dz * y
        if w <= 0.0:
            return None
        mx, mz, my = wx / w, wz / w, wy / w
        # A little is added to the spread, so that points in one line give their mean and not a wild tilt.
        xx, zz, xz = wxx / w - mx * mx + 0.01, wzz / w - mz * mz + 0.01, wxz / w - mx * mz
        xy, zy = wxy / w - mx * my, wzy / w - mz * my
        det = xx * zz - xz * xz
        return my - (mx * (xy * zz - zy * xz) + mz * (zy * xx - xy * xz)) / det


@dataclass(frozen=True)
class GroundView:
    """The ground with the SRV on it. x and z are its place, dx and dz the level direction of its nose."""

    field: HeightField
    x: float
    z: float
    dx: float
    dz: float
    forward_ms: float
    to_grid: Turn


class _Set:
    """The ground in one place of the origin."""

    def __init__(self, turn: Turn, field: HeightField) -> None:
        self.turn, self.field = turn, field
        self.all_read = False

    def holds(self, pose: Pose) -> bool:
        """Whether the origin is still where it was."""
        return math.dist(self.turn.point(pose.position), pose.place) <= SAME_ORIGIN_M

    def view(self, pose: Pose) -> GroundView | None:
        x, _y, z = self.turn.point(pose.position)
        dx, _dy, dz = self.turn.direction(pose.nose)
        level = math.hypot(dx, dz)
        if level < 1e-3:  # it stands on its nose
            return None
        return GroundView(self.field, x, z, dx / level, dz / level, pose.forward_ms, self.turn)

    def ready(self, pose: Pose) -> bool:
        view = self.view(pose)
        if view is None or view.field.height(view.x, view.z) is None:
            return False
        return self.all_read or all(view.field.height(view.x + view.dx * d, view.z + view.dz * d) is not None for d in AHEAD_M)


class Ground:
    """The ground around the ship or the SRV, kept over moves of the origin.

    ``work`` may run on another thread than the rest. Only ``feed_pose`` takes new ground into use."""

    def __init__(self, cell_m: float = CELL_M, reach_m: float = REACH_M) -> None:
        self._spacing = cell_m, reach_m
        self._working = False
        self.forget()

    def forget(self) -> None:
        self._last: Pose | None = None
        self._used: _Set | None = None
        self._new: _Set | None = None
        self._view: GroundView | None = None
        self._quiet = 0  # poses since the origin moved
        self._held: list[tuple[_Set, Grid, int]] = []  # grids that may still turn out to belong to another origin
        self._due: list[tuple[_Set, Grid]] = []

    def feed_pose(self, pose: Pose) -> bool:
        """Take in where the SRV is. True when the grids have to be read again."""
        last = self._last
        if pose.turn is None:
            self._quiet = 0
            return False
        other = last is None or pose.entity != last.entity
        moved = other or not (self._new or self._used).holds(pose)
        if moved:
            if other or math.dist(pose.position, last.position) > LEAP_M:
                self.forget()
            self._new, self._quiet, self._held = _Set(pose.turn, HeightField(*self._spacing)), 0, []
        else:
            self._quiet += 1
            self._due += [(ground, grid) for ground, grid, since in self._held if self._quiet - since >= QUIET_POSES]
            self._held = [h for h in self._held if self._quiet - h[2] < QUIET_POSES]
        self._last = pose
        if self._new is not None and self._new.ready(pose):
            self._used, self._new = self._new, None
        self._view = self._used.view(pose) if self._used is not None else None
        return moved or (self._new is not None and self._quiet == QUIET_POSES)

    def feed_grid(self, grid: Grid) -> None:
        """Take in a grid that was read after the last pose. ``work`` adds it to the ground once it is known to be good."""
        if self._new is not None and self._quiet < QUIET_POSES:
            return
        into = self._new or self._used
        if into is not None:
            self._held.append((into, grid, self._quiet))

    def take(self, pose: Pose, grids: Iterable[Grid], aside: Callable[[Callable[[], None]], None]) -> bool:
        """Take in one reading, and let ``aside`` run the slow part. True when the grids have to be read again."""
        again = self.feed_pose(pose)
        for grid in grids:
            self.feed_grid(grid)
        if self._due and not self._working:
            self._working = True
            aside(self._work_once)
        return again

    def _work_once(self) -> None:
        try:
            self.work()
        finally:
            self._working = False

    def work(self) -> None:
        """Add the grids that wait to the ground. This takes some milliseconds for each and may run on a thread of its own."""
        while self._due:
            ground, grid = self._due.pop(0)
            ground.field.add(grid)
            ground.all_read = ground.all_read or grid.left == 0
            time.sleep(0.001)  # lets the threads that read the game go on between two grids

    @property
    def all_read(self) -> bool:
        """Whether every grid that the game has is in the ground in use."""
        return self._new is None and self._used is not None and self._used.all_read

    def view(self) -> GroundView | None:
        """The ground as it is known, or None while it is not."""
        return self._view
