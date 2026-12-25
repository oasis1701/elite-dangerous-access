"""How far the player's own guns reach, read from the game's memory. Read-only.

Every gun is a thing of its own with two components that matter here. All places are for 4.5.0.2.

- ``HardpointModule``: +0x68 is 1 while the gun is in the active fire group of our own ship, and +0x1A0 leads to the ship it is mounted
  on. In a recorded fight the laser went from 0 to 1 at the moment it joined the fire group, and the guns of other ships stayed at 0.
- ``WeaponControl``: +0x5E0 leads to the numbers of the gun. +0x68 of them is the maximum range and +0x70 the distance up to which it does
  full damage, both in metres. The game fills this pointer in when it first needs it.

``SensorSystem`` +0x4E0 holds the same address as +0x1A0 of the guns on its ship, which tells our own guns from all others.

The game's own code (RVA 0x3458413 and 0x3458AB5) does no damage from the maximum range on. Between the two distances the damage falls in
a straight line. The cockpit display changed from "Out of Range" to ready at 4,002 m for a Multi-Cannon with 4,000 m.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
from typing import Any

from native.surroundings import Row, _entries, _packet, _pointer

KNOWN_GUNS_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'mounts': (0x6078A70, 0x400),
        'mount_type': 0x53F92B0,
        'mount_active': 0x68,
        'mount_ship': 0x1A0,
        'controls': (0x6079410, 0x640),
        'control_type': 0x53FB270,
        'control_numbers': 0x5E0,
        'sensor_ship': 0x4E0,
        'range': 0x68,
        'full_damage': 0x70,
    },
}

GUNS_EVERY_S = 2.0  # how often the lists are looked through for our guns
RANGES_EVERY_S = 0.25  # how often the fire group and the numbers are read
KEEP_S = 1.0  # how long the last answer counts when a reading fails
_MOST_GUNS = 16
_LONGEST_M = 100_000.0

Ranges = tuple[tuple[float, float], ...]


@dataclass
class GunCache:
    guns: tuple[tuple[int, int], ...] = ()  # the two components of each of our guns
    guns_at: float = -1e9
    sensor: int = 0
    tried_at: float = -1e9
    ranges: Ranges | None = None
    ranges_at: float = -1e9


def _find_guns(session: Any, known: dict[str, Any], sensor: int, sensor_type: int) -> tuple[tuple[int, int], ...]:
    """Our own guns, each as the addresses of its mount and its control."""
    at = known['sensor_ship']
    ship = _pointer(session.object_fields(sensor, sensor_type, ((at, 8),))[(at, 8)])
    if not ship:
        return ()

    def of_type(place: str, kind: str) -> list[Row]:
        return [row for row in _entries(session, known[place]) if _pointer(row[2]) == session.module_base + known[kind]]

    mounts = {}
    for entity, address, _raw, slot, block, length in of_type('mounts', 'mount_type'):
        if _pointer(session.read(address + known['mount_ship'], 8, slot, block, length)) == ship:
            mounts[entity] = address
    return tuple((mounts[row[0]], row[1]) for row in of_type('controls', 'control_type') if row[0] in mounts)[:_MOST_GUNS]


def _read_ranges(session: Any, known: dict[str, Any], guns: tuple[tuple[int, int], ...]) -> tuple[Ranges | None]:
    """Maximum range and full damage distance of each gun in the active fire group. The answer is wrapped, because it may be None."""
    out = []
    active, numbers = (known['mount_active'], 1), (known['control_numbers'], 8)
    size = max(known['range'], known['full_damage']) + 4
    for mount, control in guns:
        if session.object_fields(mount, known['mount_type'], (active,))[active] != b'\x01':
            continue
        at = _pointer(session.object_fields(control, known['control_type'], (numbers,))[numbers])
        if not at:
            return (None,)  # with one gun unknown, nobody can say how far the group reaches
        raw = session.read(at, size, control + known['control_numbers'], at, size)
        far, full = (struct.unpack_from('<f', raw, known[name])[0] for name in ('range', 'full_damage'))
        if not (math.isfinite(far) and math.isfinite(full) and 0.0 <= far <= _LONGEST_M and full >= 0.0):
            return (None,)
        if far > 0.0:  # some things on a hardpoint have no range, and they are no guns
            out.append((far, full))
    return (tuple(out),)


def read_gun_ranges(session: Any, *, build_id: str | None, sensor: int, sensor_type: int, cache: GunCache, now: float) -> Ranges | None:
    """The reach of the guns in the active fire group, or None when it is not known."""
    known = KNOWN_GUNS_BY_BUILD.get(build_id or '')
    if known is None or not sensor:
        return None
    if cache.sensor != sensor:
        cache.guns, cache.guns_at, cache.ranges, cache.tried_at, cache.sensor = (), -1e9, None, -1e9, sensor
    if 0.0 <= now - cache.tried_at < RANGES_EVERY_S:
        return cache.ranges
    cache.tried_at = now
    if not 0.0 <= now - cache.guns_at < GUNS_EVERY_S:
        guns = _packet(session, lambda: _find_guns(session, known, sensor, sensor_type))
        if guns is not None:
            cache.guns, cache.guns_at = guns, now
    found = _packet(session, lambda: _read_ranges(session, known, cache.guns)) if cache.guns else ((),)
    if found is not None:
        cache.ranges, cache.ranges_at = found[0], now
    else:
        cache.guns_at = -1e9  # a gun may be gone, so look for them again next time
        if not 0.0 <= now - cache.ranges_at < KEEP_S:
            cache.ranges = None
    return cache.ranges
