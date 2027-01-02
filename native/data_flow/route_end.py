"""The place where a plotted route ends, when that is more than a star, such as a station in the last system.

Worked out on build ``b1e9c86c`` on 2026-12-30 and 31. ``NavigatorComponent``, which this code calls PlayerRouteManager, has at +0x1C0 the
system's number with the body's number from bit 55 on, and behind it the number of the record of a station, settlement or carrier, which is
its market ID in the journal. The record is -1 when the route ends at a star or a planet, and the first number is 512 when it ends at a system.

The game keeps no name there. It comes from the bookmark that was picked on the open Galaxy Map, from the open System Map, or from the
journals, when the player was at that place before.
"""
from __future__ import annotations

import json
import struct
from threading import Thread
from typing import Any, Callable

from elite_access.native_client import NativeReadError
from native.frontier_tokens import clean_frontier_text
from native.menu_watch_probe import PacketAnchorChanged
from native.ship_state.constants import _rethrow_if_packet_dead
from native.ui_root import CobraComponentPoolSpec, CobraPoolRegistry

from .mission_reader import _read_exact_cobra_ref_string
from .models import RouteEnd, RouteHop, SystemMapSnapshot

_BUILD = 'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'
KNOWN_ROUTE_END_POOLS_BY_BUILD: dict[str, tuple[CobraComponentPoolSpec, ...]] = {
    _BUILD: (
        CobraComponentPoolSpec('PlayerRouteManager', 0x605BA70, vtable_rva=0x5350588),
        CobraComponentPoolSpec('GalaxyMapUIComponent', 0x60A1040, vtable_rva=0x55D76E8),  # it is there only while the map is open
    ),
}
ROUTE_END_OFFSETS_BY_BUILD: dict[str, dict[str, int]] = {
    _BUILD: {'end': 0x1C0, 'picked_label': 0x698, 'picked_number': 0x6B0, 'picked_record': 0x6C0, 'picked_name': 0x6C8},
}
BODY_SHIFT = 55
MAP_LOOKS = 5  # our own choice: how many readings after a new end look for the bookmark on the map
_EVENTS = (b'"Docked"', b'"DockingRequested"', b'"DockingGranted"', b'"ApproachSettlement"', b'"Location"')

End = tuple[int, int]  # the number of the body, and that of the record or 0


def name_from_journals(record: int) -> str | None:
    """The name of a station, settlement or carrier where the player was before, the newest one first."""
    from elite_access.environment import journal_directory

    mark = b'"MarketID":%d,' % record
    for path in sorted(journal_directory().glob('Journal.*.log'), key=lambda p: p.stat().st_mtime, reverse=True):
        for line in reversed(path.read_bytes().splitlines()):
            if mark not in line or not any(event in line for event in _EVENTS):
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # the game is writing it right now
            key = 'Name' if entry.get('event') == 'ApproachSettlement' else 'StationName'
            name = clean_frontier_text(entry.get(f'{key}_Localised') or entry.get(key) or '')
            if name:
                return name
    return None


class RouteEndReader:
    def __init__(self, from_journals: Callable[[int], str | None] = name_from_journals) -> None:
        self._registry = CobraPoolRegistry(KNOWN_ROUTE_END_POOLS_BY_BUILD)
        self._from_journals = from_journals
        self._names: dict[End, str] = {}
        self._end: End | None = None
        self._looks = 0

    def invalidate(self) -> None:
        self.forget_places()
        self._end = None

    def forget_places(self) -> None:
        """Look for the components again, but keep the end and its name, which were not wrong."""
        self._registry.invalidate()

    def read_in_packet(self, session: Any, game: dict[str, Any], *, build_id: str) -> End | None:
        """The numbers of the end, or None when they can't be read."""
        at = ROUTE_END_OFFSETS_BY_BUILD.get(build_id)
        if at is None:
            return None
        game = {**(game or {}), 'build_id': build_id}
        try:
            raw = self._field(session, game, 'PlayerRouteManager', at['end'], 16)
            if raw is None:
                return None
            number, record = struct.unpack('<Qq', raw)
            end = number, max(0, record)
            if end != self._end:
                self._end, self._looks = end, 0
                if end[1] and end not in self._names:
                    Thread(target=self._ask_journals, args=(end,), name='route-end-name', daemon=True).start()
            if end not in self._names and end[0] >> BODY_SHIFT and self._looks < MAP_LOOKS:
                self._looks += 1
                self._look_at_bookmark(session, game, at, end)
            return end
        except (NativeReadError, PacketAnchorChanged, ValueError, struct.error) as exc:
            _rethrow_if_packet_dead(session, exc)
            return None

    def _field(self, session: Any, game: dict[str, Any], name: str, offset: int, size: int) -> bytes | None:
        place = self._place(session, game, name)
        if place is None:
            return None
        inst, slot, slab = place
        raw = session.read(inst + offset, size, slot, slab, inst - slab + offset + size)
        return raw if len(raw) == size else None

    def _place(self, session: Any, game: dict[str, Any], name: str) -> tuple[int, int, int] | None:
        """Where the component is, the slot that owns its block, and the block."""
        inst = self._registry.resolve_active_components(session, game, names=(name,)).get(name)
        if not inst:
            return None
        spec = next(s for s in KNOWN_ROUTE_END_POOLS_BY_BUILD[game['build_id']] if s.name == name)
        cached = self._registry._slot_cache.get(name)
        slab = cached[0] if cached is not None else inst - spec.instance_offset
        return inst, session.module_base + spec.pool_rva + spec.slab_offset, slab

    def _look_at_bookmark(self, session: Any, game: dict[str, Any], at: dict[str, int], end: End) -> None:
        first = at['picked_label']
        raw = self._field(session, game, 'GalaxyMapUIComponent', first, at['picked_name'] + 8 - first)
        if raw is None:
            return
        number, record = struct.unpack_from('<Q', raw, at['picked_number'] - first)[0], struct.unpack_from('<q', raw, at['picked_record'] - first)[0]
        if (number, max(0, record)) != end:
            return
        inst = self._place(session, game, 'GalaxyMapUIComponent')[0]
        for key in ('picked_name', 'picked_label'):  # the label is what the player called the bookmark
            name = _read_exact_cobra_ref_string(session, inst + at[key], struct.unpack_from('<Q', raw, at[key] - first)[0], max_len=160)
            if name := clean_frontier_text(name):
                self._names[end] = name
                return

    def _ask_journals(self, end: End) -> None:
        try:
            name = self._from_journals(end[1])
        except OSError:
            return
        if name:
            self._names.setdefault(end, name)

    def learn_from_map(self, shown: SystemMapSnapshot | None) -> None:
        """Keep the name of the end while the System Map shows it."""
        if shown is None or shown.top is None or not shown.destination:
            return
        name, places = shown.destination_name, [shown.top]
        while places and not name and not shown.destination_record:
            place = places.pop()
            if place.number == shown.destination and place.kind in ('star', 'centre', 'planet', 'moon', 'belt'):
                name = place.name
            places += place.children
        if name:
            self._names[shown.destination, shown.destination_record] = name

    def judge(self, end: End | None, hops: tuple[RouteHop, ...], before: RouteEnd | None) -> RouteEnd | None:
        """The place behind the last jump, or None when the route ends at the system itself."""
        system = hops[-1].system_address if hops else None
        if system is None:
            return None
        if end is None:
            return before if before is not None and before.system_address == system else None
        number, record = end
        body = number >> BODY_SHIFT
        if number & (1 << BODY_SHIFT) - 1 != system or not (record or body):
            return None
        name = self._names.get(end, '')
        # Without a name, body 1 is left out, because it is the main star of a system with several.
        return RouteEnd(system, name) if name or record or body > 1 else None
