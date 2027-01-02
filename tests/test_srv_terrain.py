"""Slopes and edges ahead of the SRV, on made-up ground. For a driver who faces +z, +x is to the right."""
import math
import unittest

from elite_access.ground_map import GroundView, Turn
from elite_access.srv.terrain import edge_ahead, fall_that_hurts, slope_ahead

FLAT = Turn(((1, 0, 0), (0, 1, 0), (0, 0, 1)), (0, 0, 0))


class Field:
    """Ground given by a function, with the reach of what was read."""

    def __init__(self, h, reach=1000.0):
        self.h, self.reach = h, reach

    def height(self, x, z):
        return self.h(x, z) if max(abs(x), abs(z)) <= self.reach else None


def view(h, *, speed=10.0, nose=(0.0, 1.0), at=(0.0, 0.0), reach=1000.0):
    return GroundView(Field(h, reach), at[0], at[1], nose[0], nose[1], speed, FLAT)


def drop(depth, at=60.0, over=4.0):
    """Level ground that falls by so many meters."""
    return lambda x, z: -depth * min(1.0, max(0.0, (z - at) / over))


def bite(x, z):
    """A cliff of 40 meters 60 meters ahead, which ends 50 meters to the left."""
    return -40.0 * min(1.0, max(0.0, (z - 60.0) / 4.0)) if x > -50 else 0.0


class SlopeTests(unittest.TestCase):
    def test_slopes(self):
        self.assertAlmostEqual(slope_ahead(view(lambda x, z: 0.2 * z, speed=10)), 11.3, delta=0.5)
        self.assertAlmostEqual(slope_ahead(view(lambda x, z: -0.2 * z, speed=10)), -11.3, delta=0.5)
        self.assertAlmostEqual(slope_ahead(view(lambda x, z: 0.0, speed=10)), 0.0, delta=0.2)

    def test_the_reach_grows_with_the_speed(self):
        def hill(x, z):
            return max(0.0, z - 30.0)
        self.assertAlmostEqual(slope_ahead(view(hill, speed=0)), 0.0)
        self.assertGreater(slope_ahead(view(hill, speed=20)), 20)
        self.assertAlmostEqual(slope_ahead(view(lambda x, z: max(0.0, z - 151), speed=90)), 0.0)

    def test_it_looks_along_the_nose_also_in_reverse(self):
        self.assertGreater(slope_ahead(view(lambda x, z: 0.2 * z, speed=-10)), 10)

    def test_unknown_ground_has_no_slope(self):
        self.assertIsNone(slope_ahead(view(lambda x, z: 0.0, speed=10, reach=20)))
        self.assertIsNone(slope_ahead(view(lambda x, z: 0.0, at=(2000, 0))))


class EdgeTests(unittest.TestCase):
    def test_fall_that_hurts(self):
        self.assertAlmostEqual(fall_that_hurts(0.10), 5.9, delta=0.1)
        self.assertAlmostEqual(fall_that_hurts(1.0), 3.3, delta=0.1)
        self.assertEqual(fall_that_hurts(None), fall_that_hurts(1.0))

    def test_cliff_with_the_way_round_on_the_left(self):
        edge = edge_ahead(view(bite, speed=15), 0.1)
        self.assertAlmostEqual(edge.distance_m, 60, delta=4)
        self.assertGreater(edge.fall_m, 20)
        self.assertEqual(edge.side, 'left')

    def test_the_way_round_on_the_right(self):
        self.assertEqual(edge_ahead(view(lambda x, z: bite(-x, z), speed=15), 0.1).side, 'right')

    def test_a_cliff_that_drops_out_of_sight_is_found_at_once(self):
        self.assertAlmostEqual(edge_ahead(view(drop(300, over=2), speed=15), 0.1).distance_m, 60, delta=4)

    def test_too_far_for_the_speed(self):
        self.assertIsNone(edge_ahead(view(drop(40), speed=10), 0.1))
        self.assertIsNotNone(edge_ahead(view(drop(40, at=30), speed=2), 0.1))
        self.assertIsNone(edge_ahead(view(drop(40, at=40), speed=2), 0.1))

    def test_small_step_and_steep_but_even_slope_are_no_edge(self):
        self.assertIsNone(edge_ahead(view(drop(4.0), speed=15), 0.1))
        self.assertIsNone(edge_ahead(view(lambda x, z: -math.tan(math.radians(30)) * z, speed=15), 0.1))

    def test_the_same_step_is_an_edge_at_one_g(self):
        self.assertIsNotNone(edge_ahead(view(drop(4.0), speed=15), 1.0))

    def test_standing_says_nothing(self):
        self.assertIsNone(edge_ahead(view(drop(40, at=20), speed=0.3), 0.1))

    def test_reverse_looks_behind_and_keeps_the_drivers_left(self):
        """The cliff behind ends at x below -50, which is left of a driver who faces +z."""
        def behind(x, z):
            return bite(x, -z)
        self.assertIsNone(edge_ahead(view(behind, speed=15), 0.1))
        self.assertEqual(edge_ahead(view(behind, speed=-15), 0.1).side, 'left')

    def test_cliff_all_around_has_no_side(self):
        def table(x, z):
            return -40.0 if math.hypot(x, z) > 60 else 0.0
        edge = edge_ahead(view(table, speed=15), 0.1)
        self.assertAlmostEqual(edge.distance_m, 60, delta=4)
        self.assertIsNone(edge.side)

    def test_a_side_that_is_not_known_is_not_clear(self):
        self.assertIsNone(edge_ahead(view(bite, speed=15, reach=100), 0.1).side)

    def test_unknown_ground_is_no_edge(self):
        self.assertIsNone(edge_ahead(view(drop(40), speed=15, reach=50), 0.1))


if __name__ == '__main__':
    unittest.main()
