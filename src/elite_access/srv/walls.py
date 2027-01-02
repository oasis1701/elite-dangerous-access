"""Buildings, rocks and parked vehicles as boxes, for the way of an SRV and for its gun.

The game gives the box around each thing along its own axes, which is much larger than a wall that stands across them, and the way the
thing is turned. Together they give the real box. The shape inside it, such as a gap or a slanted roof, is not known.
"""
from __future__ import annotations

import math
from typing import Any, Iterable

from ..ground_map import Turn
from ..vectors import Vec3, cross, dot

BUCKET_M = 16.0
FARTHEST_M = 600.0  # our own choice of what still belongs to the surroundings
RAMP, PLATFORM = 'ramp', 'platform'  # what an SRV can drive on, see ``raised``
DATALINK = 'datalink'  # a terminal to scan, see ``shot``
# A ramp is one piece of 30 meters, and the next one starts 4.8 meters lower. The first of its own axes points up the ramp. What stands on the
# platform begins 0.8 meters below the top of the platform's box, and the lamps stand 13 meters from the middle of the road.
RISE_M, RIM_M, LANE_M = 4.8, 0.8, 9.0
SIDE_M = 2.0  # our own choice of the room to the side of a ramp
ROLLS_OVER_M, TALL_M = 0.8, 4.0  # our own choice: the SRV rolls over what is lower, and drives under what hangs higher
TARGET_M = 15.0  # our own choice: a box with a larger radius is no target but the hall beside it
SQUARE_ON = 0.05  # below this the turn of a box says too little about its size


class _Box:
    __slots__ = ('middle', 'axes', 'half', 'radius', 'kind', 'owner', 'wrecked', 'low', 'high')

    def __init__(self, solid: Any, turn: Turn) -> None:
        half = tuple((b - a) / 2.0 for a, b in zip(solid.low, solid.high))
        self.middle: Vec3 = turn.point(tuple((a + b) / 2.0 for a, b in zip(solid.low, solid.high)))
        axes = solid.axes or ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        self.half: Vec3 = real_half(axes, half)
        self.axes = tuple(map(turn.direction, axes))
        self.radius = math.hypot(*self.half)
        self.kind, self.owner, self.wrecked = solid.kind, solid.owner, solid.wrecked
        rise = sum(abs(axis[1]) * h for axis, h in zip(self.axes, self.half))
        self.low, self.high = self.middle[1] - rise, self.middle[1] + rise

    def at(self, share: Vec3) -> Vec3:
        """A point in it, as shares of half its size along its own axes."""
        return tuple(m + sum(s * half * axis[j] for s, half, axis in zip(share, self.half, self.axes)) for j, m in enumerate(self.middle))

    def surface(self, x: float, z: float, *, sides: bool = False) -> float | None:
        """The height of what an SRV drives on at this point. ``sides`` adds the edges of a ramp, which are as high but no road."""
        away = (x - self.middle[0], 0.0, z - self.middle[2])
        along, across = dot(self.axes[0], away), abs(dot(self.axes[2], away))
        top = self.middle[1] + self.half[1] - RIM_M
        if self.kind == PLATFORM:
            return top if abs(along) <= self.half[0] + 0.5 and across <= self.half[2] else None
        more = SIDE_M if sides else 0.5
        if abs(along) > self.half[0] + more or across > (self.half[2] + SIDE_M if sides else LANE_M):
            return None
        along = max(-self.half[0], min(self.half[0], along))
        return top - RISE_M * (self.half[0] - along) / (2.0 * self.half[0])

    def blocks(self, p: Vec3, margin: float) -> bool:
        """Whether an SRV that stands on the ground at this point would touch it. ``margin`` counts to the sides only."""
        ground = p[1]
        if self.kind == RAMP:
            if self.surface(p[0], p[2]) is not None:
                return False
            side = self.surface(p[0], p[2], sides=True)
            return side is not None and side > ground + ROLLS_OVER_M
        if self.kind == PLATFORM and ground >= self.high - 2.0 * RIM_M:
            return False
        if self.high <= ground + ROLLS_OVER_M or self.low >= ground + TALL_M:
            return False
        return self.holds((p[0], min(self.high, max(self.low, ground + ROLLS_OVER_M)), p[2]), margin)

    def holds(self, p: Vec3, margin: float) -> bool:
        away = (p[0] - self.middle[0], p[1] - self.middle[1], p[2] - self.middle[2])
        return all(abs(dot(axis, away)) <= half + margin for axis, half in zip(self.axes, self.half))

    def cuts(self, a: Vec3, way: Vec3, size: float, margin: float) -> bool:
        """Whether the line from ``a`` along ``way``, which is ``size`` long, goes through it."""
        return self.meets(a, way, size, margin) is not None

    def meets(self, a: Vec3, way: Vec3, size: float, margin: float = 0.0) -> float | None:
        """How far along the line it begins, as a share of the whole line. None when the line misses it."""
        to = (self.middle[0] - a[0], self.middle[1] - a[1], self.middle[2] - a[2])
        reach = self.radius + 1.8 * margin
        share = min(1.0, max(0.0, dot(to, way) / (size * size)))
        if math.dist(to, (way[0] * share, way[1] * share, way[2] * share)) > reach:
            return None
        first, last = 0.0, 1.0
        for axis, half in zip(self.axes, self.half):
            start, step, half = -dot(axis, to), dot(axis, way), half + margin
            if abs(step) < 1e-9:
                if abs(start) > half:
                    return None
                continue
            low, high = (-half - start) / step, (half - start) / step
            first, last = max(first, min(low, high)), min(last, max(low, high))
            if first > last:
                return None
        return first


def real_half(axes: tuple[Vec3, Vec3, Vec3], half: Vec3) -> Vec3:
    """Half the size of a box along its own axes, from half the size of the box around it."""
    a, b, c = (tuple(abs(axis[j]) for axis in axes) for j in range(3))  # each side of the outer box is a sum of the three inner ones
    size = dot(a, cross(b, c))
    if abs(size) > SQUARE_ON:
        x, y, z = cross(b, c), cross(c, a), cross(a, b)
        found = tuple((half[0] * x[i] + half[1] * y[i] + half[2] * z[i]) / size for i in range(3))
        if min(found) >= -0.05 * max(found):
            return tuple(max(0.0, f) for f in found)
    return tuple(sum(abs(axis[j]) * half[j] for j in range(3)) for axis in axes)  # too large, but never too small


class Walls:
    """All boxes in the coordinates of the ground."""

    def __init__(self, solids: Iterable[Any], turn: Turn, around: Vec3 | None = None) -> None:
        self.boxes = [_Box(s, turn) for s in solids if all(b >= a for a, b in zip(s.low, s.high))]
        if around is not None:
            self.boxes = [b for b in self.boxes if math.dist(b.middle, around) - b.radius <= FARTHEST_M]
        self._buckets: dict[tuple[int, int], list[_Box]] = {}
        for box in self.boxes:
            x, _y, z = box.middle
            reach = box.radius + 4.0
            for i in range(int((x - reach) // BUCKET_M), int((x + reach) // BUCKET_M) + 1):
                for k in range(int((z - reach) // BUCKET_M), int((z + reach) // BUCKET_M) + 1):
                    self._buckets.setdefault((i, k), []).append(box)

    def near(self, p: Vec3, margin: float) -> bool:
        """Whether an SRV on the ground at this point would be nearer than ``margin`` to one of them, which can be up to 4 meters."""
        return any(box.blocks(p, margin) for box in self._buckets.get((int(p[0] // BUCKET_M), int(p[2] // BUCKET_M)), ()))

    def of(self, place: Vec3, entity: int | None = None) -> _Box | None:
        """The box of a thing. Without its entity the smallest one around its place counts, unless that is a whole building."""
        return min((b for b in self.boxes if b.holds(place, 1.0) and (b.owner == entity or b.radius <= TARGET_M)), key=lambda b: b.radius, default=None)

    def at(self, p: Vec3, margin: float, without: Any = None) -> _Box | None:
        """The one that an SRV at this point would touch."""
        return next((box for box in self._buckets.get((int(p[0] // BUCKET_M), int(p[2] // BUCKET_M)), ()) if box is not without and box.blocks(p, margin)), None)

    def cut(self, a: Vec3, b: Vec3, margin: float = 0.0, without: frozenset | set = frozenset()) -> bool:
        """Whether something is on the straight line between two points."""
        way = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        size = math.hypot(*way)
        return size > 1e-6 and any(box.cuts(a, way, size, margin) for box in self.boxes if box not in without and box.kind != RAMP)
