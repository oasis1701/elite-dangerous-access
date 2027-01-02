"""Supercruise speed advice must follow the ETA, not the HUD's desired-speed value."""
from __future__ import annotations

import unittest

from elite_access.approach_speed import ApproachSpeedCoach
from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from native.scaleform.models import HudTelemetrySnapshot


def _fly(figures, step=1.0, **kwargs):
    coach = ApproachSpeedCoach()
    kwargs.setdefault('can_overshoot', True)
    alerts = [coach.update(figure, i * step, **kwargs) for i, figure in enumerate(figures)]
    return [alert[2].removeprefix('flight:') if alert else None for alert in alerts]


# Seconds at current speed, once a second, from a hand-flown approach to Coelho Station with one
# throttle move, from 100% to 62%. The ship dropped at the station on the first pass.
GOOD_APPROACH = [
    54.5, 45.4, 38.3, 32.6, 28.0, 24.2, 21.0, 18.2, 15.8, 14.2, 12.2, 11.0, 9.8, 10.1, 11.2, 11.6, 11.8, 11.3, 10.3,
    8.8, 7.8, 7.6, 7.6, 7.5, *[7.6] * 30, 7.5, 7.7, 7.5, 7.5, 7.5, 7.4, 7.4, 7.4, 7.2, 7.1,
]


class ApproachSpeedCoachTests(unittest.TestCase):
    def test_recorded_good_approach_hears_two_lines(self):
        spoken = _fly(GOOD_APPROACH)
        self.assertEqual([line for line in spoken if line], ['slow_down', 'speed_right'])
        self.assertEqual(GOOD_APPROACH[spoken.index('slow_down')], 11.0)

    def test_last_seconds_before_a_drop_are_quiet(self):
        coach = ApproachSpeedCoach()
        for i, figure in enumerate((9.0, 7.6, 7.5)):
            coach.update(figure, float(i), can_overshoot=True)
        self.assertIsNone(coach.update(6.5, 20.0, can_overshoot=False))

    def test_falling_figure_is_told_to_slow_down_then_too_fast(self):
        self.assertEqual(_fly([14, 10, 7, 4.8]), [None, 'slow_down', None, 'too_fast'])

    def test_speeding_up_again_is_told_to_slow_down_again(self):
        self.assertEqual(_fly([10, 7.6, 7.5, 7.5, 6.4], step=3.0), ['slow_down', None, 'speed_right', None, 'slow_down'])
        self.assertEqual(_fly([10, 20, 25, 10], step=3.0).count('slow_down'), 2)
        self.assertEqual(_fly([10, 20, 10, 20, 10], step=1.0).count('slow_down'), 1, 'never twice within 8 seconds')

    def test_too_fast_waits_while_slowing_then_says_when_speed_is_right(self):
        self.assertEqual(
            _fly([7, 4.5, 4.0, 4.4, 5.0, 5.9, 6.8, 7.0], step=2.0),
            ['slow_down', 'too_fast', None, None, None, None, 'speed_right', None],
        )

    def test_too_fast_repeats_when_nothing_changes(self):
        self.assertEqual(_fly([7, 4.5, 4.4, 4.3, 4.2, 4.1], step=2.0).count('too_fast'), 2)

    def test_slow_ship_and_hud_warning_are_left_alone(self):
        self.assertEqual(_fly([7, 4.5], can_overshoot=False), ['slow_down', None])
        self.assertEqual(_fly([7, 4.5], hud_warning=True), ['slow_down', None])


class FlightMonitorAdviceTests(unittest.TestCase):
    def test_low_desired_value_no_longer_means_already_slow(self):
        # Recorded on build b1e9c86c near Dromi 3 a. The value read 0.53 while the ship overshot.
        for lang, expected in (
            ('en', ['Slow down, 10 seconds at current speed', 'Too fast, 5 seconds at current speed']),
            ('ko', ['감속하세요, 현재 속도로 10초', '접근 과속, 현재 속도로 5초']),
        ):
            with self.subTest(lang=lang), use_language(lang):
                mon, spoken = FlightStateMonitor(), []
                for at, distance in enumerate(('144Ls', '98.0Ls', '69.0Ls', '45.0Ls'), start=1):
                    snap = HudTelemetrySnapshot(target_name='Mission', cruise_distance=distance, speed_text='9.83c',
                                                throttle_desired=0.5345, validated=True)
                    spoken += [text for text, _, _ in mon.update(snap, supercruise=True, docked=False, now_mono=float(at))]
                self.assertEqual(spoken, expected)


if __name__ == '__main__':
    unittest.main()
