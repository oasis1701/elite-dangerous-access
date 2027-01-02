"""Offline synthetic integration tests for RE-proven Flags2 (bits 19..23) and rare events.

Covers build r334925 binary-proven Flags2 definitions:
  - bit 19 (0x080000): FsdHyperdriveCharging
  - bit 20 (0x100000): SupercruiseOvercharge (SCO)
  - bit 21 (0x200000): SupercruiseAssist
  - bit 22 (0x400000): NpcCrewActive
  - bit 23 (0x800000): InOperation
Plus rare in-flight scenarios (interdiction, canopy breach, hull damage, crime/anonymous
access, fuel scooping heat guard) without requiring live game execution.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.dashboard import ShipDashboard
from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import use_language
from elite_access.protocol import Observation
from elite_access.ship_feedback import ShipOperationFeedback


BUILD = 'ed5a8f8cd10f9a80d3bda5badd7ba1d4fcfc15996c8c7e018852cb170e264b63'
SESSION = 're-synthetic-batch1a'

FLAG_IN_MAIN_SHIP = 1 << 24
FLAG_SUPERCRUISE = 1 << 4
FLAG_SCOOPING_FUEL = 1 << 11
FLAG_FSD_CHARGING = 1 << 17
FLAG_FSD_COOLDOWN = 1 << 18
FLAG_OVERHEATING = 1 << 20
FLAG_INTERDICTED = 1 << 23

FLAGS2_HYPERDRIVE = 1 << 19
FLAGS2_SCO = 1 << 20
FLAGS2_SCA = 1 << 21
FLAGS2_NPC_CREW = 1 << 22
FLAGS2_IN_OPERATION = 1 << 23


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 30, 6, 0, 0, tzinfo=timezone.utc)
        self.seq = 0

    def step(self, seconds: float = 1.0) -> str:
        self.now += timedelta(seconds=seconds)
        self.seq += 1
        return self.now.isoformat().replace('+00:00', 'Z')


class TestFlags2ProvenIntegration(unittest.TestCase):
    def setUp(self) -> None:
        ctx = use_language('ko')
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.clock = _Clock()
        self.engine = AccessibilityEngine(now=lambda: self.clock.now, live=True)
        self.feedback = ShipOperationFeedback(self.engine)
        self.dashboard = ShipDashboard(self.engine)

    def _emit_status(self, *, flags: int, flags2: int = 0, extra: dict | None = None) -> tuple[list, list]:
        ts = self.clock.step(1.0)
        payload = {'timestamp': ts, 'event': 'Status', 'Flags': flags, 'Flags2': flags2, 'GuiFocus': 0}
        if extra:
            payload.update(extra)
        obs = Observation(
            build_id=BUILD, session_id=SESSION, seq=self.clock.seq,
            observed_at=ts, source='status', kind='Status', payload=payload,
        )
        eng_msgs = self.engine.consume(obs)
        fb_msgs = self.feedback.on_observation(obs, verbosity='normal')
        return eng_msgs, fb_msgs

    def _emit_journal(self, event: str, data: dict) -> tuple[list, list]:
        ts = self.clock.step(1.0)
        payload = {'timestamp': ts, 'event': event, **data}
        obs = Observation(
            build_id=BUILD, session_id=SESSION, seq=self.clock.seq,
            observed_at=ts, source='journal', kind=event, payload=payload,
        )
        eng_msgs = self.engine.consume(obs)
        fb_msgs = self.feedback.on_observation(obs, verbosity='normal')
        return eng_msgs, fb_msgs

    def test_flags2_bits_19_to_23_catalog_feedback_and_dashboard(self) -> None:
        # 1. Seed initial baseline in Supercruise (silent seeding, no toggle spam)
        _, fb0 = self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE, flags2=0)
        self.assertEqual(fb0, [])
        self.assertIs(self.engine.read_state('flight.supercruise_overcharge').value, False)
        self.assertIs(self.engine.read_state('flight.supercruise_assist').value, False)
        self.assertIs(self.engine.read_state('ship.npc_crew_active').value, False)
        self.assertIs(self.engine.read_state('context.in_operation').value, False)

        # 2. Engage SCO (bit 20) + NPC Crew (bit 22) + Operation (bit 23)
        _, fb1 = self._emit_status(
            flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE,
            flags2=FLAGS2_SCO | FLAGS2_NPC_CREW | FLAGS2_IN_OPERATION,
        )
        texts1 = [m.text for m in fb1]
        self.assertIn('슈퍼크루즈 과충전 활성화', texts1)
        self.assertIn('오퍼레이션 모드 진입', texts1)

        # Verify dashboard summary & navigation reflect all proven Flags2 states
        sum_items = {item.id: item.value_text for item in self.dashboard._build_category_items('summary')}
        self.assertIn('과충전(SCO)', sum_items['sum.flight'])
        self.assertIn('오퍼레이션 모드', sum_items['sum.flight'])
        self.assertIn('NPC 크루 탑승', sum_items['sum.ship'])
        nav_items = {item.id: item.value_text for item in self.dashboard._build_category_items('navigation')}
        self.assertIn('슈퍼크루즈 과충전(SCO)', nav_items['nav.fsd'])

        # 3. Disengage SCO and engage Supercruise Assist (bit 21)
        _, fb2 = self._emit_status(
            flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE,
            flags2=FLAGS2_SCA | FLAGS2_NPC_CREW,
        )
        texts2 = [m.text for m in fb2]
        self.assertIn('슈퍼크루즈 과충전 해제', texts2)
        self.assertIn('오퍼레이션 모드 종료', texts2)

        nav_items2 = {item.id: item.value_text for item in self.dashboard._build_category_items('navigation')}
        self.assertIn('슈퍼크루즈 어시스트', nav_items2['nav.fsd'])

        # 4. Charge FSD with Hyperdrive bit 19 -> distinguishes hyperspace jump charge
        _, fb3 = self._emit_status(
            flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE | FLAG_FSD_CHARGING,
            flags2=FLAGS2_HYPERDRIVE,
        )
        texts3 = [m.text for m in fb3]
        self.assertIn('성간 도약 충전 시작', texts3)

        # 5. Clear charge, then charge plain Supercruise without bit 19 -> preserves classic wording
        self._emit_status(flags=FLAG_IN_MAIN_SHIP, flags2=0)
        _, fb4 = self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_FSD_CHARGING, flags2=0)
        self.assertIn('FSD 충전 시작', [m.text for m in fb4])

    def test_flight_monitor_sco_heat_fuel_and_sca_suppression(self) -> None:
        mon = FlightStateMonitor()

        # Supercruise Assist active -> suppresses manual 7-second deceleration nag
        snap1 = SimpleNamespace(
            target_name='Aitkins Hub', cruise_distance='100Mm', speed_text='10Mm/s',
            cruise_alignment='', throttle_desired=1.0, heat_text='40%',
        )
        snap2 = SimpleNamespace(
            target_name='Aitkins Hub', cruise_distance='70Mm', speed_text='10Mm/s',
            cruise_alignment='', throttle_desired=1.0, heat_text='40%',
        )
        self.assertEqual(
            mon.update(snap1, supercruise=True, docked=False, supercruise_assist=True, now_mono=10.0),
            [],
        )
        sca_alerts = mon.update(snap2, supercruise=True, docked=False, supercruise_assist=True, now_mono=11.0)
        self.assertFalse(any('75%' in text for text, _, _ in sca_alerts))

        # Active SCO -> heat caution (>=75%), danger (>=90%), and fuel <=25% warning
        sco_hot1 = SimpleNamespace(
            target_name='Dromi 3', cruise_distance='200Ls', speed_text='150c',
            cruise_alignment='', throttle_desired=1.0, heat_text='78%',
        )
        a1 = mon.update(
            sco_hot1, supercruise=True, docked=False,
            supercruise_overcharge=True, fuel_ratio=0.28, now_mono=20.0,
        )
        self.assertTrue(any('과충전 열 상승' in text for text, _, _ in a1))

        sco_hot2 = SimpleNamespace(
            target_name='Dromi 3', cruise_distance='150Ls', speed_text='400c',
            cruise_alignment='', throttle_desired=1.0, heat_text='93%',
        )
        a2 = mon.update(
            sco_hot2, supercruise=True, docked=False,
            supercruise_overcharge=True, fuel_ratio=0.24, now_mono=22.0,
        )
        texts = [text for text, _, _ in a2]
        self.assertTrue(any('과충전 과열 위험' in t for t in texts))
        self.assertTrue(any('과충전 연료 부족 주의' in t and '24%' in t for t in texts))

    def test_rare_event_scenario_interdiction_submit_and_escape(self) -> None:
        self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE)
        eng, fb = self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE | FLAG_INTERDICTED)
        self.assertTrue(any('인터딕션' in m.text for m in eng))
        self.assertTrue(any('탈출 벡터' in m.text for m in fb))

        _, fb_sub = self._emit_journal('Interdicted', {'Submitted': True, 'Interdictor': 'Pirate NPC', 'IsPlayer': False})
        self.assertTrue(any('항복' in m.text for m in fb_sub))

        # Cooldown active then finished -> escape ready callout
        self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_FSD_COOLDOWN)
        _, fb_ready = self._emit_status(flags=FLAG_IN_MAIN_SHIP)
        self.assertTrue(any('도주' in m.text for m in fb_ready))

    def test_rare_event_scenario_canopy_breach_hull_damage_and_anonymous_access(self) -> None:
        self._emit_status(flags=FLAG_IN_MAIN_SHIP)
        _, fb_hull = self._emit_journal('HullDamage', {'Health': 0.39, 'PlayerPilot': True, 'Fighter': False})
        self.assertTrue(any('선체' in m.text for m in fb_hull))

        _, fb_canopy = self._emit_journal('CockpitBreached', {})
        self.assertTrue(any('캐노피' in m.text or '파손' in m.text for m in fb_canopy))

        eng_heat, _ = self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_OVERHEATING)
        self.assertTrue(any('과열' in m.text for m in eng_heat))

        _, fb_crime = self._emit_journal('CommitCrime', {'CrimeType': 'fireInNoFireZone', 'Faction': 'Pilots Federation', 'Fine': 200})
        self.assertTrue(any('벌금' in m.text and 'Firing in no-fire zone' in m.text for m in fb_crime))

        _, fb_dock = self._emit_journal('Docked', {
            'StationName': 'Mawson Dock', 'StarSystem': 'Dromi',
            'ActiveFine': True, 'Wanted': False,
        })
        self.assertTrue(any('익명' in m.text or '벌금' in m.text for m in fb_dock))

    def test_english_parity_flags2_sco_and_rare_events(self) -> None:
        with use_language('en'):
            self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE, flags2=0)
            _, fb1 = self._emit_status(
                flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE,
                flags2=FLAGS2_SCO | FLAGS2_IN_OPERATION,
            )
            self.assertIn('Supercruise Overcharge active', [m.text for m in fb1])
            self.assertIn('Operation mode entered', [m.text for m in fb1])

            _, fb2 = self._emit_status(
                flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE | FLAG_FSD_CHARGING,
                flags2=FLAGS2_HYPERDRIVE | FLAGS2_SCA,
            )
            self.assertIn('Hyperspace jump charging', [m.text for m in fb2])
            self.assertNotIn('Supercruise Assist active', [m.text for m in fb2])  # runtime/assist_line.py says it

            eng_int, fb_int = self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_SUPERCRUISE | FLAG_INTERDICTED)
            self.assertTrue(any('interdicted' in m.text.lower() for m in eng_int))
            self.assertTrue(any('escape vector' in m.text.lower() for m in fb_int))

            _, fb_sub = self._emit_journal('Interdicted', {'Submitted': True})
            self.assertTrue(any('Submitted to interdiction' in m.text for m in fb_sub))
            self._emit_status(flags=FLAG_IN_MAIN_SHIP | FLAG_FSD_COOLDOWN)
            _, fb_ready = self._emit_status(flags=FLAG_IN_MAIN_SHIP)
            self.assertEqual([m.text for m in fb_ready], ['FSD cooldown complete, press Ctrl+J now to escape'])

            _, fb_hull = self._emit_journal('HullDamage', {'Health': 0.39})
            self.assertEqual([m.text for m in fb_hull], ['Hull damage, 39% remaining'])

            _, fb_canopy = self._emit_journal('CockpitBreached', {})
            self.assertTrue(any('Cockpit canopy breached' in m.text for m in fb_canopy))

            _, fb_crime = self._emit_journal('CommitCrime', {'CrimeType': 'fireInNoFireZone', 'Fine': 200})
            self.assertTrue(any('Fine incurred, Firing in no-fire zone, 200 credits' in m.text for m in fb_crime))

            _, fb_dock = self._emit_journal('Docked', {'StationName': 'Mawson Dock', 'ActiveFine': True})
            self.assertTrue(any('Anonymous access active' in m.text for m in fb_dock))

            mon = FlightStateMonitor()
            a1 = mon.update(
                SimpleNamespace(target_name='Dromi 3', cruise_distance='200Ls', speed_text='150c', cruise_alignment='', throttle_desired=1.0, heat_text='78%'),
                supercruise=True, docked=False, supercruise_overcharge=True, fuel_ratio=0.28, now_mono=20.0,
            )
            self.assertTrue(any('Overcharge heat rising' in t for t, _, _ in a1))
            a2 = mon.update(
                SimpleNamespace(target_name='Dromi 3', cruise_distance='150Ls', speed_text='400c', cruise_alignment='', throttle_desired=1.0, heat_text='93%'),
                supercruise=True, docked=False, supercruise_overcharge=True, fuel_ratio=0.24, now_mono=22.0,
            )
            self.assertTrue(any('Overcharge overheating danger' in t for t, _, _ in a2))
            self.assertTrue(any('Overcharge low fuel warning, 24% fuel remaining' in t for t, _, _ in a2))


if __name__ == '__main__':
    unittest.main()
