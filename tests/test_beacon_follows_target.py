"""The beacon follows whatever the player targets, and goes back to the destination afterwards."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from elite_access.runtime.radar_compass import RadarCompassMixin
from elite_access.ui import UIProvider
from native.radar_bridge import RadarBlip, RadarSnapshot
from native.scaleform.models import CompassSnapshot

DESTINATION = CompassSnapshot(
    active=True, in_front=True, prev_dir=1, raw_x=0, raw_y=0, vector=(-1.0, 0.0, 0.0), azimuth_deg=-90.0,
    elevation_deg=0.0, off_axis_deg=90.0, aligned=False, validated=True, source='compass',
)


class _Hud(UIProvider):
    def __init__(self):
        self.hud, self.topic = None, 'summary'

    def latest_hud_snapshot(self, *, max_age_s=2.0, topic=None):
        return self.hud if topic in (None, self.topic) else None

    def latest_native_status_dict(self, *, max_age_s=6.0):
        return None


class _Ship(RadarCompassMixin):
    def __init__(self, **flags):
        self.provider, self.engine = _Hud(), SimpleNamespace()
        self.states = {'location.station': None, **flags}
        self._manual_beacon_enabled = True
        self.spatial_beacon, self.compass_align = Mock(), Mock()
        self.combat_audio = self.post_jump_avoidance = None
        self._radar_samples = Mock()
        self.destination = 'Wolfsegen'
        self.scan(None)

    def _read_valid_state(self, state_id):
        return self.states.get(state_id)

    def _recent_destination_name(self):
        return self.destination

    def scan(self, name, affiliation='neutral_orange', *, ship=False):
        """One reading of the scanner, with the named object targeted on the right."""
        self.states['target.locked'] = ship
        self._aim(name, affiliation)
        return self.spatial_beacon.update_compass.call_args[0][0].source if (
            self.spatial_beacon.update_compass.call_args) else None

    def _aim(self, name, affiliation):
        self.provider.hud = SimpleNamespace(target_name=name, target_distance=None, cruise_name=None)
        blip = RadarBlip(
            shape='cube', hollow=False, hardpoints=False, targeted=True, affiliation=affiliation, x=0.5, y=0.0, z=0.0,
            rgba=(1.0, 0.118, 0.0, 1.0), distance_norm=0.5, clock=3, elevation='level',
        )
        snap = RadarSnapshot(
            visible=True, blips=(blip,) if name else (), targeted_position=(0.5, 0.0, 0.0) if name else None,
        )
        self._last_compass_snap = DESTINATION
        self._on_radar_sample(snap)
        self._refresh_flight_flags_cache()
        self._on_radar_sample(snap)

    def choice(self, **kwargs):
        return self._resolve_live_compass_snapshot(DESTINATION, **kwargs).source


class BeaconFollowsTargetTests(unittest.TestCase):
    def test_a_pirate_that_has_not_attacked_takes_the_beacon_and_gives_it_back(self):
        ship = _Ship()
        self.assertEqual(ship.scan('Pirate Cobra', ship=True), 'radar_target')
        # The radar reading alone switches it back, without waiting for the next compass reading.
        self.assertEqual(ship.scan(None), 'compass')

    def test_objects_that_are_not_ships_count_too(self):
        for name, colour in (('Mawson Dock', 'neutral_orange'), ('High Energy FSD Wake', 'object_white'),
                             ('Unknown signal', 'unresolved')):
            with self.subTest(name=name):
                self.assertEqual(_Ship().scan(name, colour), 'radar_target')

    def test_a_ship_nobody_picked_never_takes_the_beacon(self):
        nothing = replace(DESTINATION, active=False)
        for colour in ('hostile_red', 'armed_orange', 'neutral_orange'):
            for hardpoints in (True, False):
                with self.subTest(colour=colour, hardpoints=hardpoints):
                    ship = _Ship(**{'controls.hardpoints': hardpoints, 'warning.danger': True})
                    ship.scan(None, colour)
                    blip = RadarBlip(
                        shape='pyramid', hollow=False, hardpoints=True, targeted=False, affiliation=colour, x=0.5, y=0.0, z=0.0,
                        rgba=(1.0, 0.0, 0.0, 1.0), distance_norm=0.5, clock=3, elevation='level')
                    ship._on_radar_sample(RadarSnapshot(visible=True, blips=(blip,)))
                    ship._refresh_flight_flags_cache()
                    self.assertIs(ship._resolve_live_compass_snapshot(nothing), nothing)
                    self.assertEqual(ship.choice(), 'compass')

    def test_cues_about_the_destination_keep_the_destination(self):
        ship = _Ship()
        ship.scan('Pirate Cobra', ship=True)
        self.assertEqual(ship.choice(for_destination=True), 'compass')

    def test_a_target_that_is_the_destination_stays_on_the_compass(self):
        ship = _Ship()
        ship.destination = 'Mawson Dock'
        self.assertEqual(ship.scan('Mawson Dock'), 'compass')

    def test_a_station_still_targeted_after_undocking_takes_the_beacon(self):
        ship = _Ship(**{'vehicle.docked': True, 'location.station': 'Dimery Prospect'})
        ship._refresh_flight_flags_cache()
        ship.states.update({'vehicle.docked': False, 'location.station': None})
        self.assertEqual(ship.scan('Dimery Prospect'), 'radar_target')
        self.assertEqual(ship.scan(None), 'compass')

    def test_a_charging_drive_leads_to_the_destination_even_with_a_hostile_target(self):
        ship = _Ship(**{'flight.fsd_charging': True})
        self.assertEqual(ship.scan('Pirate Cobra', 'hostile_red', ship=True), 'compass')

    def test_charging_gives_the_help_for_travelling_and_a_cancelled_charge_the_fight_back(self):
        ship = _Ship(**{'flight.fsd_charging': True, 'warning.danger': True})
        ship.scan('Pirate Cobra', 'hostile_red', ship=True)
        decision = ship._last_beacon_mode_decision
        self.assertEqual((decision.is_combat, decision.suppress_nav_whispers), (False, False))
        self.assertEqual(ship.compass_align.update_compass.call_args[0][0].source, 'compass')
        self.assertTrue(decision.allow_hostile_soundscape)

        ship.states['flight.fsd_charging'] = None  # unreadable for a moment
        self.assertEqual(ship.scan('Pirate Cobra', 'hostile_red', ship=True), 'compass')

        ship.states['flight.fsd_charging'] = False
        self.assertEqual(ship.scan('Pirate Cobra', 'hostile_red', ship=True), 'radar_target')
        self.assertTrue(ship._last_beacon_mode_decision.is_combat)
        self.assertIsNone(ship.compass_align.update_compass.call_args[0][0])

    def test_supercruise_follows_only_ships_and_an_interdiction_nothing(self):
        ship = _Ship(**{'flight.supercruise': True})
        ship.scan('Something')
        self.assertEqual(ship.choice(), 'compass')
        ship.scan('Pirate Cobra', ship=True)
        self.assertEqual(ship.choice(), 'radar_target')
        ship.states['warning.interdicted'] = True
        ship.scan('Pirate Cobra', ship=True)
        self.assertEqual(ship.choice(), 'compass')

    def test_a_target_is_never_named_after_the_destination(self):
        ship = _Ship()
        ship.scan('Pirate Cobra', ship=True)
        ship.provider.hud = SimpleNamespace(target_name='Wolfsegen', target_distance='4.18Ly', cruise_name='Wolfsegen')
        ship.states['target.pilot'] = 'Cathrid Trazile'
        self.assertEqual(ship._fresh_hud_target_meta(), ('Cathrid Trazile', None))


if __name__ == '__main__':
    unittest.main()
