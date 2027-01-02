"""Left Alt + Q moves the beacon between the target and the destination."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import time
import unittest
from unittest import mock

from elite_access.dashboard_input import DashboardKeyGate
from elite_access.i18n import use_language
from elite_access.protocol import Observation
from elite_access.runtime import beacon_switch
from elite_access.runtime.beacon_line import BeaconLineMixin
from elite_access.runtime.beacon_switch import BeaconSwitchMixin
from elite_access.runtime.object_tracking import ObjectTrackingMixin
from elite_access.runtime.radar_compass import RadarCompassMixin
from native.radar_bridge import RadarBlip, RadarSnapshot
from native.scaleform.models import CompassSnapshot
from native.surroundings import SpaceObject

COMPASS = CompassSnapshot(
    active=True, in_front=True, prev_dir=1, raw_x=0, raw_y=0, vector=(-1.0, 0.0, 0.0), azimuth_deg=-90.0,
    elevation_deg=0.0, off_axis_deg=90.0, aligned=False, validated=True, source='compass')
STATION = SpaceObject(('station', 1), 'station', 900.0, (1.0, 0.0, 0.0), name='Dimery Prospect', is_target=True)
PIRATE = SpaceObject(('ship', 2), 'ship', 1500.0, (1.0, 0.0, 0.0), model='Viper Mk III', affiliation='hostile_red', is_target=True)
CHUNK = SpaceObject(('chunk', 4), 'chunk', 42.0, (1.0, 0.0, 0.0), name='Rutile', is_target=True)
ROCK = SpaceObject(('rock', 3), 'rock', 800.0, (0.0, 0.0, 1.0), size_m=400.0)


def _scoop_panel(**changes):
    """The scoop panel with something to scoop while a destination is set, as ``read_compass_state`` gives it."""
    return replace(COMPASS, **{'source': 'cargo_scoop', 'azimuth_deg': 2.0, 'target_name': 'Rutile', 'destination': COMPASS, **changes})


class _Ship(ObjectTrackingMixin, BeaconLineMixin, BeaconSwitchMixin, RadarCompassMixin):
    def __init__(self, *objects, destination='Mawson Dock', **states):
        self.states = {'context.vehicle': 'ship', 'navigation.gui_focus': 0, 'flight.supercruise': False,
                       'location.system': 'Dromi', **states}
        self.engine = SimpleNamespace(make_message=lambda text, *_a, **_k: text)
        self.provider, self.spoken, self.dashboard_gate = None, [], None
        self.spatial_beacon, self.compass_align = mock.Mock(enabled=True), mock.Mock()
        self.combat_audio = self.post_jump_avoidance = None
        self._radar_samples = mock.Mock()
        self._manual_beacon_enabled, self._last_compass_snap = True, COMPASS
        self.destination, self.known = destination, True
        self.see(*objects)

    def see(self, *objects):
        target = next((o for o in objects if o.is_target), None)
        blip = RadarBlip(
            shape='cube', hollow=False, hardpoints=False, targeted=True, affiliation=target.affiliation or 'neutral_orange', x=0.5, y=0.0,
            z=0.0, rgba=(1.0, 0.1, 0.0, 1.0), distance_norm=0.5, clock=3, elevation='level') if target else None
        self.states['target.locked'] = target is not None and target.kind == 'ship'
        snap = RadarSnapshot(visible=True, blips=(blip,) if blip else (), targeted_position=(0.5, 0.0, 0.0) if target else None)
        object.__setattr__(snap, 'surroundings', objects)
        self._on_radar_sample(snap)
        self._refresh_flight_flags_cache()
        self._point_beacon_afresh()

    def _read_valid_state(self, state_id):
        return self.states.get(state_id)

    def _recent_destination_name(self):
        return self.destination

    def _is_in_game_cockpit(self):
        return True

    def _is_game_foreground(self):
        return True

    def deliver(self, messages):
        self.spoken += messages

    def record(self, source, kind, payload):
        """As strict as the real log, which stops the whole mod when something in it is not plain JSON."""
        Observation('build', 'session', 1, '2026-12-27T21:00:00+00:00', source, kind, payload)

    def source(self):
        return self._resolve_live_compass_snapshot(COMPASS).source

    def press(self):
        self._handle_beacon_switch_hotkey()
        return self.spoken[-1]

    def poll(self, later=0.0):
        self._poll_tracking(time.monotonic() + later)
        self._poll_beacon_choice(time.monotonic() + later)
        return self.source()


class BeaconSwitchTests(unittest.TestCase):
    def setUp(self):
        for cleanup in (use_language('en'), mock.patch.object(beacon_switch, 'current_destination', self.find),
                        mock.patch('elite_access.runtime.beacon_line.current_destination', self.find)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    @staticmethod
    def find(ship):
        name = ship.destination
        return (SimpleNamespace(name=name, other_system=name == 'Matet') if name else None), ship.known

    def test_the_station_just_left_and_the_destination(self):
        ship = _Ship(STATION)
        self.assertEqual(ship.source(), 'radar_target')
        self.assertEqual((ship.press(), ship.source()), ('Beacon on destination, Mawson Dock', 'compass'))
        self.assertEqual(ship.poll(60.0), 'compass')
        self.assertEqual((ship.press(), ship.source()), ('Beacon on target, Dimery Prospect', 'radar_target'))

    def test_the_next_jump_is_named_as_such(self):
        self.assertEqual(_Ship(STATION, destination='Matet').press(), 'Beacon on next jump, Matet')

    def test_a_new_target_takes_the_beacon_and_the_old_one_does_not(self):
        ship = _Ship(STATION)
        ship.press()
        ship.see(replace(STATION, distance_m=2000.0))
        self.assertEqual(ship.poll(), 'compass')
        ship.see(PIRATE)
        self.assertEqual(ship.poll(), 'radar_target')
        self.assertIsNone(ship._beacon_choice)

    def test_one_missed_reading_is_not_the_end_but_a_cleared_target_is(self):
        ship = _Ship(STATION)
        ship.press()
        ship.see()
        ship.poll()
        ship.see(STATION)
        self.assertEqual(ship.poll(1.0), 'compass')
        ship.see()
        ship.poll()
        ship.poll(2.0)
        self.assertIsNone(ship._beacon_choice)
        ship.see(STATION)  # picked again
        self.assertEqual(ship.source(), 'radar_target')

    def test_supercruise_and_docking_end_it(self):
        for state in ({'flight.supercruise': True}, {'vehicle.docked': True}):
            with self.subTest(state=state):
                ship = _Ship(STATION)
                ship.press()
                ship.states.update(state)
                ship._refresh_flight_flags_cache()
                ship.poll()
                self.assertIsNone(ship._beacon_choice)

    def test_a_hostile_ship_gives_no_chase_while_the_beacon_is_elsewhere(self):
        ship = _Ship(PIRATE, **{'controls.hardpoints': False, 'warning.danger': True})
        ship.see(PIRATE)
        self.assertTrue(ship._last_beacon_mode_decision.is_combat)
        ship.press()
        ship.see(PIRATE)
        self.assertEqual((ship.source(), ship._last_beacon_mode_decision.is_combat), ('compass', False))
        ship.states['controls.hardpoints'] = True
        ship.see(PIRATE)
        self.assertFalse(ship._last_beacon_mode_decision.allow_crosshair)
        self.assertEqual(ship.source(), 'compass')

    def test_a_tracked_object_counts_as_a_target(self):
        ship = _Ship(ROCK)
        ship._toggle_tracking(ROCK, (ROCK,))
        self.assertEqual(ship.source(), 'tracked')
        self.assertEqual((ship.press(), ship.source()), ('Beacon on destination, Mawson Dock', 'compass'))
        self.assertEqual(ship.poll(3.0), 'compass')
        self.assertEqual((ship.press(), ship.source()), ('Beacon on tracked large rock', 'tracked'))

    def test_tracking_something_takes_the_beacon_back(self):
        ship = _Ship(STATION, ROCK)
        ship.press()
        ship._toggle_tracking(ROCK, (STATION, ROCK))
        self.assertEqual(ship.source(), 'tracked')

    def test_nothing_to_switch_to(self):
        self.assertEqual(_Ship().press(), 'No target, beacon stays on Mawson Dock')
        ship = _Ship(STATION, destination=None)
        self.assertEqual((ship.press(), ship.source()), ('No destination, beacon stays on target', 'radar_target'))
        ship.known = False
        self.assertEqual(ship.press(), "The destination can't be read, beacon stays on target")

    def test_when_it_can_not_be_switched(self):
        charging = _Ship(STATION, **{'flight.fsd_charging': True})
        self.assertEqual(charging.press(), 'FSD charging, beacon stays on Mawson Dock')
        self.assertEqual(_Ship(STATION, **{'vehicle.docked': True}).press(), 'The beacon rests until you take off')
        self.assertEqual(_Ship(STATION, **{'warning.interdicted': True}).press(), "The beacon can't be switched during an interdiction")
        ship = _Ship(STATION)
        ship.spatial_beacon.enabled = False
        self.assertEqual((ship.press(), ship._beacon_choice), ('Beacon is off', None))

    def test_a_choice_survives_the_charging(self):
        ship = _Ship(STATION)
        ship.press()
        ship.states['flight.fsd_charging'] = True
        ship._refresh_flight_flags_cache()
        self.assertEqual(ship.press(), 'FSD charging, beacon stays on Mawson Dock')
        ship.states['flight.fsd_charging'] = False
        ship._refresh_flight_flags_cache()
        self.assertEqual(ship.poll(), 'compass')

    def test_the_line_of_the_beacon_does_not_repeat_the_key(self):
        ship = _Ship(STATION)
        ship.press()
        monitor = ship._beacon_line_monitor()
        now = time.monotonic()
        self.assertIsNone(monitor.update(ship._beacon_subject(now), now))
        self.assertIsNone(monitor.update(ship._beacon_subject(now), now + 5.0))

    def test_the_destination_can_be_picked_while_the_scoop_panel_is_about_cargo(self):
        for out_of_view in (False, True):
            with self.subTest(out_of_view=out_of_view):
                ship = _Ship(CHUNK, **{'controls.cargo_scoop': True})
                ship._on_compass_sample(_scoop_panel(scoop_out_of_cone=out_of_view), from_callback=False)
                self.assertEqual(ship._latest_raw_compass_snap.source, 'cargo_scoop')
                self.assertEqual(ship.press(), 'Beacon on destination, Mawson Dock')
                ship._on_radar_sample(ship._latest_radar_snap)
                self.assertEqual(ship._latest_raw_compass_snap.source, 'compass')
                ship.press()
                self.assertEqual(ship._latest_raw_compass_snap.source, 'cargo_scoop')

    def test_tracked_cargo_keeps_the_beacon_when_the_target_leaves_the_view_of_the_scoop(self):
        for destination in (COMPASS, None):
            with self.subTest(destination=destination is not None):
                ship = _Ship(CHUNK, **{'controls.cargo_scoop': True})
                ship._toggle_tracking(CHUNK, (CHUNK,))
                ship._on_compass_sample(_scoop_panel(scoop_out_of_cone=True, destination=destination), from_callback=False)
                self.assertEqual(ship._latest_raw_compass_snap.source, 'tracked')
                ship._on_radar_sample(ship._latest_radar_snap)
                self.assertEqual(ship._latest_raw_compass_snap.source, 'tracked')

    def test_the_key(self):
        gate = DashboardKeyGate()
        self.assertTrue(gate.handle_key(ord('Q'), True, live_modifiers=(True, False, False), alt_sides=(True, False)))
        self.assertEqual(gate.commands.get_nowait(), 'hud:beacon_switch')


if __name__ == '__main__':
    unittest.main()
