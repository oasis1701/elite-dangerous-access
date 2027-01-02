"""The lock tone of the ship for the gun of an SRV, and why it stays silent behind a wall."""
from __future__ import annotations

from dataclasses import replace
import unittest
from unittest import mock

from elite_access.i18n import use_language
from native.surroundings import SpaceObject
from test_ground_map import level, pose
from test_srv_drive import Clock
from test_srv_route_key import _Router
from test_srv_shot_key import solid
from test_srv_turret import gun

SHOT_AT = SpaceObject(('contact', 1), 'unknown', 100.0, (0.0, 0.0, 1.0), name='Defence Turret', is_target=True)
TURRET = solid(100.0, 0.0, (3.0, 3.0, 3.0), 3.0, 9)
WALL = solid(50.0, 0.0, (2.0, 5.0, 40.0), 5.0, 7)
AIMED = 1.0  # degrees up, from 1 meter above the ground to the turret


class GunToneTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock), mock.patch('time.sleep', lambda _s: None)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def worker(self, *solids, target=SHOT_AT, **flags):
        worker = _Router(self.clock, h=level)
        worker.combat_audio = mock.Mock(enabled=True)
        worker._hit_strength = lambda: flags.pop('strength', None)
        worker.start()
        worker._srv_drive.solids = solids or (TURRET,)
        worker.objects = (replace(target, place=pose(100.0, 0.0, up=3.0).position),) if target is not None else ()
        worker._cached_flight_flags = {'srv': True, **flags}
        return worker

    def aim(self, worker, side=0.0, up=AIMED, times=1):
        for _ in range(times):
            worker.sample(replace(pose(0.0, 0.0, speed=0.0), gun=gun(side, up)))
        return worker.combat_audio.update_crosshair.call_args.args[0]

    def test_tone_while_the_gun_is_on_the_target(self):
        worker = self.worker()
        self.assertTrue(self.aim(worker).locked)
        self.assertTrue(self.aim(worker, side=2.0).locked)  # a locked gun sways this much
        self.assertIsNone(self.aim(worker, side=16.0))  # at rest, beside the target
        self.assertIsNone(self.aim(worker, side=4.0))
        self.aim(worker)
        self.assertTrue(self.aim(worker, side=4.0).locked)  # it lets go a little later than it begins

    def test_no_tone_without_a_target(self):
        self.assertIsNone(self.aim(self.worker(target=None)))
        self.assertIsNone(self.aim(self.worker(target=replace(SHOT_AT, is_target=False))))

    def test_a_wall_in_between_is_said_once(self):
        worker = self.worker(TURRET, WALL)
        worker.spoken.clear()
        self.assertIsNone(self.aim(worker, times=30))
        self.assertEqual(worker.heard('Wall in the way'), ['Wall in the way'])
        worker._srv_drive.solids = (TURRET,)
        self.assertTrue(self.aim(worker, times=2).locked)
        worker._srv_drive.solids = (TURRET, WALL)
        self.aim(worker, times=30)
        self.assertEqual(len(worker.heard('Wall in the way')), 2)

    def test_out_of_range_and_in_analysis_mode(self):
        self.assertIsNone(self.aim(self.worker(weapons_out_of_range=True)))
        worker = self.worker()
        worker.states['controls.hud_analysis_mode'] = True
        self.assertIsNone(self.aim(worker))

    def test_a_terminal_has_the_chime_and_no_tone(self):
        self.assertIsNone(self.aim(self.worker(TURRET._replace(kind='datalink'))))

    def test_no_tone_for_a_wreck(self):
        self.assertIsNone(self.aim(self.worker(TURRET._replace(wrecked=True))))

    def test_a_target_that_was_let_go_is_forgotten(self):
        worker = self.worker()
        self.aim(worker)
        self.assertIsNotNone(worker._srv_aimed)
        worker.objects = ()
        for _ in range(40):
            worker.sample(pose(0.0, 0.0, speed=0.0), compass=None)
        self.assertIsNone(worker._srv_aimed)

    def test_the_tone_ends_with_the_drive(self):
        worker = self.worker()
        self.aim(worker)
        worker._end_srv_drive()
        self.assertIsNone(worker.combat_audio.update_crosshair.call_args.args[0])

    def test_the_ship_keeps_its_own_tone(self):
        """The SRV part leaves the tone alone when nobody drives."""
        worker = self.worker()
        worker._end_srv_drive()
        worker.combat_audio.update_crosshair.reset_mock()
        worker._point_drive_beacon()
        worker.combat_audio.update_crosshair.assert_not_called()


if __name__ == '__main__':
    unittest.main()
