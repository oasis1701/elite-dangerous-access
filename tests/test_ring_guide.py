"""Flies made-up ships past planets with rings by following the beacon, and checks the owner's real flights again."""
from __future__ import annotations

import math
import random
import unittest

from elite_access.enhanced_beacon.planet_guide import Body, PlanetFacts, PlanetGuide, body_in_the_way
from elite_access.enhanced_beacon.ring_guide import Ring, RingGuide
from elite_access.i18n import use_language

# radius, inner and outer edge of the ring in meters, from the game
DROMI_1 = (693_870.7, 1_937_400.0, 4_290_200.0)
MATET_1 = (4_363_548.5, 6_183_000.0, 8_241_000.0)
OTEGINE = (15_223_745.0, 19_936_997.0, 47_103_993.0)
DROMI_2 = (53_706_372.0, 82_875_000.0, 165_750_000.0)
DROP_M = 8_000.0  # so far from the middle of a ring the game throws a ship out


def _dot(a, b): return sum(x * y for x, y in zip(a, b))
def _unit(a): return tuple(x / math.sqrt(_dot(a, a)) for x in a)
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class Ship:
    """A ship in the ring's own axes. The second number of a place is the height above the ring."""

    def __init__(self, planet, pos, goal, nose=None, *, body_is_goal=False, port=False):
        (self.radius, self.inner, self.outer), self.pos, self.goal = planet, tuple(pos), tuple(goal)
        self.fwd = _unit(nose or tuple(b - a for a, b in zip(self.pos, self.goal)))
        self.top = _unit(_cross(_cross(self.fwd, (0.3, 1.0, 0.2)), self.fwd))
        self.guide, self.time, self.said, self.stages, self.turning = PlanetGuide(), 0.0, [], [], True
        self.body_is_goal, self.port, self.before = body_is_goal, port, (self.fwd, self.top)

    def seen(self, v, axes=None):
        fwd, top = axes or (self.fwd, self.top)
        return (_dot(v, _cross(fwd, top)), _dot(v, fwd), _dot(v, top))

    @property
    def distance(self): return math.dist(self.pos, self.goal)

    def look(self):
        """One reading: where the beacon points. In a turn the compass is a moment older than the scanner."""
        centre, axes = math.dist(self.pos, (0, 0, 0)), self.before
        self.before = (self.fwd, self.top)
        ahead = _unit(self.seen(tuple(b - a for a, b in zip(self.pos, self.goal)), axes))
        rings = (Ring(20, 'Dromi 1 A Ring', self.inner, self.outer, self.seen((0, 1, 0)), self.seen((1, 0, 0))),)
        body = Body(19, 'Dromi 1', self.radius, centre, self.seen(tuple(-x / centre for x in self.pos)), False, rings, self.body_is_goal)
        step = None
        low = self.port and centre < 2.2 * self.radius  # near a planet to land on, the game gives the height
        if low or body_in_the_way((body,), ahead, self.distance, self.guide.body) or (self.guide.body == 19 and body.matters):
            step = self.guide.update(PlanetFacts(
                self.radius, centre - self.radius, self.distance, 'Dimery Prospect', None if self.port else False, planet='Dromi 1', only_passing=not low, body=19,
                rings=rings, is_goal=self.body_is_goal), body.direction, ahead, now=self.time)
        if step is not None and step.text:
            self.said.append(step.text)
        stage = step.stage if step is not None else 'direct'
        if not self.stages or self.stages[-1] != stage:
            self.stages.append(stage)
        return step.vector if step is not None else ahead

    def fly(self, there, limit_s=700.0, dt=0.25):
        while not there(self):
            if self.time > limit_s:
                raise AssertionError(f'not there: {self.stages[-6:]}')
            way = self.look()
            off = math.acos(max(-1.0, min(1.0, way[1])))
            self.turning = math.degrees(off) > (4.0 if self.turning else 5.0)
            if self.time >= 3.0 and self.turning:
                right = _cross(self.fwd, self.top)
                want = tuple(right[i] * way[0] + self.fwd[i] * way[1] + self.top[i] * way[2] for i in range(3))
                side = tuple(want[i] - self.fwd[i] * _dot(want, self.fwd) for i in range(3))
                side = _unit(side) if _dot(side, side) > 1e-12 else self.top
                turn = min(math.radians(12.0) * dt, off)  # the recorded flight turned a little faster
                new = _unit(tuple(self.fwd[i] * math.cos(turn) + side[i] * math.sin(turn) for i in range(3)))
                self.top = _unit(tuple(self.top[i] - new[i] * _dot(self.top, new) for i in range(3)))
                self.fwd = new
            height = math.dist(self.pos, (0, 0, 0)) - self.radius
            speed = max(2_500.0 if self.port and height < 1.2 * self.radius else 30_000.0, min(height / 9.0, self.distance / 9.0, 12e6))
            old, self.pos = self.pos, tuple(p + f * speed * dt for p, f in zip(self.pos, self.fwd))
            self.time += dt
            if math.dist(self.pos, (0, 0, 0)) < (self.radius + 15_000.0 if self.port else 1.099 * self.radius):
                raise AssertionError(f'stopped at the planet after {self.time} s')
            if self.distance > 1.3e6 and abs(old[1]) >= DROP_M and (old[1] * self.pos[1] < 0.0 or abs(self.pos[1]) < DROP_M):
                share = (abs(old[1]) - DROP_M) / max(1e-9, abs(self.pos[1] - old[1]))
                if self.inner < math.hypot(*(old[i] + (self.pos[i] - old[i]) * share for i in (0, 2))) < self.outer:
                    raise AssertionError(f'stopped at the ring after {self.time} s: {self.stages}')
        return self


def _arrived(ship): return ship.distance < max(1e6, 0.02 * math.dist(ship.pos, (0, 0, 0)))
def _past(ship): return ship.stages[-1:] == ['direct'] and math.dist(ship.pos, (0, 0, 0)) > 3.0 * ship.outer


class RingGuideTests(unittest.TestCase):
    def test_a_ring_between_the_ship_and_a_far_station(self):
        """The drop at the ring of Dromi 1 on 2026-12-24: 416 kilometers above it, and the nose 26 degrees down."""
        with use_language('en'):
            ship = Ship(DROMI_1, (4.9e6, 700e3, 0.0), (-9.0e10, -4.3e10, 0.0), nose=(-0.9, -0.44, 0.0)).fly(_past)
        self.assertEqual(ship.said[0], 'Dromi 1 A Ring is in the way, beacon guiding you around it')
        self.assertEqual(ship.said[-1], 'Path clear, beacon on Dimery Prospect')
        self.assertLessEqual(len(ship.said), 3)

    def test_a_good_slant_to_a_site_in_the_ring_stays_silent(self):
        """The resource site at Matet 1 on 2026-12-24, reached at a slant of 4 degrees."""
        site = 7.736e6
        for out, height, distance in ((5.25e6, -309e3, 4.1e6), (5.53e6, -259e3, 3.4e6), (6.03e6, -190e3, 2.6e6), (6.44e6, -140e3, 1.9e6)):
            turn = math.acos((out ** 2 + site ** 2 + height ** 2 - distance ** 2) / (2.0 * out * site))
            ship = Ship(MATET_1, (out, height, 0.0), (site * math.cos(turn), 0.0, site * math.sin(turn)))
            for _ in range(8):
                ship.look()
                ship.time += 0.25
            self.assertEqual((ship.stages, ship.said), (['direct'], []))

    def test_a_ship_inside_a_ring_may_leave_it_in_any_direction(self):
        for goal in ((9e10, -4e9, 0.0), (9e10, 4e10, 0.0), (9e10, 0.0, 4e10), (2e10, -9e10, 0.0)):  # the planet is on the other side
            for height in (-3_500.0, 7_000.0):
                with self.subTest(goal=goal, height=height):
                    ship = Ship(DROMI_1, (3.55e6, height, 0.0), goal)
                    ship.look()
                    self.assertEqual(ship.stages, ['direct'])

    def test_too_flat_towards_a_site_in_the_ring(self):
        with use_language('en'):
            ship = Ship(OTEGINE, (190e6, 300e3, 0.0), (39.7e6, 0.0, 0.0)).fly(_arrived)
        self.assertEqual(ship.said[0], 'Dromi 1 A Ring is in the way, beacon guiding you around it')

    def test_from_all_sides(self):
        """Stations, far destinations and sites in the ring. A start that already dives at the ring with no time to turn is left out."""
        flown, lost = 0, []
        for seed in range(420):
            chance = random.Random(seed)
            planet = chance.choice((DROMI_1, MATET_1, OTEGINE, DROMI_2))
            radius, inner, outer = planet
            def way(flat):
                turn = chance.uniform(0.0, math.tau)
                return _unit((math.cos(turn), chance.gauss(0.0, 0.08 if flat else 1.0), math.sin(turn)))
            kind = chance.choice(('site', 'station', 'far'))
            goal = tuple(x * (chance.uniform(1.5 * radius, 2.0 * outer) if kind == 'station' else 3e10) for x in way(chance.random() < 0.5))
            if kind == 'site':
                turn, out = chance.uniform(0.0, math.tau), chance.uniform(1.05 * inner, 0.97 * outer)
                goal = (out * math.cos(turn), 0.0, out * math.sin(turn))
            far = chance.uniform(1.4 * radius, 8.0 * outer)
            pos = tuple(x * far for x in way(chance.random() < 0.5))
            nose = _unit(tuple(b + 0.6 * chance.gauss(0.0, 1.0) for b in _unit(tuple(g - p for p, g in zip(pos, goal)))))
            speed = max(30_000.0, min((far - radius) / 9.0, 12e6))
            if pos[1] * nose[1] < 0.0 and abs(pos[1]) < 8.0 * speed * abs(nose[1]):
                continue
            flown += 1
            try:
                ship = Ship(planet, pos, goal, nose).fly(_past if kind == 'far' else _arrived)
                self.assertLessEqual(len(ship.said), 9, seed)
            except AssertionError as error:
                lost.append((seed, kind, str(error)[:60]))
        self.assertGreater(flown, 200)
        self.assertLessEqual(len(lost), 2, lost)

    def test_the_planet_itself_as_the_destination(self):
        for pos in ((60e6, 2e6, 0.0), (0.0, 90e6, 0.0), (40e6, -1e6, 40e6), (70e6, 0.0, 0.0)):
            with self.subTest(pos=pos):
                Ship(MATET_1, pos, (0.0, 0.0, 0.0), body_is_goal=True).fly(lambda s: math.dist(s.pos, (0, 0, 0)) < 1.6 * s.radius)

    def test_ports_on_a_planet_with_rings(self):
        flown, lost = 0, []
        for seed in range(160):
            chance = random.Random(seed)
            planet = chance.choice((MATET_1, (2e6, 5.2e6, 9e6), (1.5e6, 2.0e6, 24e6)))
            radius, _inner, outer = planet
            def way(flat):
                return _unit((chance.gauss(0.0, 1.0), chance.gauss(0.0, 0.1 if flat else 1.0), chance.gauss(0.0, 1.0)))
            port, far = tuple(x * radius for x in way(chance.random() < 0.5)), chance.uniform(1.4 * radius, 6.0 * outer)
            pos = tuple(x * far for x in way(chance.random() < 0.5))
            nose = _unit(tuple(b + 0.4 * chance.gauss(0.0, 1.0) for b in _unit(tuple(g - p for p, g in zip(pos, port)))))
            speed = max(30_000.0, min((far - radius) / 9.0, 12e6))
            if abs(pos[1]) < 0.05 * outer or (pos[1] * nose[1] < 0.0 and abs(pos[1]) < 8.0 * speed * abs(nose[1])):
                continue
            flown += 1
            try:
                ship = Ship(planet, pos, port, nose, port=True).fly(lambda s: math.dist(s.pos, (0, 0, 0)) < s.radius + 30_000.0, limit_s=1500.0)
                self.assertLess(ship.distance, max(120_000.0, 0.1 * radius))
            except AssertionError as error:
                lost.append((seed, str(error)[:60]))
        self.assertGreater(flown, 80)
        self.assertLessEqual(len(lost), 1, lost)

    def test_another_site_with_the_same_name_counts_at_once(self):
        guide, axes = RingGuide(), ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        for k in range(20):
            guide._steady((3.9e7, 1e5, 0.0), 5e5, axes, 0.25 * k)
        there = (-3.0e7, -8e6, 0.0)
        self.assertEqual(guide._steady(there, 7e7, axes, 5.0), there)

    def test_the_place_of_the_destination_is_steadied_in_a_turn(self):
        guide, ring = RingGuide(), (Ring(20, 'A Ring', 2e7, 4.7e7, (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),)
        for k in range(20):
            guide._steady((1e7, 0.0, 0.0), 6e7, (ring[0].normal, ring[0].axis), 0.25 * k)
        a = math.radians(3.0)  # turned, and the compass is behind
        jumped = guide._steady((1e7, 3e6, 0.0), 6e7, ((0.0, math.sin(a), math.cos(a)), ring[0].axis), 5.0)
        self.assertLess(abs(jumped[1]), 30_000.0)


if __name__ == '__main__':
    unittest.main()
