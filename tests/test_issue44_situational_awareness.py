"""Issue #44 regressions: factual, concise, verbosity-scaled situational awareness (KO/EN).

Every behaviour here is output-only (speech text or audio gating). Nothing sends input to
the game.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import queue
from types import SimpleNamespace
import threading
import time
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.dashboard import ShipDashboard
from elite_access.docking_monitor import ManualDockingMonitor
from elite_access.flight_monitor import FlightStateMonitor
from elite_access.fuel_estimate import FuelBurnEstimator, format_fuel_runtime
from elite_access.i18n import use_language
from elite_access.protocol import Observation, SpeechMessage
from elite_access.ship_feedback import ShipOperationFeedback
from elite_access import runtime as product, runtime_common as common
from elite_access.runtime import poll_loop
from native.scaleform.models import HudTelemetrySnapshot, UIFocusSnapshot
from native.scaleform.focus_format import format_ui_focus
from native.scaleform.hud.telemetry_format import format_hud_telemetry

LANGS = ('ko', 'en')


class _FeedbackHarness:
    def __init__(self):
        self.now = datetime(2026, 12, 4, 10, 40, tzinfo=timezone.utc)
        self.seq = 0
        self.engine = AccessibilityEngine(now=lambda: self.now)
        self.feedback = ShipOperationFeedback(self.engine)

    def emit(self, source, kind, payload, *, verbosity='normal'):
        self.seq += 1
        payload = {'event': kind, 'timestamp': self.now.isoformat(), **payload}
        obs = Observation('build', 'sess', self.seq, self.now.isoformat(), source, kind, payload)
        self.engine.consume(obs)
        return self.feedback.on_observation(obs, verbosity=verbosity)


class SupercruiseDropTests(unittest.TestCase):
    def test_unlocked_station_named_drop_is_not_reported_as_arrival(self):
        expected = {
            'ko': '목적지 잠금 없이 일반 공간 이탈, Coelho Station 정거장 구역 밖',
            'en': 'Dropped to normal space without destination lock, outside Coelho Station station zone',
        }
        for lang in LANGS:
            with self.subTest(lang=lang), use_language(lang):
                h = _FeedbackHarness()
                msgs = h.emit('journal', 'SupercruiseExit', {'Body': 'Coelho Station', 'BodyType': 'Station'})
                self.assertEqual([m.text for m in msgs], [expected[lang]])

    def test_locked_destination_drop_reports_station_zone_arrival_once(self):
        expected = {
            'ko': 'Mawson Dock 정거장 구역 도착, 도킹 요청 가능 거리 7.5킬로미터',
            'en': 'Arrived at Mawson Dock station zone, docking request range 7.5 km',
        }
        for lang in LANGS:
            with self.subTest(lang=lang), use_language(lang):
                h = _FeedbackHarness()
                h.emit('journal', 'SupercruiseDestinationDrop', {'Type': 'Mawson Dock', 'Threat': 0})
                msgs = h.emit('journal', 'SupercruiseExit', {'Body': 'Mawson Dock', 'BodyType': 'Station'})
                self.assertEqual([m.text for m in msgs], [expected[lang]])
                # The proof is consumed: a later unlocked exit is not treated as locked.
                h.now += timedelta(seconds=30)
                h.emit('journal', 'SupercruiseEntry', {'StarSystem': 'Dromi'})
                again = h.emit('journal', 'SupercruiseExit', {'Body': 'Mawson Dock', 'BodyType': 'Station'})
                self.assertNotEqual([m.text for m in again], [expected[lang]])

                # Lifecycle transitions also clear any unconsumed destination-drop proof.
                for transition in ('FSDJump', 'Docked', 'Died', 'LoadGame'):
                    h.now += timedelta(seconds=10)
                    h.emit('journal', 'SupercruiseDestinationDrop', {'Type': 'Mawson Dock', 'Threat': 0})
                    h.emit('journal', transition, {'StarSystem': 'Dromi', 'StationName': 'Mawson Dock'})
                    after = h.emit('journal', 'SupercruiseExit', {'Body': 'Mawson Dock', 'BodyType': 'Station'})
                    self.assertNotEqual([m.text for m in after], [expected[lang]], transition)

    def test_star_drop_is_factual_and_hint_is_verbose_only(self):
        for lang, fact, hint in (
            ('ko', 'Dromi 항성 근접 비상 이탈', '정지 후 항성을 등지면'),
            ('en', 'Emergency drop near star Dromi', 'stopping and facing away from the star'),
        ):
            with self.subTest(lang=lang), use_language(lang):
                h = _FeedbackHarness()
                normal = h.emit('journal', 'SupercruiseExit', {'Body': 'Dromi', 'BodyType': 'Star'})
                self.assertEqual([m.text for m in normal], [fact])
                h.now += timedelta(seconds=5)
                verbose = h.emit('journal', 'SupercruiseExit', {'Body': 'Dromi', 'BodyType': 'Star'},
                                 verbosity='verbose')
                self.assertTrue(verbose[0].text.startswith(fact))
                self.assertIn(hint, verbose[0].text)

    def test_heat_warning_wording_has_no_contradictory_instruction(self):
        for lang, plain in (('ko', '과열 경고'), ('en', 'Heat warning')):
            with self.subTest(lang=lang), use_language(lang):
                h = _FeedbackHarness()
                msgs = h.emit('journal', 'HeatWarning', {})
                self.assertEqual([m.text for m in msgs], [plain])


class SupercruiseApproachTests(unittest.TestCase):
    def _snap(self, dist, speed='300km/s'):
        return HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance=dist, speed_text=speed,
                                    throttle_desired=0.75, validated=True)

    def test_near_drop_range_is_factual_with_verified_off_axis_angle(self):
        # Compass vector y is the forward axis; ~8 degrees off the nose.
        compass = SimpleNamespace(active=True, in_front=True, vector=[0.139, 0.990, 0.0])
        for lang, base, axis in (
            ('ko', '이탈 범위 진입, 안전 이탈 아직 불가', '정면에서 8도 벗어남'),
            ('en', 'Within drop range, safe disengage not ready yet', '8 degrees off-axis'),
        ):
            with self.subTest(lang=lang), use_language(lang):
                mon = FlightStateMonitor()
                mon.update(self._snap('950km'), supercruise=True, docked=False, now_mono=1.0)
                alerts = mon.update(self._snap('900km'), supercruise=True, docked=False,
                                    compass_snap=compass, now_mono=2.0)
                near = [a for a in alerts if a[2] == 'flight:sc_safe_zone_near']
                self.assertEqual(len(near), 1)
                self.assertTrue(near[0][0].startswith(base))
                self.assertIn(axis, near[0][0])

    def test_receding_after_overshoot_is_announced_once_and_clears_on_closing(self):
        behind = SimpleNamespace(active=True, in_front=False, vector=[0.0, -0.99, 0.1])
        for lang, phrase in (('ko', '목적지 지나침, 멀어지는 중'), ('en', 'Passed destination, receding')):
            with self.subTest(lang=lang), use_language(lang):
                mon = FlightStateMonitor()
                mon.update(self._snap('900km'), supercruise=True, docked=False, now_mono=1.0)
                mon.update(self._snap('751km'), supercruise=True, docked=False, now_mono=2.0)
                first = mon.update(self._snap('1.82Mm'), supercruise=True, docked=False,
                                   compass_snap=behind, now_mono=3.0)
                self.assertFalse([a for a in first if a[2] == 'flight:sc_receding'])  # hysteresis
                second = mon.update(self._snap('2.75Mm'), supercruise=True, docked=False,
                                    compass_snap=behind, now_mono=4.0)
                rec = [a for a in second if a[2] == 'flight:sc_receding']
                self.assertEqual(len(rec), 1)
                self.assertTrue(rec[0][0].startswith(phrase))
                self.assertTrue(mon.supercruise_receding)
                third = mon.update(self._snap('3.9Mm'), supercruise=True, docked=False,
                                   compass_snap=behind, now_mono=5.0)
                self.assertFalse([a for a in third if a[2] == 'flight:sc_receding'])
                mon.update(self._snap('3.0Mm'), supercruise=True, docked=False, now_mono=6.0)
                self.assertFalse(mon.supercruise_receding)

    def test_hud_summary_omits_closing_eta_while_receding(self):
        snap = HudTelemetrySnapshot(target_name='Coelho Station', target_distance='2.75Mm',
                                    speed_text='408km/s', throttle_desired=0.75, validated=True)
        for lang, eta_tok, rec_tok in (('ko', '현재 속도로', '멀어지는 중'), ('en', 'at current speed', 'receding')):
            with self.subTest(lang=lang), use_language(lang):
                closing = format_hud_telemetry(snap, 'summary', supercruise=True)
                self.assertIn(eta_tok, closing)
                receding = format_hud_telemetry(snap, 'summary', supercruise=True, receding=True)
                self.assertNotIn(eta_tok, receding)
                self.assertIn(rec_tok, receding)


def _bare_worker():
    w = product.ProductWorker.__new__(product.ProductWorker)
    w.engine = AccessibilityEngine()
    return w


def _poll_worker_stub(t0: datetime):
    w = _bare_worker()
    w.stop = threading.Event()
    w.speech = None
    w.hotkey_commands = queue.SimpleQueue()
    w.state = {'product_running': True}
    w.input_observer = None
    w.install = {'executable': 'fake.exe'}
    w.signature = 'sig'
    w.engine = AccessibilityEngine(now=lambda: t0)
    w._fuel_burn = FuelBurnEstimator()
    w._prev_fuel_main = None
    w._coalesce_last_mono = {}
    w._last_sc_destination_drop = False
    w.flight_monitor = FlightStateMonitor()
    w.ship_computer_monitor = SimpleNamespace(clear_runtime_faults=lambda: None)
    w.attitude_monitor = SimpleNamespace(reset=lambda: None)
    w.planetary_monitor = SimpleNamespace(reset=lambda: None)
    w.docking_monitor = SimpleNamespace(reset=lambda: None)
    w.combat_survival_monitor = SimpleNamespace(reset=lambda: None)
    w._whisper_gate = SimpleNamespace(reset=lambda: None)
    w.post_jump_avoidance = None
    w.docking_beacon = None
    w.proximity_beacon = None
    w.horizon_beacon = None
    w._docking_samples = queue.SimpleQueue()
    w._combat_survival_samples = queue.SimpleQueue()
    w._orbital_samples = queue.SimpleQueue()
    w._current_ship_name = 'CobraMkIII'
    w._last_status_poll = 0.0
    w._last_journal_poll = 0.0
    w.provider = SimpleNamespace(poll=lambda: [], status=lambda: {})
    w.record = lambda *a, **k: None
    w.poll_acquisition = lambda: None
    w._input_exit_transition = lambda: None
    w._release_fsd_charge_gap_hold = lambda _k: None
    w._drain_queue = lambda q: None
    w._poll_companions = lambda _t: None
    w._drain_pending_settings = lambda: None
    w._sync_dashboard_context = lambda: None
    w._poll_dashboard = lambda: None
    w._poll_collision_monitor = lambda: None
    w._poll_radar_monitor = lambda: None
    w._poll_ship_computer_monitor = lambda: None
    w._poll_flight_monitor = lambda: None
    w._poll_attitude_monitor = lambda: None
    w._poll_docking_monitor = lambda: None
    w._poll_combat_survival_monitor = lambda: None
    w._poll_escape_aligned = lambda: None
    w._poll_post_jump_complete = lambda: None
    w._poll_compass_angle_whisper = lambda: None
    w._drain_current_menu_records = lambda: None
    w._deliver_waiting_menu = lambda: None
    w.deliver = lambda msgs: None
    w._is_managed_ui_provider = lambda _p: False
    return w


def _msg(text, priority, key):
    return SpeechMessage(text, priority, key)


class HeatCoalescingTests(unittest.TestCase):
    def test_one_heat_episode_speaks_once_and_never_drops_escalations(self):
        w = _bare_worker()
        burst = [
            _msg('과열 상태입니다', 100, 'status:overheating'),
            _msg('과열 경고', 80, 'ship:heat_warning'),
            _msg('Warning! Heat levels critical', 65, 'sc:right:123'),
            _msg('위험 상태입니다', 80, 'status:danger'),
            _msg('항성 이탈 후 슈퍼크루즈 진입, 과열 상태', 80, 'ship:star_escape_supercruise:hot'),
            _msg('슈퍼크루즈에 진입했습니다', 10, 'journal:SupercruiseEntry'),
        ]
        kept, dropped = w._coalesce_heat_alerts(sorted(burst, key=lambda m: m.priority, reverse=True))
        self.assertEqual([m.key for m in kept],
                         ['ship:star_escape_supercruise:hot', 'journal:SupercruiseEntry'])
        self.assertEqual(len(dropped), 4)
        # A follow-up heat warning inside the window is dropped, but heat damage is kept.
        kept2, _ = w._coalesce_heat_alerts([
            _msg('과열 손상이 발생하고 있습니다', 80, 'ship:heat_damage'),
            _msg('과열 경고', 80, 'ship:heat_warning'),
        ])
        self.assertEqual([m.key for m in kept2], ['ship:heat_damage'])

    def test_heat_alert_is_spoken_again_after_the_window(self):
        w = _bare_worker()
        w._coalesce_heat_alerts([_msg('과열 경고', 80, 'ship:heat_warning')])
        w._coalesce_last_mono['heat'] -= w.HEAT_ALERT_COALESCE_S + 0.1
        kept, dropped = w._coalesce_heat_alerts([_msg('과열 경고', 80, 'ship:heat_warning')])
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])

    def test_combined_ship_computer_critical_alerts_never_dropped_with_heat_or_fuel(self):
        for lang in LANGS:
            with self.subTest(lang=lang), use_language(lang):
                # 1. Direct _coalesce_heat_alerts never drops combined multi-alert sc: messages.
                w = _bare_worker()
                w._coalesce_heat_alerts([_msg('Heat warning', 80, 'ship:heat_warning')])
                w._coalesce_heat_alerts([_msg('Main fuel tank empty', 90, 'ship:fuel_main_empty')])
                kept_h, _ = w._coalesce_heat_alerts([
                    _msg('Canopy breached. Warning! Heat levels critical', 100, 'sc:canopy_breached:1'),
                ])
                self.assertEqual(len(kept_h), 1)
                self.assertIn('Canopy breached', kept_h[0].text)
                kept_f, _ = w._coalesce_heat_alerts([
                    _msg('Main fuel tank drained. Incoming missile', 95, 'sc:fuel_drained:2'),
                ])
                self.assertEqual(len(kept_f), 1)
                self.assertIn('Incoming missile', kept_f[0].text)

                # 2. _poll_ship_computer_monitor strips redundant heat/fuel items per alert
                #    and still delivers Canopy breached / Incoming missile cleanly.
                delivered = []
                recorded = []

                class _StubSCMonitor:
                    def __init__(self, alert_seq):
                        self._seq = list(alert_seq)

                    def proximity_active(self):
                        return False

                    def recent_impact(self):
                        return False

                    def update(self, *args, **kwargs):
                        return self._seq.pop(0) if self._seq else []

                    def runtime_module_faults(self):
                        return ()

                w2 = _bare_worker()
                now = datetime(2026, 12, 4, 11, 0, tzinfo=timezone.utc)
                w2.engine = AccessibilityEngine(now=lambda: now)
                w2.engine.consume(Observation('b', 's', 1, now.isoformat(), 'status', 'Status', {
                    'event': 'Status', 'timestamp': now.isoformat(), 'Flags': 1 << 24, 'GuiFocus': 0,
                }))
                w2.stop = threading.Event()
                w2.controller = SimpleNamespace(verbosity='normal')
                w2.dashboard_gate = None
                w2.input_observer = SimpleNamespace(gate=SimpleNamespace(is_foreground_active=lambda: True))
                w2.state = {}
                w2.provider = None
                w2.proximity_beacon = None
                w2.obstacle_advisor = None
                w2.star_avoidance = None
                w2._fuel_burn = FuelBurnEstimator()
                w2._coalesce_last_mono = {'heat': time.monotonic(), 'fuel_main': time.monotonic()}
                w2._ship_computer_samples = queue.SimpleQueue()
                w2.ship_computer_monitor = _StubSCMonitor([
                    [('Canopy breached', 100, 'sc:canopy_breached'), ('Warning! Heat levels critical', 65, 'sc:right')],
                    [('Main fuel tank drained', 95, 'sc:fuel_drained'), ('Incoming missile', 90, 'sc:missile')],
                ])
                w2.record = lambda *a, **k: recorded.append((a, k))
                w2.deliver = lambda msgs: delivered.extend(msgs)

                w2._ship_computer_samples.put(SimpleNamespace(generic_message=None, proximity_alarm_state=0))
                w2._poll_ship_computer_monitor()
                self.assertEqual(len(delivered), 1)
                self.assertEqual(delivered[0].text, 'Canopy breached')
                self.assertTrue(any(
                    a[1] == 'speech_discarded' and a[2].get('reason') == 'heat_alert_coalesced'
                    for a, _ in recorded
                ))

                delivered.clear()
                recorded.clear()
                w2._ship_computer_samples.put(SimpleNamespace(generic_message=None, proximity_alarm_state=0))
                w2._poll_ship_computer_monitor()
                self.assertEqual(len(delivered), 1)
                self.assertEqual(delivered[0].text, 'Incoming missile')
                self.assertTrue(delivered[0].key.startswith('sc:missile:'))
                self.assertTrue(any(
                    a[1] == 'speech_discarded' and a[2].get('reason') == 'fuel_alert_coalesced'
                    for a, _ in recorded
                ))

                # 3. deliver() logs fuel_alert_coalesced for dropped fuel_main alerts.
                w3 = _bare_worker()
                w3.stop = threading.Event()
                w3.speech = None
                w3.transport = None
                w3.compass_align = None
                w3.state = {'speech_requests': 0}
                w3.message_is_current = lambda m: True
                rec3 = []
                w3.record = lambda *a, **k: rec3.append(a)
                w3.deliver([
                    _msg('Main fuel tank empty', 90, 'ship:fuel_main_empty'),
                    _msg('Main fuel tank drained', 95, 'sc:fuel_drained:99'),
                ])
                self.assertTrue(any(
                    r[1] == 'speech_discarded' and r[2].get('reason') == 'fuel_alert_coalesced'
                    for r in rec3
                ))


class FuelAwarenessTests(unittest.TestCase):
    def test_estimator_needs_real_samples_and_formats_concise_suffix(self):
        est = FuelBurnEstimator()
        t0 = datetime(2026, 12, 4, 10, 20, tzinfo=timezone.utc)
        est.observe(t0, 0.166, 0.29)
        self.assertIsNone(est.minutes_remaining())
        est.observe(t0 + timedelta(seconds=32), 0.166, 0.28)
        est.observe(t0 + timedelta(seconds=64), 0.166, 0.27)
        mins = est.minutes_remaining()
        self.assertIsNotNone(mins)
        self.assertAlmostEqual(mins, (0.436 / (0.02 / 64)) / 60, delta=1.0)
        # Refuel resets the window instead of producing a negative burn.
        est.observe(t0 + timedelta(seconds=90), 2.0, 0.3)
        self.assertIsNone(est.minutes_remaining())
        for lang, expected in (('ko', ', 약 8분 남음'), ('en', ', about 8 min left')):
            with self.subTest(lang=lang), use_language(lang):
                self.assertEqual(format_fuel_runtime(8.2), expected)
                self.assertEqual(format_fuel_runtime(None), '')

    def test_main_tank_exhaustion_announced_once_and_low_fuel_gets_runtime(self):
        for lang, phrase, unit in (('ko', '주 연료 탱크 비었음, 보조 탱크만 남음', '분 남음'),
                                   ('en', 'Main fuel tank empty, reservoir only', 'min left')):
            with self.subTest(lang=lang), use_language(lang):
                w = _bare_worker()
                w._fuel_burn = FuelBurnEstimator()
                w._prev_fuel_main = None
                t0 = datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc)

                def status(dt, main, res):
                    return {'event': 'Status', 'timestamp': dt.isoformat().replace('+00:00', 'Z'),
                            'Flags': 1 << 24, 'Fuel': {'FuelMain': main, 'FuelReservoir': res}}

                self.assertEqual(w._observe_status_fuel(status(t0, 0.02, 0.30)), [])
                self.assertEqual(w._observe_status_fuel(status(t0 + timedelta(seconds=40), 0.01, 0.29)), [])
                out = w._observe_status_fuel(status(t0 + timedelta(seconds=80), 0.0, 0.28))
                self.assertEqual(len(out), 1)
                self.assertTrue(out[0].text.startswith(phrase))
                self.assertIn(unit, out[0].text)
                self.assertEqual(w._observe_status_fuel(status(t0 + timedelta(seconds=120), 0.0, 0.27)), [])
                low = w._with_fuel_runtime([_msg('Fuel reserves at 10%', 80, 'sc:fuel_reserves:1')])
                self.assertIn(unit, low[0].text)

    def test_non_main_ship_vehicle_and_landed_or_hyperspace_reset_fuel_without_false_empty(self):
        t0 = datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc)
        cases = [
            ('srv', 1 << 26, 0, {'FuelMain': 0.0, 'FuelReservoir': 0.4}),
            ('fighter', 1 << 25, 0, {'FuelMain': 0.0, 'FuelReservoir': 0.0}),
            ('on_foot', 0, 1, None),
            ('landed', (1 << 24) | (1 << 1), 0, {'FuelMain': 0.0, 'FuelReservoir': 0.3}),
            ('hyperspace', (1 << 24) | (1 << 30), 0, {'FuelMain': 0.0, 'FuelReservoir': 0.3}),
        ]
        for label, flags, flags2, fuel in cases:
            with self.subTest(case=label):
                w = _bare_worker()
                w._fuel_burn = FuelBurnEstimator()
                w._prev_fuel_main = None
                for dt_s, fm, fr in ((0, 4.0, 0.30), (40, 3.9, 0.29)):
                    p = {
                        'event': 'Status',
                        'timestamp': (t0 + timedelta(seconds=dt_s)).isoformat().replace('+00:00', 'Z'),
                        'Flags': 1 << 24,
                        'Flags2': 0,
                        'Fuel': {'FuelMain': fm, 'FuelReservoir': fr},
                    }
                    self.assertEqual(w._observe_status_fuel(p), [])
                self.assertIsNotNone(w._fuel_burn.minutes_remaining())
                transition = {
                    'event': 'Status',
                    'timestamp': (t0 + timedelta(seconds=60)).isoformat().replace('+00:00', 'Z'),
                    'Flags': flags,
                    'Flags2': flags2,
                }
                if fuel is not None:
                    transition['Fuel'] = fuel
                self.assertEqual(w._observe_status_fuel(transition), [])
                self.assertIsNone(w._fuel_burn.minutes_remaining())
                self.assertIsNone(w._prev_fuel_main)

    def test_poll_resets_fuel_burn_on_fsd_jump_and_skips_rejected_status_payloads(self):
        from unittest.mock import patch

        t0 = datetime(2026, 12, 4, 10, 40, tzinfo=timezone.utc)
        for jump_ev in (
            {'event': 'FSDJump', 'StarSystem': 'Matet', 'FuelUsed': 2.5},
            {'event': 'StartJump', 'JumpType': 'Hyperspace', 'StarSystem': 'Matet'},
        ):
            with self.subTest(jump=jump_ev['event']):
                w = _poll_worker_stub(t0)

                # Pre-jump burn samples establish a steady supercruise burn rate.
                for dt_s, fm, fr in ((0, 8.0, 0.40), (40, 8.0, 0.38)):
                    w._observe_status_fuel({
                        'event': 'Status',
                        'timestamp': (t0 + timedelta(seconds=dt_s)).isoformat().replace('+00:00', 'Z'),
                        'Flags': 1 << 24,
                        'Fuel': {'FuelMain': fm, 'FuelReservoir': fr},
                    })
                self.assertIsNotNone(w._fuel_burn.minutes_remaining())

                class _StubReader:
                    reader_run_id = 'r1'

                    def __init__(self, samples):
                        self._samples = samples

                    def poll_samples(self, **_kw):
                        out = list(self._samples)
                        self._samples.clear()
                        return out

                    def drain_diagnostics(self):
                        return []

                def _consume_accept(ev, _it):
                    w.engine.last_rejection = None
                    return []

                w.controller = SimpleNamespace(consume_official=_consume_accept)
                w.readers = [('journal', _StubReader([{'payload': jump_ev}])), ('status', _StubReader([]))]
                with patch.object(common, 'executable_signature', return_value='sig'), \
                     patch.object(poll_loop, 'ordered_official_batch', side_effect=lambda s, d, **k: [('sample', x) for x in s]), \
                     patch.object(poll_loop, 'append_official_sample', side_effect=lambda rec, it, **k: {'kind': it['payload']['event'], 'payload': it['payload']}):
                    w.poll(_owner_verified=True)
                self.assertIsNone(w._fuel_burn.minutes_remaining())
                self.assertIsNone(w._prev_fuel_main)

                # Rejected Status payload (e.g. stale FuelMain=0.0) must NEVER mutate _fuel_burn or emit fuel_main_empty.
                w._observe_status_fuel({
                    'event': 'Status',
                    'timestamp': (t0 + timedelta(seconds=80)).isoformat().replace('+00:00', 'Z'),
                    'Flags': 1 << 24,
                    'Fuel': {'FuelMain': 5.0, 'FuelReservoir': 0.35},
                })
                delivered = []
                w.deliver = lambda msgs: delivered.extend(msgs)

                def _consume_reject(ev, _it):
                    w.engine.last_rejection = 'official_timestamp_reversed'
                    return []

                w.controller = SimpleNamespace(consume_official=_consume_reject)
                w.readers = [('journal', _StubReader([])), ('status', _StubReader([{'payload': {
                    'event': 'Status',
                    'timestamp': (t0 + timedelta(seconds=120)).isoformat().replace('+00:00', 'Z'),
                    'Flags': 1 << 24,
                    'Fuel': {'FuelMain': 0.0, 'FuelReservoir': 0.34},
                }}]))]
                with patch.object(common, 'executable_signature', return_value='sig'), \
                     patch.object(poll_loop, 'ordered_official_batch', side_effect=lambda s, d, **k: [('sample', x) for x in s]), \
                     patch.object(poll_loop, 'append_official_sample', side_effect=lambda rec, it, **k: {'kind': 'Status', 'payload': it['payload']}):
                    w.poll(_owner_verified=True)
                self.assertEqual(delivered, [])
                self.assertEqual(w._prev_fuel_main, 5.0)
                self.assertIsNone(w._fuel_burn.minutes_remaining())


class DockingAndCompassTests(unittest.TestCase):
    def test_departure_pad_hologram_without_docking_grant_is_silent(self):
        snap = SimpleNamespace(mode=2, active=True, docked_native=False, is_aligned=False,
                               pad_x=1.0, pad_y=5.0, pad_z=1.0, orient_error=0.0)
        for lang, gear in (('ko', '랜딩 기어 수납 상태'), ('en', 'landing gear retracted')):
            with self.subTest(lang=lang), use_language(lang):
                mon = ManualDockingMonitor()
                silent = mon.update(snap, landing_gear=False, docking_granted=False, now_mono=1.0)
                self.assertEqual(silent.alerts, ())
                self.assertFalse(silent.pad_active)
                granted = mon.update(snap, landing_gear=False, pad_number=13, docking_granted=True, now_mono=2.0)
                self.assertEqual(len(granted.alerts), 1)
                self.assertIn(gear, granted.alerts[0][0])
                self.assertNotIn(' L', granted.alerts[0][0].replace('Landing', ''))

    def test_departure_pad_hologram_does_not_enable_docking_beacon_or_pad_live(self):
        snap = SimpleNamespace(mode=2, active=True, docked_native=False, is_aligned=False,
                               pad_x=1.0, pad_y=5.0, pad_z=1.0, orient_error=0.0)
        pad_updates = []

        class _StubBeacon:
            enabled = False

            def update_pad(self, s):
                pad_updates.append(s)

            def set_enabled(self, v):
                self.enabled = bool(v)

        w = _bare_worker()
        w.docking_beacon = _StubBeacon()
        w._docking_samples = queue.SimpleQueue()
        w._docking_granted_active = False
        w._docking_pad_live = False

        # Undocked / auto-launch departure pad hologram: must stay inactive and pass None to beacon.
        w._on_docking_sample(snap)
        self.assertFalse(w._docking_pad_live)
        self.assertEqual(pad_updates, [None])

        # Once DockingGranted is active, pad hologram activates normally.
        w._docking_granted_active = True
        w._on_docking_sample(snap)
        self.assertTrue(w._docking_pad_live)
        self.assertEqual(pad_updates[-1], snap)

    def test_unlocked_station_supercruise_exit_does_not_arm_flight_monitor_station_drop(self):
        from unittest.mock import patch

        t0 = datetime(2026, 12, 4, 11, 10, tzinfo=timezone.utc)
        w = _poll_worker_stub(t0)
        w.controller = SimpleNamespace(consume_official=lambda ev, it: [])

        class _StubReader:
            reader_run_id = 'r1'

            def __init__(self, samples):
                self._samples = samples

            def poll_samples(self, **_kw):
                out = list(self._samples)
                self._samples.clear()
                return out

            def drain_diagnostics(self):
                return []

        # Unlocked station-named SupercruiseExit must NOT arm _station_drop_armed.
        w.readers = [
            ('journal', _StubReader([
                {'payload': {'event': 'SupercruiseExit', 'Body': 'Coelho Station', 'BodyType': 'Station'}},
            ])),
            ('status', _StubReader([])),
        ]
        with patch.object(common, 'executable_signature', return_value='sig'), \
             patch.object(poll_loop, 'ordered_official_batch', side_effect=lambda s, d, **k: [('sample', x) for x in s]), \
             patch.object(poll_loop, 'append_official_sample', side_effect=lambda rec, it, **k: {'kind': it['payload']['event'], 'payload': it['payload']}):
            w.poll(_owner_verified=True)
        self.assertFalse(w.flight_monitor._station_drop_armed)

        # Locked SupercruiseDestinationDrop + SupercruiseExit MUST arm _station_drop_armed.
        w.readers = [
            ('journal', _StubReader([
                {'payload': {'event': 'SupercruiseDestinationDrop', 'Type': 'Coelho Station', 'Threat': 0}},
                {'payload': {'event': 'SupercruiseExit', 'Body': 'Coelho Station', 'BodyType': 'Station'}},
            ])),
            ('status', _StubReader([])),
        ]
        with patch.object(common, 'executable_signature', return_value='sig'), \
             patch.object(poll_loop, 'ordered_official_batch', side_effect=lambda s, d, **k: [('sample', x) for x in s]), \
             patch.object(poll_loop, 'append_official_sample', side_effect=lambda rec, it, **k: {'kind': it['payload']['event'], 'payload': it['payload']}):
            w.poll(_owner_verified=True)
        self.assertTrue(w.flight_monitor._station_drop_armed)

    def test_manual_compass_read_restarts_whisper_cooldown(self):
        w = _bare_worker()
        w.provider = None
        w.deliver = lambda msgs: None
        w.record = lambda *a, **k: None
        w._last_whisper_mono = 0.0
        w._last_whispered_input_ns = 0
        w._human_input_probe = lambda: (False, 987654321)
        before = time.monotonic()
        with use_language('en'):
            w._handle_compass_angle_hotkey()
        self.assertGreaterEqual(w._last_whisper_mono, before)
        self.assertEqual(w._last_whispered_input_ns, 987654321)


class MenuAndDashboardTests(unittest.TestCase):
    def test_rebuy_loss_warning_spoken_on_entry_not_on_every_move(self):
        for lang, warn in (('ko', '경고: 기존 함선 영구 손실 위험'), ('en', 'Warning: permanent loss of current ship')):
            with self.subTest(lang=lang), use_language(lang):
                desc = '0 Cr, 108,906 Cr, Choosing a Free Sidewinder will cause the permanent loss'
                first = UIFocusSnapshot(
                    screen_kind='insurance_menu', root_class='DeathInsuranceMenu2App', screen_label='Rebuy',
                    section_name='dashboard', section_label=None, popup_label=None,
                    control_name='largeOne', control_class='PanelButtonLarge',
                    texts=(warn, 'Vessel Selection', 'Free', 'Sidewinder'), description=desc,
                )
                crew = UIFocusSnapshot(
                    screen_kind='insurance_menu', root_class='DeathInsuranceMenu2App', screen_label='Rebuy',
                    section_name='dashboard', section_label=None, popup_label=None,
                    control_name='crewButton', control_class='PanelButtonSmall',
                    texts=(warn, 'Crew'), description=desc,
                )
                entry = format_ui_focus(first)
                self.assertIn(warn, entry)
                self.assertIn('Choosing a Free Sidewinder', entry)
                moved = format_ui_focus(crew, prev_obs=first)
                self.assertEqual(moved, 'Crew')
                self.assertIn(warn, format_ui_focus(crew, prev_obs=first, full=True))
                # Entering a confirmation popup MUST re-announce the permanent-ship-loss warning.
                confirm_popup = UIFocusSnapshot(
                    screen_kind='insurance_menu', root_class='DeathInsuranceMenu2App', screen_label='Rebuy',
                    section_name='dashboard', section_label=None, popup_label='Confirm',
                    control_name='confirmBtn', control_class='Button',
                    texts=(warn, 'Confirm'), description=desc,
                )
                popup_entry = format_ui_focus(confirm_popup, prev_obs=first)
                self.assertIn(warn, popup_entry)
                self.assertIn('Choosing a Free Sidewinder', popup_entry)
                # Moving to another button inside the SAME confirmation popup keeps speech concise.
                cancel_popup = UIFocusSnapshot(
                    screen_kind='insurance_menu', root_class='DeathInsuranceMenu2App', screen_label='Rebuy',
                    section_name='dashboard', section_label=None, popup_label='Confirm',
                    control_name='cancelBtn', control_class='Button',
                    texts=(warn, 'Cancel'), description=desc,
                )
                self.assertEqual(format_ui_focus(cancel_popup, prev_obs=confirm_popup), 'Cancel')

    def test_mission_detail_reads_verified_destination_and_remaining_time(self):
        now = datetime(2026, 12, 4, 11, 44, 30, tzinfo=timezone.utc)
        for lang, dest, left in (('ko', '목적지 Matet, Coelho Station', '남은 시간 3시간 12분'),
                                 ('en', 'destination Matet, Coelho Station', '3 h 12 min left')):
            with self.subTest(lang=lang), use_language(lang):
                engine = AccessibilityEngine(now=lambda: now)
                dash = ShipDashboard(engine)
                engine.consume(Observation('b', 's', 1, now.isoformat(), 'journal', 'MissionAccepted', {
                    'event': 'MissionAccepted', 'timestamp': now.isoformat(), 'MissionID': 7,
                    'Name': 'Mission_Courier', 'LocalisedName': 'Courier Job Available',
                    'DestinationSystem': 'Matet', 'DestinationStation': 'Coelho Station',
                    'Expiry': (now + timedelta(hours=3, minutes=12, seconds=20)).isoformat().replace('+00:00', 'Z'),
                }))
                items = {it.id: it for it in dash._build_category_items('cargo_missions')}
                self.assertNotIn(dest, items['cm.missions'].value_text)  # browse stays concise
                self.assertIn(dest, items['cm.missions'].detail_text)
                self.assertIn(left, items['cm.missions'].detail_text)
                # A later Missions snapshot keeps the verified accept-time details.
                engine.consume(Observation('b', 's', 2, now.isoformat(), 'journal', 'Missions', {
                    'event': 'Missions', 'timestamp': now.isoformat(),
                    'Active': [{'MissionID': 7, 'Name': 'Mission_Courier_name', 'Expires': 11000}],
                }))
                items2 = {it.id: it for it in dash._build_category_items('cargo_missions')}
                self.assertIn(dest, items2['cm.missions'].detail_text)

    def test_mission_detail_never_invents_missing_fields(self):
        now = datetime(2026, 12, 4, 11, 0, tzinfo=timezone.utc)
        with use_language('en'):
            engine = AccessibilityEngine(now=lambda: now)
            dash = ShipDashboard(engine)
            engine.consume(Observation('b', 's', 1, now.isoformat(), 'journal', 'Missions', {
                'event': 'Missions', 'timestamp': now.isoformat(),
                'Active': [{'MissionID': 9, 'Name': 'Mission_Courier_name'}],
            }))
            detail = {it.id: it for it in dash._build_category_items('cargo_missions')}['cm.missions'].detail_text
            self.assertNotIn('destination', detail)
            self.assertNotIn('left', detail)

    def test_coordinates_in_space_are_one_concise_fact(self):
        now = datetime(2026, 12, 4, 11, 16, tzinfo=timezone.utc)
        for lang, fact in (('ko', '행성 좌표 없음'), ('en', 'No planetary coordinates')):
            with self.subTest(lang=lang), use_language(lang):
                engine = AccessibilityEngine(now=lambda: now)
                dash = ShipDashboard(engine)
                engine.consume(Observation('b', 's', 1, now.isoformat(), 'status', 'Status', {
                    'event': 'Status', 'timestamp': now.isoformat(), 'Flags': (1 << 24) | (1 << 4), 'GuiFocus': 0,
                }))
                nav = {it.id: it for it in dash._build_category_items('navigation')}
                self.assertEqual(nav['nav.position'].value_text, fact)

    def test_coordinates_preserve_native_ram_altitude_when_status_has_no_latlon(self):
        now = datetime(2026, 12, 4, 11, 16, tzinfo=timezone.utc)
        native_snap = SimpleNamespace(
            assist=SimpleNamespace(has_native_altitude=True, native_altitude_m=2450.0),
            nav_target=None,
        )
        for lang, expected_alt, absent in (('ko', '고도 2450m', '행성 좌표 없음'),
                                           ('en', 'altitude 2450 m', 'No planetary coordinates')):
            with self.subTest(lang=lang), use_language(lang):
                engine = AccessibilityEngine(now=lambda: now)
                dash = ShipDashboard(engine, ship_state_snapshot_getter=lambda: native_snap)
                engine.consume(Observation('b', 's', 1, now.isoformat(), 'status', 'Status', {
                    'event': 'Status', 'timestamp': now.isoformat(), 'Flags': (1 << 24) | (1 << 4), 'GuiFocus': 0,
                }))
                nav = {it.id: it for it in dash._build_category_items('navigation')}
                self.assertIn(expected_alt, nav['nav.position'].value_text)
                self.assertNotIn(absent, nav['nav.position'].value_text)


if __name__ == '__main__':
    unittest.main()
