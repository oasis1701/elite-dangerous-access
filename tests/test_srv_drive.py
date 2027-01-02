"""One drive in the SRV: what the beacon is told, and the lines about edges, the ground and the arrival."""
from __future__ import annotations

from dataclasses import replace
import math
import time
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.runtime.assists import AssistsMixin
from elite_access.runtime.srv_drive import SrvDriveMixin
from elite_access.srv.bearing import level_bearing
from native.surroundings import SpaceObject
from test_beacon_switch import COMPASS, _Ship
from test_srv_destination import POINTER
from test_ground_map import grids, level, pose
from test_srv_switches import TURRET, _Driver, _Provider

AHEAD = replace(COMPASS, vector=(0.0, 1.0, 0.0), azimuth_deg=0.0, off_axis_deg=0.0)
HOUSE = SpaceObject(('part', 5), 'building', 60.0, (0.0, 0.0, 1.0))


def cliff(x, _z):
    """Level ground that drops 40 meters at x = 60."""
    return 0.0 if x < 60 else -40.0


def hill(x, _z):
    return 0.3 * x


class _Worker(SrvDriveMixin, _Driver):
    """The worker with a clock of its own. Everything that it hands to other threads runs at once."""

    def __init__(self, clock, *objects, h=level, **more):
        self.clock, self.h, self.left, self.logged = clock, h, [], []
        super().__init__(*objects, **more)
        self.spatial_beacon.guiding = True
        self.provider = _Provider()
        self.sync()

    def _drive_aside(self, work):
        work()

    def _refresh_owner_after_blocking_call(self):
        return True

    def heard(self, start):
        return [line for line in self.spoken if line.startswith(start)]

    def record(self, *args):
        super().record(*args)
        self.logged.append(args)

    def sync(self, **more):
        self._sync_srv_monitoring(**{'vehicle_ctx': self.states['context.vehicle'], 'open_screen': False, **more})

    @property
    def cue(self):
        return self.spatial_beacon.set_drive_cue.call_args.args[0]

    def sample(self, at, *, compass=AHEAD, after=0.15, objects=None, **more):
        """One reading of the pose, and of everything else around it."""
        self.clock.now += after
        self._last_compass_snap = compass
        self.see(*(self.objects if objects is None else objects))
        self._on_compass_sample(compass)
        if self._on_srv_sample(at, tuple(self.left)):
            self.left = grids(self.h)
        else:
            self.left = []
        self._poll_srv_drive()

    objects = ()

    def go(self, xs, **more):
        poses = {k: more.pop(k) for k in ('speed', 'nose', 'up', 'origin', 'entity') if k in more}
        for x in xs:
            self.sample(pose(x, 0, h=self.h, **poses), **more)

    def start(self):
        """Stand until the ground is known."""
        self.go([0.0] * 10, speed=0.0)


class _Whisperer(AssistsMixin, _Worker):
    """The pilot has just let go of a key, and the compass shows the destination to the left."""

    input_observer = None
    _last_whispered_input_ns, _last_whisper_mono = 0, 0.0

    def _human_input_probe(self):
        return False, time.perf_counter_ns() - 1_000_000_000

    def __init__(self, clock, **more):
        super().__init__(clock, **more)
        self.provider.latest_compass_snapshot = lambda **_more: COMPASS


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class DriveTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def worker(self, *objects, **more):
        worker = _Worker(self.clock, *objects, **more)
        worker.objects = objects
        return worker

    # --- edges ------------------------------------------------------------------------------------------------

    def test_edge_line_and_its_repeat(self):
        worker = self.worker(h=cliff)
        worker.start()
        self.assertEqual(worker.spoken, [])
        worker.go([25 + i / 10 for i in range(60)], speed=8.0)  # 9 seconds
        self.assertEqual(worker.spoken, [f'Edge, {far} meters, clear to the left' for far in (30, 30, 25)])

    def test_edge_line_names_the_clear_side(self):
        worker = self.worker(h=lambda x, z: -40.0 if x >= 60 and z > -20 else 0.0)
        worker.start()
        worker.go([22.0, 23.0], speed=10.0)
        self.assertRegex(worker.spoken[0], r'^Edge, (35|40) meters, clear to the (left|right)$')

    def test_no_edge_line_while_standing(self):
        worker = self.worker(h=cliff)
        worker.go([40.0] * 20, speed=0.0)
        self.assertEqual(worker.spoken, [])

    def test_origin_move_in_a_turn_gives_no_edge(self):
        worker = self.worker()
        worker.start()
        turning = [(math.cos(a / 5), math.sin(a / 5)) for a in range(30)]
        for i, nose in enumerate(turning):
            worker.go([i * 1.0], speed=8.0, nose=nose, origin=(300.0, 150.0, -80.0) if i > 12 else (0.0, 0.0, 0.0))
        self.assertEqual(worker.spoken, [])

    # --- arrival ----------------------------------------------------------------------------------------------

    def test_reached_once_and_again_after_leaving(self):
        worker = self.worker(TURRET)
        worker.start()
        heard = []
        for far in (30.0, 19.0, 10.0, 30.0, 39.0, 41.0, 30.0, 15.0):
            worker.objects = (replace(TURRET, distance_m=far),)
            worker.go([1.0], speed=5.0)
            heard.append((far, len(worker.heard('Reached')), worker.cue is None))
        self.assertEqual(heard, [(30.0, 0, False), (19.0, 1, True), (10.0, 1, True), (30.0, 1, True), (39.0, 1, True),
                                 (41.0, 1, False), (30.0, 1, False), (15.0, 2, True)])
        self.assertEqual(worker.heard('Reached'), ['Reached Defence Turret'] * 2)

    def test_reached_building_that_is_tracked(self):
        worker = self.worker(HOUSE)
        worker.start()
        worker._toggle_tracking(HOUSE, (HOUSE,))
        worker.objects = (replace(HOUSE, distance_m=18.0),)
        worker.go([1.0], speed=5.0)
        self.assertEqual(worker.spoken, ['Reached building'])

    def test_missed_readings_do_not_repeat_the_arrival(self):
        worker = self.worker(replace(TURRET, distance_m=15.0))
        worker.start()
        for _ in range(3):
            worker.go([1.0] * 3, speed=5.0, objects=())
            self.assertIsNone(worker.cue)
            worker.go([1.0] * 3, speed=5.0)
        self.assertEqual(worker.heard('Reached'), ['Reached Defence Turret'])

    def test_the_beacon_goes_on_when_the_reached_target_is_let_go(self):
        worker = self.worker(replace(TURRET, distance_m=15.0))
        worker.start()
        worker.objects = ()
        worker.go([1.0] * 12, speed=5.0)
        self.assertIsNotNone(worker.cue)

    def test_another_choice_brings_the_beacon_back(self):
        worker = self.worker(replace(TURRET, distance_m=10.0))
        worker.start()
        self.assertIsNone(worker.cue)
        worker.objects = (*worker.objects, HOUSE)
        worker.go([1.0], speed=5.0)
        worker._toggle_tracking(HOUSE, worker.objects)
        worker.go([1.0], speed=5.0)
        self.assertIsNotNone(worker.cue)

    def test_no_reached_for_the_navigation_panel_and_the_arrow(self):
        for compass in (AHEAD, POINTER):
            worker = self.worker(HOUSE)
            worker.objects = (replace(HOUSE, distance_m=5.0),)
            worker.start()
            worker.go([1.0, 2.0], speed=5.0, compass=compass)
            self.assertEqual(worker.spoken, [])
            self.assertIsNotNone(worker.cue)

    # --- the ground -------------------------------------------------------------------------------------------

    def test_ground_lines(self):
        worker = self.worker()
        worker.start()
        worker.go([5000.0 + i for i in range(18)], speed=8.0)  # 2.7 seconds where no grid is
        self.assertEqual(worker.spoken, [])
        self.assertIsNone(worker.cue.slope_deg)
        worker.go([5020.0 + i for i in range(20)], speed=8.0)
        self.assertEqual(worker.spoken, ['Ground not known'])
        worker.go([10.0 + i for i in range(10)], speed=8.0)
        self.assertEqual(worker.spoken, ['Ground not known', 'Ground known'])

    def test_ground_that_comes_back_while_standing_is_said(self):
        worker = self.worker()
        worker.start()
        worker.go([5000.0 + i for i in range(25)], speed=8.0)
        worker.go([10.0] * 3, speed=0.0)
        self.assertEqual(worker.spoken, ['Ground not known', 'Ground known'])

    def test_restart_in_the_srv_says_nothing_before_the_ground_is_read(self):
        worker = self.worker()
        for x in range(40):
            worker.clock.now += 0.15
            worker._on_srv_sample(pose(x, 0), ())  # the grids never come
            worker._poll_srv_drive()
        self.assertEqual(worker.spoken, [])

    def test_note_holds_in_the_air(self):
        worker = self.worker(h=hill)
        worker.start()
        worker.go([1.0, 2.0], speed=8.0)
        before = worker.cue.slope_deg
        self.assertAlmostEqual(before, math.degrees(math.atan(0.3)), places=1)
        worker.go([3.0, 4.0], speed=8.0, up=6.0, nose=(-1.0, 0.0))
        self.assertEqual(worker.cue.slope_deg, before)
        worker.go([5.0], speed=8.0, up=2.0, nose=(-1.0, 0.0))
        self.assertAlmostEqual(worker.cue.slope_deg, -before, places=1)

    # --- the beacon -------------------------------------------------------------------------------------------

    def test_bearing_is_level_when_the_srv_leans(self):
        """The SRV leans 30 degrees to the right, and the destination is level and 45 degrees to the right."""
        c, s, w = math.cos(math.radians(30)), math.sin(math.radians(30)), math.sqrt(0.5)
        leaning = replace(pose(0, 0), up=(0.0, 1.0, 0.0), nose=(0.0, 0.0, 1.0), right=(c, -s, 0.0), roof=(s, c, 0.0))
        seen = tuple(sum(a * b for a, b in zip((w, 0.0, w), axis)) for axis in (leaning.right, leaning.nose, leaning.roof))
        self.assertAlmostEqual(level_bearing(seen, leaning), 45.0, places=3)
        self.assertAlmostEqual(level_bearing((-1.0, 0.0, 0.0), pose(0, 0)), -90.0, places=3)

    def test_the_beacon_hears_nothing_of_the_flight(self):
        worker = self.worker(HOUSE)
        worker.start()
        worker.spatial_beacon.update_compass.reset_mock()
        worker.go([1.0], speed=5.0, compass=replace(COMPASS, vector=(-1.0, 0.0, 0.0)))
        worker.spatial_beacon.update_compass.assert_called_with(None)
        self.assertAlmostEqual(worker.cue.azimuth_deg, -90.0, places=3)
        self.assertEqual((worker.cue.moving, worker.cue.side_only), (True, False))

    def test_the_arrow_keeps_its_side(self):
        worker = self.worker()
        worker.start()
        worker.go([1.0], speed=0.0, compass=POINTER)
        self.assertEqual((worker.cue.azimuth_deg, worker.cue.side_only, worker.cue.moving), (-55.0, True, False))

    def test_no_destination_is_silent(self):
        worker = self.worker()
        worker.start()
        worker.go([1.0], speed=5.0, compass=None)
        self.assertIsNone(worker.cue)

    # --- leaving, other windows, the ship ---------------------------------------------------------------------

    def test_other_window_is_silent_and_forgets_nothing(self):
        worker = self.worker(h=cliff)
        worker.start()
        for _ in range(100):  # nothing is read for ten seconds
            self.clock.now += 0.1
            worker._poll_srv_drive()
        worker.go([5000.0], speed=8.0)
        worker.go([1.0, 2.0], speed=1.0)
        self.assertEqual(worker.spoken, [])
        self.assertIsNotNone(worker.cue.slope_deg)

    def test_boarding_forgets_the_drive(self):
        worker = self.worker()
        worker.start()
        worker.left = []
        worker._on_srv_sample(None, ())
        self.clock.now += 1.0
        worker._on_srv_sample(None, ())
        self.assertIsNotNone(worker._srv_drive.pose)
        for _ in range(8):
            self.clock.now += 0.15
            worker._on_srv_sample(None, ())
        self.assertIsNone(worker._srv_drive.pose)
        self.assertIsNone(worker.cue)
        worker.go([5000.0 + i for i in range(40)], speed=8.0)
        self.assertEqual([line for line in worker.spoken if 'Ground' in line], [])

    def test_a_missing_reading_in_another_window_does_not_count_as_boarding(self):
        worker = self.worker()
        worker.start()
        worker._on_srv_sample(None, ())
        self.clock.now += 30.0
        worker._on_srv_sample(None, ())
        self.assertIsNotNone(worker._srv_drive.pose)

    def test_monitoring_follows_the_vehicle(self):
        worker = self.worker()
        self.assertTrue(worker.provider.on['srv'])
        worker.start()
        worker.sync(open_screen=True)
        self.assertFalse(worker.provider.on['srv'])
        self.assertIsNotNone(worker._srv_drive.pose)
        worker.sync(vehicle_ctx=None)  # Status.json can't be read for a moment
        self.assertIsNotNone(worker._srv_drive.pose)
        worker.sync(vehicle_ctx='ship')
        self.assertIsNone(worker._srv_drive)
        self.assertIsNone(worker.cue)

    def test_the_ship_never_starts_it(self):
        worker = self.worker(vehicle='ship')
        self.assertNotIn('srv', worker.provider.on)
        worker._on_compass_sample(AHEAD)
        worker._poll_srv_drive()
        worker.spatial_beacon.set_drive_cue.assert_not_called()
        worker.spatial_beacon.update_compass.assert_called_with(AHEAD)

    def test_no_angle_is_called_out_while_driving(self):
        for vehicle, calls in (('srv', []), ('ship', ['turn'])):
            worker = _Whisperer(self.clock, vehicle=vehicle)
            worker._poll_compass_angle_whisper()
            self.assertEqual(['turn' for _ in worker.spoken], calls)

    def test_gravity_of_this_planet_only(self):
        worker = self.worker()
        worker._planet_here_id, worker.horizon_beacon, worker._orbital_samples = 7, None, mock.Mock()
        worker._on_orbital_sample(mock.Mock(active=True, pitch_deg=0.0, gravity_g=0.1))
        worker._on_orbital_sample(mock.Mock(active=True, pitch_deg=0.0, gravity_g=None))
        self.assertEqual(worker._gravity_here(), 0.1)
        worker._planet_here_id = 8
        self.assertIsNone(worker._gravity_here())


if __name__ == '__main__':
    unittest.main()
