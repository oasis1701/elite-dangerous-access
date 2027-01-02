"""Every star around a place, from the game's own index of space, wherever the Galaxy Map's camera looks.

Worked out on build ``b1e9c86c`` on 2026-12-26. ``GalaxySystem`` holds a table from the ID of a cell of space to the cell. A cell is a cube
with an edge of 10 light years times 1, 2, 4 and so on up to 128, and a star lies in one cell of one size, by its mass.

- ``GalaxySystem`` +0xB0: buckets, +0xB8: their number. The bucket is ``wang_hash_u64(ID) % number``.
- Entry: next entry, ID, cell. The last entry of a bucket points back into the buckets.
- Cell +0x20: ID, +0x30: list of pointers to star records, +0x38: their number.
- Star record (0x60 bytes) +0x00: SystemAddress, +0x08: name, +0x24: the record this star belongs to when it is a companion, otherwise -1,
  +0x40: star class and position.
- Inhabited systems: ``GalaxySystem`` +0x128, there +0x328, there +0x00: rows of 0x70 bytes and +0x08: their number, 21,239 with some
  uninhabited ones. Row +0x00: SystemAddress, +0x08: name where the system has one of its own that its star record lacks, such as "Arare",
  +0x10: 2 to 4 for what is probably the allegiance and -1 where nobody lives.
"""
from __future__ import annotations

import itertools
import math
import struct
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from native.datastore_bridge import _batch_chunks, _is_plausible_user_ptr, _read_chunked

from .route_reader import _SOL_ORIGIN, decode_route_star_pos, decode_star_class

Place = tuple[float, float, float]
LEVELS = 8
CELL_LY = 10
MOST_ENTRIES = 40  # in one bucket
MOST_STARS = 8000  # in one cell, which is what one read can hold
MOST_CELLS_KEPT = 2000
ROW, MOST_ROWS = 0x70, 60_000
# Frontier's own test systems. They stand around Sol in the data, and nothing in their records was found that tells them from real ones.
NOT_REAL = frozenset({'SingleLightTest', 'BinaryLightTest', 'Test', 'Test2', 'Test3', 'TestRender', 'AssetViewerSystem'})


@dataclass(frozen=True)
class IndexedStar:
    system_address: int
    grid: Place  # the game's own coordinates
    star_pos: Place  # from Sol, as in the journal
    star_class: str
    record: int
    slot: int  # where the pointer to the record stands
    name_ptr: int


def cell_id(level: int, x: int, y: int, z: int) -> int:
    """The ID of the cell with these numbers, counted in cells of its own size."""
    return level | z << 3 | y << (17 - level) | x << (30 - 2 * level)


def cell_of_system(address: int) -> int:
    return address & ((1 << (44 - 3 * (address & 7))) - 1)


def cells_around(place: Place, radius: float) -> list[int]:
    ids = []
    for level in range(LEVELS):
        edge = CELL_LY << level
        ranges = [range(max(0, math.floor((p + o - radius) / edge)), math.floor((p + o + radius) / edge) + 1)
                  for p, o in zip(place, _SOL_ORIGIN)]
        ids += [cell_id(level, *numbers) for numbers in itertools.product(*ranges)]
    return ids


class StarIndex:
    def __init__(self, hash_id: Callable[[int], int], unpack_place: Callable[..., Place]) -> None:
        self._hash, self._unpack = hash_id, unpack_place
        self.invalidate()

    def invalidate(self) -> None:
        self._kept: dict[int, tuple[tuple[int, int], tuple[IndexedStar, ...]]] = {}
        self._staged: dict[int, tuple[tuple[int, int], tuple[IndexedStar, ...]]] = {}
        self._names: dict[int, tuple[int, int]] | None = None  # address: where the pointer to the name stands, and the pointer
        self._staged_names: dict[int, tuple[int, int]] | None = None

    @staticmethod
    def _read(session: Any, requests: list[tuple[int, int, int, int, int]]) -> list[bytes]:
        return [blob for group in _batch_chunks(session, requests) for blob in session.read_batch(group)]

    def read(self, session: Any, system: int, slot: int, slab: int, ids: Iterable[int]) -> dict[int, tuple[IndexedStar, ...]]:
        """The stars of each cell that is loaded. ``keep`` them once the packet is known to be good."""
        self._staged, self._staged_names = {}, None  # what a packet that failed has left
        ids = list(dict.fromkeys(ids))
        buckets, number = struct.unpack('<QQ', session.read(system + 0xB0, 16, slot, slab, system - slab + 0xC0))
        if not _is_plausible_user_ptr(buckets) or not 0 < number <= 1 << 22:
            raise ValueError('star_index_not_found')
        end = buckets + number * 8
        slots = [buckets + self._hash(i) % number * 8 for i in ids]
        firsts = self._read(session, [(s, 8, system + 0xB0, buckets, number * 8) for s in slots])
        chains = [(i, s, struct.unpack('<Q', b)[0]) for i, s, b in zip(ids, slots, firsts)]
        cells: list[tuple[int, int, int]] = []
        for _ in range(MOST_ENTRIES):
            chains = [c for c in chains if _is_plausible_user_ptr(c[2]) and not buckets <= c[2] < end]
            if not chains:
                break
            following = []
            for (wanted, _, entry), blob in zip(chains, self._read(session, [(e, 24, s, e, 0x20) for _, s, e in chains])):
                after, found, cell = struct.unpack('<QQQ', blob)
                if found != wanted:
                    following.append((wanted, entry, after))
                elif _is_plausible_user_ptr(cell):
                    cells.append((wanted, entry + 0x10, cell))
            chains = following
        lists = []
        for (wanted, _, cell), blob in zip(cells, self._read(session, [(c, 0x40, s, c, 0x60) for _, s, c in cells])):
            found, pointers, count = struct.unpack_from('<Q', blob, 0x20)[0], *struct.unpack_from('<QQ', blob, 0x30)
            if found != wanted or count > MOST_STARS or (count and not _is_plausible_user_ptr(pointers)):
                raise ValueError('star_cell_not_plausible')
            lists.append((wanted, cell, pointers, count))
        out = {i: () for i, _, _, count in lists if not count}
        new = []
        for i, cell, pointers, count in lists:
            if count:
                kept = self._kept.get(i)
                if kept is not None and kept[0] == (pointers, count):
                    out[i] = kept[1]
                else:
                    new.append((i, cell, pointers, count))
        blobs = self._read(session, [(p, n * 8, c + 0x30, p, n * 8) for _, c, p, n in new])
        records = [(i, p + k * 8, r) for (i, _, p, n), blob in zip(new, blobs) for k, r in enumerate(struct.unpack(f'<{n}Q', blob))]
        stars: dict[int, list[IndexedStar]] = {i: [] for i, *_ in new}
        for (i, at, record), blob in zip(records, self._read(session, [(r, 0x48, at, r, 0x60) for _, at, r in records])):
            star = self._star(blob, record, at)
            if star is not None:
                stars[i].append(star)
        self._staged = {i: ((p, n), tuple(stars[i])) for i, _, p, n in new}
        out.update((i, found) for i, (_, found) in self._staged.items())
        return out

    def keep(self) -> None:
        if len(self._kept) > MOST_CELLS_KEPT:
            self._kept = {}
        self._kept.update(self._staged)
        self._names = self._names or self._staged_names

    def own_names(self, session: Any, system: int, slot: int, slab: int, addresses: list[int]) -> dict[int, str]:
        """The names of inhabited systems whose star records have none."""
        if not addresses:
            return {}
        rows = self._names
        if rows is None:
            rows = self._staged_names = self._read_rows(session, system, slot, slab)
        wanted = [(a, *rows[a]) for a in addresses if a in rows]
        blobs = self._read(session, [(p, 48, at, p, 0x60) for _, at, p in wanted])
        return {a: name for (a, _, _), b in zip(wanted, blobs) if (name := b.split(b'\x00', 1)[0].decode('utf-8', 'replace'))}

    @staticmethod
    def _read_rows(session: Any, system: int, slot: int, slab: int) -> dict[int, tuple[int, int]]:
        first = struct.unpack('<Q', session.read(system + 0x128, 8, slot, slab, system - slab + 0x130))[0]
        if not _is_plausible_user_ptr(first):
            return {}
        second = struct.unpack('<Q', session.read(first + 0x328, 8, system + 0x128, first, 0x330))[0]
        if not _is_plausible_user_ptr(second):
            return {}
        table, count = struct.unpack('<QQ', session.read(second, 16, first + 0x328, second, 0x10))
        if not _is_plausible_user_ptr(table) or not 0 < count <= MOST_ROWS:
            return {}
        raw = _read_chunked(session, table, count * ROW, second, table, count * ROW)
        rows, odd = {}, 0
        for i in range(count):
            address, name, lived_in = struct.unpack_from('<QQq', raw, i * ROW)
            odd += not -1 <= lived_in < 64
            if 0x10000 < name < 1 << 47:
                rows[address] = (table + i * ROW + 8, name)
        return rows if odd * 100 <= count else {}  # 4 rows of 4.5.0.2 are odd, and with many it is not the table it is taken for

    def _star(self, blob: bytes, record: int, slot: int) -> IndexedStar | None:
        address, name_ptr = struct.unpack_from('<QQ', blob, 0)
        kind, x, y, z = struct.unpack_from('<HHHH', blob, 0x40)
        if struct.unpack_from('<i', blob, 0x24)[0] != -1:
            return None  # a companion is part of the main star's system
        grid = self._unpack(address, x, y, z)
        place = decode_route_star_pos(*grid)
        return None if place is None else IndexedStar(
            address, grid, place, decode_star_class(kind & 0x3F) or '', record, slot, name_ptr)
