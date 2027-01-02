"""The parts of a settlement and the own ship in the list of things around, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import unittest

from elite_access.object_list import label
from native.settlement import KNOWN_SETTLEMENT_PLACES_BY_BUILD, PARTS_EVERY_S, kind_of, read_parts
from native.srv_reader import KNOWN_SRV_PLACES_BY_BUILD
from native.surroundings import SurroundingsCache, read_surroundings
from test_surroundings import BASE, BUILD, OTHER_SHIP, OWN_SHIP, SENSOR, Memory, contact, scanner

PLACES = KNOWN_SETTLEMENT_PLACES_BY_BUILD[BUILD]
VEHICLE = KNOWN_SRV_PLACES_BY_BUILD[BUILD]['vehicle']
SRV = 0x260000
LINK, HOUSE, LAMP, TURRET, SETTLEMENT = (0xA00000 + i * 0x10000 for i in range(5))
LISTS = ('places', 'symbols', 'names', 'rigs', 'states')
WORLD, BODIES = 0xB00000, 0xB10000
THINGS = {  # symbol, key of its name, place
    LINK: ('poi_datalink', 'PLANET_TERMINAL_operations', (0.0, 0.0, 104.0)),
    HOUSE: ('pb_gen_buildingsectionj', '', (0.0, 0.0, 60.0)),
    LAMP: ('pb_lamppost', '', (0.0, 0.0, 5.0)),
    TURRET: ('poi_turretplatforma', '', (0.0, 0.0, 40.0)),
    SETTLEMENT: ('tutorialsettlement', '', (0.0, 0.0, 100.0)),
}


class SolidMemory(Memory):
    """With the game's list of solid things."""

    def solids(self, owner):
        self.components(PLACES['rigs'], 0xD80000, [owner])
        self.put(0xD80000 + 0x80 + PLACES['world_at'], '<Q', WORLD)
        self.empty_world()

    def empty_world(self):
        self.add(WORLD, 0x200)
        self.put(WORLD, '<Q', BASE + PLACES['world_type'])
        self.put(WORLD + PLACES['bodies_at'], '<Q', BODIES)
        self.add(BODIES, PLACES['body_entry'] * PLACES['most_bodies'])
        self.count = 0

    def body(self, owner, low, high, *, at=None):
        """A solid thing. The list has room for many, and what is gone leaves its address behind."""
        at = self.count if at is None else at
        self.count = at + 1
        address = 0x3000000 + at * 0x1000
        self.add(address, 0x100)
        self.put(BODIES + at * PLACES['body_entry'], '<Q', address)
        self.put(address, '<Q', BASE + PLACES['body_type'])
        self.put(address + PLACES['body_owner'], '<Q', owner + 8)
        self.put(address + PLACES['body_box'][0], '<3f', *low)
        self.put(address + PLACES['body_box'][1], '<3f', *high)


class Town(SolidMemory):
    def __init__(self, driving=True):
        super().__init__()
        self.text_at = 0xC00000
        self.in_srv(driving)
        for n, name in enumerate(LISTS):
            self.components(PLACES[name], 0xD00000 + n * 0x10000, list(THINGS))
        for i, (_entity, (symbol, key, place)) in enumerate(THINGS.items()):
            self.put(self.part('places', i) + PLACES['place_at'], '<3f', *place)
            item = 0xE00000 + i * 0x1000
            self.add(item, 0x100)
            self.put(self.part('symbols', i) + 0x70, '<Q', item)
            self.put(item + 8, '<Q', self.text(symbol))
            if key:
                self.put(self.part('names', i) + 0x270, '<Q', self.text(key))
            self.put(self.part('rigs', i) + PLACES['world_at'], '<Q', WORLD)
        self.empty_world()

    def part(self, name, i):
        return 0xD00000 + LISTS.index(name) * 0x10000 + 0x80 + i * PLACES[name][1]

    def text(self, words):
        self.text_at += 0x200
        self.add(self.text_at, 0x100)
        self.put(self.text_at, '<Q', len(words))
        self.put(self.text_at + 0x14, f'<{len(words)}s', words.encode())
        return self.text_at

    def in_srv(self, driving):
        self.components(VEHICLE, 0xF00000, [SRV] if driving else [])
        self.put(SENSOR + 0x38, '<Q', SRV if driving else OWN_SHIP)




def around(memory, *contacts, cache=None, now=100.0, own=(0.0, 0.0, 0.0)):
    return read_surroundings(memory, scanner(*contacts, own=own), build_id=BUILD, cache=cache or SurroundingsCache(), now=now)


class Kinds(unittest.TestCase):
    def test_kinds(self):
        """Every symbol of the settlement in the training."""
        for symbol, kind in {
                'poi_datalink': ('terminal', None), 'poi_generator': ('structure', 'generator'), 'poi_generatorshield': ('structure', 'shield'),
                'poi_smallhatch': ('structure', 'hatch'), 'poi_canisterbroken': ('structure', 'canister'), 'poi_turretplatforma': ('structure', 'turret'), 'pb_gen_cargosilos': ('structure', 'silos'),
                'pb_gen_crategroupa': ('structure', 'crates'), 'pb_gen_crategroupb': ('structure', 'crates'), 'pb_gen_buildingsectionj': ('building', None),
                'poi_hubaccessterminal': ('terminal', None),
                **dict.fromkeys(('pb_lamppost', 'pb_roof_decor2', 'pb_roof_decor5', 'pb_roof_decor9', 'pb_floordecor3_fd', 'pb_floordecor4_fd',
                                 'pb_pipe_low_enddown90', 'pb_gen_roadramp5m', 'tutorialsettlement', ''))}.items():
            with self.subTest(symbol=symbol):
                self.assertEqual(kind_of(symbol, None), kind)

    def test_a_name_of_its_own_makes_it_a_structure(self):
        self.assertEqual(kind_of('poi_new_thing', 'SOME_NAME'), ('structure', None))


class Parts(unittest.TestCase):
    def test_the_parts_a_driver_goes_to(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, 0.0, 10.0), (50.0, 30.0, 110.0))
        parts = {p.entity: p for p in read_parts(memory, BUILD)}
        self.assertEqual(set(parts), {LINK, HOUSE, TURRET})

    def test_the_mark_of_a_wreck_is_one_byte(self):
        memory = Town()
        memory.put(memory.part('states', list(THINGS).index(TURRET)) + PLACES['wrecked_at'] + 1, '<B', 1)
        self.assertIn(TURRET, {p.entity for p in read_parts(memory, BUILD)})

    def test_what_the_data_link_and_the_house_are(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, 0.0, 10.0), (50.0, 30.0, 110.0))
        parts = {p.entity: p for p in read_parts(memory, BUILD)}
        self.assertEqual((parts[LINK].kind, parts[LINK].name_key), ('terminal', 'PLANET_TERMINAL_operations'))
        self.assertEqual((parts[HOUSE].low, parts[HOUSE].high), ((-50.0, 0.0, 10.0), (50.0, 30.0, 110.0)))

    def test_body_of_another_thing_is_not_taken(self):
        memory = Town()
        memory.body(LAMP, (-1.0, 0.0, 1.0), (1.0, 3.0, 2.0))
        house = next(p for p in read_parts(memory, BUILD) if p.entity == HOUSE)
        self.assertEqual((house.low, house.high), (house.middle, house.middle))

    def test_a_house_of_several_bodies_far_down_the_list(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, 0.0, 10.0), (0.0, 30.0, 110.0), at=3)
        memory.body(HOUSE, (0.0, 0.0, 10.0), (50.0, 40.0, 90.0), at=700)
        house = next(p for p in read_parts(memory, BUILD) if p.entity == HOUSE)
        self.assertEqual((house.low, house.high), ((-50.0, 0.0, 10.0), (50.0, 40.0, 110.0)))

    def test_other_build_reads_nothing(self):
        memory = Town()
        self.assertIsNone(read_parts(memory, 'ed5a8f8c'))
        self.assertEqual(memory.calls, 0)

    def test_a_world_of_another_kind_is_left_alone(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, 0.0, 10.0), (50.0, 30.0, 110.0))
        memory.put(WORLD, '<Q', BASE + 0x1234560)
        house = next(p for p in read_parts(memory, BUILD) if p.entity == HOUSE)
        self.assertEqual(house.low, house.middle)


class InTheList(unittest.TestCase):
    def find(self, found, kind):
        return next((o for o in found if o.kind == kind), None)

    def test_distance_to_a_building_is_to_its_box(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, -15.0, 10.0), (50.0, 15.0, 110.0))
        house = self.find(around(memory), 'building')
        self.assertAlmostEqual(house.distance_m, 10.0, places=3)
        self.assertEqual(house.unit_ruf, (0.0, 0.0, 1.0))

    def test_each_thing_has_its_place(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, -15.0, 10.0), (50.0, 15.0, 110.0))
        found = {o.kind: o.place for o in around(memory, contact(3, 0x81, 90.0, OTHER_SHIP), own=(5.0, 0.0, 0.0))}
        self.assertEqual((found['building'], found['terminal']), ((0.0, 0.0, 60.0), (0.0, 0.0, 104.0)))
        self.assertIsNotNone(found['ship'])
        self.assertIsNone(next(o for o in around(Town(driving=False), contact(3, 0x81, 90.0, OTHER_SHIP)) if o.kind == 'ship').place)

    def test_inside_the_box_is_zero(self):
        memory = Town()
        memory.body(HOUSE, (-50.0, -5.0, -10.0), (50.0, 30.0, 110.0))
        self.assertEqual(self.find(around(memory), 'building').distance_m, 0.0)

    def test_the_data_link_has_its_middle_and_its_name(self):
        link = self.find(around(Town()), 'terminal')
        self.assertAlmostEqual(link.distance_m, 104.0, places=3)
        self.assertEqual((link.name_key, link.key), ('PLANET_TERMINAL_operations', ('part', LINK)))

    def test_the_distance_follows_the_srv_between_two_readings_of_the_parts(self):
        memory, cache = Town(), SurroundingsCache()
        around(memory, cache=cache, now=100.0)
        memory.calls = 0
        link = self.find(around(memory, cache=cache, now=100.4, own=(0.0, 0.0, 50.0)), 'terminal')
        self.assertAlmostEqual(link.distance_m, 54.0, places=3)
        self.assertLess(memory.calls, 5)
        memory.put(memory.part('places', 0) + PLACES['place_at'], '<3f', 0.0, 0.0, 204.0)
        link = self.find(around(memory, cache=cache, now=100.5 + PARTS_EVERY_S, own=(0.0, 0.0, 50.0)), 'terminal')
        self.assertAlmostEqual(link.distance_m, 154.0, places=3)

    def test_contact_that_is_a_part_is_listed_once_under_the_same_key(self):
        """The scanner finds a turret that is tracked already. It must not be a new thing then."""
        memory, cache = Town(), SurroundingsCache()
        before = [o for o in around(memory, cache=cache) if o.model == 'turret']
        after = [o for o in around(memory, contact(7, 0x20000, 42.0, TURRET), cache=cache, now=100.4) if o.kind != 'building']
        self.assertEqual([(o.key, label(o)) for o in before], [(('part', TURRET), 'Turret')])
        self.assertEqual([(o.key, label(o), o.distance_m) for o in after if o.kind == 'structure'], [(('part', TURRET), 'Turret', 42.0)])
        self.assertFalse([o for o in after if o.kind == 'unknown'])

    def test_wrecked_turret_leaves_the_list_as_soon_as_the_scanner_drops_it(self):
        memory, cache = Town(), SurroundingsCache()
        around(memory, contact(7, 0x20000, 42.0, TURRET), cache=cache)
        memory.put(memory.part('states', list(THINGS).index(TURRET)) + PLACES['wrecked_at'], '<I', 1)
        self.assertEqual([o for o in around(memory, cache=cache, now=100.4) if o.model == 'turret'], [])

    def test_nothing_is_read_in_the_ship(self):
        memory = Town(driving=False)
        read = []
        memory.before_read = read.append
        self.assertEqual([o for o in around(memory) if o.key[0] == 'part'], [])
        self.assertFalse([at for at in read if 0xD00000 <= at < 0xF00000])


class OwnShip(unittest.TestCase):
    ships = contact(1, 0x81, 7.0, OWN_SHIP), contact(2, 0x81, 90.0, OTHER_SHIP)

    def test_own_ship_is_named_and_the_other_is_not(self):
        memory, cache = Town(driving=False), SurroundingsCache()
        around(memory, cache=cache, now=100.0)
        memory.in_srv(True)
        found = {o.key[1]: o.own for o in around(memory, *self.ships, cache=cache, now=102.0) if o.kind == 'ship'}
        self.assertEqual(found, {1: True, 2: False})

    def test_after_a_restart_in_the_srv_no_ship_is_mine(self):
        self.assertFalse(any(o.own for o in around(Town(), *self.ships)))


if __name__ == '__main__':
    unittest.main()
