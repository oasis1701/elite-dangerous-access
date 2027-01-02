"""Flies made-up ships to made-up ports by following the planet guide, and checks where they arrive."""
from __future__ import annotations

import math
import random
import unittest

from dataclasses import replace

from elite_access.enhanced_beacon.planet_guide import (
    Body, PlanetFacts, PlanetGuide, arrival_angle_deg, body_in_the_way, horizon_distance_m,
)
from elite_access.i18n import use_language

DROMI = 2_950_575.5  # radius of Dromi 3 a, from the game


def _sub(a, b): return tuple(x - y for x, y in zip(a, b))
def _dot(a, b): return sum(x * y for x, y in zip(a, b))
def _size(a): return math.sqrt(_dot(a, a))
def _unit(a): return tuple(x / _size(a) for x in a)
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class Flight:
    """A ship in supercruise that turns towards the beacon as far as its turning speed allows."""

    def __init__(self, radius, height, around_deg, *, port_height=0.0, on_ground=None, nose_down_deg=20.0, roll_deg=0.0,
                 turn_deg_s=12.0, human=False):
        self.radius, self.on_ground, self.turn = radius, on_ground, math.radians(turn_deg_s)
        self.port = (0.0, 0.0, radius + port_height)
        a = math.radians(around_deg)
        self.pos = ((radius + height) * math.sin(a), 0.0, (radius + height) * math.cos(a))
        up = _unit(self.pos)
        level = (-math.cos(a), 0.0, math.sin(a))
        n = math.radians(nose_down_deg)
        self.fwd = _unit(tuple(level[i] * math.cos(n) - up[i] * math.sin(n) for i in range(3)))
        right = _unit(_cross(self.fwd, up))
        top, r = _cross(right, self.fwd), math.radians(roll_deg)
        self.top = tuple(top[i] * math.cos(r) + right[i] * math.sin(r) for i in range(3))
        # A human turns only while the beacon ticks: it falls silent within 6.5 degrees and starts again at 9.5.
        # The readings are a second old and a little wrong.
        self.human, self.turning, self.old, self.chance = human, True, None, random.Random(7)
        self.guide, self.time, self.said, self.stages, self.lowest = PlanetGuide(), 0.0, [], [], math.inf

    @property
    def height(self): return _size(self.pos) - self.radius

    @property
    def distance(self): return _size(_sub(self.port, self.pos))

    def seen(self, v):
        """A direction in space as right, forward, up of the ship."""
        return (_dot(v, _cross(self.fwd, self.top)), _dot(v, self.fwd), _dot(v, self.top))

    def step(self, dt=0.25):
        down = self.seen(_unit(tuple(-x for x in self.pos)))
        facts = PlanetFacts(self.radius, self.height, self.distance, 'Aitkins Hub', self.on_ground)
        ahead = self.seen(_unit(_sub(self.port, self.pos)))
        if self.human:
            down, ahead = (_unit(tuple(x + self.chance.gauss(0.0, 0.012) for x in v)) for v in (down, ahead))
            facts = replace(facts, distance_m=float(f'{facts.distance_m:.3g}'))
            if self.old is None or self.time - self.old[0] >= 1.0:
                self.old = (self.time, facts.height_m)
            facts = replace(facts, height_m=self.old[1])
        step = self.guide.update(facts, down, ahead, now=self.time)
        if step is None:
            raise AssertionError('the guide gave up')
        if step.text:
            self.said.append(step.text)
        if not self.stages or self.stages[-1] != step.stage:
            self.stages.append(step.stage)
        right = _cross(self.fwd, self.top)
        want = tuple(right[i] * step.vector[0] + self.fwd[i] * step.vector[1] + self.top[i] * step.vector[2] for i in range(3))
        angle = math.acos(max(-1.0, min(1.0, _dot(want, self.fwd))))
        off = math.degrees(angle)
        self.turning = off > (5.0 if self.turning else 9.5)
        if angle > 1e-6 and (self.turning or not self.human):
            share = min(1.0, self.turn * dt / angle)
            axis = tuple(want[i] - self.fwd[i] * _dot(want, self.fwd) for i in range(3))
            axis = _unit(axis) if _size(axis) > 1e-6 else self.top
            new = _unit(tuple(self.fwd[i] * math.cos(angle * share) + axis[i] * math.sin(angle * share) for i in range(3)))
            self.top = _unit(tuple(self.top[i] - new[i] * _dot(self.top, new) for i in range(3)))
            self.fwd = new
        speed = max(2_500.0, self.height / 12.0)  # supercruise gets slower near a planet, as in the recorded flight
        self.pos = tuple(self.pos[i] + self.fwd[i] * speed * dt for i in range(3))
        self.time += dt
        if self.guide.stage != 'descend':
            self.lowest = min(self.lowest, self.height)

    def fly(self, until, limit_s=1500.0):
        while not until(self):
            if self.time > limit_s:
                raise AssertionError(f'not there after {limit_s} s: height {self.height / 1e3:.0f} km, '
                                     f'port {self.distance / 1e3:.0f} km, stages {self.stages[-6:]}')
            self.step()
        return self

    @property
    def nose_down_deg(self): return -math.degrees(math.asin(_dot(self.fwd, _unit(self.pos))))


class PlanetGuideTests(unittest.TestCase):
    def _arrivals(self, human):
        """Fly every made-up approach down to the glide height."""
        for radius in (150_000.0, 250_000.0, 1_200_000.0, DROMI, 6_000_000.0):
            for around in (0, 1, 10, 35, 60, 90, 130, 170, 179, 180):
                for height in (h for h in (0.1, 0.3, 0.6, 1.5) if h * radius > 40_000.0):
                    for nose, roll in ((20, 0), (-40, 170)):
                        f = Flight(radius, radius * height, around, nose_down_deg=nose, roll_deg=roll, human=human)
                        yield (radius, around, height, nose), f.fly(lambda f: f.height <= 25_000.0), radius * height

    def _good(self, f, start, steepest):
        return (f.stages[-1] == 'descend' and 20.0 <= f.nose_down_deg <= steepest and f.distance < 85_000.0
                and f.lowest > min(43_000.0, 0.9 * start) and len(f.stages) <= 5)

    def test_every_approach_arrives_at_a_good_angle_near_the_port(self):
        self._nearly_all_arrive(human=False)

    def test_a_pilot_who_turns_only_to_the_ticks_arrives_well_too(self):
        self._nearly_all_arrive(human=True)

    def _nearly_all_arrive(self, human):
        # A few starts right above a tiny moon leave no room for a good angle.
        results = [(case, self._good(f, start, 60.0), f) for case, f, start in self._arrivals(human)]
        poor = [(case, round(f.nose_down_deg), f.stages) for case, good, f in results if not good]
        self.assertLessEqual(len(poor), len(results) * 0.02, poor)

    def test_the_arrival_at_dromi_is_told_apart_as_it_really_was(self):
        """Heights and distances to Aitkins Hub from the flight on 2026-12-23."""
        for height_km, port_km, in_view in ((1731, 2780, True), (892, 1660, True), (546, 731, True), (1683, 2540, True),
                                            (1679, 4770, False), (1475, 3500, False), (1475, 3150, True), (1475, 7250, False)):
            with self.subTest(height_km=height_km, port_km=port_km):
                self.assertEqual(port_km * 1e3 < horizon_distance_m(DROMI, height_km * 1e3), in_view)
        self.assertAlmostEqual(arrival_angle_deg(DROMI, 1_731_000.0, 2_780_000.0), 19.5, delta=0.5)

    def test_station_in_space(self):
        # Behind the planet: around it, then straight there. The compass is right once it is in view.
        with use_language('en'):
            f = Flight(DROMI, DROMI, 175, port_height=2.0 * DROMI).fly(lambda f: f.distance < 100_000.0)
        self.assertEqual(f.stages, ['around', 'direct'])
        self.assertGreater(f.lowest, 400_000.0)
        self.assertEqual(len(f.said), 2)
        self.assertEqual(f.said[0], 'Aitkins Hub is on the far side of the planet, beacon guiding you around')
        self.assertRegex(f.said[1], r'^Path clear, beacon on Aitkins Hub, \d+(\.\d+)? megameters$')
        # In front of the planet or beside it: nothing to say and nothing to bend
        for around in (0, 40):
            f = Flight(DROMI, 3.0 * DROMI, around, port_height=DROMI).fly(lambda f: f.distance < 100_000.0)
            self.assertEqual((f.stages, f.said), (['direct'], []))

    def test_words_for_a_port_on_each_side(self):
        with use_language('en'):
            near = Flight(DROMI, 1_731_000.0, 34).fly(lambda f: f.height < 25_000.0)
            far = Flight(DROMI, 1_475_000.0, 150).fly(lambda f: f.height < 25_000.0)
        self.assertEqual(near.said, ['Aitkins Hub is on this side of the planet', 'Descend now, beacon on Aitkins Hub'])
        self.assertEqual(far.said[0], 'Aitkins Hub is on the far side of the planet, beacon guiding you around')
        self.assertRegex(far.said[1], r'^Aitkins Hub in view, 3\.\d megameters$')
        self.assertEqual(far.said[2:], ['Descend now, beacon on Aitkins Hub'])

    def test_target_in_a_low_orbit_is_not_a_port(self):
        # Something in orbit can carry the planet's own number, so the game's word alone does not make it a port.
        for up in (0.05, 0.1, 0.2, 0.5):
            for around in (30, 170):
                with self.subTest(up=up, around=around):
                    f = Flight(DROMI, DROMI, around, port_height=up * DROMI, on_ground=True)
                    f.fly(lambda f: f.distance < 60_000.0)
                    self.assertEqual(f.stages[-1], 'direct')
                    self.assertLessEqual(len(f.said), 4, f.said)

    def test_a_short_gap_changes_nothing_and_a_panel_does_not_repeat_the_words(self):
        with use_language('en'):
            f = Flight(DROMI, 1_731_000.0, 150)
            for _ in range(40):
                f.step()
            down, port = f.seen(_unit(tuple(-x for x in f.pos))), f.seen(_unit(_sub(f.port, f.pos)))
            before = f.guide.update(PlanetFacts(DROMI, f.height, f.distance, 'Aitkins Hub'), down, port, now=f.time)
            self.assertEqual(f.guide.update(None, down, port, now=f.time + 2.0), before)
            self.assertIsNone(f.guide.update(None, down, port, now=f.time + 20.0))
            f.time += 21.0
            f.fly(lambda f: f.height <= 25_000.0)
        self.assertEqual(sum('far side' in s for s in f.said), 1, f.said)
        self.assertFalse(any('this side' in s for s in f.said), f.said)

    def test_words_nobody_heard_come_again(self):
        guide, ahead = PlanetGuide(), (0.0, 1.0, 0.0)
        facts = PlanetFacts(DROMI, 1_000_000.0, 6_000_000.0, 'Port')
        said = []
        with use_language('en'):
            for second in range(12):
                step = guide.update(facts, ahead, (0.2, 1.0, 0.0), now=float(second))
                if step.text and second < 6:
                    guide.forget_said()  # the beacon is still off
                elif step.text:
                    said.append(step.text)
        self.assertEqual(said, ['Port is on the far side of the planet, beacon guiding you around'])

    def test_no_silly_distance_to_something_far_away(self):
        guide = PlanetGuide()
        facts = PlanetFacts(DROMI, 1_000_000.0, 4.0e16, 'Sol')
        said = []
        with use_language('en'):
            for second in range(12):
                aim = (0.2, 1.0, 0.0) if second < 6 else (1.0, 0.0, 0.0)
                step = guide.update(facts, (0.0, 1.0, 0.0), aim, now=float(second))
                said += [step.text] if step.text else []
        self.assertEqual(said, ['The planet is in the way, beacon guiding you around it', 'Path clear, beacon on Sol'])

    def _past_the_planet(self, apart_deg, height_ratio, nose_deg, *, turn=6.0, star=False):
        """Fly past Sharur A 3 or the star Orna to a station 633 light seconds away. Angles count from the centre."""
        size, name, now, late, guide, said, stages = 118_456_600.0 if star else 70_656_322.0, 'Orna' if star else 'Sharur A 3', 0.0, 3.0, PlanetGuide(), [], []
        a, n = math.radians(apart_deg), math.radians(nose_deg)
        station, fwd, pos = (633 * 2.998e8 * math.sin(a), -633 * 2.998e8 * math.cos(a)), (math.sin(n), -math.cos(n)), (0.0, size * (1 + height_ratio))
        closest = math.inf
        while now < 300.0:
            centre = math.hypot(*pos)
            closest = min(closest, centre / size)
            to = (station[0] - pos[0], station[1] - pos[1])
            seen = [(v[0] * fwd[1] - v[1] * fwd[0], v[0] * fwd[0] + v[1] * fwd[1]) for v in ((-pos[0], -pos[1]), to)]
            down, ahead = (_unit((x, y, 0.0)) for x, y in seen)
            step = guide.update(PlanetFacts(size, centre - size, math.hypot(*to), 'Battuta Station', False, planet=name, star=star), down, ahead, now=now)
            said += [step.text] if step.text else []
            stages += [step.stage] if not stages or stages[-1] != step.stage else []
            if step.stage == 'direct' and ahead[1] > 0.99:
                break
            want = math.atan2(step.vector[0], step.vector[1])  # to the right
            if now >= late:  # nobody turns at once
                turned = max(-math.radians(turn) * 0.25, min(math.radians(turn) * 0.25, want))
                fwd = (fwd[0] * math.cos(turned) + fwd[1] * math.sin(turned), fwd[1] * math.cos(turned) - fwd[0] * math.sin(turned))
            speed = min(68e6 if star else 12e6, max(30_000.0, (centre - size) / (6.0 if star else 4.5)))  # as fast as the recorded flight near the planet
            pos = (pos[0] + fwd[0] * speed * 0.25, pos[1] + fwd[1] * speed * 0.25)
            now += 0.25
        return closest, stages, said

    def test_leaving_a_planet_that_hides_a_far_station(self):
        """The game stopped the owner's ship at 1.10 radii three times on 2026-12-24, because the beacon led back to the planet."""
        with use_language('en'):
            closest, stages, said = self._past_the_planet(48, 0.101, 176)
        self.assertGreater(closest, 1.1)
        self.assertEqual(stages, ['away', 'direct'])
        self.assertEqual(said, ['Sharur A 3 is in the way, beacon guiding you away first', 'Path clear, beacon on Battuta Station'])

    def test_coming_in_towards_a_planet_that_hides_a_far_station(self):
        with use_language('en'):
            closest, stages, said = self._past_the_planet(18, 1.59, 17)
        self.assertGreater(closest, 1.2)
        self.assertEqual(stages, ['around', 'direct'])
        self.assertEqual(said[0], 'Sharur A 3 is in the way, beacon guiding you around it')
        for apart in (2, 10, 30, 60):
            for height in (1.6, 4.0, 15.0):
                with self.subTest(apart=apart, height=height):
                    self.assertGreater(self._past_the_planet(apart, height, min(apart, 17))[0], 1.1)

    def test_leaving_a_star_that_hides_a_far_station(self):
        """Orna on 2026-12-25. The game stops the ship at 1.43 radii, and the older detour turned it back to the star."""
        with use_language('en'):
            closest, stages, said = self._past_the_planet(15, 0.43, 171, star=True, turn=12.0)
            self.assertGreaterEqual(closest, 1.429)
            self.assertEqual(stages, ['away', 'around', 'direct'])
            self.assertEqual(said, ['Orna is in the way, beacon guiding you away first', 'Orna is in the way, beacon guiding you around it',
                                    'Path clear, beacon on Battuta Station'])
            for height in (3.45, 6.0, 15.0):  # in a straight line towards it, as after leaving Fuzong Base
                with self.subTest(height=height):
                    closest, stages, said = self._past_the_planet(6, height, 6, star=True, turn=12.0)
                    self.assertGreater(closest, 1.6)
                    self.assertEqual(stages, ['around', 'direct'])

    def test_a_planet_that_is_not_in_the_way_changes_nothing(self):
        for apart, height in ((120, 0.101), (60, 3.0), (30, 15.0)):
            with self.subTest(apart=apart, height=height):
                self.assertEqual(self._past_the_planet(apart, height, apart)[1:], (['direct'], []))

    def test_a_port_on_a_planet_far_away_is_only_led_to_when_it_is_hidden(self):
        """Before the game gives a height, the way down is left to the approach. The side is said there too."""
        guide = PlanetGuide()
        for second in range(12):
            step = guide.update(PlanetFacts(DROMI, 9.0 * DROMI, 9.0 * DROMI, 'Port', only_passing=True), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), now=float(second))
            self.assertEqual((step.stage, step.text), ('direct', None))
        self.assertEqual(guide.update(PlanetFacts(DROMI, 9.0 * DROMI, 11.0 * DROMI, 'Port', only_passing=True),
                                      (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), now=20.0).stage, 'around')

    def _to_a_station(self, size, station, start, apart_deg, nose_deg, *, turn=8.0):
        """Fly to a station near a planet. Heights are in radii from the centre, and the nose counts from straight down."""
        a, n, now, guide, said, stages, led = math.radians(apart_deg), math.radians(nose_deg), 0.0, PlanetGuide(), [], [], False
        pos, goal, closest = (start * size * math.sin(a), start * size * math.cos(a)), (0.0, station * size), math.inf
        fwd = (-math.sin(a) * math.cos(n) + math.cos(a) * math.sin(n), -math.sin(a) * math.sin(n) - math.cos(a) * math.cos(n))
        while now < 400.0:
            centre, to = math.hypot(*pos), _sub(goal, pos)
            closest = min(closest, centre / size)
            if math.hypot(*to) < max(1e6, 0.05 * size):
                return closest, stages, said
            down, ahead = (_unit((v[0] * fwd[1] - v[1] * fwd[0], v[0] * fwd[0] + v[1] * fwd[1], 0.0)) for v in ((-pos[0], -pos[1]), to))
            far = float(f'{math.hypot(*to):.2g}')  # the display says 0.16Ls
            led = led or body_in_the_way((Body(19, 'Otegine AB 2', size, centre, down),), ahead, far) is not None
            want = ahead
            if led:
                step = guide.update(PlanetFacts(size, centre - size, far, 'Aldrich Station', False, planet='Otegine AB 2', only_passing=True, body=19),
                                    down, ahead, now=now)
                want, said = step.vector, said + ([step.text] if step.text else [])
                stages += [step.stage] if not stages or stages[-1] != step.stage else []
            turned = math.atan2(want[0], want[1])
            if now >= 3.0:  # nobody turns at once
                turned = max(-math.radians(turn) * 0.25, min(math.radians(turn) * 0.25, turned))
                fwd = (fwd[0] * math.cos(turned) + fwd[1] * math.sin(turned), fwd[1] * math.cos(turned) - fwd[0] * math.sin(turned))
            speed = min(12e6, max(30_000.0, min(centre - size, math.hypot(*to)) / 9.0))  # as in the recorded flight
            pos, now = (pos[0] + fwd[0] * speed * 0.25, pos[1] + fwd[1] * speed * 0.25), now + 0.25
        raise AssertionError(f'not there: {stages[-6:]}')

    def test_leaving_a_planet_that_hides_a_station_near_it(self):
        """Otegine AB 2 on 2026-12-26: two stops at 1.10 radii, because a station this near was left to the older detour."""
        with use_language('en'):
            closest, stages, said = self._to_a_station(15_223_745.0, 2.61, 1.1008, 116, 180)
        self.assertGreater(closest, 1.1)
        self.assertEqual(stages, ['away', 'around', 'direct'])
        self.assertEqual(said[:2], ['Otegine AB 2 is in the way, beacon guiding you away first',
                                    'Aldrich Station is on the far side of the planet, beacon guiding you around'])
        self.assertRegex(said[2], r'^Path clear, beacon on Aldrich Station, \d+(\.\d+)? megameters$')
        self.assertEqual(len(said), 3)

    def test_stations_near_planets_of_every_size_are_reached_without_a_stop(self):
        for size in (1.5e6, 15.2e6, 70e6):
            for station in (1.4, 1.8, 2.6, 3.8):
                for start in (1.101, 1.6, 2.5, 6.0, 18.0):
                    for apart in (5, 60, 116, 179):
                        for nose in ((90, 180) if start < 1.5 else (0, 90, 180)):
                            with self.subTest(size=size, station=station, start=start, apart=apart, nose=nose):
                                closest, stages, _said = self._to_a_station(size, station, start, apart, nose)
                                self.assertGreater(closest, 1.1)
                                self.assertLessEqual(len(stages), 7)

    def test_the_first_body_on_the_way_counts(self):
        ahead, side = (0.0, 1.0, 0.0), _unit((1.0, 1.0, 0.0))
        planet, moon = Body(19, 'Planet', 15e6, 200e6, ahead), Body(22, 'Moon', 1.5e6, 20e6, _unit((0.05, 1.0, 0.0)))
        self.assertEqual(body_in_the_way((planet, moon), ahead, 240e6), moon)
        self.assertEqual(body_in_the_way((planet, replace(moon, direction=side)), ahead, 240e6), planet)
        self.assertIsNone(body_in_the_way((planet,), side, 240e6))
        self.assertIsNone(body_in_the_way((planet,), ahead, 170e6))  # the station is before the planet
        self.assertIsNone(body_in_the_way((replace(planet, distance_m=400e6),), ahead, 5e9))  # still a small dot
        self.assertIsNone(body_in_the_way((replace(planet, direction=(0.0, -1.0, 0.0)),), ahead, 5e9))

    def test_the_body_that_is_led_around_counts_a_little_longer(self):
        beside = Body(19, 'Planet', 10e6, 100e6, _unit((0.125, 1.0, 0.0)))  # a straight way passes at 1.24 radii
        self.assertIsNone(body_in_the_way((beside,), (0.0, 1.0, 0.0), 240e6))
        self.assertEqual(body_in_the_way((beside,), (0.0, 1.0, 0.0), 240e6, 19), beside)

    def test_a_star_is_never_called_a_planet(self):
        guide, said = PlanetGuide(), []
        with use_language('en'):
            for second in range(5):
                step = guide.update(PlanetFacts(1e8, 4e8, 6.5e8, 'Port', False, planet='Orna', star=True, body=1),
                                    (0.0, 1.0, 0.0), (0.02, 1.0, 0.0), now=float(second))
                said += [step.text] if step.text else []
        self.assertEqual(said, ['Orna is in the way, beacon guiding you around it'])

    def test_a_second_planet_in_the_way_is_said_by_its_name(self):
        guide, said = PlanetGuide(), []
        with use_language('en'):
            for second in range(12):
                number, name = (22, 'Moon') if second < 5 else (19, 'Planet')
                step = guide.update(PlanetFacts(10e6, 40e6, 5e9, 'Port', False, planet=name, only_passing=True, body=number),
                                    (0.0, 1.0, 0.0), (0.02, 1.0, 0.0), now=float(second))
                said += [step.text] if step.text else []
        self.assertEqual(said, ['Moon is in the way, beacon guiding you around it', 'Planet is in the way, beacon guiding you around it'])

    def test_gives_up_when_the_numbers_do_not_fit(self):
        guide, ahead = PlanetGuide(), (0.0, 1.0, 0.0)
        good = PlanetFacts(DROMI, 1_000_000.0, 1_000_000.0, 'Port', True)
        self.assertIsNotNone(guide.update(good, ahead, ahead, now=0.0))
        deep = PlanetFacts(DROMI, 1_000_000.0, 3_950_000.0, 'Port', True)  # would lie at the planet's centre
        cases = ((None, ahead), (good, None), (PlanetFacts(DROMI, 0.0, 1.0, 'Port'), ahead), (deep, ahead))
        for i, (facts, down) in enumerate(cases, start=1):
            self.assertIsNone(guide.update(facts, down, ahead, now=10.0 * i))
        guide.update(None, None, None, now=200.0)
        self.assertIsNone(guide.stage)


if __name__ == '__main__':
    unittest.main()
