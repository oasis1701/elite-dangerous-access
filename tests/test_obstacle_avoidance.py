"""Unit tests for obstacle avoidance guidance, 3D trajectory logging, and impact deduplication."""
from __future__ import annotations

from dataclasses import dataclass
import unittest

from elite_access import i18n
from elite_access.obstacle_avoidance import FlightTrajectoryRecorder, ObstacleAvoidanceAdvisor
from elite_access.ship_computer_monitor import ShipComputerMonitor


@dataclass
class _FakeCollisionSnap:
    ship_position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ship_right: tuple[float, float, float] = (1.0, 0.0, 0.0)
    ship_up: tuple[float, float, float] = (0.0, 1.0, 0.0)
    ship_forward: tuple[float, float, float] = (0.0, 0.0, 1.0)
    impact_state: int = 0
    proximity_state: int = 0
    impact_distance_m: float | None = None
    escape_local_ruf: tuple[float, float, float] | None = None
    escape_direction_code: str | None = None


@dataclass
class _FakeShipComputerSnap:
    log_entries: tuple = ()
    log_last_index: int | None = None
    middle_notification: str | None = None
    right_notification: str | None = None
    alarm_text: str | None = None
    flight_alarm_text: str | None = None
    generic_message: str | None = None
    life_support_alarm: str | None = None
    proximity_alarm_state: int = 0
    missile_alarm_state: int = 0
    danger_visible: bool = False


class ObstacleAvoidanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_lang = i18n.get_language_setting()

    def tearDown(self) -> None:
        i18n.set_language(self._orig_lang)

    def test_advisor_speaks_ko_and_en_with_escalation_and_cooldown(self) -> None:
        adv = ObstacleAvoidanceAdvisor()

        # Clear flight -> silent.
        self.assertIsNone(adv.update(_FakeCollisionSnap(impact_state=0), now=1.0))

        # Obstruction (state 1) -> immediate KO speech.
        i18n.set_language('ko')
        res = adv.update(
            _FakeCollisionSnap(impact_state=1, impact_distance_m=64.0, escape_direction_code='up'),
            now=2.0,
        )
        self.assertIsNotNone(res)
        self.assertEqual(res[0], '전방 장애물, 65미터, 위로 회피')
        self.assertEqual(res[1], 78)
        self.assertTrue(adv.recently_spoke_impact(now=3.0))

        # Same state/dir within cooldown -> suppressed.
        self.assertIsNone(
            adv.update(
                _FakeCollisionSnap(impact_state=1, impact_distance_m=60.0, escape_direction_code='up'),
                now=2.8,
            )
        )

        # Escalate 1 -> 2 (imminent impact) -> immediate speech even inside cooldown.
        i18n.set_language('en')
        res2 = adv.update(
            _FakeCollisionSnap(impact_state=2, impact_distance_m=18.2, escape_direction_code='up_right'),
            now=3.0,
        )
        self.assertIsNotNone(res2)
        self.assertEqual(res2[0], 'Impact alert, 18 meters, evade up right')
        self.assertEqual(res2[1], 88)

        # Direction changes after 1.3s -> re-speaks.
        res3 = adv.update(
            _FakeCollisionSnap(impact_state=2, impact_distance_m=15.0, escape_direction_code='reverse'),
            now=4.4,
        )
        self.assertIsNotNone(res3)
        self.assertEqual(res3[0], 'Impact alert, 15 meters, reverse throttle')

        # Docked or supercruise -> quiet.
        self.assertIsNone(
            adv.update(
                _FakeCollisionSnap(impact_state=2, impact_distance_m=10.0, escape_direction_code='up'),
                docked=True,
                now=10.0,
            )
        )
        self.assertIsNone(
            adv.update(
                _FakeCollisionSnap(impact_state=2, impact_distance_m=10.0, escape_direction_code='up'),
                supercruise=True,
                now=10.5,
            )
        )

    def test_advisor_fails_closed_when_missing_distance_and_direction(self) -> None:
        adv = ObstacleAvoidanceAdvisor()
        self.assertIsNone(
            adv.update(
                _FakeCollisionSnap(impact_state=2, impact_distance_m=None, escape_direction_code=None),
                now=1.0,
            )
        )

    def test_advisor_reduces_voice_spam_when_spatial_evasion_audio_active(self) -> None:
        adv = ObstacleAvoidanceAdvisor()
        i18n.set_language('ko')
        # Entry speaks once concisely.
        r1 = adv.update(
            _FakeCollisionSnap(impact_state=1, impact_distance_m=45.0, escape_direction_code='right'),
            audio_evasion_active=True,
            now=10.0,
        )
        self.assertIsNotNone(r1)
        self.assertEqual(r1[0], '전방 장애물, 45미터, 오른쪽으로 회피')

        # Continuous direction changes / periodic ticks stay quiet while audio guides steering.
        self.assertIsNone(
            adv.update(
                _FakeCollisionSnap(impact_state=1, impact_distance_m=30.0, escape_direction_code='up_right'),
                audio_evasion_active=True,
                now=12.0,
            )
        )
        self.assertIsNone(
            adv.update(
                _FakeCollisionSnap(impact_state=1, impact_distance_m=22.0, escape_direction_code='up'),
                audio_evasion_active=True,
                now=15.0,
            )
        )

        # Head-on reverse wall speaks short brake/reverse cue after 3.5s cooldown.
        r_rev = adv.update(
            _FakeCollisionSnap(impact_state=2, impact_distance_m=14.0, escape_direction_code='reverse'),
            audio_evasion_active=True,
            now=15.5,
        )
        self.assertIsNotNone(r_rev)
        self.assertEqual(r_rev[0], '감속 또는 후진, 14미터')
        self.assertTrue(adv.recently_spoke_impact(now=16.0))

    def test_the_distance_is_always_said_and_the_game_decides_what_is_close(self) -> None:
        # Heard on 2026-12-24: "Obstacle ahead, evade up" for a rock 1.6 km away, "Reverse throttle" for one at 393 m.
        i18n.set_language('en')

        def run(*readings: tuple) -> list[tuple[float, str]]:
            adv, said = ObstacleAvoidanceAdvisor(), []
            for now, impact, near, distance, way in readings:
                snap = _FakeCollisionSnap(
                    impact_state=impact, proximity_state=near, impact_distance_m=distance, escape_direction_code=way)
                alert = adv.update(snap, audio_evasion_active=True, now=now)
                if alert is not None:
                    said.append((now, alert[0]))
            return said

        self.assertEqual(run((10.0, 1, 0, 1628.5, 'up')), [(10.0, 'Obstacle ahead, 1.6 kilometers, evade up')])
        self.assertEqual(run((10.0, 1, 0, 996.0, 'up')), [(10.0, 'Obstacle ahead, 1.0 kilometers, evade up')])
        self.assertEqual(run((10.0, 1, 2, 0.5, 'right')), [(10.0, 'Obstacle ahead, 1 meter, evade right')])
        self.assertEqual(run((10.0, 1, 0, None, 'up')), [(10.0, 'Obstacle ahead, evade up')])
        # A flat surface: far away there is time to turn, close by there is not.
        self.assertEqual(
            run((10.0, 1, 0, 392.8, 'reverse'), (14.0, 1, 0, 200.0, 'reverse'), (15.0, 1, 1, 90.0, 'reverse')),
            [(10.0, 'Obstacle ahead, 390 meters, turn away'), (15.0, 'Reverse throttle, 90 meters')])
        # One more warning when the game says it is close, with the newest direction, and then no more of them.
        self.assertEqual(
            run((10.0, 1, 0, 800.0, 'up'), (11.0, 1, 1, 90.0, 'left'), (11.6, 1, 1, 60.0, 'left'), (12.0, 1, 0, 60.0, 'left'),
                (13.5, 1, 2, 40.0, 'up'), (20.0, 1, 2, 10.0, 'up')),
            [(10.0, 'Obstacle ahead, 800 meters, evade up'), (11.6, 'Obstacle ahead, 60 meters, evade left')])
        # Close from the start: said once. After a while with nothing close it counts as new.
        self.assertEqual(
            [now for now, _text in run((10.0, 1, 1, 50.0, 'up'), (13.0, 1, 1, 40.0, 'up'), (14.0, 1, 0, 90.0, 'up'),
                                       (17.0, 1, 0, 90.0, 'up'), (18.0, 1, 1, 50.0, 'up'))],
            [10.0, 18.0])

    def test_trajectory_recorder_samples_distance_alerts_and_teleport_reset(self) -> None:
        rec = FlightTrajectoryRecorder(min_step_m=5.0, max_interval_s=3.0, teleport_jump_m=5000.0)

        # Initial point always recorded.
        r0 = rec.update(_FakeCollisionSnap(ship_position=(10.0, 20.0, 30.0)), now=1.0)
        self.assertIsNotNone(r0)
        self.assertEqual(r0['reason'], 'start')
        self.assertEqual(r0['total_m'], 0.0)
        self.assertEqual(r0['segment'], 1)

        # Stationary -> suppressed.
        self.assertIsNone(rec.update(_FakeCollisionSnap(ship_position=(10.1, 20.0, 30.0)), now=2.0))
        self.assertIsNone(rec.update(_FakeCollisionSnap(ship_position=(10.1, 20.0, 30.0)), now=6.0))

        # Moved 6m -> emitted as 'distance'.
        r1 = rec.update(_FakeCollisionSnap(ship_position=(16.0, 20.0, 30.0)), now=7.0)
        self.assertIsNotNone(r1)
        self.assertEqual(r1['reason'], 'distance')
        self.assertEqual(r1['step_m'], 6.0)
        self.assertEqual(r1['total_m'], 6.0)

        # Alert state change while barely moving -> emitted as 'alert_state'.
        r2 = rec.update(
            _FakeCollisionSnap(
                ship_position=(16.2, 20.0, 30.0),
                impact_state=2,
                proximity_state=1,
                impact_distance_m=22.4,
                escape_direction_code='up',
            ),
            now=7.5,
        )
        self.assertIsNotNone(r2)
        self.assertEqual(r2['reason'], 'alert_state')
        self.assertEqual(r2['impact_state'], 2)
        self.assertEqual(r2['impact_dist_m'], 22.4)
        self.assertEqual(r2['escape_dir'], 'up')

        # Teleport jump (> 5000m) resets segment without inflating total_distance_m.
        total_before = rec.total_distance_m
        r3 = rec.update(_FakeCollisionSnap(ship_position=(10000.0, 20.0, 30.0)), now=8.0)
        self.assertIsNotNone(r3)
        self.assertEqual(r3['reason'], 'segment_reset')
        self.assertEqual(r3['segment'], 2)
        self.assertEqual(r3['step_m'], 0.0)
        self.assertAlmostEqual(rec.total_distance_m, total_before, places=2)

    def test_ship_computer_monitor_suppresses_bare_impact_when_advisor_handled_it(self) -> None:
        mon = ShipComputerMonitor()
        snap = _FakeShipComputerSnap(alarm_text='IMPACT', danger_visible=True)
        alerts = mon.update(snap, suppress_impact_speech=True, now_mono=10.0)
        self.assertEqual(alerts, [])
        self.assertTrue(mon.recent_impact(now_mono=10.5))

    def test_product_worker_poll_collision_monitor_records_trajectory_and_avoids_duplicate_impact(self) -> None:
        import queue
        import threading
        from elite_access.accessibility import AccessibilityEngine
        from elite_access.runtime import ProductWorker

        worker = ProductWorker.__new__(ProductWorker)
        worker.stop = threading.Event()
        worker.engine = AccessibilityEngine()
        worker.controller = None
        worker.dashboard_gate = None
        worker.input_observer = None
        worker.proximity_beacon = None
        worker._proximity_audio_enabled = False
        worker._proximity_error_announced = False
        worker.ship_computer_monitor = ShipComputerMonitor()
        worker.obstacle_advisor = ObstacleAvoidanceAdvisor()
        worker.trajectory_recorder = FlightTrajectoryRecorder()
        worker._collision_samples = queue.SimpleQueue()
        worker._ship_computer_samples = queue.SimpleQueue()
        worker._last_generic_hud_message = None
        worker.state = {'game': {'pid': 12345}}
        delivered = []
        recorded = []
        worker.deliver = lambda msgs: delivered.extend(msgs)
        worker.record = lambda source, kind, payload: recorded.append((source, kind, payload))
        worker._sync_dashboard_context = lambda: None

        # Simulate foreground active by stubbing foreground_pid via input_observer.gate
        class _FakeGate:
            def is_foreground_active(self) -> bool:
                return True

        class _FakeObs:
            gate = _FakeGate()

        worker.input_observer = _FakeObs()

        i18n.set_language('ko')
        csnap = _FakeCollisionSnap(
            ship_position=(-3594.57, -1305.28, -451.43),
            impact_state=2,
            proximity_state=1,
            impact_distance_m=24.0,
            escape_direction_code='up_right',
        )
        csnap.to_record = lambda: {'impact_state': 2, 'impact_distance_m': 24.0, 'escape_direction_code': 'up_right'}
        worker._on_collision_sample(csnap)
        worker._poll_collision_monitor()

        # Verify trajectory recorded with valid protocol.SOURCES, live state populated, and rich evasion spoken.
        from elite_access.protocol import SOURCES
        for src, _k, _p in recorded:
            self.assertIn(src, SOURCES)
        kinds = [k for _s, k, _p in recorded]
        self.assertIn('flight_trajectory', kinds)
        self.assertIn('obstacle_avoidance_alert', kinds)
        self.assertEqual(worker.state['collision_spatial']['point_count'], 1)
        self.assertEqual(len(delivered), 1)
        self.assertIn('25미터', delivered[0].text)
        self.assertIn('오른쪽 위로 회피', delivered[0].text)

        # Now feed bare IMPACT from Scaleform ShipComputerMonitor right after -> must not double-speak!
        worker._ship_computer_samples.put(_FakeShipComputerSnap(alarm_text='IMPACT', danger_visible=True))
        worker._poll_ship_computer_monitor()
        self.assertEqual(len(delivered), 1)

    def test_no_steer_away_tick_for_an_obstacle_without_a_hum(self) -> None:
        # A tracked rock has no hum, because the pilot wants to go there. The double tick then came in its place and
        # pulled away from the beacon. The owner had taken that sound out on 2026-12-23.
        import queue
        import threading
        from types import SimpleNamespace
        from elite_access.accessibility import AccessibilityEngine
        from elite_access.runtime import ProductWorker

        def fly(direction: str, hum_error: str | None = None) -> tuple[list[int], list[str]]:
            ticks: list[int] = []
            worker = ProductWorker.__new__(ProductWorker)
            worker.stop, worker.state = threading.Event(), {'game': {'pid': 12345}}
            worker.engine = AccessibilityEngine()
            worker.controller = worker.dashboard_gate = None
            worker.input_observer = SimpleNamespace(gate=SimpleNamespace(is_foreground_active=lambda: True))
            worker.proximity_beacon = SimpleNamespace(
                enabled=True, status=lambda: {},
                update_obstacle_evasion=lambda *, impact_state, **_kw: ticks.append(impact_state) or impact_state > 0)
            worker.collider_soundscape = SimpleNamespace(enabled=True, status=lambda: {'backend_error': hum_error})
            worker._evaluate_enhanced_beacon = lambda **_kw: SimpleNamespace(colliders=())
            worker._proximity_audio_enabled, worker._proximity_error_announced = True, False
            worker.obstacle_advisor = ObstacleAvoidanceAdvisor()
            worker.trajectory_recorder = FlightTrajectoryRecorder()
            worker._collision_samples = queue.SimpleQueue()
            said: list[str] = []
            worker.deliver = lambda msgs: said.extend(m.text for m in msgs)
            worker.record = lambda *_a: None
            snap = _FakeCollisionSnap(impact_state=1, impact_distance_m=100.0, escape_direction_code=direction)
            snap.to_record = lambda: {}
            worker._collision_samples.put(snap)
            worker._poll_collision_monitor()
            return ticks, said

        i18n.set_language('en')
        self.assertEqual(fly('up'), ([0], ['Obstacle ahead, 100 meters, evade up']))
        self.assertEqual(fly('up', hum_error='no sound'), ([0], ['Obstacle ahead, 100 meters, evade up']))
        self.assertEqual(fly('reverse'), ([1], ['Obstacle ahead, 100 meters, turn away']))  # the thumps for a wall straight ahead stay


if __name__ == '__main__':
    unittest.main()
