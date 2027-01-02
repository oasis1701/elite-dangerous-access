"""Left Alt+R in the SRV: leading around steep ground, on a key or all the time."""
from __future__ import annotations

from dataclasses import replace
import math
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.srv.route import Route
from native.surroundings import SpaceObject
from test_srv_destination import POINTER
from test_srv_drive import AHEAD, Clock, _Worker
from test_ground_map import level

HOUSE = SpaceObject(('part', 5), 'building', 150.0, (0.0, 0.0, 1.0))
LINK = SpaceObject(('part', 6), 'terminal', 120.0, (0.0, 0.0, 1.0))


def pit(x, z):
    """A pit of 40 meters on the straight way along x, which ends 40 meters to each side."""
    return -40.0 if 60 < x < 90 and abs(z) < 40 else 0.0


class _Router(HotkeysMixin, _Worker):
    def _hotkey_out_of_game_blocked(self):
        return False

    held = None  # work that waits, when a test wants to see what happens meanwhile

    def _drive_aside(self, work):
        work() if self.held is None or 'plan' not in getattr(work, '__qualname__', '') else self.held.append(work)

    def press(self):
        before = len(self.spoken)
        self._handle_route_status_hotkey()
        self.go([self.x], speed=0.0)
        return [line for line in self.spoken[before:] if 'Beacon' not in line and 'Reached' not in line]

    x, controller = 0.0, None

    def track(self, thing):
        self.objects = (*(o for o in self.objects if o.key != thing.key), thing)
        self.go([self.x], speed=0.0)
        self._tracked_object = None
        self._toggle_tracking(thing, self.objects)
        self.go([self.x], speed=0.0)

    def drive(self, xs, goal_x, z=0.0, **more):
        """Along x, with the tracked thing at ``goal_x`` straight ahead."""
        for x in xs:
            self.x = x
            self.objects = tuple(replace(o, distance_m=max(0.1, math.hypot(goal_x - x, z)), unit_ruf=_way(goal_x - x, -z)) for o in self.objects)
            self.sample(_at(x, z, self.h), **more)


def _way(ahead, left):
    size = math.hypot(ahead, left) or 1.0
    return -left / size, 0.0, ahead / size


def _at(x, z, h):
    from test_ground_map import pose
    return pose(x, z, h=h, speed=5.0)


class RouteKeyTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock), mock.patch('time.sleep', lambda _s: None)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def worker(self, thing=HOUSE, h=level, **more):
        worker = _Router(self.clock, h=h, **more)
        worker.start()
        if thing is not None:
            worker.track(thing)
        worker.spoken.clear()
        return worker

    # --- the lines --------------------------------------------------------------------------------------------

    def test_on_and_off(self):
        worker = self.worker()
        self.assertEqual(worker.press(), ['Route, 150 meters'])
        self.assertEqual(worker.press(), ['Route off'])
        self.assertEqual(worker.press(), ['Route, 150 meters'])

    def test_a_long_route_has_a_comma(self):
        worker = self.worker()
        with mock.patch('elite_access.srv.guide.plan_route', return_value=Route(((0.0, 0.0), (1482.0, 0.0)), 1482.0, True)):
            self.assertEqual(worker.press(), ['Route, 1,480 meters'])

    def test_route_that_ends_where_the_ground_does(self):
        worker = self.worker(replace(HOUSE, distance_m=900.0))
        line, = worker.press()
        self.assertRegex(line, r'^Route, 1[0-9]0 meters, then not known$')

    def test_no_route(self):
        worker = self.worker(h=lambda x, z: 0.0 if math.hypot(x, z) < 40 else 60.0)
        self.assertEqual(worker.press(), ['No route found'])
        self.assertEqual(worker.press(), ['No route found'])  # the key tries again
        self.assertAlmostEqual(worker.cue.azimuth_deg, 0.0, delta=0.5)

    def test_no_distance(self):
        worker = self.worker(None)
        worker._last_compass_snap = POINTER
        worker._on_compass_sample(POINTER)
        self.assertEqual(worker.press()[0], 'No route, the distance is not known')

    def test_the_beacon_is_off(self):
        worker = self.worker()
        worker.spatial_beacon.enabled = False
        worker.press()
        self.assertEqual(worker.spoken, ['Beacon is off'])

    def test_a_goal_has_the_place_that_the_scanner_saw(self):
        """The SRV turns, so its direction is newer than the scanner's reading."""
        worker = self.worker(None)
        there = _at(150.0, 0.0, level).position
        worker.track(replace(HOUSE, place=there, unit_ruf=(0.3, 0.0, 0.95)))
        with mock.patch('elite_access.srv.guide.plan_route', return_value=None) as plan:
            worker.press()
        self.assertLess(math.dist(plan.call_args.args[2], (150.0, 0.0)), 0.5)

    def test_nothing_chosen(self):
        worker = self.worker(None)
        worker._on_compass_sample(None)
        self.assertEqual(worker.press()[0], 'No target and no destination')

    def test_a_plan_that_takes_long_says_so_once(self):
        worker = self.worker()
        worker.held = []
        self.assertEqual(worker.press(), [])
        worker.go([0.0] * 20, speed=0.0)
        self.assertEqual(worker.spoken, ['Planning'])
        worker.held.pop()()
        worker.go([0.0], speed=0.0)
        self.assertEqual(worker.spoken, ['Planning', 'Route, 150 meters'])

    def test_switching_off_stops_the_planning(self):
        worker = self.worker()
        worker.held = []
        worker.press()
        self.assertEqual(worker.press(), ['Route off'])
        worker.held.pop()()
        worker.go([0.0] * 3, speed=0.0)
        self.assertEqual(worker.spoken, ['Route off'])

    def test_the_ship_still_hears_its_route(self):
        worker = _Router(self.clock, vehicle='ship')
        worker.engine.companion_snapshot = lambda _name: None
        with mock.patch('elite_access.runtime.hotkeys.format_route_readiness', return_value='the route of the ship'):
            worker._handle_route_status_hotkey()
        self.assertEqual(worker.spoken, ['the route of the ship'])

    # --- leading ----------------------------------------------------------------------------------------------

    def test_the_beacon_leads_to_the_aim_point(self):
        worker = self.worker(h=pit)
        self.assertRegex(worker.press()[0], r'^Route, [12][0-9]0 meters$')
        self.assertGreater(abs(worker.cue.azimuth_deg), 15.0)
        worker.press()
        self.assertAlmostEqual(worker.cue.azimuth_deg, 0.0, delta=0.5)

    def test_it_plans_again_when_the_srv_leaves_the_route(self):
        worker = self.worker()
        worker.press()
        worker.spoken.clear()
        with mock.patch('elite_access.srv.guide.plan_route', return_value=Route(((20.0, 18.0), (150.0, 0.0)), 131.0, True)) as plan:
            worker.drive([5.0, 10.0, 15.0, 20.0], 150.0)
            plan.assert_not_called()
            for _ in range(30):
                worker.drive([20.0], 150.0, z=18.0)
            self.assertEqual(plan.call_count, 1)
        self.assertEqual(worker.spoken, [])

    def test_a_rock_that_turns_up_on_the_route_needs_a_new_plan(self):
        """Also when nothing solid was around at the start. This once ended the whole mod."""
        from test_srv_shot_key import solid
        for before in ((), (solid(0.0, 150.0, (2.0, 2.0, 2.0), 2.0, 5),)):
            with self.subTest(before=len(before)):
                worker = self.worker()
                worker._srv_drive.solids = before
                worker.press()
                worker._srv_drive.solids = (*before, solid(40.0, 0.0, (3.0, 3.0, 3.0), 3.0, 5))
                with mock.patch('elite_access.srv.guide.plan_route', return_value=Route(((5.0, 0.0), (150.0, 0.0)), 145.0, True)) as plan:
                    for _ in range(40):
                        worker.drive([5.0], 150.0)
                    self.assertGreaterEqual(plan.call_count, 1)

    def test_an_unfinished_route_goes_on_when_the_srv_gets_to_its_end(self):
        worker = self.worker(replace(HOUSE, distance_m=900.0))
        worker.press()
        worker.spoken.clear()
        longer = Route(((100.0, 0.0), (900.0, 0.0)), 800.0, True)
        with mock.patch('elite_access.srv.guide.plan_route', return_value=longer) as plan:
            worker.drive([20.0 * i for i in range(6)] + [140.0] * 40, 900.0)
            self.assertEqual(plan.call_count, 1)
        self.assertEqual(worker.spoken, [])

    def test_a_way_that_is_gone_is_said(self):
        worker = self.worker()
        worker.press()
        worker.spoken.clear()
        with mock.patch('elite_access.srv.guide.plan_route', return_value=None):
            for _ in range(30):
                worker.drive([20.0], 150.0, z=18.0)
        self.assertEqual(worker.spoken, ['No route found'])

    def test_a_moved_origin_changes_nothing(self):
        worker = self.worker(h=pit)
        worker.press()
        before = worker.cue.azimuth_deg
        with mock.patch('elite_access.srv.guide.plan_route') as plan:
            worker.go([0.0] * 10, speed=0.0, origin=(40.0, 3.0, -25.0))
            plan.assert_not_called()
        self.assertAlmostEqual(worker.cue.azimuth_deg, before, delta=0.5)

    def test_near_the_end_the_beacon_points_at_the_thing_itself(self):
        worker = self.worker()
        worker.press()
        worker.drive([30.0, 80.0, 120.0, 128.0], 150.0, z=3.0)
        self.assertAlmostEqual(worker.cue.azimuth_deg, math.degrees(math.atan2(3.0, 22.0)), delta=1.0)

    # --- the end ----------------------------------------------------------------------------------------------

    def test_another_choice_ends_the_route(self):
        worker = self.worker()
        worker.press()
        worker.spoken.clear()
        worker.track(LINK)
        worker.go([0.0] * 3, speed=0.0)
        self.assertEqual([line for line in worker.spoken if line.startswith('Route')], ['Route off'])

    def test_it_ends_by_itself_at_the_goal(self):
        worker = self.worker()
        worker.press()
        worker.spoken.clear()
        worker.drive([50.0, 100.0, 135.0, 140.0], 150.0)
        self.assertEqual(worker.spoken, ['Reached building'])
        self.assertFalse(worker._srv_drive.guide.on)

    # --- all the time -----------------------------------------------------------------------------------------

    def test_the_setting_starts_a_route_by_itself_without_a_line_each_time(self):
        worker = self.worker(None, h=pit)
        worker._srv_route_always = True
        worker.track(HOUSE)
        worker.go([0.0] * 3, speed=0.0)
        self.assertGreater(abs(worker.cue.azimuth_deg), 15.0)
        worker.track(LINK)
        worker.go([0.0] * 3, speed=0.0)
        self.assertGreater(abs(worker.cue.azimuth_deg), 15.0)
        self.assertFalse([line for line in worker.spoken if 'oute' in line])
        self.assertEqual(worker.press(), ['Route off'])
        worker.go([0.0] * 3, speed=0.0)
        self.assertAlmostEqual(worker.cue.azimuth_deg, 0.0, delta=0.5)

    def test_the_setting_says_once_that_there_is_no_way(self):
        worker = self.worker(None, h=lambda x, z: 0.0 if math.hypot(x, z) < 40 else 60.0)
        worker._srv_route_always = True
        worker.track(HOUSE)
        worker.go([0.0] * 30, speed=0.0)
        self.assertEqual([line for line in worker.spoken if 'oute' in line], ['No route found'])

    # --- a settlement from the navigation panel ---------------------------------------------------------------

    def test_a_destination_of_the_navigation_panel(self):
        worker = self.worker(None)
        worker._last_compass_snap = AHEAD
        worker._on_compass_sample(AHEAD)
        worker.provider.request_hud_snapshot = lambda **_more: SimpleNamespace(cruise_distance='160m')
        self.assertEqual(worker.press(), ['Route, 160 meters'])
        worker.provider.request_hud_snapshot = lambda **_more: None
        worker.press()
        self.clock.now += 100.0
        worker.go([0.0] * 2, speed=0.0)
        self.assertEqual(worker.press()[0], 'No route, the distance is not known')

    def test_the_setting_asks_for_an_unreadable_distance_only_now_and_then(self):
        worker = self.worker(None)
        worker._srv_route_always, asked = True, []
        worker.provider.request_hud_snapshot = lambda **_more: asked.append(1)
        worker.go([0.0] * 30, speed=0.0)
        self.assertEqual(len(asked), 1)
        self.clock.now += 40.0
        worker.go([0.0] * 30, speed=0.0)
        self.assertEqual(len(asked), 2)


if __name__ == '__main__':
    unittest.main()
