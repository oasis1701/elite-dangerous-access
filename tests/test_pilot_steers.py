"""The pilot aims. The mod no longer steers to a star or to the destination, but the code for it stays."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access import compass_align_assist as align


def _snap(azimuth, source='compass'):
    return SimpleNamespace(active=True, in_front=abs(azimuth) < 90, off_axis_deg=abs(azimuth), azimuth_deg=azimuth,
                           elevation_deg=0.0, source=source)


class PilotSteersTests(unittest.TestCase):
    def _press(self, azimuth, *, source='compass', charging=False, jump=False, **switches):
        """The keys the mod presses, and whether it says that the ship is lined up."""
        keys, aligned = [], []
        assist = align.CompassAlignAssist(
            key_sender=lambda key, *_a: keys.append(key) or True, on_escape_aligned=lambda: aligned.append(True),
            clock_ns=lambda: 10_000_000_000, **switches)
        assist._ensure_thread_locked = lambda: None
        assist.set_enabled(True)
        if charging:
            assist.set_escape_vector_mode(True, jump=jump)
        assist.update_compass(_snap(azimuth, source))
        assist.step_once()
        return len(keys), bool(aligned)

    SWITCHES = {'steer_to_jumps': align.STEER_TO_JUMPS, 'nose_help': align.NOSE_HELP}

    def test_no_steering_to_a_star_or_the_destination(self):
        self.assertEqual(self.SWITCHES, {'steer_to_jumps': False, 'nose_help': False})
        for azimuth in (10.0, 25.0, 80.0, 170.0):
            self.assertEqual(self._press(azimuth, **self.SWITCHES), (0, False))
            self.assertEqual(self._press(azimuth, charging=True, jump=True, **self.SWITCHES), (0, False))

    def test_the_line_about_being_lined_up_stays(self):
        self.assertEqual(self._press(2.0, charging=True, jump=True, **self.SWITCHES), (0, True))

    def test_canisters_and_the_escape_vector_still_get_help(self):
        self.assertEqual(self._press(20.0, source='cargo_scoop', **self.SWITCHES), (1, False))
        self.assertEqual(self._press(120.0, charging=True, **self.SWITCHES), (1, False))

    def test_the_old_help_comes_back_with_the_switches(self):
        self.assertEqual(self._press(20.0, steer_to_jumps=True, nose_help=True), (1, False))
        self.assertEqual(self._press(120.0, charging=True, jump=True, steer_to_jumps=True, nose_help=True), (1, False))


if __name__ == '__main__':
    unittest.main()
