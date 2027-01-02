"""Where the cargo scoop of the player's own ship sits, read from the game's memory. Read-only. All places are for 4.5.0.2.

Every ship has a ``CargoHatchComponent``. +0x198 of it leads to the ship, with the ship's entity at +0xC8 there. +0x3B8 leads to
+0x58 of the hatch's ``ModuleLocation``, and +0xE0 of that is the place on the ship in metres, as right, up and forward from the point that
the scanner measures from. It is (0, -2.62, -3.16) on a Sidewinder and (0, -0.23, -6.60) on a Cobra Mk V.

The scoop opens below the hatch. Four recorded pieces of cargo were collected when they passed 1.1 and 2.8 m below the hatch of the
Sidewinder (24 December 2026) and 0.8 to 1.5 m below that of the Cobra Mk V (1 January 2027).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
from typing import Any

from native.component_lists import Row, entries, packet, pointer
from native.gun_ranges import KNOWN_GUNS_BY_BUILD

KNOWN_HATCHES_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'hatches': (0x607CC40, 0x7A0),
        'hatch_type': 0x5403960,
        'hatch_ship': 0x198,
        'hatch_location': 0x3B8,
        'location_entry': 0x58,
        'location_place': 0xE0,
    },
}

Place = tuple[float, float, float]

BELOW_HATCH_M = 1.5  # our own choice from the four pieces above
SHIP_EVERY_S = 10.0  # how often we look whether it is still the same ship
TRY_AGAIN_S = 2.0
_FARTHEST_M = 200.0


@dataclass
class ScoopCache:
    sensor: int = 0
    place: Place | None = None
    due_at: float = -1e9


def _find(session: Any, known: dict[str, Any], sensor: int, sensor_type: int, ship_at: int) -> Place | None:
    ship = pointer(session.object_fields(sensor, sensor_type, ((ship_at, 8),))[(ship_at, 8)])
    if not ship:
        return None

    def belongs(row: Row) -> bool:
        slot = row[1] + known['hatch_ship']
        handle = pointer(session.read(slot, 8, *row[3:]))
        return bool(handle) and pointer(session.read(handle + 0xC8, 8, slot, handle, 0xD0)) == ship

    for row in entries(session, known['hatches']):
        if pointer(row[2]) != session.module_base + known['hatch_type'] or not belongs(row):
            continue
        slot, at = row[1] + known['hatch_location'], known['location_place'] - known['location_entry']
        location = pointer(session.read(slot, 8, *row[3:]))
        right, up, forward = struct.unpack('<3f', session.read(location + at, 12, slot, location, at + 12)) if location else (math.nan,) * 3
        return (right, up - BELOW_HATCH_M, forward) if all(abs(v) < _FARTHEST_M for v in (right, up, forward)) else None
    return None


def read_scoop_place(session: Any, *, build_id: str | None, sensor: int, sensor_type: int, cache: ScoopCache, now: float) -> Place | None:
    """Right, up and forward of the scoop in metres, or None when that is not known."""
    known, guns = KNOWN_HATCHES_BY_BUILD.get(build_id or ''), KNOWN_GUNS_BY_BUILD.get(build_id or '')
    if known is None or guns is None or not sensor:
        return None
    if cache.sensor != sensor:
        cache.sensor, cache.place, cache.due_at = sensor, None, -1e9
    if now >= cache.due_at:
        cache.place = packet(session, lambda: _find(session, known, sensor, sensor_type, guns['sensor_ship']))
        cache.due_at = now + (SHIP_EVERY_S if cache.place is not None else TRY_AGAIN_S)
    return cache.place
