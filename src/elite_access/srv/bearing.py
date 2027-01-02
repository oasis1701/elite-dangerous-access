"""Directions for a driver, who can only turn left and right."""
from __future__ import annotations

from dataclasses import replace
import math
from typing import Any

from ..fine_aim import SignalDirection, View, direction_for_beacon
from ..vectors import Vec3, cross, dot
from ..ground_map import Pose

TIGHTEST_DEG, WIDEST_DEG = 1.0, 4.0  # our own choice of how exactly the turret has to point before the beacon says so


def level_snapshot(snapshot: Any) -> Any:
    """The same compass reading without its height."""
    if snapshot is None or not getattr(snapshot, 'active', False):
        return snapshot
    side = math.radians(snapshot.azimuth_deg)
    return replace(snapshot, vector=(round(math.sin(side), 4), round(math.cos(side), 4), 0.0), elevation_deg=0.0,
                   off_axis_deg=abs(snapshot.azimuth_deg), in_front=abs(snapshot.azimuth_deg) < 90.0)


def level_bearing(vector: Vec3, pose: Pose) -> float | None:
    """How far to the side a direction is for the driver, in degrees and right above 0. ``vector`` counts right, forward and up of the
    SRV, which leans. None for a direction straight up or down, and for an SRV on its nose."""
    way = tuple(a - b for a, b in zip(pose.at(vector, 1.0), pose.position))
    rise = dot(pose.nose, pose.up)
    ahead = tuple(n - rise * u for n, u in zip(pose.nose, pose.up))
    right = cross(pose.up, ahead)
    x, y = dot(way, right), dot(way, ahead)
    return math.degrees(math.atan2(x, y)) if math.hypot(x, y) > 1e-3 else None


def turret_direction(pose: Pose, target: Vec3, half_m: float) -> SignalDirection | None:
    """Where a target is as seen along the gun, for the beacon. ``half_m`` is how far the target reaches to each side of the point."""
    if pose.gun is None:
        return None
    at, aim = pose.gun
    way = tuple(b - a for a, b in zip(at, target))
    far, right = math.hypot(*way), cross(pose.up, aim)
    side = math.hypot(*right)
    if far < 1.0 or side < 1e-3:
        return None
    right = tuple(c / side for c in right)
    centred = min(WIDEST_DEG, max(TIGHTEST_DEG, math.degrees(math.atan2(0.6 * half_m, far))))
    return direction_for_beacon(View(right, cross(aim, right), aim), tuple(c / far for c in way), centred, 1.5 * centred, 1.5)
