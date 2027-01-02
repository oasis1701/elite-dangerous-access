"""Left Alt + D and G follow the destination, and Left Alt + T the selected target."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from elite_access.combat_survival_monitor import CombatSurvivalMonitor
from elite_access.destination import (
    Destination, build_destination_readout, current_destination, format_destination_readout, resolve_destination, same_place,
)
from elite_access.i18n import use_language
from elite_access.runtime.radar_compass import RadarCompassMixin
from elite_access.runtime.session_bootstrap import SessionBootstrapMixin
from native.scaleform.models import HudTelemetrySnapshot

ORNA, OTEGINE, SHARUR = 22962505665400, 5370319620984, 1733187048154
ROUTE = {'Route': [
    {'StarSystem': 'Orna', 'SystemAddress': ORNA, 'StarPos': [27.0, -28.5625, 47.34375]},
    {'StarSystem': 'Otegine', 'SystemAddress': OTEGINE, 'StarPos': [25.0625, -32.59375, 47.75]},
    {'StarSystem': 'Sharur', 'SystemAddress': SHARUR, 'StarPos': [18.3125, -36.5, 48.25]},
]}
# Recorded after undocking with a route plotted. The station was still the selected target.
STATION_TARGETED = HudTelemetrySnapshot(
    target_name='Fuzong Base', target_type='Orbis Starport', target_distance='5.97km', validated=True,
)


def _nav(address=OTEGINE, name='', locked=12029, count=85):
    return SimpleNamespace(locked_target_id=locked, target_name=name, body_address=address, system_target_count=count)


class ResolveDestinationTests(unittest.TestCase):
    def test_route_names_a_destination_that_memory_gives_only_as_an_address(self):
        dest = resolve_destination(_nav(), None, ROUTE, 'Orna')
        self.assertEqual((dest.name, dest.other_system), ('Otegine', True))
        self.assertAlmostEqual(dest.distance_ly, 4.49, places=2)

    def test_status_file_behind_the_game_never_names_the_old_destination(self):
        old = {'System': ORNA, 'Body': 40, 'Name': 'Fuzong Base'}
        self.assertEqual(resolve_destination(_nav(), old, ROUTE, 'Orna').name, 'Otegine')
        self.assertIsNone(resolve_destination(_nav(), old, None, 'Orna'))
        # A station in this system, and one whose name memory already knows.
        here = _nav(address=(40 << 55) | ORNA)
        self.assertEqual(resolve_destination(here, old, ROUTE, 'Orna'), Destination('Fuzong Base'))
        self.assertEqual(resolve_destination(_nav(address=0, name='Mawson Dock'), old, None, 'Orna').name, 'Mawson Dock')

    def test_cleared_destination_is_gone_before_the_status_file_catches_up(self):
        old = {'System': ORNA, 'Body': 40, 'Name': 'Fuzong Base'}
        self.assertIsNone(resolve_destination(_nav(locked=-1, address=0), old, ROUTE, 'Orna'))
        # Without a target list, memory cannot say that nothing is locked.
        self.assertEqual(resolve_destination(_nav(locked=-1, address=0, count=0), old, ROUTE, 'Orna').name, 'Fuzong Base')

    def test_the_next_jump_stays_when_the_station_target_is_cleared(self):
        # Recorded on 2026-12-31. The game locked the same system again by itself in supercruise, and the jump worked.
        nothing, jump = _nav(locked=-1, address=0), {'System': OTEGINE, 'Body': 0, 'Name': 'Otegine'}
        dest = resolve_destination(nothing, jump, ROUTE, 'Orna')
        self.assertEqual((dest.name, dest.other_system), ('Otegine', True))
        self.assertAlmostEqual(dest.distance_ly, 4.49, places=2)
        # The file still names the system for a moment after the route was cleared, and after the ship arrived there.
        for route, system in (({'Route': []}, 'Orna'), (None, 'Orna'), (ROUTE, 'Otegine')):
            with self.subTest(route=route, system=system):
                self.assertIsNone(resolve_destination(nothing, jump, route, system))

    def test_route_name_is_kept_while_the_current_system_is_unknown(self):
        self.assertEqual(resolve_destination(_nav(), None, ROUTE, None), Destination('Otegine'))

    def test_status_file_alone_works_and_arrival_is_not_a_next_jump(self):
        status = {'System': OTEGINE, 'Body': 0, 'Name': 'Otegine'}
        self.assertTrue(resolve_destination(None, status, ROUTE, 'Orna').other_system)
        self.assertEqual(resolve_destination(None, status, ROUTE, 'Otegine'), Destination('Otegine'))
        self.assertIsNone(resolve_destination(None, None, ROUTE, 'Orna'))
        self.assertIsNone(resolve_destination(_nav(locked=-1), None, ROUTE, 'Orna'))
        self.assertIsNone(resolve_destination(_nav(), None, {'Route': [None, {'SystemAddress': OTEGINE}]}, 'Orna'))


class DestinationReadoutTests(unittest.TestCase):
    def _both(self, expected_en, expected_ko, *args, **kwargs):
        for lang, expected in (('en', expected_en), ('ko', expected_ko)):
            with self.subTest(lang=lang), use_language(lang):
                self.assertEqual(format_destination_readout(*args, **kwargs), expected)

    def test_next_jump_is_read_while_the_station_is_still_targeted(self):
        self._both('Next jump, Otegine, 4.49 light years', '다음 도약, Otegine, 4.49 광년',
                   Destination('Otegine', True, 4.491), STATION_TARGETED)
        self._both('Next jump, Otegine', '다음 도약, Otegine', Destination('Otegine', True), STATION_TARGETED)

    def test_selected_target_is_used_only_when_it_is_the_destination(self):
        for name in ('Fuzong Base', 'FUZONG BASE'):
            self._both(f'{name}, distance 5.97km', f'{name}, 거리 5.97km', Destination(name), STATION_TARGETED)
        self._both('No destination', '설정된 목적지 없음', None, STATION_TARGETED)
        self._both('Mawson Dock, distance not shown', 'Mawson Dock, 거리 미표시', Destination('Mawson Dock'), STATION_TARGETED)

    def test_the_marker_gives_the_distance_while_another_place_is_targeted(self):
        # Recorded on 2026-12-28 near Aldrich Station, with a port in the same system as the destination.
        def hud(*markers):
            return HudTelemetrySnapshot(target_name='Aldrich Station', target_type='Asteroid Base', target_distance='9.25km',
                                        markers=markers, validated=True)

        port, signal = ('Stefansson Laboratory', '790Ls'), ('Unidentified signal source', '682Ls')
        place = Destination('Stefansson Laboratory')
        self._both('Stefansson Laboratory, distance 790 light seconds', 'Stefansson Laboratory, 거리 790 광초', place, hud(signal, port))
        unknown = ('Stefansson Laboratory, distance not shown', 'Stefansson Laboratory, 거리 미표시', place)
        self._both(*unknown, hud(signal))
        # Two places can have the same name, and then nobody knows which one is meant.
        self._both(*unknown, hud(port, (port[0], '12.0Ls')))
        self._both('No destination', '설정된 목적지 없음', None, hud(port))

    def test_destination_panel_gives_distance_eta_and_wins_over_a_late_name(self):
        hud = HudTelemetrySnapshot(
            speed_text='30.0c', target_name='Fuzong Base', target_distance='782Ls', cruise_name='Fuzong Base',
            cruise_distance='782Ls', validated=True,
        )
        for dest in (Destination('Fuzong Base'), Destination('Otegine', True, 4.49), None):
            with self.subTest(dest=dest), use_language('en'):
                text = format_destination_readout(dest, hud, supercruise=True)
                self.assertTrue(text.startswith('Fuzong Base, distance 782 light seconds, 26 seconds at current speed'), text)
        jump = HudTelemetrySnapshot(target_name='Dromi', target_distance='7.00Ly', cruise_name='Dromi',
                                    cruise_distance='7.00Ly', validated=True)
        self._both('Next jump, Dromi, 7.00 light years', '다음 도약, Dromi, 7.00 광년', None, jump)

    def test_missing_data_is_not_reported_as_no_destination(self):
        self._both('Destination distance unavailable', '목적지 거리 확인 불가', None, None, known=False)
        self._both('Mawson Dock, distance unavailable', 'Mawson Dock, 거리 확인 불가', Destination('Mawson Dock'), None)


class WorkerDestinationTests(unittest.TestCase):
    def _worker(self, nav, status_path=None):
        class Worker(RadarCompassMixin):
            provider = None

            def _latest_ship_state_snapshot(self):
                return SimpleNamespace(nav_target=nav) if nav is not None else None

            def _read_valid_state(self, key):
                return {'location.system': 'Orna'}.get(key)

        worker = Worker()
        worker._status_json_path = status_path
        worker.engine = SimpleNamespace(companion_snapshot=lambda kind: ROUTE if kind == 'NavRoute' else None)
        return worker

    def test_direction_and_distance_keys_name_the_same_place(self):
        worker = self._worker(_nav())
        self.assertEqual(worker._recent_destination_name(), 'Otegine')
        with use_language('en'):
            self.assertEqual(
                build_destination_readout(worker, STATION_TARGETED, supercruise=False, receding=False),
                'Next jump, Otegine, 4.49 light years',
            )

    def test_every_key_agrees_that_a_cleared_destination_is_gone(self):
        worker = self._worker(_nav(locked=-1, address=0))
        worker.query_data_flow = lambda _domain: SimpleNamespace(destination_name='Fuzong Base')
        self.assertIsNone(worker._recent_destination_name())
        with use_language('en'):
            self.assertEqual(
                build_destination_readout(worker, STATION_TARGETED, supercruise=False, receding=False), 'No destination',
            )
        # A locked place that no source can name is unknown, not absent.
        worker = self._worker(_nav(address=12345))
        self.assertEqual(current_destination(worker), (None, False))

    def test_supercruise_assist_is_named_while_it_flies(self):
        worker = self._worker(_nav())
        states = {'location.system': 'Orna', 'flight.supercruise_assist': True, 'flight.supercruise': True}
        worker._read_valid_state = states.get
        with use_language('en'):
            for supercruise, assist, named in ((True, True, True), (True, False, False), (False, True, False)):
                states['flight.supercruise_assist'] = assist
                text = build_destination_readout(worker, STATION_TARGETED, supercruise=supercruise, receding=False)
                self.assertEqual(text.endswith(', Supercruise Assist active'), named, text)

    def test_unchanged_status_file_is_read_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Status.json'
            path.write_text(json.dumps({'Destination': {'System': ORNA, 'Name': 'Fuzong Base'}}), encoding='utf-8')
            worker = self._worker(None, path)
            with patch.object(Path, 'read_bytes', autospec=True, side_effect=Path.read_bytes) as read:
                for _ in range(3):
                    self.assertEqual(current_destination(worker)[0], Destination('Fuzong Base'))
                self.assertEqual(read.call_count, 1)
                path.write_text(json.dumps({'Destination': {'System': ORNA, 'Name': 'Schouten Hope'}}), encoding='utf-8')
                self.assertEqual(current_destination(worker)[0], Destination('Schouten Hope'))

    def test_status_file_is_optional_and_bad_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Status.json'
            worker = self._worker(None, path)
            self.assertEqual(current_destination(worker), (None, False))
            path.write_text('{"half', encoding='utf-8')
            self.assertEqual(current_destination(worker), (None, False))
            path.write_text(json.dumps({'event': 'Status'}), encoding='utf-8')
            self.assertEqual(current_destination(worker), (None, True))
            path.write_text(json.dumps({'Destination': {'System': ORNA, 'Body': 40, 'Name': 'Fuzong Base'}}), encoding='utf-8')
            self.assertEqual(current_destination(worker), (Destination('Fuzong Base'), True))

    def test_target_key_starts_with_the_name(self):
        for lang in ('en', 'ko'):
            with self.subTest(lang=lang), use_language(lang):
                text = CombatSurvivalMonitor().format_combat_summary(hud_snap=STATION_TARGETED, hardpoints=False)
                self.assertTrue(text.startswith('Fuzong Base, 5.97km'), text)


class StatusFromMemory(unittest.TestCase):
    """The status from memory had no destination and no planet, so the mod led around the planet the owner flew to (2026-12-26)."""

    def _extra(self, status, nav=None, route=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Status.json'
            path.write_text(json.dumps({'event': 'Status', **status}), encoding='utf-8')
            worker = SimpleNamespace(
                _status_json_path=path, _latest_ship_state_snapshot=lambda: SimpleNamespace(nav_target=nav), _latest_data_flow_snapshot=lambda: None,
                engine=SimpleNamespace(companion_snapshot=lambda _kind: route), _read_valid_state={'location.system': 'Orna'}.get)
            return SessionBootstrapMixin._native_status_enrichment(worker)

    def test_the_games_own_file_fills_in_what_memory_lacks(self):
        place = {'Destination': {'System': 2870246057401, 'Body': 11, 'Name': 'Matet 3'}, 'BodyName': 'Matet 3'}
        self.assertEqual(self._extra(place), place)
        self.assertIsNone(self._extra({}))

    def test_a_destination_that_was_just_cleared_does_not_come_back(self):
        old = {'Destination': {'System': OTEGINE, 'Body': 27, 'Name': 'Aldrich Station'}}
        self.assertIsNone(self._extra(old, _nav(address=0, locked=-1)))

    def test_the_next_jump_stays_when_the_station_target_is_cleared(self):
        jump = {'Destination': {'System': OTEGINE, 'Body': 0, 'Name': 'Otegine'}}
        self.assertEqual(self._extra(jump, _nav(address=0, locked=-1), ROUTE), jump)
        self.assertIsNone(self._extra(jump, _nav(address=0, locked=-1), {'Route': []}))

    def test_a_port_and_the_planet_itself_are_the_same_place(self):
        self.assertTrue(same_place(8, 8, 'Dromi 3 a', 'Aitkins Hub'))
        self.assertTrue(same_place(None, None, 'Matet 3', ' matet 3'))
        self.assertFalse(same_place(11, 12, 'Matet 3', 'Coelho Station'))
        self.assertFalse(same_place(None, None, None, None))


if __name__ == '__main__':
    unittest.main()
