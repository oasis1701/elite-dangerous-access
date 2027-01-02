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

    def _said(self, *readings):
        """What each reading makes the monitor say, one reading a second."""
        mon, said = FlightStateMonitor(), []
        with use_language('en'):
            for i, reading in enumerate(readings):
                said.append([text for text, _, key in mon.update(
                    HudTelemetrySnapshot(speed_text='10', validated=True), supercruise=False, docked=False, cargo_scoop=True,
                    compass_snap=reading, now_mono=1.0 + i) if key.startswith('flight:scoop_')])
        return said

    @staticmethod
    def _out_of_view(distance, **more):
        return CompassSnapshot(active=True, prev_dir=3, validated=True, source='cargo_scoop', scoop_out_of_cone=True, azimuth_deg=40.0,
                               target_name='Rutile', target_distance=distance, **more)

    def test_a_second_piece_with_the_same_name_is_new_after_the_compass_took_over(self):
        compass = CompassSnapshot(active=True, in_front=True, prev_dir=1, validated=True)
        said = self._said(self._out_of_view('300m'), compass, compass, compass, self._out_of_view('290m'))
        self.assertEqual(said[-1], ['Target out of scoop cone, turn right'])

    def test_a_missed_reading_does_not_make_the_same_piece_new(self):
        compass = CompassSnapshot(active=True, in_front=True, prev_dir=1, validated=True)
        scanner = CompassSnapshot(active=True, in_front=True, prev_dir=1, validated=True, source='radar_target')  # instead of no reading
        for between in ((None,) * 3, (scanner,) * 3, (compass,), (compass, self._out_of_view('295m'), compass)):
            with self.subTest(between=[r and r.source for r in between]):
                said = self._said(self._out_of_view('300m'), *between, self._out_of_view('290m'))
                self.assertEqual(said[1:], [[]] * (len(between) + 1))

    def test_a_message_that_stays_on_the_panel_is_not_repeated_for_the_next_piece(self):
        compass = CompassSnapshot(active=True, in_front=True, prev_dir=1, validated=True)
        said = self._said(self._out_of_view('20m', scoop_warning='CARGO ACQUIRED'), compass, compass, compass,
                          self._out_of_view('290m', scoop_warning='CARGO ACQUIRED'))
        self.assertIn('CARGO ACQUIRED', said[0])
        self.assertEqual(said[-1], ['Target out of scoop cone, turn right'])


if __name__ == '__main__':
    unittest.main()
