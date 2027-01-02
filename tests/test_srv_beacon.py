"""The beacon while driving an SRV."""
import time
import unittest
from unittest.mock import patch

from elite_access import spatial_beacon
from elite_access.spatial_beacon import SpatialCompassBeacon
from elite_access.srv.steer_sound import CHOIR_RATIOS, DriveCue
from test_beacon_ticks import _snap, _TickBackend


class _DriveBackend(_TickBackend):
    def __init__(self, **wavs):
        super().__init__(**wavs)
        self.position, self.pitches, self.choir = None, [], []

    def set_solid(self, position, gain, pitch_bend):
        super().set_solid(position, gain, pitch_bend)
        self.position = position

    def play_tick(self, tick, duck_scale=1.0, pitch=1.0):
        super().play_tick(tick, duck_scale)
        self.pitches.append(pitch)

    def set_choir(self, position, levels, pitch, gain):
        self.choir.append((position, levels, pitch, gain))


class DriveBeaconTests(unittest.TestCase):
    def setUp(self):
        self.backend = None

        def factory(**wavs):
            self.backend = _DriveBackend(**wavs)
            return self.backend
        self.beacon = SpatialCompassBeacon(backend_factory=factory)
        self.addCleanup(self.beacon.close)
        self.beacon.set_enabled(True)
        self.beacon._stop.set()  # each test takes every step itself
        with self.beacon._cond:
            self.beacon._cond.notify_all()
        self.beacon._thread.join(1.0)
        self.clear()

    def clear(self):
        self.backend.ticks.clear()
        self.backend.pitches.clear()
        self.backend.choir.clear()

    def steps(self, seconds=0.3):
        self.clear()
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            self.beacon.step_once()
            time.sleep(0.003)
        return {name for name, _gain in self.backend.ticks}

    def drive(self, azimuth, slope=0.0, moving=True, **more):
        self.beacon.set_drive_cue(DriveCue(azimuth, slope, moving, **more))

    def choir_gain(self):
        return self.backend.choir[-1][3] if self.backend.choir else 0.0

    def test_a_cue_silences_the_flight_sounds(self):
        self.beacon.update_compass(_snap(40.0, 45.0))
        self.drive(40)
        self.assertEqual(self.steps(), {'level'})
        self.beacon.update_compass(_snap(0.5, 1.0))  # lined up, which plays the chime in flight
        self.drive(5)
        self.assertEqual(self.steps(), set())
        self.assertEqual((self.backend.chimes, self.backend.solid_gain), (0, 0.0))

    def test_it_sounds_without_any_compass(self):
        self.drive(-120)
        self.assertEqual(self.steps(), {'behind'})
        self.assertLess(self.backend.position[0], 0)
        self.assertLess(self.backend.position[1], 0)

    def test_choir_is_soft_while_standing(self):
        """Silence after "Beacon on target" misled the owner three times on 27 December 2026."""
        self.drive(5, moving=False)
        self.steps()
        standing = self.choir_gain()
        self.assertGreater(standing, 0.04)
        self.drive(5)
        self.steps()
        self.assertGreater(self.choir_gain(), 0.13)
        self.assertGreater(self.choir_gain(), 2 * standing)
        self.assertEqual(len(self.backend.choir[-1][1]), len(CHOIR_RATIOS))
        self.drive(5, moving=False)
        self.steps(0.6)
        self.assertAlmostEqual(self.choir_gain(), standing, delta=0.02)

    def test_ticks_go_on_while_standing(self):
        self.drive(40, moving=False)
        self.assertEqual(self.steps(), {'level'})

    def test_the_choir_gives_way_to_the_ticks(self):
        self.drive(5)
        self.steps()
        self.drive(30)
        self.assertEqual(self.steps(), {'level'})
        self.assertEqual(self.choir_gain(), 0.0)

    def test_choir_leans_to_the_side(self):
        for azimuth, side in ((8, 1), (-8, -1)):
            self.drive(azimuth)
            self.steps()
            x, y, z = self.backend.choir[-1][0]
            self.assertGreater(x * side, 0.3)
            self.assertGreater(y, 1.5)
            self.assertEqual(z, 0.0)

    def test_note_follows_the_slope(self):
        for slope, pitch in ((30, 2.0), (-30, 0.5), (None, 1.0), (1, 1.0)):
            self.drive(5, slope)
            self.steps(0.5)
            self.assertAlmostEqual(self.backend.choir[-1][2], pitch, places=1)
            self.drive(40, slope)
            self.steps()
            self.assertAlmostEqual(self.backend.pitches[-1], pitch, places=2)

    def test_low_notes_are_louder_and_the_buzz_keeps_its_note(self):
        gains = []
        for slope in (-30, 30):
            self.drive(40, slope)
            self.steps()
            gains.append(self.backend.ticks[-1][1])
        self.assertAlmostEqual(gains[0] / gains[1], 2.0, places=2)
        self.drive(150, 30)
        self.steps()
        self.assertEqual((self.backend.pitches[-1], self.backend.ticks[-1][1]), (1.0, 1.0))

    def test_the_notes_for_the_look_keep_their_note_and_the_choir_waits(self):
        self.drive(0, slope=20, above_deg=50)
        self.assertEqual(self.steps(), {'above'})
        self.assertEqual(set(self.backend.pitches), {1.0})
        self.assertEqual(self.choir_gain(), 0.0)

    def test_old_cue_and_other_window_are_silent(self):
        self.drive(5)
        self.steps()
        self.beacon.update_context(foreground=False)
        self.assertEqual(self.steps(), set())
        self.assertEqual(self.choir_gain(), 0.0)
        self.beacon.update_context(foreground=True)
        self.drive(40)
        self.assertEqual(self.steps(), {'level'})
        later = time.monotonic_ns() + 2 * spatial_beacon.STALE_TIMEOUT_NS
        with patch.object(spatial_beacon.time, 'monotonic_ns', return_value=later):
            self.assertEqual(self.steps(), set())
            self.assertFalse(self.beacon._should_tick_locked())

    def test_a_panel_or_switching_off_ends_the_choir(self):
        self.drive(5)
        self.steps()
        self.beacon.update_context(gui_focus=2)
        self.steps()
        self.assertEqual(self.choir_gain(), 0.0)
        self.beacon.update_context(gui_focus=0, docked=False)
        self.steps()
        self.assertGreater(self.choir_gain(), 0.1)
        self.beacon.set_enabled(False)
        self.assertEqual(self.choir_gain(), 0.0)

    def test_flight_is_as_before_after_the_cue(self):
        self.drive(5)
        self.steps()
        self.beacon.update_compass(_snap(25.0, 40.0))
        self.beacon.set_drive_cue(None)
        self.assertEqual(self.steps(), {'above'})
        self.assertEqual(self.choir_gain(), 0.0)
        self.assertEqual(set(self.backend.pitches), {1.0})
        self.beacon.update_compass(_snap(0.5, 1.0))
        self.steps()
        self.assertEqual(self.backend.chimes, 1)

    def test_guiding(self):
        self.assertFalse(self.beacon.guiding)
        self.drive(5)
        self.assertTrue(self.beacon.guiding)
        self.beacon.set_drive_cue(None)
        self.assertFalse(self.beacon.guiding)


class QuietThreadTests(unittest.TestCase):
    def test_the_thread_wakes_for_a_cue_and_rests_after_it(self):
        made = []

        def factory(**wavs):
            made.append(_DriveBackend(**wavs))
            return made[-1]
        beacon = SpatialCompassBeacon(backend_factory=factory)
        self.addCleanup(beacon.close)
        beacon.set_enabled(True)
        beacon.set_drive_cue(DriveCue(40, 0.0, True))
        time.sleep(0.25)
        self.assertTrue(made[0].ticks)
        beacon.set_drive_cue(None)
        time.sleep(0.2)
        made[0].choir.clear()
        ticks = len(made[0].ticks)
        time.sleep(0.2)
        self.assertEqual((len(made[0].ticks), made[0].choir), (ticks, []))


if __name__ == '__main__':
    unittest.main()
