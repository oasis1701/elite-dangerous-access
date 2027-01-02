"""Left Alt + N: the key, the beacon on flat ground and the lines on the way, with everything as the game reports it over a planet."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.dashboard_input import FLIGHT_HOTKEY_MAP
from elite_access.i18n import use_language
from elite_access.landing.square import Footing, LandingReading
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.runtime.landing import LandingMixin
from native.ground_reader import BUILD
from test_beacon_switch import PIRATE, ROCK, _Ship
from test_flat_ground import SQUARE, all_grids, terrace
from test_ground_map import level, pose
from test_srv_drive import Clock
from test_srv_switches import _Provider


class _Lander(LandingMixin, HotkeysMixin, _Ship):
    def __init__(self, clock, h=terrace, *objects, build=BUILD, **states):
        self.clock, self.h, self.left, self.scanner, self.silent = clock, h, [], objects, False
        self.docking_monitor, self.install = mock.Mock(), {'build_id': build}
        self._status_planet_radius_m, self._docking_pad_number, self.planetary_monitor = 385336.0, None, mock.Mock(sink_mps=None)
        super().__init__(*objects, **{'position.altitude': 50.0, 'controls.landing_gear': True, 'vehicle.landed': False, 'vehicle.docked': False, **states})
        self.provider = _Provider()
        self.left = all_grids(h)

    def _flight_mode(self):
        return self.states['flight.supercruise'], False, False

    def _hotkey_out_of_game_blocked(self):
        return False

    def _refresh_owner_after_blocking_call(self):
        return True

    def _landing_aside(self, work):
        work()

    def sync(self, screen=False):
        self._sync_landing_monitoring(vehicle_ctx=self.states['context.vehicle'], open_screen=screen)
        return self.provider.on.get('ship', False)

    def be(self, x, z, up=50.0, *, times=1, screen=False, footing=None):
        before = len(self.spoken)
        for _ in range(times):
            self.clock.now += 0.2
            self.states['navigation.gui_focus'] = int(screen)
            if self.scanner is not None:
                self.see(*self.scanner)
            if self.sync(screen) and not self.silent:
                at = pose(x, z, h=self.h, up=up)
                again = self._on_landing_sample(LandingReading(at, at.right, at.nose, SQUARE, footing, ()), tuple(self.left))
                self.left = all_grids(self.h) if again else []
            self._refresh_flight_flags_cache()
            self._poll_landing()
            self._poll_tracking()
        return self.spoken[before:]

    def look(self):
        self._handle_hud_hotkey('flat_ground')
        return self.be(0.0, 0.0, times=10)

    @property
    def beacon(self):
        return self._latest_raw_compass_snap


class LandingKeyTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock),
                        mock.patch('elite_access.runtime.beacon_line.current_destination', lambda ship: (None, False))):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def lander(self, *args, **more):
        lander = _Lander(self.clock, *args, **more)
        lander.be(0.0, 0.0, times=10)
        return lander

    def test_the_key(self):
        self.assertEqual(FLIGHT_HOTKEY_MAP['n'], 'flat_ground')

    def test_why_it_can_not_work(self):
        for states, text in (({'position.altitude': 900.0}, 'Too high, go below 500 meters'), ({'vehicle.landed': True}, 'Currently landed.'),
                             ({'flight.supercruise': True}, 'Not over open ground'), ({'position.altitude': None}, 'Not over open ground'),
                             ({'context.vehicle': 'on_foot'}, 'Only in the ship')):
            lander = self.lander(**states)
            lander._handle_hud_hotkey('flat_ground')
            self.assertEqual(lander.spoken[-1:], [text])
        lander = self.lander(build='ed5a8f8c')
        lander._handle_hud_hotkey('flat_ground')
        self.assertEqual(lander.spoken, ['Not supported on this game version'])

    def test_the_place_takes_the_beacon_and_is_named_once(self):
        lander = self.lander()
        said = lander.look()
        self.assertEqual(len(said), 1, said)
        self.assertRegex(said[0], '^Flat ground, [678][0-9] meters, ahead, ')
        self.assertEqual((lander.beacon.source, lander.beacon.active, lander.beacon.target_name), ('tracked', True, 'Flat ground'))
        self.assertGreater(lander.beacon.vector[1], 0.99)
        self.assertEqual(lander._beacon_subject(self.clock.now).key, lander._beacon_line_monitor().said)

    def test_with_the_gear_up_the_ground_is_read_from_the_press_on(self):
        lander = self.lander(**{'controls.landing_gear': False})
        self.assertFalse(lander.sync())
        self.assertRegex(' '.join(lander.look()), 'Flat ground, ')
        self.assertTrue(lander.sync())

    def test_a_switched_off_beacon_is_said(self):
        lander = self.lander()
        lander.spatial_beacon.enabled = False
        self.assertTrue(lander.look()[0].endswith(', the beacon is off'))

    def test_near_the_place_the_beacon_rests_and_speech_leads(self):
        lander = self.lander()
        lander.look()
        self.assertEqual(lander.be(60.0, 0.0), ['8 meters forward'])
        self.assertEqual((lander.beacon.source, lander.beacon.active), ('tracked', False))
        self.assertEqual(lander.be(68.0, 0.0), ['Over flat ground, sink with F'])

    def test_landing_ends_it_in_silence(self):
        lander = self.lander()
        lander.look()
        lander.be(72.0, 0.0)
        lander.states['vehicle.landed'] = True
        self.assertEqual(lander.be(72.0, 0.0, 2.0, times=3), [])
        self.assertIsNone(lander._tracked_object)
        self.assertFalse(lander._flat_guide.busy)

    def test_raising_the_gear_or_climbing_away_ends_it(self):
        for change in ({'controls.landing_gear': False}, {'position.altitude': 1500.0}):
            lander = self.lander()
            lander.look()
            lander.states.update(change)
            self.assertEqual(lander.be(0.0, 0.0, times=3), ['Tracking stopped'])
            self.assertFalse(lander._flat_guide.busy)

    def test_a_missing_reading_of_the_files_ends_nothing(self):
        lander = self.lander()
        lander.look()
        lander.states.update({'position.altitude': None, 'controls.landing_gear': None, 'vehicle.landed': None})
        self.assertEqual(lander.be(0.0, 0.0, times=2), [])
        self.assertIsNotNone(lander._tracked_object)

    def test_another_choice_takes_the_beacon(self):
        lander = self.lander()
        lander.look()
        lander.scanner = (PIRATE,)
        lander.be(0.0, 0.0, times=2)
        self.assertEqual(lander.beacon.source, 'radar_target')
        self.assertFalse(lander._flat_guide.busy)
        self.assertEqual(lander.be(72.0, 0.0, times=3), [])
        lander = self.lander()
        lander.look()
        lander._toggle_tracking(ROCK, (ROCK,))
        lander.scanner = (ROCK,)
        lander.be(0.0, 0.0, times=2)
        self.assertEqual(lander._tracked_object.key, ROCK.key)
        self.assertFalse(lander._flat_guide.busy)

    def test_a_panel_or_another_window_pauses_it(self):
        lander = self.lander()
        lander.look()
        self.assertEqual(lander.be(0.0, 0.0, times=30, screen=True), [])
        lander._point_beacon_afresh()
        self.assertEqual((lander.beacon.source, lander.beacon.active), ('tracked', False))
        lander.be(0.0, 0.0, times=2)
        self.assertTrue(lander.beacon.active)

    def test_it_needs_no_scanner(self):
        lander = self.lander()
        lander.look()
        lander._latest_radar_snap = None
        lander._last_surroundings = (None, 0.0)
        self.assertEqual([lander._poll_tracking(self.clock.now + n) for n in range(9)], [None] * 9)
        self.assertIsNotNone(lander._tracked_object)
        self.assertRegex(lander._ground_place_line(), '^[678][0-9] m, ahead, tracked flat ground$')

    def test_the_switch_key_near_the_place(self):
        """The beacon rests there, but the ground is still what the pilot picked."""
        for found, first in ((SimpleNamespace(name='Mawson Dock', other_system=False), 'Beacon on destination, Mawson Dock'),
                             (None, 'No destination, beacon stays on tracked flat ground')):
            with mock.patch('elite_access.runtime.beacon_line.current_destination', lambda ship: (found, True)), \
                    mock.patch('elite_access.runtime.beacon_switch.current_destination', lambda ship: (found, True)):
                lander = self.lander()
                lander.look()
                lander.be(60.0, 0.0)
                self.assertFalse(lander.beacon.active)
                self.assertEqual(lander.press(), first)
                if found is not None:
                    self.assertEqual(lander.beacon.source, 'compass')
                    self.assertEqual(lander.press(), 'Beacon on tracked flat ground')
                    self.assertEqual(lander.beacon.source, 'tracked')

    def test_the_angle_key_near_the_place_says_where_it_is(self):
        lander = self.lander()
        lander.look()
        x, _y, z = lander._flat_guide._ground.view().to_grid.point(lander._flat_guide.place.position)
        lander.be(x - 15.0, z, times=3)
        lander._point_beacon_afresh()
        self.assertFalse(lander.beacon.active)
        self.assertRegex(lander._resting_ground_line(lander.beacon), 'tracked flat ground$')
        lander.be(x - 60.0, z, times=3)
        lander._point_beacon_afresh()
        self.assertIsNone(lander._resting_ground_line(lander.beacon))

    def test_a_search_of_the_mod_ends_when_the_pilot_stops(self):
        lander = self.lander()
        lander.look()
        lander._landing_aside = lambda _work: None
        lander._flat_guide._aside = lambda _work: None
        lander._flat_guide._ask_again(self.clock.now)
        lander._handle_object_hotkey('object_track')
        lander.be(0.0, 0.0, times=10)
        self.assertIsNone(lander._tracked_object)
        self.assertFalse(lander._flat_guide is not None and lander._flat_guide.asking)

    def test_home_stops_it_although_a_rock_was_chosen_before(self):
        lander = self.lander(terrace, ROCK)
        lander._handle_object_hotkey('object_next')
        lander.look()
        lander._handle_object_hotkey('object_track')
        self.assertEqual(lander.spoken[-1], 'Tracking stopped')

    def test_a_rock_chosen_on_the_way_can_be_tracked(self):
        lander = self.lander(terrace, ROCK)
        lander.look()
        lander._handle_object_hotkey('object_next')
        lander._handle_object_hotkey('object_track')
        self.assertEqual(lander._tracked_object.key, ROCK.key)

    def test_a_beacon_that_pauses_says_why(self):
        for height, text in ((620.0, 'Too high, beacon for the flat ground paused'), (50.0, "The ground can't be read, beacon for the flat ground paused")):
            lander = self.lander()
            lander.look()
            lander.states['position.altitude'] = height
            lander.silent = True
            self.assertEqual(lander.be(0.0, 0.0, times=60), [text])
            lander.silent, lander.states['position.altitude'] = False, 50.0
            lander.be(0.0, 0.0, times=3)
            self.assertTrue(lander.beacon.active)

    def test_an_old_target_that_the_scanner_finds_again_changes_nothing(self):
        lander = self.lander(terrace, PIRATE)
        lander.scanner = None
        lander._latest_radar_snap, lander._last_surroundings = None, (None, 0.0)
        lander.look()
        lander.scanner = (PIRATE,)
        lander.be(0.0, 0.0, times=5)
        self.assertEqual(lander._tracked_object.key[0], 'ground')

    def test_each_reading_moves_the_beacon(self):
        lander = self.lander()
        lander.look()
        lander.scanner = None
        ahead = lander.beacon.target_distance
        lander.be(20.0, -30.0, times=1)
        self.assertLess(lander.beacon.vector[0], -0.3)  # the place is to the left now
        self.assertNotEqual(lander.beacon.target_distance, ahead)

    def test_end_and_home(self):
        lander = self.lander()
        lander.look()
        lander._handle_object_hotkey('object_where')
        self.assertRegex(lander.spoken[-1], '^[678][0-9] m, ahead, tracked flat ground$')
        lander._handle_object_hotkey('object_track')
        self.assertEqual(lander.spoken[-1], 'Tracking stopped')
        self.assertEqual(lander.be(72.0, 0.0, times=3), [])

    def test_the_next_place_is_tracked_as_a_new_one(self):
        lander = self.lander()
        lander.look()
        first = lander._tracked_object.key
        self.assertRegex(lander.look()[0], '^Flat ground, ')
        self.assertNotEqual(lander._tracked_object.key, first)

    def test_when_the_ground_is_read(self):
        self.assertTrue(self.lander().sync())
        for states in ({'controls.landing_gear': False}, {'vehicle.landed': True}, {'flight.supercruise': True}, {'context.vehicle': 'srv'}, {'position.altitude': 900.0}):
            self.assertFalse(self.lander(**states).sync(), states)
        self.assertFalse(self.lander().sync(screen=True))
        lander = self.lander()
        lander._docking_granted_active = True
        self.assertFalse(lander.sync())

    def test_the_slope_for_the_key_and_the_notes(self):
        lander = self.lander()
        self.assertIsNone(lander._ground_slope())
        self.assertTrue(lander._ground_too_steep())  # nobody knows yet, and the notes would promise too much
        lander.be(0.0, 0.0, footing=Footing(9.0, 5.0, True))
        self.assertEqual((lander._ground_slope(), lander._ground_too_steep()), (9.0, False))
        lander.be(0.0, 0.0, footing=Footing(14.0, 5.0, True))
        self.assertEqual((lander._ground_slope(), lander._ground_too_steep()), (14.0, True))
        self.clock.now += 5.0
        self.assertIsNone(lander._ground_slope())

    def test_on_other_versions_the_notes_stay_as_they_were(self):
        lander = _Lander(self.clock)
        self.assertFalse(lander._ground_too_steep())
        lander.sync()
        lander._on_landing_sample(None, ())
        self.assertFalse(lander._ground_too_steep())


if __name__ == '__main__':
    unittest.main()
