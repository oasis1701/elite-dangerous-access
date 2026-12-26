"""Offline KO/EN regression tests for PR 5 (perf/runtime-dashboard-and-hotkeys)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import queue
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from elite_access import runtime_common as common
from elite_access.accessibility import AccessibilityEngine
from elite_access.combat_tactical_monitor import CombatTacticalMonitor
from elite_access.dashboard_input import DashboardKeyGate
from elite_access.i18n import use_language
from elite_access.product_provider import ProductContext
from elite_access.protocol import Observation
from elite_access.runtime.dashboard_helpers import DashboardHelpersMixin
from elite_access.runtime.dashboard_sync import DashboardSyncMixin
from elite_access.runtime.game_attach import _verify_session_executable
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.runtime.monitors_tactical import TacticalMonitorsMixin
from elite_access.state_catalog import DEFINITIONS, state_entry_value
from elite_access.ui import UIProvider
from elite_access.ui.reader import _DefaultScaleformReader
from native.scaleform.models import HudTelemetrySnapshot


class RuntimeDashboardHotkeysPerfTests(unittest.TestCase):
    def test_h11_read_valid_value_parity_and_zero_state_entry_allocations(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                clock = [datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)]
                engine = AccessibilityEngine(now=lambda: clock[0])
                seq = 0

                def feed(source: str, kind: str, payload: dict) -> None:
                    nonlocal seq
                    seq += 1
                    engine.consume(Observation(
                        'build', 'sess', seq, clock[0].isoformat(), source, kind, payload,
                    ))

                feed('journal', 'Docked', {
                    'event': 'Docked', 'timestamp': clock[0].isoformat(),
                    'StarSystem': 'Dromi', 'StationName': 'Mawson Dock',
                })
                feed('status', 'Status', {
                    'event': 'Status', 'timestamp': clock[0].isoformat(),
                    'Flags': (1 << 24) | 1 | (1 << 2),
                    'GuiFocus': 0,
                    'Fuel': {'FuelMain': 12.5, 'FuelReservoir': 0.5},
                })
                cat = engine._catalog

                # Verify exact parity across all state IDs in current state.
                for sid in DEFINITIONS:
                    for ctx in (None, 'ship', 'on_foot'):
                        self.assertEqual(
                            cat.read_valid_value(sid, ctx),
                            state_entry_value(cat.read_state(sid, ctx)),
                            msg=f'parity mismatch for {sid} ({ctx})',
                        )

                # Invalidated peer journal must not mask current status, nor last_known after TTL.
                engine.invalidate_official_source('journal', 'journal_rotated')
                clock[0] += timedelta(seconds=10)
                for sid in ('vehicle.docked', 'location.station', 'fuel.main', 'controls.landing_gear'):
                    self.assertEqual(
                        cat.read_valid_value(sid),
                        state_entry_value(cat.read_state(sid)),
                    )

                # Primary status invalidation drops status-backed last_known values to None.
                engine.invalidate_official_source('status', 'invalid_status_snapshot')
                for sid in ('vehicle.docked', 'fuel.main', 'controls.landing_gear'):
                    self.assertIsNone(cat.read_valid_value(sid))
                    self.assertIsNone(state_entry_value(cat.read_state(sid)))

                # Context conflict & undocked location.station parity.
                clock[0] += timedelta(seconds=1)
                feed('status', 'Status', {
                    'event': 'Status', 'timestamp': clock[0].isoformat(),
                    'Flags': (1 << 24), 'Flags2': 1,
                })
                self.assertIsNone(cat.read_valid_value('context.vehicle'))
                self.assertIsNone(cat.read_valid_value('location.station'))

                clock[0] += timedelta(seconds=1)
                feed('status', 'Status', {
                    'event': 'Status', 'timestamp': clock[0].isoformat(),
                    'Flags': (1 << 24), 'Flags2': 0,
                })
                self.assertIsNone(cat.read_valid_value('location.station'))

                # _read_valid_state uses read_valid_value without StateEntry or _copy_evidence.
                class _DummyHelper(DashboardHelpersMixin):
                    def __init__(self, eng):
                        self.engine = eng

                helper = _DummyHelper(engine)
                with patch('elite_access.state_catalog._copy_evidence', side_effect=AssertionError('must not copy evidence')), \
                        patch('elite_access.state_catalog.StateEntry', side_effect=AssertionError('must not build StateEntry')):
                    self.assertEqual(helper._read_valid_state('context.vehicle'), 'ship')
                    self.assertIs(helper._read_valid_state('vehicle.docked'), False)

                # Patched engine.read_state still honored cleanly.
                with patch.object(engine, 'read_state', return_value=SimpleNamespace(status='current', value='patched', evidence=())):
                    self.assertEqual(helper._read_valid_state('context.vehicle'), 'patched')

    def test_h23_monitors_tactical_skips_deepcopy_and_invalidates_on_module_swap(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                now = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
                engine = AccessibilityEngine(now=lambda: now)
                engine.consume(Observation(
                    'b', 's', 1, now.isoformat(), 'status', 'Status',
                    {'event': 'Status', 'timestamp': now.isoformat(), 'Flags': (1 << 24) | (1 << 6), 'GuiFocus': 0},
                ))
                engine.update_companion_snapshot('ModulesInfo', {
                    'event': 'ModuleInfo', 'timestamp': now.isoformat(),
                    'Modules': [
                        {'Slot': 'MediumHardpoint1', 'Item': 'hpt_railgun_fixed_medium'},
                        {'Slot': 'Slot04', 'Item': 'int_shieldcellbank_size4_class3'},
                    ],
                })

                class _FakeProv(UIProvider):
                    def __init__(self):
                        self.c = SimpleNamespace(hardpoints=(SimpleNamespace(name='Railgun', status_code=3, tracking=False),))
                        self.h = HudTelemetrySnapshot(
                            target_name='Pirate', target_distance='1.0 km',
                            target_shield_pct=100, target_hull_text='100%',
                            shield_text='90%', hull_text='100%', heat_text='50%', validated=True,
                        )
                    def has_active_ui_context(self): return False
                    def latest_combat_snapshot(self, max_age_s=2.5): return self.c
                    def latest_hud_snapshot(self, max_age_s=2.5): return self.h
                    def latest_compass_snapshot(self, max_age_s=1.5): return None

                class _DummyTac(TacticalMonitorsMixin):
                    def __init__(self, eng):
                        self.engine = eng
                        self.combat_tactical_monitor = CombatTacticalMonitor()
                        self.dashboard_gate = None
                        self.controller = None
                        self.combat_audio = None
                        self.bindings = {}
                        self._cached_flight_flags = {'hardpoints': True, 'in_danger': True}
                        self._latest_radar_snap = SimpleNamespace(
                            visible=True,
                            blips=(SimpleNamespace(targeted=True, affiliation='hostile_red', hardpoints=True, x=0.0, y=0.0, z=0.8, distance_norm=0.4),),
                        )
                        self._latest_radar_snap_mono = time.monotonic()
                        self.provider = _FakeProv()
                        self.delivered = []
                    def _read_valid_state(self, sid): return self.engine._catalog.read_valid_value(sid)
                    def _refresh_flight_flags_cache(self): return self._cached_flight_flags
                    def _radar_combat_flags(self): return (True, True, True, True)
                    def _resolve_live_compass_snapshot(self, snap, **_kw): return snap
                    def _fresh_heat_pct(self): return None
                    def deliver(self, msgs): self.delivered.extend(msgs)
                    def record(self, *_a, **_kw): pass

                rt = _DummyTac(engine)
                no_deepcopy = SimpleNamespace(deepcopy=lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError('must not deepcopy in accessibility')))
                with patch('elite_access.accessibility.copy', no_deepcopy):
                    rt._poll_combat_tactical_monitor()
                    self.assertEqual(rt._cached_flight_flags['firing_cone_enter_deg'], 3.5)

                    # Repeated 66 Hz polls skip detect_defense_modules & resolve_firing_cone_deg.
                    with patch('elite_access.runtime.monitors_tactical.detect_defense_modules', side_effect=AssertionError('should be cached')), \
                            patch('elite_access.runtime.monitors_tactical.resolve_firing_cone_deg', side_effect=AssertionError('should be cached')):
                        for _ in range(10):
                            rt._poll_combat_tactical_monitor()

                # Swap ModulesInfo to gimballed weapon -> invalidates immediately without calling getters.
                engine.update_companion_snapshot('ModulesInfo', {
                    'event': 'ModuleInfo', 'timestamp': now.isoformat(),
                    'Modules': [
                        {'Slot': 'MediumHardpoint1', 'Item': 'hpt_pulselaser_gimbal_medium'},
                        {'Slot': 'TinyHardpoint1', 'Item': 'hpt_heatsinklauncher_turret_tiny'},
                    ],
                })
                rt.provider.c = SimpleNamespace(hardpoints=(SimpleNamespace(name='Pulse Laser', status_code=3, tracking=False),))
                with patch('elite_access.accessibility.copy', no_deepcopy):
                    rt._poll_combat_tactical_monitor()
                self.assertEqual(rt._cached_flight_flags['firing_cone_enter_deg'], 10.0)

    def test_h24_dashboard_sync_decouples_compass_streaming_and_gates_configure(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                worker = DashboardSyncMixin()
                now = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
                engine = AccessibilityEngine(now=lambda: now)
                engine.consume(Observation(
                    'b', 's', 1, now.isoformat(), 'status', 'Status',
                    {'event': 'Status', 'timestamp': now.isoformat(), 'Flags': (1 << 24), 'GuiFocus': 0},
                ))
                gate = Mock(spec=DashboardKeyGate)
                gate.is_open = False
                worker.engine = engine
                worker.dashboard_gate = gate
                worker.state = {'game': {'pid': 101}}
                worker.input_observer = None
                worker.spatial_beacon = SimpleNamespace(enabled=True, status=lambda: {'enabled': True, 'backend_error': None})
                worker.horizon_beacon = None
                worker.docking_beacon = None
                worker.proximity_beacon = None
                worker.combat_audio = None
                worker.compass_align = SimpleNamespace(status=lambda: {'enabled': True})
                worker.post_jump_avoidance = None
                worker.bindings = {}
                worker._toggle_binding_cache = {}
                worker._beacon_error_announced = False
                worker._horizon_error_announced = False
                worker._docking_error_announced = False
                worker._proximity_error_announced = False
                worker._combat_audio_error_announced = False
                worker._escape_align_active = False
                worker._escape_probe_active = False
                worker._scoop_auto_beacon_active = False
                worker._interdiction_auto_beacon_active = False
                worker._near_body_for_escape = False
                worker._fsd_charge_started_mono = None
                worker._prev_fsd_jump_flag = False
                worker._pending_fsd_jump_arrival = None
                worker._horizon_beacon_enabled = False
                worker._orbital_monitor_active = False
                worker._orbital_hud_live = False
                worker._docking_granted_active = False
                worker._docking_pad_live = False
                worker._docking_monitor_active = False
                worker._hud_monitor_active = False
                worker._hud_monitor_topic = 'distance'
                worker._hud_monitor_interval_s = 1.25
                worker._sc_monitor_active = False
                worker._sc_monitor_interval_s = 1.0
                worker._last_dashboard_sync_key = None
                worker.provider = SimpleNamespace(
                    in_text_input=lambda: False,
                    _compass_streaming=True,
                    has_live_ui_focus_for_cancel=lambda: False,
                    latest_compass_snapshot=lambda max_age_s=1.5: None,
                )
                worker._engine_catalog_revision = lambda: engine.catalog_revision
                worker._bindings_fingerprint = lambda: ()
                worker._read_valid_state = lambda sid: engine._catalog.read_valid_value(sid)
                worker._is_in_game_cockpit = lambda: True
                worker._resolve_toggle_binding = lambda _ctx: (0xBF, False)
                worker._check_odyssey_on_foot_warning = lambda _ctx: None
                worker._refresh_flight_flags_cache = lambda: {}
                worker._radar_combat_flags = lambda: (False, False, False, False)
                assists_calls = []

                def _fake_assists(**kw):
                    assists_calls.append(1)
                    worker._last_dashboard_sync_key = worker._build_dashboard_sync_key(
                        rev=kw['rev'],
                        dash_open=kw['dash_open'],
                        is_fg=kw['is_fg'],
                        compass_streaming=True,
                        post_jump_active=kw['post_jump_active'],
                        ui_text_input=kw['ui_text_input'],
                        bindings_fp=worker._bindings_fingerprint(),
                        in_game=kw['in_game'],
                        frontend_blocked=kw['frontend_blocked'],
                    )

                worker._sync_dashboard_assists_and_monitors = _fake_assists
                worker._build_dashboard_sync_key = lambda **kw: DashboardHelpersMixin._build_dashboard_sync_key(worker, **kw)

                with patch('elite_access.runtime.dashboard_sync.foreground_pid', return_value=101):
                    worker._sync_dashboard_context()
                    self.assertEqual(len(assists_calls), 1)
                    self.assertEqual(gate.configure.call_count, 1)

                    # Active compass_streaming=True with unchanged key must NOT re-run full sync or gate.configure!
                    for _ in range(10):
                        worker._sync_dashboard_context()
                    self.assertEqual(len(assists_calls), 1)
                    self.assertEqual(gate.configure.call_count, 1)

                    # Active fsd_charging_active with unchanged sync_key and gate_cfg skips redundant gate.configure!
                    worker._fsd_charge_started_mono = time.monotonic()
                    worker._sync_dashboard_context()
                    self.assertEqual(len(assists_calls), 2)
                    self.assertEqual(gate.configure.call_count, 1)

                    # Changing gate params (GuiFocus=3 -> text_input_blocked=True) calls gate.configure.
                    worker._fsd_charge_started_mono = None
                    now2 = now + timedelta(seconds=1)
                    engine.consume(Observation(
                        'b', 's', 2, now2.isoformat(), 'status', 'Status',
                        {'event': 'Status', 'timestamp': now2.isoformat(), 'Flags': (1 << 24), 'GuiFocus': 3},
                    ))
                    worker._sync_dashboard_context()
                    self.assertEqual(len(assists_calls), 3)
                    self.assertEqual(gate.configure.call_count, 2)

    def test_m5_read_outfitting_root_excludes_six_unrelated_roots(self):
        reader = _DefaultScaleformReader(Path('.'))
        ctx = ProductContext('a' * 64, 'sess', 1, 101, 1, 'EliteDangerous64.exe')
        fake_snap = SimpleNamespace(outfitting=SimpleNamespace(screen='outfitting'))
        with patch.object(reader, 'read_ui_root_snapshot', return_value=(fake_snap, 12345)) as mock_read:
            out = reader.read_outfitting_root(ctx)
        self.assertEqual(out, (fake_snap.outfitting, 12345))
        kwargs = mock_read.call_args.kwargs
        for flag in (
            'include_mission_board',
            'include_role_panel',
            'include_player_data',
            'include_audio_player',
            'include_station_menu',
            'include_external_panel',
            'include_map_ui',
            'include_codex',
            'include_main_menu',
            'include_extra_contexts',
            'include_components',
        ):
            self.assertIs(kwargs.get(flag), False, msg=f'{flag} must be False')
        self.assertIs(kwargs.get('include_outfitting'), True)

    def test_m11_all_nine_hotkey_handlers_deliver_before_record(self):
        from elite_access.runtime.glide_start import GlideStartMixin

        class _DummyHotkeys(HotkeysMixin, GlideStartMixin):
            def __init__(self):
                self.events: list[str] = []
                self.provider = None
                self.engine = SimpleNamespace(make_message=lambda text, prio, key, scope='status': SimpleNamespace(text=text, key=key))
                self.bindings = {}
                self.state = {}
                self._manual_beacon_enabled = False
                self._escape_align_active = False
                self._escape_probe_active = False
                self._interdiction_auto_beacon_active = False
                self._scoop_auto_beacon_active = False
                self._docking_pad_number = None
                self._horizon_beacon_enabled = False
                self._sc_monitor_active = False
                self._ship_computer_samples = queue.SimpleQueue()
                self.spatial_beacon = SimpleNamespace(
                    enabled=False,
                    toggle=lambda: True,
                    set_combat_state=lambda **_kw: None,
                    status=lambda: {'enabled': True, 'backend_error': None},
                )
                self.compass_align = SimpleNamespace(
                    set_enabled=lambda _v: None,
                    update_context=lambda **_kw: None,
                    status=lambda: {'enabled': True},
                )
                self.horizon_beacon = SimpleNamespace(
                    set_enabled=lambda _v: True,
                    status=lambda: {'enabled': True, 'backend_error': None},
                )
                self.ship_computer_monitor = SimpleNamespace(
                    format_recent_summary=lambda **_kw: 'msg',
                    runtime_module_faults=lambda: (),
                    format_objectives_summary=lambda **_kw: 'obj',
                    active_objectives=lambda: (),
                    update=lambda *_a, **_kw: None,
                )
                self.docking_monitor = SimpleNamespace(format_status_summary=lambda *_a, **_kw: 'dock')
                self.star_avoidance = SimpleNamespace(is_obscured_armed=lambda: False, format_radar_summary=lambda *_a, **_kw: 'rad')
                self.combat_survival_monitor = SimpleNamespace(format_combat_summary=lambda **_kw: 'cmb')
                self.controller = None

            def _hotkey_out_of_game_blocked(self): return False
            def _ensure_beacon_and_align(self): pass
            def _sync_dashboard_context(self): pass
            def _resolve_live_compass_snapshot(self, s, **_kw): return s
            def _recent_destination_name(self): return 'Sol'
            def _latest_ship_state_snapshot(self): return None
            def _poll_ship_computer_monitor(self, **_kw): pass
            def _fresh_hud_target_meta(self, **_kw): return (None, None)
            def _read_valid_state(self, sid):
                if sid == 'vehicle.docked':
                    return True
                return False
            def deliver(self, msgs): self.events.append('deliver')
            def record(self, *_a, **_kw): self.events.append('record')

        methods = [
            '_handle_compass_beacon_toggle',
            '_handle_route_status_hotkey',
            '_handle_ship_messages_hotkey',
            '_handle_objectives_hotkey',
            '_handle_planetary_status_hotkey',
            '_handle_attitude_beacon_toggle',
            '_handle_docking_status_hotkey',
            '_handle_radar_status_hotkey',
            '_handle_combat_status_hotkey',
        ]
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                for name in methods:
                    hk = _DummyHotkeys()
                    with patch.object(hk.engine, 'companion_snapshot', create=True, return_value=None):
                        getattr(hk, name)()
                    self.assertEqual(hk.events, ['deliver', 'record'], msg=f'{name} wrong order: {hk.events}')

    def test_m14_poll_dashboard_reuses_fresh_hud_and_avoids_redundant_blocking(self):
        class _FakeProvider(UIProvider):
            def __init__(self, hud, ui_root, ship_state):
                self._hud = hud
                self._ui_root = ui_root
                self._ship_state = ship_state
            def latest_hud_snapshot(self, *, max_age_s=2.0, topic=None): return self._hud
            def latest_ui_root_snapshot(self, *, max_age_s=2.0, full_only=False): return self._ui_root
            def latest_ship_state_snapshot(self, *, max_age_s=1.5): return self._ship_state
            def request_hud_snapshot(self, **_kw): raise AssertionError('must reuse fresh HUD cache')
            def request_ui_root_snapshot(self, **_kw): raise AssertionError('must reuse or skip UIRoot')
            def request_ship_state_snapshot(self, **_kw): raise AssertionError('must reuse fresh ShipState')

        class _FakeDashWorker(DashboardHelpersMixin):
            def __init__(self, provider):
                self.state = {}
                self.stop = Mock()
                self.stop.is_set.return_value = False
                self.engine = Mock()
                self.engine.bump_dashboard_revision = Mock()
                self.provider = provider
                self._ship_state_req_fail_until = 0.0
                self.dashboard_gate = Mock()
                self.dashboard_gate.status.return_value = {}
                self.dashboard_gate.commands = queue.SimpleQueue()
                self.dashboard = Mock()
                self.dashboard.is_open = False
                self.dashboard.handle_command.return_value = SimpleNamespace(opened=True, messages=(), action=None)
                self.recorded = []
            def _is_in_game_cockpit(self): return True
            def _refresh_owner_after_blocking_call(self): return True
            def _sync_line_reader(self): pass
            def _read_valid_state(self, sid):
                if sid == 'navigation.gui_focus':
                    return 0
                if sid == 'ship.model':
                    return 'Sidewinder'
                return None
            def record(self, src, kind, payload): self.recorded.append((src, kind, payload))
            def deliver(self, msgs): pass

        hud = HudTelemetrySnapshot(speed_text='120', validated=True)
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), use_language(lang):
                # 1. Warm caches -> 0 blocking calls on opening '/' and quick commands.
                prov = _FakeProvider(hud, SimpleNamespace(), SimpleNamespace())
                w = _FakeDashWorker(prov)
                w.dashboard_gate.commands.put('toggle')
                w.dashboard_gate.commands.put('quick:shields')
                w.dashboard_gate.commands.put('quick:navigation')
                w._poll_dashboard()
                w.dashboard.set_hud_snapshot.assert_called_with(hud)

                # 2. Cockpit opening_dash with cold ui_root (gui_focus==0, ship.model known) skips request_ui_root_snapshot.
                prov_cold = Mock(spec=UIProvider)
                prov_cold.latest_hud_snapshot.return_value = None
                prov_cold.latest_ui_root_snapshot.return_value = None
                prov_cold.latest_ship_state_snapshot.return_value = None
                prov_cold.request_hud_snapshot.return_value = hud
                prov_cold.request_ship_state_snapshot.return_value = SimpleNamespace()
                w_cold = _FakeDashWorker(prov_cold)
                w_cold.dashboard_gate.commands.put('toggle')
                w_cold._poll_dashboard()
                prov_cold.request_ui_root_snapshot.assert_not_called()
                self.assertLessEqual(prov_cold.request_hud_snapshot.call_args.kwargs['timeout'], 0.25)
                self.assertLessEqual(prov_cold.request_ship_state_snapshot.call_args.kwargs['timeout'], 0.25)

    def test_l6_stat_cached_executable_verification_and_fail_closed_invalidation(self):
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'EliteDangerous64.exe'
            exe.write_bytes(b'original-binary-payload')
            build_id = common.sha256(exe)
            worker = SimpleNamespace()

            with patch('elite_access.environment.hashlib.sha256', wraps=hashlib.sha256) as sha_spy:
                sig1 = _verify_session_executable(worker, exe, build_id)
                self.assertEqual(sha_spy.call_count, 1)
                self.assertEqual(sig1, common.executable_signature(exe))

                # Subsequent calls 2-4 with identical (device, inode, size, mtime_ns, ctime_ns) reuse cache (0 extra hashes).
                for _ in range(3):
                    sig_n = _verify_session_executable(worker, exe, build_id, sig1)
                    self.assertEqual(sig_n, sig1)
                self.assertEqual(sha_spy.call_count, 1)

            # Every field in (device, inode, size, mtime_ns, ctime_ns) invalidates cache and fails closed.
            for field_name in ('device', 'inode', 'size', 'mtime_ns', 'ctime_ns'):
                tampered_sig = {**sig1, field_name: sig1[field_name] + 1}
                with patch.object(common, 'executable_signature', return_value=tampered_sig):
                    with self.assertRaises(RuntimeError):
                        _verify_session_executable(worker, exe, build_id, sig1)

            # Real file modification fails closed immediately.
            exe.write_bytes(b'tampered-binary-payload-bytes')
            with self.assertRaises(RuntimeError):
                _verify_session_executable(worker, exe, build_id, sig1)
            with self.assertRaises(RuntimeError):
                _verify_session_executable(worker, exe, build_id)

            # Monkeypatched common.verify_executable is called positionally on every invocation without kwargs.
            seen_args = []

            def fake_verify(*args):
                seen_args.append(args)
                return sig1

            with patch.object(common, 'verify_executable', side_effect=fake_verify):
                _verify_session_executable(worker, exe, build_id)
                _verify_session_executable(worker, exe, build_id, sig1)
            self.assertEqual(seen_args, [(exe, build_id), (exe, build_id, sig1)])

    @unittest.skip('This fork does not use the 800-line limit')
    def test_pr5_modified_production_modules_under_800_lines(self):
        root = Path(__file__).resolve().parents[1]
        owned = (
            'src/elite_access/state_catalog.py',
            'src/elite_access/runtime/monitors_tactical.py',
            'src/elite_access/runtime/dashboard_sync.py',
            'src/elite_access/ui/reader.py',
            'src/elite_access/runtime/hotkeys.py',
            'src/elite_access/runtime/dashboard_helpers.py',
            'src/elite_access/runtime/session_bootstrap.py',
            'src/elite_access/runtime/game_attach.py',
        )
        for rel in owned:
            lines = len((root / rel).read_text(encoding='utf-8').splitlines())
            self.assertLessEqual(lines, 800, msg=f'{rel} has {lines} lines (> 800)')


if __name__ == '__main__':
    unittest.main()
