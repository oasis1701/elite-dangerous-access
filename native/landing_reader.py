"""The ship over the ground, and what the game itself measures below it before a landing, read from the game's memory. Read-only.

Found on 4.5.0.2 on Matet 3 and Chati 1 on 26 and 27 December 2026.

- ``TerrainSensors`` holds the level directions of its owner next to its place, right at +0x1270 and ahead at +0x1290. Its place stops
  following the ship somewhere between 550 and 750 meters above the ground and stays in memory.
- ``SpaceLocationComponent`` has the ship's own right, roof and nose at +0x1E0, +0x1F0 and +0x200 and its place at +0x210. The nose agreed
  with the cockpit's gauge within 0.1 degrees.
- ``PlanetLandingModule`` measures the ground at four corners of a level square with the gear down and near the ground. The corners start at
  +0x390, +0x440, +0x4F0 and +0x5A0, in front left, in front right, behind left and behind right. The ground is +0x730, +0x870, +0x9B0 and
  +0xAF0 meters below them. +0xF00 points straight away from the plane through the four hits, and +0x306 is the verdict that the display
  shows. The numbers stay in memory when the ship has left.
"""
from __future__ import annotations

from dataclasses import replace
import math
import struct
import time
from typing import Any

from elite_access.ground_map import Pose
from elite_access.landing.square import Footing, LandingReading, Rock, Square
from elite_access.srv.walls import real_half
from elite_access.vectors import Vec3, dot
from native.component_lists import Row, entries, packet
from native.ground_reader import BUILD, KNOWN_GROUND_PLACES_BY_BUILD, GridReader, is_direction, read_stand
from native.sensor_transforms import _finite_vec3
from native.settlement import read_part_entities
from native.solid_things import KNOWN_SOLID_PLACES_BY_BUILD, LARGEST_THING_M, read_solids, without_ground

KNOWN_LANDING_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    BUILD: {
        **KNOWN_GROUND_PLACES_BY_BUILD[BUILD], **KNOWN_SOLID_PLACES_BY_BUILD[BUILD],
        'axes': (0x60A7000, 0x480), 'right': 0x1E0, 'roof': 0x1F0, 'nose': 0x200, 'ship': 0x210,
        'module': (0x607D790, 0xFA0), 'corners': (0x390, 0x440, 0x4F0, 0x5A0), 'drops': (0x730, 0x870, 0x9B0, 0xAF0), 'normal': 0xF00, 'suitable': 0x306,
    },
}

STILL_BELOW_M = 30.0  # our own choice: a square or a place farther from the ship than this is an old one
ROCKS_EVERY_S = 2.0  # our own choice. New ones come into reach as the ship moves
SMALLEST_SQUARE_M, LARGEST_SQUARE_M = 3.0, 200.0  # our own choice. It was 12 and 21 meters wide for two ships


class LandingReader(GridReader):
    def invalidate(self) -> None:
        super().invalidate()
        self._rocks_at = -math.inf

    def read(self, session: Any, build_id: str | None, own: int) -> LandingReading | None:
        """``own`` is the pilot's ship. 0 means that nobody knows it, and then there may be only one. None when the ship is high up."""
        known = KNOWN_LANDING_PLACES_BY_BUILD.get(build_id or '')
        self._row = None
        reading = packet(session, lambda: self._reading(session, known, own)) if known is not None else None
        now = time.monotonic()
        if reading is not None and now - self._rocks_at >= ROCKS_EVERY_S:
            self._rocks_at = now
            reading = replace(reading, rocks=self._rocks(session, build_id, known, reading.pose.entity))
        return reading

    @staticmethod
    def _rocks(session: Any, build_id: str | None, known: dict[str, Any], own: int) -> tuple[Rock, ...] | None:
        """All solid things but the ship itself and the ground, with the buildings of a settlement. None when not all could be read."""
        solids = read_solids(session, known, {own})
        buildings = read_part_entities(session, build_id) if solids is not None else None
        if buildings is None:
            return None
        found = {(s.low, s.high, s.axes) for s in without_ground(solids, own, LARGEST_THING_M, buildings) if all(b >= a for a, b in zip(s.low, s.high))}
        return tuple(Rock(tuple((a + b) / 2.0 for a, b in zip(low, high)), _reach(low, high, axes)) for low, high, axes in found)

    def _reading(self, session: Any, known: dict[str, Any], own: int) -> LandingReading | None:
        grounds = entries(session, known['terrain'])
        ground = next((row for row in grounds if row[0] == own), None) if own else grounds[0] if len(grounds) == 1 else None
        ship = _row_of(session, known['axes'], ground)
        stand = read_stand(session, ground, known) if ship is not None else None
        if stand is None:
            return None
        begin = known['right']
        raw = session.read(ship[1] + begin, known['ship'] + 12 - begin, *ship[3:])
        right, roof, nose, place = (struct.unpack_from('<3f', raw, known[k] - begin) for k in ('right', 'roof', 'nose', 'ship'))
        if not _finite_vec3(place) or not all(map(is_direction, (right, roof, nose, stand.right, stand.ahead))):
            return None
        if math.dist(place, stand.position) > STILL_BELOW_M:
            return None
        self._row = ground
        pose = Pose(entity=ground[0], position=stand.position, right=right, roof=roof, nose=nose, up=stand.up, forward_ms=0.0, place=stand.place, turn=stand.turn)
        module = _row_of(session, known['module'], ground)
        square, footing = self._below(session, module, known, stand) if module is not None else (None, None)
        return LandingReading(pose, stand.right, stand.ahead, square, footing)

    @staticmethod
    def _below(session: Any, module: Row, known: dict[str, Any], stand: Any) -> tuple[Square | None, Footing | None]:
        begin = known['suitable']
        raw = session.read(module[1] + begin, known['normal'] + 12 - begin, *module[3:])
        front_left, front_right, back_left, back_right = corners = [struct.unpack_from('<3f', raw, at - begin) for at in known['corners']]
        if not all(map(_finite_vec3, corners)):
            return None, None
        middle: Vec3 = tuple(sum(c[i] for c in corners) / 4.0 - stand.position[i] for i in range(3))
        width, length = math.dist(front_left, front_right), math.dist(front_left, back_left)
        if math.hypot(*middle) > STILL_BELOW_M or not all(SMALLEST_SQUARE_M <= size <= LARGEST_SQUARE_M for size in (width, length)):
            return None, None
        square = Square(dot(middle, stand.right), dot(middle, stand.ahead), width, length)
        normal = struct.unpack_from('<3f', raw, known['normal'] - begin)
        drops = [struct.unpack_from('<f', raw, at - begin)[0] for at in known['drops']]
        if not is_direction(normal) or not all(math.isfinite(d) for d in drops):
            return square, None
        slope = math.degrees(math.acos(min(1.0, abs(dot(normal, stand.up)))))
        return square, Footing(slope, min(drops), raw[0] != 0)


def _row_of(session: Any, place: tuple[int, int], owner: Row | None) -> Row | None:
    return next((row for row in entries(session, place) if row[0] == owner[0]), None) if owner is not None else None


def _reach(low: Vec3, high: Vec3, axes: Any) -> float:
    """How far a thing reaches from its middle at most. A rock is about as wide as long, but a wall is not."""
    half = tuple((b - a) / 2.0 for a, b in zip(low, high))
    return max(real_half(axes, half) if axes is not None else half)
