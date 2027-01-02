"""The ground around the SRV, kept in the coordinates of the SRV's own position."""
from array import array
from dataclasses import replace
import math
import unittest

from elite_access.ground_map import Grid, Ground, HeightField, Pose, Turn

# A made-up turn between the two systems: the grid's x, y and z as seen in the coordinates of the pose, 37 degrees about a tilted up.
_UP = (0.36, 0.48, 0.80)
_A = tuple(c / math.hypot(0.8, 0.6) for c in (0.8, -0.6, 0.0))
_B = (_A[1] * _UP[2] - _A[2] * _UP[1], _A[2] * _UP[0] - _A[0] * _UP[2], _A[0] * _UP[1] - _A[1] * _UP[0])
_C, _S = math.cos(math.radians(37)), math.sin(math.radians(37))
_X = tuple(_C * a + _S * b for a, b in zip(_A, _B))
_Z = (_X[1] * _UP[2] - _X[2] * _UP[1], _X[2] * _UP[0] - _X[0] * _UP[2], _X[0] * _UP[1] - _X[1] * _UP[0])
_AWAY = (5000.0, -3000.0, 700.0)


def level(x, z):
    return 0.0


def turned(v):
    return tuple(v[0] * a + v[1] * u + v[2] * c for a, u, c in zip(_X, _UP, _Z))


def pose(x, z, *, origin=(0.0, 0.0, 0.0), h=level, nose=(1.0, 0.0), speed=10.0, up=0.0, entity=1):
    """The SRV at a point of the ground. The first two numbers never move, ``origin`` is what the game moves."""
    y = h(x, z) + up
    at = tuple(a + b for a, b in zip(turned((x, y, z)), _AWAY))
    shift = tuple(-sum(a * b for a, b in zip(row, _AWAY)) - o for row, o in zip((_X, _UP, _Z), origin))
    return Pose(entity=entity, position=at, right=turned((nose[1], 0.0, -nose[0])), roof=_UP, nose=turned((nose[0], 0.0, nose[1])), up=_UP, forward_ms=speed,
                place=tuple(a - o for a, o in zip((x, y, z), origin)), turn=Turn((_X, _UP, _Z), shift))


def grid(h, *, middle=(0.0, 0.0), origin=(0.0, 0.0, 0.0), step=2.5, left=None, address=0x1000):
    points = array('f')
    for i in range(81):
        for k in range(81):
            x, z = middle[0] + (i - 40) * step, middle[1] + (k - 40) * step
            points.extend((x - origin[0], h(x, z) - origin[1], z - origin[2]))
    return Grid(address, points, left)


def grids(h, origin=(0.0, 0.0, 0.0)):
    return [grid(h, middle=(a, b), origin=origin, address=0x1000 + n) for n, (a, b) in enumerate(
        (a, b) for a in (-100, 100) for b in (-100, 100))]


def drive(ground, xs, h=level, read=(), **more):
    """Poses along x. ``read`` are the grids that the reader finds, which it reads anew when it is told to."""
    told = []
    left = list(read)
    for x in xs:
        told.append(ground.feed_pose(pose(x, 0, h=h, **more)))
        if told[-1]:
            left = list(read)
        for one in left:
            ground.feed_grid(one)
        left = []
        ground.work()
    return told


def known_ground(slope=0.0):
    """Ground that rises along x, with the SRV at 1.2 meters."""
    def h(x, z):
        return slope * x
    ground = Ground()
    drive(ground, (0, 0.3, 0.6, 0.9, 1.1, 1.2), h, grids(h))
    return ground


def rise(view, way):
    return view.field.height(view.x + view.dx * way, view.z + view.dz * way) - view.field.height(view.x, view.z)


class SpacingTests(unittest.TestCase):
    def test_a_coarser_field_reads_points_that_are_far_apart(self):
        """The grids around the ship have a point every 4 to 6 meters."""
        def slope(x, z):
            return 0.2 * x - 0.1 * z
        fine, coarse = HeightField(), HeightField(4.0, 8.0)
        for field in (fine, coarse):
            field.add(grid(slope, step=6.0))
        places = [(7.3 * n - 40, 5.1 * n - 20) for n in range(10)]
        for x, z in places:
            self.assertAlmostEqual(coarse.height(x, z), slope(x, z), delta=0.05)
        self.assertIn(None, [fine.height(x, z) for x, z in places])

    def test_the_ground_passes_its_spacing_on(self):
        ground = Ground(4.0, 8.0)
        drive(ground, (0, 0.3, 0.6, 0.9, 1.1, 1.2), level, grids(level))
        self.assertEqual(ground.view().field.cell_m, 4.0)
        self.assertFalse(ground.all_read)
        ground.feed_grid(grid(level, left=0))
        drive(ground, (1.3, 1.4, 1.5))
        self.assertTrue(ground.all_read)


class TurnTests(unittest.TestCase):
    def test_the_turn_leads_from_the_pose_to_the_grid(self):
        turn = pose(0, 0).turn
        for got, want in zip(turn.point(pose(30, 40).position), pose(30, 40).place):
            self.assertAlmostEqual(got, want, places=6)
        for got, want in zip(turn.direction(pose(0, 0, nose=(0.6, 0.8)).nose), (0.6, 0.0, 0.8)):
            self.assertAlmostEqual(got, want, places=6)


class HeightFieldTests(unittest.TestCase):
    def test_height_between_points(self):
        for step in (2.0, 2.5, 3.0):
            with self.subTest(step=step):
                field = HeightField()
                field.add(grid(lambda x, z: 0.5 * x, step=step))
                self.assertAlmostEqual(field.height(10.3, 4.7), 5.15, delta=0.3)
                self.assertIsNone(field.height(5000, 0))

    def test_broken_points_are_left_out(self):
        field = HeightField()
        points = array('f', (0, 1, 0, 2, 1, 0, 0, 1, 2, 2, 1, 2, 1, math.nan, 1, 1, 1e30, 1, math.inf, 0, 0))
        field.add(Grid(1, points))
        self.assertAlmostEqual(field.height(1, 1), 1.0, places=3)


class GroundTests(unittest.TestCase):
    def test_the_ground_is_known_while_the_srv_still_stands(self):
        ground = Ground()
        self.assertEqual(drive(ground, (0, 0, 0, 0), read=grids(level)), [True, False, True, False])
        self.assertIsNone(ground.view())
        drive(ground, (0,))
        self.assertIsNone(ground.view())
        drive(ground, (0,))
        view = ground.view()
        self.assertAlmostEqual(view.x, 0.0, places=4)
        self.assertAlmostEqual(view.dx, 1.0, places=4)
        self.assertAlmostEqual(view.dz, 0.0, places=4)

    def test_a_pose_whose_turn_does_not_fit_changes_nothing(self):
        """Seen once in 839 readings, in the instant in which the game moved the origin."""
        ground = known_ground()
        before = ground.view()
        self.assertFalse(ground.feed_pose(replace(pose(2, 0, origin=(200, 0, 0)), turn=None)))
        self.assertIs(ground.view(), before)
        self.assertTrue(ground.feed_pose(pose(3, 0, origin=(200, 0, 0))))
        self.assertAlmostEqual(ground.view().x, 3.0, places=4)

    def test_ground_that_is_not_read_is_not_known(self):
        ground = Ground()
        drive(ground, range(0, 12, 2))
        self.assertIsNone(ground.view())

    def test_all_grids_are_enough_when_the_ground_ahead_is_not_there(self):
        for left, known in ((1, False), (0, True)):
            ground = Ground()
            drive(ground, range(0, 12, 2), read=[grid(level, left=left)])
            self.assertIs(ground.view() is not None, known)

    def test_old_ground_stays_until_the_new_one_is_there(self):
        def h(x, z):
            return 0.2 * x
        moved = (200, 0, 0)
        ground = known_ground(slope=0.2)
        before = ground.view().field
        drive(ground, (3, 4, 5, 6), h, grids(h, origin=moved), origin=moved)
        self.assertIs(ground.view().field, before)
        self.assertAlmostEqual(rise(ground.view(), 20), 4.0, delta=0.4)
        drive(ground, (7,), h, origin=moved)
        self.assertIs(ground.view().field, before)
        drive(ground, (8,), h, origin=moved)
        self.assertIsNot(ground.view().field, before)
        self.assertAlmostEqual(ground.view().x, 8 - 200, places=1)
        self.assertAlmostEqual(rise(ground.view(), 20), 4.0, delta=0.4)

    def test_moved_origin_while_standing_keeps_the_old_ground(self):
        ground = known_ground(slope=0.2)
        for _ in range(20):
            ground.feed_pose(pose(1.2, 0, origin=(200, 0, 0)))
        self.assertIsNotNone(ground.view())

    def test_the_origin_moves_three_times_in_a_row(self):
        """As in the drive of 27 December 2026: each time to where the SRV is, so the steps are hardly different."""
        ground = known_ground()
        self.assertEqual(
            [ground.feed_pose(pose(x, 0, origin=(o, 0, 0))) for x, o in ((2.4, 2.4), (3.7, 3.7), (4.9, 4.7), (6.0, 4.7), (7.0, 4.7))],
            [True, True, True, False, True])
        drive(ground, (8, 9, 10), read=grids(level, origin=(4.7, 0, 0)), origin=(4.7, 0, 0))
        drive(ground, (11, 12, 13), origin=(4.7, 0, 0))
        self.assertAlmostEqual(ground.view().x, 13 - 4.7, places=2)
        self.assertAlmostEqual(ground.view().dx, 1.0, places=3)

    def test_grids_that_change_just_before_or_after_the_place_do_no_harm(self):
        def wrong(x, z):
            return 500.0
        ground = known_ground()
        old = ground.view().field
        ground.feed_grid(grid(wrong))
        ground.feed_pose(pose(2, 0, origin=(200, 0, 0)))
        ground.feed_grid(grid(wrong))
        ground.feed_pose(pose(3, 0, origin=(200, 0, 0)))
        drive(ground, (4, 5, 6), read=grids(level, origin=(200, 0, 0)), origin=(200, 0, 0))
        self.assertAlmostEqual(old.height(1, 0), 0.0, places=3)
        drive(ground, (7, 8, 9), read=grids(level, origin=(200, 0, 0)), origin=(200, 0, 0))
        self.assertIsNot(ground.view().field, old)
        self.assertAlmostEqual(rise(ground.view(), 5), 0.0, places=3)

    def test_an_origin_that_moves_with_the_step_is_noticed(self):
        """Both steps have the same length, but not the same direction."""
        ground = known_ground()
        self.assertTrue(ground.feed_pose(pose(6.2, 0, origin=(10, 0, 0))))

    def test_another_srv_or_a_leap_starts_anew(self):
        for after in (pose(3, 0, entity=2), pose(900, 0, origin=(700, 0, 0))):
            ground = known_ground()
            self.assertTrue(ground.feed_pose(after))
            self.assertIsNone(ground.view())

    def test_forget(self):
        ground = known_ground()
        ground.forget()
        self.assertIsNone(ground.view())


if __name__ == '__main__':
    unittest.main()
