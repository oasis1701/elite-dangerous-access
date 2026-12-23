"""The scoop panel's "Cargo acquired" message is spoken once per canister."""
from __future__ import annotations

import unittest

from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from native.scaleform.models import CompassSnapshot, HudTelemetrySnapshot


def _panel(message, *, active=False, name=None, distance=None) -> CompassSnapshot:
    return CompassSnapshot(
        active=active, in_front=active, prev_dir=1 if active else 0, validated=True, source='cargo_scoop',
        scoop_warning=message, target_name=name, target_distance=distance,
    )


class CargoAcquiredTests(unittest.TestCase):
    def _run(self, mon, panels, start=1.0, step=0.65):
        spoken = []
        for i, panel in enumerate(panels):
            alerts = mon.update(HudTelemetrySnapshot(speed_text='6', validated=True), supercruise=False, docked=False,
                                cargo_scoop=True, compass_snap=panel, now_mono=start + i * step)
            spoken += [text for text, _, key in alerts if key == 'flight:scoop_warning']
        return spoken

    def test_spoken_once_however_long_it_stays(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                self.assertEqual(self._run(FlightStateMonitor(), [_panel('Cargo acquired')] * 12), ['Cargo acquired'])

    def test_spoken_again_for_the_next_canister(self):
        mon = FlightStateMonitor()
        canister = _panel(None, active=True, name='Grain', distance='80m')
        self.assertEqual(
            self._run(mon, [_panel('Cargo acquired')] * 3 + [canister] * 2 + [_panel('Cargo acquired')] * 3),
            ['Cargo acquired', 'Cargo acquired'],
        )

    def test_a_lasting_warning_still_repeats(self):
        lined_up = _panel('ALIGN', active=True, name='Grain', distance='80m')
        self.assertEqual(self._run(FlightStateMonitor(), [lined_up] * 8), ['ALIGN', 'ALIGN'])


if __name__ == '__main__':
    unittest.main()
