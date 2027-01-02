"""Where the SRV is and which way it points, read from the game's memory. Read-only. The ground around it is in ``ground_reader``.

Found on 4.5.0.2 in the training "Advanced - Surface Recon Vehicles" on 27 December 2026.

- ``VehicleComponent`` exists only while an SRV is out. +0x920, +0x930 and +0x940 point to its right side, its roof and its nose, and +0x960 is the speed sideways, up and forward.
- ``WeaponControl`` has the direction of a gun at +0x90. In turret mode it moved with the turret, and with a target selected it followed the
  target (28 December 2026). ``ModuleLocation`` has the place where the same gun is mounted at +0x120. Nothing found leads from the gun to the
  SRV, so ours is the one that is mounted on it, 0.6 meters above its middle. The barrels were another 0.6 meters higher.
- ``SineWaveScannerComponent`` is the wave scanner, which only our own SRV had. It tells ours from the SRVs of others.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
import math
import struct
import time
from typing import Any

from elite_access.ground_map import Pose, Vec3
from native.component_lists import entries, packet
from native.ground_reader import BUILD, KNOWN_GROUND_PLACES_BY_BUILD, GridReader, is_direction, read_stand
from native.sensor_transforms import _finite_vec3, _read_batch_chunked
from native.settlement import KNOWN_SETTLEMENT_PLACES_BY_BUILD, read_part_entities, read_special
from native.solid_things import LARGEST_THING_M, read_solids, without_ground

KNOWN_SRV_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    BUILD: {
        **KNOWN_GROUND_PLACES_BY_BUILD[BUILD], 'vehicle': (0x6074110, 0xAA0), 'scanner': (0x606FD90, 0x120),
        'right': 0x920, 'roof': 0x930, 'nose': 0x940, 'velocity': 0x960, 'guns': (0x6079410, 0x640), 'gun': 0x90, 'mounts': (0x607DB50, 0x230), 'mount': 0x120,  # in the vehicle; forward is the third number
    },
}

DRIVING_S = 2.0  # our own choice
BARRELS_M = 1.2  # above the middle of the SRV
MOUNTED_WITHIN_M, GUN_AGAIN_S = 1.5, 2.0  # our own choices
SOLIDS_EVERY_S = 3.0  # our own choice. New rocks come into reach as the SRV moves
ROCKS_LEAST = 5  # our own choice of how many bodies of one thing are rocks


class SrvReader(GridReader):
    """Reads the pose with every call."""

    def invalidate(self) -> None:
        super().invalidate()
        self._last: tuple[Pose, float] | None = None
        self._solids_at = self._gun_sought_at = float('-inf')
        self._gun_of: tuple[int, int] | None = None  # the SRV and its gun

    def read_pose(self, session: Any, build_id: str | None) -> Pose | None:
        """None without an SRV of our own."""
        known = KNOWN_SRV_PLACES_BY_BUILD.get(build_id or '')
        self._row = None
        pose = packet(session, lambda: self._pose(session, known)) if known is not None else None
        if pose is not None:  # one failed reading does not end the drive
            now = time.monotonic()
            self._last = (pose, now)
            if now - self._solids_at >= SOLIDS_EVERY_S:
                self._solids_at = now
                pose = replace(pose, solids=self._solids(session, build_id, pose.entity))
        return pose

    @staticmethod
    def _solids(session: Any, build_id: str | None, own: int) -> tuple | None:
        known = KNOWN_SETTLEMENT_PLACES_BY_BUILD.get(build_id or '')
        solids = read_solids(session, known, {own}) if known is not None else None
        parts = read_part_entities(session, build_id) if solids is not None else None
        if parts is None:
            return None  # the list from before stays in use
        things = without_ground(solids, own, LARGEST_THING_M, parts)
        special = read_special(session, build_id, {s.owner for s in things} & parts)
        if special is None:
            return None
        kinds, wrecks = special
        bodies = Counter(s.owner for s in things)  # all rocks belong to one thing
        kinds = {owner: kinds.get(owner) or ('wall' if owner in parts else 'rock' if n >= ROCKS_LEAST else None) for owner, n in bodies.items()}
        return tuple(s._replace(kind=kinds[s.owner], wrecked=s.owner in wrecks) for s in things)

    def driver_nose(self) -> Vec3 | None:
        """Which way the SRV pointed a moment ago, or None while nobody drives one."""
        return self._last[0].nose if self._last is not None and time.monotonic() - self._last[1] <= DRIVING_S else None

    def _pose(self, session: Any, known: dict[str, Any]) -> Pose | None:
        vehicles = entries(session, known['vehicle'])
        if len(vehicles) > 1:
            ours = {row[0] for row in entries(session, known['scanner'])}
            vehicles = [row for row in vehicles if row[0] in ours]
        if len(vehicles) != 1:
            return None
        vehicle = vehicles[0]
        terrain = next((row for row in entries(session, known['terrain']) if row[0] == vehicle[0]), None)
        if terrain is None:
            return None
        start, end = known['right'], known['velocity'] + 12
        moving = session.read(vehicle[1] + start, end - start, *vehicle[3:])
        stand = read_stand(session, terrain, known)
        right, roof, nose, velocity = (struct.unpack_from('<3f', moving, known[k] - start) for k in ('right', 'roof', 'nose', 'velocity'))
        if stand is None or not _finite_vec3(velocity) or not all(map(is_direction, (right, roof, nose))):
            return None
        self._row = terrain
        return Pose(entity=vehicle[0], position=stand.position, right=right, roof=roof, nose=nose, up=stand.up, forward_ms=velocity[2],
                    place=stand.place, turn=stand.turn, gun=self._gun(session, known, vehicle[0], stand.position, roof))

    def _gun(self, session: Any, known: dict[str, Any], entity: int, position: Vec3, roof: Vec3) -> tuple[Vec3, Vec3] | None:
        """Where the barrels are and which way they point."""
        guns = {row[0]: row for row in entries(session, known['guns'])}
        if self._gun_of is None or self._gun_of[0] != entity or self._gun_of[1] not in guns:
            now = time.monotonic()
            if now - self._gun_sought_at < GUN_AGAIN_S:
                return None
            self._gun_sought_at, self._gun_of = now, None
            rows = [row for row in entries(session, known['mounts']) if row[0] in guns]
            places = _read_batch_chunked(session, [(row[1] + known['mount'], 12, *row[3:]) for row in rows])
            near = [(math.dist(struct.unpack('<3f', raw), position), row[0]) for row, raw in zip(rows, places)]
            near = [n for n in near if n[0] <= MOUNTED_WITHIN_M]  # nan is never within it
            if not near:
                return None
            self._gun_of = entity, min(near)[1]
        row = guns[self._gun_of[1]]
        aim = struct.unpack('<3f', session.read(row[1] + known['gun'], 12, *row[3:]))
        return (tuple(p + BARRELS_M * r for p, r in zip(position, roof)), aim) if is_direction(aim) else None
