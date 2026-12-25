"""What is around the ship, for the object list: the kind of each scanner contact, and the rocks of a ring.

Read-only, and only on builds whose places are known. Everything was found on 4.5.0.2 in the ring of Matet 1 on 2026-12-24:

- A contact's flags tell ships (0x81) and stations (0x2) from everything else (0x10). What else it is shows in which list of
  components holds an entry for it. A wake has a ``HyperspaceCloudComponent``, the cloud that a jump leaves behind. The
  display called one of them "High Energy FSD Wake" on that day.
- A wake's +0x50 leads to its definition. The number at +0x30 there is 1 for high energy and 0 for low, and +0x18 is empty for the
  flash of an arriving ship. The byte at +0x278 is 1 when the pilot scanned the ship before it jumped, and only then does the game show
  the name of its pilot, which +0x270 leads to. A limpet has its type at +0x478.
- ``ItemHolder`` +0x70 leads to an item, and +0x8 there to its symbol, such as "navbeacon". Its name stands in the game's texts under
  "navbeacon_name". The nav beacon in Matet had one, and so does every ship ("sidewinder").
- ``MicroResource`` +0x1E8 leads to an item too. The five materials in an "Encoded emissions" signal source had one, such as
  "focuscrystals".
- The other names come from the game's code, in the function at RVA 0x46EE1B0 that names every target, and nobody has met them yet.
  ``TargetData`` +0x270 and ``CargoCanister`` +0x3A0 lead to the key of a text. Its length is at +0x0 and its letters start at +0x14.
  A canister whose definition, at +0x50, has a 3 at +0x10 is called by its contents alone.
- ``StationComponent`` +0x390 leads to the name of a station, such as "Coelho Station". It matched the journal at five ports.
- ``ShipPersonalisationComponent`` +0x2F8 leads to the name of the ship's paint job, text at +0x14, such as "PaintJob_Adder_Default".
- ``VesselOwnership`` +0xA0 leads to the name of a computer pilot, such as "Joe O'Byrne", and the byte at +0xA9 is 1 then. For a human,
  +0x80 leads to a handle and +0xC8 there to the person, whose ``CharacterComponent`` has the name at +0x1B0 or else at +0x188. The game
  shows these names only after a scan, so whoever speaks them has to check that.
- ``LevelRingCellManager`` +0x70 leads to a table. Its +0x288 is the first of a chain of blocks and +0x290 their number. A block
  starts with the address of the next one and its size, 0x2410. From +0x10 it holds 64 entries of 0x90 bytes. An entry has the
  address of its first rock at +0x0, or its own address when it has none. A rock has the next one of its entry at +0x18, and the
  last one points back to the entry. A rock has its place at +0x60 and its physics body at +0x98, whose box is at +0x40. Its number is
  at +0x278, 12 bytes long. All 2,027 rocks of the ring had different ones.
- ``ShipMiningComponent`` has a table of the rocks that its ship has mined: how many at +0x198, the room at +0x1A0 and the address at
  +0x1A8. The table starts with one bit for each place in use, filled up to 16 bytes. An entry of 0x100 bytes starts with the number of
  the rock and has the fragments left at +0x4C and the fragments it had at +0x50. When none are left, the same code (RVA 0x2067BA1)
  shows the pilot "Asteroid is depleted". Seen on the ships of computer miners, one of which had emptied a rock.
- The same component has a list of depleted rocks that the game asks its server for, once for each ring. How many cells is at +0x218, the
  room at +0x220 and the address at +0x228. An entry of 0x30 bytes has the first 8 bytes of the rocks' numbers, and at +0x10 the same
  three values for a table of the last 4 bytes. +0x3D8 is the number of the last rock that was hit. When a laser hits a rock on the list,
  the game shows the message too (RVA 0x20846CC). Only our own ship had the list, and it was empty, so its layout is from the code alone.
  Whether it could also hold rocks that other players emptied is open. A rock on it is therefore marked only once the pilot was told.

- ``SensorSystem`` +0xB40 leads to the game's model of the star system. Its +0x258 is the system's number, +0x380 how many bodies it has,
  +0x388 leads to their places and +0x3A8 to a list of 16 bytes for each: the number of its first child, how many children, and the address
  of its description. A place takes 0x180 bytes and has the position in meters, as three doubles, at +0x160. A description has the body's
  number at +0x18, its type at +0x20 (1 star, 2 planet or moon, 3 ring, 4 belt, 6 station, 7 belt cluster) and its name at +0x28.
  Checked in Matet, Dromi and Sharur. The model also has bodies that the scanner does not mark, so only the marked ones are listed.

The rocks do not move, so their places are read once and then shifted along when the game moves its origin.
The core rocks are left unmarked on purpose: a sighted pilot can only tell them apart with a pulse wave analyser.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import math
import struct
from typing import Any, Callable

from elite_access.native_client import NativeReadError
from native.menu_watch_probe import PacketAnchorChanged
from native.sensor_recipes import KNOWN_SENSOR_RECIPES_BY_BUILD
from native.sensor_transforms import _discard_packet, _end_packet, _finite_vec3, _is_plausible_user_ptr, _read_batch_chunked

Vec3 = tuple[float, float, float]
Row = tuple[int, int, bytes, int, int, int]  # entity, address and bytes of a component, and the slot, start and size of its block

# Where each list of components is, and the size of one component.
KNOWN_SURROUNDINGS_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'rings': (0x60A6E20, 0x5A0),
        'paint': (0x60711D0, 0x23C0),
        # Cargo is known by the name of its list only. Escape pods and black boxes are cargo.
        'kinds': {
            'wake': (0x606E800, 0x280), 'chunk': (0x604EFB0, 0x188), 'cargo': (0x6054AA0, 0x4D0), 'limpet': (0x6024A90, 0x4C0),
            'material': (0x604E070, 0x3E0),
        },
        'named': (0x6098F20, 0x320),
        'items': (0x603F910, 0x88),
        'stations': (0x6071A60, 0x5D0),
        'owners': (0x6070ED0, 0x188),
        'people': (0x605A300, 0x378),
        'system': 0xB40,
        'rock_type': 0x55F3788,
        'body_type': 0x5180B48,
        'mining': (0x604F550, 0x490),
        'mining_type': 0x530DD80,
    },
}

FLAG_SHIP, FLAG_STATION = 0x81, 0x2
SHIP, STATION, WAKE, CHUNK, CARGO, LIMPET, MATERIAL, ROCK, UNKNOWN = (
    'ship', 'station', 'wake', 'chunk', 'cargo', 'limpet', 'material', 'rock', 'unknown')
STAR, PLANET, MOON = 'star', 'planet', 'moon'
MARK_FITS = math.cos(math.radians(0.5))  # our own choice. In Matet every mark was within 0.01 degrees of its body
_MOST_BODIES, _PLACE, _PLACE_AT = 1024, 0x180, 0x160
LIMPETS = ('hatch_breaker', 'fuel_transfer', 'collector', 'prospector', 'repair', 'research', 'decontamination', 'recon')
_OWN_NAME = 3  # in the definition of a canister: the thing is called by its contents alone
_LONGEST_KEY = 200
NAME_AGAIN_S = 30.0  # how long to wait before a text that was not found is looked for again

ROCK_LIMIT_M = 10_000.0  # our own choice of how far a pilot can make out a rock
MOST_ROCKS = 400
ROCK_BOX_SHARE = 0.55  # our own estimate. Two rocks had their surface at 0.56 and, by flying into it, at 0.46 of half their box
FIELD_EVERY_S = 5.0  # how often the whole field is looked through, because the game adds rocks as the ship flies on
KINDS_EVERY_S = 1.0
_MOST_BLOCKS, _BLOCK, _ENTRY, _FIRST = 512, 0x2410, 0x90, 0x10
_MOST_ENTRIES = 1024  # of one list of components
_MOST_PARTS = 32  # blocks of one list
_MOST_IN_ENTRY = 8  # rocks that share an entry
DEPLETED_EVERY_S = 2.0  # how often our own table of mined rocks is read
_ENTITY, _NUMBER, _NUMBER_SIZE = 0x38, 0x278, 12
_MINED, _MOST_MINED = 0x100, 4096  # the size of an entry, and the most room a table may have
_READ_ERRORS = (NativeReadError, OSError, RuntimeError, ValueError, KeyError, struct.error)


@dataclass(frozen=True)
class SpaceObject:
    """One thing a pilot can notice. ``key`` stays the same for as long as the game keeps the thing."""

    key: tuple[str, int]
    kind: str
    distance_m: float
    unit_ruf: Vec3 | None  # right, up and forward as seen from the ship
    model: str | None = None  # the type of a ship or limpet, what a chunk is made of, or "high" and "low" for a wake
    affiliation: str | None = None  # the colour of its mark on the radar, in words
    is_target: bool = False
    size_m: float | None = None  # from the middle to the surface, for rocks
    police: bool = False
    name_key: str | None = None  # where the game's own name, or what a canister holds, stands in its table of texts
    name: str | None = None  # the text itself, filled in by with_names
    pilot: str | None = None  # the name of a ship's pilot. A sighted pilot sees it only after scanning the ship
    own_name: bool = False  # the contents of the canister are its name, as with an escape pod
    depleted: bool = False  # a rock with nothing left, which the game has told the pilot


@dataclass
class SurroundingsCache:
    kinds: dict[int, str] = field(default_factory=dict)  # by entity
    models: dict[int, str] = field(default_factory=dict)  # of ships
    contents: dict[int, str] = field(default_factory=dict)  # of chunks
    types: dict[int, str] = field(default_factory=dict)  # of wakes and limpets
    police: set[int] = field(default_factory=set)
    names: dict[int, tuple[str, bool]] = field(default_factory=dict)  # the key, and whether it stands alone
    pilots: dict[int, str] = field(default_factory=dict)
    kinds_at: float = -1e9
    rocks: dict[int, Vec3] = field(default_factory=dict)
    slots: dict[int, int] = field(default_factory=dict)  # where the address of each rock was read
    sizes: dict[int, float] = field(default_factory=dict)
    field_at: float = -1e9
    depleted: set[bytes] = field(default_factory=set)  # the numbers of the depleted rocks that the pilot knows about
    told: set[bytes] = field(default_factory=set)  # the same for all rings since the start
    empty_rocks: set[int] = field(default_factory=set)  # which of the rocks around these are
    depleted_at: float = -1e9
    system: tuple[int, int, int] | None = None  # the system's number, how many bodies, and where their list is
    bodies: tuple[tuple[int, int, str, str], ...] = ()  # row, number, kind and name of each star, planet and moon

    def forget_rocks(self) -> None:
        self.rocks, self.slots, self.sizes = {}, {}, {}


def _packet(session: Any, work: Any, commands: int = 4000, ms: int = 1500) -> Any:
    """Run some reads that belong together. None if anything moved meanwhile."""
    if getattr(session, 'closed', False) or getattr(session, 'connection_failed', False) or getattr(session, 'packet_id', None) is not None:
        return None
    is_open = False
    try:
        session.begin(commands, ms, fast=True)
        is_open = True
        found = work()
        valid = _end_packet(session)
        is_open = False
        return found if valid else None
    except PacketAnchorChanged:
        is_open = False
        return None
    except _READ_ERRORS:
        return None
    finally:
        if is_open:
            _discard_packet(session)


def _pointer(raw: bytes, at: int = 0) -> int:
    value = struct.unpack_from('<Q', raw, at)[0] if at + 8 <= len(raw) else 0
    return value if _is_plausible_user_ptr(value) else 0


def _entries(session: Any, place: tuple[int, int]) -> list[Row]:
    """Each component of a list as entity, address, bytes, and the slot, start and size of its block.

    A full list goes on in further blocks. The newest one is at +0x40 of the list, and each leads to the one before it at +0x20."""
    list_at, size = place
    head = session.module_read(list_at + 0x30, 0x18)
    slot, block = session.module_base + list_at + 0x30, _pointer(head)
    out: list[Row] = []
    seen: set[int] = set()
    left = _MOST_ENTRIES
    while block and block not in seen and left > 0 and len(seen) < _MOST_PARTS:
        raw = session.read(block, 0x50, slot, block, 0x50)
        length = struct.unpack_from('<Q', raw, 0x48)[0]
        if _pointer(raw) != block or not 0x100 <= length <= 0x400000:
            break
        count = min((length - 0x80) // size, left)
        left -= count
        heads = _read_batch_chunked(session, [(block + 0x80 + i * size, 0x40, slot, block, length) for i in range(count)])
        for i, entry in enumerate(heads):
            entity, kind = _pointer(entry, 0x38), _pointer(entry)
            if entity and session.module_base <= kind:
                out.append((entity, block + 0x80 + i * size, entry, slot, block, length))
        if seen:
            slot, following = block + 0x20, _pointer(raw, 0x20)
        else:
            slot, following = session.module_base + list_at + 0x40, _pointer(head, 0x10)
        seen.add(block)
        block = following
    return out


def ship_model(paint: str) -> str | None:
    """The type of a ship from the name of its paint job, as "Adder" from "PaintJob_Adder_Default"."""
    parts = [p for p in paint.split('_') if p]
    if len(parts) < 2 or parts[0].casefold() != 'paintjob':
        return None
    parts = [p for p in parts[1:] if p.casefold() not in ('pg', 'default')]
    joined = '_'.join(parts).casefold()
    known = next((name for start, name in _MODELS if joined.startswith(start)), None)
    # The game's own word is better than none for a ship that is not in the table.
    return known or ' '.join(p for p in parts if p.casefold() not in _OWNERS) or None


def is_police(paint: str) -> bool:
    """System Authority Vessels and the tactical response have paint jobs of their own."""
    return any(p.casefold() == 'police' or p.casefold().startswith('atr') for p in paint.split('_')[1:])


_OWNERS = frozenset(('police', 'independent', 'alliance', 'empire', 'federation'))


# Longer names stand before the ones they begin with.
_MODELS: tuple[tuple[str, str], ...] = tuple(sorted((
    ('sidewinder', 'Sidewinder'), ('eagle', 'Eagle'), ('hauler', 'Hauler'), ('adder', 'Adder'), ('viper', 'Viper Mk III'),
    ('viper_mkiv', 'Viper Mk IV'), ('cobramkiii', 'Cobra Mk III'), ('cobramkiv', 'Cobra Mk IV'), ('cobramkv', 'Cobra Mk V'),
    ('type6', 'Type-6 Transporter'), ('type7', 'Type-7 Transporter'), ('type8', 'Type-8 Transporter'), ('type9', 'Type-9 Heavy'),
    ('type9_military', 'Type-10 Defender'), ('dolphin', 'Dolphin'), ('orca', 'Orca'), ('belugaliner', 'Beluga Liner'),
    ('diamondback', 'Diamondback Scout'), ('diamondbackxl', 'Diamondback Explorer'), ('asp', 'Asp Explorer'), ('asp_scout', 'Asp Scout'),
    ('vulture', 'Vulture'), ('ferdelance', 'Fer-de-Lance'), ('mamba', 'Mamba'), ('python', 'Python'), ('python_nx', 'Python Mk II'),
    ('krait_mkii', 'Krait Mk II'), ('krait_light', 'Krait Phantom'), ('anaconda', 'Anaconda'), ('independant_trader', 'Keelback'),
    ('typex', 'Alliance Chieftain'), ('typex_2', 'Alliance Crusader'), ('typex_3', 'Alliance Challenger'),
    ('empire_courier', 'Imperial Courier'), ('empire_eagle', 'Imperial Eagle'), ('empire_trader', 'Imperial Clipper'),
    ('empire_fighter', 'GU-97 fighter'), ('cutter', 'Imperial Cutter'), ('federation_dropship', 'Federal Dropship'),
    ('federation_dropship_mkii', 'Federal Assault Ship'), ('federation_gunship', 'Federal Gunship'),
    ('federation_corvette', 'Federal Corvette'), ('federation_fighter', 'F63 Condor fighter'), ('indfighter', 'Taipan fighter'), ('mandalay', 'Mandalay'),
    ('corsair', 'Corsair'), ('panthermkii', 'Panther Clipper Mk II'),
), key=lambda row: -len(row[0])))


def chunk_contents(text: str) -> str | None:
    """What a chunk is made of, as "Lepidolite, Silver" from "$lepidolite_name;, $silver_name;"."""
    names = [p.strip().removeprefix('$').removesuffix(';').removesuffix('_name').removesuffix('_Name') for p in text.split(',')]
    names = [n.replace('_', ' ').capitalize() for n in names if n and n.replace('_', '').isalnum()]
    return ', '.join(names) or None


def _text(raw: bytes) -> str:
    return raw.split(b'\0')[0].decode('ascii', 'ignore')


def _follow(session: Any, row: Row, offset: int) -> int:
    """Where a pointer in a component leads."""
    _entity, at, _raw, slot, block, length = row
    return _pointer(session.read(at + offset, 8, slot, block, length))


def _key(session: Any, row: Row, offset: int) -> str:
    """The key of a text that a component points to."""
    return _letters(session, row[1] + offset, _follow(session, row, offset))


def _letters(session: Any, slot: int, link: int) -> str:
    """One of the game's texts. ``slot`` holds its address ``link``."""
    if not link:
        return ''
    length = struct.unpack('<Q', session.read(link, 8, slot, link, 8))[0]
    if not 0 < length <= _LONGEST_KEY:
        return ''
    raw = session.read(link + 0x14, length, slot, link, 0x14 + length)
    return raw.split(b'\0')[0].decode('utf-8', 'ignore').strip()


def _each(session: Any, rows: list[Row], read_one: Callable[[Row], Any]) -> dict[int, Any]:
    """What was read for each row, by entity. If one of them spoils the packet, they are read one by one, so that only that one is lost."""
    together = _packet(session, lambda: {row[0]: read_one(row) for row in rows}) if rows else {}
    if together is None:
        together = {row[0]: _packet(session, lambda row=row: read_one(row)) for row in rows}
    return {entity: found for entity, found in together.items() if found}


def _learn_details(session: Any, recipe: dict[str, Any], entities: set[int], cache: SurroundingsCache) -> None:
    """Which kind of wake or limpet something is, and the keys of names. These are extras, so they are read apart from the kinds."""
    kinds = recipe['kinds']
    places = {WAKE: kinds[WAKE], LIMPET: kinds[LIMPET], CARGO: kinds[CARGO], MATERIAL: kinds[MATERIAL],
              'named': recipe['named'], 'items': recipe['items'], 'stations': recipe['stations'], 'owners': recipe['owners']}
    rows = _packet(session, lambda: {n: [r for r in _entries(session, place) if r[0] in entities] for n, place in places.items()})
    if rows is None:  # what was read before still holds, except for what is gone
        cache.types = {e: t for e, t in cache.types.items() if e in entities}
        cache.names = {e: n for e, n in cache.names.items() if e in entities}
        cache.pilots = {e: p for e, p in cache.pilots.items() if e in entities}
        return

    def wake(row: Row) -> str | None:
        definition = _follow(session, row, 0x50)
        raw = session.read(definition, 0x34, row[1] + 0x50, definition, 0x34) if definition else bytes(0x34)
        named, high = struct.unpack_from('<Q', raw, 0x18)[0], struct.unpack_from('<H', raw, 0x30)[0]
        return ('high' if high else 'low') if named else None

    def limpet(row: Row) -> str | None:
        number = struct.unpack('<I', session.read(row[1] + 0x478, 4, *row[3:]))[0]
        return LIMPETS[number] if number < len(LIMPETS) else None

    def jumped(row: Row) -> tuple[str, bool] | None:  # the game knows the pilot of every wake, but shows it only after a scan
        scanned = session.read(row[1] + 0x278, 1, *row[3:])[0]
        key = _key(session, row, 0x270) if scanned else ''
        return (key, False) if key else None

    def target(row: Row) -> tuple[str, bool] | None:
        key = _key(session, row, 0x270)
        return (key, False) if key else None

    def item(row: Row, offset: int = 0x70) -> tuple[str, bool] | None:
        thing = _follow(session, row, offset)
        symbol = _letters(session, thing + 8, _pointer(session.read(thing + 8, 8, row[1] + offset, thing, 0x10))) if thing else ''
        return (f'{symbol}_name', False) if symbol else None

    def station(row: Row) -> tuple[str, bool] | None:
        name = _key(session, row, 0x390)
        return (name if name.startswith('$') else f'&{name}', False) if name else None  # it is the text itself, not a key

    def canister(row: Row) -> tuple[str, bool] | None:
        key, definition = _key(session, row, 0x3A0), _follow(session, row, 0x50)
        alone = bool(definition) and session.read(definition + 0x10, 1, row[1] + 0x50, definition, 0x11)[0] == _OWN_NAME
        return (key, alone) if key else None
    people: dict[int, Row] = {}

    def pilot(row: Row) -> str | None:
        if session.read(row[1] + 0xA9, 1, *row[3:])[0]:
            return _key(session, row, 0xA0)
        handle = _follow(session, row, 0x80)
        if not handle:
            return None
        if not people:
            people.update({r[0]: r for r in _entries(session, recipe['people'])})
        person = people.get(_pointer(session.read(handle + 0xC8, 8, row[1] + 0x80, handle, 0xD0)))
        return (_key(session, person, 0x1B0) or _key(session, person, 0x188)) if person else None
    # Texts such as "$ShipName_Police_Independent;" are no names of people.
    cache.pilots = {e: p for e, p in _each(session, rows['owners'], pilot).items() if not p.startswith('$')}
    cache.types = {**_each(session, rows[WAKE], wake), **_each(session, rows[LIMPET], limpet)}
    # The game asks for the name of a target first, and for that of an item last.
    cache.names = {**_each(session, rows['items'], item), **_each(session, rows['named'], target), **_each(session, rows[CARGO], canister),
                   **_each(session, rows[MATERIAL], lambda row: item(row, 0x1E8)), **_each(session, rows[WAKE], jumped),
                   **_each(session, rows['stations'], station)}


def _text_for(o: SpaceObject, look_up: Callable[[str], str | None]) -> str | None:
    key = o.name_key or ''
    if key.startswith('&'):  # already a text
        text: str | None = key[1:].rstrip(';')
    else:
        key = key.removeprefix('$').removesuffix(';')
        # Cargo is stored by its symbol, and its name stands under the symbol with "_Name".
        text = (look_up(f'{key}_Name') or look_up(key)) if o.kind == CARGO else look_up(key)
    text = (text or '').strip()
    return text if '$' not in text else None


def with_names(session: Any, objects: tuple[SpaceObject, ...], look_up: Callable[[str], str | None], known: dict[tuple[bool, str], tuple[str | None, float]],
               now: float) -> tuple[SpaceObject, ...]:
    """The same objects with the game's words for them. Without a text, the mod's own word for the kind has to do.

    ``known`` keeps the texts, so the game is asked once for each. The table of texts is large and is read in the first call.
    A text that was not found is looked for again after a while."""
    def place(o: SpaceObject) -> tuple[bool, str]:
        return o.kind == CARGO, o.name_key or ''
    new = {place(o): o for o in objects if o.name_key}
    new = {k: o for k, o in new.items() if k not in known or (not known[k][0] and now - known[k][1] >= NAME_AGAIN_S)}
    if new:
        found = _packet(session, lambda: {k: _text_for(o, look_up) for k, o in new.items()}, commands=6000, ms=3000) or {}
        known.update({k: (found.get(k) or None, now) for k in new})
    return tuple(replace(o, name=known[place(o)][0]) if o.name_key else o for o in objects)


def _learn_kinds(session: Any, recipe: dict[str, Any], entities: set[int], cache: SurroundingsCache) -> bool:
    """Find out what each entity is, and the types of ships. True once every list was read."""
    def lists() -> tuple[dict[int, str], dict[int, str]]:
        found: dict[int, str] = {}
        contents: dict[int, str] = {}
        for kind, place in recipe['kinds'].items():
            rows = [r for r in _entries(session, place) if r[0] in entities]
            found.update({r[0]: kind for r in rows if r[0] not in found})
            if kind != CHUNK or not rows:
                continue
            links = [_pointer(session.read(r[1] + 0x160, 8, r[3], r[4], r[5])) for r in rows]
            for row, link in zip(rows, links):
                if link:
                    made_of = chunk_contents(_text(session.read(link + 0x14, 0x70, row[1] + 0x160, link, 0x84)))
                    if made_of:
                        contents[row[0]] = made_of
        return found, contents

    def paints() -> dict[int, str]:
        found: dict[int, str] = {}
        for entity, at, _raw, slot, block, length in _entries(session, recipe['paint']):
            if entity not in entities or entity in cache.models:
                continue
            link = _pointer(session.read(at + 0x2F8, 8, slot, block, length))
            paint = _text(session.read(link + 0x14, 0x50, at + 0x2F8, link, 0x64)) if link else ''
            model = ship_model(paint)
            if model:
                found[entity] = model
                (cache.police.add if is_police(paint) else cache.police.discard)(entity)
        return found
    kinds = _packet(session, lists)
    if kinds is None:
        return False
    cache.kinds, cache.contents = kinds
    models = _packet(session, paints)
    cache.models.update(models or {})
    _learn_details(session, recipe, entities, cache)
    cache.models = {e: m for e, m in cache.models.items() if e in entities}
    return models is not None


def _find_rocks(session: Any, recipe: dict[str, Any], cache: SurroundingsCache) -> bool:
    """Read the places of all rocks. False if the ring is not there or was changing."""
    def links() -> dict[int, int] | None:
        managers = _entries(session, recipe['rings'])
        if not managers:
            return {}
        _entity, at, _raw, slot, block, length = managers[0]
        table = _pointer(session.read(at + 0x70, 8, slot, block, length))
        if not table:
            return {}
        first = session.read(table + 0x288, 16, at + 0x70, table, 0x298)
        node, count = _pointer(first), struct.unpack_from('<Q', first, 8)[0]
        out: dict[int, int] = {}
        owner, seen = table + 0x288, set()
        while node and node not in seen and len(seen) < min(count, _MOST_BLOCKS):
            seen.add(node)
            raw = session.read(node, _BLOCK, owner, node, _BLOCK)
            if struct.unpack_from('<Q', raw, 8)[0] != _BLOCK:
                return None  # not laid out as expected, so nothing here can be trusted
            for i in range(_FIRST, _BLOCK - _ENTRY + 1, _ENTRY):
                rock = _pointer(raw, i)
                if rock and rock != node + i:
                    out.setdefault(rock, node + i)
            owner, node = node, _pointer(raw)
        return out

    found = _packet(session, links)
    if found is None:
        return False
    if not found:
        cache.forget_rocks()
        cache.depleted, cache.empty_rocks = set(), set()
        return True
    rocks: dict[int, Vec3] = {}
    kind = session.module_base + recipe['rock_type']
    slots, wave = dict(found), [(rock, entry) for rock, entry in found.items()]
    for _ in range(_MOST_IN_ENTRY):
        following = []
        for i in range(0, len(wave), 256):  # the game may change an entry meanwhile, which spoils the whole packet
            part = wave[i:i + 256]
            for _try in range(3):
                raws = _packet(session, lambda part=part: _read_batch_chunked(session, [(r, 0x70, slots[r], r, 0x70) for r, _entry in part]))
                if raws is not None:
                    break
            else:
                return False  # the rocks from the last time are better than a part of them
            for (rock, entry), raw in zip(part, raws):
                place = struct.unpack_from('<3f', raw, 0x60)
                if struct.unpack_from('<Q', raw)[0] != kind or not _finite_vec3(place):
                    continue
                rocks[rock] = place
                after = _pointer(raw, 0x18)
                if after and after != entry and after not in slots:
                    slots[after] = rock + 0x18
                    following.append((after, entry))
        if not following:
            break
        wave = following
    if not rocks:
        return False
    cache.rocks, cache.slots = rocks, {r: slots[r] for r in rocks}
    cache.sizes = {r: s for r, s in cache.sizes.items() if r in rocks}
    return True


def _refresh_rocks(session: Any, recipe: dict[str, Any], cache: SurroundingsCache, own: Vec3) -> list[tuple[int, Vec3]] | None:
    """The nearest rocks where they are now. One rock is read again to see whether the game has moved its origin."""
    if not cache.rocks:
        return []
    kind = session.module_base + recipe['rock_type']
    anchor = next(iter(cache.rocks))
    raw = _packet(session, lambda: session.read(anchor, 0x70, cache.slots[anchor], anchor, 0x70))
    if raw is None or struct.unpack_from('<Q', raw)[0] != kind:
        cache.forget_rocks()
        cache.field_at = -1e9
        return None
    now, before = struct.unpack_from('<3f', raw, 0x60), cache.rocks[anchor]
    shift = tuple(a - b for a, b in zip(now, before))
    if not _finite_vec3(shift):
        return None
    if math.hypot(*shift) > 0.5:
        cache.rocks = {r: tuple(a + b for a, b in zip(p, shift)) for r, p in cache.rocks.items()}
    near = sorted((math.dist(own, p), r) for r, p in cache.rocks.items())[:MOST_ROCKS]
    near = [r for d, r in near if d <= ROCK_LIMIT_M]
    new = [r for r in near if r not in cache.sizes]
    if new:
        _learn_sizes(session, recipe, cache, new)
    return [(r, cache.rocks[r]) for r in near]


def _learn_sizes(session: Any, recipe: dict[str, Any], cache: SurroundingsCache, rocks: list[int]) -> None:
    def work() -> dict[int, float]:
        links = _read_batch_chunked(session, [(r + 0x98, 8, cache.slots[r], r, 0xA0) for r in rocks])
        bodies = [(r, _pointer(raw)) for r, raw in zip(rocks, links)]
        bodies = [(r, b) for r, b in bodies if b]
        out = {}
        for (rock, _body), raw in zip(bodies, _read_batch_chunked(session, [(b, 0x60, r + 0x98, b, 0x60) for r, b in bodies])):
            low, high = struct.unpack_from('<f', raw, 0x40)[0], struct.unpack_from('<f', raw, 0x50)[0]
            half = (high - low) / 2
            if struct.unpack_from('<Q', raw)[0] == session.module_base + recipe['body_type'] and _pointer(raw, 0x30) == rock and 1 < half < 5000:
                out[rock] = half * ROCK_BOX_SHARE
        return out
    found = _packet(session, work)
    if found is not None:
        cache.sizes.update({r: found.get(r, 0.0) for r in rocks})


def _in_use(session: Any, slot: int, head: bytes, fill: int, each: int) -> list[tuple[int, int, int, int]]:
    """Where the entries of one of the game's tables are, as the address, the slot, the table and its size.

    ``head`` is how many entries there are, the room and the address. The table starts with one bit for each place in use."""
    count, room, _at = struct.unpack('<3Q', head)
    table = _pointer(head, 16)
    if not count:
        return []
    if not table or not count <= room <= _MOST_MINED:
        raise ValueError('a table of rocks is not laid out as expected')
    start = (room // 8 + fill - 1) & -fill
    size = start + room * each
    marks = session.read(table, start, slot, table, size)
    used = [i for i in range(room) if marks[i >> 3] >> (i & 7) & 1]
    if len(used) != count:
        raise ValueError('a table of rocks is not laid out as expected')
    return [(table + start + i * each, slot, table, size) for i in used]


def _own_mining(session: Any, recipe: dict[str, Any], sensor: int, scanner_type: int) -> Row | None:
    """The part of our own ship that keeps count of what it has mined."""
    ship = _pointer(session.object_fields(sensor, scanner_type, ((_ENTITY, 8),))[(_ENTITY, 8)])
    kind = session.module_base + recipe['mining_type']
    return next((r for r in _entries(session, recipe['mining']) if r[0] == ship and _pointer(r[2]) == kind), None)


def _mined_rocks(session: Any, row: Row) -> dict[bytes, bool]:
    """The rocks that our own ship has mined, and whether nothing is left in them."""
    out = {}
    entries = _in_use(session, row[1] + 0x1A8, session.read(row[1] + 0x198, 24, *row[3:]), 16, _MINED)
    for raw in _read_batch_chunked(session, [(e[0], 0x54, *e[1:]) for e in entries]):
        left, had = struct.unpack_from('<2f', raw, 0x4C)
        out[raw[:_NUMBER_SIZE]] = had >= 1.0 and left <= 0.0
    return out


def _listed_rocks(session: Any, row: Row, told: set[bytes]) -> set[bytes]:
    """The rocks on the server's list of depleted ones that the pilot was told about. These are the ones in ``told``, and the last rock
    that was hit."""
    hit = session.read(row[1] + 0x3D8, _NUMBER_SIZE, *row[3:])
    wanted = told | ({hit} if any(hit[:8]) else set())
    if not wanted:
        return set()
    cells, out = {n[:8] for n in wanted}, set()
    entries = _in_use(session, row[1] + 0x228, session.read(row[1] + 0x218, 24, *row[3:]), 8, 0x30)
    for (at, *_owner), raw in zip(entries, _read_batch_chunked(session, [(e[0], 0x30, *e[1:]) for e in entries])):
        if raw[:8] in cells:
            rocks = _in_use(session, at + 0x20, raw[0x10:0x28], 8, 4)
            out.update(raw[:8] + number for number in _read_batch_chunked(session, [(r[0], 4, *r[1:]) for r in rocks]))
    return out & wanted


def _find_depleted(session: Any, recipe: dict[str, Any], sensor: int, scanner_type: int, cache: SurroundingsCache, near: list[int]) -> None:
    """Which of these rocks are depleted and known to be so by the pilot. If a reading fails, what was known before still holds."""
    row = _packet(session, lambda: _own_mining(session, recipe, sensor, scanner_type))
    if row is not None:  # two packets, so that trouble with the list does not spoil what the ship itself has counted
        mined = _packet(session, lambda: _mined_rocks(session, row)) or {}
        listed = _packet(session, lambda: _listed_rocks(session, row, cache.told)) or set()
        cache.depleted = {n for n in cache.depleted if mined.get(n, True)} | {n for n, empty in mined.items() if empty} | listed
        cache.told |= cache.depleted
    if not cache.depleted:
        cache.empty_rocks = set()
        return
    # The numbers are read again every time, because the game may use the address of a rock for another one.
    numbers = _packet(session, lambda: _read_batch_chunked(session, [
        (r + _NUMBER, _NUMBER_SIZE, cache.slots[r], r, _NUMBER + _NUMBER_SIZE) for r in near]))
    if numbers is not None:
        cache.empty_rocks = {r for r, number in zip(near, numbers) if number in cache.depleted}


def _learn_bodies(session: Any, slot: int, count: int, rows_at: int) -> tuple[tuple[int, int, str, str], ...]:
    """The stars, planets and moons of a system. ``slot`` holds the address of the list."""
    raw = session.read(rows_at, count * 16, slot, rows_at, count * 16)
    links = [_pointer(raw, k * 16 + 8) for k in range(count)]
    told = _read_batch_chunked(session, [(d, 0x30, rows_at + k * 16 + 8, d, 0x30) for k, d in enumerate(links) if d])
    about = dict(zip((k for k, d in enumerate(links) if d), told))
    types = {k: struct.unpack_from('<I', a, 0x20)[0] for k, a in about.items()}
    parent: dict[int, int] = {}
    for k in range(count):
        first, children = struct.unpack_from('<II', raw, k * 16)
        parent.update({c: k for c in range(first, min(first + children, count))})
    out = []
    for k, a in about.items():
        if types[k] in (1, 2):
            kind = STAR if types[k] == 1 else MOON if types.get(parent.get(k, -1)) == 2 else PLANET
            out.append((k, struct.unpack_from('<Q', a, 0x18)[0], kind, _letters(session, links[k] + 0x28, _pointer(a, 0x28))))
    return tuple(out)


def _find_bodies(session: Any, scanner_type: int, model_at: int, cache: SurroundingsCache, sensors: Any, marks: tuple) -> list[SpaceObject]:
    """The stars, planets and moons that the scanner marks in supercruise. The mark has the direction, and the model name and distance."""
    def work() -> list[tuple[tuple[int, int, str, str], Vec3]]:
        slot = sensors.sensor_addr + model_at
        model = _pointer(session.object_fields(sensors.sensor_addr, scanner_type, ((model_at, 8),))[(model_at, 8)])
        if not model:
            return []
        head = session.read(model + 0x258, 0x158, slot, model, 0x3B0)
        number, count, places = struct.unpack_from('<Q', head)[0], struct.unpack_from('<Q', head, 0x128)[0], _pointer(head, 0x130)
        rows, rows_at = struct.unpack_from('<Q', head, 0x148)[0], _pointer(head, 0x150)
        if not (0 < count == rows <= _MOST_BODIES and places and rows_at):
            return []
        if cache.system != (number, count, rows_at):
            cache.bodies = _learn_bodies(session, model + 0x3A8, count, rows_at)
            cache.system = (number, count, rows_at)
        found = _read_batch_chunked(session, [
            (places + b[0] * _PLACE + _PLACE_AT, 24, model + 0x388, places, count * _PLACE) for b in cache.bodies])
        return [(b, struct.unpack('<3d', raw)) for b, raw in zip(cache.bodies, found)]

    found = _packet(session, work)
    if found is None:
        cache.system = None  # what was learned in a packet that failed can't be trusted
        return []
    seen = [(b, _seen_from_ship(place, sensors.own_pos, sensors.own_axes)) for b, place in found]
    pairs = []
    for i, (x, y, z, star) in enumerate(marks):
        size = math.hypot(x, y, z)
        for b, view in seen if size > 1e-6 else ():
            if view is not None and star == (b[2] == STAR):
                fits = (x * view[1][0] + y * view[1][1] + z * view[1][2]) / size
                if fits >= MARK_FITS:
                    pairs.append((fits, i, b, view))
    out: list[SpaceObject] = []
    used: set[tuple[str, int]] = set()
    for _fits, i, b, view in sorted(pairs, key=lambda p: -p[0]):
        if ('mark', i) not in used and ('body', b[1]) not in used:
            used |= {('mark', i), ('body', b[1])}
            out.append(SpaceObject(('body', b[1]), b[2], view[0], view[1], name=b[3] or None))
    return out


def _seen_from_ship(place: Vec3, own: Vec3, axes: tuple[Vec3, Vec3, Vec3]) -> tuple[float, Vec3] | None:
    away = [a - b for a, b in zip(place, own)]
    distance = math.hypot(*away)
    if not math.isfinite(distance) or distance < 1e-3:
        return None
    return distance, tuple(sum(x * y for x, y in zip(away, axis)) / distance for axis in axes)


def read_surroundings(session: Any, sensors: Any, *, build_id: str | None, cache: SurroundingsCache, now: float,
                      affiliations: dict[int, str] | None = None, body_marks: tuple = ()) -> tuple[SpaceObject, ...] | None:
    """Everything around the ship, nearest first. None on a build whose places are not known."""
    recipe = KNOWN_SURROUNDINGS_BY_BUILD.get(build_id or '')
    if recipe is None or sensors is None:
        return None
    contacts = (*sensors.contacts, *getattr(sensors, 'far_contacts', ()))
    entities = {c.entity for c in contacts if c.entity}
    news = any(e not in cache.kinds and e not in cache.models for e in entities)
    if entities and now - cache.kinds_at >= (KINDS_EVERY_S if news else 5 * KINDS_EVERY_S):
        cache.kinds_at = now
        _learn_kinds(session, recipe, entities, cache)
    if not entities:  # the game may use an address again for another thing
        cache.kinds, cache.models, cache.contents, cache.types, cache.names, cache.pilots = {}, {}, {}, {}, {}, {}
    details = {SHIP: cache.models, CHUNK: cache.contents}
    out = []
    for c in contacts:
        if c.flags & FLAG_SHIP == FLAG_SHIP:
            kind = SHIP
        elif c.flags & FLAG_STATION:
            kind = STATION
        else:  # beacons and wrecks stay in place just as wakes do, so what is in none of the lists has no known kind
            kind = cache.kinds.get(c.entity) or UNKNOWN
        name_key, own_name = cache.names.get(c.entity, (None, False)) if kind != SHIP else (None, False)
        out.append(SpaceObject(
            key=('contact', c.handle_obj), kind=kind, distance_m=c.distance_m, unit_ruf=c.unit_xyz,
            model=details.get(kind, cache.types).get(c.entity), police=c.entity in cache.police, affiliation=(affiliations or {}).get(c.handle_obj), is_target=c.is_locked,
            name_key=name_key, own_name=own_name, pilot=cache.pilots.get(c.entity) if kind == SHIP else None))
    axes = getattr(sensors, 'own_axes', None)
    scanner = KNOWN_SENSOR_RECIPES_BY_BUILD[build_id or '']['sensor_vtable_rva']
    if axes is not None and body_marks:
        out += _find_bodies(session, scanner, recipe['system'], cache, sensors, body_marks)
    if axes is not None:
        if now - cache.field_at >= FIELD_EVERY_S:
            cache.field_at = now
            _find_rocks(session, recipe, cache)
        rocks = _refresh_rocks(session, recipe, cache, sensors.own_pos) or []
        if rocks and now - cache.depleted_at >= DEPLETED_EVERY_S:
            cache.depleted_at = now
            _find_depleted(session, recipe, sensors.sensor_addr, scanner, cache, [r for r, _place in rocks])
        for rock, place in rocks:
            seen = _seen_from_ship(place, sensors.own_pos, axes)
            if seen is not None:
                size = cache.sizes.get(rock) or None
                out.append(SpaceObject((ROCK, rock), ROCK, max(0.0, seen[0] - (size or 0.0)), seen[1], size_m=size, depleted=rock in cache.empty_rocks))
    return tuple(sorted(out, key=lambda o: o.distance_m))
