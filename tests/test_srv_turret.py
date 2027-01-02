"""The beacon in turret mode: it leads the gun to the target, also while the scanner gives nothing."""
from __future__ import annotations

from dataclasses import replace
import math
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.srv.bearing import turret_direction
from native.surroundings import SpaceObject
from test_ground_map import level, pose, turned
from test_srv_drive import Clock
from test_srv_route_key import _Router

TERMINAL = SpaceObject(('part', 6), 'terminal', 50.0, (0.0, 0.0, 1.0))


def gun(side_deg, up_deg, x=0.0):
    """The gun of an SRV that stands at ``x`` and looks along x. Right is above 0."""
    s, u = math.radians(side_deg), math.radians(up_deg)
    return pose(x, 0.0, up=1.0).position, turned((math.cos(u) * math.cos(s), math.sin(u), -math.cos(u) * math.sin(s)))


class TurretDirectionTests(unittest.TestCase):
    def at(self, side, up, half=2.0):
        """The target is 50 meters ahead and 10 meters higher than the gun, which is 11.3 degrees up."""
        return turret_direction(replace(pose(0.0, 0.0), gun=gun(side, up)), pose(50.0, 0.0, up=11.0).position, half)

    def test_higher_and_lower(self):
        self.assertGreater(self.at(0, 0).elevation_deg, 10.0)
        self.assertLess(self.at(0, 30).elevation_deg, -10.0)

    def test_left_and_right(self):
        """The nose looks along x and z is to its left, see ``pose``."""
        right, left = self.at(-20, 11.3), self.at(20, 11.3)
        self.assertLess(right.vector[0] * left.vector[0], 0.0)
        driver = pose(0.0, 0.0)
        aim = replace(driver, gun=gun(0, 0))
        to_the_right = tuple(p + 50.0 * r for p, r in zip(driver.position, driver.right))
        self.assertGreater(turret_direction(aim, to_the_right, 2.0).vector[0], 0.9)

    def test_on_target_is_as_wide_as_the_target(self):
        self.assertLess(self.at(0, 11.3).off_axis_deg, 1.0)
        self.assertLess(self.at(0, 12.3).off_axis_deg, 6.5)  # below this the beacon chimes
        self.assertGreater(self.at(0, 13.8).off_axis_deg, 9.5)
        self.assertLess(self.at(0, 13.8, half=6.0).off_axis_deg, 6.5)

    def test_without_a_gun(self):
        self.assertIsNone(turret_direction(pose(0.0, 0.0), pose(50.0, 0.0).position, 2.0))


class TurretBeaconTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock), mock.patch('time.sleep', lambda _s: None)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def test_the_beacon_goes_over_to_the_turret_and_back(self):
        worker = _Router(self.clock, h=level)
        worker.start()
        worker.track(replace(TERMINAL, place=pose(50.0, 0.0, up=11.0).position))
        worker.sample(replace(pose(0.0, 0.0, speed=0.0), gun=gun(0, 0)))
        self.assertIsNotNone(worker.cue)

        worker.states['controls.srv_turret'] = True
        worker.sample(replace(pose(0.0, 0.0, speed=0.0), gun=gun(0, 0)))
        self.assertIsNone(worker.cue)
        self.assertGreater(self.heard(worker).elevation_deg, 10.0)

        # The scanner gives nothing in turret mode.
        self.clock.now += 10.0
        worker._on_compass_sample(None)
        worker._on_srv_sample(replace(pose(0.0, 0.0, speed=0.0), gun=gun(0, 11.3)), ())
        self.assertLess(self.heard(worker).off_axis_deg, 6.5)

        worker.states['controls.srv_turret'] = False
        worker.sample(replace(pose(0.0, 0.0, speed=0.0), gun=gun(0, 0)))
        self.assertIsNotNone(worker.cue)

    def test_without_a_target_the_turret_mode_changes_nothing(self):
        worker = _Router(self.clock, h=level)
        worker.start()
        worker.states['controls.srv_turret'] = True
        worker._on_compass_sample(None)
        worker.sample(replace(pose(0.0, 0.0, speed=0.0), gun=gun(0, 0)), compass=None)
        self.assertFalse(worker._turret_leads())

    @staticmethod
    def heard(worker):
        return worker.spatial_beacon.update_compass.call_args.args[0]


if __name__ == '__main__':
    unittest.main()
