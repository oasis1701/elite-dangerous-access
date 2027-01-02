"""Aiming a camera or a gun by the sounds of the beacon, where the beacon's normal zones are too wide."""
from __future__ import annotations

from dataclasses import dataclass
import math

from .spatial_beacon import ALIGN_ENTER_DEG, ALIGN_EXIT_DEG
from .vectors import Vec3, dot

WIDE_ZOOM = 1.5             # below this it is the wide view


@dataclass(frozen=True)
class View:
    """Where a camera or a gun points."""

    right: Vec3
    up: Vec3
    forward: Vec3
    zoom: float = 1.0

    @property
    def wide(self) -> bool:
        return self.zoom < WIDE_ZOOM

    def local(self, direction: Vec3) -> Vec3:
        """Right, up and forward parts as the screen shows them."""
        x, y, z = (dot(direction, axis) for axis in (self.right, self.up, self.forward))
        x, y = x * self.zoom, y * self.zoom
        size = math.sqrt(x * x + y * y + z * z) or 1.0
        return x / size, y / size, z / size

    def off_axis_deg(self, direction: Vec3) -> float:
        x, y, z = self.local(direction)
        return math.degrees(math.atan2(math.hypot(x, y), z))


@dataclass(frozen=True)
class SignalDirection:
    """What the beacon needs, in the shape of a compass reading."""

    vector: Vec3            # right, forward, up
    elevation_deg: float
    off_axis_deg: float
    in_front: bool = True
    active: bool = True


def stretched(deg: float, centred_deg: float, off_centre_deg: float, scale: float) -> float:
    """Stretch an angle so that the beacon chimes within ``centred_deg`` and lets go at ``off_centre_deg``."""
    if deg <= centred_deg:
        return deg * ALIGN_ENTER_DEG / centred_deg
    if deg <= off_centre_deg:
        share = (deg - centred_deg) / (off_centre_deg - centred_deg)
        return ALIGN_ENTER_DEG + share * (ALIGN_EXIT_DEG - ALIGN_ENTER_DEG)
    return ALIGN_EXIT_DEG + (deg - off_centre_deg) * scale


def direction_for_beacon(view: View, direction: Vec3, centred_deg: float, off_centre_deg: float, scale: float) -> SignalDirection:
    x, y, z = view.local(direction)
    height = math.degrees(math.atan2(y, math.hypot(x, z)))
    return SignalDirection((x, max(0.0, z), y), math.copysign(min(85.0, stretched(abs(height), centred_deg, off_centre_deg, scale)), height),
                           min(stretched(view.off_axis_deg(direction), centred_deg, off_centre_deg, scale), 180.0))
