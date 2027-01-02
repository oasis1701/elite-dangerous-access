"""How far the player's own guns reach, whether they are locked on, which turrets are switched on and when a gun last hit. Read-only.

Every gun is a thing of its own with two components that matter here. All places are for 4.5.0.2.

- ``HardpointModule``: +0x68 is 1 while the gun is in the active fire group of our own ship, and +0x1A0 leads to the ship it is mounted
  on. In a recorded fight the laser went from 0 to 1 at the moment it joined the fire group, and the guns of other ships stayed at 0.
- ``WeaponControl``: +0x5E0 leads to the numbers of the gun. +0x68 of them is the maximum range and +0x70 the distance up to which it does
  full damage, both in metres. The game fills this pointer in when it first needs it. +0xC8 of them is the mount, 0 for fixed, 1 for
  gimballed and 3 for turreted. That was right for our own four guns, and 68 guns of other ships had the same three numbers. +0xD0 of the component is 1 while the game has this gun
  locked on. In a fight on 29 December 2026 it was on for two turrets that followed the target, and off for two Multi-Cannons that had
  let go and pointed ahead. +0x5D0 of the component is no mount. It is 2 or 3 for turrets, so it seems to be the way they are set to fire.

- ``VesselDamageTracker`` of a ship that is hit: +0x130 is the time when a player last hit it, in seconds and, at +0x138, nanoseconds.
  +0xE8 leads to that player, with the same address as ``VesselOwnership`` +0x80 of the ship the player flies. Lasers and cannons both
  count. In a fight on 29 December 2026 it stood still from the moment the target was out of our reach, while police ships went on
  hitting it. +0xD8 leads to the last attacker of any kind, with the ship's entity at +0xC8 there, and +0x120 is the time of that hit.

A turret fires by itself once its trigger was pressed, and +0x378 of its ``HardpointModule`` is above 0 from then on. It is a counter. The
game's own functions (RVA 0x2f92ae0, 0x2fb3770 and 0x2fafba0) add one, take one away and ask whether it is above 0. In four recorded fights on
31 December 2026 three turreted lasers went to 1 together and never fired while it was 0, and the gimballed guns stayed at 0. The game sets
it back to 0 when the guns are put away, and both times that a target was destroyed or lost it went to 0 at that moment too. +0x360 is the
state of the gun, where 1 and 2 are on the way out, 3 is ready, 4 is on the way in and 0 is put away. +0x350 of ``WeaponControl`` leads to
the item, and +0x78 there to its symbol, such as "Hpt_PulseLaser_Turret_Medium". The name stands in the game's texts under the symbol with "_name".

Turrets are left out of the first two answers, because the lock tone is only for guns that the pilot has to aim (decided by the fork's owner).

``SensorSystem`` +0x4E0 holds the same address as +0x1A0 of the guns on its ship, which tells our own guns from all others.

The game's own code (RVA 0x3458413 and 0x3458AB5) does no damage from the maximum range on. Between the two distances the damage falls in
a straight line. The cockpit display changed from "Out of Range" to ready at 4,002 m for a Multi-Cannon with 4,000 m.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import struct
from typing import Any

from native.component_lists import Row, entries, letters, packet, pointer, read_each
from native.surroundings import KNOWN_SURROUNDINGS_BY_BUILD

KNOWN_GUNS_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'mounts': (0x6078A70, 0x400),
        'mount_type': 0x53F92B0,
        'mount_active': 0x68,
        'mount_ship': 0x1A0,
        'mount_state': 0x360,
        'mount_on': 0x378,
        'controls': (0x6079410, 0x640),
        'control_type': 0x53FB270,
        'control_numbers': 0x5E0,
        'control_locked': 0xD0,
        'control_item': 0x350,
        'item_symbol': 0x78,
        'sensor_ship': 0x4E0,
        'range': 0x68,
        'full_damage': 0x70,
        'mount_kind': 0xC8,
        'trackers': (0x6031710, 0x1C8),
        'tracker_type': 0x5291D20,
        'own_hit': 0x130,
        'hit_by': 0xE8,
        'any_hit': 0x120,
        'any_hit_by': 0xD8,
        'owner_type': 0x53E1CD8,
        'flown_by': 0x80,
    },
}

GUNS_EVERY_S = 2.0  # how often the lists are looked through for our guns
RANGES_EVERY_S = 0.125  # how often the fire group, the locks and the numbers are read
FIGHTS_EVERY_S = 1.0  # how often we look who hits whom
FIGHT_S = 20.0  # how long after a hit two ships still count as fighting, as the owner chose
KEEP_S = 1.0  # how long the last answer counts when a reading fails
_MOST_GUNS = 16
_LONGEST_M = 100_000.0

FIXED, GIMBALLED, TURRETED = 0, 1, 3  # the mounts
_COMING_OUT, _READY = (1, 2), 3  # the states of a gun

Ranges = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Turret:
    """One of our turreted guns that is out or on the way out. It has the fields that ``surroundings.with_names`` needs."""
    entity: int
    on: bool  # it fires by itself
    name_key: str | None = None
    name: str | None = None
    kind: str = 'gun'


Gun = tuple[int, int, int]  # the addresses of its mount and its control, and its entity


@dataclass
class GunCache:
    guns: tuple[Gun, ...] = ()
    names: dict[int, str] = field(default_factory=dict)  # the key of the name of each gun, by entity
    guns_at: float = -1e9
    sensor: int = 0
    tried_at: float = -1e9
    ranges: Ranges | None = None
    locked: bool | None = None  # see guns_locked
    turrets: tuple[Turret, ...] | None = None  # those that are out or coming out, in any fire group, or None when that is not known
    ranges_at: float = -1e9
    target: int = 0  # the ship whose hits are read
    hit_places: tuple[int, int] | None = None  # its damage tracker, and who owns our ship
    hit_sought_at: float = -1e9


def _find_guns(session: Any, known: dict[str, Any], sensor: int, sensor_type: int) -> tuple[Gun, ...]:
    """All guns of our own ship."""
    at = known['sensor_ship']
    ship = pointer(session.object_fields(sensor, sensor_type, ((at, 8),))[(at, 8)])
    if not ship:
        return ()

    def of_type(place: str, kind: str) -> list[Row]:
        return [row for row in entries(session, known[place]) if pointer(row[2]) == session.module_base + known[kind]]

    mounts = {}
    for entity, address, _raw, slot, block, length in of_type('mounts', 'mount_type'):
        if pointer(session.read(address + known['mount_ship'], 8, slot, block, length)) == ship:
            mounts[entity] = address
    return tuple((mounts[row[0]], row[1], row[0]) for row in of_type('controls', 'control_type') if row[0] in mounts)[:_MOST_GUNS]


def _name_key(session: Any, known: dict[str, Any], control: int) -> str:
    """Under which key the name of a gun stands in the game's texts."""
    item_at, symbol_at = known['control_item'], known['item_symbol']
    item = pointer(session.object_fields(control, known['control_type'], ((item_at, 8),))[(item_at, 8)])
    symbol = letters(session, item + symbol_at, pointer(session.read(item + symbol_at, 8, control + item_at, item, symbol_at + 8))) if item else ''
    return f'{symbol}_name' if symbol else ''


def _read_guns(session: Any, known: dict[str, Any], guns: tuple[Gun, ...], names: dict[int, str]) -> tuple[Ranges | None, bool | None, tuple[Turret, ...]]:
    """Maximum range and full damage distance of each gun in the active fire group without the turrets, whether one is locked on, and our turrets."""
    out, locks, kinds, turrets, all_known = [], [], set(), [], True
    active, state, on = (known['mount_active'], 1), (known['mount_state'], 4), (known['mount_on'], 4)
    numbers, lock = (known['control_numbers'], 8), (known['control_locked'], 1)
    size = max(known['range'], known['full_damage'], known['mount_kind']) + 4
    for mount, control, entity in guns:
        held = session.object_fields(mount, known['mount_type'], (active, state, on))
        in_group, ready = held[active] == b'\x01', struct.unpack('<I', held[state])[0] in (*_COMING_OUT, _READY)
        if not in_group and not ready:
            continue
        fields = session.object_fields(control, known['control_type'], (numbers, lock))
        at = pointer(fields[numbers])
        if not at:
            all_known = all_known and not in_group  # with one gun unknown, nobody can say how far the group reaches
            continue
        raw = session.read(at, size, control + known['control_numbers'], at, size)
        kind = struct.unpack_from('<I', raw, known['mount_kind'])[0]
        if kind == TURRETED and ready:
            turrets.append(Turret(entity, any(held[on]), names.get(entity)))
        if not in_group:
            continue
        far, full = (struct.unpack_from('<f', raw, known[name])[0] for name in ('range', 'full_damage'))
        if not (math.isfinite(far) and math.isfinite(full) and 0.0 <= far <= _LONGEST_M and full >= 0.0):
            all_known = False
            continue
        if far <= 0.0:  # some things on a hardpoint have no range, and they are no guns
            continue
        kinds.add(kind)
        if kind != TURRETED:
            out.append((far, full))
        if kind == GIMBALLED:
            locks.append(fields[lock] == b'\x01')
    if not all_known:
        return None, None, tuple(turrets)
    return tuple(out), any(locks) if locks else False if kinds == {TURRETED} else None, tuple(turrets)


def guns_locked(cache: GunCache) -> bool | None:
    """Whether the game has a gimballed gun of the active fire group locked on. With nothing but turrets it is False.

    None means that nobody knows, or that the group has only fixed guns to aim, which the game never locks on."""
    return cache.locked


def read_gun_ranges(session: Any, *, build_id: str | None, sensor: int, sensor_type: int, cache: GunCache, now: float) -> Ranges | None:
    """The reach of the guns in the active fire group without the turrets, or None when it is not known. The cache keeps the lock and the turrets."""
    known = KNOWN_GUNS_BY_BUILD.get(build_id or '')
    if known is None or not sensor:
        return None
    if cache.sensor != sensor:
        cache.guns, cache.guns_at, cache.tried_at, cache.sensor = (), -1e9, -1e9, sensor
        cache.ranges = cache.locked = cache.turrets = None
    if 0.0 <= now - cache.tried_at < RANGES_EVERY_S:
        return cache.ranges
    cache.tried_at = now
    if not 0.0 <= now - cache.guns_at < GUNS_EVERY_S:
        guns = packet(session, lambda: _find_guns(session, known, sensor, sensor_type))
        if guns is not None:
            if guns != cache.guns or len(cache.names) < len(guns):  # in packets of their own, so that a name that fails costs nothing else
                cache.names = read_each(session, [(entity, control) for _mount, control, entity in guns], lambda row: _name_key(session, known, row[1]))
            cache.guns, cache.guns_at = guns, now
    found = packet(session, lambda: _read_guns(session, known, cache.guns, cache.names)) if cache.guns else ((), None, ())
    if found is not None:
        (cache.ranges, cache.locked, cache.turrets), cache.ranges_at = found, now
    else:
        cache.guns_at = -1e9  # a gun may be gone, so look for them again next time
        if not 0.0 <= now - cache.ranges_at < KEEP_S:
            cache.ranges = cache.locked = cache.turrets = None
    return cache.ranges


_ENTITY = 0x38  # in every component, the thing it belongs to


def _find_hit_places(session: Any, known: dict[str, Any], owners: tuple[int, int], sensor: int, sensor_type: int, target: int) -> tuple[int, int] | None:
    own = pointer(session.object_fields(sensor, sensor_type, ((_ENTITY, 8),))[(_ENTITY, 8)])
    tracker, owner = (next((row[1] for row in entries(session, place) if row[0] == entity), 0)
                      for place, entity in ((known['trackers'], target), (owners, own)))
    return (tracker, owner) if tracker and owner else None


def _last_own_hit(session: Any, known: dict[str, Any], places: tuple[int, int], target: int) -> int:
    whose, by, at, flown = (_ENTITY, 8), (known['hit_by'], 8), (known['own_hit'], 12), (known['flown_by'], 8)
    fields = session.object_fields(places[0], known['tracker_type'], (whose, by, at))
    if pointer(fields[whose]) != target:
        raise ValueError('the tracker belongs to another ship now')
    us = pointer(session.object_fields(places[1], known['owner_type'], (flown,))[flown])
    if not us or pointer(fields[by]) != us:
        return 0  # never hit by a player, or another player was the last one
    seconds, nanoseconds = struct.unpack('<qI', fields[at])
    return seconds * 10**9 + nanoseconds


def read_own_hit(session: Any, *, build_id: str | None, target: int, sensor: int, sensor_type: int, cache: GunCache, now: float) -> int | None:
    """When we last hit the target, in nanoseconds of the game's own clock. 0 is never, and None means that nobody knows."""
    known, around = KNOWN_GUNS_BY_BUILD.get(build_id or ''), KNOWN_SURROUNDINGS_BY_BUILD.get(build_id or '')
    if known is None or around is None or not target or not sensor:
        return None
    if cache.target != target or cache.hit_places is None and not 0.0 <= now - cache.hit_sought_at < GUNS_EVERY_S:
        cache.target, cache.hit_sought_at = target, now
        cache.hit_places = packet(session, lambda: _find_hit_places(session, known, around['owners'], sensor, sensor_type, target))
    if cache.hit_places is None:
        return None
    places = cache.hit_places
    found = packet(session, lambda: _last_own_hit(session, known, places, target))
    if found is None:
        cache.hit_places = None
    return found


@dataclass
class FightCache:
    hits: dict[int, int] = field(default_factory=dict)  # when each ship was last hit, on the game's clock
    recent: dict[int, dict[int, float]] = field(default_factory=dict)  # by ship that was hit: each attacker, and when we saw it hit
    read_at: float = -1e9


def read_fights(session: Any, *, build_id: str | None, ships: set[int], cache: FightCache, now: float) -> dict[int, tuple[int, ...]]:
    """Which of these ships were hit a moment ago, and by whom, the latest first. All are entities, and 0 is an unknown attacker.

    A ship counts from the first hit that we see happen, because the time of an earlier one says nothing about now."""
    known = KNOWN_GUNS_BY_BUILD.get(build_id or '')
    if known is None:
        return {}
    if not 0.0 <= now - cache.read_at < FIGHTS_EVERY_S:
        cache.read_at = now

        def last_hit(row: Row) -> tuple[int, int]:
            by, at = known['any_hit_by'], known['any_hit']
            raw = session.read(row[1] + by, at - by + 12, *row[3:])
            seconds, nanoseconds = struct.unpack_from('<qI', raw, at - by)
            handle = pointer(raw)
            attacker = pointer(session.read(handle + 0xC8, 8, row[1] + by, handle, 0xD0)) if handle else 0
            return seconds * 10**9 + nanoseconds, attacker

        rows = packet(session, lambda: [r for r in entries(session, known['trackers']) if r[0] in ships])
        found = read_each(session, rows, last_hit) if rows else {}
        for ship, (hit, attacker) in found.items():
            if hit > cache.hits.get(ship, hit):
                cache.recent.setdefault(ship, {})[attacker] = now
            cache.hits[ship] = hit
        cache.hits = {s: h for s, h in cache.hits.items() if s in ships}
    lately = {s: {a: at for a, at in by.items() if now - at < FIGHT_S} for s, by in cache.recent.items() if s in ships}
    cache.recent = {s: by for s, by in lately.items() if by}
    return {s: tuple(sorted(by, key=by.__getitem__, reverse=True)) for s, by in cache.recent.items()}
