"""Where the player is on foot, which way they look, and what a hangar has to walk to, read from the game's memory. Read-only.

Found on 4.5.0.2 in the hangar of Coelho Station on 28 December 2026.

- ``HumanoidEyeComponent`` has the right side of a head at +0x200. It stays level while somebody looks up or down. The head turns up to 9
  degrees ahead of the body, so the direction comes from here. +0x220 is where the head looks, also up and down.
- ``SpaceLocationComponent`` has straight up at +0x1F0 and the feet at +0x210. The owner walked 7.8 meters to the gate and back, and
  everything fixed kept its place.
- Every visitor of the station has these too. ``ConversationCameraComponent`` existed once, and only the player had it.
- The place to board from is a thing named "shipboardingvolume...", and the player starts right in it. The gate is "hangarlobbygate", and
  the room with the lifts behind it is "hangarlobby". Each door of a lift has a ``TurboLiftDoorButton``.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import time
from typing import Any

from elite_access.foot.walk import GATE, LIFT, LOBBY, SHIP, FootPose, Thing
from elite_access.vectors import Vec3, cross, dot
from native.component_lists import Row, entries, packet
from native.ground_reader import BUILD, is_direction
from native.landing_reader import KNOWN_LANDING_PLACES_BY_BUILD
from native.sensor_transforms import _finite_vec3, _read_batch_chunked
from native.settlement import KNOWN_SETTLEMENT_PLACES_BY_BUILD, symbols_of

KNOWN_FOOT_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    BUILD: {
        'own': (0x6021350, 0x160), 'eyes': (0x60349C0, 0x9A0), 'side': 0x200, 'look': 0x220, 'lifts': (0x603EDA0, 0x150),
        # The tool for game updates only follows tables that are named here with the version.
        **{new: KNOWN_LANDING_PLACES_BY_BUILD[BUILD][old] for new, old in (('axes', 'axes'), ('roof', 'roof'), ('feet', 'ship'))},
        **{key: KNOWN_SETTLEMENT_PLACES_BY_BUILD[BUILD][key] for key in ('places', 'place_at', 'symbols')},
    },
}
# These are our own choices.
THINGS_EVERY_S = 2.0
FARTHEST_M, OTHER_FLOOR_M = 150.0, 10.0  # what is farther away or higher up is not offered

_NAMED = (('shipboardingvolume', SHIP), ('hangarlobbygate', GATE), ('hangarlobby', LOBBY))  # longer ones stand before the ones they begin with


@dataclass(frozen=True)
class FootReading:
    pose: FootPose
    things: tuple[Thing, ...]


class FootReader:
    def __init__(self) -> None:
        self.invalidate()

    def invalidate(self) -> None:
        self._last: tuple[int, tuple[Thing, ...]] | None = None  # the player and what was around
        self._things_at = -math.inf
        self._symbols: dict[int, str] = {}

    def read(self, session: Any, build_id: str | None) -> FootReading | None:
        """None when nobody is on foot."""
        known = KNOWN_FOOT_PLACES_BY_BUILD.get(build_id or '')
        pose = packet(session, lambda: self._pose(session, known)) if known is not None else None
        if pose is None:
            return None
        if self._last is None or self._last[0] != pose.entity:
            self.invalidate()
        now = time.monotonic()
        if now - self._things_at >= THINGS_EVERY_S:
            self._things_at = now
            try:
                things = self._things(session, known, pose)
            except Exception:
                things = None
            if things is not None:
                self._last = pose.entity, things
        return FootReading(pose, self._last[1] if self._last is not None else ())

    @staticmethod
    def _pose(session: Any, known: dict[str, Any]) -> FootPose | None:
        own = entries(session, known['own'])
        if len(own) != 1:
            return None
        eye, body = (next((row for row in entries(session, known[part]) if row[0] == own[0][0]), None) for part in ('eyes', 'axes'))
        if eye is None or body is None:
            return None
        begin = known['roof']
        head = session.read(eye[1] + known['side'], known['look'] + 12 - known['side'], *eye[3:])
        side, look = struct.unpack_from('<3f', head), struct.unpack_from('<3f', head, known['look'] - known['side'])
        raw = session.read(body[1] + begin, known['feet'] + 12 - begin, *body[3:])
        up, feet = struct.unpack_from('<3f', raw), struct.unpack_from('<3f', raw, known['feet'] - begin)
        ahead = cross(side, up)
        if not _finite_vec3(feet) or not all(map(is_direction, (side, up, ahead, look))):
            return None
        return FootPose(own[0][0], feet, up, ahead, look)

    def _things(self, session: Any, known: dict[str, Any], pose: FootPose) -> tuple[Thing, ...] | None:
        def around() -> tuple[dict[int, Vec3], set[int], list[Row]]:
            at: dict[int, Vec3] = {}
            for part, offset in (('places', known['place_at']), ('axes', known['feet'])):
                rows = entries(session, known[part])
                read = _read_batch_chunked(session, [(row[1] + offset, 12, *row[3:]) for row in rows])
                at.update({row[0]: struct.unpack('<3f', raw) for row, raw in zip(rows, read)})
            at = {entity: place for entity, place in at.items() if entity != pose.entity and _is_near(place, pose)}
            return at, {row[0] for row in entries(session, known['lifts'])}, [row for row in entries(session, known['symbols']) if row[0] in at]

        found = packet(session, around)
        if found is None:
            return None
        at, lifts, rows = found
        self._symbols = {row[0]: self._symbols[row[0]] for row in rows if row[0] in self._symbols}
        self._symbols.update(symbols_of(session, [row for row in rows if row[0] not in self._symbols]))
        things = [Thing(LIFT, entity, at[entity]) for entity in at if entity in lifts]
        for entity, symbol in self._symbols.items():
            kind = next((kind for start, kind in _NAMED if symbol.casefold().startswith(start)), None)
            if kind is not None and entity not in lifts:
                things.append(Thing(kind, entity, at[entity]))
        return tuple(things)


def _is_near(place: Vec3, pose: FootPose) -> bool:
    way = tuple(a - b for a, b in zip(place, pose.position))
    return _finite_vec3(place) and math.hypot(*way) <= FARTHEST_M and abs(dot(way, pose.up)) <= OTHER_FLOOR_M
