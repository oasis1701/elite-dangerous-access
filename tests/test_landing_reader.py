"""Reading the ship over the ground and what the game measures below it, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import math
import unittest
from unittest import mock

from native.landing_reader import BUILD, KNOWN_LANDING_PLACES_BY_BUILD, LandingReader
from native.ship_state import ShipStateHub
from test_settlement import SolidMemory
from test_srv_reader import OTHER_SRV, PLACE, POSITION, SHIP, SRV, SrvMemory

RECIPE = KNOWN_LANDING_PLACES_BY_BUILD[BUILD]
PLACES, MODULES = 0x500000, 0x510000
CORNERS = ((-10.0, 8.0), (11.0, 8.0), (-10.0, -12.0), (11.0, -12.0))  # right and ahead of the ship: front left, front right, back left, back right


class ShipMemory(SolidMemory, SrvMemory):
    """The ship looks along z of its place, with x to its right and y up."""

    def __init__(self, ships=(SHIP,), away=0.0):
        super().__init__(vehicles=(), terrains=ships)
        self.build_id = BUILD
        self.components(RECIPE['axes'], PLACES, ships)
        self.components(RECIPE['module'], MODULES, ships)
        for i, ship in enumerate(ships):
            at, terrain = PLACES + 0x80 + i * RECIPE['axes'][1], self.terrain(ship)
            self.put(terrain + RECIPE['level'][0], '<3f', 1.0, 0.0, 0.0)
            self.put(terrain + RECIPE['level'][1], '<3f', 0.0, 0.0, 1.0)
            for key, value in (('right', (1.0, 0.0, 0.0)), ('roof', (0.0, 0.8, -0.6)), ('nose', (0.0, 0.6, 0.8)), ('ship', (POSITION[0], POSITION[1], POSITION[2] + away))):
                self.put(at + RECIPE[key], '<3f', *value)

    def terrain(self, owner=None):
        return super().terrain(self.terrains[0] if owner is None else owner)

    def measure(self, *, rise=0.0, lowest=5.0, suitable=1, middle=POSITION):
        """What the game found below the first ship, on ground that rises by ``rise`` for each meter ahead."""
        at = MODULES + 0x80
        for corner, far, (right, ahead) in zip(RECIPE['corners'], RECIPE['drops'], CORNERS):
            self.put(at + corner, '<3f', middle[0] + right, middle[1] - 4.5, middle[2] + ahead)
            self.put(at + far, '<f', lowest + rise * (8.0 - ahead))
        size = math.hypot(rise, 1.0)
        self.put(at + RECIPE['normal'], '<3f', 0.0, 1.0 / size, -rise / size)
        self.put(at + RECIPE['suitable'], '<B', suitable)
        return self


class LandingReaderTests(unittest.TestCase):
    def read(self, memory, own=SHIP, build=BUILD):
        return LandingReader().read(memory, build, own)

    def test_the_ship_and_its_level_directions(self):
        found = self.read(ShipMemory())
        self.assertEqual((found.pose.entity, found.pose.position, found.pose.place), (SHIP, POSITION, PLACE))
        self.assertAlmostEqual(found.pose.nose[1], 0.6)
        self.assertEqual((found.right, found.pose.up, found.ahead), ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
        self.assertEqual(found.pose.turn.point(found.pose.position), PLACE)
        self.assertIsNone(found.square)
        self.assertIsNone(found.footing)

    def test_the_square_and_the_slope_below(self):
        found = self.read(ShipMemory().measure(rise=0.1, lowest=3.0))
        self.assertEqual(found.square, type(found.square)(right_m=0.5, ahead_m=-2.0, width_m=21.0, length_m=20.0))
        self.assertAlmostEqual(found.footing.slope_deg, 5.71, places=2)
        self.assertAlmostEqual(found.footing.lowest_m, 3.0)
        self.assertTrue(found.footing.suitable)
        self.assertFalse(self.read(ShipMemory().measure(suitable=0)).footing.suitable)

    def test_old_measurements_far_from_the_ship_do_not_count(self):
        """After a take-off the last numbers stay in memory."""
        found = self.read(ShipMemory().measure(rise=0.1, middle=(POSITION[0], POSITION[1] - 200.0, POSITION[2])))
        self.assertIsNotNone(found.pose)
        self.assertEqual((found.square, found.footing), (None, None))

    def test_a_square_without_ground_below_has_no_slope(self):
        memory = ShipMemory().measure()
        memory.put(MODULES + 0x80 + RECIPE['normal'], '<3f', 0.0, 0.0, 0.0)
        found = self.read(memory)
        self.assertIsNotNone(found.square)
        self.assertIsNone(found.footing)

    def test_the_place_stops_following_a_ship_that_is_high_up(self):
        self.assertIsNotNone(self.read(ShipMemory(away=20.0)))
        self.assertIsNone(self.read(ShipMemory(away=40.0)))

    def test_the_own_ship_among_others(self):
        ships = (OTHER_SRV, SHIP)
        self.assertEqual(self.read(ShipMemory(ships)).pose.entity, SHIP)
        self.assertIsNone(self.read(ShipMemory(ships), own=0))
        self.assertEqual(self.read(ShipMemory(), own=0).pose.entity, SHIP)
        self.assertIsNone(self.read(ShipMemory(), own=SRV))

    def test_broken_numbers_and_other_builds_give_none(self):
        for at in (PLACES + 0x80 + RECIPE['nose'], PLACES + 0x80 + RECIPE['ship']):
            memory = ShipMemory()
            memory.put(at, '<3f', 0.0, float('nan'), 0.0)
            self.assertIsNone(self.read(memory))
        memory = ShipMemory()
        self.assertIsNone(self.read(memory, build='ed5a8f8c'))
        self.assertEqual(memory.calls, 0)

    def test_the_rocks_around_the_ship(self):
        memory, reader = ShipMemory(), LandingReader()
        memory.solids(SHIP)
        rock = 0x940000
        for low, high in (((1.0, 2.0, 3.0), (7.0, 10.0, 7.0)), ((1.0, 2.0, 3.0), (7.0, 10.0, 7.0)), ((20.0, 0.0, 0.0), (22.0, 2.0, 2.0))):
            memory.body(rock, low, high)  # the game lists some of them twice
        memory.body(SHIP, (0.0, 0.0, 0.0), (20.0, 5.0, 15.0))
        memory.body(0x950000, (-900.0, -50.0, -900.0), (900.0, 50.0, 900.0))  # a piece of the ground
        memory.body(0x950000, (0.0, -5.0, 0.0), (30.0, 5.0, 30.0))  # and a small one
        memory.body(-8, (0.0, 0.0, 0.0), (40.0, 40.0, 40.0))  # belongs to nothing
        found = reader.read(memory, BUILD, SHIP).rocks
        self.assertEqual(sorted((r.middle, r.radius) for r in found), [((4.0, 6.0, 5.0), 4.0), ((21.0, 1.0, 1.0), 1.0)])
        self.assertIsNone(reader.read(memory, BUILD, SHIP).rocks)  # not with every reading

    def test_the_buildings_come_from_the_version_that_runs(self):
        asked = []
        with (mock.patch.dict(KNOWN_LANDING_PLACES_BY_BUILD, {'a later one': RECIPE}),
              mock.patch('native.landing_reader.read_part_entities', side_effect=lambda _session, build: asked.append(build))):
            memory = ShipMemory()
            memory.solids(SHIP)
            self.assertIsNotNone(self.read(memory, build='a later one'))
        self.assertEqual(asked, ['a later one'])

    def test_the_hub_reads_the_ship_with_its_grids(self):
        memory, hub = ShipMemory(), ShipStateHub()
        memory.grids([(200 * i, 0) for i in range(4)])
        game = {'build_id': BUILD}
        found, grids = hub.read_ground('ship', memory, game)
        self.assertEqual((found.pose.entity, len(grids)), (SHIP, 3))
        self.assertEqual(len(hub.read_ground('ship', memory, game)[1]), 1)
        hub.read_ground_again('ship')
        self.assertEqual(len(hub.read_ground('ship', memory, game)[1]), 3)
        self.assertEqual(hub.read_ground('srv', memory, game), (None, ()))


if __name__ == '__main__':
    unittest.main()
