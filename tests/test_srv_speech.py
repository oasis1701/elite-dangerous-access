"""The lines that the mod says by itself while the pilot drives, and what is left out."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.runtime.assists import AssistsMixin
from elite_access.runtime.dashboard_sync import DashboardSyncMixin
from elite_access.srv.speech import DriveSpeech, DriveState
from native.scaleform.models import HudTelemetrySnapshot
from test_srv_destination import POINTER
from test_srv_drive import Clock, _Worker
from test_ground_map import pose
from test_srv_switches import TURRET, _Provider, _Sync

class _Cockpit(DashboardSyncMixin, _Sync):
    """The part of the worker that switches the readings of the cockpit on and off."""

    vehicle = 'ship'
    _hud_monitor_active = _sc_monitor_active = False
    _hud_monitor_topic, _hud_monitor_interval_s, _sc_monitor_interval_s = 'distance', 1.25, 1.0
    _last_valid_near_planet_mono, _last_fsd_jump_arrival_mono = 0.0, -1e9

    def __init__(self):
        super().__init__()
        self.dashboard_gate = SimpleNamespace(is_open=False, configure=lambda **_more: None)
        self.engine = SimpleNamespace(read_state=lambda _id: SimpleNamespace(status='current', value=False, evidence=()))
        self._on_srv_gauge = lambda _x: 'on_srv_gauge'
        self._flight_hud_samples = SimpleNamespace(put=lambda _x: 'samples')
        self._ship_computer_samples = SimpleNamespace(put=lambda _x: None)
        self.provider = _Gauges()

    def _read_valid_state(self, state):
        return {'context.vehicle': self.vehicle, 'navigation.gui_focus': 0}.get(state, False)

    def _is_in_game_cockpit(self):
        return True

    def _engine_catalog_revision(self):
        return None

    def _bindings_fingerprint(self):
        return ()

    def _build_dashboard_sync_key(self, **_more):
        return ()

    def _resolve_toggle_binding(self, _vehicle):
        return 0xBF, False

    def _refresh_flight_flags_cache(self):
        return {}

    def _resolve_live_compass_snapshot(self, snapshot, **_more):
        return snapshot

    def _radar_combat_flags(self):
        return False, False, False, False

    def _is_game_foreground(self):
        return True

    def _sync_dashboard_assists_and_monitors(self, **_more):
        pass


class _Restarted(AssistsMixin, _Worker):
    """The mod has just been started, and the beacon is still off."""

    def __init__(self, clock, **more):
        super().__init__(clock, **more)
        self._manual_beacon_enabled = False
        self.spatial_beacon.status.return_value = {}

    def _ensure_beacon_and_align(self):
        pass

    def _sync_dashboard_context(self):
        pass


class _Gauges(_Provider):
    def __getattribute__(self, name):
        if name == 'set_hud_monitoring':
            def switch(enabled, **more):
                self.on['hud'], self.hud = enabled, more
            return switch
        return super().__getattribute__(name)


REST = DriveState(throttle=0.0, hull_pct=60, forward_ms=0.0, lean_deg=5.0, braking=False)


class SpeechTests(unittest.TestCase):
    def setUp(self):
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)
        self.speech = DriveSpeech()
        self.said = []

    def hear(self, *steps, every=0.3, start=0.0):
        """What is said at each step, as (time, text)."""
        out = []
        for i, state in enumerate(steps):
            now = start + i * every
            out += [(round(now, 1), text) for text, _priority, _key in self.speech.update(state, now)]
        return out

    # --- throttle ---------------------------------------------------------------------------------------------

    def throttle(self, *shares, speed=5.0):
        return [text for _at, text in self.hear(*(replace(REST, throttle=s, forward_ms=speed) for s in shares))]

    def test_throttle_is_said_when_it_rests(self):
        self.assertEqual(self.throttle(0.0, 0.1, 0.2, 0.3, 0.3, 0.3, 0.3), ['Throttle 30%'])

    def test_throttle_in_reverse_and_back_to_zero(self):
        self.assertEqual(self.throttle(0.0, -0.4, -0.4, 0.0078, 0.0078), ['Reverse throttle 40%', 'Throttle 0%'])

    def test_first_throttle_is_not_said(self):
        self.assertEqual(self.throttle(0.5, 0.5, 0.5), [])

    def test_a_trembling_stick_is_not_said(self):
        self.assertEqual(self.throttle(0.3, 0.3, 0.31, 0.31, 0.3, 0.3, 0.32, 0.32), [])

    # --- hull -------------------------------------------------------------------------------------------------

    def hull(self, *shares):
        return self.hear(*(replace(REST, hull_pct=h) for h in shares))

    def test_hull_after_the_last_drop(self):
        self.assertEqual(self.hull(60, 57, 52, 52, 52, 52, 52), [(1.2, 'Hull 52 percent')])

    def test_hull_that_rises_or_is_new_is_not_said(self):
        self.assertEqual(self.hull(60, 60, None, 80, 80, 80, 80), [])

    # --- standing still ---------------------------------------------------------------------------------------

    def stuck(self, seconds, **more):
        state = replace(REST, throttle=0.5, **more)
        return [(at, text) for at, text in self.hear(*[state] * int(seconds / 0.5), every=0.5) if text == 'Not moving']

    def test_not_moving(self):
        self.assertEqual(self.stuck(14), [(2.0, 'Not moving'), (12.0, 'Not moving')])

    def test_not_moving_is_silent_at_zero_braking_and_on_the_side(self):
        self.assertEqual(self.stuck(14, braking=True), [])
        self.assertEqual(self.stuck(14, lean_deg=100.0), [])
        self.speech = DriveSpeech()
        self.assertEqual(self.hear(*[REST] * 30, every=0.5), [])

    def test_a_short_stop_is_not_said(self):
        stop, roll = replace(REST, throttle=0.5), replace(REST, throttle=0.5, forward_ms=3.0)
        self.assertEqual(self.hear(*[stop, stop, stop, roll] * 5, every=0.5), [])

    # --- on its side ------------------------------------------------------------------------------------------

    def test_on_its_side_and_upright(self):
        lying, standing = replace(REST, lean_deg=109.0), REST
        heard = self.hear(*[standing] * 2, *[lying] * 10, *[standing] * 5)
        self.assertEqual([text for _at, text in heard], ['On its side', 'Upright'])
        self.assertAlmostEqual(heard[0][0], 1.8, places=1)  # a second after it fell over

    def test_a_steep_slope_and_a_jump_are_not_its_side(self):
        self.assertEqual(self.hear(*[replace(REST, lean_deg=40.0)] * 10), [])
        self.assertEqual(self.hear(*[replace(REST, lean_deg=None)] * 10, start=10.0), [])  # in the air

    # --- boarding ---------------------------------------------------------------------------------------------

    def board(self, *lights):
        return [text for _at, text in self.hear(*(replace(REST, can_board=light) for light in lights))]

    def test_board_ship_comes_with_the_light(self):
        self.assertEqual(self.board(True, True, True, False, False, *[False] * 10, True, True, True), ['Board Ship'])

    def test_the_light_that_is_on_at_the_start_or_flickers_is_not_said_again(self):
        self.assertEqual(self.board(True, True, True, True), [])
        self.assertEqual(self.board(*[False] * 12, True, True, False, True, True, False, True, True), ['Board Ship'])
        self.assertEqual(self.board(None, None), [])

    # --- another window ---------------------------------------------------------------------------------------

    def test_other_window(self):
        stuck = replace(REST, throttle=0.5)
        self.hear(*[stuck] * 3, every=0.5)
        self.speech.pause()
        self.assertEqual([text for _at, text in self.hear(*[stuck] * 3, every=0.5, start=60.0)], [])
        self.assertEqual([at for at, _text in self.hear(stuck, stuck, start=61.5, every=0.5)], [62.0])

    def test_hull_lost_behind_another_window_is_said_afterwards(self):
        self.hull(60, 60)
        self.speech.pause()
        self.assertEqual([t for _a, t in self.hear(*[replace(REST, hull_pct=40)] * 4, start=60.0)], ['Hull 40 percent'])


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        for cleanup in (use_language('en'), mock.patch('time.monotonic', self.clock)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def test_gauge_and_pose_come_together(self):
        worker = _Worker(self.clock)
        worker.start()
        for desired in (0.0, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4):
            worker._on_srv_gauge(HudTelemetrySnapshot(throttle_desired=desired, throttle_top=1.0, hull_text='60%', brake_light='neutral'))
            worker.go([0.0, 0.0], speed=0.0)
        self.assertEqual(worker.spoken, ['Throttle 40%', 'Not moving'])

    def test_brake_light_keeps_it_quiet(self):
        worker = _Worker(self.clock)
        worker.start()
        for _ in range(20):
            worker._on_srv_gauge(HudTelemetrySnapshot(throttle_desired=0.4, hull_text='60%', brake_light='blue'))
            worker.go([0.0, 0.0], speed=0.0)
        self.assertEqual(worker.spoken, [])

    def test_lying_on_its_side(self):
        worker = _Worker(self.clock)
        worker.start()
        lying = pose(0, 0, speed=0.0)
        lying = replace(lying, roof=tuple(-u for u in lying.right), right=lying.roof)
        for _ in range(12):
            worker._on_srv_gauge(HudTelemetrySnapshot(throttle_desired=0.0, hull_text='60%'))
            worker.sample(lying)
        self.assertEqual(worker.spoken, ['On its side'])

    def test_target_in_the_srv_is_named(self):
        worker = _Worker(self.clock)
        worker.start()
        worker.spoken.clear()
        worker.objects = (TURRET,)
        for _ in range(20):
            worker.go([1.0], speed=5.0)
            worker._poll_beacon_line(self.clock.now)
        self.assertEqual(worker.spoken, ['Beacon on target, Defence Turret'])
        worker.objects = (replace(TURRET, key=('contact', 9), name='Generator'),)
        for _ in range(20):
            worker.go([1.0], speed=5.0)
            worker._poll_beacon_line(self.clock.now)
        self.assertEqual(worker.spoken[1:], ['Beacon on target, Generator'])

    def test_a_missed_reading_does_not_name_the_target_again(self):
        worker = _Worker(self.clock, TURRET)
        worker.objects = (TURRET,)
        worker.start()
        for _ in range(3):
            worker.go([1.0] * 3, speed=5.0, objects=())
            worker.go([1.0] * 8, speed=5.0)
        self.assertEqual(worker.heard('Beacon on'), ['Beacon on target, Defence Turret'])
        worker.go([1.0] * 12, speed=5.0, objects=())
        worker.go([1.0] * 8, speed=5.0)
        self.assertEqual(len(worker.heard('Beacon on')), 2)

    def test_the_hull_of_the_ship_is_not_said_after_boarding(self):
        worker = _Worker(self.clock)
        worker.start()
        worker._on_srv_gauge(HudTelemetrySnapshot(throttle_desired=0.0, hull_text='60%'))
        worker.go([0.0] * 3, speed=0.0)
        for _ in range(12):  # the SRV is gone, and the gauges are those of the ship already
            self.clock.now += 0.1
            worker._on_srv_sample(None, ())
            worker._on_srv_gauge(HudTelemetrySnapshot(throttle_desired=0.0, hull_text='45%'))
            worker._poll_srv_drive()
        self.assertEqual(worker.spoken, [])

    def test_the_waypoint_is_not_called_target(self):
        worker = _Worker(self.clock)
        worker.start()
        for _ in range(12):
            worker.go([1.0], speed=5.0, compass=POINTER)
            worker._poll_beacon_line(self.clock.now)
        self.assertEqual(worker.spoken, ['Beacon on waypoint'])

    def test_the_beacon_is_on_after_a_restart_in_the_srv(self):
        for vehicle in ('srv', 'on_foot', 'fighter'):
            worker = _Restarted(self.clock, vehicle=vehicle)
            worker._switch_beacon_on_by_default()
            self.assertEqual(worker._manual_beacon_enabled, vehicle != 'fighter')

    def test_target_is_named_without_the_beacon_too(self):
        worker = _Worker(self.clock)
        worker.start()
        worker.spatial_beacon.enabled = False
        worker.objects = (TURRET,)
        worker.go([1.0] * 10, speed=5.0)
        self.assertEqual(worker.spoken, ['Target, Defence Turret'])

    def test_gravity_comes_from_the_planet_display(self):
        worker = _Worker(self.clock)
        asked = []
        worker._refresh_owner_after_blocking_call = lambda: True
        worker.provider.request_orbital_snapshot = lambda **_more: asked.append(1) or SimpleNamespace(gravity_g=0.1 if len(asked) > 1 else None)
        worker.start()
        self.assertEqual((worker._gravity_here(), len(asked)), (None, 1))
        self.clock.now += 20.0
        worker.go([0.0] * 4, speed=0.0)
        self.assertEqual((worker._gravity_here(), len(asked)), (0.1, 2))
        self.clock.now += 60.0
        worker.go([0.0] * 4, speed=0.0)
        self.assertEqual(len(asked), 2)

    def test_journal_hull_line_is_not_said_twice(self):
        worker = _Worker(self.clock)
        messages = [SimpleNamespace(key='ship:hull_damage'), SimpleNamespace(key='other')]
        self.assertEqual(worker._without_srv_echo('HullDamage', {'PlayerPilot': True}, messages), messages)  # nothing reads the hull yet
        worker.start()
        worker._on_srv_gauge(HudTelemetrySnapshot(throttle_desired=0.0, hull_text='60%'))
        worker._poll_srv_drive()
        self.assertEqual(worker._without_srv_echo('HullDamage', {'PlayerPilot': True}, messages), messages[1:])
        self.assertEqual(worker._without_srv_echo('HullDamage', {'PlayerPilot': False}, messages), messages)  # the ship

    def test_gauge_and_prompts_are_read_in_the_srv(self):
        sync = _Cockpit()
        for vehicle, topic, gauge in (('srv', 'srv', 'on_srv_gauge'), ('ship', 'summary', 'samples'), ('srv', 'srv', 'on_srv_gauge')):
            sync.vehicle = vehicle
            sync._sync_dashboard_context()
            self.assertEqual((sync.provider.hud['topic'], sync.provider.hud['callback']('x')), (topic, gauge))
            self.assertTrue(sync.provider.on['ship_computer'])
        sync.vehicle = 'on_foot'
        sync._sync_dashboard_context()
        self.assertFalse(sync.provider.on['hud'])
        self.assertTrue(sync.provider.on['ship_computer'])  # the prompts on foot come from there too


if __name__ == '__main__':
    unittest.main()
