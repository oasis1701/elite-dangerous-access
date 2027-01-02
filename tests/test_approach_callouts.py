"""Distance callouts while flying to a destination by hand in Supercruise."""
from __future__ import annotations

import unittest

from elite_access.approach_callouts import LIGHT_SECOND_KM, ApproachCallouts, format_milestone
from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from native.scaleform.models import HudTelemetrySnapshot


class ApproachCalloutsTests(unittest.TestCase):
    def _feed(self, distances, key='coelho station', callouts=None):
        callouts = callouts or ApproachCallouts()
        return [callouts.update(d, key) for d in distances]

    def test_each_milestone_once(self):
        self.assertEqual(
            self._feed([15_700, 9_800, 9_000, 4_900, 990, 600, 480, 300]),
            [None, 10_000, None, 5_000, 1_000, None, 500, None],
        )

    def test_far_milestones(self):
        self.assertEqual(self._feed([400_000, 290_000, 90_000, 9_000]), [None, LIGHT_SECOND_KM, 100_000, 10_000])
        for lang, expected in (('en', ['1 light second', '100 megameters']), ('ko', ['1광초', '100메가미터'])):
            with self.subTest(lang=lang), use_language(lang):
                self.assertEqual([format_milestone(LIGHT_SECOND_KM), format_milestone(100_000)], expected)

    def test_first_sample_inside_is_silent_and_a_jump_names_the_closest(self):
        self.assertEqual(self._feed([4_000, 3_000, 900]), [None, None, 1_000])
        self.assertEqual(self._feed([20_000, 900]), [None, 1_000])

    def test_rearms_only_after_backing_off(self):
        self.assertEqual(self._feed([600, 490, 510, 495]), [None, 500, None, None])
        self.assertEqual(self._feed([600, 490, 700, 495]), [None, 500, None, 500])

    def test_new_destination_starts_over(self):
        callouts = ApproachCallouts()
        self._feed([12_000, 9_000], callouts=callouts)
        self.assertEqual(self._feed([4_000, 900], key='mawson dock', callouts=callouts), [None, 1_000])
        self.assertIsNone(callouts.update(None, 'mawson dock'))


class FlightMonitorCalloutTests(unittest.TestCase):
    def _fly(self, legs, *, field='cruise_distance', **kwargs):
        mon, spoken = FlightStateMonitor(), []
        for at, (distance, speed) in enumerate(legs, start=1):
            snap = HudTelemetrySnapshot(
                target_name='Coelho Station', speed_text=speed, throttle_desired=0.18, validated=True,
                **{field: distance, 'target_distance': distance},
            )
            alerts = mon.update(snap, supercruise=True, docked=False, now_mono=float(at), **kwargs)
            spoken.append([text for text, _, key in alerts if key == 'flight:sc_distance'])
        return spoken

    LEGS = (('15.7Mm', '2.37Mm/s'), ('9.80Mm', '1.40Mm/s'), ('4.90Mm', '700km/s'), ('990km', '140km/s'), ('480km', '70km/s'))

    def test_spoken_in_both_languages(self):
        for lang, expected in (
            ('en', ['10 megameters', '5 megameters', '500 kilometers']),
            ('ko', ['10메가미터', '5메가미터', '500킬로미터']),
        ):
            with self.subTest(lang=lang), use_language(lang):
                spoken = self._fly(self.LEGS)
                # The 1 Mm mark is covered by the drop-range line spoken in the same update.
                self.assertEqual(spoken, [[], [expected[0]], [expected[1]], [], [expected[2]]])

    def test_one_megameter_is_spoken_when_too_fast_for_the_drop_range_line(self):
        with use_language('en'):
            self.assertEqual(self._fly((('2.00Mm', '1.50Mm/s'), ('990km', '1.50Mm/s')))[-1], ['1 megameter'])

    def test_silent_with_assist_near_a_planet_or_for_a_selected_ship(self):
        for name, kwargs in (
            ('assist', {'supercruise_assist': True}), ('planet', {'near_planet': True}), ('ship', {'field': 'target_distance'}),
        ):
            with self.subTest(name=name):
                self.assertEqual([t for step in self._fly(self.LEGS, **kwargs) for t in step], [])


if __name__ == '__main__':
    unittest.main()
