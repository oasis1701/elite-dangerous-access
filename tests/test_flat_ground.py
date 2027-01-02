"""Finding flat ground around the ship and leading the pilot onto it, on made-up ground."""
from __future__ import annotations

from dataclasses import replace
import math
import threading
import time
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.landing.flat import find_flat, is_clear, slope_at
from elite_access.landing.guide import FlatGuide
from elite_access.landing.square import Footing, LandingReading, Rock, Square
from elite_access.ground_map import HeightField
from test_ground_map import grids, level, pose

SQUARE = Square(0.0, 0.0, 21.0, 20.0)
NOSES = {'north': (1.0, 0.0), 'east': (0.0, 1.0), 'south': (-1.0, 0.0), 'slanted': (0.6, 0.8)}


def terrace(x, _z, *, start=60.0, end=110.0):
    """A slope of 17 degrees with a level step in it."""
    return 0.3 * (x if x < start else start if x < end else x - (end - start))


def narrow(x, z):
    return terrace(x, z, start=60.0, end=72.0)


def steep(x, _z):
    return 0.3 * x


def field(h):
    made = HeightField(4.0, 8.0)
    for one in grids(h):
        made.add(one)
    return made


class SearchTests(unittest.TestCase):
    def test_the_slope_is_the_one_of_the_ground_whatever_the_heading(self):
        ground = field(steep)
        for dx, dz in NOSES.values():
            self.assertAlmostEqual(slope_at(ground, 10.0, 5.0, dx, dz, SQUARE), 16.7, delta=0.1)
        self.assertIsNone(slope_at(ground, 900.0, 0.0, 1.0, 0.0, SQUARE))

    def test_the_nearest_flat_place(self):
        for nose in NOSES.values():
            spot, _far = find_flat(field(terrace), 0.0, 0.0, *nose, SQUARE)
            self.assertTrue(66.0 <= spot.x <= 100.0, spot)
            self.assertLess(abs(spot.z), 9.0)
            self.assertLess(spot.slope_deg, 4.0)
            self.assertAlmostEqual(spot.height, 18.0, delta=1.0)

    def test_a_step_with_no_room_for_drifting_is_left_out(self):
        self.assertIsNone(find_flat(field(narrow), 0.0, 0.0, 1.0, 0.0, SQUARE)[0])

    def test_nothing_found_says_how_far_was_searched(self):
        spot, far = find_flat(field(steep), 0.0, 0.0, 1.0, 0.0, SQUARE)
        self.assertIsNone(spot)
        self.assertEqual(far, 200.0)  # only the corners of the ground reach farther
        self.assertEqual(find_flat(HeightField(4.0, 8.0), 0.0, 0.0, 1.0, 0.0, SQUARE), (None, 0.0))

    def test_places_near_one_that_was_offered_are_skipped(self):
        first, _far = find_flat(field(terrace), 0.0, 0.0, 1.0, 0.0, SQUARE)
        second, _far = find_flat(field(terrace), 0.0, 0.0, 1.0, 0.0, SQUARE, [(first.x, first.z)])
        self.assertGreaterEqual(math.hypot(second.x - first.x, second.z - first.z), 25.0)

    def test_steep_ground_all_around_is_searched_quickly(self):
        ground, began = field(steep), time.perf_counter()
        find_flat(ground, 0.0, 0.0, 1.0, 0.0, SQUARE)
        self.assertLess(time.perf_counter() - began, 3.0)


def all_grids(h, origin=(0.0, 0.0, 0.0)):
    """As the reader gives them, each with the number of those that are left."""
    found = grids(h, origin=origin)
    return [replace(one, left=len(found) - 1 - n) for n, one in enumerate(found)]


class RockTests(unittest.TestCase):
    def find(self, *rocks, h=level, nose=(1.0, 0.0)):
        return find_flat(field(h), 0.0, 0.0, *nose, SQUARE, rocks=rocks)[0]

    def test_a_rock_under_the_ship_moves_the_place_aside(self):
        self.assertEqual((self.find().x, self.find().z), (0.0, 0.0))
        for nose in NOSES.values():
            spot = self.find((3.0, 4.0, 3.0), nose=nose)
            if math.hypot(spot.x, spot.z) > 25.0:  # so far away the ship arrives with its nose that way
                nose = spot.x / math.hypot(spot.x, spot.z), spot.z / math.hypot(spot.x, spot.z)
            right, ahead = (3.0 - spot.x) * nose[1] - (4.0 - spot.z) * nose[0], (3.0 - spot.x) * nose[0] + (4.0 - spot.z) * nose[1]
            gap = math.hypot(max(0.0, abs(right) - 10.5), max(0.0, abs(ahead) - 10.0)) - 3.0
            self.assertGreaterEqual(gap, 3.0)  # the ship may be three meters off
            self.assertLess(math.hypot(spot.x, spot.z), 26.0)

    def test_a_gap_between_rocks_is_found(self):
        rocks = [(x, z, 3.0) for x in range(-160, 161, 20) for z in range(-160, 161, 20) if math.hypot(x - 52, z) > 22]
        spot = self.find(*rocks)
        self.assertLess(math.hypot(spot.x - 52, spot.z), 17.0)
        self.assertTrue(is_clear(rocks, spot.x, spot.z, 1.0, 0.0, SQUARE))


class YieldTests(unittest.TestCase):
    def test_a_long_search_lets_the_other_threads_work(self):
        """The interpreter runs one thread at a time, and the readers of the flight warnings must not wait for the search."""
        ground, gaps, done = field(steep), [], threading.Event()

        def other():
            last = time.perf_counter()
            while not done.is_set():
                time.sleep(0)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now
        with mock.patch('elite_access.landing.flat.time.sleep', wraps=time.sleep) as rest:
            thread = threading.Thread(target=other)
            thread.start()
            find_flat(ground, 0.0, 0.0, 1.0, 0.0, SQUARE)
            done.set()
            thread.join()
        self.assertGreater(rest.call_count, 20)
        self.assertGreater(len(gaps), 1000)


class Flight:
    """A ship over made-up ground, with a clock."""

    rocks: tuple | None = ()

    def __init__(self, h=terrace, *, nose=(1.0, 0.0), square=SQUARE):
        self.h, self.nose, self.square, self.now, self.origin = h, nose, square, 100.0, (0.0, 0.0, 0.0)
        self.guide, self.left, self.said, self.gear = FlatGuide(lambda work: work()), all_grids(h), [], True

    def be(self, x, z, up=50.0, *, times=1, step=0.5, footing=None, listen=True):
        """Be at a place for some readings, and hear what is said there."""
        said = []
        for _ in range(times):
            self.now += step
            at = pose(x, z, h=self.h, nose=self.nose, up=up, origin=self.origin)
            reading = LandingReading(at, at.right, at.nose, self.square, footing, self.rocks)
            again = self.guide.feed(reading, tuple(self.left), self.now)
            self.left = all_grids(self.h, self.origin) if again else []
            if listen:
                said += self.guide.lines(self.now, self.gear)
        self.said += said
        return said

    def find(self, x=0.0, z=0.0, up=50.0):
        self.be(x, z, up, times=8)
        self.guide.ask(self.now)
        return self.be(x, z, up, times=12)


class GuideTests(unittest.TestCase):
    def setUp(self):
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)

    def test_what_is_said_about_the_place(self):
        self.assertRegex(Flight().find()[0], r'^Flat ground, (6|7|8)\d meters, ahead, (1[4-9]|2\d) meters higher, (level ground|slope [123] degrees?)$')
        self.assertRegex(Flight(nose=(0.0, 1.0)).find()[0], r'^Flat ground, \d\d meters, right, ')
        self.assertEqual(Flight(level).find()[0], 'Flat ground right below, level ground')

    def test_the_answer_waits_for_the_ground(self):
        flight = Flight()
        flight.guide.ask(flight.now)
        said = flight.be(0.0, 0.0, times=14)
        self.assertTrue(said[-1].startswith('Flat ground, '), said)

    def test_ground_that_never_comes_and_ground_without_a_flat_place(self):
        flight = Flight()
        flight.left = []
        flight.guide.ask(flight.now)
        flight.guide.feed(None, (), flight.now)
        self.assertEqual(flight.guide.lines(flight.now + 1.5, True), ['Searching'])
        self.assertEqual(flight.guide.lines(flight.now + 7.0, True), ['Ground not known here'])
        self.assertEqual(flight.guide.lines(flight.now + 9.0, True), [])
        self.assertEqual(Flight(steep).find()[-1], 'No flat ground within 200 meters')

    def test_a_second_press_gives_the_next_place(self):
        flight = Flight()
        flight.find()
        first = flight.guide.place
        flight.guide.ask(flight.now)
        flight.be(0.0, 0.0, times=3)
        second = flight.guide.place
        self.assertGreaterEqual(math.dist(first.position, second.position), 25.0)
        self.assertNotEqual(first.serial, second.serial)
        flight.be(0.0, 0.0, times=30)  # longer than ten seconds
        flight.guide.ask(flight.now)
        flight.be(0.0, 0.0, times=3)
        self.assertAlmostEqual(math.dist(first.position, flight.guide.place.position), 0.0, places=3)

    def test_the_beacon_is_level_and_climbs_over_a_ridge(self):
        flight = Flight()
        flight.find()
        aim = flight.guide.aim(flight.now)
        self.assertFalse(aim.quiet)
        self.assertGreater(aim.unit_ruf[2], 0.99)
        self.assertAlmostEqual(aim.unit_ruf[1], 0.0, places=2)
        flight.be(0.0, 0.0, 10.0)  # the ground on the way rises to 18 meters
        aim = flight.guide.aim(flight.now)
        self.assertAlmostEqual(aim.unit_ruf[1] / aim.unit_ruf[2] * aim.distance_m, 28.0, delta=2.0)

    def test_the_beacon_is_right_for_a_ship_that_leans(self):
        flight = Flight()
        flight.find()
        at = pose(0.0, 0.0, h=terrace, up=50.0)
        tilt = math.radians(20.0)
        nose = tuple(math.cos(tilt) * n + math.sin(tilt) * u for n, u in zip(at.nose, at.up))
        roof = tuple(math.cos(tilt) * u - math.sin(tilt) * n for n, u in zip(at.nose, at.up))
        flight.guide.feed(LandingReading(type(at)(**{**at.__dict__, 'nose': nose, 'roof': roof}), at.right, at.nose, SQUARE, None), (), flight.now)
        self.assertAlmostEqual(math.degrees(math.asin(flight.guide.aim(flight.now).unit_ruf[1])), -20.0, delta=0.5)

    def test_old_readings_give_no_direction(self):
        flight = Flight()
        flight.find()
        self.assertIsNone(flight.guide.aim(flight.now + 2.0))
        self.assertEqual(flight.guide.lines(flight.now + 2.0, True), [])

    def test_the_place_stays_when_the_game_moves_the_origin(self):
        flight = Flight()
        flight.find()
        before = flight.guide.place.position
        flight.origin = (300.0, 20.0, -150.0)
        flight.be(20.0, 0.0, times=8)
        self.assertEqual(flight.guide.place.position, before)
        aim = flight.guide.aim(flight.now)
        self.assertGreater(aim.unit_ruf[2], 0.99)

    def near(self, right, ahead, nose=(1.0, 0.0), up=30.0, flight=None):
        """What is said with the place this far to the right and ahead."""
        flight = flight or Flight(level, nose=nose)
        if flight.guide.place is None:
            flight.find()
            flight.be(-60.0, -60.0)
        x, _y, z = pose(0, 0).turn.point(flight.guide.place.position)
        nx, nz = nose
        return flight.be(x - ahead * nx - right * nz, z - ahead * nz + right * nx, up), flight

    def test_corrections_name_the_side_and_the_larger_part_first(self):
        for nose in NOSES.values():
            self.assertEqual(self.near(-8.0, 3.0, nose)[0], ['8 meters left, 3 forward'])
            self.assertEqual(self.near(4.0, -11.0, nose)[0], ['11 meters back, 4 right'])
        self.assertEqual(self.near(0.8, 6.2)[0], ['6 meters forward'])

    def test_the_beacon_rests_near_the_place(self):
        _said, flight = self.near(0.0, 20.0)
        self.assertTrue(flight.guide.aim(flight.now).quiet)
        self.near(0.0, 30.0, flight=flight)
        self.assertTrue(flight.guide.aim(flight.now).quiet)
        self.near(0.0, 40.0, flight=flight)
        self.assertFalse(flight.guide.aim(flight.now).quiet)

    def test_corrections_come_with_changes_and_not_too_often(self):
        said, flight = self.near(0.0, 20.0)
        self.assertEqual(said, ['20 meters forward'])
        said = [self.near(0.0, 20.0 - n, flight=flight)[0] for n in range(1, 13)]  # two meters a second, twice a second
        said = [line for lines in said for line in lines]
        self.assertEqual(said, ['16 meters forward', '12 meters forward', '8 meters forward'])
        self.assertEqual([self.near(0.0, 8.5, flight=flight)[0] for _ in range(8)], [[]] * 8)

    def test_a_pilot_who_stops_just_short_of_the_place_is_told_again(self):
        """From 6 to 4 meters is less than the change that is worth a line, and still not over the place."""
        said, flight = self.near(0.0, 6.0)
        self.assertEqual(said, ['6 meters forward'])
        said = [line for _ in range(16) for line in self.near(0.0, 4.1, flight=flight)[0]]
        self.assertEqual(said, ['4 meters forward'])
        said = [line for _ in range(60) for line in self.near(0.0, 4.1, flight=flight)[0]]
        self.assertEqual(said, ['4 meters forward', '4 meters forward'])

    def test_a_place_close_by_gives_its_distance_once(self):
        flight = Flight()
        said = flight.find(56.0)
        self.assertEqual(len(said), 1, said)
        self.assertRegex(said[0], '^Flat ground, 12 meters forward, slope ')
        self.assertEqual(flight.be(56.0, 0.0, times=6), [])

    def test_when_all_places_were_offered(self):
        flight = Flight(lambda x, z: terrace(math.hypot(x, z), 0.0, start=150.0, end=151.0) if math.hypot(x, z) > 30 else 9.0)
        self.assertEqual(flight.find()[0][:23], 'Flat ground right below')
        flight.guide.ask(flight.now)
        self.assertEqual(flight.be(0.0, 0.0, times=8)[-1], 'No other flat ground within 200 meters')

    def test_a_search_that_breaks_still_answers(self):
        flight = Flight()
        with mock.patch('elite_access.landing.guide.find_flat', side_effect=ValueError):
            self.assertEqual(flight.find()[-1:], ['Ground not known here'])
        self.assertFalse(flight.guide.busy)

    def test_over_the_place_it_is_quiet_until_the_ship_drifts_away(self):
        _said, flight = self.near(0.0, 8.0)
        self.assertEqual(self.near(1.0, 2.0, flight=flight)[0], ['Over flat ground, sink with F'])
        self.assertEqual([self.near(0.0, 4.5, up=10.0, flight=flight)[0] for _ in range(6)], [[]] * 6)
        self.assertEqual(self.near(-6.0, 0.0, flight=flight)[0], ['6 meters left'])
        self.assertEqual(self.near(0.0, 0.0, flight=flight)[0], ['Over flat ground, sink with F'])

    def test_with_the_gear_up_the_pilot_hears_that_first(self):
        _said, flight = self.near(0.0, 8.0)
        flight.gear = False
        self.assertEqual(self.near(0.0, 0.0, flight=flight)[0], ['Over flat ground, landing gear up'])
        flight.gear = True
        self.assertEqual(self.near(0.0, 0.0, flight=flight)[0], ['Over flat ground, sink with F'])

    def rock(self, x, z, radius=3.0, h=level):
        """A rock that sits half in the ground, as those on Chati 1 did."""
        at = pose(x, z, h=h)
        return Rock(at.position, radius)

    def test_rocks_are_left_out_and_small_ones_do_not_matter(self):
        flight = Flight(level)
        flight.rocks = (self.rock(4.0, 4.0, 1.3),)
        self.assertEqual(flight.find()[0], 'Flat ground right below, level ground')
        flight = Flight(level)
        flight.rocks = (self.rock(4.0, 4.0),)
        self.assertRegex(flight.find()[0], r'^Flat ground, (1\d|2\d) meters (left|right|forward|back)')

    def test_the_answer_waits_for_the_rocks_but_not_for_ever(self):
        flight = Flight(level)
        flight.rocks = None
        said = flight.find()
        self.assertEqual(said[0], 'Searching')
        self.assertTrue(said[1].startswith('Flat ground'), said)

    def test_rocks_that_show_up_on_the_way_move_the_place(self):
        """The game knows rocks only up to about 150 meters away."""
        flight = Flight()
        flight.find()
        before = flight.guide.place
        x, _y, z = pose(0, 0).turn.point(before.position)
        flight.rocks = (self.rock(x, z, 4.0, terrace),)
        said = flight.be(0.0, 0.0, times=4)
        self.assertEqual(len(said), 1, said)
        self.assertRegex(said[0], '^Rocks there. Flat ground, [0-9]+ meters, ')
        self.assertNotEqual(flight.guide.place.serial, before.serial)
        self.assertEqual(flight.be(0.0, 0.0, times=6), [])

    def test_the_place_does_not_jump_while_the_ship_turns_towards_it(self):
        flight = Flight()
        flight.rocks = tuple(self.rock(x, z, 3.0, terrace) for x in range(60, 111, 25) for z in range(-90, 91, 30))
        flight.find()
        place = flight.guide.place
        self.assertIsNotNone(place)
        for degrees in range(0, 360, 15):
            flight.nose = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
            flight.rocks = tuple(reversed(flight.rocks))  # they come in any order
            self.assertEqual(flight.be(0.0, 0.0), [])
        self.assertIs(flight.guide.place, place)

    def test_rocks_everywhere(self):
        flight = Flight()
        flight.find()
        flight.rocks = tuple(self.rock(x, z, 5.0, terrace) for x in range(-200, 201, 16) for z in range(-200, 201, 16))
        self.assertEqual(flight.be(0.0, 0.0, times=6), ['Rocks there. No flat ground within 200 meters'])
        self.assertTrue(flight.guide.aim(flight.now).quiet)

    def test_no_new_place_while_the_ship_sinks_onto_this_one(self):
        _said, flight = self.near(0.0, 0.0)
        x, _y, z = pose(0, 0).turn.point(flight.guide.place.position)
        flight.rocks = (self.rock(x + 4.0, z),)
        self.assertEqual(flight.be(x, z, 8.0, times=6), [])

    def test_ground_that_refuses_the_ship(self):
        _said, flight = self.near(0.0, 0.0)
        x, _y, z = pose(0, 0).turn.point(flight.guide.place.position)
        refused = Footing(9.0, 1.9, False)  # the ship lay on the ground like this on 27 December
        self.assertEqual(flight.be(x, z, 5.0, times=9, footing=refused), [])
        self.assertEqual(flight.be(x, z, 5.0, times=3, footing=refused), ['Unsuitable here, Left Alt N for the next place'])
        self.assertEqual(flight.be(x + 10.0, z, 20.0, times=5), [])
        self.assertTrue(flight.guide.aim(flight.now).quiet)
        before = flight.guide.place.position
        flight.be(x, z, times=30)
        flight.guide.ask(flight.now)
        flight.be(x, z, times=3)
        self.assertGreaterEqual(math.dist(before, flight.guide.place.position), 25.0)

    def test_a_short_touch_or_ground_that_is_fine_is_no_refusal(self):
        _said, flight = self.near(0.0, 0.0)
        x, _y, z = pose(0, 0).turn.point(flight.guide.place.position)
        for footing in (Footing(9.0, 0.0, False), Footing(9.0, 0.0, True), None, Footing(9.0, 6.0, False)):
            self.assertEqual(flight.be(x, z, 5.0, times=7, footing=footing), [])
        for n in range(20):  # it slides and settles, and the game may still say yes
            self.assertEqual(flight.be(x - 2.0 + 0.2 * n, z, 5.0, footing=Footing(9.0, 1.5, False)), [])

    def test_a_larger_ship_than_was_thought(self):
        """The game tells the size of the square only near the ground, with the gear down."""
        flight = Flight(lambda x, z: 2.0 * terrace(x, z), square=None)
        flight.find()
        self.assertIsNotNone(flight.guide.place)
        flight.square = Square(0.0, 0.0, 60.0, 90.0)
        self.assertEqual(flight.be(0.0, 0.0, times=4), ['Too steep there for this ship, Left Alt N for the next place'])

    # --- what the review of 28 December 2026 found ------------------------------------------------------------

    def at_place(self, flight):
        view = flight.guide._ground.view()
        x, _y, z = view.to_grid.point(flight.guide.place.position)
        return x, z

    def test_a_larger_ship_looks_at_the_rocks_again(self):
        flight = Flight(level)
        flight.find()
        x, z = self.at_place(flight)
        flight.rocks = (self.rock(x + 20.0, z),)
        flight.be(x - 60.0, z, times=8)
        self.assertEqual(self.at_place(flight), (x, z))  # beside the usual ship
        flight.square = Square(0.0, 0.0, 40.0, 60.0)
        self.assertRegex(' '.join(flight.be(x - 60.0, z, times=12)), 'Rocks there')

    def test_a_ship_that_lies_beside_the_place_does_not_refuse_it(self):
        flight = Flight(level)
        flight.find()
        x, z = self.at_place(flight)
        said = flight.be(x - 15.0, z, 1.0, times=40, footing=Footing(4.0, 0.5, False))
        self.assertFalse(any('Unsuitable' in line for line in said), said)
        self.assertEqual(flight.guide._refused, [])

    def test_rocks_that_come_during_the_search_are_looked_at(self):
        flight, held = Flight(level), []
        flight.be(0.0, 0.0, times=10)
        flight.guide._aside = held.append
        flight.guide.ask(flight.now if hasattr(flight, 'now') else 0.0)
        flight.be(0.0, 0.0, times=2)
        search = next(w for w in held if 'search' in w.__qualname__)
        flight.rocks = (self.rock(4.0, 4.0, 5.0),)
        flight.be(0.0, 0.0, times=1)
        search()
        flight.guide._aside = lambda work: work()
        self.assertRegex(' '.join(flight.be(0.0, 0.0, 200.0, times=1) + flight.be(-60.0, 0.0, times=12)), 'Rocks there')

    def test_nothing_leads_down_while_the_mod_looks_for_another_place(self):
        flight, held = Flight(level), []
        flight.find()
        x, z = self.at_place(flight)
        flight.be(x - 12.0, z, times=3)
        flight.guide._aside = held.append
        flight.rocks = (self.rock(x + 2.0, z, 5.0),)
        flight.be(x - 12.0, z, times=2)
        self.assertTrue(flight.guide.asks_by_itself)
        self.assertEqual(flight.be(x, z, times=3), [])

    def test_the_end_forgets_the_place(self):
        flight = Flight()
        flight.find()
        self.assertTrue(flight.guide.busy)
        flight.guide.end()
        self.assertFalse(flight.guide.busy)
        self.assertIsNone(flight.guide.place)
        self.assertEqual(flight.be(0.0, 0.0, times=3), [])


if __name__ == '__main__':
    unittest.main()
