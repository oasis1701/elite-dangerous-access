"""The slope of the ground on Left Alt + L, and the three rising notes that must not play over ground that is too steep."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access.i18n import use_language
from elite_access.planetary_monitor import PlanetaryFlightMonitor
from native.scaleform.hud.orbital import format_landing


def display(**more):
    return SimpleNamespace(**{'landing_guide_shown': True, 'suitable_terrain': True, 'landing_locked': False, 'landing_feedback': None, 'altitude_text': None, **more})


class LandingTextTests(unittest.TestCase):
    def say(self, slope, **more):
        with use_language('en'):
            return format_landing(display(**more), altitude_m=20.0, sink_mps=None, landing_gear=True, slope_deg=slope)

    def test_the_slope_follows_the_verdict(self):
        self.assertEqual(self.say(9.2), 'Suitable terrain, slope 9 degrees, not aligned, altitude 20 meters')
        self.assertEqual(self.say(1.2), 'Suitable terrain, slope 1 degree, not aligned, altitude 20 meters')
        self.assertEqual(self.say(0.2, landing_locked=True), 'Suitable terrain, level ground, altitude 20 meters')

    def test_suitable_ground_that_will_probably_refuse_the_ship(self):
        self.assertEqual(self.say(13.9), 'Suitable terrain, slope 14 degrees, probably too steep, not aligned, altitude 20 meters')
        self.assertNotIn('steep', self.say(10.0))

    def test_unsuitable_ground_gives_only_the_number(self):
        self.assertEqual(self.say(24.1, suitable_terrain=False), 'Unsuitable Terrain, slope 24 degrees, altitude 20 meters')

    def test_without_a_slope_nothing_changes(self):
        self.assertEqual(self.say(None), 'Suitable terrain, not aligned, altitude 20 meters')

    def test_no_slope_while_the_display_says_nothing(self):
        self.assertEqual(self.say(9.0, landing_guide_shown=False), 'Ground not checked yet, altitude 20 meters')


class NotesTests(unittest.TestCase):
    def notes(self, too_steep):
        monitor, heard = PlanetaryFlightMonitor(), 0
        snap = display(active=True, altitude_ratio=None, landing_guide_state=0)
        for n in range(20):
            heard += monitor.update(snap, altitude_m=20.0, landing_gear=True, too_steep=too_steep, now_mono=100.0 + n).terrain_ready_chime
        return heard

    def test_the_notes_are_quiet_over_steep_ground(self):
        self.assertGreater(self.notes(False), 3)
        self.assertEqual(self.notes(True), 0)


if __name__ == '__main__':
    unittest.main()
