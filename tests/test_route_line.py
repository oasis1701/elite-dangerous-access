"""Left Alt + R reads only the route between stars, and a targeted ship is not the destination."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from elite_access.runtime.hotkeys import HotkeysMixin
from native.scaleform.models import HudTelemetrySnapshot

ROUTE = {'Route': [
    {'StarSystem': name, 'SystemAddress': address, 'StarPos': [address, 0.0, 0.0], 'StarClass': 'L'}
    for address, name in enumerate(('Sharur', 'Tarnkappe', 'Wolfsegen', 'Dromi', 'Matet'), start=11)
]}


class RouteLineTests(unittest.TestCase):
    def _press(self, route):
        values = {'location.system': 'Sharur', 'vehicle.docked': True}
        spoken = []
        ship = HotkeysMixin()
        ship.provider = ship.controller = None
        ship._read_valid_state = values.get
        ship._recent_destination_name = lambda: 'Battuta Station'
        ship.engine = SimpleNamespace(
            companion_snapshot=lambda _name: route, make_message=lambda text, *_a, **_k: text)
        ship.deliver, ship.record = spoken.extend, lambda *_a: None
        with use_language('en'):
            ship._handle_route_status_hotkey()
        return spoken[-1]

    def test_the_route_and_its_end_come_first(self):
        self.assertEqual(
            self._press(ROUTE),
            'Current system Sharur, Route to Matet, 4 jumps, next jump Tarnkappe, class L, not scoopable, Docked')

    def test_a_station_at_the_end_of_the_route_is_named(self):
        for name, said in (('Jerry Garcia - Bob Weir', 'Jerry Garcia - Bob Weir in Matet'), ('', 'a place in Matet, name not known')):
            with self.subTest(name=name):
                self.assertEqual(
                    self._press({**ROUTE, 'End': {'SystemAddress': 15, 'Name': name}}),
                    f'Current system Sharur, Route to {said}, 4 jumps, next jump Tarnkappe, class L, not scoopable, Docked')
        # An end in another system than the last one is from an older route.
        self.assertIn('Route to Matet, 4 jumps', self._press({**ROUTE, 'End': {'SystemAddress': 14, 'Name': 'Battuta Station'}}))

    def test_without_a_route_the_destination_is_not_named(self):
        self.assertEqual(self._press(None), 'Current system Sharur, No route plotted, Docked')


class ShipDistanceTests(unittest.TestCase):
    def _fly(self, ship_targeted):
        monitor, keys = FlightStateMonitor(), []
        for i, distance in enumerate(('0.05Ls', '0.09Ls', '0.14Ls', '0.20Ls')):
            snap = HudTelemetrySnapshot(target_name='Eagle', target_distance=distance, speed_text='30.0Mm/s')
            keys += [key for _t, _p, key in monitor.update(
                snap, supercruise=True, docked=False, ship_targeted=ship_targeted, now_mono=100.0 + i)]
        return keys

    def test_a_targeted_ship_flying_away_is_not_the_destination(self):
        self.assertNotIn('flight:sc_receding', self._fly(True))
        self.assertIn('flight:sc_receding', self._fly(False))


if __name__ == '__main__':
    unittest.main()
