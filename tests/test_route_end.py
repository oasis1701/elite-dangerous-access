"""The station or other place where a plotted route ends. The numbers were recorded on 2026-12-30 and 31."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native.data_flow.models import DataFlowSnapshot, LocationRouteView, MapPlace, RouteEnd, RouteHop, SystemMapSnapshot
from native.data_flow.route_end import KNOWN_ROUTE_END_POOLS_BY_BUILD, ROUTE_END_OFFSETS_BY_BUILD, RouteEndReader, name_from_journals

BUILD = 'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'
BASE, NAMES = 0x140000000, 0x24130000000
SLABS = {'PlayerRouteManager': 0x24110000000, 'GalaxyMapUIComponent': 0x24120000000}
SYSTEM, STATION, RECORD = 40550396742424, 756645287794985752, 4264193539
HOPS = (RouteHop('Tascheter Sector PY-R a4-0', system_address=5364950911776), RouteHop('Tascheter Sector MS-T a3-2', system_address=SYSTEM))


class Game:
    """The two components, and the texts that they lead to."""

    build_id, module_base, connection_failed = BUILD, BASE, False

    def __init__(self, number: int, record: int) -> None:
        self.blocks = {slab: bytearray(0xA00) for slab in SLABS.values()}
        self.put('PlayerRouteManager', ROUTE_END_OFFSETS_BY_BUILD[BUILD]['end'], struct.pack('<Qq', number, record))
        self.show('PlayerRouteManager', True)

    def put(self, name: str, offset: int, raw: bytes) -> None:
        self.blocks[SLABS[name]][0x80 + offset:0x80 + offset + len(raw)] = raw

    def show(self, name: str, there: bool) -> None:
        spec = next(s for s in KNOWN_ROUTE_END_POOLS_BY_BUILD[BUILD] if s.name == name)
        self.put(name, 0, struct.pack('<Q', BASE + spec.vtable_rva if there else 0))

    def pick(self, number: int, record: int, name: str, label: str = '') -> None:
        at = ROUTE_END_OFFSETS_BY_BUILD[BUILD]
        self.put('GalaxyMapUIComponent', at['picked_number'], struct.pack('<Q', number))
        self.put('GalaxyMapUIComponent', at['picked_record'], struct.pack('<q', record))
        for i, (key, text) in enumerate((('picked_name', name), ('picked_label', label))):
            raw = text.encode()
            self.blocks[NAMES + i * 0x1000] = bytearray(struct.pack('<QQI', len(raw), len(raw) + 1, 1) + raw + bytes(0x40))
            self.put('GalaxyMapUIComponent', at[key], struct.pack('<Q', NAMES + i * 0x1000 if text else 0))
        self.show('GalaxyMapUIComponent', True)

    def module_batch(self, wanted: list[tuple[int, int]]) -> list[bytes]:
        slots = {s.pool_rva + s.slab_offset: SLABS[s.name] for s in KNOWN_ROUTE_END_POOLS_BY_BUILD[BUILD]}
        return [struct.pack('<Q', slots[at]) for at, _size in wanted]

    def read(self, at: int, size: int, *_owner: int) -> bytes:
        return next((bytes(raw[at - start:at - start + size]) for start, raw in self.blocks.items() if start <= at < start + len(raw)), b'')


def ask(reader: RouteEndReader, game: Game, hops=HOPS) -> RouteEnd | None:
    return reader.judge(reader.read_in_packet(game, {}, build_id=BUILD), hops, None)


class RouteEndTests(unittest.TestCase):
    def test_a_route_to_a_star_has_no_place_behind_it(self):
        for number, hops in ((512, HOPS), (0, HOPS), (SYSTEM, HOPS), (1 << 55 | SYSTEM, HOPS), (STATION, ()), (STATION, HOPS[:1])):
            with self.subTest(number=number, hops=len(hops)):
                self.assertIsNone(ask(RouteEndReader(lambda _record: None), Game(number, -1), hops))

    def test_the_name_comes_from_the_bookmark_and_stays_after_the_map_closed(self):
        game, reader = Game(STATION, RECORD), RouteEndReader(lambda _record: None)
        game.pick(STATION, RECORD, 'Jerry Garcia - Bob Weir', 'home')
        self.assertEqual(ask(reader, game), RouteEnd(SYSTEM, 'Jerry Garcia - Bob Weir'))
        game.show('GalaxyMapUIComponent', False)
        self.assertEqual(ask(reader, game), RouteEnd(SYSTEM, 'Jerry Garcia - Bob Weir'))

    def test_another_bookmark_or_a_closed_map_gives_no_name(self):
        game = Game(STATION, RECORD)
        game.pick(864696493406047008, 4236305411, 'Travis Horizons')
        self.assertEqual(ask(RouteEndReader(lambda _record: None), game), RouteEnd(SYSTEM, ''))
        game.pick(STATION, RECORD, 'Jerry Garcia - Bob Weir')
        game.show('GalaxyMapUIComponent', False)  # what the game left in the block is old
        self.assertEqual(ask(RouteEndReader(lambda _record: None), game), RouteEnd(SYSTEM, ''))

    def test_a_bookmark_without_the_games_name_is_called_as_the_player_called_it(self):
        game = Game(STATION, RECORD)
        game.pick(STATION, RECORD, '', 'Stephens Terminal sell cobalt')
        self.assertEqual(ask(RouteEndReader(lambda _record: None), game).name, 'Stephens Terminal sell cobalt')

    def test_the_journals_name_a_place_where_the_player_was(self):
        game, reader = Game(STATION, RECORD), RouteEndReader({RECORD: 'Jerry Garcia - Bob Weir'}.get)
        ask(reader, game)
        until = time.monotonic() + 5
        while not ask(reader, game).name and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(ask(reader, game).name, 'Jerry Garcia - Bob Weir')

    def test_the_newest_journal_line_with_that_number_counts(self):
        rows = [{'event': 'Docked', 'StationName': 'Old Name', 'MarketID': RECORD, 'StarSystem': 'x'},
                {'event': 'Docked', 'StationName': '$EXT_PANEL_X;', 'StationName_Localised': 'New Name', 'MarketID': RECORD, 'StarSystem': 'x'},
                {'event': 'MarketBuy', 'MarketID': RECORD, 'Type': 'silver'}, {'event': 'Docked', 'StationName': 'Other', 'MarketID': RECORD + 1, 'x': 1}]
        with tempfile.TemporaryDirectory() as folder, patch('elite_access.environment.journal_directory', return_value=Path(folder)):
            (Path(folder) / 'Journal.1.log').write_text('\n'.join(json.dumps(r, separators=(',', ':')) for r in rows), encoding='utf-8')
            self.assertEqual(name_from_journals(RECORD), 'New Name')
            self.assertIsNone(name_from_journals(99))

    def test_the_system_map_names_stations_and_planets(self):
        planet = 11 << 55 | SYSTEM
        top = MapPlace(1, 'star', 'Orna', number=SYSTEM, children=(MapPlace(2, 'planet', 'Orna 1', number=planet),))
        for number, record, name, said in ((STATION, RECORD, 'Farkas Dock', 'Farkas Dock'), (planet, 0, None, 'Orna 1')):
            with self.subTest(said=said):
                reader = RouteEndReader(lambda _record: None)
                reader.learn_from_map(SystemMapSnapshot(0.0, SYSTEM, 'Orna', top, (0.0, 0.0), destination=number, destination_record=record, destination_name=name))
                self.assertEqual(ask(reader, Game(number, record or -1)).name, said)

    def test_a_missed_reading_keeps_the_place_of_the_same_route(self):
        reader, before = RouteEndReader(lambda _record: None), RouteEnd(SYSTEM, 'Farkas Dock')
        self.assertEqual(reader.judge(None, HOPS, before), before)
        self.assertIsNone(reader.judge(None, HOPS[:1], before))

    def test_other_game_versions_have_no_place(self):
        self.assertIsNone(RouteEndReader().read_in_packet(SimpleNamespace(), {}, build_id='acfbf3b2'))

    def test_the_route_for_the_keys_carries_the_place(self):
        view = LocationRouteView(route_hops=HOPS, route_end=RouteEnd(SYSTEM, 'Farkas Dock'))
        self.assertEqual(DataFlowSnapshot(location_route=view).to_nav_route_dict()['End'], {'SystemAddress': SYSTEM, 'Name': 'Farkas Dock'})
        self.assertNotIn('End', DataFlowSnapshot(location_route=LocationRouteView(route_hops=HOPS)).to_nav_route_dict())


if __name__ == '__main__':
    unittest.main()
