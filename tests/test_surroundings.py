"""Reading rocks and the kinds of contacts, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import struct
import unittest

from native.menu_watch_probe import PacketAnchorChanged
from native.radar_models import RadarBridgeCache
from native.sensor_bridge import SensorContact, SensorSnapshot
from native.sensor_recipes import KNOWN_SENSOR_RECIPES_BY_BUILD
from native.surroundings import (
    DEPLETED_EVERY_S, FIELD_EVERY_S, KNOWN_SURROUNDINGS_BY_BUILD, ROCK_BOX_SHARE, ROCK_LIMIT_M, SurroundingsCache, chunk_contents, NAME_AGAIN_S, is_police, read_surroundings, ship_model, with_names,
)

BUILD, RECIPE = next(iter(KNOWN_SURROUNDINGS_BY_BUILD.items()))
BASE = 0x140000000
AXES = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
BLOCK, TABLE, MANAGERS = 0x500000, 0x400000, 0x300000
HAULER, WAKE, CHUNK, ODD = 0x910000, 0x920000, 0x930000, 0x940000
SENSOR, OWN_SHIP, OTHER_SHIP, MINING, MINED, LISTED = 0x200000, 0x210000, 0x220000, 0x230000, 0x240000, 0x250000
CELL = 0xFFFF6F35ED2038F0  # the first part of a rock's number


class Memory:
    """Checks every read like the collector does: the owner must be where the reader says, and nothing outside may be read."""

    supports_read_batch, closed, connection_failed = True, False, False
    module_base = BASE

    def __init__(self):
        self.parts: dict[int, bytearray] = {BASE + 0x6000000: bytearray(0x100000)}
        self.packet_id, self.calls, self.before_read = None, 0, None
        self.add(SENSOR, 0x40)
        self.put(SENSOR, '<Q', BASE + KNOWN_SENSOR_RECIPES_BY_BUILD[BUILD]['sensor_vtable_rva'])
        self.put(SENSOR + 0x38, '<Q', OWN_SHIP)

    def add(self, at, size):
        self.parts[at] = bytearray(size)

    def _part(self, at, size):
        for start, raw in self.parts.items():
            if start <= at and at + size <= start + len(raw):
                return raw, at - start
        raise AssertionError(f'{at:#x} must not be read')

    def put(self, at, form, *values):
        raw, offset = self._part(at, struct.calcsize(form))
        struct.pack_into(form, raw, offset, *values)

    def begin(self, _commands, _ms, *, fast):
        assert self.packet_id is None and fast
        self.packet_id = 1

    def end_retry(self):
        self.packet_id = None
        return {'validated': True}

    def discard(self):
        self.packet_id = None

    def read(self, at, size, slot, owner, span):
        assert self.packet_id and owner <= at and at + size <= owner + span
        self.calls += 1
        if self.before_read:
            self.before_read(at)
        raw, offset = self._part(slot, 8)
        if struct.unpack_from('<Q', raw, offset)[0] != owner:
            self.packet_id = None
            raise PacketAnchorChanged('moved')
        raw, offset = self._part(at, size)
        return bytes(raw[offset:offset + size])

    def read_batch(self, requests):
        return [self.read(*r) for r in requests]

    def module_read(self, rva, size):
        raw, offset = self._part(BASE + rva, size)
        return bytes(raw[offset:offset + size])

    def object_fields(self, at, type_at, fields):
        assert self.packet_id
        raw, offset = self._part(at, 8)
        assert struct.unpack_from('<Q', raw, offset)[0] == BASE + type_at
        return {(o, size): bytes(raw[offset + o:offset + o + size]) for o, size in fields}

    def components(self, place, at, owners):
        """One list of components, one for each owner."""
        list_at, size = place
        self.add(at, 0x80 + size * (len(owners) + 2))
        self.put(BASE + list_at + 0x30, '<Q', at)
        self.put(at, '<Q', at)
        self.put(at + 0x48, '<Q', len(self.parts[at]))
        for i, owner in enumerate(owners):
            self.put(at + 0x80 + i * size, '<Q', BASE + 0x1000)
            self.put(at + 0x80 + i * size + 0x38, '<Q', owner)

    def ring(self, entries):
        """Blocks with their entries, and the rocks of each entry as numbers with places."""
        self.components(RECIPE['rings'], MANAGERS, [0x900000])
        self.add(TABLE, 0x400)
        self.put(MANAGERS + 0x80 + 0x70, '<Q', TABLE)
        self.put(TABLE + 0x288, '<QQ', BLOCK, len(entries))
        for b, block in enumerate(entries):
            at = BLOCK + b * 0x10000
            self.add(at, 0x2410)
            self.put(at, '<QQ', at + 0x10000 if b + 1 < len(entries) else 0, 0x2410)
            for i in range(64):
                entry = at + 0x10 + i * 0x90
                self.put(entry, '<Q', entry)  # empty
                rocks = block[i] if i < len(block) else []
                for k, (number, place) in enumerate(rocks):
                    self.rock(number, place)
                    self.put(entry if k == 0 else rock_at(rocks[k - 1][0]) + 0x18, '<Q', rock_at(number))
                    self.put(rock_at(number) + 0x18, '<Q', entry)

    def mined(self, rocks, ship=OWN_SHIP, room=16):
        """The mining part of two ships, and the table of one of them: rocks as number, fragments left and fragments it had."""
        self.components(RECIPE['mining'], MINING, [OTHER_SHIP, OWN_SHIP])
        for i, owner in enumerate((OTHER_SHIP, OWN_SHIP)):
            at = MINING + 0x80 + i * RECIPE['mining'][1]
            self.put(at, '<Q', BASE + RECIPE['mining_type'])
            if owner == ship:
                self.put(at + 0x198, '<3Q', len(rocks), room, MINED)
        start = (room // 8 + 15) & ~15
        self.add(MINED, start + room * 0x100)
        for i, (number, left, had) in enumerate(rocks):
            place = i * 3 + 1  # the entries stand anywhere in the table
            self.parts[MINED][place >> 3] |= 1 << (place & 7)
            self.put(MINED + start + place * 0x100, '<QI', CELL, number)
            self.put(MINED + start + place * 0x100 + 0x4C, '<2f', left, had)

    def listed(self, *rocks, hit=0):
        """The server's list of depleted rocks of our own ship, with another cell before ours, and the last rock that was hit."""
        own = MINING + 0x80 + RECIPE['mining'][1]
        self.put(own + 0x218, '<3Q', 2, 16, LISTED)
        self.add(LISTED, 8 + 16 * 0x30)
        self.put(LISTED, '<Q', 0b1001)
        for place, cell, numbers in ((0, 0xFFFF000000000008, (1, 2, 3, 4)), (3, CELL, rocks)):
            entry, inner = LISTED + 8 + place * 0x30, LISTED + 0x1000 * (place + 1)
            self.put(entry, '<Q', cell)
            self.put(entry + 0x10, '<3Q', len(numbers), 16, inner)
            self.add(inner, 8 + 16 * 4)
            self.put(inner, '<Q', sum(1 << 2 * i for i in range(len(numbers))))
            for i, number in enumerate(numbers):
                self.put(inner + 8 + 2 * i * 4, '<I', number)
        self.put(own + 0x3D8, '<QI', CELL if hit else 0, hit)

    def rock(self, number, place, half=400.0):
        at, body = rock_at(number), rock_at(number) + 0x1000
        self.add(at, 0x2B0)
        self.add(body, 0x100)
        self.put(at, '<Q', BASE + RECIPE['rock_type'])
        self.put(at + 0x60, '<3f', *place)
        self.put(at + 0x98, '<Q', body)
        self.put(at + 0x278, '<QI', CELL, number)
        self.put(body, '<Q', BASE + RECIPE['body_type'])
        self.put(body + 0x30, '<Q', at)
        self.put(body + 0x40, '<f', place[0] - half)
        self.put(body + 0x50, '<f', place[0] + half)


def rock_at(number):
    return 0x2000000 + number * 0x10000


def contact(handle, flags, distance, entity=0, dynamic=True):
    return SensorContact(handle, flags, distance, False, dynamic, unit_xyz=(0.0, 0.0, 1.0), entity=entity)


def scanner(*contacts, own=(0.0, 0.0, 0.0)):
    return SensorSnapshot(SENSOR, own, (0.0, 0.0, 0.0), 0.0, contacts=contacts, own_axes=AXES)


class InARing(unittest.TestCase):
    def setUp(self):
        self.memory, self.cache = Memory(), SurroundingsCache()
        self.memory.ring([[[(1, (0.0, 0.0, 2000.0))], [], [(2, (3000.0, 0.0, 0.0)), (3, (0.0, 5000.0, 0.0)), (4, (0.0, 0.0, -6000.0))]],
                          [[(5, (0.0, 0.0, ROCK_LIMIT_M + 500.0))]]])

    def look(self, now, own=(0.0, 0.0, 0.0)):
        return read_surroundings(self.memory, scanner(own=own), build_id=BUILD, cache=self.cache, now=now)


class Rocks(InARing):
    def test_every_rock_is_found_and_the_near_ones_are_listed(self):
        found = self.look(10.0)
        self.assertEqual([o.key[1] for o in found], [rock_at(n) for n in (1, 2, 3, 4)])
        self.assertEqual(len(self.cache.rocks), 5)
        self.assertEqual(found[1].unit_ruf, (1.0, 0.0, 0.0))

    def test_the_distance_is_to_the_surface(self):
        first = self.look(10.0)[0]
        self.assertAlmostEqual(first.size_m, 400.0 * ROCK_BOX_SHARE)
        self.assertAlmostEqual(first.distance_m, 2000.0 - 400.0 * ROCK_BOX_SHARE)

    def test_afterwards_one_read_is_enough(self):
        self.look(10.0)
        self.memory.calls = 0
        self.assertEqual(len(self.look(10.4)), 4)
        self.assertEqual(self.memory.calls, 1)

    def test_when_the_game_moves_its_origin_the_rocks_move_along(self):
        before = self.look(10.0)
        for number, place in ((1, (0.0, 0.0, 2000.0)), (2, (3000.0, 0.0, 0.0)), (3, (0.0, 5000.0, 0.0)), (4, (0.0, 0.0, -6000.0)), (5, (0.0, 0.0, 10500.0))):
            self.memory.put(rock_at(number) + 0x60, '<3f', place[0] - 700.0, place[1], place[2] - 100.0)
        after = self.look(10.4, own=(-700.0, 0.0, -100.0))
        self.assertEqual([(o.key, round(o.distance_m)) for o in after], [(o.key, round(o.distance_m)) for o in before])

    def test_leaving_the_ring_forgets_the_rocks(self):
        self.look(10.0)
        self.memory.put(MANAGERS + 0x80 + 0x38, '<Q', 0)
        self.assertEqual(self.look(10.0 + FIELD_EVERY_S), ())

    def test_a_rock_that_is_gone_is_not_read_as_one(self):
        self.look(10.0)
        self.memory.put(rock_at(next(n for n in range(1, 6) if rock_at(n) == next(iter(self.cache.rocks)))), '<Q', 0)
        self.assertEqual(self.look(10.4), ())
        self.assertEqual(self.cache.rocks, {})

    def test_a_layout_that_does_not_fit_gives_nothing(self):
        self.memory.put(BLOCK + 8, '<Q', 0x2000)
        self.assertEqual(self.look(10.0), ())

    def test_memory_that_moves_meanwhile_gives_nothing_and_is_tried_again(self):
        def move(_at):
            self.memory.put(TABLE + 0x288, '<Q', 0)
        self.memory.before_read = move
        self.assertEqual(self.look(10.0), ())
        self.memory.before_read = None
        self.memory.put(TABLE + 0x288, '<Q', BLOCK)
        self.assertEqual(len(self.look(10.0 + FIELD_EVERY_S)), 4)

    def test_a_part_that_cannot_be_read_keeps_the_rocks_from_before(self):
        self.look(10.0)
        def fail(at):
            if at == rock_at(2) and self.memory.calls > 5:
                self.memory.packet_id = None
                raise PacketAnchorChanged('moved')
        self.memory.calls, self.memory.before_read = 0, fail
        self.look(10.0 + FIELD_EVERY_S)
        self.assertEqual(len(self.cache.rocks), 5)

    def test_an_unknown_version_is_never_read(self):
        self.assertIsNone(read_surroundings(self.memory, scanner(), build_id='0' * 64, cache=self.cache, now=1.0))
        self.assertEqual(self.memory.calls, 0)


class DepletedRocks(InARing):
    """A friend had two empty rocks near the ship on 2026-12-25 and could not tell them from the others."""

    def empty(self, now):
        return [o.key[1] for o in self.look(now) if o.depleted]

    def test_only_a_rock_with_nothing_left_is_depleted(self):
        self.memory.mined([(1, 4.0, 9.0), (3, 0.0, 8.0), (4, -0.01, 12.0)])
        self.assertEqual(self.empty(10.0), [rock_at(3), rock_at(4)])

    def test_an_entry_the_game_is_still_filling_in_is_not_depleted(self):
        self.memory.mined([(1, 0.0, 0.0), (2, float('nan'), 8.0)])
        self.assertEqual(self.empty(10.0), [])

    def test_what_another_ship_has_emptied_stays_hidden(self):
        self.memory.mined([(1, 0.0, 8.0)], ship=OTHER_SHIP)
        self.assertEqual(self.empty(10.0), [])

    def test_it_is_noticed_while_the_pilot_mines(self):
        self.memory.mined([(1, 1.0, 9.0)])
        self.assertEqual(self.empty(10.0), [])
        self.memory.mined([(1, 0.0, 9.0)])
        self.assertEqual(self.empty(10.0 + DEPLETED_EVERY_S), [rock_at(1)])

    def test_it_is_remembered_when_the_table_is_gone_or_cannot_be_read(self):
        self.memory.mined([(1, 0.0, 9.0)])
        self.look(10.0)
        self.memory.put(MINING + 0x80 + RECIPE['mining'][1] + 0x198, '<Q', 0)
        self.assertEqual(self.empty(10.0 + DEPLETED_EVERY_S), [rock_at(1)])
        self.memory.put(MINING + 0x80 + RECIPE['mining'][1] + 0x198, '<2Q', 5, 3)  # more rocks than room
        self.assertEqual(self.empty(10.0 + 2 * DEPLETED_EVERY_S), [rock_at(1)])

    def test_a_rock_on_the_list_is_named_only_after_the_pilot_has_hit_it(self):
        self.memory.mined([])
        self.memory.listed(2, 3)
        self.assertEqual(self.empty(10.0), [])
        self.memory.listed(2, 3, hit=1)  # a rock with something left
        self.assertEqual(self.empty(10.0 + DEPLETED_EVERY_S), [])
        self.memory.listed(2, 3, hit=3)
        self.assertEqual(self.empty(10.0 + 2 * DEPLETED_EVERY_S), [rock_at(3)])
        self.memory.listed(2, 3, hit=1)  # it stays marked when the pilot goes on to another rock
        self.assertEqual(self.empty(10.0 + 3 * DEPLETED_EVERY_S), [rock_at(3)])

    def test_after_coming_back_an_emptied_rock_is_marked_only_if_the_list_still_has_it(self):
        self.memory.mined([(1, 0.0, 9.0), (2, 0.0, 9.0)])
        self.assertEqual(self.empty(10.0), [rock_at(1), rock_at(2)])
        self.cache = SurroundingsCache(told=self.cache.told)  # as after leaving the ring
        self.memory.mined([])
        self.memory.listed(2, 4)
        self.assertEqual(self.empty(20.0), [rock_at(2)])

    def test_a_list_with_a_strange_layout_does_not_spoil_what_the_ship_has_counted(self):
        self.memory.mined([(1, 0.0, 9.0)])
        self.memory.listed(2, 3, hit=3)
        self.memory.put(LISTED, '<Q', 0b1011)  # three places in use, but two cells
        self.assertEqual(self.empty(10.0), [rock_at(1)])

    def test_what_the_pilot_was_told_outlives_a_new_search_for_the_radar(self):
        radar = RadarBridgeCache()
        SurroundingsCache(told=radar.told_rocks).told.add(b'rock')
        radar.invalidate()
        self.assertEqual((radar.told_rocks, radar.carried_over().told_rocks), ({b'rock'}, {b'rock'}))

    def test_the_address_of_an_empty_rock_can_be_used_for_another_rock(self):
        self.memory.mined([(1, 0.0, 9.0)])
        self.assertEqual(self.empty(10.0), [rock_at(1)])
        self.memory.put(rock_at(1) + 0x280, '<I', 77)
        self.assertEqual(self.empty(10.0 + DEPLETED_EVERY_S), [])

    def test_leaving_the_ring_forgets_what_was_depleted(self):
        self.memory.mined([(1, 0.0, 9.0)])
        self.look(10.0)
        self.memory.put(MANAGERS + 0x80 + 0x38, '<Q', 0)
        self.look(10.0 + FIELD_EVERY_S)
        self.assertEqual((self.cache.depleted, self.cache.empty_rocks), (set(), set()))


class Kinds(unittest.TestCase):
    def setUp(self):
        self.memory, self.cache = Memory(), SurroundingsCache()
        self.memory.components(RECIPE['paint'], 0x600000, [HAULER])
        self.memory.components(RECIPE['kinds']['chunk'], 0x700000, [0x990000, CHUNK])
        self.memory.components(RECIPE['kinds']['wake'], 0x730000, [0x980000, WAKE])
        self.text(0x600080 + 0x2F8, 0x710000, b'PaintJob_Hauler_Default')
        self.text(0x700080 + 0x188 + 0x160, 0x720000, b'$samarium_name;, $lepidolite_name;')

    def text(self, link, at, text):
        self.memory.add(at, 0x100)
        self.memory.put(link, '<Q', at)
        self.memory.put(at + 0x14, f'{len(text)}s', text)

    def test_ship_wake_chunk_station_and_something_unknown(self):
        found = read_surroundings(self.memory, scanner(
            contact(1, 0x81, 100.0, HAULER), contact(2, 0x10, 200.0, WAKE, dynamic=False), contact(3, 0x10, 300.0, CHUNK),
            contact(4, 0x2, 400.0, 0x950000, dynamic=False), contact(5, 0x10, 500.0, ODD)), build_id=BUILD, cache=self.cache, now=10.0)
        self.assertEqual([(o.kind, o.model) for o in found], [
            ('ship', 'Hauler'), ('wake', None), ('chunk', 'Samarium, Lepidolite'), ('station', None), ('unknown', None)])

    def test_a_wreck_that_stays_in_place_is_not_called_a_wake(self):
        found = read_surroundings(self.memory, scanner(contact(6, 0x10, 200.0, ODD, dynamic=False)), build_id=BUILD, cache=self.cache, now=10.0)
        self.assertEqual(found[0].kind, 'unknown')

    def test_a_wake_is_known_even_when_its_place_is_not(self):
        lost = SensorContact(2, 0x10, 200.0, False, False, unit_xyz=None, entity=WAKE)
        found = read_surroundings(self.memory, scanner(lost), build_id=BUILD, cache=self.cache, now=10.0)
        self.assertEqual(found[0].kind, 'wake')

    def test_the_key_stays_when_the_kind_is_learned_later(self):
        contacts = scanner(contact(3, 0x10, 300.0, CHUNK))
        first = read_surroundings(self.memory, contacts, build_id=BUILD, cache=SurroundingsCache(kinds_at=9.9), now=10.0)
        later = read_surroundings(self.memory, contacts, build_id=BUILD, cache=self.cache, now=10.0)
        self.assertEqual((first[0].kind, later[0].kind), ('unknown', 'chunk'))
        self.assertEqual(first[0].key, later[0].key)


class GameNames(unittest.TestCase):
    """Names and types behind a contact, laid out as the game's code reads them."""

    LOW, HIGH, FLASH, LIMPET, GOLD, POD, BEACON, DUST, TOURIST = (0xA00000 + i * 0x1000 for i in range(9))

    def setUp(self):
        self.memory, self.cache = Memory(), SurroundingsCache()
        kinds, m = RECIPE['kinds'], self.memory
        m.components(kinds['wake'], 0x600000, [self.LOW, self.HIGH, self.FLASH])
        m.components(kinds['limpet'], 0x610000, [self.LIMPET])
        m.components(kinds['cargo'], 0x620000, [self.GOLD, self.POD])
        m.components(kinds['material'], 0x630000, [self.DUST])
        m.add(0x6F0000, 0x10)
        m.put(0x630080 + 0x1E8, '<Q', 0x6F0000)
        self.key(0x6F0008, 0x6F1000, b'focuscrystals')
        m.components(RECIPE['named'], 0x640000, [self.BEACON, self.DUST])
        for i, (name, high) in enumerate(((0x1235, 0), (0x1235, 1), (0, 0))):  # the address of the name is at an odd place in the game too
            self.definition(0x600080 + i * kinds['wake'][1], 0x650000 + i * 0x100, 0x34)
            m.put(0x650000 + i * 0x100 + 0x18, '<Q', name)
            m.put(0x650000 + i * 0x100 + 0x30, '<HH', high, 1)
        m.put(0x610080 + 0x478, '<I', 2)
        for i, (key, form) in enumerate(((b'Gold', 2), (b'OccupiedCryoPod', 3))):
            at = 0x620080 + i * kinds['cargo'][1]
            self.definition(at, 0x660000 + i * 0x100, 0x20)
            m.put(0x660000 + i * 0x100 + 0x10, '<B', form)
            self.key(at + 0x3A0, 0x670000 + i * 0x100, key)
        self.key(0x640080 + 0x270, 0x680000, b'NavBeacon_Target')
        m.components(RECIPE['items'], 0x6C0000, [self.TOURIST, self.BEACON])
        for i, symbol in enumerate((b'touristbeacon', b'navbeacon')):
            m.add(0x6D0000 + i * 0x100, 0x10)
            m.put(0x6C0080 + i * RECIPE['items'][1] + 0x70, '<Q', 0x6D0000 + i * 0x100)
            self.key(0x6D0000 + i * 0x100 + 8, 0x6E0000 + i * 0x100, symbol)

    def definition(self, component, at, size):
        self.memory.add(at, size)
        self.memory.put(component + 0x50, '<Q', at)

    def key(self, link, at, text):
        self.memory.add(at, 0x14 + len(text))  # nothing behind the text may be read
        self.memory.put(link, '<Q', at)
        self.memory.put(at, '<Q', len(text))
        self.memory.put(at + 0x14, f'{len(text)}s', text)

    def look(self, *entities, flags=0x10, now=10.0):
        return read_surroundings(self.memory, scanner(*(contact(e, flags, 100.0 + i, e) for i, e in enumerate(entities))),
                                 build_id=BUILD, cache=self.cache, now=now)

    def test_wakes_and_limpets_have_their_type(self):
        self.assertEqual([(o.kind, o.model) for o in self.look(self.LOW, self.HIGH, self.FLASH, self.LIMPET)],
                         [('wake', 'low'), ('wake', 'high'), ('wake', None), ('limpet', 'collector')])

    def test_pilots_of_computers_and_humans(self):
        m, (npc, human, police) = self.memory, (0xB00000, 0xB01000, 0xB02000)
        m.components(RECIPE['paint'], 0x7A0000, [])
        m.components(RECIPE['owners'], 0x710000, [npc, human, police])
        m.components(RECIPE['people'], 0x720000, [0xB05000, 0xB06000])
        size = RECIPE['owners'][1]
        for i, name in ((0, "Joe O'Byrne".encode()), (2, b'$ShipName_Police_Independent;')):
            m.put(0x710080 + i * size + 0xA9, '<B', 1)
            self.key(0x710080 + i * size + 0xA0, 0x740000 + i * 0x100, name)
        m.add(0x750000, 0xD0)
        m.put(0x710080 + size + 0x80, '<Q', 0x750000)
        m.put(0x7500C8, '<Q', 0xB06000)
        self.key(0x720080 + RECIPE['people'][1] + 0x188, 0x760000, 'Zoë'.encode())
        self.assertEqual([o.pilot for o in self.look(npc, human, police, flags=0x81)], ["Joe O'Byrne", 'Zoë', None])
        self.assertEqual([o.pilot for o in self.look(npc, now=20.0)], [None])

    def test_the_pilot_of_a_wake_is_named_only_after_a_scan(self):
        for i, scanned in ((0, 0), (1, 1)):
            at = 0x600080 + i * RECIPE['kinds']['wake'][1]
            self.key(at + 0x270, 0x700000 + i * 0x100, b"$npc_name_decorate:#name=Joe O'Byrne;")
            self.memory.put(at + 0x278, '<B', scanned)
        self.assertEqual([o.name_key for o in self.look(self.LOW, self.HIGH)], [None, "$npc_name_decorate:#name=Joe O'Byrne;"])

    def test_names_come_from_the_table_of_texts_and_are_asked_for_once(self):
        texts = {'Gold_Name': 'Gold', 'OccupiedCryoPod_Name': 'Occupied Escape Pod', 'NavBeacon_Target': ' Nav Beacon', 'focuscrystals_name': 'Focus Crystals'}
        asked, known = [], {}
        around = self.look(self.GOLD, self.POD, self.BEACON, self.DUST)
        for _ in range(2):
            found = with_names(self.memory, around, lambda key: asked.append(key) or texts.get(key), known, 10.0)
        self.assertEqual([(o.kind, o.name, o.own_name) for o in found],
                         [('cargo', 'Gold', False), ('cargo', 'Occupied Escape Pod', True), ('unknown', 'Nav Beacon', False), ('material', 'Focus Crystals', False)])
        self.assertEqual(asked, ['Gold_Name', 'OccupiedCryoPod_Name', 'NavBeacon_Target', 'focuscrystals_name'])

    def test_a_missing_text_gives_no_name_and_is_looked_for_again_later(self):
        around, texts, known = self.look(self.GOLD, self.BEACON), {'Gold_Name': '$other;'}, {}
        self.assertEqual([o.name for o in with_names(self.memory, around, texts.get, known, 10.0)], [None, None])
        texts['Gold_Name'] = 'Gold'
        self.assertEqual([o.name for o in with_names(self.memory, around, texts.get, known, 11.0)], [None, None])
        self.assertEqual([o.name for o in with_names(self.memory, around, texts.get, known, 10.0 + NAME_AGAIN_S)], ['Gold', None])

    def test_a_name_that_cannot_be_read_costs_only_itself(self):
        def fail(at):
            if 0x670000 <= at < 0x670100:
                raise ValueError('nothing there')
        self.memory.before_read = fail
        found = self.look(self.GOLD, self.POD, self.LIMPET, self.BEACON)
        self.assertEqual([(o.kind, o.name_key) for o in found],
                         [('cargo', None), ('cargo', 'OccupiedCryoPod'), ('limpet', None), ('unknown', 'NavBeacon_Target')])
        self.assertIsNone(self.memory.packet_id)

    def test_an_address_used_again_does_not_keep_the_old_words(self):
        self.memory.components(RECIPE['paint'], 0x6A0000, [self.LIMPET])
        self.memory.add(0x6B0000, 0x100)
        self.memory.put(0x6A0080 + 0x2F8, '<Q', 0x6B0000)
        self.memory.put(0x6B0014, '22s', b'PaintJob_Adder_Default')
        self.assertEqual(self.look(self.LIMPET)[0].model, 'collector')
        self.memory.put(0x610080 + 0x38, '<Q', 0)  # the limpet is gone, and a ship has its address
        self.assertEqual(self.look(self.LIMPET, flags=0x81, now=20.0)[0].model, 'Adder')
        self.assertEqual([o.model for o in self.look(self.FLASH, now=30.0)], [None])

    def test_an_item_gives_the_name_when_nothing_else_does(self):
        self.assertEqual([o.name_key for o in self.look(self.TOURIST, self.BEACON)], ['touristbeacon_name', 'NavBeacon_Target'])

    def further_block(self, place, at, owner, before):
        """Another block of a list, which leads to the one before it. The list knows only the newest."""
        size = place[1]
        self.memory.add(at, 0x80 + size)
        self.memory.put(at, '<5Q', at, 0x7F48BAF2BAB79EE4, 0, 0, before)  # the game leaves old bytes at +0x8
        self.memory.put(at + 0x48, '<Q', 0x80 + size)
        self.memory.put(at + 0x80, '<Q', BASE + 0x1000)
        self.memory.put(at + 0x80 + 0x38, '<Q', owner)
        self.memory.put(BASE + place[0] + 0x40, '<Q', at)

    def test_a_full_list_goes_on_in_further_blocks(self):
        megaship, installation, named = 0xC00000, 0xC01000, RECIPE['named']
        self.further_block(named, 0x770000, installation, 0)
        self.further_block(named, 0x780000, megaship, 0x770000)
        self.key(0x770080 + 0x270, 0x790000, b'MULTIPLAYER_SCENARIO93_TITLE')
        self.key(0x780080 + 0x270, 0x790100, b'FIXED_EVENT_MEGASHIPTOURIST_001')
        self.assertEqual([o.name_key for o in self.look(self.BEACON, installation, megaship)],
                         ['NavBeacon_Target', 'MULTIPLAYER_SCENARIO93_TITLE', 'FIXED_EVENT_MEGASHIPTOURIST_001'])

    def test_blocks_that_lead_in_a_circle_are_read_once(self):
        megaship, named = 0xC00000, RECIPE['named']
        self.further_block(named, 0x770000, megaship, 0x770000)
        self.key(0x770080 + 0x270, 0x790000, b'FIXED_EVENT_MEGASHIPTOURIST_001')
        self.assertEqual([o.name_key for o in self.look(megaship)], ['FIXED_EVENT_MEGASHIPTOURIST_001'])

    def test_a_station_has_its_own_name(self):
        ports = [0xC10000 + i * 0x1000 for i in range(3)]
        self.memory.components(RECIPE['stations'], 0x7B0000, ports)
        for i, name in enumerate((b'Coelho Station', b'$Port_Name;')):
            self.key(0x7B0080 + i * RECIPE['stations'][1] + 0x390, 0x7C0000 + i * 0x100, name)
        found = with_names(self.memory, self.look(*ports, flags=0x2), {'Port_Name': 'Aitkins Hub'}.get, {}, 10.0)
        self.assertEqual([(o.kind, o.name) for o in found], [('station', 'Coelho Station'), ('station', 'Aitkins Hub'), ('station', None)])

    def test_a_ship_keeps_its_own_name(self):
        self.assertIsNone(self.look(self.BEACON, flags=0x81)[0].name_key)


class Bodies(unittest.TestCase):
    """A star with two planets, a ring, a moon and a station, laid out as in the game's model of the star system."""

    SCANNER, MODEL, PLACES, ROWS = 0xD00000, 0xD10000, 0xD20000, 0xD30000
    SYSTEM = 0x29C47FF25B9
    # kind, first child and how many, name, place in light seconds
    TREE = ((1, 1, 2, 'Matet', (0.0, 0.0, 340.0)), (2, 3, 1, 'Matet 1', (0.0, 50.0, 340.0)), (2, 4, 2, 'Matet 2', (2.0, 0.0, 0.0)),
            (3, 6, 0, 'Matet 1 A Ring', (0.0, 50.0, 340.0)), (2, 6, 0, 'Matet 2 a', (2.0, 0.0, 0.2)), (6, 6, 0, 'Coelho Station', (2.0, 0.0, 0.01)))
    MARKS = ((0.0, 0.0, 5.1, True), (0.0, 0.7449, 5.066, False), (3.0, 0.0, 0.0, False), (3.0, 0.0, 0.3, False))

    def setUp(self):
        from native.sensor_recipes import KNOWN_SENSOR_RECIPES_BY_BUILD
        m, self.cache = Memory(), SurroundingsCache()
        self.memory = m
        m.add(self.SCANNER, 0xB80)
        m.put(self.SCANNER, '<Q', BASE + KNOWN_SENSOR_RECIPES_BY_BUILD[BUILD]['sensor_vtable_rva'])
        m.put(self.SCANNER + RECIPE['system'], '<Q', self.MODEL)
        n = len(self.TREE)
        m.add(self.MODEL, 0x3B0)
        m.add(self.PLACES, n * 0x180)
        m.add(self.ROWS, n * 16)
        m.put(self.MODEL + 0x258, '<Q', self.SYSTEM)
        m.put(self.MODEL + 0x380, '<QQ', n, self.PLACES)
        m.put(self.MODEL + 0x3A0, '<QQ', n, self.ROWS)
        for k, (kind, first, children, name, place) in enumerate(self.TREE):
            about, text = 0xD40000 + k * 0x1000, 0xD40800 + k * 0x1000
            m.put(self.PLACES + k * 0x180 + 0x160, '<3d', *(v * 299_792_458.0 for v in place))
            m.put(self.ROWS + k * 16, '<IIQ', first, children, about)
            m.add(about, 0x30)
            m.put(about + 0x18, '<Q', self.SYSTEM + (k << 55))
            m.put(about + 0x20, '<I', kind)
            m.put(about + 0x28, '<Q', text)
            m.add(text, 0x14 + len(name))
            m.put(text, '<Q', len(name))
            m.put(text + 0x14, f'{len(name)}s', name.encode())

    def look(self, marks=MARKS):
        sensors = SensorSnapshot(self.SCANNER, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0.0, own_axes=AXES)
        return read_surroundings(self.memory, sensors, build_id=BUILD, cache=self.cache, now=10.0, body_marks=marks)

    def test_marked_bodies_have_their_kind_name_distance_and_direction(self):
        found = self.look()
        self.assertEqual([(o.kind, o.name, round(o.distance_m / 299_792_458.0)) for o in found],
                         [('planet', 'Matet 2', 2), ('moon', 'Matet 2 a', 2), ('star', 'Matet', 340), ('planet', 'Matet 1', 344)])
        self.assertEqual(found[0].unit_ruf, (1.0, 0.0, 0.0))

    def test_what_the_scanner_does_not_mark_is_not_given_away(self):
        self.assertEqual([o.name for o in self.look(self.MARKS[:1])], ['Matet'])
        self.assertEqual(self.look(()), ())
        self.assertEqual(self.look(((0.0, 0.0, 5.1, False),)), ())  # a planet's icon in the direction of the star

    def test_the_names_are_read_once_for_each_system(self):
        self.look()
        first, self.memory.calls = self.memory.calls, 0
        self.look()
        self.assertLess(self.memory.calls, first / 2)
        self.memory.put(self.MODEL + 0x258, '<Q', self.SYSTEM + 1)
        self.memory.put(0xD40800 + 0x14, '5s', b'Dromi')
        self.assertIn('Dromi', [o.name for o in self.look()])

    def test_the_marks_come_from_the_scanner_on_the_known_game_version_only(self):
        from native.radar_bridge import _parse_radar_inst
        raw, icons = bytearray(0x300), bytearray(120)
        raw[0x2F0] = raw[0x2D0] = 1
        struct.pack_into('<3Q', raw, 0x198, 4, 2, 0xE00000)
        struct.pack_into('<8f', icons, 0, 0.1, 0.1, 0.2, 1.0, 0.5, -0.5, 7.0, 1.25)
        struct.pack_into('<8f', icons, 60, 0.3, 0.1, 0.0, 1.0, -2.0, 0.0, 3.0, 0.75)
        self.memory.add(0xDF0000, 0x300)
        self.memory.parts[0xDF0000][:] = raw
        self.memory.add(0xE00000, 120)
        self.memory.parts[0xE00000][:] = icons
        self.memory.packet_id = 1
        for visible_at, marks in ((0x2F0, ((0.5, -0.5, 7.0, True), (-2.0, 0.0, 3.0, False))), (0x2D0, ())):
            self.assertEqual(_parse_radar_inst(self.memory, 0xDF0000, bytes(raw), radar_sys_addr=0, visible_offset=visible_at).body_marks, marks)

    def test_a_model_that_does_not_fit_gives_nothing(self):
        self.memory.put(self.MODEL + 0x3A0, '<Q', 5)
        self.assertEqual(self.look(), ())
        self.assertIsNone(self.memory.packet_id)


class Names(unittest.TestCase):
    def test_ship_types_from_paint_jobs(self):
        for paint, name in (('PaintJob_Adder_Default', 'Adder'), ('PaintJob_DiamondBackXL_Default', 'Diamondback Explorer'),
                            ('PaintJob_DiamondBack_Default', 'Diamondback Scout'), ('PaintJob_eagle_Police_Independent', 'Eagle'),
                            ('PaintJob_viper_mkiv_Police_Independent', 'Viper Mk IV'), ('PaintJob_Type9_Military_Default', 'Type-10 Defender'),
                            ('PaintJob_PG_Empire_Fighter_Default', 'GU-97 fighter'), ('PaintJob_IndFighter_Default', 'Taipan fighter'),
                            ('PaintJob_NewShip_Police_Independent', 'NewShip'), ('', None)):
            with self.subTest(paint=paint):
                self.assertEqual(ship_model(paint), name)

    def test_police_ships_are_known_by_their_paint(self):
        self.assertTrue(is_police('PaintJob_eagle_Police_Independent'))
        self.assertFalse(is_police('PaintJob_Eagle_Default'))

    def test_what_a_chunk_is_made_of(self):
        self.assertEqual(chunk_contents('$indite_name;, $silver_name;'), 'Indite, Silver')
        self.assertIsNone(chunk_contents('\x01\x02'))


if __name__ == '__main__':
    unittest.main()
