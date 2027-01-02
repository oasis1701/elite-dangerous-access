"""Ways around steep ground, on made-up ground."""
from array import array
import math
import threading
import time
import unittest

from elite_access.ground_map import Grid, HeightField
from elite_access.srv.route import RouteFollower, plan_route, steepest_climb
from elite_access.srv.terrain import EDGE_DEG
from test_srv_terrain import Field


def cliff(x, z):
    """A canyon of 40 meters across the way from z = 60 to 120. It ends at x = -50."""
    return -40.0 if x > -50 and 60 < z < 120 else 0.0


def steps(field, route):
    """The slope of each step of a route in degrees, up above 0."""
    out = []
    for (ax, az), (bx, bz) in zip(route.points, route.points[1:]):
        out.append(math.degrees(math.atan2(field.height(bx, bz) - field.height(ax, az), math.dist((ax, az), (bx, bz)))))
    return out


class PlanTests(unittest.TestCase):
    def test_level_ground_is_straight(self):
        route = plan_route(Field(lambda x, z: 0.0), (3.0, 5.0), (150.0, 303.0), 0.1)
        line = math.dist((3.0, 5.0), (150.0, 303.0))
        self.assertTrue(route.complete)
        self.assertEqual((route.points[0], route.points[-1]), ((3.0, 5.0), (150.0, 303.0)))
        self.assertLess(route.length_m, 1.09 * line)

    def test_no_zigzag_up_a_slope(self):
        route = plan_route(Field(lambda x, z: 0.4 * z), (0.0, 0.0), (0.0, 200.0), 0.1)
        self.assertAlmostEqual(route.length_m, 200.0, delta=1.0)

    def test_round_a_cliff(self):
        field = Field(cliff, reach=400.0)
        route = plan_route(field, (0.0, 0.0), (0.0, 200.0), 0.1)
        self.assertTrue(route.complete)
        self.assertGreater(min(steps(field, route)), -EDGE_DEG)
        self.assertLess(min(x for x, z in route.points if 60 < z < 120), -50)
        self.assertLess(max(x for x, z in route.points if 60 < z < 120), -50)

    def test_the_way_keeps_off_an_edge(self):
        """A cliff runs along the way on the right."""
        field = Field(lambda x, z: 0.0 if x < 6 else -40.0, reach=300.0)
        route = plan_route(field, (0.0, 0.0), (0.0, 200.0), 0.1)
        self.assertLess(max(x for x, z in route.points if 40 < z < 160), 1.0)

    def test_a_gentle_way_round_is_better_than_a_steep_one(self):
        field = Field(lambda x, z: 30.0 * math.exp(-(x * x + (z - 100) ** 2) / 1200.0), reach=300.0)
        route = plan_route(field, (0.0, 0.0), (0.0, 200.0), 0.1)
        self.assertLess(max(map(abs, steps(field, route))), 20)

    def test_unknown_goal(self):
        route = plan_route(Field(lambda x, z: 0.0, reach=300.0), (0.0, 0.0), (0.0, 900.0), 0.1)
        self.assertFalse(route.complete)
        self.assertGreater(route.points[-1][1], 280)
        self.assertLess(abs(route.points[-1][0]), 40)

    def test_a_small_gap_in_the_ground_is_not_its_end(self):
        field = Field(lambda x, z: None if math.hypot(x, z - 100) < 7 else 0.0, reach=300.0)
        route = plan_route(field, (0.0, 0.0), (0.0, 900.0), 0.1)
        self.assertGreater(route.points[-1][1], 280)

    def test_walled_in(self):
        self.assertIsNone(plan_route(Field(lambda x, z: 0.0 if math.hypot(x, z) < 50 else 40.0, reach=200.0), (0.0, 0.0), (0.0, 150.0), 0.1))
        self.assertIsNone(plan_route(Field(lambda x, z: 0.0, reach=200.0), (900.0, 0.0), (0.0, 0.0), 0.1))  # it stands on unknown ground

    def test_a_goal_on_a_rock_is_reached_beside_it(self):
        field = Field(lambda x, z: 12.0 if math.hypot(x, z - 150) < 9 else 0.0, reach=300.0)
        route = plan_route(field, (0.0, 0.0), (0.0, 150.0), 0.1)
        self.assertTrue(route.complete)
        self.assertLess(math.dist(route.points[-1], (0.0, 150.0)), 20)

    def test_climb_limit(self):
        self.assertEqual([round(steepest_climb(g)) for g in (0.05, 0.1, 0.55, 1.0, 2.0, None)], [55, 55, 28, 25, 25, 25])
        self.assertLess(steepest_climb(0.3), 33.0)
        field = Field(lambda x, z: math.tan(math.radians(30)) * min(60.0, max(0.0, z - 20)), reach=120.0)
        self.assertTrue(plan_route(field, (0.0, 0.0), (0.0, 100.0), 0.1).complete)
        self.assertIsNone(plan_route(field, (0.0, 0.0), (0.0, 100.0), 1.0))

    def test_it_stops_when_told(self):
        stop = threading.Event()
        stop.set()
        self.assertIsNone(plan_route(Field(lambda x, z: 0.0), (0.0, 0.0), (0.0, 300.0), 0.1, stop))

    def test_time(self):
        """Hills on a real height field, 800 by 800 meters."""
        field = HeightField()
        points = array('f')
        for i in range(330):
            for k in range(330):
                x, z = i * 2.5, k * 2.5
                points.extend((x, 25.0 * math.sin(x / 60.0) * math.sin(z / 75.0), z))
        field.add(Grid(1, points))
        began = time.perf_counter()
        route = plan_route(field, (20.0, 20.0), (780.0, 760.0), 0.1)
        self.assertTrue(route.complete)
        self.assertLess(time.perf_counter() - began, 3.0)


class FollowerTests(unittest.TestCase):
    def setUp(self):
        self.route = plan_route(Field(lambda x, z: 0.0), (0.0, 0.0), (0.0, 200.0), 0.1)
        self.follower = RouteFollower(self.route)

    def test_aim_is_ahead_on_the_route(self):
        x, z = self.follower.aim(0.0, 40.0)
        self.assertAlmostEqual(math.dist((x, z), (0.0, 65.0)), 0.0, delta=0.5)
        self.follower.aim(0.0, 110.0)
        self.assertEqual(self.follower.aim(0.0, 190.0), (0.0, 200.0))

    def test_off_and_left(self):
        self.assertAlmostEqual(self.follower.left_m(0.0, 0.0), 200.0, delta=0.5)
        self.assertAlmostEqual(self.follower.off_by(15.0, 60.0), 15.0, delta=0.5)
        self.assertAlmostEqual(self.follower.left_m(15.0, 60.0), 140.0, delta=0.5)

    def test_a_hairpin_is_followed_and_not_cut(self):
        """The route passes the same place twice, 10 meters apart."""
        bend = tuple((0.0, z * 4.0) for z in range(26)) + tuple((10.0, 100.0 - z * 4.0) for z in range(26))
        follower = RouteFollower(type(self.route)(bend, 210.0, True))
        follower.aim(0.0, 10.0)
        follower.aim(0.0, 20.0)
        self.assertGreater(follower.left_m(6.0, 24.0), 150)
        self.assertGreater(follower.aim(6.0, 24.0)[1], 40)


if __name__ == '__main__':
    unittest.main()
