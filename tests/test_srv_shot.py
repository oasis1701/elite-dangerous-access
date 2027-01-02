"""Walls and rocks on the way of an SRV, and places with a clear shot, on made-up ground."""
import math
import unittest

from elite_access.ground_map import Turn
from elite_access.srv.route import RouteFollower, plan_route
from elite_access.srv.shot import Shot, find_way
from elite_access.srv.walls import Walls
from native.solid_things import Solid
from test_srv_terrain import Field

SAME = Turn(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), (0.0, 0.0, 0.0))
FLAT = Field(lambda x, z: 0.0, reach=400.0)


def solid(middle, half, turn_deg=0.0, owner=7):
    """A box that is turned around the upright axis, as the game gives it: with the box around it along the axes of the game."""
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    axes = ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))
    out = tuple(sum(abs(axes[i][j]) * half[i] for i in range(3)) for j in range(3))
    return Solid(owner, tuple(m - o for m, o in zip(middle, out)), tuple(m + o for m, o in zip(middle, out)), axes)


def walls(*solids):
    return Walls(solids, SAME)


# As in the SRV training: a generator on a platform of 6 meters, with a building between it and the driver, who comes from z = 0.
PLATFORM = solid((0.0, 3.0, 100.0), (60.0, 3.0, 40.0))
HOUSE = solid((0.0, 11.0, 75.0), (15.0, 5.0, 10.0), owner=8)
GENERATOR = solid((0.0, 10.0, 95.0), (6.0, 4.0, 6.0), owner=9)
SETTLEMENT = (PLATFORM, HOUSE, GENERATOR)


class WallTests(unittest.TestCase):
    def test_a_turned_wall_keeps_its_real_size(self):
        for turn in (0.0, 25.0, 65.0, 120.0):
            with self.subTest(turn=turn):
                one = walls(solid((0.0, 3.0, 50.0), (40.0, 3.0, 2.0), turn))
                away = math.radians(turn)
                along, across = (math.cos(away), math.sin(away)), (-math.sin(away), math.cos(away))
                self.assertTrue(one.near((39 * along[0], 0.0, 50 + 39 * along[1]), 0.0))
                self.assertFalse(one.near((41 * along[0], 0.0, 50 + 41 * along[1]), 0.0))
                self.assertFalse(one.near((3 * across[0], 0.0, 50 + 3 * across[1]), 0.0))

    def test_a_line_over_a_wall_and_one_into_it(self):
        one = walls(PLATFORM)
        self.assertTrue(one.cut((0.0, 1.0, 0.0), (0.0, 4.0, 100.0)))
        self.assertFalse(one.cut((0.0, 7.0, 0.0), (0.0, 7.0, 100.0)))
        self.assertFalse(one.cut((0.0, 1.0, 0.0), (0.0, 1.0, 59.0)))


class BoxTests(unittest.TestCase):
    def test_a_slab_is_rolled_over_and_a_beam_driven_under(self):
        one = walls(solid((0.0, 0.1, 50.0), (20.0, 0.3, 20.0)), solid((60.0, 9.0, 50.0), (20.0, 2.0, 20.0)))
        self.assertFalse(one.near((0.0, 0.0, 50.0), 2.8))
        self.assertFalse(one.near((60.0, 0.0, 50.0), 2.8))

    def test_a_small_target_beside_a_hall_is_not_the_hall(self):
        one = walls(HALL := solid((0.0, 5.0, 100.0), (30.0, 5.0, 20.0), owner=3))
        self.assertIsNone(one.of((0.0, 3.0, 79.5)))
        self.assertIsNotNone(one.of((0.0, 3.0, 100.0), HALL.owner))


class RouteTests(unittest.TestCase):
    def test_round_a_wall(self):
        one = walls(solid((0.0, 3.0, 60.0), (30.0, 3.0, 2.0)))
        route = plan_route(FLAT, (0.0, 0.0), (0.0, 120.0), 0.1, walls=one)
        self.assertTrue(route.complete)
        self.assertFalse(any(one.near((x, 0.0, z), 1.5) for x, z in route.points))
        self.assertGreater(max(abs(x) for x, _z in route.points), 30.0)

    def test_out_of_the_corner_it_is_stuck_in(self):
        one = walls(PLATFORM)
        route = plan_route(FLAT, (0.0, 58.5), (0.0, 0.0), 0.1, walls=one)
        self.assertTrue(route.complete)

    def test_what_hangs_above_is_not_in_the_way(self):
        one = walls(solid((0.0, 15.0, 60.0), (100.0, 3.0, 5.0)))
        route = plan_route(FLAT, (0.0, 0.0), (0.0, 120.0), 0.1, walls=one)
        self.assertLess(route.length_m, 121.0)

    def test_a_goal_inside_a_building_is_reached_beside_it(self):
        one = walls(PLATFORM)
        route = plan_route(FLAT, (0.0, 0.0), (0.0, 100.0), 0.1, walls=one)
        self.assertTrue(route.complete)
        self.assertFalse(one.near((route.points[-1][0], 0.0, route.points[-1][1]), 1.0))

    def test_the_aim_does_not_cut_a_corner(self):
        one = walls(solid((0.0, 3.0, 60.0), (30.0, 3.0, 2.0)))
        route = plan_route(FLAT, (0.0, 0.0), (0.0, 120.0), 0.1, walls=one)
        follower = RouteFollower(route)
        for x, z in route.points:
            to_x, to_z = follower.aim(x, z, lambda a, b: not one.cut((a[0], 1.2, a[1]), (b[0], 1.2, b[1]), 1.0))
            self.assertFalse(one.cut((x, 0.0, z), (to_x, 1.2, to_z)), (x, z))


class ShotTests(unittest.TestCase):
    def shot(self, *more, field=FLAT):
        return Shot(field, walls(*SETTLEMENT, *more), (0.0, 10.0, 95.0))

    def test_blocked_from_the_foot_of_the_wall_and_from_behind_the_house(self):
        shot = self.shot()
        self.assertFalse(shot.is_open(0.0, 55.0))
        self.assertFalse(shot.is_open(0.0, 0.0))
        self.assertTrue(shot.is_open(110.0, 95.0))

    def test_its_own_box_and_a_thin_cover_around_it_are_not_in_the_way(self):
        self.assertTrue(self.shot(solid((0.0, 10.0, 95.0), (6.4, 4.2, 6.4), owner=10)).is_open(110.0, 95.0))

    def test_a_shield_that_is_open_at_the_back(self):
        """As in the training: it covers the generator on all sides but one, where the generator sticks out."""
        shot = self.shot(solid((-2.0, 10.0, 95.0), (6.5, 5.0, 7.0), owner=10))
        self.assertTrue(shot.is_open(110.0, 95.0))
        self.assertFalse(shot.is_open(-110.0, 95.0))

    def test_a_target_that_the_game_selects_only_from_near(self):
        far, near = self.shot(), Shot(FLAT, walls(*SETTLEMENT), (0.0, 10.0, 95.0), 48.0)
        self.assertTrue(far.is_open(110.0, 95.0))
        self.assertFalse(near.is_open(110.0, 95.0))
        way = find_way(near, (0.0, 0.0), 0.1)
        self.assertTrue(way is None or math.dist(way.points[-1], (0.0, 95.0)) <= 49.0)

    def test_a_terminal_is_scanned_at_its_head(self):
        """The scan of the training worked at the small box on top and not at the large one below it (28 December 2026)."""
        body, pole, head = (solid(m, h, owner=20)._replace(kind='datalink') for m, h in (
            ((0.0, 5.0, 50.0), (5.8, 6.0, 2.7)), ((1.0, 12.4, 52.0), (1.6, 6.9, 1.5)), ((1.0, 11.3, 52.0), (2.7, 0.9, 2.6))))
        shot = Shot(FLAT, walls(body, pole, head), (0.0, 3.4, 51.0))
        self.assertAlmostEqual(shot.aim[1], 11.3, delta=0.5)
        self.assertAlmostEqual(min(shot.own.half), 0.9)
        self.assertTrue(shot.is_open(0.0, 0.0))

    def test_a_turret_beside_a_terminal_is_not_the_terminal(self):
        link = solid((8.0, 11.0, 95.0), (1.0, 0.9, 1.0), owner=20)._replace(kind='datalink')
        self.assertEqual(self.shot(link).own.owner, GENERATOR.owner)

    def test_unknown_ground_is_no_clear_shot(self):
        gap = Field(lambda x, z: None if 60 < x < 80 else 0.0, reach=400.0)
        self.assertFalse(self.shot(field=gap).is_open(110.0, 95.0))
        self.assertFalse(Shot(Field(lambda x, z: 0.0, reach=900.0), walls(*SETTLEMENT), (0.0, 10.0, 95.0)).is_open(500.0, 95.0))  # out of reach

    def test_places_that_can_not_be_reached_do_not_end_the_search(self):
        """The near side is an island behind a wall all around it."""
        fence = [solid((x, 4.0, z), half, owner=12)._replace(kind='wall') for x, z, half in (
            (90.0, 95.0, (1.0, 4.0, 60.0)), (170.0, 95.0, (1.0, 4.0, 60.0)), (130.0, 35.0, (40.0, 4.0, 1.0)), (130.0, 155.0, (40.0, 4.0, 1.0)))]
        way = find_way(self.shot(*fence), (200.0, 95.0), 0.1)
        self.assertIsNotNone(way)

    def test_a_hill_is_in_the_way(self):
        ridge = Field(lambda x, z: 30.0 if 80 < x < 90 else 0.0, reach=400.0)
        self.assertFalse(self.shot(field=ridge).is_open(110.0, 95.0))

    def test_the_way_leads_to_a_clear_shot(self):
        shot = self.shot()
        way = find_way(shot, (0.0, 55.0), 0.1)
        self.assertTrue(shot.is_open(*way.points[-1]))
        self.assertFalse(any(shot.walls.near((x, 0.0, z), 1.5) for x, z in way.points[3:]))
        self.assertLess(way.length_m, 200.0)

    def test_no_place_at_all(self):
        """The target stands in a yard with high walls."""
        yard = [solid((x, 20.0, z), half, owner=11) for x, z, half in (
            (25.0, 95.0, (2.0, 20.0, 27.0)), (-25.0, 95.0, (2.0, 20.0, 27.0)), (0.0, 120.0, (27.0, 20.0, 2.0)), (0.0, 70.0, (27.0, 20.0, 2.0)))]
        self.assertIsNone(find_way(self.shot(*yard), (0.0, 0.0), 0.1))


if __name__ == '__main__':
    unittest.main()
