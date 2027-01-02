"""The Supercruise drop prompt must be spoken from the HUD field the game really uses."""
from __future__ import annotations

import unittest

from elite_access.disengage_prompt import spoken_disengage_prompt
from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from native.scaleform.models import HudTelemetrySnapshot

PROMPT = 'Press [L CTRL]+[J] to disengage'
SPOKEN = 'Press Left Ctrl+J to disengage'


def _snap(distance: str, prompt: str | None = PROMPT, speed: str = '30.0km/s') -> HudTelemetrySnapshot:
    # Values recorded on build b1e9c86c while approaching Coelho Station by hand.
    return HudTelemetrySnapshot(
        speed_text=speed, target_name='Coelho Station', target_distance=distance,
        cruise_name='Coelho Station', cruise_distance=distance, cruise_speed=speed,
        cruise_alignment='Alignment', docking_info_text=prompt, validated=True,
    )


def _drop_lines(alerts) -> list[str]:
    keys = ('flight:safe_disengage', 'flight:sc_safe_zone_near')
    return [text for text, _, key in alerts if key in keys]


class SpokenPromptTests(unittest.TestCase):
    def test_key_names_are_readable(self):
        self.assertEqual(spoken_disengage_prompt(PROMPT), SPOKEN)
        self.assertEqual(spoken_disengage_prompt('PRESS [J] TO DISENGAGE'), 'PRESS J TO DISENGAGE')
        self.assertEqual(spoken_disengage_prompt('Press [R SHIFT]+[K]\nto disengage'), 'Press Right Shift+K to disengage')

    def test_other_text_is_ignored(self):
        for raw in (None, '', 'Alignment', 'Deploy landing gear', 'Supercruise assist disengaged', 'Press\0disengage'):
            with self.subTest(raw=raw):
                self.assertIsNone(spoken_disengage_prompt(raw))


class FlightMonitorPromptTests(unittest.TestCase):
    def _run(self, mon, snap, at, **kwargs):
        return _drop_lines(mon.update(snap, supercruise=kwargs.pop('supercruise', True), docked=False, now_mono=at, **kwargs))

    def test_prompt_is_spoken_once_and_replaces_not_ready(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                mon = FlightStateMonitor()
                self.assertEqual(self._run(mon, _snap('1.20Mm', None, '300km/s'), 1.0), [])
                self.assertEqual(self._run(mon, _snap('296km'), 2.0), [SPOKEN])
                self.assertEqual(self._run(mon, _snap('216km'), 3.0), [])

    def test_flicker_is_silent_but_a_new_pass_speaks_again(self):
        mon = FlightStateMonitor()
        self.assertEqual(self._run(mon, _snap('296km'), 1.0), [SPOKEN])
        self.assertNotIn(SPOKEN, self._run(mon, _snap('270km', None), 2.0))
        self.assertEqual(self._run(mon, _snap('245km'), 3.0), [])
        self._run(mon, _snap('250km', None), 4.0)
        self._run(mon, _snap('260km', None), 7.0)
        self.assertEqual(self._run(mon, _snap('240km'), 8.0), [SPOKEN])

    def test_supercruise_assist_and_normal_space_stay_silent(self):
        mon = FlightStateMonitor()
        self._run(mon, _snap('1.32Mm', None, '190km/s'), 1.0, supercruise_assist=True)
        self.assertEqual(self._run(mon, _snap('21.4km'), 2.0, supercruise_assist=True), [])
        self.assertEqual(self._run(FlightStateMonitor(), _snap('8.84km'), 1.0, supercruise=False), [])

    def test_prompt_is_spoken_when_assist_is_cancelled_in_range(self):
        mon = FlightStateMonitor()
        self.assertEqual(self._run(mon, _snap('800km'), 1.0, supercruise_assist=True), [])
        self.assertEqual(self._run(mon, _snap('770km'), 2.0), [SPOKEN])


if __name__ == '__main__':
    unittest.main()
