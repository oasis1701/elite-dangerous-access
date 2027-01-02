"""What the ground ahead of the SRV means for the driver: its slope, edges, and the side that leads around an edge."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Iterator

from ..ground_map import GroundView

STEP_M = 2.0  # our own choice, one cell of the height field
SLOPE_S, SLOPE_LEAST_M, SLOPE_MOST_M = 3.0, 12.0, 150.0  # our own choice: the slope is the mean over the next three seconds
EDGE_S, EDGE_LEAST_M = 4.0, 35.0  # our own choice of how far ahead an edge is looked for
EDGE_DEG = 35.0  # our own choice. The owner drove down 30 degrees without trouble at 0.10 G
FALL_ON_M = 30.0  # our own choice of how far past that the end of a fall is followed
HARD_LANDING_MS = 8.0  # our own choice. Landings at 11 and 14 meters per second cost 1 percent of the hull, one at 5 none
STANDING_MS = 0.5
CLEAR_M = 150.0  # our own choice of how much ground without an edge makes a side clear
TURN_DEG, MOST_TURN_DEG = 10, 90
_STEEP_M = STEP_M * math.tan(math.radians(EDGE_DEG))


@dataclass(frozen=True)
class Edge:
    distance_m: float
    fall_m: float
    side: str | None  # 'left' or 'right' of the driver, None when neither is clear


def slope_ahead(view: GroundView) -> float | None:
    """The mean slope in front of the nose in degrees, above 0 for a climb. None where the ground is not known."""
    far = min(SLOPE_MOST_M, max(SLOPE_LEAST_M, SLOPE_S * abs(view.forward_ms)))
    here = view.field.height(view.x, view.z)
    there = view.field.height(view.x + view.dx * far, view.z + view.dz * far)
    return None if here is None or there is None else math.degrees(math.atan2(there - here, far))


def fall_that_hurts(gravity_g: float | None) -> float:
    """From how many meters the SRV lands hard. In the air it is pulled by the mean of the planet's gravity and 1 G."""
    pull = 9.81 * ((1.0 if gravity_g is None else gravity_g) + 1.0) / 2.0
    return HARD_LANDING_MS ** 2 / (2.0 * pull)


def edges(field, x: float, z: float, dx: float, dz: float, far: float, hurts: float) -> Iterator[tuple[float, float]]:
    """Each edge on a straight way as its distance and how far it goes down. The way ends where the ground is not known."""
    before, start, fell, at = field.height(x, z), 0.0, 0.0, 0.0
    while before is not None and (at < far or fell > 0.0) and at < far + FALL_ON_M:
        at += STEP_M
        height = field.height(x + dx * at, z + dz * at)
        if height is not None and before - height > _STEEP_M:
            if fell == 0.0:
                start = at - STEP_M
            fell += before - height
        elif fell > 0.0:
            if fell >= hurts:
                yield start, fell
            fell = 0.0
        before = height
    if fell >= hurts:
        yield start, fell


def edge_ahead(view: GroundView, gravity_g: float | None) -> Edge | None:
    """The first edge on the way the SRV rolls, which is behind it in reverse."""
    speed = abs(view.forward_ms)
    if speed < STANDING_MS:
        return None
    ahead = 1.0 if view.forward_ms > 0 else -1.0
    dx, dz, hurts = view.dx * ahead, view.dz * ahead, fall_that_hurts(gravity_g)
    found = next(edges(view.field, view.x, view.z, dx, dz, max(EDGE_LEAST_M, EDGE_S * speed) + STEP_M / 2, hurts), None)
    return None if found is None else Edge(*found, clear_side(view, lambda x, z: without_edge(view, x, z, hurts)))


def clear_side(view: GroundView, is_free: Callable[[float, float], bool]) -> str | None:
    """'left' or 'right' of the driver, whichever needs the smaller turn. None when neither is free."""
    ahead = 1.0 if view.forward_ms > 0 else -1.0
    dx, dz = view.dx * ahead, view.dz * ahead
    for turn in range(TURN_DEG, MOST_TURN_DEG + 1, TURN_DEG):
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        for to_right in (-1.0, 1.0):  # of the way it rolls. The right of a direction (dx, dz) is (dz, -dx)
            if is_free(dx * c + dz * s * to_right, dz * c - dx * s * to_right):
                return 'right' if to_right * ahead > 0 else 'left'
    return None


def without_edge(view: GroundView, dx: float, dz: float, hurts: float, far: float = CLEAR_M) -> bool:
    """Whether the ground is known that far and has no edge."""
    steps = range(int(far / STEP_M) + 1)
    if any(view.field.height(view.x + dx * STEP_M * i, view.z + dz * STEP_M * i) is None for i in steps):
        return False
    return next(edges(view.field, view.x, view.z, dx, dz, far, hurts), None) is None
