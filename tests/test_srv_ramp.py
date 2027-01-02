"""Ramps and platforms: ground for the SRV from the right side, and walls from every other."""
import math
import unittest

from elite_access.srv.guide import _free_lines
from elite_access.srv.raised import Raised
from elite_access.srv.route import RouteFollower, plan_route
from test_srv_shot import FLAT, solid, walls

# The platform is 6 meters high. The ramps come from the left, with the second one mostly in the ground, as in the training.
PLATFORM = solid((60.0, 3.4, 0.0), (30.0, 3.4, 50.0), owner=1)._replace(kind='platform')
UPPER = solid((15.0, -0.7, 0.0), (15.0, 7.5, 16.0), owner=2)._replace(kind='ramp')
LOWER = solid((-15.0, -5.5, 0.0), (15.0, 7.5, 16.0), owner=3)._replace(kind='ramp')


class RampTests(unittest.TestCase):
    def setUp(self):
        self.walls = walls(PLATFORM, UPPER, LOWER)
        self.ground = Raised(FLAT, self.walls)

    def test_heights(self):
        self.assertAlmostEqual(self.ground.height(60.0, 20.0), 6.0)
        self.assertAlmostEqual(self.ground.height(29.9, 0.0), 6.0, delta=0.1)
        self.assertAlmostEqual(self.ground.height(0.1, 0.0), 1.2, delta=0.1)
        self.assertEqual(self.ground.height(-20.0, 0.0), 0.0)  # there the ramp is in the ground
        self.assertEqual(self.ground.height(60.0, 60.0), 0.0)

    def way(self, start, goal):
        route = plan_route(self.ground, start, goal, 0.1, walls=self.walls)
        self.assertTrue(route.complete)
        heights = [self.ground.height(*p) for p in route.points]
        self.assertLess(max(abs(b - a) for a, b in zip(heights, heights[1:])), 1.2)
        return route

    def test_up_the_ramp_and_not_over_its_side_or_the_wall(self):
        for start in ((15.0, 24.0), (60.0, 70.0), (-40.0, 0.0)):
            with self.subTest(start=start):
                self.way(start, (60.0, 20.0))

    def test_down_again(self):
        self.way((60.0, 20.0), (15.0, 40.0))

    def test_the_beacon_does_not_cut_over_the_side_of_the_ramp(self):
        route = self.way((15.0, 24.0), (60.0, 20.0))
        is_free = _free_lines(self.ground, self.walls)
        follower, x, z = RouteFollower(route), 15.0, 24.0
        before = self.ground.height(x, z)
        for _ in range(400):
            to = follower.aim(x, z, is_free)
            far = math.dist(to, (x, z))
            if far < 1.0 or math.dist((x, z), route.points[-1]) < 6.0:
                break
            x, z = x + (to[0] - x) / far * 0.5, z + (to[1] - z) / far * 0.5
            now = self.ground.height(x, z)
            self.assertLess(abs(now - before), 0.8, (x, z))  # at its foot the side of the ramp is no higher than a kerb
            before = now
        self.assertGreater(before, 5.0)

    def test_the_foot_of_the_wall_does_not_count_as_the_platform(self):
        self.assertFalse(self.ground.carries(60.0, 2.4, 52.0))
        self.assertTrue(self.ground.carries(60.0, 8.4, 20.0))
        self.assertFalse(self.ground.carries(-40.0, 2.4, 0.0))


if __name__ == '__main__':
    unittest.main()
