"""Supercruise Assist can be switched on without flying the ship, for example after an overshoot."""
from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.destination import build_destination_readout
from elite_access.i18n import use_language
from elite_access.runtime.assist_line import AssistLineMixin
from native.as3_catalog import BUILD_ID
from native.scaleform.hud import ship_computer
from native.scaleform.models import HudTelemetrySnapshot


class _Ship(AssistLineMixin):
    def __init__(self):
        self.now, self.spoken, self.target, self.read_at = 100.0, [], -1, 0.0
        self.states = {'flight.supercruise': True, 'flight.supercruise_assist': False, 'location.system': 'Matet'}
        self.engine = SimpleNamespace(make_message=lambda text, *_a, **_k: text, companion_snapshot=lambda _n: None)
        self.controller = SimpleNamespace(verbosity='normal')
        self.prompt = None
        self.provider = SimpleNamespace(latest_ship_computer_snapshot=lambda max_age_s: SimpleNamespace(drive_prompt=self.prompt))

    def _is_in_game_cockpit(self):
        return True

    def _read_valid_state(self, state_id):
        return self.states.get(state_id)

    def _latest_ship_state_snapshot(self):
        assist = None if self.seen is None else SimpleNamespace(supercruise_assist_target=self.seen)
        return SimpleNamespace(assist=assist, nav_target=None, captured_mono=self.read_at)

    seen = -1

    def deliver(self, messages):
        self.spoken += messages

    def fly(self, seconds, *, flying=None, target=None, supercruise=None):
        """Change what the game holds and let time pass. The ship is read once a second, the flags at once."""
        if flying is not None:
            self.states['flight.supercruise_assist'] = flying
        if supercruise is not None:
            self.states['flight.supercruise'] = supercruise
        if target is not None:
            self.target = target
        self.spoken = []
        with use_language('en'):
            for _ in range(round(seconds * 10)):
                self.now += 0.1
                if self.now - self.read_at >= 1.0 and self.seen is not None:
                    self.seen, self.read_at = self.target, self.now
                self._poll_assist_line(self.now)
        return self.spoken


class AssistLineTests(unittest.TestCase):
    def test_the_recorded_overshoot(self):
        ship = _Ship()
        self.assertEqual(ship.fly(3), [])
        self.assertEqual(ship.fly(6, target=12012), ['Supercruise Assist waiting'])
        self.assertEqual(ship.fly(10, flying=True), ['Supercruise Assist active'])
        self.assertEqual(ship.fly(100, flying=False), ['Supercruise Assist waiting'])
        self.assertEqual(ship.fly(60, flying=True), ['Supercruise Assist active'])
        self.assertEqual(ship.fly(5, flying=False, target=-1, supercruise=False), ['Supercruise Assist off'])

    def test_switched_off_in_the_panel_never_says_waiting(self):
        for part in range(10):  # wherever the change falls between two readings of the ship
            ship = _Ship()
            ship.fly(3)
            ship.fly(5, flying=True, target=12012)
            ship.fly(part / 10)
            self.assertEqual(ship.fly(6, flying=False, target=-1), ['Supercruise Assist off'])

    def test_switched_on_while_lined_up_says_only_active(self):
        ship = _Ship()
        ship.fly(3)
        self.assertEqual(ship.fly(0.5, target=12012) + ship.fly(5, flying=True), ['Supercruise Assist active'])

    def test_a_game_version_without_the_reading_goes_by_the_flag(self):
        ship = _Ship()
        ship.seen = None
        ship.fly(3)
        self.assertEqual(ship.fly(3, flying=True), ['Supercruise Assist active'])
        self.assertEqual(ship.fly(6, flying=False), ['Supercruise Assist off'])

    ALIGN, SIGHT = 'Align with target destination', 'Move to obtain line of sight to target'

    def test_the_reason_on_the_screen_is_said_with_it(self):
        ship = _Ship()
        ship.fly(3)
        ship.prompt = self.ALIGN
        self.assertEqual(ship.fly(20, target=12012), ['Supercruise Assist waiting, align with target destination'])
        ship.prompt = 'Supercruise assist active'
        self.assertEqual(ship.fly(20, flying=True), ['Supercruise Assist active'])
        ship.prompt = self.SIGHT
        self.assertEqual(ship.fly(20, flying=False), ['Supercruise Assist waiting, move to obtain line of sight to target'])

    def test_a_reason_that_comes_late_or_changes_is_said_once(self):
        ship = _Ship()
        ship.fly(3)
        self.assertEqual(ship.fly(6, target=12012), ['Supercruise Assist waiting'])
        ship.prompt = self.SIGHT
        self.assertEqual(ship.fly(10), ['Supercruise Assist waiting, move to obtain line of sight to target'])
        ship.prompt = None  # the window was left, and nothing is read
        self.assertEqual(ship.fly(5), [])
        ship.prompt = self.SIGHT
        self.assertEqual(ship.fly(5), [])
        ship.prompt = self.ALIGN
        self.assertEqual(ship.fly(0.5), [])
        self.assertEqual(ship.fly(5), ['Supercruise Assist waiting, align with target destination'])

    def test_what_the_screen_says_of_a_jump_is_no_reason(self):
        ship = _Ship()
        ship.fly(3)
        ship.prompt, ship.states['flight.fsd_charging'] = 'Charging', True
        self.assertEqual(ship.fly(6, target=12012), ['Supercruise Assist waiting'])

    def test_left_alt_d_gives_the_reason(self):
        ship = _Ship()
        ship.seen, ship.prompt = 12012, self.ALIGN
        with use_language('en'):
            text = build_destination_readout(ship, HudTelemetrySnapshot(cruise_name='Coelho Station', cruise_distance='30.2Ls', validated=True),
                                             supercruise=True, receding=False)
        self.assertTrue(text.endswith('Supercruise Assist waiting, align with target destination'), text)

    def test_left_alt_d_names_the_state(self):
        hud = HudTelemetrySnapshot(cruise_name='Coelho Station', cruise_distance='30.2Ls', validated=True)
        for flying, target, end in ((True, 12012, 'Supercruise Assist active'), (False, 12012, 'Supercruise Assist waiting'),
                                    (False, -1, '30.2 light seconds')):
            ship = _Ship()
            ship.states['flight.supercruise_assist'], ship.seen = flying, target
            with self.subTest(end=end), use_language('en'):
                text = build_destination_readout(ship, hud, supercruise=True, receding=False)
                self.assertTrue(text.endswith(end), text)


class PromptReadingTests(unittest.TestCase):
    def read(self, shown):
        refs = {(1, 'content'): {'as3': 2, 'own_visible': True}, (2, 'hyperspaceTimer'): {'as3': 3, 'own_visible': shown}}
        graph = mock.Mock(nodes={})
        graph.from_display.return_value = {'as3': 1}
        session = SimpleNamespace(game={'pid': 1234, 'creation': 133000000000000000, 'path': str(Path(__file__).resolve())},
                                  build_id=BUILD_ID, module_base=0x1000, begin=lambda *_a, **_k: None)
        with mock.patch.multiple(
                ship_computer, read_ui_scheduler_components=mock.Mock(return_value={'components': [0]}),
                _read_registered_resources_fast=mock.Mock(return_value={
                    'settled': True, 'manager': '0x10', 'resources': [{'resource': '0x100', 'node': '0x200'}]}),
                _read_resource_chain_fast=mock.Mock(return_value={'root': '0x300', 'root_owner_slot': '0x301'}),
                DiscoveryPacket=mock.Mock(return_value=graph), _cached_class_name=mock.Mock(return_value='CockpitInfoPanelApp'),
                _read_reference_fast=lambda _g, obj, field, _c: refs.get((obj['as3'], field)),
                _read_field_fast=mock.Mock(return_value=None),
                _read_text_ref=lambda _g, obj, field, _c: {(3, 'label'): 'Align with target destination'}.get((obj['as3'], field)),
                _finish_packet=mock.Mock(return_value={'validated': True, 'identity_and_file_verified_at_end': True})):
            return ship_computer.read_ship_computer_hud(session, game=session.game)

    def test_the_prompt_is_read_while_it_shows(self):
        self.assertEqual(self.read(True).drive_prompt, 'Align with target destination')

    def test_an_old_prompt_that_is_hidden_is_not_read(self):
        found = self.read(False)
        self.assertIsNone(getattr(found, 'drive_prompt', None))


if __name__ == '__main__':
    unittest.main()
