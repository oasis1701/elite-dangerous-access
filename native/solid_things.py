"""Everything that a ship or an SRV can bump into, as the game keeps it: rocks, buildings, vehicles and pieces of the ground. Read-only.

Found on 4.5.0.2 in the SRV training on 27 December 2026. ``KinematicRig`` +0x1A8 leads to the world of solid things. Its +0xF8 is a list
with 0x20 bytes for each, starting with the address of a body. The list keeps places of things that are gone, and the copies used up to
644 of its places. A body belongs to the thing whose entity plus 8 is at its +0x30, and its box is at +0x40 and +0x50, along the axes of
the game and in the coordinates of the ship's or the SRV's position. The game knows rocks up to about 150 meters away.
At +0x90 are the three axes of the thing itself, 0x10 bytes apart. In the copy ``1227-srv-wall-before-generator`` they and the box gave a
platform of 88 by 118 meters at the place where the SRV had hit its wall.
"""
from __future__ import annotations

from collections import Counter
import math
import struct
from typing import Any, Collection, NamedTuple

from elite_access.vectors import Vec3
from native.component_lists import entries, follow, packet, pointer
from native.ground_reader import is_direction
from native.sensor_transforms import _finite_vec3, _read_batch_chunked

KNOWN_SOLID_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'rigs': (0x608B8D0, 0x4A0), 'world_at': 0x1A8, 'world_type': 0x532D560,
        'bodies_at': 0xF8, 'body_entry': 0x20, 'most_bodies': 1024,
        'body_type': 0x5180B40, 'body_owner': 0x30, 'body_box': (0x40, 0x50), 'body_axes': 0x90,
    },
}
LARGEST_THING_M = 250.0  # our own choice: what is larger and no part of a settlement is the ground itself
_AT_ONCE = 64  # bodies in one packet, so that one that is gone spoils only these


class Solid(NamedTuple):
    owner: int  # the entity of the thing. 0 for a body that belongs to nothing
    low: Vec3
    high: Vec3
    axes: tuple[Vec3, Vec3, Vec3] | None = None  # how the thing is turned
    wrecked: bool = False  # it was shot, but its box is still there
    kind: str | None = None  # 'ramp' or 'platform' for what an SRV can drive on, 'datalink' for a terminal, 'wall' for other parts of a settlement, or 'rock'


def read_solids(session: Any, known: dict[str, Any], beside: set[int]) -> list[Solid] | None:
    """All solid things in the world that one of the things in ``beside`` is in. None when there is no such world."""
    def bodies() -> tuple[int, bytes] | None:
        rig = next((r for r in entries(session, known['rigs']) if r[0] in beside), None)
        world = follow(session, rig, known['world_at']) if rig is not None else 0
        if not world:
            return None
        head = session.read(world, known['bodies_at'] + 8, rig[1] + known['world_at'], world, known['bodies_at'] + 8)
        at = pointer(head, known['bodies_at'])
        if pointer(head) != session.module_base + known['world_type'] or not at:
            return None
        size = known['body_entry'] * known['most_bodies']
        return at, session.read(at, size, world + known['bodies_at'], at, size)
    found = packet(session, bodies)
    if found is None:
        return None
    start, raw = found
    each, (low_at, high_at), axes_at = known['body_entry'], known['body_box'], known['body_axes']
    size = axes_at + 0x2C
    links = [(pointer(raw, i), start + i) for i in range(0, len(raw), each)]
    links = [link for link in links if link[0]]
    out: list[Solid] = []
    for i in range(0, len(links), _AT_ONCE):
        some = links[i:i + _AT_ONCE]
        read = packet(session, lambda some=some: _read_batch_chunked(session, [(b, size, slot, b, size) for b, slot in some]))
        if read is None:  # one that is gone spoils only itself
            read = [body for b, slot in some if (body := packet(session, lambda b=b, slot=slot: session.read(b, size, slot, b, size))) is not None]
            if len(read) < len(some) / 2:
                return None  # more than a few are missing, so the list from before is the better one
        for body in read:
            low, high = struct.unpack_from('<3f', body, low_at), struct.unpack_from('<3f', body, high_at)
            if pointer(body) == session.module_base + known['body_type'] and _finite_vec3(low) and _finite_vec3(high):
                axes = tuple(struct.unpack_from('<3f', body, axes_at + 0x10 * i) for i in range(3))
                out.append(Solid(max(0, pointer(body, known['body_owner']) - 8), low, high, axes if all(map(is_direction, axes)) else None))
    return out


def without_ground(solids: list[Solid], own: int, largest_m: float, buildings: Collection[int] = ()) -> list[Solid]:
    """All of them but the pilot's own vehicle and the ground, whose pieces are larger than ``largest_m``. ``buildings`` may be that large.

    In two copies every piece of the ground was at least 295 meters from corner to corner. All rocks belong to one thing, so one huge boulder
    must not take the others with it."""
    large, bodies = Counter(s.owner for s in solids if math.dist(s.low, s.high) > largest_m), Counter(s.owner for s in solids)
    ground = {owner for owner, n in large.items() if 2 * n >= bodies[owner]} - set(buildings)
    return [s for s in solids if s.owner and s.owner != own and s.owner not in ground
            and (s.owner in buildings or math.dist(s.low, s.high) <= largest_m)]
