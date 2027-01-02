"""Finds the way past a planet or star with rings, which are one obstacle together.

A ring is a thin wall. The game threw the owner's ship out of supercruise about 7 kilometers from the middle of the ring of Dromi 1
(2026-12-24). A ship that entered supercruise inside a ring could leave it in any direction, once through the middle and once flat along
the ring. A resource site in the ring of Matet 1 was reached at a slant of 4 degrees, and the ship was still 94 kilometers above the
ring when the site was 1.2 megameters away. So a ring may not be crossed on the way, a destination inside it needs a slant, and a ship
inside it is free to go.

The way is planned in the ring's own axes, where the planet and the ring stand still while the ship turns. A few dozen points around
them are joined wherever a straight line is free, and the shortest way over at most two of them wins. All margins are our own choices.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from ..vectors import dot

Vec = tuple[float, float, float]

SLAB_SHARE, SLAB_LEAST_M, SLAB_MOST_M = 0.01, 50_000.0, 1_000_000.0  # how far to stay from the middle of a ring, by its outer radius
OUTSIDE, INSIDE = 1.05, 0.97   # the edges, a little wider than they are
GOAL_SLAB_M = 25_000.0         # the same for the last part of the way to a destination in the ring
INSIDE_M = 15_000.0            # a ship this close to the middle is inside the ring already
# Least slant towards a destination in the ring, and the one that ends the guidance. On 2026-12-28 Supercruise Assist came in to
# Aldrich Station at 1.3 to 1.0 degrees and arrived. With 0.8 more simulated ships were lost than with 2.0, with 1.0 none.
SLANT_DEG, SLANT_LEADING_DEG = 1.0, 2.0
LEADING = 1.25                 # all distances are this much larger until the way is called clear
LEAVE_DEG = 30.0               # how steeply to leave the planet when the ship is too close to it
DISTANCE_DOUBT = 0.01          # the compass is off by some tenths of a degree (measured 2026-12-26), so the end of the way is not certain
ARRIVED = 0.3                  # a point counts as reached from this share of its height on
OTHER_GOAL = 0.15              # no turn makes the destination seem to move by this share of its distance
STILL_S, FORGET_AFTER_S = 2.5, 4.0  # over how long the place of the destination is averaged, and when the average is dropped
SEEN_FROM = 4.0                # a ring counts from this many of its outer radii on
KEEP_WAY = 0.93                # another way must be this much shorter to be taken instead
PLAN_EVERY_S = 0.4
CLEAR_FOR_S = 1.0              # the way has to be free this long before the guidance ends


@dataclass(frozen=True)
class Ring:
    number: int
    name: str | None
    inner_m: float
    outer_m: float
    normal: Vec  # as seen from the ship: right, forward, up
    axis: Vec    # any fixed direction in the ring

    @property
    def slab_m(self) -> float:
        return min(SLAB_MOST_M, max(SLAB_LEAST_M, SLAB_SHARE * self.outer_m))


def _away_from(p: Vec, q: Vec) -> float:
    return math.dist(p, q)


def _hits_ball(p: Vec, q: Vec, radius: float) -> bool:
    """Whether the way from p to q comes closer to the middle than the radius. A way that only leads out of it is free."""
    d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
    length2 = dot(d, d)
    if length2 <= 0.0:
        return False
    along = -dot(p, d) / length2
    if dot(p, p) < radius * radius:  # already inside: only a steep way out counts as free
        return dot(p, d) < math.sin(math.radians(LEAVE_DEG)) * math.sqrt(dot(p, p) * length2)
    if along <= 0.0:
        return False
    along = min(1.0, along)
    near = (p[0] + d[0] * along, p[1] + d[1] * along, p[2] + d[2] * along)
    return dot(near, near) < radius * radius


def _hits_ring(p: Vec, q: Vec, inner: float, outer: float, slab: float, free_end_m: float = 0.0) -> bool:
    """Whether the way from p to q touches the ring. The second number of a place is its height above the ring."""
    d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
    length = math.sqrt(dot(d, d))
    if length <= 0.0:
        return False
    start, end = 0.0, 1.0 - min(1.0, free_end_m / length)
    if abs(p[1]) < slab and inner < math.hypot(p[0], p[2]) < outer:
        return abs(p[1]) > INSIDE_M and p[1] * d[1] < 0.0 and end > 0.0  # inside it or on the way out is free, back into it is not
    if abs(d[1]) < 1e-9:
        if abs(p[1]) >= slab:
            return False
    else:
        a, b = sorted(((-slab - p[1]) / d[1], (slab - p[1]) / d[1]))
        start, end = max(start, a), min(end, b)
    if start >= end:
        return False
    a2, b2, c2 = d[0] ** 2 + d[2] ** 2, p[0] * d[0] + p[2] * d[2], p[0] ** 2 + p[2] ** 2
    at = lambda t: a2 * t * t + 2.0 * b2 * t + c2
    nearest = min(end, max(start, -b2 / a2)) if a2 > 0.0 else start
    return at(nearest) < outer * outer and max(at(start), at(end)) > inner * inner


class RingGuide:
    """Follows one way past one planet or star with rings. The caller holds its lock."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.leading = False
        self.label: Ring | None = None  # the ring that began the guidance, or None when it was the planet
        self._aim: Vec | None = None
        self._aim_index: int | None = None
        self._clear_since: float | None = None
        self._planned_at = self._goal_at = -math.inf
        self._goal: Vec | None = None
        self._goal_weight = 0.0
        self._axes: tuple[Vec, Vec] | None = None
        self._shape: tuple | None = None
        self._points: list[Vec] = []
        self._joined: list[list[tuple[int, float]]] = []

    @staticmethod
    def blocks(rings: tuple[Ring, ...], down: Vec, centre_m: float, target: Vec, distance_m: float, *, wider: float = 1.0) -> Ring | None:
        """The ring that a straight way to the destination would touch."""
        for ring in rings:
            ship, goal = RingGuide._places(ring, down, centre_m, target, distance_m)
            if _hits_ring(ship, goal, *RingGuide._limits(ring, wider, goal, distance_m), RingGuide._free_end(ring, goal, distance_m, wider)):
                return ring
        return None

    @staticmethod
    def hidden(ball_m: float, down: Vec, centre_m: float, target: Vec, distance_m: float) -> bool:
        """Whether a straight way comes closer to the middle of the planet than ``ball_m``."""
        ship = tuple(-centre_m * x for x in down)
        return _hits_ball(ship, tuple(p + distance_m * x for p, x in zip(ship, target)), ball_m)

    @staticmethod
    def _limits(ring: Ring, wider: float, goal: Vec | None = None, distance_m: float = 0.0) -> tuple[float, float, float]:
        slab = GOAL_SLAB_M if goal is not None and RingGuide._inside(ring, goal, distance_m) else ring.slab_m
        return ring.inner_m * (1.0 - (1.0 - INSIDE) * wider), ring.outer_m * (1.0 + (OUTSIDE - 1.0) * wider), slab * wider

    @staticmethod
    def _inside(ring: Ring, goal: Vec, distance_m: float) -> bool:
        return abs(goal[1]) <= ring.slab_m + DISTANCE_DOUBT * distance_m and ring.inner_m * INSIDE < math.hypot(goal[0], goal[2]) < ring.outer_m * OUTSIDE

    @staticmethod
    def _free_end(ring: Ring, goal: Vec, distance_m: float, wider: float) -> float:
        """How much of the end of the way may touch the ring. A destination inside it is reached at a slant."""
        if not RingGuide._inside(ring, goal, distance_m):
            return DISTANCE_DOUBT * distance_m
        slant = math.radians(SLANT_DEG if wider <= 1.0 else SLANT_LEADING_DEG)
        return max((GOAL_SLAB_M * wider + abs(goal[1])) / math.sin(slant), DISTANCE_DOUBT * distance_m)

    @staticmethod
    def _places(ring: Ring, down: Vec, centre_m: float, target: Vec, distance_m: float) -> tuple[Vec, Vec]:
        """The ship and the destination, counted from the planet along the ring's axis, its normal and the third direction."""
        n, a = ring.normal, ring.axis
        third = (n[1] * a[2] - n[2] * a[1], n[2] * a[0] - n[0] * a[2], n[0] * a[1] - n[1] * a[0])
        ship = tuple(-centre_m * dot(down, w) for w in (a, n, third))
        goal = tuple(s + distance_m * dot(target, w) for s, w in zip(ship, (a, n, third)))
        return ship, goal

    def _steady(self, goal: Vec, distance_m: float, axes: tuple[Vec, Vec], now: float) -> Vec:
        """The destination stands still beside the ring. The compass and the scanner are read a moment apart, so in a turn it seems
        to move, and such a reading counts little. One from nearby counts more, because the same error in the angle is a smaller one
        in meters."""
        passed, self._goal_at = now - self._goal_at, now
        if self._goal is None or passed > FORGET_AFTER_S:
            self._goal, self._goal_weight = None, 0.0
        turned = max((math.degrees(math.dist(a, b)) for a, b in zip(axes, self._axes or axes)), default=0.0) / max(0.05, passed)
        self._axes = axes
        weight = 1.0 / max(1.0, distance_m) ** 2 / (1.0 + turned * turned)
        kept = self._goal_weight * math.exp(-max(0.0, passed) / STILL_S) if self._goal is not None else 0.0
        kept = min(kept, 12.0 / max(1.0, distance_m) ** 2)  # readings from nearby may not outweigh everything that comes later
        if self._goal is not None and math.dist(goal, self._goal) > OTHER_GOAL * distance_m:
            kept = 0.0  # another destination, perhaps with the same name
        old = self._goal or goal
        self._goal_weight = kept + weight
        self._goal = tuple((o * kept + g * weight) / (kept + weight) for o, g in zip(old, goal))
        return self._goal

    def _learn_shape(self, radius: float, ball: float, rings: tuple[Ring, ...]) -> None:
        shape = (round(radius), round(ball), tuple((r.number, round(r.inner_m), round(r.outer_m)) for r in rings))
        if shape == self._shape:
            return
        self._shape, self._aim, self._aim_index = shape, None, None
        outer = max(r.outer_m for r in rings) * OUTSIDE
        points: list[Vec] = [(0.0, side * 1.6 * ball, 0.0) for side in (1.0, -1.0)]
        for count, across, heights in ((12, 1.12 * outer, (0.0, 0.25 * outer, -0.25 * outer)), (6, 1.1 * ball, (1.1 * ball, -1.1 * ball)),
                                       (8, 0.6 * outer, (0.35 * outer, -0.35 * outer))):
            for height in heights:
                for k in range(count):
                    turn = math.tau * (k + 0.5) / count
                    place = (across * math.cos(turn), height, across * math.sin(turn))
                    if dot(place, place) > (1.15 * ball) ** 2:
                        points.append(place)
        self._points, self._joined = points, []
        for i, p in enumerate(points):
            self._joined.append([(j, _away_from(p, q)) for j, q in enumerate(points) if i != j and self._free(p, q, ball, rings)])

    @staticmethod
    def _free(p: Vec, q: Vec, ball: float, rings: tuple[Ring, ...], end_m: float | None = None, wider: float = LEADING) -> bool:
        if _hits_ball(p, q, ball):
            return False
        for r in rings:
            to_goal = end_m is not None  # q is the destination
            limits = RingGuide._limits(r, wider, q, 0.0) if to_goal else RingGuide._limits(r, wider)
            if _hits_ring(p, q, *limits, max(end_m, RingGuide._free_end(r, q, 0.0, wider)) if to_goal else 0.0):
                return False
        return True

    def step(self, rings: tuple[Ring, ...], radius: float, closest_pass: float, down: Vec, centre_m: float, target: Vec, distance_m: float,
             now: float) -> tuple[str, Vec]:
        """``direct`` or where to fly instead, as seen from the ship."""
        first = rings[0]  # the rings of one planet lie in one plane
        ship, goal = self._places(first, down, centre_m, target, distance_m)
        goal = self._steady(goal, distance_m, (first.normal, first.axis), now)
        way = tuple(q - p for p, q in zip(ship, goal))
        distance_m = math.sqrt(dot(way, way)) or 1.0
        wider = LEADING if self.leading else 1.0
        ball = closest_pass * radius
        goal_height = math.sqrt(dot(goal, goal))
        ball_here = min(ball * (1.0 + 0.2 * (wider - 1.0)), max(radius, 0.97 * goal_height))  # a station can be in a low orbit
        ring = next((r for r in rings if _hits_ring(
            ship, goal, *self._limits(r, wider, goal, distance_m), self._free_end(r, goal, distance_m, wider))), None)
        behind = _hits_ball(ship, goal, ball_here)
        clear = ring is None and not behind
        self._clear_since = None if not clear else now if self._clear_since is None else self._clear_since
        if clear and (not self.leading or now - self._clear_since >= CLEAR_FOR_S):
            self.leading, self._aim, self._aim_index = False, None, None
            return 'direct', target
        if not self.leading:
            self.leading, self.label, self._planned_at = True, ring if not _hits_ball(ship, goal, radius) else None, -math.inf
        self._learn_shape(radius, ball, rings)
        if now - self._planned_at >= PLAN_EVERY_S or self._aim is None:
            self._planned_at = now
            self._plan(ship, goal, ball, rings, DISTANCE_DOUBT * distance_m)
        aim = self._aim or (ship[0], ship[1] + math.copysign(radius, ship[1]), ship[2])
        way = tuple(q - p for p, q in zip(ship, aim))
        size = math.sqrt(dot(way, way)) or 1.0
        n, a = first.normal, first.axis
        third = (n[1] * a[2] - n[2] * a[1], n[2] * a[0] - n[0] * a[2], n[0] * a[1] - n[1] * a[0])
        vector = tuple((way[0] * a[i] + way[1] * n[i] + way[2] * third[i]) / size for i in range(3))
        return 'away' if centre_m < 1.05 * ball else 'around', vector

    def _plan(self, ship: Vec, goal: Vec, ball: float, rings: tuple[Ring, ...], doubt_m: float) -> None:
        """The shortest free way over one or two points. Without one, the point that leads farthest from everything."""
        points = self._points
        ball_goal = min(ball, 0.97 * math.sqrt(dot(goal, goal)))
        last = [_away_from(p, goal) if self._free(p, goal, ball_goal, rings, doubt_m) else math.inf for p in points]
        reached = self._aim_index if self._aim is not None and _away_from(ship, self._aim) < ARRIVED * math.sqrt(dot(self._aim, self._aim)) else None
        best, chosen = math.inf, None
        # At a point the next one is seen a little later than planned when the ship cut the corner, so it need not be quite as free.
        for skip, near_ball, wider in ((reached, ball, 1.0), (reached, 0.93 * ball, 0.8), (None, ball, 1.0)):
            for i, p in enumerate(points):
                if i == skip or _away_from(ship, p) < 1.0 or not self._free(ship, p, near_ball, rings, wider=wider):
                    continue
                rest = min(last[i], min((length + last[j] for j, length in self._joined[i] if j != skip), default=math.inf))
                cost = (_away_from(ship, p) + rest) * (KEEP_WAY if i == self._aim_index else 1.0)
                if cost < best:
                    best, chosen = cost, i
            if chosen is not None or reached is None:
                break
        if chosen is not None:
            self._aim_index, self._aim = chosen, points[chosen]
            return
        self._aim_index = None
        height = math.sqrt(dot(ship, ship)) or 1.0  # out of a tight corner: away from the planet and from the ring at once
        up = 1.0 if ship[1] >= 0.0 else -1.0
        self._aim = tuple(s + 3.0 * ball * (s / height + (up if k == 1 else 0.0)) for k, s in enumerate(ship))
