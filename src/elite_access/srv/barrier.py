"""What stands in the way of the SRV, and when to say so (asked for by the owner on 28 December 2026).

Something large is said from 150 meters on, in the steps that the owner named. A small rock is said only when the SRV would soon be there,
because among rocks there is nearly always one somewhere ahead. All other numbers are our own choices.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from ..ground_map import GroundView
from ..i18n import pick, t
from .raised import Raised
from .terrain import STANDING_MS, clear_side, fall_that_hurts, without_edge
from .walls import Walls

STEPS_M = (150.0, 100.0, 50.0, 20.0)
SOON_S, SOON_LEAST_M = 4.0, 20.0
LARGE_M = 5.0  # half the longer side of something large
SIDE_M = 2.0  # from the middle of the SRV to its side
LOOK_M = 1.0
CLEAR_FOR_M = 60.0  # how much free way makes a side clear
OTHER_M = 12.0  # something this much nearer or farther than expected is another thing
GONE_S = 1.5
WALL, ROCK = 'wall', 'rock'


@dataclass(frozen=True)
class Barrier:
    distance_m: float
    what: str | None  # WALL, ROCK or None for something else
    large: bool


def _first(ground: Raised, walls: Walls, x: float, z: float, dx: float, dz: float, far: float, without: Any = None) -> Barrier | None:
    before = ground.height(x, z)
    at = LOOK_M
    while at <= far:
        here = x + dx * at, z + dz * at
        height = ground.height(*here)
        if height is None or before is None:
            return None
        box = walls.at((here[0], height, here[1]), SIDE_M, without)
        if box is None and height > before and ground.has_step((here[0] - dx * LOOK_M, here[1] - dz * LOOK_M), here, before, height):
            return Barrier(at, WALL, True)  # the side of a platform or a ramp
        if box is not None:
            return Barrier(at, ROCK if box.kind == ROCK else WALL if box.kind is not None else None, max(box.half) >= LARGE_M)
        before, at = height, at + LOOK_M
    return None


def barrier_ahead(view: GroundView, ground: Raised, walls: Walls, without: Any = None) -> Barrier | None:
    """The first thing on the way the SRV rolls, which is behind it in reverse."""
    if abs(view.forward_ms) < STANDING_MS:
        return None
    way = 1.0 if view.forward_ms > 0 else -1.0
    return _first(ground, walls, view.x, view.z, view.dx * way, view.dz * way, STEPS_M[0], without)


def free_side(view: GroundView, ground: Raised, walls: Walls, gravity_g: float | None) -> str | None:
    """The side without anything in the way and without an edge."""
    hurts = fall_that_hurts(gravity_g)
    return clear_side(view, lambda dx, dz: without_edge(view, dx, dz, hurts, CLEAR_FOR_M) and _first(ground, walls, view.x, view.z, dx, dz, CLEAR_FOR_M) is None)


def barrier_line(barrier: Barrier, side: str | None) -> str:
    names = {(WALL, True): pick('벽', 'Wall'), (ROCK, True): pick('큰 바위', 'Large rock'), (ROCK, False): pick('바위', 'Rock')}
    name = names.get((barrier.what, barrier.large)) or pick('장애물', 'Obstacle')
    far = max(5, 5 * round(barrier.distance_m / 5.0))
    if side is None:
        return t('{name}, {far}미터', '{name}, {far} meters', name=name, far=far)
    where = pick('왼쪽', 'left') if side == 'left' else pick('오른쪽', 'right')
    return t('{name}, {far}미터, {side}은 비어 있음', '{name}, {far} meters, clear to the {side}', name=name, far=far, side=where)


class BarrierWatch:
    """Decides when a barrier is said. Each thing is said once at each step."""

    def __init__(self) -> None:
        self._left = math.inf  # the step that was said last
        self._expected: float | None = None
        self._seen_at = -math.inf

    def due(self, barrier: Barrier | None, speed: float, on_route: bool, now: float) -> bool:
        if barrier is None:
            if now - self._seen_at >= GONE_S:
                self._left, self._expected = math.inf, None
            return False
        far = barrier.distance_m
        if self._expected is not None:
            moved = speed * max(0.0, now - self._seen_at)
            if far < self._expected - moved - OTHER_M or far > self._expected - moved + OTHER_M:
                self._left = math.inf
        self._expected, self._seen_at = far, now
        soon = max(SOON_LEAST_M, SOON_S * speed)
        if barrier.large and not on_route:  # a route leads around it, so there it counts only when it is near
            step = min((s for s in STEPS_M if far <= s), default=None)
        else:
            step = soon if far <= soon else None
            if step is not None and self._left < math.inf:
                return False
        if step is None or step >= self._left:
            return False
        self._left = step
        return True
