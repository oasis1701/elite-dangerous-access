"""The canister being scooped must never raise an obstacle warning or a detour."""
from __future__ import annotations

import queue
from threading import Event, RLock, get_ident
import time
from types import SimpleNamespace
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.enhanced_beacon import EnhancedBeaconRouter
from elite_access.obstacle_avoidance import FlightTrajectoryRecorder, ObstacleAvoidanceAdvisor
from elite_access.runtime import ProductWorker
from elite_access.scoop_target_filter import ScoopTargetFilter, is_scoop_target
from elite_access.ship_computer_monitor import ShipComputerMonitor
from native.collision_bridge import CollisionSpatialSnapshot
from native.scaleform.models import CompassSnapshot


def _canister(distance: str | None = '48m', vector=(0.0, 0.995, -0.1), source='cargo_scoop', active=True) -> CompassSnapshot:
    return CompassSnapshot(
        active=active, in_front=True, prev_dir=1, vector=vector, validated=True, source=source,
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

    def test_other_objects_still_count(self):
        for name, col, cmp_snap in (
            ('something in between', _collision(2, 1, 20.0, (0.0, 0.0, 20.0)), _canister('161m')),
            ('same range, other direction', _collision(1, 0, 155.0, (150.0, 0.0, 40.0)), _canister('161m')),
            ('proximity while the canister is far', PROX, _canister('193m')),
            ('impact without a direction', _collision(1, 0, 155.0, None), _canister('161m')),
            ('ordinary destination', PROX, _canister('48m', source='compass')),
            ('nothing to scoop', PROX, _canister('48m', active=False)),
            ('distance unknown', PROX, _canister(None)),
            ('no guidance', PROX, None),
        ):
            with self.subTest(name=name):
                self.assertIs(without_scoop_target(col, cmp_snap), col)
        self.assertIsNone(without_scoop_target(None, _canister()))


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

    def test_no_grace_without_a_close_canister(self):
        scoop = ScoopTargetFilter()
        scoop.apply(AHEAD_155, _canister('161m'), 10.0)
        self.assertIs(scoop.apply(PROX, self.GONE, 10.5), PROX)


class ScoopApproachTests(unittest.TestCase):
    def test_beacon_keeps_pointing_at_the_canister(self):
        for col, cmp_snap in ((PROX, _canister('48m')), (AHEAD_155, _canister('161m'))):
            with self.subTest(distance=cmp_snap.target_distance):
                before = EnhancedBeaconRouter().evaluate(cmp_snap, collision_snap=col, speed_text='20', now_mono=1.0)
                self.assertTrue(before.detour_active)
                after = EnhancedBeaconRouter().evaluate(
                    cmp_snap, collision_snap=without_scoop_target(col, cmp_snap), speed_text='20', now_mono=1.0)
                self.assertFalse(after.detour_active)
                self.assertIs(after.guided_snapshot, cmp_snap)

    def test_live_beacon_update_uses_the_filter(self):
        for cmp_snap, detour in ((_canister('48m'), False), (_canister('48m', source='compass'), True)):
            with self.subTest(source=cmp_snap.source):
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
                worker._latest_raw_compass_snap = None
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
                self.assertEqual(sol.detour_active, detour)

    def _spoken(self, col, cmp_snap, *, scoop=True):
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
        worker.state, spoken, records = {}, [], []
        worker.deliver = lambda msgs: spoken.extend(m.key.split(':')[0] for m in msgs)
        worker.record = lambda source, kind, payload: records.append((kind, payload))
        worker._is_game_foreground = lambda: True
        worker._read_valid_state = {'controls.cargo_scoop': scoop}.get
        worker._collision_samples.put(col)
        worker._poll_collision_monitor()
        trajectory = [payload for kind, payload in records if kind == 'flight_trajectory']
        return spoken, trajectory

    def test_obstacle_alert_is_silent_only_for_the_canister(self):
        spoken, trajectory = self._spoken(AHEAD_155, _canister('161m'))
        self.assertEqual(spoken, [])
        self.assertEqual(trajectory[0]['impact_state'], 1, 'the log must keep the raw reading')
        self.assertEqual(self._spoken(AHEAD_155, _canister('161m'), scoop=False)[0], ['collision'])
        self.assertEqual(self._spoken(_collision(2, 1, 20.0, (0.0, 0.0, 20.0)), _canister('161m'))[0], ['collision'])


if __name__ == '__main__':
    unittest.main()
