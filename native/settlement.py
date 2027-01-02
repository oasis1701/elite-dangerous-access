"""The parts of a settlement that a driver goes to, read from the game's memory. Read-only.

Found on 4.5.0.2 in copies of the settlement of the SRV training, 27 December 2026.

- ``StaticLocationComponent`` holds the place of each part at +0x1D0, in the coordinates of the SRV's position.
- ``ItemHolder`` leads to its symbol, such as "poi_datalink", and ``TargetData`` to the key of its name where the game has one.
- The boxes of the buildings come from the list of solid things, see ``solid_things``.
- ``StateDrivenDestroyableObject`` +0x480 went from 0 to 1 when a turret was shot. The turret kept its place, and the scanner dropped it.
  The other turret and the generator had 0 in all six copies.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import struct
from typing import Any

from native.component_lists import entries, follow, letters, packet, pointer, read_each, text_key
from native.sensor_transforms import _finite_vec3, _read_batch_chunked
from native.solid_things import KNOWN_SOLID_PLACES_BY_BUILD, read_solids

Vec3 = tuple[float, float, float]

KNOWN_SETTLEMENT_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'places': (0x60A70F0, 0x200), 'place_at': 0x1D0,
        'names': (0x6098F20, 0x320), 'symbols': (0x603F910, 0x88),
        'states': (0x602D200, 0x4B0), 'wrecked_at': 0x480,
        **KNOWN_SOLID_PLACES_BY_BUILD['b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'],
    },
}
PARTS_EVERY_S = 5.0  # our own choice of how often the parts are read

TERMINAL, STRUCTURE, BUILDING = 'terminal', 'structure', 'building'
# What a symbol starts with, the kind, and which structure it is. Longer ones stand before the ones they begin with.
_KINDS = (
    ('poi_datalink', TERMINAL, None), ('poi_generatorshield', STRUCTURE, 'shield'), ('poi_generator', STRUCTURE, 'generator'),
    ('poi_smallhatch', STRUCTURE, 'hatch'), ('poi_canister', STRUCTURE, 'canister'), ('poi_turret', STRUCTURE, 'turret'), ('pb_gen_cargosilos', STRUCTURE, 'silos'),
    ('pb_gen_crategroup', STRUCTURE, 'crates'), ('pb_gen_building', BUILDING, None),
)


_SPECIAL = ('pb_gen_roadramp5m', 'ramp'), ('pb_gen_buildingsection', 'platform'), ('poi_datalink', 'datalink')


@dataclass(frozen=True)
class Part:
    entity: int
    kind: str
    model: str | None  # which structure it is
    name_key: str | None
    low: Vec3  # the corners of its box. Only buildings have one, for the others it is the middle
    high: Vec3
    middle: Vec3


def kind_of(symbol: str, name_key: str | None) -> tuple[str, str | None] | None:
    """The kind of a part and which structure it is. None for lamps, ramps, pipes and decoration."""
    symbol = symbol.casefold()
    for start, kind, model in _KINDS:
        if symbol.startswith(start):
            return kind, model
    if symbol.startswith('poi_') and 'terminal' in symbol:
        return TERMINAL, None
    return (STRUCTURE, None) if name_key else None


def read_parts(session: Any, build_id: str | None, before: tuple[Part, ...] = ()) -> tuple[Part, ...] | None:
    """All parts worth going to, without those that were shot. ``before`` are those of the last time, whose boxes still hold unless they have moved."""
    known = KNOWN_SETTLEMENT_PLACES_BY_BUILD.get(build_id or '')
    if known is None:
        return None

    def lists() -> tuple[dict[int, Vec3], list, list]:
        rows = entries(session, known['places'])
        found = _read_batch_chunked(session, [(r[1] + known['place_at'], 12, *r[3:]) for r in rows])
        at = {r[0]: struct.unpack('<3f', raw) for r, raw in zip(rows, found)}
        gone = _wrecks(session, known, at)
        at = {e: p for e, p in at.items() if _finite_vec3(p) and e not in gone}
        return at, *([r for r in entries(session, known[name]) if r[0] in at] for name in ('symbols', 'names'))

    read = packet(session, lists)
    if read is None:
        return None
    places, symbol_rows, name_rows = read
    symbols, keys = symbols_of(session, symbol_rows), read_each(session, name_rows, lambda row: text_key(session, row, 0x270))
    parts = []
    for entity, middle in places.items():
        kind = kind_of(symbols.get(entity, ''), keys.get(entity))
        if kind is not None:
            parts.append(Part(entity, *kind, keys.get(entity), middle, middle, middle))
    return _with_boxes(session, known, parts, {p.entity: p for p in before if p.low != p.high})


def _wrecks(session: Any, known: dict[str, Any], wanted: Any) -> set[int]:
    """Which of these things were shot. Belongs into an open packet."""
    states = [r for r in entries(session, known['states']) if r[0] in wanted]
    raw = _read_batch_chunked(session, [(r[1] + known['wrecked_at'], 1, *r[3:]) for r in states])
    return {r[0] for r, one in zip(states, raw) if any(one)}


def symbols_of(session: Any, rows: list) -> dict[int, str]:
    """The symbols of these things, from their rows in the list of symbols."""
    def symbol(row: Any) -> str:
        thing = follow(session, row, 0x70)
        return letters(session, thing + 8, pointer(session.read(thing + 8, 8, row[1] + 0x70, thing, 0x10))) if thing else ''
    return read_each(session, rows, symbol)


def read_special(session: Any, build_id: str | None, wanted: set[int]) -> tuple[dict[int, str], set[int]] | None:
    """Which of these things are ramps, platforms or terminals, and which were shot. None when that could not be read."""
    known = KNOWN_SETTLEMENT_PLACES_BY_BUILD.get(build_id or '')
    if known is None or not wanted:
        return {}, set()
    found = packet(session, lambda: ([r for r in entries(session, known['symbols']) if r[0] in wanted], _wrecks(session, known, wanted)))
    if found is None:
        return None
    rows, wrecks = found
    symbols = symbols_of(session, rows)
    if len(symbols) < len(rows) / 2:
        return None
    return {e: kind for e, symbol in symbols.items() for start, kind in _SPECIAL if symbol.casefold().startswith(start)}, wrecks


def read_part_entities(session: Any, build_id: str | None) -> set[int] | None:
    """All parts of the settlements around, also those that nobody goes to. None when that could not be read."""
    known = KNOWN_SETTLEMENT_PLACES_BY_BUILD.get(build_id or '')
    return packet(session, lambda: {row[0] for row in entries(session, known['places'])}) if known is not None else None


def _with_boxes(session: Any, known: dict[str, Any], parts: list[Part], before: dict[int, Part]) -> tuple[Part, ...]:
    """The same parts, and the buildings with their boxes."""
    out, new = [], set()
    for part in parts:
        old = before.get(part.entity)
        if old is not None and math.dist(old.middle, part.middle) < 0.5:
            part = replace(part, low=old.low, high=old.high)
        elif part.kind == BUILDING:
            new.add(part.entity)
        out.append(part)
    boxes = _boxes(session, known, new) if new else {}
    return tuple(replace(p, low=boxes[p.entity][0], high=boxes[p.entity][1]) if p.entity in boxes else p for p in out)


def _boxes(session: Any, known: dict[str, Any], wanted: set[int]) -> dict[int, tuple[Vec3, Vec3]]:
    """The box around all bodies of each of these things."""
    out: dict[int, tuple[Vec3, Vec3]] = {}
    for owner, low, high, *_more in read_solids(session, known, wanted) or ():
        if owner in wanted:
            old = out.get(owner, (low, high))
            out[owner] = tuple(map(min, old[0], low)), tuple(map(max, old[1], high))
    return out
