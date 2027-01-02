"""Left Alt+N in the SRV: leading to a place with a clear shot."""
from __future__ import annotations

from dataclasses import replace
import math
import unittest
from unittest import mock

from elite_access.i18n import use_language
from native.solid_things import Solid
from native.surroundings import SpaceObject
from test_ground_map import level, pose, turned
from test_srv_drive import Clock
from test_srv_route_key import _Router, _way

GRID = SpaceObject(('part', 9), 'structure', 100.0, (0.0, 0.0, 1.0), model='turret')


def solid(x, z, half, y, owner):
    """A box in the coordinates of the ground, as the game gives it."""
    middle, axes = pose(x, z, up=y).position, tuple(turned(v) for v in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    out = tuple(sum(abs(axes[i][j]) * half[i] for i in range(3)) for j in range(3))
    return Solid(owner, tuple(m - o for m, o in zip(middle, out)), tuple(m + o for m, o in zip(middle, out)), axes)


# A generator on a platform along x, with a building in front of it. The driver comes from x = 0.
SOLIDS = (solid(110.0, 0.0, (40.0, 3.0, 40.0), 3.0, 7), solid(80.0, 0.0, (8.0, 5.0, 15.0), 11.0, 8), solid(100.0, 0.0, (6.0, 4.0, 6.0), 10.0, 9))


class ShotKeyTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock), mock.patch('time.sleep', lambda _s: None)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def worker(self, solids=SOLIDS):
        worker = _Router(self.clock, h=level)
        worker.start()
        worker._srv_drive.solids = solids
        worker.track(replace(GRID, place=pose(100.0, 0.0, up=10.0).position))
        worker.spoken.clear()
        return worker

    def press(self, worker):
        before = len(worker.spoken)
        worker._handle_hud_hotkey('flat_ground')
        worker.go([worker.x], speed=0.0)
        return [line for line in worker.spoken[before:] if 'Beacon' not in line and 'Reached' not in line]

    def follow(self, worker, most=400):
        """Steer by the beacon alone, as the pilot does, until the mod says something."""
        x, z, way = worker.x, 0.0, 0.0
        for _ in range(most):
            way -= math.radians(max(-20.0, min(20.0, worker.cue.azimuth_deg)))
            x, z = x + math.cos(way), z + math.sin(way)
            thing, = worker.objects
            worker.objects = (replace(thing, distance_m=math.hypot(100 - x, z), unit_ruf=_way(100 - x, -z)),)
            worker.sample(pose(x, z, nose=(math.cos(way), math.sin(way)), speed=5.0))
            if any('hot' in line for line in worker.spoken):
                break
        return x, z

    def test_the_beacon_alone_leads_to_a_clear_shot(self):
        worker = self.worker()
        self.assertRegex(self.press(worker)[0], r'^Route to a clear shot, \d+ meters$')
        worker.spoken.clear()
        x, z = self.follow(worker)
        self.assertEqual([s for s in worker.spoken if 'hot' in s], ['Clear shot'])
        self.assertGreater(abs(z), 40.0)  # past the building
        self.assertFalse(worker._srv_drive.guide.on)
        worker.spoken.clear()
        worker.x = x
        worker.sample(pose(x, z, speed=0.0))
        self.assertGreater(abs(worker.cue.azimuth_deg), 20.0)  # on the target again, which is to a side now

    def test_again_switches_it_off(self):
        worker = self.worker()
        self.press(worker)
        self.assertEqual(self.press(worker), ['Route off'])

    def test_nothing_in_the_way(self):
        self.assertEqual(self.press(self.worker(solids=SOLIDS[2:])), ['Clear shot'])

    def test_a_generator_is_selected_only_from_near(self):
        worker = self.worker(solids=SOLIDS[2:])
        worker.track(replace(worker.objects[0], model='generator'))
        worker.spoken.clear()
        self.assertRegex(self.press(worker)[0], r'^Route to a clear shot, [56]0 meters$')
        worker.spoken.clear()
        x, z = self.follow(worker)
        self.assertEqual([s for s in worker.spoken if s == 'Clear shot'], ['Clear shot'])
        self.assertLessEqual(math.hypot(100 - x, z), 50.5)

    def test_close_to_the_target_it_still_leads_away(self):
        worker = self.worker()
        worker.objects = (replace(worker.objects[0], distance_m=15.0),)
        self.assertRegex(self.press(worker)[0], r'^Route to a clear shot')
        worker.go([0.0] * 5, speed=0.0)
        self.assertTrue(worker._srv_drive.guide.on)

    def test_no_place(self):
        yard = tuple(solid(100.0 + x, z, half, 20.0, 11) for x, z, half in (
            (30.0, 0.0, (2.0, 20.0, 32.0)), (-30.0, 0.0, (2.0, 20.0, 32.0)), (0.0, 30.0, (32.0, 20.0, 2.0)), (0.0, -30.0, (32.0, 20.0, 2.0))))
        self.assertEqual(self.press(self.worker(solids=(*SOLIDS, *yard))), ['No clear shot found'])

    def test_without_walls_or_target(self):
        self.assertEqual(self.press(self.worker(solids=None)), ["Can't read the walls"])
        worker = self.worker()
        worker._tracked_object = None
        worker._on_compass_sample(None)
        self.assertEqual(self.press(worker)[0], 'No target')


if __name__ == '__main__':
    unittest.main()
