"""Where a ship can scoop fuel from a star, by the game's own rule.

The game stops a ship that comes closer to a star than STOPS_AT_RADII times its radius plus STOPS_AT_MORE_M. The numbers are in the
game's data, and its code uses them for every star that can be scooped (build 4.5.0.2, found on 31 December 2026):

  Star             Radius           By the rule      Seen in the game
  Orna             118,456,600 m    169,067,865 m    169,067,776 m, where it stopped the ship
  Alpha Fornacis   947.7 Mm         1,083.1 Mm       1,083.0 Mm, worked out from the closeness that the game keeps for the ship
  RBS 742          347,983,456 m    422,052,365 m    422.4 Mm, in the same way

That distance is also the measure for scooping. The scoop of the owner's Cobra began at 1.5 times of it and would have been fastest at 1.1.
"""
from __future__ import annotations

import math

STOPS_AT_RADII, STOPS_AT_MORE_M = 1.1022, 38_505_000.0

# All of these are shares of the distance at which the game stops the ship.
SCOOPS_BELOW = 1.5
GOOD_BELOW = 1.4   # our own choice: a quarter of the highest speed
PASS_AT = 1.3      # our own choice: the middle of the zone, half of the highest speed
TURN_BACK_AT = 1.15  # our own choice: this close, the way leads straight out

Vec3 = tuple[float, float, float]


def stops_at_m(radius_m: float) -> float:
    return STOPS_AT_RADII * radius_m + STOPS_AT_MORE_M


def closeness(radius_m: float, distance_m: float) -> float:
    """The distance to the middle of the star as a share of the one at which the game stops the ship."""
    return distance_m / stops_at_m(radius_m)


def way_past(star: Vec3, share: float) -> Vec3:
    """Where to fly so that the ship passes the star in the middle of the zone. Both are right, up and forward of the ship.

    The way leads past on the side that the nose is on already, so that following it needs the shortest turn.
    """
    off = (math.asin(PASS_AT / share) if share >= PASS_AT
           else math.pi / 2 * (1.0 + min(1.0, (PASS_AT - share) / (PASS_AT - TURN_BACK_AT))))
    for side in ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)):  # the nose, or straight up when that points at the star or away from it
        along = sum(a * b for a, b in zip(side, star))
        rest = tuple(a - along * b for a, b in zip(side, star))
        size = math.hypot(*rest)
        if size > 0.02:
            break
    return tuple(math.cos(off) * a + math.sin(off) * b / size for a, b in zip(star, rest))
