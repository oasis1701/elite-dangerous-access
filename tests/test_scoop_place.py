"""Reading where the cargo scoop of our own ship sits, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import unittest

from native.gun_ranges import KNOWN_GUNS_BY_BUILD
from native.scoop_place import BELOW_HATCH_M, KNOWN_HATCHES_BY_BUILD, SHIP_EVERY_S, TRY_AGAIN_S, ScoopCache, read_scoop_place
from test_surroundings import BASE, Memory

BUILD, KNOWN = next(iter(KNOWN_HATCHES_BY_BUILD.items()))
SENSOR, SENSOR_TYPE, OURS, THEIRS = 0x700000, 0x55C8C00, 0x710000, 0x720000
HATCHES, HANDLES, LOCATIONS = 0x500000, 0x600000, 0x800000
IN_LOCATION = KNOWN['location_place'] - KNOWN['location_entry']
PLACES = ((THEIRS, (0.0, -2.62, -3.16)), (OURS, (0.0, -0.23, -6.6)))


class ScoopPlaceTests(unittest.TestCase):
    def setUp(self):
        self.memory, self.cache = Memory(), ScoopCache()
        self.memory.add(SENSOR, 0x600)
        self.memory.put(SENSOR, '<Q', BASE + SENSOR_TYPE)
        self.memory.put(SENSOR + KNOWN_GUNS_BY_BUILD[BUILD]['sensor_ship'], '<Q', OURS)
        self.memory.components(KNOWN['hatches'], HATCHES, [0x910000, 0x920000])
        for i, (ship, place) in enumerate(PLACES):
            hatch, handle, location = HATCHES + 0x80 + i * KNOWN['hatches'][1], HANDLES + i * 0x1000, LOCATIONS + i * 0x1000
            self.memory.add(handle, 0x100)
            self.memory.add(location, 0x100)
            self.memory.put(hatch, '<Q', BASE + KNOWN['hatch_type'])
            self.memory.put(hatch + KNOWN['hatch_ship'], '<Q', handle)
            self.memory.put(handle + 0xC8, '<Q', ship)
            self.memory.put(hatch + KNOWN['hatch_location'], '<Q', location)
            self.memory.put(location + IN_LOCATION, '<3f', *place)

    def look(self, now, build=BUILD):
        found = read_scoop_place(self.memory, build_id=build, sensor=SENSOR, sensor_type=SENSOR_TYPE, cache=self.cache, now=now)
        return None if found is None else tuple(round(v, 2) for v in found)

    def test_the_hatch_of_our_own_ship_counts_and_the_scoop_is_below_it(self):
        self.assertEqual(self.look(10.0), (0.0, round(-0.23 - BELOW_HATCH_M, 2), -6.6))

    def test_it_is_read_again_only_now_and_then(self):
        self.look(10.0)
        self.memory.calls = 0
        self.look(10.0 + SHIP_EVERY_S / 2)
        self.assertEqual(self.memory.calls, 0)
        self.look(10.0 + SHIP_EVERY_S)
        self.assertGreater(self.memory.calls, 0)

    def test_without_our_hatch_or_with_nonsense_it_is_not_known(self):
        self.memory.put(LOCATIONS + 0x1000 + IN_LOCATION, '<3f', 0.0, float('nan'), -6.6)
        self.assertIsNone(self.look(10.0))
        self.memory.put(HANDLES + 0x1000 + 0xC8, '<Q', THEIRS)
        self.assertIsNone(self.look(10.0 + TRY_AGAIN_S))

    def test_an_unknown_version_is_never_read(self):
        self.assertIsNone(self.look(10.0, build='0' * 64))
        self.assertEqual(self.memory.calls, 0)
