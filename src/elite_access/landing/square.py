"""What the game knows about the ship over the ground."""
from __future__ import annotations

from dataclasses import dataclass

from ..ground_map import Pose
from ..i18n import pick, t
from ..vectors import Vec3

FLAT_DEG = 8.0  # our own choice of what to lead the pilot to. Ground of 3.9 and 8.9 degrees took the ship
TOO_STEEP_DEG = 10.0  # our own choice between 8.9 degrees and 13.9, where the game refused the ship. Its own limit is 20


@dataclass(frozen=True)
class Square:
    """The level square below the ship at whose four corners the game measures the ground. It is as large as the ship needs."""

    right_m: float  # where its middle is, as seen from the ship
    ahead_m: float
    width_m: float
    length_m: float


@dataclass(frozen=True)
class Footing:
    """The ground right below, as the game measured it with the landing gear down."""

    slope_deg: float
    lowest_m: float  # from the lowest-hanging corner of the square straight down to the ground. 0 when that corner is in the ground
    suitable: bool


@dataclass(frozen=True)
class Rock:
    """Something solid to keep clear of, taken as a ball. Rocks sit about half in the ground."""

    middle: Vec3  # in the coordinates of the ship's position
    radius: float


@dataclass(frozen=True)
class LandingReading:
    pose: Pose
    right: Vec3  # level, whichever way the ship leans
    ahead: Vec3
    square: Square | None  # None before the first measurement near the ground
    footing: Footing | None
    rocks: tuple[Rock, ...] | None = None  # only in some readings, because they stand still


def slope_text(slope_deg: float) -> str:
    degrees = round(slope_deg)
    if degrees < 1:
        return pick('평평한 지면', 'level ground')
    return t('경사 {n}도', 'slope {n} degree' if degrees == 1 else 'slope {n} degrees', n=degrees)
