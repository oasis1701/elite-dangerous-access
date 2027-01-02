"""Platforms and the ramps up to them as ground to drive on.

Measured in the settlement of the SRV training (27 and 28 December 2026). The numbers are in ``walls``. Nobody had driven there when this was
written.
"""
from __future__ import annotations

import math
from typing import Any

from .walls import PLATFORM, RAMP, Walls

STEP_M, STEP_EACH_M = 0.25, 0.17  # our own choice: a higher step onto such a surface or off it, for a way of some meters, is a wall. A ramp rises 0.16


class Raised:
    """The ground with these surfaces on it. It answers like the field of the ground."""

    def __init__(self, field: Any, walls: Walls) -> None:
        self.field = field
        self.boxes = [b for b in walls.boxes if b.kind in (RAMP, PLATFORM)]

    def surface(self, x: float, z: float) -> float | None:
        """The height of the highest one at this point."""
        found = [h for b in self.boxes if (h := b.surface(x, z)) is not None]
        return max(found) if found else None

    def height(self, x: float, z: float) -> float | None:
        ground = self.field.height(x, z)
        surface = self.surface(x, z) if self.boxes else None
        return ground if surface is None else surface if ground is None else max(ground, surface)

    def has_step(self, a: tuple[float, float], b: tuple[float, float], from_y: float, to_y: float) -> bool:
        """Whether the side of a ramp or a platform is between two points."""
        return bool(self.boxes) and abs(to_y - from_y) > STEP_M + STEP_EACH_M * math.dist(a, b) and (self.surface(*a) is not None or self.surface(*b) is not None)

    def carries(self, x: float, y: float, z: float) -> bool:
        """Whether something at this height stands on such a surface and not on the ground."""
        surface = self.surface(x, z) if self.boxes else None
        ground = self.field.height(x, z)
        return surface is not None and (ground is None or surface > ground + 0.3) and abs(y - surface - 2.3) < 1.5

