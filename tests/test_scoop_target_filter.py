"""The canister being scooped must never raise an obstacle warning, a hum or a detour."""
from __future__ import annotations

from dataclasses import replace
import math
import queue
from threading import Event, RLock, Thread, get_ident
import time
from types import SimpleNamespace
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.enhanced_beacon import EnhancedBeaconRouter
from elite_access.obstacle_avoidance import FlightTrajectoryRecorder, ObstacleAvoidanceAdvisor
from elite_access.runtime import ProductWorker
from elite_access.runtime.radar_compass import RadarCompassMixin
from elite_access.scoop_target_filter import ScoopTargetFilter, is_scoop_target
from elite_access.ship_computer_monitor import ShipComputerMonitor
from native.collision_bridge import CollisionSpatialSnapshot
from native.scaleform.models import CompassSnapshot


def _canister(
    distance: str | None = '48m', vector=(0.0, 0.995, -0.1), source='cargo_scoop', active=True, behind=False,
) -> CompassSnapshot:
    return CompassSnapshot(
        active=active, in_front=not behind, scoop_out_of_cone=behind, prev_dir=1, vector=vector, validated=True, source=source,
        target_name='Encrypted Data Storage', target_distance=distance,
    )


def _collision(impact=0, proximity=0, distance=None, ruf=None) -> CollisionSpatialSnapshot:
    return CollisionSpatialSnapshot(
        ship_position=(0.0, 0.0, 0.0), ship_right=(1.0, 0.0, 0.0), ship_up=(0.0, 1.0, 0.0), ship_forward=(0.0, 0.0, 1.0),
        impact_state=impact, proximity_state=proximity, impact_distance_m=distance, impact_local_ruf=ruf,
        escape_local_ruf=(0.0, 1.0, 0.0) if impact else None, escape_direction_code='up' if impact else None,
    )


PROX = _collision(proximity=1)
AHEAD_155 = _collision(impact=1, distance=155.4, ruf=(1.0, -8.0, 155.0))


def without_scoop_target(col, cmp_snap):
    return ScoopTargetFilter().apply(col, cmp_snap, 1.0)


class ScoopTargetMatchTests(unittest.TestCase):
    def test_readings_that_fit_the_canister(self):
        for name, col, cmp_snap in (
            ('proximity close in', PROX, _canister('48m')),
            ('earliest proximity reported in issue 28', PROX, _canister('93m')),
            ('impact 10 m short and 17 degrees off', _collision(1, 1, 27.0, (8.0, 0.0, 26.0)), _canister('37m', (0.0, 1.0, 0.0))),
            ('impact at the same range and direction', AHEAD_155, _canister('161m')),
            ('direction ignored when very close', _collision(2, 2, 6.0, (6.0, 0.0, 0.5)), _canister('12m')),
        ):
            with self.subTest(name=name):
                self.assertTrue(is_scoop_target(col, cmp_snap))
                cleared = without_scoop_target(col, cmp_snap)
                self.assertEqual((cleared.impact_state, cleared.proximity_state, cleared.impact_distance_m), (0, 0, None))
                self.assertEqual(cleared.ship_position, col.ship_position)

    def test_tracked_cargo_that_the_scoop_is_led_to_counts_like_the_panel(self):
        to_the_right = (math.sin(math.radians(40.0)), math.cos(math.radians(40.0)), 0.0)
        tracked = replace(_canister('42m', to_the_right, source='tracked'), azimuth_deg=40.0)
        self.assertFalse(is_scoop_target(PROX, tracked))  # the scoop is in, so it is something to keep clear of
        led = replace(tracked, scoop_path_error=6.0)
        self.assertTrue(is_scoop_target(PROX, led))
        self.assertTrue(is_scoop_target(_collision(1, 0, 42.0, (27.0, 0.0, 32.2)), led))  # its angle is a real one, unlike the panel's
        self.assertFalse(is_scoop_target(_collision(1, 0, 42.0, (-6.0, 0.0, 41.5)), led))

    def test_other_objects_still_count(self):
        for name, col, cmp_snap in (
            ('something in between', _collision(2, 1, 20.0, (0.0, 0.0, 20.0)), _canister('161m')),
            ('same range, other direction', _collision(1, 0, 155.0, (150.0, 0.0, 40.0)), _canister('161m')),
            ('proximity while the canister is far', PROX, _canister('193m')),
            ('rock ahead, missed canister behind', _collision(2, 0, 45.0, (0.0, 0.0, 45.0)),
             _canister('25m', (0.0, -1.0, 0.0), behind=True)),
            ('rock close ahead, missed canister behind', _collision(2, 0, 25.0, (0.0, 0.0, 25.0)),
             _canister('25m', (0.0, -1.0, 0.0), behind=True)),
            ('rock well beyond a close canister', _collision(2, 0, 45.0, (30.0, 0.0, 33.0)), _canister('25m')),
            ('impact without a direction, close in', _collision(2, 0, 20.0, None), _canister('25m')),
            ('impact without a distance', _collision(1, 0), _canister('48m')),
            ('impact without a direction', _collision(1, 0, 155.0, None), _canister('161m')),
            ('ordinary destination', PROX, _canister('48m', source='compass')),
            ('nothing to scoop', PROX, _canister('48m', active=False)),
            ('distance unknown', PROX, _canister(None)),
            ('no guidance', PROX, None),
        ):
            with self.subTest(name=name):
                self.assertIs(without_scoop_target(col, cmp_snap), col)
        self.assertIsNone(without_scoop_target(None, _canister()))


class PanelDirectionTests(unittest.TestCase):
    def test_panel_angles_are_halved_before_comparing(self):
        # 20 degrees on the panel's doubled scale is about 10 real degrees to the right.
        canister = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, vector=(0.342, 0.94, 0.0), azimuth_deg=20.0, off_axis_deg=20.0,
            validated=True, source='cargo_scoop', scoop_path_error=9.0, target_distance='100m',
        )
        for degrees, fits in ((-12.0, True), (10.0, True), (40.0, False)):
            a = math.radians(degrees)
            col = _collision(1, 0, 100.0, (100.0 * math.sin(a), 0.0, 100.0 * math.cos(a)))
            with self.subTest(degrees=degrees):
                self.assertEqual(is_scoop_target(col, canister), fits)


class JustCollectedTests(unittest.TestCase):
    GONE = _canister(None, active=False)

    def test_leftover_proximity_is_ignored_for_a_moment(self):
        scoop = ScoopTargetFilter()
        self.assertEqual(scoop.apply(PROX, _canister('6m'), 10.0).proximity_state, 0)
        self.assertEqual(scoop.apply(PROX, self.GONE, 11.0).proximity_state, 0)
        self.assertEqual(scoop.apply(PROX, None, 12.0).proximity_state, 0)
        self.assertIs(scoop.apply(PROX, self.GONE, 13.5), PROX)

    def test_a_located_object_counts_even_then(self):
        scoop = ScoopTargetFilter()
        scoop.apply(PROX, _canister('6m'), 10.0)
        rock = _collision(2, 1, 40.0, (0.0, 0.0, 40.0))
        self.assertIs(scoop.apply(rock, self.GONE, 10.5), rock)
        impact = _collision(1, 0)
        self.assertIs(scoop.apply(impact, self.GONE, 10.6), impact)

    def test_a_clear_reading_is_passed_on_and_still_marks_a_close_canister(self):
        scoop, clear = ScoopTargetFilter(), _collision()
        self.assertIs(scoop.apply(clear, _canister('6m'), 10.0), clear)
        self.assertEqual(scoop.apply(PROX, self.GONE, 11.0).proximity_state, 0)

    def test_no_grace_without_a_close_canister(self):
        scoop = ScoopTargetFilter()
        scoop.apply(AHEAD_155, _canister('161m'), 10.0)
        self.assertIs(scoop.apply(PROX, self.GONE, 10.5), PROX)


class ScoopApproachTests(unittest.TestCase):
    def test_beacon_keeps_pointing_at_the_canister(self):
        for col, cmp_snap in ((PROX, _canister('48m')), (AHEAD_155, _canister('161m'))):
            with self.subTest(distance=cmp_snap.target_distance):
                before = EnhancedBeaconRouter().evaluate(cmp_snap, collision_snap=col, speed_text='20', now_mono=1.0)
                self.assertTrue(before.colliders)  # the hum
                self.assertFalse(before.detour_active)
                after = EnhancedBeaconRouter().evaluate(
                    cmp_snap, collision_snap=without_scoop_target(col, cmp_snap), speed_text='20', now_mono=1.0)
                self.assertFalse(after.colliders or after.detour_active)
                self.assertIs(after.guided_snapshot, cmp_snap)

    def test_live_beacon_update_uses_the_filter(self):
        stored = _canister('48m')
        for name, cmp_snap, age, hum in (
            ('canister', _canister('48m'), 0.0, False),
            ('ordinary destination', _canister('48m', source='compass'), 0.0, True),
            ('stored canister, fresh', None, 0.1, False),
            ('stored canister, scooping given up', None, 5.0, True),
        ):
            with self.subTest(name=name):
                worker = object.__new__(ProductWorker)
                worker.stop, worker.state = Event(), {}
                worker.engine = SimpleNamespace(read_state=lambda _sid: None)
                worker.provider = worker.controller = worker.dashboard_gate = worker.input_observer = None
                worker.post_jump_avoidance = worker.star_avoidance = worker.ship_computer_monitor = None
                worker.collider_soundscape = worker.spatial_beacon = worker.compass_align = None
                worker.enhanced_router = EnhancedBeaconRouter()
                worker.turn_countdown = None
                worker._enhanced_lock = RLock()
                worker._enhanced_speech_queue = queue.SimpleQueue()
                worker._owner_thread_id = get_ident()
                worker._proximity_audio_enabled = False
                worker._latest_radar_snap = worker._latest_hud_speed_text = worker._latest_enhanced_solution = None
                worker._latest_raw_compass_snap = stored
                worker._latest_scoop_reference = (stored, time.monotonic() - age)
                worker._latest_collision_snap, worker._latest_collision_snap_mono = PROX, time.monotonic()
                worker._last_sc_impact_mono = worker._last_fsd_jump_arrival_mono = -1e9
                worker._escape_align_active = worker._star_blocks_forward_path = False
                worker._cached_enhanced_ctx = {
                    'docked': False, 'supercruise': False, 'glide': False, 'overheating': False, 'scooping': False,
                    'gui_focus': 0, 'dash_open': False, 'is_fg': True, 'body_name': None, 'dest_name': None,
                    'near_planet': False, 'approach_bid': None, 'dest_bid': None, 'verbosity': 'normal',
                    'post_jump_active': False,
                }
                sol = worker._evaluate_enhanced_beacon(compass_snap=cmp_snap, enqueue_speech=False, from_callback=True)
                self.assertEqual(bool(sol.colliders), hum)
                self.assertFalse(sol.detour_active)

    def _spoken(self, col, cmp_snap, *, scoop=True, age=0.0):
        worker = object.__new__(ProductWorker)
        worker.stop = Event()
        worker.engine = AccessibilityEngine()
        worker.controller = worker.dashboard_gate = worker.proximity_beacon = worker.input_observer = None
        worker._proximity_audio_enabled = worker._proximity_error_announced = False
        worker.ship_computer_monitor = ShipComputerMonitor()
        worker.obstacle_advisor = ObstacleAvoidanceAdvisor()
        worker.trajectory_recorder = FlightTrajectoryRecorder()
        worker._collision_samples = queue.SimpleQueue()
        worker._latest_raw_compass_snap = cmp_snap
        worker._latest_scoop_reference = (cmp_snap, time.monotonic() - age)
        worker.state, spoken, records = {}, [], []
        worker.deliver = lambda msgs: spoken.extend(m.key.split(':')[0] for m in msgs)
        worker.record = lambda source, kind, payload: records.append((kind, payload))
        worker._is_game_foreground = lambda: True
        worker._read_valid_state = {'controls.cargo_scoop': scoop}.get
        worker._collision_samples.put(col)
        worker._poll_collision_monitor()
        self.worker = worker
        trajectory = [payload for kind, payload in records if kind == 'flight_trajectory']
        return spoken, trajectory

    def test_obstacle_alert_is_silent_only_for_the_canister(self):
        spoken, trajectory = self._spoken(AHEAD_155, _canister('161m'))
        self.assertEqual(spoken, [])
        self.assertEqual(trajectory[0]['impact_state'], 1, 'the log must keep the raw reading')
        self.assertEqual(self._spoken(AHEAD_155, _canister('161m'), scoop=False)[0], ['collision'])
        self.assertEqual(self._spoken(_collision(2, 1, 20.0, (0.0, 0.0, 20.0)), _canister('161m'))[0], ['collision'])

    def test_a_frozen_canister_reading_does_not_hide_an_obstacle(self):
        # Beacon switched off with the scoop still open: no new readings arrive.
        self.assertEqual(self._spoken(AHEAD_155, _canister('161m'), age=5.0)[0], ['collision'])

    def test_closing_the_scoop_forgets_the_canister(self):
        for scoop, forgotten in ((False, True), (None, False)):  # None: the state cannot be read for a moment
            with self.subTest(scoop=scoop):
                self._spoken(PROX, _canister('48m'), scoop=scoop)
                self.assertEqual(self.worker._latest_scoop_reference is None, forgotten)

    def test_closing_the_scoop_during_a_beacon_update_is_safe(self):
        # The main thread clears the filter while the beacon thread is about to use it.
        worker = object.__new__(ProductWorker)
        worker.engine, worker._collision_samples = AccessibilityEngine(), queue.SimpleQueue()
        worker._enhanced_lock, worker._latest_scoop_reference = RLock(), (_canister('48m'), 5.0)
        worker._scoop_filter_beacon = worker._scoop_filter_alerts = ScoopTargetFilter()
        worker._read_valid_state = {'controls.cargo_scoop': False}.get
        main = Thread(target=worker._poll_collision_monitor, daemon=True)
        with worker._enhanced_lock:
            main.start()
            main.join(0.2)
            self.assertIsNotNone(worker._scoop_filter_beacon, 'cleared without waiting for the beacon thread')
        main.join(5.0)
        self.assertIsNone(worker._scoop_filter_beacon)  # and it works with no collision reading waiting
        self.assertIsNone(worker._latest_scoop_reference)

    def test_nothing_is_locked_or_created_away_from_canisters(self):
        worker = object.__new__(ProductWorker)
        worker.engine, worker._collision_samples = AccessibilityEngine(), queue.SimpleQueue()
        worker._enhanced_lock = None
        worker._scoop_filter_beacon = worker._scoop_filter_alerts = None
        station = (_canister('48m', source='compass'), time.monotonic())
        worker._latest_scoop_reference = station
        worker._read_valid_state = {'controls.cargo_scoop': False}.get
        worker._poll_collision_monitor()
        self.assertIs(worker._latest_scoop_reference, station)

    def test_new_compass_readings_are_timed(self):
        worker = object.__new__(ProductWorker)
        canister = _canister('48m')
        try:
            RadarCompassMixin._push_effective_compass_to_assists(worker, canister)
        except AttributeError:
            pass  # the rest needs a full worker
        self.assertIs(worker._latest_scoop_reference[0], canister)
        self.assertAlmostEqual(worker._latest_scoop_reference[1], time.monotonic(), delta=5.0)


if __name__ == '__main__':
    unittest.main()
