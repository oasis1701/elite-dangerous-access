"""Warnings of walls and rocks on the way of the SRV, on made-up ground."""
import math
import unittest

from elite_access.ground_map import GroundView
from elite_access.i18n import use_language
from elite_access.srv.barrier import BarrierWatch, barrier_ahead, barrier_line, free_side
from elite_access.srv.raised import Raised
from test_srv_ramp import LOWER, PLATFORM, UPPER
from test_srv_terrain import Field
from test_srv_shot import FLAT, SAME, solid, walls

HALL = solid((0.0, 5.0, 100.0), (20.0, 5.0, 10.0))._replace(kind='wall')
ROCK = solid((0.0, 1.5, 60.0), (2.0, 1.5, 2.0), owner=9)._replace(kind='rock')


def view(z=0.0, x=0.0, speed=10.0, way=(0.0, 1.0)):
    return GroundView(FLAT, x, z, *way, speed, SAME)


class BarrierTests(unittest.TestCase):
    def setUp(self):
        cleanup = use_language('en')
        cleanup.__enter__()
        self.addCleanup(cleanup.__exit__, None, None, None)

    def drive(self, *solids, speed=10.0, to=88.0, on_route=False, x=0.0):
        """Straight on towards z, and what is said at which place."""
        ones, watch, said, z = walls(*solids), BarrierWatch(), [], 0.0
        ground = Raised(FLAT, ones)
        while z < to:
            v = view(z, x, speed)
            found = barrier_ahead(v, ground, ones)
            if watch.due(found, speed, on_route, z / speed):
                said.append((round(z), barrier_line(found, free_side(v, ground, ones, 0.1) if found.distance_m <= 50 else None)))
            z += speed * 0.15
        return said

    def test_a_wall_in_the_steps_of_the_owner(self):
        lines = [line for _z, line in self.drive(solid((0.0, 5.0, 170.0), (60.0, 5.0, 10.0))._replace(kind='wall'), to=155.0)]
        self.assertEqual([line.split(', clear')[0] for line in lines], ['Wall, 150 meters', 'Wall, 100 meters', 'Wall, 50 meters', 'Wall, 20 meters'])
        self.assertFalse(any('clear' in line for line in lines[:2]))  # far away nobody has to turn yet

    def test_the_clear_side(self):
        lines = [line for _z, line in self.drive(HALL)]
        self.assertRegex(lines[-1], r'^Wall, 20 meters, clear to the (left|right)$')
        sides = set()
        for x in (40.0, -40.0):  # a second building closes one side
            ones = walls(HALL, solid((x, 5.0, 60.0), (30.0, 5.0, 60.0), owner=3)._replace(kind='wall'))
            sides.add(free_side(view(60.0), Raised(FLAT, ones), ones, 0.1))
        self.assertEqual(sides, {'left', 'right'})

    def test_a_side_with_an_edge_or_unknown_ground_is_not_clear(self):
        for left in (-40.0, None):
            field = Field(lambda x, z, left=left: left if x > 10 else 0.0, reach=400.0)
            ones = walls(HALL)
            for way in (1.0, -1.0):
                field = Field(lambda x, z, left=left, way=way: left if x * way > 10 else 0.0, reach=400.0)
                v = GroundView(field, 0.0, 60.0, 0.0, 1.0, 10.0, SAME)
                self.assertEqual(free_side(v, Raised(field, ones), ones, 0.1), 'left' if way > 0 else 'right')

    def test_a_small_rock_only_when_the_srv_is_soon_there(self):
        said = self.drive(ROCK, to=55.0)
        self.assertEqual(len(said), 1)
        self.assertRegex(said[0][1], r'^Rock, 40 meters, clear')
        self.assertEqual(self.drive(ROCK, to=55.0, x=8.0), [])  # beside it

    def test_on_a_route_far_walls_are_not_said(self):
        self.assertEqual([line[:15] for _z, line in self.drive(HALL, on_route=True)], ['Wall, 40 meters'])

    def test_what_the_srv_rolls_over_and_what_hangs_above(self):
        self.assertEqual(self.drive(solid((0.0, 0.2, 60.0), (3.0, 0.4, 3.0))._replace(kind='rock')), [])
        self.assertEqual(self.drive(solid((0.0, 12.0, 60.0), (30.0, 3.0, 3.0))._replace(kind='wall')), [])

    def test_the_target_itself_is_not_in_the_way(self):
        ones = walls(HALL)
        self.assertIsNone(barrier_ahead(view(), Raised(FLAT, ones), ones, ones.of((0.0, 5.0, 100.0), HALL.owner)))

    def test_a_ramp_is_a_wall_only_from_the_side(self):
        ones = walls(PLATFORM, UPPER, LOWER)
        ground = Raised(FLAT, ones)
        up = barrier_ahead(GroundView(FLAT, -60.0, 0.0, 1.0, 0.0, 10.0, SAME), ground, ones)
        self.assertTrue(up is None or up.distance_m > 120.0, up)
        aside = barrier_ahead(GroundView(FLAT, 15.0, 60.0, 0.0, -1.0, 10.0, SAME), ground, ones)
        self.assertLess(aside.distance_m, 50.0)
        self.assertLess(barrier_ahead(GroundView(FLAT, 60.0, 90.0, 0.0, -1.0, 10.0, SAME), ground, ones).distance_m, 41.0)

    def test_nothing_while_standing_and_behind_in_reverse(self):
        ones = walls(HALL)
        self.assertIsNone(barrier_ahead(view(speed=0.0), Raised(FLAT, ones), ones))
        self.assertIsNone(barrier_ahead(view(speed=-5.0), Raised(FLAT, ones), ones))
        self.assertIsNotNone(barrier_ahead(view(180.0, speed=-5.0), Raised(FLAT, ones), ones))


if __name__ == '__main__':
    unittest.main()
