"""One short line says what the beacon points at whenever that changes."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from elite_access.destination import Destination
from elite_access.i18n import use_language
from elite_access.runtime.beacon_line import BeaconLineMixin

WOLFSEGEN = Destination('Wolfsegen', True, 4.18)
TARNKAPPE = Destination('Tarnkappe', True, 5.46)
PORT = Destination('Archias Port')


class _Ship(BeaconLineMixin):
    def __init__(self, destination=WOLFSEGEN):
        self.destination, self.now, self.spoken = destination, 100.0, []
        self.states = {'context.vehicle': 'ship', 'location.system': 'Dimery', 'navigation.gui_focus': 0}
        self.engine = SimpleNamespace(make_message=lambda text, priority, key, scope: (text, priority))
        self.spatial_beacon = SimpleNamespace(enabled=True)
        self.controller = SimpleNamespace(verbosity='normal')
        self.provider = None
        self._cached_flight_flags = {}
        self.point('compass')

    def _read_valid_state(self, state_id):
        return self.states.get(state_id)

    def _is_in_game_cockpit(self):
        return True

    def _is_game_foreground(self):
        return True

    def deliver(self, messages):
        self.spoken += [text for text, _priority in messages]

    def record(self, *_args):
        pass

    def point(self, source, **flags):
        self._latest_raw_compass_snap = SimpleNamespace(active=source is not None, source=source, target_name=None)
        self._cached_flight_flags.update(flags)

    def fly(self, seconds):
        """Let time pass and return what was said."""
        self.spoken = []
        with use_language('en'), patch('elite_access.runtime.beacon_line.current_destination',
                                       lambda _w: (self.destination, True)):
            for _ in range(round(seconds * 10)):
                self.now += 0.1
                self._latest_scoop_reference = (self._latest_raw_compass_snap, self.now)
                self._poll_beacon_line(self.now)
        return self.spoken


class BeaconLineTests(unittest.TestCase):
    def test_target_and_back_with_one_line_for_each_change(self):
        ship = _Ship()
        self.assertEqual(ship.fly(3), ['Beacon on next jump, Wolfsegen'])
        self.assertEqual(ship.fly(30), [])
        ship.point('radar_target', target_known=True)
        self.assertEqual(ship.fly(30), ['Beacon on target'])
        ship.point('compass')
        self.assertEqual(ship.fly(3), ['Beacon on next jump, Wolfsegen'])

    def test_a_short_glitch_is_not_spoken(self):
        ship = _Ship()
        ship.fly(3)
        ship.point('radar_target', target_known=True)
        self.assertEqual(ship.fly(0.5), [])
        ship.point('compass')
        self.assertEqual(ship.fly(5), [])

    def test_a_target_without_a_name_yet_may_turn_out_to_be_the_destination(self):
        ship = _Ship(PORT)
        self.assertEqual(ship.fly(3), ['Beacon on Archias Port'])
        ship.point('radar_target', target_known=False)
        self.assertEqual(ship.fly(2), [])
        ship.point('compass')
        self.assertEqual(ship.fly(5), [])

    def test_the_route_moves_on_after_a_jump(self):
        ship = _Ship()
        ship.fly(3)
        ship._cached_flight_flags['fsd_jump'] = True
        ship.point(None)
        self.assertEqual(ship.fly(15), [])
        ship._cached_flight_flags['fsd_jump'] = False
        ship.destination = Destination('Wolfsegen')  # the game still names the star the ship has reached
        ship.point('compass')
        self.assertEqual(ship.fly(1), [])
        ship.destination = TARNKAPPE
        self.assertEqual(ship.fly(5), ['Beacon on next jump, Tarnkappe'])

    def test_the_name_is_left_out_right_after_the_game_selected_the_next_jump(self):
        ship = _Ship(PORT)
        ship.fly(3)
        ship.destination, ship.states['navigation.next_jump_system'] = WOLFSEGEN, 'Wolfsegen'
        self.assertEqual(ship.fly(3), ['Beacon on next jump'])

    def test_a_detour_is_silent_and_path_clear_says_what_comes_next(self):
        ship = _Ship()
        ship.fly(3)
        ship._latest_enhanced_solution = SimpleNamespace(detour_active=True, detour_kind='hazard_star')
        ship.destination = TARNKAPPE
        self.assertEqual(ship.fly(10), [])
        ship._latest_enhanced_solution = SimpleNamespace(detour_active=False, detour_kind=None)
        with use_language('en'), patch('elite_access.runtime.beacon_line.current_destination',
                                       lambda _w: (ship.destination, True)):
            self.assertEqual(ship._path_clear_with_beacon('Path clear'),
                             'Path clear, beacon on next jump, Tarnkappe')
        self.assertEqual(ship.fly(5), [])

    def test_a_cleared_path_says_when_there_is_no_destination(self):
        ship = _Ship()
        ship.point(None)
        for destination, known, expected in ((None, True, 'Path clear, no destination'), (None, False, 'Path clear'), (PORT, True, 'Path clear')):
            with self.subTest(expected=expected, known=known), use_language('en'), patch(
                    'elite_access.runtime.beacon_line.current_destination', lambda _w: (destination, known)):
                self.assertEqual(ship._path_clear_with_beacon('Path clear'), expected)

    def test_nothing_is_said_in_a_panel_and_the_new_destination_afterwards(self):
        ship = _Ship()
        ship.fly(3)
        ship.states['navigation.gui_focus'] = 2
        ship.destination = PORT
        self.assertEqual(ship.fly(10), [])
        ship.states['navigation.gui_focus'] = 0
        self.assertEqual(ship.fly(3), ['Beacon on Archias Port'])

    def test_with_nothing_to_point_at_it_says_nothing(self):
        ship = _Ship()
        ship.point(None)
        self.assertEqual(ship.fly(10), [])

    def test_nothing_is_repeated_after_the_way_out_near_a_station(self):
        ship = _Ship(PORT)
        ship.fly(3)
        ship._escape_align_active, ship._escape_align_is_jump = True, False
        self.assertEqual(ship.fly(8), [])
        ship._escape_align_active = False
        self.assertEqual(ship.fly(5), [])

    def test_silent_with_the_beacon_off_while_docked_and_during_an_interdiction(self):
        ship = _Ship()
        ship.spatial_beacon.enabled = False
        self.assertEqual(ship.fly(3), [])
        ship.spatial_beacon.enabled = True
        for flag in ('docked', 'interdicted'):
            ship._cached_flight_flags = {flag: True}
            self.assertEqual(ship.fly(3), [])
        ship._cached_flight_flags = {}
        self.assertEqual(ship.fly(3), ['Beacon on next jump, Wolfsegen'])


if __name__ == '__main__':
    unittest.main()
