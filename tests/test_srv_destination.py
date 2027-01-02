"""What the beacon is on in the SRV, on Left Alt+D and Left Alt+G, without any height."""
from __future__ import annotations

from dataclasses import replace
import unittest
from unittest import mock

from elite_access.destination import beacon_place_line
from elite_access.enhanced_beacon import format_turn_directive
from elite_access.i18n import use_language
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.srv.bearing import level_snapshot
from native.surroundings import SpaceObject
from test_beacon_switch import COMPASS
from test_srv_switches import TURRET, _Driver

POINTER = replace(COMPASS, source='location_pointer', target_name='Target', azimuth_deg=-55.0, side_only=True)
HOUSE = SpaceObject(('part', 5), 'building', 60.0, (0.0, 0.6, 0.8))


class _Worker(HotkeysMixin, _Driver):
    def _refresh_destination(self):
        return True

    def _hotkey_out_of_game_blocked(self):
        return False

    def _latest_ship_state_snapshot(self):
        return None

    def press_d(self, compass=COMPASS):
        self.dashboard, self.flight_monitor, self.ship_computer_monitor = None, None, None
        self._last_compass_snap = compass
        with mock.patch('elite_access.runtime.hotkeys.build_destination_readout', return_value='the old line') as old:
            self._handle_hud_hotkey('distance')
        self.asked_old = old.called
        return self.spoken[-1]


class DestinationTests(unittest.TestCase):
    def setUp(self):
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)

    def test_lines(self):
        self.assertEqual(beacon_place_line('Defence Turret', '240 m', -20.0, False), 'Defence Turret, 240 m')
        self.assertEqual(beacon_place_line('Waypoint', None, -20.0, False), 'Waypoint, 20 degrees left, distance not known')
        self.assertEqual(beacon_place_line('Waypoint', None, 31.2, False), 'Waypoint, 31 degrees right, distance not known')
        self.assertEqual(beacon_place_line('Waypoint', None, 0.4, False), 'Waypoint, ahead, distance not known')
        self.assertEqual(beacon_place_line('Waypoint', None, -55.0, True), 'Waypoint, to the left, distance not known')
        self.assertEqual(beacon_place_line('Waypoint', None, 55.0, True), 'Waypoint, to the right, distance not known')
        self.assertEqual(beacon_place_line('Waypoint', None, 180.0, True), 'Waypoint, behind, distance not known')

    def test_a_target_is_named_as_in_the_list(self):
        self.assertEqual(_Worker(TURRET).press_d(), 'Defence Turret, 240 m')

    def test_a_tracked_object(self):
        worker = _Worker(HOUSE)
        worker._toggle_tracking(HOUSE, (HOUSE,))
        self.assertEqual(worker.press_d(), 'Building, 60 m')

    def test_the_waypoint(self):
        self.assertEqual(_Worker().press_d(POINTER), 'Waypoint, to the left, distance not known')
        self.assertEqual(_Worker().press_d(replace(POINTER, azimuth_deg=0.0, side_only=False)), 'Waypoint, ahead, distance not known')

    def test_the_destination_of_the_navigation_panel_keeps_its_line(self):
        self.assertEqual(_Worker().press_d(), 'the old line')

    def test_the_ship_speaks_as_before(self):
        worker = _Worker(TURRET, vehicle='ship', **{'vehicle.landed': False})
        self.assertEqual(worker.press_d(), 'the old line')

    def test_no_pitch_in_the_srv(self):
        steep = replace(COMPASS, source='tracked', target_name='Building', azimuth_deg=-30.0, elevation_deg=40.0, off_axis_deg=48.0)
        self.assertIn('up', format_turn_directive(steep).casefold())
        said = format_turn_directive(level_snapshot(steep)).casefold()
        self.assertIn('30', said)
        self.assertNotIn('up', said)
        self.assertNotIn('pitch', said)
        level = level_snapshot(steep)
        self.assertEqual((level.elevation_deg, level.off_axis_deg, level.vector[2]), (0.0, 30.0, 0.0))
        self.assertIsNone(level_snapshot(None))

    def test_the_angle_key_gives_no_pitch_in_the_srv(self):
        high = replace(HOUSE, unit_ruf=(-0.4, 0.6, 0.69))
        worker = _Worker(high)
        worker._toggle_tracking(high, (high,))
        worker._human_input_probe = lambda: (False, 0)
        worker._handle_compass_angle_hotkey()
        self.assertIn('left', worker.spoken[-1])
        self.assertNotIn('up', worker.spoken[-1].casefold())
        worker = _Worker()
        worker._human_input_probe = lambda: (False, 0)
        worker._resolve_live_compass_snapshot = lambda *_a, **_k: POINTER
        worker._handle_compass_angle_hotkey()
        self.assertEqual(worker.spoken[-1], 'Waypoint, to the left, distance not known')


if __name__ == '__main__':
    unittest.main()
