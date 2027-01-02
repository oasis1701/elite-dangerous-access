"""Everything on the open System Map, the pointer, the place under it, and where the ship's route ends.

Worked out on build ``b1e9c86c`` on 2026-12-30 in Owaha and AY Indi. ``SystemMap`` +0x218 leads to the top of a tree of places. In a place:

- +0x10: the game's description of a star, planet, moon, belt or station, with the kind at +0x20 and the name at +0x28.
- +0x40, +0x48: how many places belong to it, and the list of them. +0x60, +0x68: the same for what stands on the ground.
- +0xB0, +0xB8: where it is on the map, across and down, in the units of the pointer.
- +0xA0: on the ground, the way there from the middle of the planet: east, towards the player, north.
- +0x140: the system's number with the body's number from bit 55 on.

The rest depends on the type of the place, see ``_MORE``. Installations have their name at +0x8B0, and at +0x8C4 what they are, because
megaships, Titans and construction sites share their type. Carriers and the ground have the number of their record at +0x600.
A group of carriers has its number of carriers at +0x1F8 and the list of them at +0x200.

After zooming in on a planet, ``SystemMap`` +0x2A8 is 1 and +0x228 leads to the planet. ``SystemMapCamera`` +0x180 is then the way the view
looks, and the game picks the place on the ground that lies straight ahead.

The Orrery View has the same tree at ``SystemMapOrrery`` +0x248, and ``SystemMap`` and its camera are empty then. The Architect View uses
``SystemMap`` as well, which nobody has checked yet.

``SystemMapObjectStore`` +0x230 leads to what the game knows about the shown system. +0x1C8 there is a number of groups and +0x1D0 their
list. A group has at +0xC0 the first of its records, which hang together as a binary tree: +0x0 and +0x8 lead to the next ones, +0x20 is
the number of the record and +0x30 the name.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
import math
import struct
import time
from typing import Any

from native.component_lists import packet, pointer
from native.frontier_tokens import clean_frontier_text
from native.sensor_transforms import _read_batch_chunked as read_all
from native.ui_root import CobraComponentPoolSpec, CobraPoolRegistry

from .models import MapPlace, SystemMapSnapshot

_BUILD = 'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'
KNOWN_SYSTEM_MAP_POOLS_BY_BUILD: dict[str, tuple[CobraComponentPoolSpec, ...]] = {
    _BUILD: (
        CobraComponentPoolSpec('SystemMap', 0x6026970, vtable_rva=0x55E8ED0),
        CobraComponentPoolSpec('SystemMapOrrery', 0x60A3090, vtable_rva=0x55EEB98),
        CobraComponentPoolSpec('SystemMapCamera', 0x6026880, vtable_rva=0x55E79A0),
        CobraComponentPoolSpec('SystemMapUIComponent', 0x60A2B90, vtable_rva=0x55E7D68),
        CobraComponentPoolSpec('SystemMapObjectStore', 0x60A2F80, vtable_rva=0x55EC3B0),
        # Written out, because the tool for a new version carries over only what stands in the table.
        CobraComponentPoolSpec('PlayerRouteManager', 0x605BA70, vtable_rva=0x5350588),
        CobraComponentPoolSpec('StellarForgeLiveManager', 0x60A71E0, vtable_rva=0x55F6178),
    ),
}
KNOWN_MAP_PLACE_TYPES_BY_BUILD: dict[str, dict[str, int]] = {
    _BUILD: {
        'star': 0x55EA868, 'centre': 0x55E9968, 'planet': 0x55EA658, 'belt': 0x55E94B0, 'station': 0x55EAA78, 'installation': 0x55E9E30,
        'carrier': 0x55EA248, 'carriers': 0x55EA450, 'ground': 0x55EAC80, 'slot': 0x55EA040,
        'base': 0x55E8AF0,  # what all of these are made from. A place has it only while the game builds or removes it
    },
}
# What a place of one of these types has besides the rest: where it starts, and how long it is.
_MORE = {'installation': (0x8B0, 0xD0), 'carrier': (0x600, 0x2E8), 'carriers': (0x1E0, 0x28), 'ground': (0x600, 0xD0), 'slot': (0x1E8, 0x2B0)}
# The numbers by which the game picks the picture and the words. No megaship, Titan or construction site was open yet when this was written.
_STRUCTURES = {0: 'titan', 1: 'megaship', 2: 'installation', 3: 'colony_ship', 4: 'construction', 5: 'construction'}
_FREE_SLOTS, _FIRST_PORT = (0, 1), 2
MOST_PLACES, MOST_GROUPS, MOST_RECORDS = 600, 100, 600  # our own choice, far above what was seen. AY Indi had 57 records
TREE_EVERY_S = 1.0  # our own choice: how long the tree is kept while only the pointer moves
ATTEMPTS = 3
_NODE, _RECORD, _MOST_LETTERS, _MOST_PROGRAM = 0x200, 0x38, 200, 1 << 28


def _q(raw: bytes, at: int) -> int:
    return struct.unpack_from('<Q', raw, at)[0]


def _texts(session: Any, slots: dict[Any, tuple[int, int]]) -> dict[Any, str]:
    """The texts behind some pointers. A slot is where the pointer stands, with the pointer. The length comes first, the letters at +0x14."""
    wanted = [(key, slot, at) for key, (slot, at) in slots.items() if at]
    heads = read_all(session, [(at, 0x14, slot, at, 0x14) for _key, slot, at in wanted])
    long = [(key, slot, at, _q(head, 0)) for (key, slot, at), head in zip(wanted, heads) if 0 < _q(head, 0) <= _MOST_LETTERS]
    letters = read_all(session, [(at + 0x14, size, slot, at, 0x14 + size) for _key, slot, at, size in long])
    return {key: raw.decode('utf-8', 'replace').strip('\0') for (key, *_rest), raw in zip(long, letters)}


def _on_globe(way: tuple[float, float, float]) -> tuple[float, float] | None:
    """How far east and north this way out of the middle of a planet leads."""
    x, front, y = way
    long = math.sqrt(x * x + front * front + y * y)
    return (math.atan2(x, front), math.asin(max(-1.0, min(1.0, y / long)))) if math.isfinite(long) and long > 1e-6 else None


def _system_name(top: MapPlace) -> str:
    """The common centre of several stars is called like the system with their letters behind it, such as "AY Indi AB"."""
    name, _, letters = (top.name or '').rpartition(' ')
    return name if top.kind == 'centre' and name and letters.isalpha() and letters.isupper() else top.name or ''


class NativeSystemMapReader:
    def __init__(self) -> None:
        self._registry = CobraPoolRegistry(KNOWN_SYSTEM_MAP_POOLS_BY_BUILD)
        self._kept: tuple[int, float, SystemMapSnapshot] | None = None  # the top of the tree, when it was read, and the reading
        self._names_kept: tuple[Any, dict[int, str]] | None = None  # which list the names are from, and the names

    def invalidate(self) -> None:
        self._registry.invalidate()
        self._kept = self._names_kept = None

    def read(self, session: Any, game: dict[str, Any] | None) -> SystemMapSnapshot | None:
        """None when the map is closed or still loading, or when anything moved while it was read."""
        build = str(getattr(session, 'build_id', '') or (game or {}).get('build_id') or '') if session is not None else ''
        if build not in KNOWN_SYSTEM_MAP_POOLS_BY_BUILD:
            return None
        for attempt in range(ATTEMPTS):  # the pointer may move in the middle of a reading
            # One address that can't be read spoils the whole reading, so the second try leaves unknown places alone and the last one all names.
            guess, with_names = attempt == 0, attempt < ATTEMPTS - 1
            names = self._names_kept
            found = packet(session, lambda: self._read(session, {**(game or {}), 'build_id': build}, build, with_names, guess))
            if found is not None:
                self._kept = found
                return found[2] if found[2].top is not None or found[2].loading else None
            self._names_kept = names  # those of this reading may be torn
        self._kept = None
        return None

    def _anchor(self, session: Any, name: str, at: int, offset: int, build: str) -> tuple[int, int, int]:
        """Owner slot, block and length that allow a read up to ``offset`` in a component."""
        spec = next(s for s in KNOWN_SYSTEM_MAP_POOLS_BY_BUILD[build] if s.name == name)
        cached = self._registry._slot_cache.get(name)
        slab = cached[0] if cached is not None else at - spec.instance_offset
        return session.module_base + spec.pool_rva + spec.slab_offset, slab, at - slab + offset

    def _read(self, session: Any, game: dict[str, Any], build: str, with_names: bool, guess: bool) -> tuple[int, float, SystemMapSnapshot] | None:
        """The top of the tree, when the tree was read, and the reading, which has no top while the map is closed. None to try again."""
        closed = 0, 0.0, SystemMapSnapshot(captured_mono=time.monotonic(), system=0, name='', top=None, pointer=(0.0, 0.0))
        # These two first, because they are asked for all the time while the Galaxy Map is open.
        views = self._registry.resolve_active_components(session, game, names=('SystemMap', 'SystemMapOrrery'))
        if not views:
            return closed
        view = 'map' if 'SystemMap' in views else 'orrery'
        parts = self._registry.resolve_active_components(session, game)
        if not {'SystemMapUIComponent', *(('SystemMap', 'SystemMapCamera') if view == 'map' else ('SystemMapOrrery',))} <= parts.keys():
            return closed

        def field(name: str, offset: int, size: int = 8) -> bytes:
            at = parts[name]
            return session.read(at + offset, size, *self._anchor(session, name, at, offset + size, build))

        slot = parts['SystemMap'] + 0x218 if view == 'map' else parts['SystemMapOrrery'] + 0x248
        top = pointer(field('SystemMap', 0x218) if view == 'map' else field('SystemMapOrrery', 0x248))
        if not top:
            return 0, 0.0, replace(closed[2], loading=True)
        across = down = 0.0
        around, looks = 0, None
        if view == 'map':
            across, _, down = struct.unpack('<3f', field('SystemMapCamera', 0x110, 12))
            if not (math.isfinite(across) and math.isfinite(down)):
                return None
            around = pointer(field('SystemMap', 0x228)) if struct.unpack('<I', field('SystemMap', 0x2A8, 4))[0] == 1 else 0
            looks = _on_globe(tuple(-v for v in struct.unpack('<3f', field('SystemMapCamera', 0x180, 12)))) if around else None
        end, record = struct.unpack('<QQ', field('PlayerRouteManager', 0x1C0, 16)) if 'PlayerRouteManager' in parts else (0, 0)
        now = {'captured_mono': time.monotonic(), 'view': view, 'pointer': (across, down), 'under': pointer(field('SystemMapUIComponent', 0x4B8)), 'opened': pointer(field('SystemMapUIComponent', 0x4C0)),
               'destination': end, 'destination_record': record if 0 < record < 1 << 63 else 0, 'around': around, 'face': looks or (0.0, 0.0),
               'ship_system': self._ship_system(session, parts['StellarForgeLiveManager'], field('StellarForgeLiveManager', 0x5D0))
               if 'StellarForgeLiveManager' in parts else 0}
        kept = self._kept
        if kept is not None and kept[0] == top and now['captured_mono'] - kept[1] < TREE_EVERY_S:
            return top, kept[1], replace(kept[2], destination_name=self._record_name(now['destination_record']), **now)
        nodes, slots, below, ground, cut = self._tree(session, slot, top)
        names = (self._names(session, parts['SystemMapObjectStore'] + 0x230, pointer(field('SystemMapObjectStore', 0x230)))
                 if with_names and 'SystemMapObjectStore' in parts else {})
        places = self._places(session, build, nodes, slots, (below, ground), names, with_names, guess)
        now['destination_name'] = names.get(now['destination_record'])
        tree = self._assemble(top, None, places, below, ground)
        if len(tree) != 1:
            return closed
        tree = kept[2].top if kept is not None and kept[2].top == tree[0] else tree[0]  # the same object while nothing changed
        return top, now['captured_mono'], SystemMapSnapshot(system=tree.number & (1 << 55) - 1, name=_system_name(tree), top=tree, cut=cut, **now)

    def _record_name(self, record: int) -> str | None:
        return self._names_kept[1].get(record) if self._names_kept is not None else None

    @staticmethod
    def _ship_system(session: Any, manager: int, raw: bytes) -> int:
        model = pointer(raw)
        return _q(session.read(model + 0x258, 8, manager + 0x5D0, model, 0x260), 0) if model else 0

    def _tree(self, session: Any, slot: int, top: int) -> tuple[dict[int, bytes], dict[int, int], dict[int, list[int]], dict[int, list[int]], bool]:
        """The bytes of every place, where its address stands, and what belongs to it and stands on it. Each place counts once, so a loop ends."""
        nodes: dict[int, bytes] = {}
        slots: dict[int, int] = {}
        below: dict[int, list[int]] = defaultdict(list)
        ground: dict[int, list[int]] = defaultdict(list)
        fresh, seen, cut = [(top, slot)], {top}, False
        while fresh:
            blobs = read_all(session, [(at, _NODE, where, at, _NODE) for at, where in fresh])
            slots.update(fresh)
            nodes.update((at, raw) for (at, _slot), raw in zip(fresh, blobs))
            lists = [(at, into, at + off + 8, pointer(raw, off + 8), _q(raw, off)) for (at, _slot), raw in zip(fresh, blobs)
                     for off, into in ((0x40, below), (0x60, ground))]
            lists = [row for row in lists if row[3] and row[4]]
            if any(row[4] > MOST_PLACES for row in lists):
                cut = True
            sizes = [min(row[4], MOST_PLACES) * 8 for row in lists]
            fresh = []
            for (at, into, _slot, start, _n), raw in zip(lists, read_all(session, [(r[3], size, r[2], r[3], size) for r, size in zip(lists, sizes)])):
                for i in range(0, len(raw), 8):
                    child = pointer(raw, i)
                    if not child or child in seen:
                        continue
                    if len(seen) >= MOST_PLACES:
                        cut = True
                        break
                    seen.add(child)
                    into[at].append(child)
                    fresh.append((child, start + i))
        return nodes, slots, below, ground, cut

    @staticmethod
    def _places(session: Any, build: str, nodes: dict[int, bytes], slots: dict[int, int], lists: tuple[dict, dict], names: dict[int, str], with_names: bool, guess: bool) -> dict[int, MapPlace]:
        """Every place by its address, without what belongs to it. What the game hides is left out. ``guess`` looks for the name of an unknown kind."""
        known = {rva: kind for kind, rva in KNOWN_MAP_PLACE_TYPES_BY_BUILD[build].items()}
        types = {at: _q(raw, 0) - session.module_base for at, raw in nodes.items()}
        kinds = {at: known.get(rva, 'unknown') for at, rva in types.items() if 0 < rva < _MOST_PROGRAM and known.get(rva) != 'base'}
        nodes = {at: nodes[at] for at in kinds}
        described = {at: d for at, raw in nodes.items() if (guess or kinds[at] != 'unknown') and (d := pointer(raw, 0x10))}
        bodies = dict(zip(described, read_all(session, [(d + 0x28, 8, at + 0x10, d, 0x30) for at, d in described.items()])))
        texts = _texts(session, {at: (described[at] + 0x28, pointer(raw)) for at, raw in bodies.items()})
        rows = [(at, *_MORE[kind]) for at, kind in kinds.items() if kind in _MORE]
        more = {at: (start, raw) for (at, start, _n), raw in zip(rows, read_all(session, [(at + start, n, slots[at], at, start + n) for at, start, n in rows]))}

        def number(at: int, offset: int, form: str = '<I') -> int:
            start, raw = more[at]
            return struct.unpack_from(form, raw, offset - start)[0]

        own = {'installation': 0x8B0, 'carrier': 0x700, 'ground': 0x6C0}  # a name, and twice the kind of port
        said = _texts(session, {at: (at + own[kinds[at]], pointer(struct.pack('<Q', number(at, own[kinds[at]], '<Q')))) for at in more if kinds[at] in own})
        moons = {child for at, children in lists[0].items() if kinds.get(at) == 'planet' for child in children}
        above = {child: at for part in lists for at, children in part.items() for child in children}
        groups = {at: (number(at, 0x200, '<Q'), number(at, 0x1F8, '<Q'), 'squadron' if number(at, 0x1E0, '<B') else 'carrier', _q(nodes[at], 0x140))
                  for at in more if kinds[at] == 'carriers'}
        inside = NativeSystemMapReader._carriers(session, groups, names) if with_names else {}
        out, on_ground = {}, {child for children in lists[1].values() for child in children}
        for at, raw in nodes.items():
            kind, name, count, strange, hidden = kinds[at], texts.get(at), 0, '', False
            face = _on_globe(struct.unpack_from('<3f', raw, 0xA0)) if at in on_ground else None
            if kind == 'unknown':
                strange = f'{types[at]:#x}'
            elif kind == 'planet' and at in moons:
                kind = 'moon'
            elif kind == 'installation':
                what, hidden, name = number(at, 0x8C4), number(at, 0x978, '<B'), said.get(at)
                kind = _STRUCTURES.get(what, 'unknown')
                strange = '' if what in _STRUCTURES else f'{types[at]:#x} {what}'
            elif kind == 'carrier':
                hidden, name = number(at, 0x8E5, '<B'), names.get(number(at, 0x600, '<Q'))
                kind = 'squadron' if said.get(at, '').endswith('Squadron') else kind
            elif kind == 'carriers':
                count = number(at, 0x1F8)
                kind = 'squadrons' if number(at, 0x1E0, '<B') else kind
            elif kind == 'ground':
                name = names.get(number(at, 0x600, '<Q'))
                kind = 'depot' if number(at, 0x6C8) == 2 else 'port' if said.get(at, '').startswith('PlanetPort') else 'settlement'
            elif kind == 'slot':
                what, hidden, around = number(at, 0x1F0), not number(at, 0x491, '<B'), texts.get(above.get(at, 0))
                name = 'Primary Port' if what == _FIRST_PORT else f'{around} Slot {number(at, 0x1F4)}' if what in _FREE_SLOTS and around else None  # the game's words
                if what not in (*_FREE_SLOTS, _FIRST_PORT):
                    kind, strange = 'unknown', f'{types[at]:#x} {what}'
            across, _, down = struct.unpack_from('<3f', raw, 0xB0)
            if not hidden and math.isfinite(across) and math.isfinite(down):
                out[at] = MapPlace(key=at, kind=kind, name=clean_frontier_text(name or '') or None, x=across, y=down, number=_q(raw, 0x140), count=count,
                                   inside=tuple(inside.get(at, ())), face=face, type=strange)
        return out

    @staticmethod
    def _carriers(session: Any, groups: dict[int, tuple[int, int, str, int]], names: dict[int, str]) -> dict[int, list[MapPlace]]:
        """The carriers of each group, from the address of its list, how many it has, their kind and the number of their planet."""
        lists = [(at, row[0], min(row[1], MOST_PLACES)) for at, row in groups.items() if row[1] and pointer(struct.pack('<Q', row[0]))]
        blobs = read_all(session, [(start, n * 8, at + 0x200, start, n * 8) for at, start, n in lists])
        members = [(at, start + i * 8, carrier) for (at, start, n), raw in zip(lists, blobs) for i in range(n) if (carrier := pointer(raw, i * 8))][:MOST_PLACES]
        inside: dict[int, list[MapPlace]] = defaultdict(list)
        for (group, _slot, at), raw in zip(members, read_all(session, [(at + 0x600, 8, slot, at, 0x608) for _g, slot, at in members])):
            inside[group].append(MapPlace(key=at, kind=groups[group][2], name=names.get(_q(raw, 0)), number=groups[group][3]))
        return inside

    def _names(self, session: Any, slot: int, about: int) -> dict[int, str]:
        """The names of the ports, settlements, installations and carriers by the number of their record."""
        if not about:
            return {}
        count, start = struct.unpack('<QQ', session.read(about + 0x1C8, 16, slot, about, 0x1D8))
        if not 0 < count <= MOST_GROUPS or not pointer(struct.pack('<Q', start)):
            return {}
        listed = session.read(start, count * 8, about + 0x1D0, start, count * 8)
        groups = [(start + i * 8, pointer(listed, i * 8)) for i in range(count)]
        heads = read_all(session, [(g + 0xB8, 16, where, g, 0xC8) for where, g in groups if g])
        which = about, start, tuple(heads)
        if self._names_kept is not None and self._names_kept[0] == which:
            return self._names_kept[1]
        rows = self._records(session, [(pointer(head, 8), g + 0xC0) for head, (_w, g) in zip(heads, [x for x in groups if x[1]])])
        texts = _texts(session, {at: (at + 0x30, pointer(row, 0x30)) for at, row in rows.items()})
        found = {_q(rows[at], 0x20): clean_frontier_text(name) for at, name in texts.items()}
        self._names_kept = which, found
        return found

    @staticmethod
    def _records(session: Any, roots: list[tuple[int, int]]) -> dict[int, bytes]:
        """Every record of these binary trees. Each counts once, so a loop ends."""
        rows: dict[int, bytes] = {}
        fresh = [(at, slot) for at, slot in roots if at]
        while fresh and len(rows) < MOST_RECORDS:
            blobs = read_all(session, [(at, _RECORD, slot, at, _RECORD) for at, slot in fresh])
            rows.update((at, raw) for (at, _slot), raw in zip(fresh, blobs))
            fresh = [(child, at + off) for (at, _slot), raw in zip(fresh, blobs) for off in (0, 8) if (child := pointer(raw, off)) and child not in rows]
        return rows

    def _assemble(self, at: int, parent: int | None, places: dict[int, MapPlace], below: dict, ground: dict) -> tuple[MapPlace, ...]:
        """The place with everything on it. What hangs on a hidden place moves up."""
        children = tuple(p for child in below.get(at, ()) for p in self._assemble(child, at, places, below, ground))
        if at not in places:
            return children
        return (replace(places[at], children=children, ground=tuple(places[g] for g in ground.get(at, ()) if g in places)),)
