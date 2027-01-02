"""The keys say that something could not be read, and not that there is nothing."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import time
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.dashboard import ShipDashboard
from elite_access.docking_monitor import ManualDockingMonitor
from elite_access.i18n import use_language
from elite_access.radar_readouts import RADAR_UNREAD, format_hostile_status_readout, format_star_status_readout
from elite_access.planetary_monitor import PlanetaryFlightMonitor
from elite_access.runtime.glide_start import GlideStartMixin
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.ship_computer_monitor import ShipComputerMonitor
from elite_access.star_avoidance import StarAvoidanceAdvisor
from elite_access.ui import UIProvider
from native.data_flow.datastore_views import parse_inventory_modules_view
from native.data_flow.models import CargoItemView, DataFlowSnapshot
from native.radar_bridge import RadarSnapshot
from native.scaleform.models import OrbitalHudSnapshot


class _Ship(HotkeysMixin):
    """A provider without a running thread answers every request with None, like one whose reads fail."""

    def __init__(self, **states):
        self.states, self.said, self.state = {'context.vehicle': 'ship', **states}, [], {}
        self.engine = SimpleNamespace(make_message=lambda text, *_a, **_k: text)
        self.provider = UIProvider(Path('C:/synthetic'), host_check=lambda _ctx, _h: None)
        self.controller = self.bindings = self.alarm_settle = self._docking_pad_number = None
        self.ship_computer_monitor, self.star_avoidance = ShipComputerMonitor(), StarAvoidanceAdvisor()
        self.docking_monitor = ManualDockingMonitor()
        self._ship_computer_samples = SimpleNamespace(empty=lambda: True)
        self._sc_monitor_active = True
        self._docking_granted_active = self._radar_monitor_active = True

    def _read_valid_state(self, state_id):
        return self.states.get(state_id)

    def _refresh_owner_after_blocking_call(self):
        return True

    def _poll_ship_computer_monitor(self, **_kw):
        pass

    def _sync_latest_radar_from_provider(self, **_kw):
        pass

    def _resolve_live_compass_snapshot(self, snap, **_kw):
        return snap

    def _fresh_hud_target_meta(self, **_kw):
        return None, None

    def _human_input_probe(self):
        return False, 0

    def deliver(self, messages):
        self.said += messages

    def record(self, *_args):
        pass

    def press(self, topic):
        self.said = []
        self._handle_hud_hotkey(topic)
        return self.said[-1]


class UnreadAnswers(unittest.TestCase):
    def run(self, result=None):
        with use_language('en'):
            return super().run(result)

    def test_each_key_says_that_it_could_not_read(self):
        for topic, text in (
            ('compass_angle', "The compass can't be read right now"), ('objectives', "Objectives can't be read right now"),
            ('ship_messages', "Ship computer messages can't be read right now"), ('radar_status', RADAR_UNREAD[1]),
            ('docking_status', "Landing pad alignment can't be read right now"),
        ):
            with self.subTest(topic):
                self.assertIn(text, _Ship().press(topic))

    def test_a_reading_from_a_moment_ago_still_answers(self):
        ship = _Ship()
        ship.provider._last_sc_snapshot, ship.provider._last_sc_ns = SimpleNamespace(), time.monotonic_ns()
        self.assertEqual(ship.press('objectives'), 'No active objectives or tutorial prompts')
        self.assertEqual(ship.press('ship_messages'), 'No recent ship computer messages or live module faults')

    def test_a_scanner_that_is_off_is_not_called_unreadable(self):
        ship = _Ship()
        ship.provider._last_radar_snapshot, ship.provider._last_radar_ns = RadarSnapshot(visible=False), time.monotonic_ns()
        self.assertEqual(ship.press('radar_status'), '3D radar is currently inactive')
        ship = _Ship()
        ship._radar_monitor_active = False  # a panel is open, or the ship is docked
        self.assertEqual(ship.press('radar_status'), '3D radar is currently inactive')

    def test_star_and_hostile_keys_follow_the_same_rule(self):
        for reading, expected in ((True, RADAR_UNREAD[1]), (False, '3D radar is currently inactive')):
            for make in (format_star_status_readout, format_hostile_status_readout):
                self.assertEqual(make(None, unread=reading), expected)

    def test_outside_the_ship_the_cockpit_displays_are_not_called_unreadable(self):
        for vehicle in ('srv', 'on_foot'):
            ship = _Ship(**{'context.vehicle': vehicle})
            for topic in ('compass_angle', 'objectives', 'ship_messages'):
                self.assertNotIn("can't be read", ship.press(topic))

    def test_no_destination_is_still_said_when_the_compass_was_read(self):
        ship = _Ship()
        ship._resolve_live_compass_snapshot = lambda *_a, **_k: SimpleNamespace(active=False, source='compass', target_name='', to_record=dict)
        self.assertEqual(ship.press('compass_angle'), 'No destination selected')

    def test_the_dashboard_knows_an_empty_list_from_an_unread_one(self):
        gold = (CargoItemView(name='gold', localised_name='Gold', count=1),)

        def said(reads, used):
            view = None
            for items in reads:
                ship = SimpleNamespace(cargo=SimpleNamespace(used=used, capacity=784, mass_t=float(used)))
                view = parse_inventory_modules_view(None, None, None, ship_snapshot=ship, native_cargo_items=items, prev=view)
            engine = AccessibilityEngine()
            cargo = DataFlowSnapshot(inventory_modules=view).to_cargo_dict()
            engine.companion_snapshot = lambda name: cargo if name == 'Cargo' else None
            return next(i.value_text for i in ShipDashboard(engine)._build_category_items('cargo_missions') if i.id == 'cm.cargo')

        unread, empty = "the list can't be read right now", 'cargo hold empty'
        self.assertIn(unread, said([None], 700))
        self.assertIn(empty, said([()], 0))
        self.assertIn(empty, said([gold, ()], 1))  # just sold, and the tonnage is read less often than the list
        self.assertIn('Gold', said([gold, None], 700))  # one missed reading
        self.assertIn(unread, said([gold, None, None, None], 700))
        self.assertIn('Gold', said([None, None, None, gold], 1))


class OverOpenGround(unittest.TestCase):
    """Left Alt+L away from a landing pad. The readings are those of the landing on Matet 3 on 2026-12-26."""

    def _ship(self, *, gear=True, height=60.0, sink=3.2, radius=5_404_913.0, granted=False, supercruise=False, **shown):
        class Ship(GlideStartMixin, _Ship):
            pass
        ship = Ship(**{'position.altitude': height, 'controls.landing_gear': gear, 'flight.supercruise': supercruise})
        ship._docking_granted_active, ship._status_planet_radius_m, ship.planetary_monitor = granted, radius, PlanetaryFlightMonitor()
        ship.planetary_monitor._observed_descent_mps = sink
        ship.provider.request_orbital_snapshot = lambda timeout: None if shown.pop('unread', False) else OrbitalHudSnapshot(
            active=True, validated=True, altitude_text=f'{height:.0f}m', **{'landing_guide_shown': True, **shown})
        return ship

    def run(self, result=None):
        with use_language('en'):
            return super().run(result)

    def test_it_says_whether_the_ground_is_fit_for_landing(self):
        good = {'suitable_terrain': True, 'landing_locked': True}
        for shown, text in (
            ({**good, 'landing_guide_state': 1, 'landing_feedback': 'Alignment OK'}, 'Suitable terrain, Alignment OK, altitude 60 meters, sinking 3 meters per second'),
            ({**good, 'landing_guide_state': 4, 'landing_feedback': 'Slow Down', 'sink': 60.0}, 'Suitable terrain, Slow Down, altitude 60 meters, sinking 60 meters per second'),
            ({'suitable_terrain': True, 'sink': -2.0}, 'Suitable terrain, not aligned, altitude 60 meters, climbing 2 meters per second'),
            ({'landing_guide_state': 3, 'landing_feedback': 'Unsuitable Terrain', 'sink': 0.0}, 'Unsuitable Terrain, altitude 60 meters, holding height'),
            ({'landing_guide_shown': False, 'height': 219.0, 'sink': None}, 'Ground not checked yet, altitude 219 meters'),
            ({'unread': True}, "The landing display can't be read right now, altitude 60 meters, sinking 3 meters per second"),
            ({'gear': False}, 'Landing gear up, altitude 60 meters, sinking 3 meters per second'),
        ):
            with self.subTest(text):
                self.assertEqual(self._ship(**shown).press('docking_status'), text)

    def test_at_a_port_or_away_from_a_planet_it_still_reads_the_pad(self):
        for other in ({'granted': True}, {'radius': None}, {'height': 9e4, 'supercruise': True}):
            with self.subTest(other):
                self.assertIn('Landing pad alignment', self._ship(**other).press('docking_status'))


if __name__ == '__main__':
    unittest.main()
