"""Looking for ground that is flat enough to land on. Plain functions of numbers."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import time
from typing import Iterable, Sequence

from ..ground_map import HeightField
from .square import FLAT_DEG, Square

STEP_M, FINE_M = 4.0, 200.0  # our own choice. The places are this far apart up to 200 meters, where rocks leave only small gaps, and twice as far beyond
DRIFT = 1  # step. The ground has to be flat too when the ship is this far off. The first pilot stayed within 5 meters
CLEAR_M = 3.0  # what the mod calls over the place, so no rock may be nearer to the ship
TURNS_FROM_M = 25.0  # the ship arrives with its nose towards a place that is farther away than this
_CELL_M = 40.0
FARTHEST_M = 1000.0  # our own choice. The grids around the ship reach a little farther
REST_EVERY = 200  # slopes. Python runs one thread at a time, and in one go the search held up all readings of the game for a second
REST_S = 0.001
BAND_M = 100.0
SKIP_M = 25.0  # our own choice: this near to a place that was offered, it is the same place


Ball = tuple[float, float, float]  # x and z of a rock in the coordinates of the grids, and its radius


@dataclass(frozen=True)
class Spot:
    x: float  # in the coordinates of the grids
    z: float
    slope_deg: float
    height: float


@lru_cache(maxsize=1)
def _places() -> tuple[tuple[float, int, int], ...]:
    """The places to look at, the nearest first."""
    most = int(FARTHEST_M / STEP_M)
    steps = range(-most, most + 1)
    return tuple(sorted((far, i, k) for i in steps for k in steps
                        if (far := STEP_M * math.hypot(i, k)) <= FINE_M or (far <= FARTHEST_M and not i % 2 and not k % 2)))


def is_clear(rocks: Iterable[Ball], x: float, z: float, dx: float, dz: float, square: Square, room_m: float = CLEAR_M) -> bool:
    """Whether no rock reaches under the ship when it is over this place, with some room for drifting."""
    for rx, rz, radius in rocks:
        right, ahead = (rx - x) * dz - (rz - z) * dx, (rx - x) * dx + (rz - z) * dz
        if math.hypot(max(0.0, abs(right) - square.width_m / 2.0), max(0.0, abs(ahead) - square.length_m / 2.0)) < radius + room_m:
            return False
    return True


def slope_at(field: HeightField, x: float, z: float, dx: float, dz: float, square: Square) -> float | None:
    """The slope of the plane that the game lays through the four corners of the square. ``dx`` and ``dz`` are the level way of the nose."""
    along, across = square.length_m / 2.0, square.width_m / 2.0
    ax, az, rx, rz = dx * along, dz * along, dz * across, -dx * across  # the right of a direction (dx, dz) is (dz, -dx)
    corners = [field.height(x + a * ax + r * rx, z + a * az + r * rz) for a, r in ((1, -1), (1, 1), (-1, -1), (-1, 1))]
    if None in corners:
        return None
    front_left, front_right, back_left, back_right = corners
    ahead = (front_left + front_right - back_left - back_right) / (2.0 * square.length_m)
    aside = (front_right + back_right - front_left - back_left) / (2.0 * square.width_m)
    return math.degrees(math.atan(math.hypot(ahead, aside)))


def find_flat(field: HeightField, x: float, z: float, dx: float, dz: float, square: Square,
              skip: Sequence[tuple[float, float]] = (), rocks: Sequence[Ball] = ()) -> tuple[Spot | None, float]:
    """The nearest place without rocks that is flat, also when the ship drifts a few meters in any direction, and how far most of the ground is known.

    It takes up to two seconds, so it belongs on a thread of its own."""
    known: dict[tuple[int, int], float | None] = {}
    cells: dict[tuple[int, int], list[Ball]] = {}
    reach = max((rock[2] for rock in rocks), default=0.0) + CLEAR_M + math.hypot(square.width_m, square.length_m) / 2.0
    around = range(-math.ceil(reach / _CELL_M), math.ceil(reach / _CELL_M) + 1)
    for rock in rocks:
        cells.setdefault((int(rock[0] // _CELL_M), int(rock[1] // _CELL_M)), []).append(rock)
    bands: dict[int, list[int]] = {}  # for each hundred meters, how many places there are and how many of them are known

    def slope(i: int, k: int) -> float | None:
        if (i, k) not in known:
            if len(known) % REST_EVERY == REST_EVERY - 1:
                time.sleep(REST_S)
            known[i, k] = slope_at(field, x + i * STEP_M, z + k * STEP_M, dx, dz, square)
        return known[i, k]

    def is_flat(i: int, k: int) -> bool:
        found = slope(i, k)
        return found is not None and found <= FLAT_DEG

    def without_rocks(at_x: float, at_z: float, far: float) -> bool:
        way_x, way_z = ((at_x - x) / far, (at_z - z) / far) if far > TURNS_FROM_M else (dx, dz)
        i, k = int(at_x // _CELL_M), int(at_z // _CELL_M)
        return is_clear((rock for a in around for b in around for rock in cells.get((i + a, k + b), ())), at_x, at_z, way_x, way_z, square)

    for far, i, k in _places():
        own = slope(i, k)
        band = bands.setdefault(int(far // BAND_M), [0, 0])
        band[0] += 1
        if own is None:
            continue
        band[1] += 1
        at_x, at_z = x + i * STEP_M, z + k * STEP_M
        if own > FLAT_DEG or any(math.hypot(at_x - sx, at_z - sz) < SKIP_M for sx, sz in skip):
            continue
        height = field.height(at_x, at_z)
        if height is not None and all(is_flat(i + a, k + b) for a in (-DRIFT, 0, DRIFT) for b in (-DRIFT, 0, DRIFT)) and without_rocks(at_x, at_z, far):
            return Spot(at_x, at_z, own, height), far
    whole = 0
    while whole in bands and whole * BAND_M < FARTHEST_M and 2 * bands[whole][1] > bands[whole][0]:
        whole += 1
    return None, whole * BAND_M
