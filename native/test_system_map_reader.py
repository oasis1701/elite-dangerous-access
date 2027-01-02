"""The reader of the System Map, on a made-up memory with the shape that Owaha had on 2026-12-30."""
from __future__ import annotations

import struct
import unittest
from unittest import mock

from native.as3_catalog import BUILD_ID
from native.data_flow.system_map_reader import KNOWN_MAP_PLACE_TYPES_BY_BUILD, KNOWN_SYSTEM_MAP_POOLS_BY_BUILD, NativeSystemMapReader
from native.test_galaxy_map_reader import _FakeGalMapSession, _FakeMemory

SYSTEM = 0x24E25FFE4B68
TYPES = KNOWN_MAP_PLACE_TYPES_BY_BUILD[BUILD_ID]


def body(number: int) -> int:
    return SYSTEM | number << 55


class Game:
    """Writes places as the game keeps them."""

    def __init__(self) -> None:
        self.mem, self.next = _FakeMemory(), 0x20000000000
        self.parts = {}
        for i, spec in enumerate(KNOWN_SYSTEM_MAP_POOLS_BY_BUILD[BUILD_ID]):
            slab = 0x10000000000 + i * 0x100000
            self.mem.alloc(slab, 0x3000)
            self.mem.write(self.mem.mb + spec.pool_rva + spec.slab_offset, struct.pack('<Q', slab))
            self.parts[spec.name] = slab + spec.instance_offset
            if spec.name != 'SystemMapOrrery':  # only one of the two views is there
                self.mem.write(self.parts[spec.name], struct.pack('<Q', self.mem.mb + spec.vtable_rva))

    def orrery(self) -> int:
        spec = next(s for s in KNOWN_SYSTEM_MAP_POOLS_BY_BUILD[BUILD_ID] if s.name == 'SystemMapOrrery')
        self.q(self.parts['SystemMapOrrery'], self.mem.mb + spec.vtable_rva)
        return self.parts['SystemMapOrrery']

    def put(self, data: bytes) -> int:
        at, self.next = self.next, self.next + (len(data) + 0x1F & ~0xF) + 0x100
        self.mem.alloc(at, len(data) + 0x10)
        self.mem.write(at, data)
        return at

    def text(self, text: str) -> int:
        raw = text.encode()
        return self.put(struct.pack('<QQI', len(raw), len(raw), 1) + raw + bytes(8))

    def q(self, at: int, value: int) -> None:
        self.mem.write(at, struct.pack('<Q', value))

    def node(self, kind: str, name: str | None = None, number: int = 0, at=(0.0, 0.0), children=(), ground=(), count: int = 0, rva: int | None = None) -> int:
        node = self.put(bytes(0x990))
        self.q(node, self.mem.mb + (TYPES['planet' if kind == 'moon' else kind] if rva is None else rva))
        if name is not None:
            description = self.put(bytes(0x40))
            self.q(description + 0x28, self.text(name))
            self.q(node + 0x10, description)
        for items, count_at, list_at in ((children, 0x40, 0x48), (ground, 0x60, 0x68)):
            if items:
                self.q(node + count_at, len(items))
                self.q(node + list_at, self.put(struct.pack(f'<{len(items)}Q', *items)))
        self.mem.write(node + 0xB0, struct.pack('<3f', at[0], 0.0, at[1]))
        self.q(node + 0x140, body(number))
        self.mem.write(node + 0x1F8, struct.pack('<I', count))
        return node

    def named(self, kind: str, ident: int, number: int, port: str = '', at=(0.0, 0.0), what: int = 0, hidden: bool = False) -> int:
        """A carrier or a place on the ground. It has the number of its record, the kind of port and whether it is hidden."""
        node = self.node(kind, number=number, at=at)
        self.q(node + 0x600, ident)
        if port:
            self.q(node + (0x700 if kind == 'carrier' else 0x6C0), self.text(port))
        if kind == 'ground':
            self.mem.write(node + 0x6C8, struct.pack('<I', what))
        self.mem.write(node + 0x8E4, bytes((1, hidden, 1)))
        return node

    def structure(self, what: int, name: str | None, number: int, at=(0.0, 0.0), hidden: bool = False) -> int:
        """An installation, a megaship or one of the others that share their type."""
        node = self.node('installation', number=number, at=at)
        if name is not None:
            self.q(node + 0x8B0, self.text(name))
        self.mem.write(node + 0x8C4, struct.pack('<I', what))
        self.mem.write(node + 0x978, bytes((hidden, 1)))
        return node

    def slot(self, what: int, order: int, number: int, shown: bool = True) -> int:
        node = self.node('slot', number=number)
        self.mem.write(node + 0x1F0, struct.pack('<2I', what, order))
        self.mem.write(node + 0x490, bytes((1, shown)))
        return node

    def group(self, *members: int, number: int = 0, at=(0.0, 0.0), squadron: bool = False) -> int:
        node = self.node('carriers', number=number, at=at, count=len(members))
        self.mem.write(node + 0x1E0, bytes((squadron,)))
        self.q(node + 0x200, self.put(struct.pack(f'<{len(members)}Q', *members)))
        return node

    def location(self, *rows: tuple[str, int]) -> int:
        """The names of the shown system with the number of each. In groups of two."""
        groups = []
        for start in range(0, len(rows), 2):
            group, above = self.put(bytes(0xE0)), None
            for name, ident in rows[start:start + 2]:
                row = self.put(bytes(0x240))
                self.q(row + 0x20, ident)
                self.q(row + 0x30, self.text(name))
                self.q(group + 0xC0 if above is None else above + 8 * (start // 2 % 2), row)
                above = row
            self.q(group + 0xB8, len(rows[start:start + 2]))
            groups.append(group)
        about = self.put(bytes(0x200))
        self.q(about + 0x1C8, len(groups))
        self.q(about + 0x1D0, self.put(struct.pack(f'<{len(groups)}Q', *groups)))
        self.q(self.parts['SystemMapObjectStore'] + 0x230, about)
        return about

    def show(self, top: int, pointer=(0.0, 0.0), under: int = 0, destination: int = 0, record: int = (1 << 64) - 1) -> None:
        self.q(self.parts['SystemMap'] + 0x218, top)
        self.mem.write(self.parts['SystemMapCamera'] + 0x110, struct.pack('<3f', pointer[0], 0.0, pointer[1]))
        self.q(self.parts['SystemMapUIComponent'] + 0x4B8, under)
        self.q(self.parts['PlayerRouteManager'] + 0x1C0, destination)
        self.q(self.parts['PlayerRouteManager'] + 0x1C8, record)

    def zoom_in(self, planet: int, camera=(0.0, 1.0, 0.0)) -> None:
        """The view around a planet. The camera stands on this side of it and looks at its middle."""
        self.q(self.parts['SystemMap'] + 0x228, planet)
        self.mem.write(self.parts['SystemMap'] + 0x2A8, struct.pack('<I', 1))
        self.mem.write(self.parts['SystemMapCamera'] + 0x180, struct.pack('<3f', *(-c for c in camera)))

    def read(self, build: str = BUILD_ID):
        return NativeSystemMapReader().read(_FakeGalMapSession(self.mem, build_id=build), {'build_id': build})


def owaha(game: Game) -> dict[str, int]:
    n = {}
    n['depot'] = game.node('station', 'Stephan Depot', 22, (1.05, -0.35))
    n['installation'] = game.structure(2, 'Stephan Reach', 1, (1.05, -0.7))
    n['squadron'] = game.named('carrier', 0xA1, 1, 'CarrierDockB_Squadron', (1.05, -1.05))
    n['stack'] = game.group(*(game.named('carrier', 0xB0 + i, 1, 'CarrierDockB') for i in range(3)), number=1, at=(1.05, -1.4))
    n['port'], n['works'] = game.named('ground', 0xC1, 1, 'PlanetPortJ'), game.named('ground', 0xC2, 1)
    n['1'] = game.node('planet', 'Owaha 1', 1, (1.05, 0.0), (n['depot'], n['installation'], n['squadron'], n['stack']), (n['port'], n['works']))
    n['terminal'] = game.node('station', 'Stephens Terminal', 21, (1.4, -0.36))
    n['2a'] = game.node('moon', 'Owaha 2 a', 3, (1.4, -0.69), (game.named('carrier', 0xA2, 3, 'CarrierDockB', (1.74, -0.69)),))
    n['2'] = game.node('planet', 'Owaha 2', 2, (1.4, 0.0), (n['terminal'], n['2a']), tuple(game.named('ground', 0xD0 + i, 2, what=1) for i in range(3)))
    n['3'] = game.node('planet', 'Owaha 3', 4, (2.08, 0.0))
    n['stars carriers'] = game.node('carriers', None, 0, (0.7, 0.0), count=14)
    n['top'] = game.node('star', 'Owaha', 0, (0.0, 0.0), (n['stars carriers'], n['1'], n['2'], n['3']))
    return n


class SystemMapReaderTests(unittest.TestCase):
    def test_the_tree_comes_back_in_order(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.show(nodes['top'], (1.4, -0.36), nodes['terminal'], body(21))
        got = game.read()
        self.assertEqual((got.system, got.name, got.top.kind), (SYSTEM, 'Owaha', 'star'))
        self.assertEqual([(p.kind, p.name) for p in got.top.children], [('carriers', None), ('planet', 'Owaha 1'), ('planet', 'Owaha 2'), ('planet', 'Owaha 3')])
        self.assertEqual(got.top.children[0].count, 14)
        self.assertEqual([p.kind for p in got.top.children[1].children], ['station', 'installation', 'squadron', 'carriers'])
        moon = got.top.children[2].children[1]
        self.assertEqual((moon.kind, moon.name, [p.kind for p in moon.children]), ('moon', 'Owaha 2 a', ['carrier']))
        self.assertAlmostEqual(got.pointer[0], 1.4, places=5)
        self.assertEqual((got.under, got.destination), (nodes['terminal'], body(21)))
        self.assertEqual(got.top.children[2].children[0].number, body(21))

    def test_every_place_on_the_ground_has_its_own_name(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        game.location(('Igwe Biological Enterprise', 0xD2), ('Grushevsky Expedition', 0xC1), ('Stephen Works', 0xC2), ('Webb Analysis Lab', 0xD1), ('Away', 0xEE))
        one, two = game.read().top.children[1:3]
        self.assertEqual([(p.kind, p.name) for p in one.ground], [('port', 'Grushevsky Expedition'), ('settlement', 'Stephen Works')])
        self.assertEqual([p.name for p in two.ground], [None, 'Webb Analysis Lab', 'Igwe Biological Enterprise'])

    def test_carriers_have_their_names_also_in_a_group(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        game.location(('RPAC', 0xA1), ('VHM-30X', 0xA2), ('K8M-W4V', 0xB0), ('X5X-G2M', 0xB2))
        one, two = game.read().top.children[1:3]
        self.assertEqual([(p.kind, p.name) for p in one.children[1:3]], [('installation', 'Stephan Reach'), ('squadron', 'RPAC')])
        group = one.children[3]
        self.assertEqual((group.kind, group.count, [p.name for p in group.inside]), ('carriers', 3, ['K8M-W4V', None, 'X5X-G2M']))
        self.assertEqual(two.children[1].children[0].name, 'VHM-30X')

    def test_a_group_of_squadron_carriers_is_told_apart(self) -> None:
        game = Game()
        game.show(game.node('star', 'S', 0, children=(game.group(game.named('carrier', 1, 0), game.named('carrier', 2, 0), squadron=True),)))
        self.assertEqual([(p.kind, p.count) for p in game.read().top.children], [('squadrons', 2)])

    def test_what_shares_the_type_of_an_installation_is_told_apart(self) -> None:
        game = Game()
        names = ('Cocijo', 'Bright Sentinel', 'Stephan Reach', '$EXT_PANEL_ColonisationShip; Skvortsov Landing', 'Orbital Construction Site: New Hope', None)
        game.show(game.node('star', 'S', 0, children=(game.node('planet', 'P', 1, children=tuple(game.structure(i, name, 1) for i, name in enumerate(names))),)))
        self.assertEqual([(p.kind, p.name) for p in game.read().top.children[0].children], [
            ('titan', 'Cocijo'), ('megaship', 'Bright Sentinel'), ('installation', 'Stephan Reach'), ('colony_ship', 'Skvortsov Landing'),
            ('construction', 'Orbital Construction Site: New Hope'), ('construction', None)])

    def test_a_construction_site_on_the_ground(self) -> None:
        game = Game()
        game.show(game.node('star', 'S', 0, children=(game.node('planet', 'P', 1, ground=(game.named('ground', 5, 1, 'PlanetPortA', what=2),)),)))
        self.assertEqual([p.kind for p in game.read().top.children[0].ground], ['depot'])

    def test_free_slots_are_named_after_their_planet(self) -> None:
        game = Game()
        game.show(game.node('star', 'S', 0, children=(game.node('planet', 'P', 1, children=(game.slot(0, 2, 1), game.slot(1, 3, 1), game.slot(2, 0, 1))),)))
        self.assertEqual([(p.kind, p.name) for p in game.read().top.children[0].children], [('slot', 'P Slot 2'), ('slot', 'P Slot 3'), ('slot', 'Primary Port')])

    def test_what_the_game_hides_is_left_out(self) -> None:
        game = Game()
        game.show(game.node('star', 'S', 0, children=(
            game.structure(1, 'Gone', 0, hidden=True), game.named('carrier', 7, 0, hidden=True), game.slot(0, 1, 0, shown=False), game.structure(1, 'Here', 0))))
        self.assertEqual([p.name for p in game.read().top.children], ['Here'])

    def test_the_names_are_read_again_only_when_the_list_changed(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        about = game.location(('Grushevsky Expedition', 0xC1))
        reader, session = NativeSystemMapReader(), _FakeGalMapSession(game.mem)
        with mock.patch('native.data_flow.system_map_reader.TREE_EVERY_S', 0.0):
            reader.read(session, {})
            with mock.patch.object(reader, '_records', side_effect=AssertionError):
                self.assertEqual(reader.read(session, {}).top.children[1].ground[0].name, 'Grushevsky Expedition')
            self.assertNotEqual(game.location(('New Port', 0xC1)), about)
            self.assertEqual(reader.read(session, {}).top.children[1].ground[0].name, 'New Port')

    def test_an_unknown_kind_stays_with_its_type_and_what_hangs_on_it(self) -> None:
        game = Game()
        inside = game.node('station', 'Port', 5)
        game.show(game.node('star', 'S', 0, children=(
            game.node('planet', number=4, children=(inside,), rva=0x1234560), game.node('planet', 'Named', 6, rva=0x1234560), game.structure(9, 'New Thing', 0), game.slot(8, 1, 0))))
        got = game.read().top.children
        self.assertEqual([(p.kind, p.name, p.type) for p in got], [
            ('unknown', None, '0x1234560'), ('unknown', 'Named', '0x1234560'), ('unknown', 'New Thing', f"{TYPES['installation']:#x} 9"), ('unknown', None, f"{TYPES['slot']:#x} 8")])
        self.assertEqual([p.name for p in got[0].children], ['Port'])

    def test_a_broken_description_of_an_unknown_kind_costs_nothing_else(self) -> None:
        game = Game()
        odd = game.node('planet', number=4, rva=0x1234560)
        game.q(odd + 0x10, 0x30000000000)  # it leads nowhere
        game.show(game.node('star', 'S', 0, children=(odd, game.named('carrier', 5, 0))))
        game.location(('VHM-30X', 5))
        self.assertEqual([(p.kind, p.name) for p in game.read().top.children], [('unknown', None), ('carrier', 'VHM-30X')])

    def test_a_broken_list_of_carriers_costs_only_the_names(self) -> None:
        for broken in ('list', 'carrier'):
            game = Game()
            group = game.group(game.named('carrier', 5, 0), game.named('carrier', 6, 0))
            game.show(game.node('star', 'S', 0, children=(group,)))
            game.q(group + 0x200, 0x30000000000 if broken == 'list' else game.put(struct.pack('<2Q', 0x30000000000, 0x30000001000)))
            self.assertEqual([(p.kind, p.count) for p in game.read().top.children], [('carriers', 2)])

    def test_a_place_that_is_being_built_is_left_out(self) -> None:
        game = Game()
        game.show(game.node('star', 'S', 0, children=(game.node('base'), game.node('planet', 'P', 1))))
        self.assertEqual([p.name for p in game.read().top.children], ['P'])

    def test_a_free_slot_on_the_ground_has_its_number(self) -> None:
        game = Game()
        game.show(game.node('star', 'S', 0, children=(game.node('planet', 'P', 1, ground=(game.slot(0, 4, 1),)),)))
        self.assertEqual([p.name for p in game.read().top.children[0].ground], ['P Slot 4'])

    def test_the_end_of_the_route_has_its_own_name(self) -> None:
        game = Game()
        game.show(owaha(game)['top'], destination=body(1), record=0xC1)
        game.location(('Grushevsky Expedition', 0xC1))
        got = game.read()
        self.assertEqual((got.destination, got.destination_record, got.destination_name), (body(1), 0xC1, 'Grushevsky Expedition'))
        game.show(owaha(game)['top'], destination=body(1))
        self.assertEqual((game.read().destination_record, game.read().destination_name), (0, None))

    def test_the_name_at_the_end_of_the_route_is_clean_and_outlasts_a_failed_reading(self) -> None:
        game = Game()
        game.show(owaha(game)['top'], destination=body(1), record=0xC1)
        game.location(('$EXT_PANEL_ColonisationShip; Skvortsov Landing', 0xC1))
        reader, session = NativeSystemMapReader(), _FakeGalMapSession(game.mem)
        self.assertEqual(reader.read(session, {}).destination_name, 'Skvortsov Landing')
        real, failed = reader._read, []

        def once(*args):
            if not failed:
                failed.append(True)
                raise ValueError
            return real(*args)
        with mock.patch.object(reader, '_read', once):
            self.assertEqual(reader.read(session, {}).destination_name, 'Skvortsov Landing')

    def test_the_orrery_has_the_same_places(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.show(nodes['top'], under=nodes['1'])
        self.assertEqual(game.read().view, 'map')
        for name in ('SystemMap', 'SystemMapCamera'):  # they are empty while the game shows the Orrery
            game.q(game.parts[name], 0)
        self.assertIsNone(game.read())
        orrery = game.orrery()
        self.assertTrue(game.read().loading)
        game.q(orrery + 0x248, nodes['top'])
        got = game.read()
        self.assertEqual((got.view, got.name, len(got.top.children), got.under, got.around), ('orrery', 'Owaha', 4, nodes['1'], 0))

    def test_the_place_whose_card_is_open(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.show(nodes['top'])
        self.assertEqual(game.read().opened, 0)
        game.q(game.parts['SystemMapUIComponent'] + 0x4C0, nodes['1'])
        self.assertEqual(game.read().opened, nodes['1'])

    def test_the_view_around_a_planet(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.mem.write(nodes['port'] + 0xA0, struct.pack('<3f', 0.1, 0.0, 0.0))  # a quarter of the way around to the east
        game.mem.write(nodes['works'] + 0xA0, struct.pack('<3f', 0.0, 0.1, 0.1))  # in front, half way to the north
        game.show(nodes['top'])
        self.assertEqual(game.read().around, 0)
        game.zoom_in(nodes['1'], (0.0, 0.6, 0.8))
        got = game.read()
        self.assertEqual(got.around, nodes['1'])
        self.assertAlmostEqual(got.face[0], 0.0)
        self.assertAlmostEqual(got.face[1], 0.9273, places=3)
        port, works = got.top.children[1].ground
        self.assertAlmostEqual(port.face[0], 1.5708, places=3)
        self.assertAlmostEqual(works.face[1], 0.7854, places=3)
        self.assertIsNone(got.top.children[2].ground[0].face)  # it has no place on the globe
        self.assertIsNone(got.top.children[1].face)

    def test_a_loop_ends_and_a_huge_tree_is_cut(self) -> None:
        game = Game()
        planet = game.node('planet', 'P', 1)
        top = game.node('star', 'S', 0, children=(planet,))
        game.q(planet + 0x40, 1)
        game.q(planet + 0x48, game.put(struct.pack('<Q', top)))
        game.show(top)
        self.assertEqual(game.read().top.children[0].children, ())
        many = Game()
        many.show(many.node('star', 'S', 0, children=tuple(many.node('planet', f'P{i}', i % 500) for i in range(1, 700))))
        got = many.read()
        self.assertTrue(got.cut)
        self.assertLessEqual(len(got.top.children), 600)

    def test_a_closed_map_or_another_build_gives_nothing(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        self.assertIsNone(game.read('0' * 64))
        game.q(game.parts['SystemMap'], 0)
        self.assertIsNone(game.read())
        loading = Game()
        loading.show(0)
        got = loading.read()
        self.assertEqual((got.loading, got.top), (True, None))

    def test_the_tree_is_kept_while_only_the_pointer_moves(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.show(nodes['top'])
        reader, session = NativeSystemMapReader(), _FakeGalMapSession(game.mem)
        first = reader.read(session, {})
        game.show(nodes['top'], (2.0, 0.5), nodes['1'], body(1))
        with mock.patch.object(reader, '_tree', side_effect=AssertionError):
            second = reader.read(session, {})
        self.assertIs(second.top, first.top)
        self.assertEqual((second.pointer, second.under, second.destination), ((2.0, 0.5), nodes['1'], body(1)))
        game.show(game.node('star', 'Other', 0))
        self.assertEqual(reader.read(session, {}).name, 'Other')
        with mock.patch('native.data_flow.system_map_reader.TREE_EVERY_S', 0.0):
            self.assertIs((again := reader.read(session, {})).top, reader.read(session, {}).top)
            self.assertEqual(again.name, 'Other')

    def test_a_system_of_several_stars_is_named_without_their_letters(self) -> None:
        game = Game()
        game.show(game.node('centre', 'AY Indi AB', 0, children=(game.node('star', 'AY Indi A', 1), game.node('star', 'AY Indi B', 2))))
        self.assertEqual(game.read().name, 'AY Indi')

    def test_the_ship_is_known_to_be_here_or_elsewhere(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        self.assertEqual(game.read().ship_system, 0)
        model = game.put(bytes(0x270))
        game.q(model + 0x258, SYSTEM)
        game.q(game.parts['StellarForgeLiveManager'] + 0x5D0, model)
        self.assertEqual(game.read().ship_system, SYSTEM)

    def test_the_map_is_read_without_the_table_of_places(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        about = game.location(('Grushevsky Expedition', 0xC1))
        for place in (about + 0x1D0, game.parts['SystemMapObjectStore'] + 0x230):
            game.q(place, 0x30000000000)  # it leads nowhere
            self.assertEqual(len(game.read().top.children), 4)


if __name__ == '__main__':
    unittest.main()
