"""Nose and tilt against the ground, worked out from where the scanner shows the planet.

The game shows its own angle scale only in orbital cruise and lower. The scanner shows the direction of the
planet's centre much farther out. This is our own calculation, because no value of the game was found for it.
On the take-off of 2026-12-23 it matched the game's scale: within 1 degree for the nose, and for the tilt
except while the ship was rolling between the two readings.
"""
from __future__ import annotations

import math
from typing import Any

SCANNER_FRESH_S = 1.0
TILT_CLEAR_DEG = 70.0  # our own choice: with the nose steeper than this, a small turn changes the tilt completely


def attitude_from_scanner(radar: Any) -> tuple[float, float | None] | None:
    """Nose above (+) or below (-) the horizon, and tilt to the right (+) or left (-). Tilt is None if it is not clear."""
    if radar is None or not getattr(radar, 'visible', False):
        return None
    best = None
    for body in getattr(radar, 'spheres', ()) or ():
        if getattr(body, 'is_hazard', False):
            continue
        right, up, forward = float(body.x), float(body.y), float(body.z)
        far = math.sqrt(right * right + up * up + forward * forward)
        if not math.isfinite(far) or far < 1e-3:
            continue
        looks = float(body.radius) / far  # the planet that fills the most of the sky
        if best is None or looks > best[0]:
            best = looks, right / far, up / far, forward / far
    if best is None:
        return None
    _looks, right, up, forward = best
    pitch = -math.degrees(math.asin(max(-1.0, min(1.0, forward))))
    if abs(pitch) > TILT_CLEAR_DEG:
        return round(pitch, 2), None
    return round(pitch, 2), round(math.degrees(math.atan2(right, -up)), 2)
