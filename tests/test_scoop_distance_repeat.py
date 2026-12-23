"""Scoop distances are spoken again when the player misses a canister and comes back."""
from __future__ import annotations

import unittest

from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from native.scaleform.models import CompassSnapshot, HudTelemetrySnapshot


class ScoopDistanceRepeatTests(unittest.TestCase):
    def _distances(self, metres: list[int]) -> list[int]:
        mon = FlightStateMonitor()
        spoken = []
        for i, dist in enumerate(metres):
            panel = CompassSnapshot(
                active=True, in_front=True, prev_dir=1, validated=True, source='cargo_scoop',
                target_name='Encrypted Data Storage', target_distance=f'{dist}m',
            )
            alerts = mon.update(HudTelemetrySnapshot(speed_text='10', validated=True), supercruise=False, docked=False,
                                cargo_scoop=True, compass_snap=panel, now_mono=1.0 + i)
            spoken += [int(key.rsplit('_', 1)[1]) for _, _, key in alerts if key.startswith('flight:scoop_dist_')]
        return spoken

    def test_second_try_speaks_the_distances_again(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                # Recorded 2026-12-22: passed the canister, stopped 122 m away, came back.
                self.assertEqual(self._distances([134, 96, 45, 23, 6, 68, 122, 97, 47, 23]), [100, 50, 25, 100, 50, 25])

    def test_hovering_at_a_distance_does_not_repeat_it(self):
        self.assertEqual(self._distances([120, 99, 104, 98, 110, 97]), [100])


if __name__ == '__main__':
    unittest.main()
