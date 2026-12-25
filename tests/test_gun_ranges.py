"""Reading how far our own guns reach, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import unittest

from native.gun_ranges import GUNS_EVERY_S, KEEP_S, KNOWN_GUNS_BY_BUILD, RANGES_EVERY_S, GunCache, read_gun_ranges
from native.menu_watch_probe import PacketAnchorChanged
from test_surroundings import BASE, Memory

BUILD, KNOWN = next(iter(KNOWN_GUNS_BY_BUILD.items()))
SENSOR, SENSOR_TYPE, OURS, THEIRS = 0x700000, 0x55C8C00, 0x710000, 0x720000
MOUNTS, CONTROLS, NUMBERS = 0x500000, 0x600000, 0x800000
GUNS = ((0x910000, OURS, 1, 3000.0, 500.0), (0x920000, OURS, 0, 4000.0, 2000.0), (0x930000, THEIRS, 1, 9000.0, 9000.0))


class GunRangeTests(unittest.TestCase):
    def setUp(self):
        self.memory, self.cache = Memory(), GunCache()
        self.memory.add(SENSOR, 0x600)
        self.memory.put(SENSOR, '<Q', BASE + SENSOR_TYPE)
        self.memory.put(SENSOR + KNOWN['sensor_ship'], '<Q', OURS)
        self.memory.add(NUMBERS, 0x1000)
        owners = [gun[0] for gun in GUNS]
        # The guns stand in the two lists in a different order.
        self.memory.components(KNOWN['mounts'], MOUNTS, owners)
        self.memory.components(KNOWN['controls'], CONTROLS, owners[::-1])
        for i, (_entity, ship, active, far, full) in enumerate(GUNS):
            mount, control, numbers = self.mount(i), self.control(i), NUMBERS + i * 0x100
            self.memory.put(mount, '<Q', BASE + KNOWN['mount_type'])
            self.memory.put(mount + KNOWN['mount_ship'], '<Q', ship)
            self.memory.put(mount + KNOWN['mount_active'], '<B', active)
            self.memory.put(control, '<Q', BASE + KNOWN['control_type'])
            self.memory.put(control + KNOWN['control_numbers'], '<Q', numbers)
            self.memory.put(numbers + KNOWN['range'], '<f', far)
            self.memory.put(numbers + KNOWN['full_damage'], '<f', full)

    @staticmethod
    def mount(i):
        return MOUNTS + 0x80 + i * KNOWN['mounts'][1]

    @staticmethod
    def control(i):
        return CONTROLS + 0x80 + (len(GUNS) - 1 - i) * KNOWN['controls'][1]

    def look(self, now, build=BUILD):
        return read_gun_ranges(self.memory, build_id=build, sensor=SENSOR, sensor_type=SENSOR_TYPE, cache=self.cache, now=now)

    def test_only_our_guns_in_the_active_fire_group_count(self):
        self.assertEqual(self.look(10.0), ((3000.0, 500.0),))
        self.memory.put(self.mount(1) + KNOWN['mount_active'], '<B', 1)
        self.assertEqual(self.look(10.0 + RANGES_EVERY_S / 2), ((3000.0, 500.0),))
        self.assertCountEqual(self.look(10.0 + RANGES_EVERY_S), ((3000.0, 500.0), (4000.0, 2000.0)))

    def test_a_gun_without_numbers_makes_the_whole_answer_unknown(self):
        self.memory.put(self.control(0) + KNOWN['control_numbers'], '<Q', 0)
        self.assertIsNone(self.look(10.0))

    def test_nonsense_is_no_range(self):
        for far, full in ((float('nan'), 500.0), (1e9, 500.0), (3000.0, -1.0)):
            with self.subTest(far=far, full=full):
                self.cache = GunCache()
                self.memory.put(NUMBERS + KNOWN['range'], '<f', far)
                self.memory.put(NUMBERS + KNOWN['full_damage'], '<f', full)
                self.assertIsNone(self.look(10.0))

    def test_what_has_no_range_is_no_gun(self):
        self.memory.put(NUMBERS + KNOWN['range'], '<f', 0.0)
        self.assertEqual(self.look(10.0), ())

    def test_after_the_search_only_a_few_places_are_read(self):
        self.look(10.0)
        self.memory.calls = 0
        self.look(10.0 + RANGES_EVERY_S)
        self.assertLessEqual(self.memory.calls, 2)

    def test_a_failed_reading_keeps_the_last_answer_only_briefly(self):
        self.look(10.0)

        def moved(_at):
            self.memory.packet_id = None
            raise PacketAnchorChanged(1, 'moved')

        self.memory.before_read = moved
        self.assertEqual(self.look(10.0 + RANGES_EVERY_S), ((3000.0, 500.0),))
        self.assertIsNone(self.look(10.0 + KEEP_S))
        self.memory.before_read = None
        self.assertEqual(self.look(10.0 + KEEP_S + GUNS_EVERY_S), ((3000.0, 500.0),))

    def test_an_unknown_version_is_never_read(self):
        self.assertIsNone(self.look(10.0, build='0' * 64))
        self.assertEqual(self.memory.calls, 0)


if __name__ == '__main__':
    unittest.main()
