"""Reading how far our own guns reach, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import unittest

from native.gun_ranges import FIGHT_S, FIXED, GIMBALLED, GUNS_EVERY_S, KEEP_S, KNOWN_GUNS_BY_BUILD, RANGES_EVERY_S, TURRETED, FightCache, GunCache, guns_locked, read_fights, read_gun_ranges, read_own_hit
from native.menu_watch_probe import PacketAnchorChanged
from native.surroundings import KNOWN_SURROUNDINGS_BY_BUILD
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
            self.memory.put(numbers + KNOWN['mount_kind'], '<I', GIMBALLED)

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

    def arm(self, *guns):
        """Put both of our guns in the fire group, each with its mount and whether the game has it locked on."""
        self.cache = GunCache()
        for i, (kind, locked) in enumerate(guns):
            self.memory.put(self.mount(i) + KNOWN['mount_active'], '<B', 1)
            self.memory.put(NUMBERS + i * 0x100 + KNOWN['mount_kind'], '<I', kind)
            self.memory.put(self.control(i) + KNOWN['control_locked'], '<B', locked)
        ranges = self.look(10.0)
        return ranges, guns_locked(self.cache)

    def test_turrets_count_neither_for_the_lock_nor_for_the_range(self):
        # 2026-12-29: two turreted lasers kept the tone on with the target 40 degrees off, while the Multi-Cannons pointed ahead.
        cannon = ((4000.0, 2000.0),)
        self.assertEqual(self.arm((TURRETED, 1), (GIMBALLED, 0)), (cannon, False))
        self.assertEqual(self.arm((TURRETED, 1), (GIMBALLED, 1)), (cannon, True))
        self.assertEqual(self.arm((TURRETED, 0), (GIMBALLED, 1)), (cannon, True))
        self.assertEqual(self.arm((TURRETED, 1), (TURRETED, 1)), ((), False))

    def turret(self, i, kind, on, state=3, active=1, symbol='Hpt_PulseLaser_Turret_Medium'):
        mount, control, item, text = self.mount(i), self.control(i), 0xA00000 + i * 0x1000, 0xB00000 + i * 0x1000
        self.memory.put(mount + KNOWN['mount_active'], '<B', active)
        self.memory.put(mount + KNOWN['mount_state'], '<I', state)
        self.memory.put(mount + KNOWN['mount_on'], '<I', on)
        self.memory.put(NUMBERS + i * 0x100 + KNOWN['mount_kind'], '<I', kind)
        self.memory.add(item, 0x100)
        self.memory.add(text, 0x80)
        self.memory.put(control + KNOWN['control_item'], '<Q', item)
        self.memory.put(item + KNOWN['item_symbol'], '<Q', text)
        self.memory.put(text, '<Q', len(symbol))
        self.memory.put(text + 0x14, f'{len(symbol)}s', symbol.encode())

    def turrets(self, now=10.0):
        self.look(now)
        return None if self.cache.turrets is None else {(g.entity, g.on, g.name_key) for g in self.cache.turrets}

    def test_turrets_say_whether_they_are_switched_on(self):
        # 2026-12-31: three turreted lasers went to 1 together when their trigger was pressed. The Multi-Cannons stayed at 0.
        name = 'Hpt_PulseLaser_Turret_Medium_name'
        self.turret(0, TURRETED, on=0)
        self.turret(1, GIMBALLED, on=0)
        self.assertEqual(self.turrets(), {(GUNS[0][0], False, name)})
        for i, count in enumerate((1, 2, 256), 1):  # the game counts and only asks whether it is above 0
            self.memory.put(self.mount(0) + KNOWN['mount_on'], '<I', count)
            self.assertEqual(self.turrets(10.0 + i * RANGES_EVERY_S), {(GUNS[0][0], True, name)})

    def test_a_name_that_fails_costs_nothing_else(self):
        self.turret(0, TURRETED, on=1)
        self.memory.put(self.control(0) + KNOWN['control_item'], '<Q', 0xA00000 + 0x1000)  # nothing that may be read
        self.turret(1, GIMBALLED, on=0)
        self.memory.before_read = self.fail_at(0xA00000 + 0x1000)
        self.assertEqual(self.turrets(), {(GUNS[0][0], True, None)})
        self.assertEqual(self.cache.ranges, ((4000.0, 2000.0),))

    @staticmethod
    def fail_at(place):
        def check(at):
            if place <= at < place + 0x1000:
                raise ValueError('not there')
        return check

    def test_a_turret_of_another_fire_group_still_counts(self):
        self.turret(1, TURRETED, on=1, active=0)
        self.assertEqual({g[:2] for g in self.turrets()}, {(GUNS[1][0], True)})

    def test_turrets_that_are_not_out_are_left_out(self):
        for state, there in ((0, False), (1, True), (2, True), (3, True), (4, False)):  # on the way out they count already, for "1 of 3"
            with self.subTest(state=state):
                self.cache = GunCache()
                self.turret(0, TURRETED, on=0, state=state)
                self.assertEqual(bool(self.turrets()), there)

    def test_turrets_of_others_are_never_ours(self):
        self.turret(2, TURRETED, on=1)
        self.assertEqual(self.turrets(), set())

    def test_an_unknown_gun_hides_the_range_but_not_the_turrets(self):
        self.turret(0, TURRETED, on=1)
        self.turret(1, GIMBALLED, on=0)
        self.memory.put(self.control(1) + KNOWN['control_numbers'], '<Q', 0)
        self.assertEqual({g[:2] for g in self.turrets()}, {(GUNS[0][0], True)})
        self.assertIsNone(self.cache.ranges)

    def test_fixed_guns_have_no_lock_of_their_own(self):
        self.assertIsNone(self.arm((FIXED, 0), (FIXED, 0))[1])
        self.assertEqual(self.arm((TURRETED, 1), (FIXED, 0)), (((4000.0, 2000.0),), None))

    def test_a_gun_without_numbers_makes_the_whole_answer_unknown(self):
        self.memory.put(self.control(0) + KNOWN['control_numbers'], '<Q', 0)
        self.assertIsNone(self.look(10.0))
        self.assertIsNone(guns_locked(self.cache))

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


class OwnHitTests(unittest.TestCase):
    TARGET, OTHER, OWN, US, SOMEONE = 0x910000, 0x920000, 0x930000, 0x940000, 0x950000
    TRACKERS, OWNERS = 0x500000, 0x600000

    def setUp(self):
        self.memory, self.cache = Memory(), GunCache()
        self.memory.add(SENSOR, 0x600)
        self.memory.put(SENSOR, '<Q', BASE + SENSOR_TYPE)
        self.memory.put(SENSOR + 0x38, '<Q', self.OWN)
        self.memory.components(KNOWN['trackers'], self.TRACKERS, [self.OTHER, self.TARGET])
        owners = KNOWN_SURROUNDINGS_BY_BUILD[BUILD]['owners']
        self.memory.components(owners, self.OWNERS, [self.OTHER, self.OWN])
        for i in (0, 1):
            self.memory.put(self.tracker(i), '<Q', BASE + KNOWN['tracker_type'])
            self.memory.put(self.OWNERS + 0x80 + i * owners[1], '<Q', BASE + KNOWN['owner_type'])
        self.memory.put(self.OWNERS + 0x80 + owners[1] + KNOWN['flown_by'], '<Q', self.US)

    def tracker(self, i):
        return self.TRACKERS + 0x80 + i * KNOWN['trackers'][1]

    def hit(self, i, seconds, nanoseconds=0, by=US):
        self.memory.put(self.tracker(i) + KNOWN['own_hit'], '<qI', seconds, nanoseconds)
        self.memory.put(self.tracker(i) + KNOWN['hit_by'], '<Q', by)

    def look(self, now, target=TARGET, build=BUILD):
        return read_own_hit(self.memory, build_id=build, target=target, sensor=SENSOR, sensor_type=SENSOR_TYPE, cache=self.cache, now=now)

    def test_the_time_of_our_last_hit_on_the_target(self):
        self.assertEqual(self.look(10.0), 0)
        self.hit(0, 77)  # another ship
        self.assertEqual(self.look(10.1), 0)
        self.hit(1, 77, 5)
        self.assertEqual(self.look(10.2), 77 * 10**9 + 5)
        self.assertEqual(self.look(10.3, target=self.OTHER), 77 * 10**9)

    def test_the_hit_of_another_player_is_not_ours(self):
        self.hit(1, 77, by=self.SOMEONE)
        self.assertEqual(self.look(10.0), 0)

    def test_after_the_search_the_lists_stay_closed(self):
        self.look(10.0)
        self.memory.calls = 0
        self.look(10.1)
        self.assertEqual(self.memory.calls, 0)  # only the fields of the two known objects

    def test_a_tracker_that_went_to_another_ship_is_not_read(self):
        self.hit(1, 77)
        self.look(10.0)
        self.memory.put(self.tracker(1) + 0x38, '<Q', 0x960000)
        self.assertIsNone(self.look(10.1))

    def test_nobody_knows_without_a_target_or_on_another_version(self):
        self.assertIsNone(self.look(10.0, target=0))
        self.assertIsNone(self.look(10.0, target=0x960000))
        self.assertIsNone(self.look(10.0, build='0' * 64))


class FightReadingTests(unittest.TestCase):
    A, B, TRACKERS, HANDLE = 0x910000, 0x920000, 0x500000, 0x960000

    def setUp(self):
        self.memory, self.cache = Memory(), FightCache()
        self.memory.components(KNOWN['trackers'], self.TRACKERS, [self.A, self.B])
        for i, ship in enumerate((self.A, self.B)):
            self.memory.add(self.HANDLE + i * 0x1000, 0xD0)
            self.memory.put(self.HANDLE + i * 0x1000 + 0xC8, '<Q', ship)

    def hit(self, victim, attacker, seconds):
        at = self.TRACKERS + 0x80 + victim * KNOWN['trackers'][1]
        self.memory.put(at + KNOWN['any_hit'], '<qI', seconds, 0)
        self.memory.put(at + KNOWN['any_hit_by'], '<Q', self.HANDLE + attacker * 0x1000 if attacker is not None else 0)

    def look(self, now, build=BUILD):
        return read_fights(self.memory, build_id=build, ships={self.A, self.B}, cache=self.cache, now=now)

    def test_a_hit_counts_when_it_happens_and_for_a_while(self):
        self.hit(0, 1, 500)
        self.assertEqual(self.look(10.0), {})  # nobody knows how long ago that was
        self.hit(0, 1, 501)
        self.assertEqual(self.look(11.0), {self.A: (self.B,)})
        self.assertEqual(self.look(11.0 + FIGHT_S - 0.5), {self.A: (self.B,)})
        self.assertEqual(self.look(11.0 + FIGHT_S), {})

    def test_all_attackers_of_the_last_moments_are_kept(self):
        self.look(10.0)
        self.hit(0, 1, 501)
        self.look(11.0)
        self.hit(0, None, 502)
        self.assertEqual(self.look(12.0), {self.A: (0, self.B)})

    def test_nothing_on_another_version(self):
        self.assertEqual(self.look(10.0, build='0' * 64), {})


if __name__ == '__main__':
    unittest.main()
