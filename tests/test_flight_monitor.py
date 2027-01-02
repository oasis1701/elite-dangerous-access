"""Unit tests for live flight state monitor, docking range alert, and route readiness."""
from __future__ import annotations

import unittest

from native.scaleform.models import HudTelemetrySnapshot
from elite_access.dashboard import SCOOPABLE_STAR_CLASSES
from elite_access.dashboard_input import DashboardKeyGate, FLIGHT_HOTKEY_MAP
from elite_access.flight_monitor import (
    CompassWhisperGate,
    FlightStateMonitor,
    compute_supercruise_eta_seconds,
    format_eta,
    format_eta_korean,
    format_route_readiness,
    parse_distance_km,
    parse_normal_space_distance_km,
    parse_speed_kms,
)
from elite_access.i18n import use_language


class FlightMonitorTests(unittest.TestCase):
    def setUp(self):
        ctx = use_language('ko')
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def test_parse_normal_space_distance_km_ignores_astronomical_units(self):
        self.assertAlmostEqual(parse_normal_space_distance_km('8.83km'), 8.83)
        self.assertAlmostEqual(parse_normal_space_distance_km('750m'), 0.75)
        self.assertIsNone(parse_normal_space_distance_km('7.93Mm'))
        self.assertIsNone(parse_normal_space_distance_km('11.5Ls'))
        self.assertIsNone(parse_normal_space_distance_km('40.1kLs'))

    def test_safe_disengage_and_docking_range_crossing_fire_once(self):
        mon = FlightStateMonitor(cooldown_s=10.0)

        # Supercruise safe disengage ready -> speaks verbatim HUD text once
        sc_ready = HudTelemetrySnapshot(
            target_name='Coelho Station', target_distance='0.85Mm',
            cruise_alignment='SAFE DISENGAGE READY', validated=True,
        )
        a1 = mon.update(sc_ready, supercruise=True, docked=False, now_mono=10.0)
        self.assertEqual([t for t, _, _ in a1], ['SAFE DISENGAGE READY'])
        self.assertEqual(mon.update(sc_ready, supercruise=True, docked=False, now_mono=11.0), [])

        # Slow down / impact warnings speak verbatim HUD text and respect cooldown
        sc_fast = HudTelemetrySnapshot(
            target_name='Coelho Station', target_distance='2.10Mm',
            cruise_alignment='SLOW DOWN', validated=True,
        )
        a2 = mon.update(sc_fast, supercruise=True, docked=False, now_mono=12.0)
        self.assertEqual([t for t, _, _ in a2], ['SLOW DOWN'])
        self.assertEqual(mon.update(sc_fast, supercruise=True, docked=False, now_mono=15.0), [])

        sc_imp = HudTelemetrySnapshot(
            target_name='Coelho Station', target_distance='1.50Mm',
            cruise_alignment='IMPACT', validated=True,
        )
        a_imp = mon.update(sc_imp, supercruise=True, docked=False, now_mono=16.0)
        self.assertEqual([t for t, _, _ in a_imp], ['IMPACT'])

        # Drop into normal space outside station (8.83 km) -> cross into 7.40 km -> fires once!
        mon.on_station_drop('Coelho Station')
        far_st = HudTelemetrySnapshot(target_name='Coelho Station', target_distance='8.83km', validated=True)
        self.assertEqual(mon.update(far_st, supercruise=False, docked=False, now_mono=20.0), [])

        near_st = HudTelemetrySnapshot(target_name='Coelho Station', target_distance='7.40km', validated=True)
        a3 = mon.update(near_st, supercruise=False, docked=False, now_mono=25.0)
        self.assertEqual([t for t, _, _ in a3], ['Coelho Station, 도킹 요청 가능 거리 7.5킬로미터 이내 진입'])
        self.assertEqual(mon.update(near_st, supercruise=False, docked=False, now_mono=26.0), [])

        # Docked resets state cleanly
        self.assertEqual(mon.update(near_st, supercruise=False, docked=True, now_mono=40.0), [])

    def test_route_readiness_and_left_alt_r_hotkey(self):
        nav = {
            'Route': [
                {'StarSystem': 'Matet', 'StarClass': 'M'},
                {'StarSystem': 'Dromi', 'StarClass': 'K'},
                {'StarSystem': 'Orna', 'StarClass': 'L'},
            ],
        }
        txt = format_route_readiness(
            system_name='Matet',
            fuel_main=1.7,
            fuel_capacity=2.0,
            supercruise=False,
            docked=False,
            mass_locked=False,
            fsd_cooldown=False,
            fsd_charging=False,
            nav_route=nav,
            scoopable_classes=SCOOPABLE_STAR_CLASSES,
        )
        self.assertIn('현재 성계 Matet', txt)
        self.assertIn('연료 85%', txt)
        self.assertIn('Orna까지 경로, 2회, 다음 도약 Dromi, K형, 연료 보충 가능', txt)
        self.assertIn('FSD 도약 가능', txt)

        self.assertEqual(FLIGHT_HOTKEY_MAP.get('r'), 'route_status')
        gate = DashboardKeyGate()
        self.assertTrue(gate.handle_key(ord('R'), True, live_modifiers=(True, False, False), alt_sides=(True, False)))
        self.assertEqual(gate.commands.get_nowait(), 'hud:route_status')
        self.assertTrue(gate.handle_key(ord('R'), False, live_modifiers=(True, False, False), alt_sides=(True, False)))
        self.assertFalse(gate.handle_key(ord('R'), True, live_modifiers=(True, False, False), alt_sides=(False, True)))

    def test_format_route_readiness_off_route_unknown_system_and_final_hop(self):
        nav = {
            'Route': [
                {'StarSystem': 'Matet', 'StarClass': 'M'},
                {'StarSystem': 'Dromi', 'StarClass': 'K'},
                {'StarSystem': 'Orna', 'StarClass': 'G'},
            ],
        }
        # Off-route: current system not in NavRoute must NOT falsely claim route[1] ('Dromi') is next hop.
        off_txt = format_route_readiness(
            system_name='Sol',
            fuel_main=1.5,
            fuel_capacity=2.0,
            supercruise=False,
            docked=False,
            mass_locked=False,
            fsd_cooldown=False,
            fsd_charging=False,
            nav_route=nav,
            scoopable_classes=SCOOPABLE_STAR_CLASSES,
        )
        self.assertNotIn('다음 도약 Dromi', off_txt)
        self.assertIn('경로 이탈', off_txt)
        self.assertIn('Orna', off_txt)
        self.assertNotIn('설정된 경로 없음', off_txt)

        # Unknown current system must also NOT falsely claim route[1] as next hop.
        unk_txt = format_route_readiness(
            system_name=None,
            fuel_main=1.5,
            fuel_capacity=2.0,
            supercruise=False,
            docked=False,
            mass_locked=False,
            fsd_cooldown=False,
            fsd_charging=False,
            nav_route=nav,
            scoopable_classes=SCOOPABLE_STAR_CLASSES,
        )
        self.assertNotIn('다음 도약 Dromi', unk_txt)
        self.assertIn('Matet', unk_txt)
        self.assertIn('Orna', unk_txt)

        # Final system in route should not append '설정된 경로 없음'.
        final_txt = format_route_readiness(
            system_name='Orna',
            fuel_main=1.5,
            fuel_capacity=2.0,
            supercruise=False,
            docked=False,
            mass_locked=False,
            fsd_cooldown=False,
            fsd_charging=False,
            nav_route=nav,
            scoopable_classes=SCOOPABLE_STAR_CLASSES,
        )
        self.assertIn('경로 최종 성계 도착', final_txt)
        self.assertNotIn('설정된 경로 없음', final_txt)

    def test_docking_range_alert_only_arms_on_station_drop(self):
        mon = FlightStateMonitor(cooldown_s=10.0)

        far_beacon = HudTelemetrySnapshot(target_name='Nav Beacon', target_distance='9.50km', validated=True)
        near_beacon = HudTelemetrySnapshot(target_name='Nav Beacon', target_distance='6.20km', validated=True)
        self.assertEqual(mon.update(far_beacon, supercruise=False, docked=False, now_mono=10.0), [])
        self.assertEqual(mon.update(near_beacon, supercruise=False, docked=False, now_mono=15.0), [])

        mon.on_station_drop('Coelho Station')
        far_st = HudTelemetrySnapshot(target_name='Coelho Station', target_distance='8.50km', validated=True)
        near_st = HudTelemetrySnapshot(target_name='Coelho Station', target_distance='7.10km', validated=True)
        self.assertEqual(mon.update(far_st, supercruise=False, docked=False, now_mono=20.0), [])
        fired = mon.update(near_st, supercruise=False, docked=False, now_mono=25.0)
        self.assertEqual([t for t, _, _ in fired], ['Coelho Station, 도킹 요청 가능 거리 7.5킬로미터 이내 진입'])

        sc = HudTelemetrySnapshot(target_name='Matet 3', target_distance='5.0Mm', validated=True)
        self.assertEqual(mon.update(sc, supercruise=True, docked=False, now_mono=30.0), [])
        self.assertEqual(mon.update(far_beacon, supercruise=False, docked=False, now_mono=40.0), [])
        self.assertEqual(mon.update(near_beacon, supercruise=False, docked=False, now_mono=45.0), [])

    def test_station_drop_survives_lagged_supercruise_and_ignores_non_station_targets(self):
        mon = FlightStateMonitor(cooldown_s=10.0)
        mon.on_station_drop('Coelho Station')

        lagged = HudTelemetrySnapshot(target_name='Coelho Station', target_distance='8.80km', validated=True)
        self.assertEqual(mon.update(lagged, supercruise=True, docked=False, now_mono=10.0), [])

        npc_ship = HudTelemetrySnapshot(target_name='System Authority Vessel', target_distance='3.20km', validated=True)
        self.assertEqual(mon.update(npc_ship, supercruise=False, docked=False, now_mono=12.0), [])

        station_near = HudTelemetrySnapshot(target_name='COELHO STATION', target_distance='7.30km', validated=True)
        fired = mon.update(station_near, supercruise=False, docked=False, now_mono=15.0)
        self.assertEqual([t for t, _, _ in fired], ['COELHO STATION, 도킹 요청 가능 거리 7.5킬로미터 이내 진입'])

        self.assertEqual(mon.update(lagged, supercruise=True, docked=False, now_mono=25.0), [])
        self.assertEqual(mon.update(station_near, supercruise=False, docked=False, now_mono=35.0), [])

    def test_cargo_scoop_speed_warning_verbatim_hud_out_of_cone_and_distance_milestones(self):
        from native.scaleform.models import CompassSnapshot

        mon = FlightStateMonitor(cooldown_s=8.0)
        cmp_far = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, validated=True,
            source='cargo_scoop', scoop_in_range=True,
            target_name='Encrypted Data Storage', target_distance='650m',
        )
        hud_ok = HudTelemetrySnapshot(speed_text='25', target_name='Encrypted Data Storage', target_distance='650m', validated=True)
        self.assertEqual(
            mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_far, now_mono=10.0),
            [],
        )
        cmp_480 = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, validated=True,
            source='cargo_scoop', scoop_in_range=True,
            target_name='Encrypted Data Storage', target_distance='480m',
        )
        fired_500 = mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_480, now_mono=11.0)
        self.assertEqual([t for t, _, _ in fired_500], ['500미터'])

        # Speed > 40 m/s without HUD scoop_warning emits mod coaching fallback
        hud_fast = HudTelemetrySnapshot(speed_text='46', target_name='Encrypted Data Storage', target_distance='95m', validated=True)
        cmp_95 = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, validated=True,
            source='cargo_scoop', scoop_in_range=True,
            target_name='Encrypted Data Storage', target_distance='95m',
        )
        fired_fast = mon.update(hud_fast, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_95, now_mono=15.0)
        texts_fast = [t for t, _, _ in fired_fast]
        self.assertIn('화물 스쿠프 속도 초과, 40 이하로 감속하세요', texts_fast)
        self.assertIn('100미터', texts_fast)

        # When HUD supplies scoop_warning ('TOO FAST' or 'ALIGN'), speaks it verbatim!
        cmp_hud_fast = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, validated=True,
            source='cargo_scoop', scoop_in_range=True, scoop_warning='TOO FAST',
            target_name='Encrypted Data Storage', target_distance='90m',
        )
        fired_hud_fast = mon.update(hud_fast, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_hud_fast, now_mono=20.0)
        self.assertEqual([t for t, _, _ in fired_hud_fast], ['TOO FAST'])

        cmp_hud_align = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, validated=True,
            source='cargo_scoop', scoop_in_range=True, scoop_warning='ALIGN',
            target_name='Encrypted Data Storage', target_distance='88m',
        )
        fired_hud_align = mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_hud_align, now_mono=21.0)
        self.assertEqual([t for t, _, _ in fired_hud_align], ['ALIGN'])

        # Out of scoop cone alerts ONCE on exit with exit direction hint
        cmp_ooc = CompassSnapshot(
            active=True, in_front=False, prev_dir=3, validated=True,
            vector=(0.58, -0.5, 0.64), azimuth_deg=130.8, elevation_deg=40.0, off_axis_deg=120.0,
            source='cargo_scoop', scoop_in_range=False, scoop_out_of_cone=True,
            target_name='Encrypted Data Storage', target_distance='85m',
        )
        fired_ooc = mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_ooc, now_mono=22.0)
        self.assertEqual([t for t, _, _ in fired_ooc], ['스쿠프 시야 이탈, 오른쪽 위 방향으로 선회하세요'])
        self.assertEqual(
            mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_ooc, now_mono=35.0),
            [],
        )
        self.assertEqual(
            mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_95, now_mono=36.0),
            [],
        )
        fired_ooc2 = mon.update(hud_ok, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_ooc, now_mono=38.0)
        self.assertEqual([t for t, _, _ in fired_ooc2], ['스쿠프 시야 이탈, 오른쪽 위 방향으로 선회하세요'])

        # After collecting the canister (no target selected while scoop stays open), do NOT emit phantom out-of-cone
        hud_empty = HudTelemetrySnapshot(speed_text='20', target_name=None, target_distance=None, validated=True)
        cmp_empty = CompassSnapshot(
            active=False, in_front=False, prev_dir=0, validated=True,
            source='cargo_scoop', scoop_in_range=False, scoop_out_of_cone=False,
        )
        self.assertEqual(
            mon.update(hud_empty, supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_empty, now_mono=40.0),
            [],
        )

    def test_supercruise_eta_parsing_and_seven_second_rule_lifecycle(self):
        self.assertAlmostEqual(parse_distance_km('12.5Mm'), 12_500.0)
        self.assertAlmostEqual(parse_distance_km('10.0Ls'), 2_997_924.58)
        self.assertIsNone(parse_distance_km('< 1.00Mm'))
        self.assertAlmostEqual(parse_distance_km('1,234 Ls'), 1_234 * 299_792.458)
        self.assertAlmostEqual(parse_distance_km('12,345.6Ly') / 9_460_730_472_580.8, 12_345.6)
        self.assertIsNone(parse_distance_km('1,23 Ls'))
        self.assertAlmostEqual(compute_supercruise_eta_seconds('1,400Ls', '200.00c'), 7.0, places=2)
        self.assertAlmostEqual(parse_speed_kms('1.00c'), 299_792.458)
        self.assertAlmostEqual(parse_speed_kms('2.00Mm/s'), 2_000.0)
        self.assertAlmostEqual(compute_supercruise_eta_seconds('14.0Ls', '2.00c'), 7.0, places=2)
        self.assertEqual(format_eta_korean(7.2), '약 7초')
        self.assertEqual(format_eta_korean(95.0), '약 1분 35초')

        mon = FlightStateMonitor(cooldown_s=8.0)
        mon.update(
            HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='10.0Ls', speed_text='1.50c', throttle_desired=1.0, validated=True),
            supercruise=True, docked=False, now_mono=1.0,
        )
        self.assertEqual(
            mon.update(
                HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='12.0Ls', speed_text='1.80c', throttle_desired=1.0, validated=True),
                supercruise=True, docked=False, now_mono=2.0,
            ),
            [],
        )

        a_prep = mon.update(
            HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='10.0Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
            supercruise=True, docked=False, now_mono=3.0,
        )
        self.assertEqual([t for t, _, _ in a_prep], ['감속하세요, 현재 속도로 10초'])

        a_seven = mon.update(
            HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='7.0Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
            supercruise=True, docked=False, now_mono=4.0,
        )
        self.assertEqual([t for t, _, _ in a_seven], [])

        a_over = mon.update(
            HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='4.5Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
            supercruise=True, docked=False, now_mono=5.0,
        )
        self.assertEqual([t for t, _, _ in a_over], ['접근 과속, 현재 속도로 4초'])

        a_near = mon.update(
            HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='900km', speed_text='500km/s', throttle_desired=0.75, validated=True),
            supercruise=True, docked=False, now_mono=6.0,
        )
        self.assertEqual([t for t, _, _ in a_near], ['이탈 범위 진입, 안전 이탈 아직 불가'])

        # SAFE DISENGAGE READY via generic_message -> speaks verbatim HUD message once
        a_safe = mon.update(
            HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='800km', speed_text='400km/s', validated=True),
            supercruise=True, docked=False, generic_message='PRESS [J] TO DISENGAGE', now_mono=7.0,
        )
        self.assertEqual([t for t, _, _ in a_safe], ['PRESS [J] TO DISENGAGE'])
        self.assertEqual(
            mon.update(
                HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='750km', speed_text='380km/s', validated=True),
                supercruise=True, docked=False, generic_message='PRESS [J] TO DISENGAGE', now_mono=8.0,
            ),
            [],
        )

        # 5.3s ETA falls in eta_seven (no dead zone) and BH/AEBE/MS stars are non-scoopable.
        mon2 = FlightStateMonitor(cooldown_s=8.0)
        mon2.update(
            HudTelemetrySnapshot(target_name='Mawson Dock', cruise_distance='9.0Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
            supercruise=True, docked=False, now_mono=1.0,
        )
        a_53 = mon2.update(
            HudTelemetrySnapshot(target_name='Mawson Dock', cruise_distance='5.3Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
            supercruise=True, docked=False, now_mono=2.0,
        )
        self.assertEqual([t for t, _, _ in a_53], ['감속하세요, 현재 속도로 5초'])

        for bad_star in ('BH', 'AEBE', 'MS'):
            txt = format_route_readiness(
                system_name='Matet', fuel_main=2.0, fuel_capacity=2.0,
                supercruise=False, docked=False, mass_locked=False, fsd_cooldown=False, fsd_charging=False,
                nav_route={'Route': [{'StarSystem': 'Matet'}, {'StarSystem': 'Sag A', 'StarClass': bad_star}]},
                scoopable_classes=frozenset({'K', 'G', 'B', 'F', 'O', 'A', 'M'}),
            )
            self.assertIn('연료 보충 불가', txt, msg=f'{bad_star} must not be scoopable')
        giant_txt = format_route_readiness(
            system_name='Matet', fuel_main=2.0, fuel_capacity=2.0,
            supercruise=False, docked=False, mass_locked=False, fsd_cooldown=False, fsd_charging=False,
            nav_route={'Route': [{'StarSystem': 'Matet'}, {'StarSystem': 'Betel', 'StarClass': 'K_OrangeGiant'}]},
            scoopable_classes=frozenset({'K', 'G', 'B', 'F', 'O', 'A', 'M'}),
        )
        self.assertIn('연료 보충 가능', giant_txt)

        # Near a planet (Orbital Cruise), station 1Mm safe-disengage proximity cue must NOT fire!
        mon_pl = FlightStateMonitor(cooldown_s=8.0)
        mon_pl.update(
            HudTelemetrySnapshot(target_name='Aitkins Hub', cruise_distance='1.20Mm', speed_text='180km/s', throttle_desired=0.75, validated=True),
            supercruise=True, docked=False, near_planet=True, now_mono=1.0,
        )
        self.assertEqual(
            mon_pl.update(
                HudTelemetrySnapshot(target_name='Aitkins Hub', cruise_distance='900km', speed_text='150km/s', throttle_desired=0.75, validated=True),
                supercruise=True, docked=False, near_planet=True, now_mono=2.0,
            ),
            [],
        )

    def test_fuel_scooping_milestones_heat_safety_and_rapid_supercruise_fuel_drain(self):
        mon = FlightStateMonitor(cooldown_s=8.0)
        a0 = mon.update(
            HudTelemetrySnapshot(heat_text='58%', validated=True),
            supercruise=True, docked=False, scooping_fuel=True, fuel_ratio=0.40, now_mono=0.0,
        )
        self.assertEqual(a0, [])

        a1 = mon.update(
            HudTelemetrySnapshot(heat_text='68%', validated=True),
            supercruise=True, docked=False, scooping_fuel=True, fuel_ratio=0.52, now_mono=2.0,
        )
        texts1 = [t for t, _, _ in a1]
        self.assertIn('연료 50%', texts1)
        self.assertTrue(any('열 상승' in t for t in texts1))

        a2 = mon.update(
            HudTelemetrySnapshot(heat_text='80%', validated=True),
            supercruise=True, docked=False, scooping_fuel=True, fuel_ratio=0.996, now_mono=4.0,
        )
        texts2 = [t for t, _, _ in a2]
        self.assertTrue(any('열 위험' in t for t in texts2))
        self.assertTrue(any('연료 보충 완료' in t for t in texts2))

        mon.update(
            HudTelemetrySnapshot(heat_text='50%', validated=True),
            supercruise=True, docked=False, scooping_fuel=False, fuel_ratio=0.32, now_mono=10.0,
        )
        a_drain = mon.update(
            HudTelemetrySnapshot(heat_text='65%', validated=True),
            supercruise=True, docked=False, scooping_fuel=False, fuel_ratio=0.22, now_mono=12.0,
        )
        self.assertTrue(any('연료 급감 주의' in t and '22%' in t for t, _, _ in a_drain))

        a_slow = mon.update(
            HudTelemetrySnapshot(heat_text='40%', validated=True),
            supercruise=True, docked=False, scooping_fuel=False, fuel_ratio=0.14, now_mono=112.0,
        )
        self.assertFalse(any('연료 급감' in t for t, _, _ in a_slow))

    def test_english_parity_eta_route_seven_second_rule_scoop_and_docking(self):
        from native.scaleform.models import CompassSnapshot

        with use_language('en'):
            self.assertEqual(format_eta(7.2), 'about 7 seconds')
            self.assertEqual(format_eta_korean(95.0), 'about 1 minute 35 seconds')

            nav = {
                'Route': [
                    {'StarSystem': 'Matet', 'StarClass': 'M'},
                    {'StarSystem': 'Dromi', 'StarClass': 'K'},
                    {'StarSystem': 'Orna', 'StarClass': 'L'},
                ],
            }
            txt = format_route_readiness(
                system_name='Matet', fuel_main=1.7, fuel_capacity=2.0,
                supercruise=False, docked=False, mass_locked=False, fsd_cooldown=False, fsd_charging=False,
                nav_route=nav, scoopable_classes=SCOOPABLE_STAR_CLASSES,
            )
            self.assertIn('Current system Matet', txt)
            self.assertIn('Fuel 85%', txt)
            self.assertIn('Route to Orna, 2 jumps, next jump Dromi, class K, scoopable', txt)
            self.assertIn('FSD ready', txt)

            mon = FlightStateMonitor(cooldown_s=8.0)
            mon.update(
                HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='12.0Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
                supercruise=True, docked=False, now_mono=1.0,
            )
            a_prep = mon.update(
                HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='10.0Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
                supercruise=True, docked=False, now_mono=2.0,
            )
            self.assertEqual([t for t, _, _ in a_prep], ['Slow down, 10 seconds at current speed'])

            a_7 = mon.update(
                HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='7.0Ls', speed_text='1.00c', throttle_desired=1.0, validated=True),
                supercruise=True, docked=False, now_mono=3.0,
            )
            self.assertEqual([t for t, _, _ in a_7], [])

            a_near = mon.update(
                HudTelemetrySnapshot(target_name='Coelho Station', cruise_distance='900km', speed_text='500km/s', throttle_desired=0.75, validated=True),
                supercruise=True, docked=False, now_mono=4.0,
            )
            self.assertEqual([t for t, _, _ in a_near], ['Within drop range, safe disengage not ready yet'])

            # Fuel scoop & SCO coaching in English
            mon.update(
                HudTelemetrySnapshot(heat_text='58%', validated=True),
                supercruise=True, docked=False, scooping_fuel=True, fuel_ratio=0.45, now_mono=10.0,
            )
            a_sc = mon.update(
                HudTelemetrySnapshot(heat_text='80%', validated=True),
                supercruise=True, docked=False, scooping_fuel=True, fuel_ratio=0.55, now_mono=12.0,
            )
            self.assertIn('Fuel 50%', [t for t, _, _ in a_sc])
            self.assertTrue(any('Heat danger' in t for t, _, _ in a_sc))

            # Docking range & cargo scoop in English
            mon.on_station_drop('Coelho Station')
            mon.update(HudTelemetrySnapshot(target_name='Coelho Station', target_distance='8.50km', validated=True), supercruise=False, docked=False, now_mono=20.0)
            a_dock = mon.update(HudTelemetrySnapshot(target_name='Coelho Station', target_distance='7.20km', validated=True), supercruise=False, docked=False, now_mono=21.0)
            self.assertEqual([t for t, _, _ in a_dock], ['Coelho Station, within 7.5 km docking request range'])

            cmp_ooc = CompassSnapshot(
                active=True, in_front=False, prev_dir=3, validated=True,
                azimuth_deg=120.0, elevation_deg=25.0, source='cargo_scoop',
                scoop_out_of_cone=True, target_name='Data', target_distance='95m',
            )
            a_ooc = mon.update(
                HudTelemetrySnapshot(speed_text='48', target_name='Data', target_distance='95m', validated=True),
                supercruise=False, docked=False, cargo_scoop=True, compass_snap=cmp_ooc, now_mono=25.0,
            )
            texts_ooc = [t for t, _, _ in a_ooc]
            self.assertIn('Cargo scoop speed too high, slow below 40', texts_ooc)
            self.assertIn('Target out of scoop cone, turn right up', texts_ooc)

    def test_normal_space_obstacle_blocked_forward_reverse_and_false_positive_guards(self):
        for lang, fwd_needle, rev_needle in (
            ('ko', '전방 장애물에 막혀 전진할 수 없습니다', '후방 장애물에 막혀 후진할 수 없습니다'),
            ('en', 'Blocked ahead', 'Blocked behind'),
        ):
            with self.subTest(lang=lang), use_language(lang):
                mon = FlightStateMonitor()
                # Without PROX/Impact, zero speed + throttle must NOT falsely fire.
                for ts in (1.0, 2.5, 4.0):
                    self.assertEqual(
                        mon.update(
                            HudTelemetrySnapshot(speed_text='0', throttle_desired=0.6, validated=True),
                            supercruise=False, docked=False, proximity_active=False, recent_impact=False,
                            now_mono=ts,
                        ),
                        [],
                    )
                # With PROX active, forward throttle >=15% & speed <=2 for >=2s fires once then respects 12s cooldown.
                self.assertEqual(
                    mon.update(
                        HudTelemetrySnapshot(speed_text='0', throttle_desired=0.59, validated=True),
                        supercruise=False, docked=False, proximity_active=True, now_mono=10.0,
                    ),
                    [],
                )
                self.assertEqual(
                    mon.update(
                        HudTelemetrySnapshot(speed_text='1', throttle_desired=0.59, validated=True),
                        supercruise=False, docked=False, proximity_active=True, now_mono=11.5,
                    ),
                    [],
                )
                a_fwd = mon.update(
                    HudTelemetrySnapshot(speed_text='0', throttle_desired=0.59, validated=True),
                    supercruise=False, docked=False, proximity_active=True, now_mono=12.1,
                )
                self.assertEqual(len(a_fwd), 1)
                self.assertIn(fwd_needle, a_fwd[0][0])
                # Cooldown suppresses repeat at +3s.
                self.assertEqual(
                    mon.update(
                        HudTelemetrySnapshot(speed_text='0', throttle_desired=0.59, validated=True),
                        supercruise=False, docked=False, proximity_active=True, now_mono=15.0,
                    ),
                    [],
                )
                # Speed recovering above 2 m/s resets timer cleanly.
                self.assertEqual(
                    mon.update(
                        HudTelemetrySnapshot(speed_text='12', throttle_desired=0.59, validated=True),
                        supercruise=False, docked=False, proximity_active=True, now_mono=16.0,
                    ),
                    [],
                )
                # Reverse throttle blocked with recent_impact fires reverse alert after cooldown.
                mon.update(
                    HudTelemetrySnapshot(speed_text='0', throttle_desired=-0.4, validated=True),
                    supercruise=False, docked=False, recent_impact=True, now_mono=25.0,
                )
                a_rev = mon.update(
                    HudTelemetrySnapshot(speed_text='0', throttle_desired=-0.4, validated=True),
                    supercruise=False, docked=False, recent_impact=True, now_mono=27.2,
                )
                self.assertEqual(len(a_rev), 1)
                self.assertIn(rev_needle, a_rev[0][0])
                # Supercruise & docked never fire obstacle-blocked alerts.
                self.assertEqual(
                    mon.update(
                        HudTelemetrySnapshot(speed_text='0', throttle_desired=0.5, validated=True),
                        supercruise=True, docked=False, proximity_active=True, now_mono=45.0,
                    ),
                    [],
                )
                self.assertEqual(
                    mon.update(
                        HudTelemetrySnapshot(speed_text='0', throttle_desired=0.5, validated=True),
                        supercruise=False, docked=True, proximity_active=True, now_mono=50.0,
                    ),
                    [],
                )

    def test_compass_whisper_gate_vertical_hysteresis_cooldowns_and_alignment_suppression_ko_en(self):
        from native.scaleform.models import CompassSnapshot

        for label_12, label_6, label_3 in (
            ('위, 12시 방향', '아래, 6시 방향', '오른쪽, 3시 방향'),
            ("above, 12 o'clock", "below, 6 o'clock", "right, 3 o'clock"),
            (None, None, None),
        ):
            with self.subTest(label_12=label_12):
                now = [0.0]
                gate = CompassWhisperGate(clock=lambda: now[0])

                # Initial 12 o'clock vertical whisper allowed
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=5.0, elevation_deg=22.0, off_axis_deg=22.5,
                    in_front=True, aligned=False, label_text=label_12,
                ))

                # Vertical pitch oscillation 12 -> 6 at +1.0s (< 2.2s, small angle delta) suppressed!
                now[0] = 1.0
                self.assertFalse(gate.should_whisper(
                    azimuth_deg=-4.0, elevation_deg=-20.0, off_axis_deg=20.4,
                    in_front=True, aligned=False, label_text=label_6,
                ))

                # Same vertical bucket (12 o'clock) at +3.5s (< 4.5s) suppressed!
                now[0] = 3.5
                self.assertFalse(gate.should_whisper(
                    azimuth_deg=3.0, elevation_deg=21.0, off_axis_deg=21.2,
                    in_front=True, aligned=False, label_text=label_12,
                ))

                # Same vertical bucket (12 o'clock) at +4.6s (>= 4.5s) allowed!
                now[0] = 4.6
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=2.0, elevation_deg=20.0, off_axis_deg=20.1,
                    in_front=True, aligned=False, label_text=label_12,
                ))

                # Flip 12 -> 6 at +2.3s (>= 2.2s hysteresis) allowed!
                now[0] = 6.9
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=-6.0, elevation_deg=-18.0, off_axis_deg=19.0,
                    in_front=True, aligned=False, label_text=label_6,
                ))

                # Flip 6 -> 12 at +0.8s (< 2.2s) WITH meaningful off-axis jump (>= 15 deg) allowed!
                now[0] = 7.7
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=4.0, elevation_deg=40.0, off_axis_deg=40.2,
                    in_front=True, aligned=False, label_text=label_12,
                ))

                # General direction (3 o'clock): suppressed at +2.0s (< 2.8s), allowed at +2.9s (>= 2.8s)
                now[0] = 9.7
                self.assertFalse(gate.should_whisper(
                    azimuth_deg=60.0, elevation_deg=2.0, off_axis_deg=60.0,
                    in_front=True, aligned=False, label_text=label_3,
                ))
                now[0] = 10.6
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=60.0, elevation_deg=2.0, off_axis_deg=60.0,
                    in_front=True, aligned=False, label_text=label_3,
                ))
                now[0] = 12.5
                self.assertFalse(gate.should_whisper(
                    azimuth_deg=55.0, elevation_deg=2.0, off_axis_deg=55.0,
                    in_front=True, aligned=False, label_text=label_3,
                ))
                now[0] = 13.5
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=55.0, elevation_deg=2.0, off_axis_deg=55.0,
                    in_front=True, aligned=False, label_text=label_3,
                ))

                # Aligned or <= 8.0 deg off-axis always suppressed (also accepts CompassSnapshot directly)
                now[0] = 30.0
                self.assertFalse(gate.should_whisper(CompassSnapshot(
                    active=True, in_front=True, prev_dir=1,
                    azimuth_deg=2.0, elevation_deg=2.0, off_axis_deg=2.8, aligned=True, validated=True,
                )))
                self.assertFalse(gate.should_whisper(CompassSnapshot(
                    active=True, in_front=True, prev_dir=1,
                    azimuth_deg=5.0, elevation_deg=5.0, off_axis_deg=7.5, aligned=False, validated=True,
                )))

                # reset() allows immediate next whisper
                gate.reset()
                self.assertTrue(gate.should_whisper(
                    azimuth_deg=5.0, elevation_deg=22.0, off_axis_deg=22.5,
                    in_front=True, aligned=False, label_text=label_12, now_mono=30.1,
                ))

    def test_low_speed_precision_coaching_ko_en(self):
        from native.scaleform.models import CompassSnapshot

        for lang, speed_needle in (
            ('ko', 'Shift+1 25퍼센트로 감속'),
            ('en', 'press Shift+1 for 25% throttle'),
        ):
            with self.subTest(lang=lang), use_language(lang):
                mon = FlightStateMonitor()
                wide_lat = CompassSnapshot(
                    active=True, in_front=True, prev_dir=1,
                    azimuth_deg=72.0, elevation_deg=10.0, off_axis_deg=72.5,
                    aligned=False, validated=True,
                )
                center = CompassSnapshot(
                    active=True, in_front=True, prev_dir=1,
                    azimuth_deg=10.0, elevation_deg=5.0, off_axis_deg=11.0,
                    aligned=False, validated=True,
                )
                behind = CompassSnapshot(
                    active=True, in_front=False, prev_dir=3,
                    azimuth_deg=170.0, elevation_deg=5.0, off_axis_deg=165.0,
                    aligned=False, validated=True,
                )

                # A target far to the side or behind brings no flying advice
                for now, snap in enumerate((wide_lat, wide_lat, wide_lat, behind, behind, behind), start=1):
                    self.assertEqual(mon.evaluate_maneuver_coaching(snap, now_mono=now * 2.0), [])

                # Open space high speed (prox_active=False, waypoint_active=False) -> NO warning
                self.assertEqual(
                    mon.evaluate_maneuver_coaching(center, speed_ms=160.0, throttle_ratio=0.9, now_mono=30.0),
                    [],
                )
                # Tight space low speed -> NO warning
                self.assertEqual(
                    mon.evaluate_maneuver_coaching(center, speed_ms=65.0, throttle_ratio=0.25, prox_active=True, now_mono=31.0),
                    [],
                )
                # Tight space high speed (prox_active + speed_ms >= 115) -> fires once, then 12s cooldown
                s1 = mon.evaluate_maneuver_coaching(center, speed_ms=125.0, throttle_ratio=0.5, prox_active=True, now_mono=32.0)
                self.assertEqual(len(s1), 1)
                self.assertIn(speed_needle, s1[0][0])
                self.assertEqual(s1[0][2], 'flight:precision_speed_warning')
                self.assertEqual(
                    mon.evaluate_maneuver_coaching(center, speed_ms=140.0, prox_active=True, now_mono=40.0),
                    [],
                )
                # After >= 12s cooldown, waypoint_active + throttle_ratio >= 0.65 fires warning
                s2 = mon.evaluate_maneuver_coaching(center, speed_ms=90.0, throttle_ratio=0.75, waypoint_active=True, now_mono=45.0)
                self.assertEqual(len(s2), 1)
                self.assertIn(speed_needle, s2[0][0])

                # Suppressed in supercruise, docked, or quiet verbosity
                for kw in (
                    {'supercruise': True},
                    {'docked': True},
                    {'verbosity': 'quiet'},
                ):
                    with self.subTest(guard=kw):
                        self.assertEqual(
                            mon.evaluate_maneuver_coaching(
                                behind, speed_ms=200.0, throttle_ratio=1.0,
                                prox_active=True, waypoint_active=True, now_mono=100.0, **kw,
                            ),
                            [],
                        )

    def test_precision_speed_warning_uses_active_set_speed25_binding(self):
        from native.scaleform.models import CompassSnapshot

        center = CompassSnapshot(
            active=True, in_front=True, prev_dir=1,
            azimuth_deg=5.0, elevation_deg=0.0, off_axis_deg=5.0,
            aligned=True, validated=True,
        )
        v2_binds = {
            'confirmed': True,
            'actions_by_context': {'ship': {'SetSpeed25': [{'key': 'Key_1', 'modifiers': ['Key_LeftShift']}]}},
        }
        custom_binds = {
            'confirmed': True,
            'actions_by_context': {'ship': {'SetSpeed25': [{'key': 'Key_2', 'modifiers': []}]}},
        }
        unbound_binds = {
            'confirmed': True,
            'actions_by_context': {'ship': {'SetSpeed25': [{'key': '{NoDevice}', 'modifiers': []}]}},
        }
        for lang, v2_key in (('ko', '왼쪽 Shift+1'), ('en', 'Left Shift+1')):
            with self.subTest(lang=lang), use_language(lang):
                m1 = FlightStateMonitor()
                a_v2 = m1.evaluate_maneuver_coaching(center, speed_ms=280.0, prox_active=True, now_mono=10.0, bindings=v2_binds)
                self.assertEqual(len(a_v2), 1)
                self.assertIn(v2_key, a_v2[0][0])
                self.assertNotIn('F2', a_v2[0][0])

                m2 = FlightStateMonitor()
                a_custom = m2.evaluate_maneuver_coaching(center, speed_ms=280.0, prox_active=True, now_mono=10.0, bindings=custom_binds)
                self.assertEqual(len(a_custom), 1)
                self.assertIn('2 25' if lang == 'ko' else 'press 2 for 25%', a_custom[0][0])
                self.assertNotIn('F2', a_custom[0][0])
                self.assertNotIn('Shift+1', a_custom[0][0])

                m3 = FlightStateMonitor()
                a_unb = m3.evaluate_maneuver_coaching(center, speed_ms=280.0, prox_active=True, now_mono=10.0, bindings=unbound_binds)
                self.assertEqual(len(a_unb), 1)
                self.assertNotIn('F2', a_unb[0][0])
                self.assertNotIn('Shift+1', a_unb[0][0])

    def test_evaluate_maneuver_coaching_reverse_speed_and_non_finite_bool_guards(self):
        from native.scaleform.models import CompassSnapshot

        center = CompassSnapshot(
            active=True, in_front=True, prev_dir=1,
            azimuth_deg=5.0, elevation_deg=0.0, off_axis_deg=5.0,
            aligned=True, validated=True,
        )
        for lang, speed_needle in (
            ('ko', 'Shift+1 25퍼센트로 감속'),
            ('en', 'press Shift+1 for 25% throttle'),
        ):
            with self.subTest(lang=lang), use_language(lang):
                mon = FlightStateMonitor()
                # Fast reverse speed (negative speed_ms) with neutral throttle triggers warning
                rev = mon.evaluate_maneuver_coaching(
                    center, speed_ms=-140.0, throttle_ratio=0.0, prox_active=True, now_mono=10.0,
                )
                self.assertEqual(len(rev), 1)
                self.assertEqual(rev[0][2], 'flight:precision_speed_warning')
                self.assertIn(speed_needle, rev[0][0])

                # Non-finite / bool inputs never trigger false warnings
                mon2 = FlightStateMonitor()
                for bad_speed, bad_thr in (
                    (True, False),
                    (float('nan'), float('nan')),
                    (float('inf'), float('-inf')),
                    (90.0, True),
                    (True, 0.0),
                ):
                    self.assertEqual(
                        mon2.evaluate_maneuver_coaching(
                            center, speed_ms=bad_speed, throttle_ratio=bad_thr,
                            prox_active=True, waypoint_active=True, now_mono=20.0,
                        ),
                        [],
                    )

    def test_poll_flight_monitor_high_throttle_and_reverse_warning_ko_en(self):
        from datetime import datetime, timezone
        import queue
        import threading
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from native.scaleform.models import CompassSnapshot
        from elite_access.accessibility import AccessibilityEngine
        from elite_access.protocol import Observation
        from elite_access.runtime.monitors_flight import FlightMonitorsMixin
        from elite_access.runtime.worker import ProductWorker
        from elite_access.ui import UIProvider

        def _make_worker():
            now_dt = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
            engine = AccessibilityEngine(now=lambda: now_dt)
            seq = [0]

            def set_status_flags(flags: int) -> None:
                seq[0] += 1
                ts = now_dt.isoformat().replace('+00:00', 'Z')
                engine.consume(Observation(
                    'build', 'sess', seq[0], ts, 'status', 'Status',
                    {'event': 'Status', 'timestamp': ts, 'Flags': flags, 'Flags2': 0, 'GuiFocus': 0},
                ))

            # Normal space in main ship: InMainShip (1 << 24)
            set_status_flags(1 << 24)

            prox_flag = [False]
            compass_holder = [None]
            delivered = []

            w = ProductWorker.__new__(ProductWorker)
            w.engine = engine
            w.stop = threading.Event()
            w._flight_hud_samples = queue.SimpleQueue()
            w.post_jump_avoidance = None
            w._cached_flight_flags = {}
            w._cached_supercruise_active = False
            w._cached_combat_context_active = False
            w._cached_engine_target_name = None
            w._latest_heat_pct = None
            w._latest_heat_pct_mono = 0.0
            w._latest_hud_speed_text = None
            w._last_generic_hud_message = None
            w._last_sc_impact_mono = 0.0
            w._last_beacon_mode_decision = None
            w._orbital_monitor_active = False
            w._orbital_hud_live = False
            w.spatial_beacon = None
            w._manual_beacon_enabled = False
            w._scoop_auto_suppressed = False
            w._interdiction_auto_suppressed = False
            w._docking_granted_active = False
            w._docking_pad_live = False
            w._docking_beacon_active = False
            w._docking_monitor_active = False
            w._auto_beacon_active = False
            w._seamless_beacon_auto_active = False
            w.flight_monitor = FlightStateMonitor()
            w.ship_computer_monitor = SimpleNamespace(
                proximity_active=lambda: prox_flag[0],
                recent_impact=lambda: False,
            )
            w.controller = SimpleNamespace(verbosity='normal', _ship_feedback=None)
            w.bindings = {
                'confirmed': True,
                'actions_by_context': {'ship': {'SetSpeed25': [{'key': 'Key_1', 'modifiers': ['Key_LeftShift']}]}},
            }
            w.provider = Mock(spec=UIProvider)
            w.provider.latest_compass_snapshot.side_effect = lambda max_age_s=1.5: compass_holder[0]
            w.provider.query_data_flow.return_value = None
            w.deliver = delivered.extend
            return w, set_status_flags, prox_flag, compass_holder, delivered

        waypoint_cmp = CompassSnapshot(
            active=True, in_front=True, prev_dir=1,
            azimuth_deg=5.0, elevation_deg=0.0, off_axis_deg=5.0,
            aligned=True, validated=True, source='waypoint',
        )

        for lang, key_needle in (('ko', '왼쪽 Shift+1 25퍼센트로 감속'), ('en', 'press Left Shift+1 for 25% throttle')):
            with self.subTest(lang=lang), use_language(lang):
                clock_val = [100.0]
                with patch('elite_access.flight_monitor.time.monotonic', side_effect=lambda: clock_val[0]):
                    w, set_flags, prox_flag, compass_holder, delivered = _make_worker()

                    # 1. Forward high throttle (0.75) at low speed (90 m/s) with prox_active -> fires
                    prox_flag[0] = True
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(len(delivered), 1)
                    self.assertIn(key_needle, delivered[0].text)
                    self.assertTrue(delivered[0].key.startswith('flight:precision_speed_warning:'))

                    # 2. Within 12s cooldown -> suppressed
                    delivered.clear()
                    clock_val[0] = 108.0
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    # 3. After 12s cooldown, waypoint_active + forward high throttle -> fires
                    clock_val[0] = 120.0
                    prox_flag[0] = False
                    compass_holder[0] = waypoint_cmp
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(len(delivered), 1)
                    self.assertIn(key_needle, delivered[0].text)

                    # 4. Negative reverse speed (-130) & negative reverse throttle (-0.80) -> fires
                    delivered.clear()
                    clock_val[0] = 140.0
                    compass_holder[0] = None
                    prox_flag[0] = True
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='-130', throttle_desired=-0.80, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(len(delivered), 1)
                    self.assertIn(key_needle, delivered[0].text)

                    # 5. Pure reverse high speed (-130) with zero throttle (0.0) -> fires via parse_normal_space_speed_ms
                    delivered.clear()
                    clock_val[0] = 160.0
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='-130', throttle_desired=0.0, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(len(delivered), 1)
                    self.assertIn(key_needle, delivered[0].text)

                    # 6. Zero throttle_desired=0.0 must NOT fall back to throttle_ratio=0.95
                    delivered.clear()
                    clock_val[0] = 180.0
                    w._flight_hud_samples.put(SimpleNamespace(
                        speed_text='90', throttle_desired=0.0, throttle_ratio=0.95,
                        heat_text=None, cruise_alignment=None, target_name=None, target_distance=None,
                    ))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    # 7. Supercruise speed string ('1.50c') with 0.0 throttle parses speed_ms as None -> no warning
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='1.50c', throttle_desired=0.0, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    # 8. Open space (prox_active=False, waypoint_active=False) -> muted
                    clock_val[0] = 200.0
                    prox_flag[0] = False
                    compass_holder[0] = None
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='-130', throttle_desired=-0.80, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    # 9. Supercruise muting gate -> muted
                    clock_val[0] = 220.0
                    prox_flag[0] = True
                    set_flags((1 << 24) | (1 << 4))
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    # 10. Docked muting gate -> muted
                    clock_val[0] = 240.0
                    set_flags((1 << 24) | (1 << 0))
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    # 11. Combat muting gate (hardpoints deployed / _last_beacon_mode_decision.is_combat) -> muted
                    clock_val[0] = 260.0
                    set_flags((1 << 24) | (1 << 6))
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])

                    clock_val[0] = 280.0
                    set_flags(1 << 24)
                    w._last_beacon_mode_decision = SimpleNamespace(is_combat=True)
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])
                    w._last_beacon_mode_decision = None

                    # 12. Quiet verbosity muting gate -> muted
                    clock_val[0] = 300.0
                    w.controller.verbosity = 'quiet'
                    w._flight_hud_samples.put(HudTelemetrySnapshot(speed_text='90', throttle_desired=0.75, validated=True))
                    FlightMonitorsMixin._poll_flight_monitor(w)
                    self.assertEqual(delivered, [])


if __name__ == '__main__':
    unittest.main()
