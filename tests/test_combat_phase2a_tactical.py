"""Offline KO/EN unit tests for Mode Arbiter safety guards, auto mount detection,
Phase 2A CombatTacticalMonitor (5 manual enhancements), and dynamic key hints."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))

from elite_access.trace import _validate_and_freeze_payload
from elite_access.combat_arbiter import (
    FIXED_CONE_ENTER_DEG,
    GIMBAL_CONE_ENTER_DEG,
    detect_defense_modules,
    evaluate_beacon_mode,
    evaluate_combat_range,
    format_bound_action,
    parse_distance_meters,
    resolve_firing_cone_deg,
    select_hostile_emitters,
)
from elite_access.combat_survival_monitor import CombatSurvivalMonitor
from elite_access.combat_tactical_monitor import CombatTacticalMonitor
from elite_access.docking_monitor import ManualDockingMonitor
from elite_access.flight_monitor import FlightStateMonitor
from elite_access.i18n import is_korean, use_language
from elite_access.runtime.monitors_tactical import TacticalMonitorsMixin
from elite_access.runtime.radar_compass import RadarCompassMixin


def _make_v2_bindings() -> dict:
    ship = {
        'RollLeftButton': [{'key': 'Key_U', 'modifiers': []}],
        'RollRightButton': [{'key': 'Key_O', 'modifiers': []}],
        'PitchUpButton': [{'key': 'Key_I', 'modifiers': []}],
        'PitchDownButton': [{'key': 'Key_K', 'modifiers': []}],
        'PlayerHUDModeToggle': [{'key': 'Key_M', 'modifiers': ['Key_LeftShift']}],
        'LandingGearToggle': [{'key': 'Key_L', 'modifiers': ['Key_LeftControl']}],
        'UseShieldCell': [{'key': 'Key_V', 'modifiers': ['Key_LeftShift']}],
        'DeployHeatSink': [{'key': 'Key_X', 'modifiers': ['Key_LeftShift']}],
        'DeployHardpointToggle': [{'key': 'Key_U', 'modifiers': ['Key_LeftControl']}],
        'HyperSuperCombination': [{'key': 'Key_J', 'modifiers': ['Key_LeftControl']}],
        'SecondaryFire': [{'key': 'Key_B', 'modifiers': []}],
        'CycleNextSubsystem': [{'key': 'Key_Y', 'modifiers': []}],
    }
    return {
        'confirmed': True,
        'actions': ship,
        'actions_by_context': {'ship': ship, 'general': ship},
    }


class BeaconModeArbiterSafetyTests(unittest.TestCase):
    """Verify strict Navigation vs Combat safety boundaries with zero misclassifications."""

    def test_navigation_hard_locks_never_enter_combat(self):
        # Supercruise with danger + radar contacts -> MUST stay navigation
        d_sc = evaluate_beacon_mode(
            supercruise=True, in_danger=True, hardpoints=True,
            compass_source='radar_target', compass_active=True, compass_in_front=True,
            radar_target_is_ship=True, target_is_hostile=True, radar_has_hostile=True,
            in_range=True,
        )
        self.assertEqual(d_sc.mode, 'navigation')
        self.assertFalse(d_sc.allow_crosshair)
        self.assertFalse(d_sc.suppress_nav_whispers)

        # Interdiction -> MUST stay navigation with compass_align disabled
        d_int = evaluate_beacon_mode(
            interdicted=True, in_danger=True, compass_source='compass',
            compass_active=True, compass_in_front=True,
        )
        self.assertEqual(d_int.mode, 'navigation')
        self.assertFalse(d_int.allow_compass_align)

        # Cargo scoop collecting canister after fight -> MUST stay navigation
        d_scoop = evaluate_beacon_mode(
            cargo_scoop=True, compass_source='cargo_scoop', compass_active=True,
            compass_in_front=True, radar_has_hostile=True,
        )
        self.assertEqual(d_scoop.mode, 'navigation')
        self.assertTrue(d_scoop.allow_compass_align)
        self.assertTrue(d_scoop.allow_hostile_soundscape)

        # Approaching station with friendly/neutral/armed security nearby, hardpoints stowed -> navigation
        d_station = evaluate_beacon_mode(
            hardpoints=False, compass_source='compass', compass_active=True,
            compass_in_front=True, radar_has_armed=True, radar_target_is_ship=False,
        )
        self.assertEqual(d_station.mode, 'navigation')
        self.assertTrue(d_station.allow_compass_align)

        # Analysis-mode scanning (wake/cargo/mining) without hostile/danger -> navigation
        d_scan = evaluate_beacon_mode(
            hud_analysis_mode=True, hardpoints=True,
            compass_source='radar_target', compass_active=True, compass_in_front=True,
            radar_target_is_ship=True, target_is_hostile=False, in_danger=False, in_range=True,
        )
        self.assertEqual(d_scan.mode, 'navigation')
        self.assertFalse(d_scan.allow_crosshair)

    def test_combat_hard_locks_never_drop_to_navigation_mid_fight(self):
        # In range & front hemisphere + hardpoints + combat mode -> 1 kHz crosshair
        d_fire = evaluate_beacon_mode(
            hardpoints=True, hud_analysis_mode=False,
            compass_source='radar_target', compass_active=True, compass_in_front=True,
            radar_target_is_ship=True, target_is_hostile=True, in_range=True,
        )
        self.assertEqual(d_fire.mode, 'combat_crosshair')
        self.assertTrue(d_fire.allow_crosshair)
        self.assertFalse(d_fire.allow_compass_align)
        self.assertTrue(d_fire.suppress_nav_whispers)

        # Out of range -> stays combat_pursuit (never crosshair, never navigation)
        d_oor = evaluate_beacon_mode(
            hardpoints=True, compass_source='radar_target', compass_active=True,
            compass_in_front=True, radar_target_is_ship=True, in_range=False,
        )
        self.assertEqual(d_oor.mode, 'combat_pursuit')
        self.assertFalse(d_oor.allow_crosshair)
        self.assertFalse(d_oor.allow_compass_align)

        # Target crossed behind -> stays combat_pursuit
        d_behind = evaluate_beacon_mode(
            hardpoints=True, compass_source='radar_target', compass_active=True,
            compass_in_front=False, radar_target_is_ship=True, in_range=True,
        )
        self.assertEqual(d_behind.mode, 'combat_pursuit')
        self.assertFalse(d_behind.allow_crosshair)

        # Accidental Analysis Mode mid-fight with hostile locked -> combat_pursuit (never false fire tone, never nav)
        d_acc_analysis = evaluate_beacon_mode(
            hardpoints=True, hud_analysis_mode=True, in_danger=True,
            compass_source='radar_target', compass_active=True, compass_in_front=True,
            radar_target_is_ship=True, target_is_hostile=True, in_range=True,
        )
        self.assertEqual(d_acc_analysis.mode, 'combat_pursuit')
        self.assertFalse(d_acc_analysis.allow_crosshair)
        self.assertTrue(d_acc_analysis.is_combat)

        # Target lock broken while hostile still on radar -> stays combat_pursuit
        d_lost = evaluate_beacon_mode(
            hardpoints=True, compass_source='radar_contact', compass_active=True,
            compass_in_front=True, radar_has_hostile=True, radar_target_is_ship=False,
        )
        self.assertEqual(d_lost.mode, 'combat_pursuit')

    def test_deliberate_retreat_retract_and_lock_escape_system_restores_navigation(self):
        # Player retracts hardpoints and locks adjacent star for High-Wake -> navigation aligns escape
        d_retreat = evaluate_beacon_mode(
            hardpoints=False, in_danger=True,
            compass_source='compass', compass_active=True, compass_in_front=True,
            radar_target_is_ship=False, radar_has_hostile=True,
        )
        self.assertEqual(d_retreat.mode, 'navigation')
        self.assertTrue(d_retreat.allow_compass_align)
        self.assertTrue(d_retreat.allow_hostile_soundscape)

    def test_res_nav_beacon_locked_pirate_overrides_background_station_compass(self):
        class _DummyRuntime(RadarCompassMixin):
            def __init__(self):
                self._manual_beacon_enabled = True
                self._cached_flight_flags = {
                    'supercruise': False, 'hardpoints': True, 'in_danger': True,
                }
                self._latest_radar_snap = SimpleNamespace(
                    visible=True,
                    blips=(SimpleNamespace(
                        targeted=True, affiliation='hostile_red', hardpoints=True,
                        x=0.5, y=0.1, z=0.8, distance_norm=0.4,
                    ),),
                )
                self._latest_radar_snap_mono = 1e12
                self._latest_radar_target_pos = (0.5, 0.1, 0.8)
                self._latest_radar_target_mono = 1e12
                self.provider = None
                self.engine = None
                self._cached_engine_target_name = 'Pirate Cobra'

        rt = _DummyRuntime()
        station_cmp = SimpleNamespace(active=True, source='compass', in_front=True, off_axis_deg=45.0)
        resolved = rt._resolve_live_compass_snapshot(station_cmp)
        self.assertEqual(resolved.source, 'radar_target')

        # Retract hardpoints & drop ship lock (locking station instead) -> immediately restores station compass!
        rt._cached_flight_flags['hardpoints'] = False
        rt._cached_flight_flags['in_danger'] = False
        rt._latest_radar_snap = SimpleNamespace(visible=True, blips=())
        rt._latest_radar_target_pos = None
        resolved_nav = rt._resolve_live_compass_snapshot(station_cmp)
        self.assertIs(resolved_nav, station_cmp)


class AutoMountAndRangeTests(unittest.TestCase):
    def test_auto_mount_detection_switches_per_fire_group(self):
        modules_info = {
            'Modules': [
                {'Slot': 'MediumHardpoint1', 'Item': 'hpt_pulselaser_gimbal_medium'},
                {'Slot': 'MediumHardpoint2', 'Item': 'hpt_railgun_fixed_medium'},
                {'Slot': 'TinyHardpoint1', 'Item': 'hpt_chafflauncher_tiny'},
            ],
        }
        fg1_gimbal = SimpleNamespace(
            hardpoints=(SimpleNamespace(name='Pulse Laser', status_code=3, tracking=False),),
            target_sights=None,
        )
        c1 = resolve_firing_cone_deg(fg1_gimbal, modules_info=modules_info)
        self.assertEqual(c1.enter_deg, GIMBAL_CONE_ENTER_DEG)
        self.assertEqual(c1.mount_kind, 'gimbal')

        fg2_fixed = SimpleNamespace(
            hardpoints=(SimpleNamespace(name='Railgun', status_code=3, tracking=False),),
            target_sights=None,
        )
        c2 = resolve_firing_cone_deg(fg2_fixed, modules_info=modules_info)
        self.assertEqual(c2.enter_deg, FIXED_CONE_ENTER_DEG)
        self.assertEqual(c2.mount_kind, 'fixed')

    def test_auto_mount_training_fallback_keeps_gimbal_even_with_leading_sight(self):
        tr_gimbal = SimpleNamespace(
            hardpoints=(SimpleNamespace(name='Pulse Laser', status_code=19, tracking=True),),
            target_sights=SimpleNamespace(leading_sight_visible=False),
        )
        c_g = resolve_firing_cone_deg(tr_gimbal)
        self.assertEqual(c_g.enter_deg, GIMBAL_CONE_ENTER_DEG)
        self.assertTrue(c_g.native_locked)

        # LeadingSight appears on gimballed Multi-Cannons too — must NOT falsely narrow to fixed!
        tr_mc = SimpleNamespace(
            hardpoints=(SimpleNamespace(name='Multi-Cannon', status_code=3, tracking=False),),
            target_sights=SimpleNamespace(leading_sight_visible=True),
        )
        c_mc = resolve_firing_cone_deg(tr_mc)
        self.assertEqual(c_mc.enter_deg, GIMBAL_CONE_ENTER_DEG)
        self.assertEqual(c_mc.mount_kind, 'gimbal')

    def test_range_gate_weapon_hud_and_distance_hysteresis(self):
        self.assertAlmostEqual(parse_distance_meters('1.85 km'), 1850.0)
        self.assertAlmostEqual(parse_distance_meters('720 m'), 720.0)

        oor_hud = SimpleNamespace(hardpoints=(SimpleNamespace(status_code=6, tracking=False),))
        in_r, reason, _ = evaluate_combat_range(oor_hud, target_distance_text='4.20 km')
        self.assertFalse(in_r)
        self.assertEqual(reason, 'weapon_hud_out_of_range')

        ok_hud = SimpleNamespace(hardpoints=(SimpleNamespace(status_code=19, tracking=True),))
        in_r2, reason2, _ = evaluate_combat_range(ok_hud, target_distance_text='2.10 km')
        self.assertTrue(in_r2)
        self.assertEqual(reason2, 'weapon_hud_in_range')

        # Distance fallback hysteresis: 3.4 km stays in range only if previously in range
        self.assertFalse(evaluate_combat_range(None, target_distance_text='3.4 km', was_in_range=False)[0])
        self.assertTrue(evaluate_combat_range(None, target_distance_text='3.4 km', was_in_range=True)[0])

    def test_no_steady_tone_where_slow_shots_cannot_land(self):
        def look(distance, *names, was=False, code=3):
            snap = SimpleNamespace(hardpoints=tuple(
                SimpleNamespace(name=n, status_code=code, tracking=False) for n in names))
            return evaluate_combat_range(snap, target_distance_text=distance, was_in_range=was)[0]

        # Heard in Combat Training: a steady tone at 2.40 km, and about 90 rounds without a hit.
        self.assertFalse(look('2.40km', 'Multi-Cannon'))
        self.assertTrue(look('0.95km', 'Multi-Cannon'))
        self.assertTrue(look('850m', 'Multi-Cannon'))
        self.assertTrue(look('1.27km', 'Multi-Cannon'))  # took 2% off the hull there
        self.assertTrue(look('1.60km', 'Multi-Cannon', was=True))
        self.assertFalse(look('1.60km', 'Multi-Cannon'))
        self.assertFalse(look('1.80km', 'Multi-Cannon', was=True))
        self.assertFalse(look(None, 'Multi-Cannon'))
        # A laser arrives at once, so with one in the fire group the game's own range stands.
        self.assertTrue(look('2.40km', 'Pulse Laser'))
        self.assertTrue(look('2.40km', 'Multi-Cannon', 'Pulse Laser'))
        self.assertFalse(look('0.90km', 'Multi-Cannon', code=6))

    def test_distance_is_called_out_while_closing_in(self):
        for lang, two, one, half in (
            ('en', '2 kilometers', '1 kilometer', '500 meters'), ('ko', '2킬로미터', '1킬로미터', '500미터'),
        ):
            with self.subTest(lang=lang), use_language(lang):
                mon = CombatTacticalMonitor()
                clock = iter(range(1, 100))

                def at(distance, **kw):
                    res = mon.update(now=float(next(clock)), combat_active=True, target_locked=True,
                                     target_name='Solar Fluke', target_distance_text=distance,
                                     **{'target_in_front': True, 'hardpoints': True, **kw})
                    return [text for text, _p, key in res.alerts if key == 'combat:closing']

                self.assertEqual(at('3.10km'), [])
                self.assertEqual(at('1.98km'), [two])
                self.assertEqual(at('2.10km') + at('1.95km'), [])  # hovering at the line stays quiet
                self.assertEqual(at('990m'), [one])
                self.assertEqual(at('480m'), [half])
                # He flies past, then comes round again.
                self.assertEqual(at('1.30km', target_in_front=False), [])
                self.assertEqual(at('950m', target_in_front=False), [])
                self.assertEqual(at('1.40km') + at('450m'), [half])
                self.assertEqual(at('3.00km') + at('1.90km', hardpoints=False), [])

    def test_says_when_you_are_on_its_tail_or_it_comes_at_you(self):
        for lang, tail, head in (('en', 'On its tail', 'Coming at you'), ('ko', '적 꼬리 잡음', '적 정면 접근')):
            with self.subTest(lang=lang), use_language(lang):
                mon = CombatTacticalMonitor()
                clock = [0.0]

                def fly(aspect, seconds=1.0, **kw):
                    said = []
                    for _ in range(round(seconds / 0.1)):
                        clock[0] += 0.1
                        res = mon.update(now=clock[0], combat_active=True, target_locked=True, target_name='New Era',
                                         target_aspect_deg=aspect, **{'target_distance_text': '700m', 'hardpoints': True,
                                                                      'target_in_front': True, 'target_off_axis_deg': 10.0, **kw})
                        said += [t for t, _p, key in res.alerts if key in ('combat:on_tail', 'combat:head_on')]
                    return said

                self.assertEqual(fly(170.0), [head])
                self.assertEqual(fly(125.0) + fly(150.0), [])  # still the same pass
                self.assertEqual(fly(160.0, target_in_front=False, target_off_axis_deg=120.0), [])
                self.assertEqual(fly(20.0), [tail])
                self.assertEqual(fly(55.0) + fly(90.0), [])
                self.assertEqual(fly(20.0, seconds=0.2) + fly(90.0), [])  # too short to mean anything
                self.assertEqual(fly(170.0), [head])
                self.assertEqual(fly(90.0) + fly(10.0, target_distance_text='2.60km'), [])
                self.assertEqual(fly(90.0) + fly(10.0, hardpoints=False) + fly(None), [])

    def test_a_turret_beside_a_fixed_gun_does_not_widen_the_cone(self):
        names = SimpleNamespace(hardpoints=(SimpleNamespace(name='Pulse Laser', status_code=3, tracking=False),
                                            SimpleNamespace(name='Multi-Cannon', status_code=3, tracking=False)))
        for mount, kind in (('fixed', 'fixed'), ('gimbal', 'gimbal'), ('turret', 'turret')):
            mods = {'Modules': [{'Slot': 'SmallHardpoint1', 'Item': 'hpt_pulselaser_turret_small'},
                                {'Slot': 'MediumHardpoint1', 'Item': f'hpt_multicannon_{mount}_medium'}]}
            self.assertEqual(resolve_firing_cone_deg(names, modules_info=mods).mount_kind, kind)

    def test_shots_are_logged_with_distance_and_aim(self):
        records = []
        monitor = SimpleNamespace(record=lambda _src, kind, data: records.append((kind, data)), _last_crosshair_locked=True,
                                  _latest_radar_snap=SimpleNamespace(gimbal_tracking=True, gimbal_miss_m=3.14))
        monitor._aim_record = lambda *a: TacticalMonitorsMixin._aim_record(monitor, *a)
        for text in ('47/1740', '47/1740', '40/1740', 'RELOADING', '90/1690', '88/1690'):
            snap = SimpleNamespace(hardpoints=(SimpleNamespace(status_text=text),))
            TacticalMonitorsMixin._record_shots(monitor, snap, SimpleNamespace(off_axis_deg=4.26), '820m')
        self.assertEqual([(k, d['fired']) for k, d in records], [('combat_shots', 7), ('combat_shots', 2)])
        self.assertEqual(records[0][1], {
            'fired': 7, 'left': 1780, 'distance': '820m', 'off_axis_deg': 4.3,
            'gun_follows': True, 'gun_locked': None, 'own_hit_known': False, 'gun_miss_m': 3.1, 'hit_strength': None, 'on_target_tone': True})

    def test_select_hostile_emitters_excludes_locked_target(self):
        rad = SimpleNamespace(
            visible=True,
            blips=(
                SimpleNamespace(targeted=True, affiliation='hostile_red', hardpoints=True, x=0.0, y=0.0, z=1.0, distance_norm=0.2),
                SimpleNamespace(targeted=False, affiliation='hostile_red', hardpoints=True, x=-0.8, y=0.0, z=-0.6, distance_norm=0.3),
                SimpleNamespace(targeted=False, affiliation='ally_green', hardpoints=False, x=0.5, y=0.0, z=0.5, distance_norm=0.1),
            ),
        )
        emitters = select_hostile_emitters(rad)
        self.assertEqual(len(emitters), 1)
        self.assertLess(emitters[0].vector[0], -0.5)  # left-rear hostile


class BlueZoneSpeechTests(unittest.TestCase):
    """The speed bars and blue marks come from the game's gauge; the mod only says which side you are on."""

    def _run(self, steps, **fixed):
        mon, said = CombatTacticalMonitor(), []
        kw = {'combat_active': True, 'target_locked': True, 'target_name': 'Solar Fluke', 'hardpoints': True, **fixed}
        for now, bars, zone, *extra in steps:
            res = mon.update(now=now, speed_bars=bars, turn_zone=zone, **{**kw, **(extra[0] if extra else {})})
            said += [(now, key) for _, _, key in res.alerts if key.startswith('combat:turn_')]
        return said

    def test_says_each_side_once_after_it_settles(self):
        z = (4, 10)
        steps = [(t / 2, bars, z) for t, bars in enumerate([0] * 4 + [6] * 4 + [15] * 4 + [6] * 4)]
        self.assertEqual([k for _, k in self._run(steps)],
                         ['combat:turn_slow', 'combat:turn_blue', 'combat:turn_fast', 'combat:turn_blue'])

    def test_edges_of_the_zone_count_as_inside(self):
        for bars in (4, 10):
            self.assertEqual([k for _, k in self._run([(0, bars, (4, 10)), (1, bars, (4, 10))])], ['combat:turn_blue'])

    def test_flickering_at_the_edge_stays_silent(self):
        steps = [(t * 0.45, 10 + t % 2, (4, 10)) for t in range(20)]
        self.assertEqual(self._run(steps), [])

    def test_zone_moves_with_engine_power(self):
        steps = [(0, 14, (4, 10)), (1, 14, (4, 10)), (2, 14, (5, 15)), (3, 14, (5, 15))]
        self.assertEqual([k for _, k in self._run(steps)], ['combat:turn_fast', 'combat:turn_blue'])

    def test_silent_without_target_or_gauge(self):
        steps = [(t, 0, (4, 10)) for t in range(4)]
        self.assertEqual(self._run(steps, target_locked=False), [])
        self.assertEqual(self._run(steps, verbosity='quiet'), [])
        self.assertEqual(self._run([(t, None, (4, 10)) for t in range(4)]), [])
        self.assertEqual(self._run([(t, 5, None) for t in range(4)]), [])
        self.assertEqual(self._run([(t, -3, (4, 10)) for t in range(4)]), [])

    def test_works_with_hardpoints_in_on_a_ship_that_is_not_hostile(self):
        steps = [(t, 0, (4, 10)) for t in range(4)]
        self.assertEqual(self._run(steps, hardpoints=False, combat_active=False), [(1, 'combat:turn_slow')])

    def test_a_new_target_hears_the_speed_again(self):
        z, off = (4, 10), {'target_locked': False}
        steps = [(0, 6, z), (1, 6, z), (2, 6, z, off), (3, 6, z, off), (4, 6, z), (5, 6, z)]
        self.assertEqual(self._run(steps), [(1, 'combat:turn_blue'), (5, 'combat:turn_blue')])

    def test_exact_limits_win_over_the_marks(self):
        # 120 m/s at even power lights 11 bars, one past the last mark, but it is inside the gauge's exact limits.
        exact = {'speed_mps': 120.0, 'turn_zone_mps': (42.2, 126.5)}
        steps = [(t, 11, (4, 10), exact) for t in range(3)]
        self.assertEqual(self._run(steps), [(1, 'combat:turn_blue')])
        for speed, word in ((40.0, 'slow'), (130.0, 'fast')):
            steps = [(t, 6, (4, 10), {**exact, 'speed_mps': speed}) for t in range(3)]
            self.assertEqual(self._run(steps), [(1, f'combat:turn_{word}')])
        for part in ({'speed_mps': None}, {'turn_zone_mps': None}):
            self.assertEqual(self._run([(t, 11, (4, 10), {**exact, **part}) for t in range(3)]), [(1, 'combat:turn_fast')])
        self.assertEqual(self._run([(t, -3, (4, 10), exact) for t in range(3)]), [])

    def test_a_missed_reading_does_not_repeat_the_same_words(self):
        steps = [(0, 6, (4, 10)), (1, 6, (4, 10)), (2, None, None), (3, 6, (4, 10)), (4.5, 6, (4, 10))]
        self.assertEqual(self._run(steps), [(1, 'combat:turn_blue')])


class SpeedMatchSpeechTests(unittest.TestCase):
    def _run(self, steps, **fixed):
        """Steps are time, target, our speed and the target's speed."""
        mon, said = CombatTacticalMonitor(), []
        for now, target, own, his in steps:
            res = mon.update(now=now, **{
                'combat_active': False, 'target_locked': bool(target), 'target_name': 'Solar Fluke',
                'target_handle': target, 'own_speed_mps': own, 'target_speed_mps': his, **fixed})
            said += [(now, text) for text, _, key in res.alerts if key == 'combat:speed_match']
        return said

    def test_said_for_a_new_target_and_after_a_lasting_change_by_the_target(self):
        steps = [(n, 7, 100, his) for n, his in enumerate([160] * 4 + [105] * 4 + [85] * 4 + [40] * 4)]
        self.assertEqual(self._run(steps), [
            (2, '60 slower than target'), (6, 'Matched speed with target'), (14, '60 faster than target')])

    def test_each_change_of_our_own_speed_gets_an_answer(self):
        # 2026-12-25: from 84 down to 50 and up to 87 against 120. Only "Slower than target" was said, once.
        own = [84] * 4 + [70, 55, 50, 50, 50] + [60, 75, 87, 87, 87]
        self.assertEqual(self._run([(n, 7, v, 120) for n, v in enumerate(own)]), [
            (2, '36 slower than target'), (7, '70 slower than target'), (12, '33 slower than target')])

    def test_the_target_alone_gives_no_new_number(self):
        self.assertEqual(self._run([(n, 7, 60, 100 + 40 * (n % 3)) for n in range(20)]), [(2, '120 slower than target')])

    def test_another_target_is_said_after_a_moment(self):
        self.assertEqual(self._run([(0, 7, 60, 100), (2, 7, 60, 100), (3, 8, 60, 30), (4, 8, 60, 30), (5, 8, 60, 30)]),
                         [(2, '40 slower than target'), (5, '30 faster than target')])

    def test_switching_fast_through_ships_says_no_speeds(self):
        # 2026-12-29: the speed came before the name, and the next key press silenced both.
        self.assertEqual(self._run([(n * 0.5, 7 + n // 3, 60, 100 + 10 * n) for n in range(24)]), [])

    def test_the_same_target_picked_again_is_said_again(self):
        self.assertEqual(self._run([(0, 7, 60, 100), (2, 7, 60, 100), (3, 0, 60, None), (4, 0, 60, None), (5, 7, 60, 100), (7, 7, 60, 100)]),
                         [(2, '40 slower than target'), (7, '40 slower than target')])

    def test_short_changes_and_gaps_in_the_reading_stay_silent(self):
        self.assertEqual(len(self._run([(n, 7, 60 if n % 2 else 140, 100) for n in range(12)])), 1)
        self.assertEqual(len(self._run([(0, 7, 60, 100), (2, 7, 60, 100), (4, 7, 140, 100), (4.5, 7, None, None), (6, 7, 140, 100)])), 1)

    def test_it_waits_for_the_name_of_the_target(self):
        mon, said = CombatTacticalMonitor(), []
        for now, name in ((0.0, None), (0.4, None), (0.6, 'Sidewinder'), (2.6, 'Sidewinder')):
            res = mon.update(now=now, combat_active=False, target_locked=True, target_name=name,
                             target_handle=7, own_speed_mps=60.0, target_speed_mps=100.0)
            said += [text for text, _, _ in sorted(res.alerts, key=lambda a: a[1], reverse=True)]  # as deliver() does
        self.assertEqual(said, ['Target locked: Sidewinder', '40 slower than target'])

    def test_silent_without_a_ship_or_in_quiet_mode(self):
        self.assertEqual(self._run([(n, 0, 60, 100) for n in range(4)], target_locked=True), [])
        self.assertEqual(self._run([(n, 7, 60, 100) for n in range(4)], verbosity='quiet'), [])


class TurretCallTests(unittest.TestCase):
    LASERS, CANNONS = (1, 2, 3), (4, 5)

    def _run(self, *steps, **fixed):
        """Each step is None or which guns are switched on, and the answer is what was said at each."""
        mon, said = CombatTacticalMonitor(), []
        for i, on in enumerate(steps):
            guns = None if on is None else tuple(
                SimpleNamespace(entity=e, on=e in on, name=name) for name, es in (('Pulse Laser', self.LASERS), ('Multi-Cannon', self.CANNONS)) for e in es)
            res = mon.update(now=float(i), combat_active=True, turrets=guns, **fixed)
            said.append([text for text, _, key in res.alerts if key == 'combat:turrets'])
        return said

    def test_each_kind_of_turret_is_named(self):
        # 2026-12-31: the owner fought with the turrets off, because nothing said so.
        self.assertEqual(self._run((), self.LASERS, self.LASERS + self.CANNONS, self.CANNONS, ()), [
            [], ['Pulse Laser turrets activated'], ['Multi-Cannon turrets activated'],
            ['Pulse Laser turrets deactivated'], ['Multi-Cannon turrets deactivated']])
        self.assertEqual(self._run(self.LASERS + self.CANNONS), [['Pulse Laser and Multi-Cannon turrets activated']])

    def test_it_says_how_many_when_only_some_came_on(self):
        # 2027-01-01: a press before all guns were out switched on one of three lasers, and the mod said they were activated.
        self.assertEqual(self._run((), (1,), (1,), self.LASERS), [
            [], [], ['1 of 3 Pulse Laser turrets activated'], ['Pulse Laser turrets activated']])
        self.assertEqual(self._run((1, 4, 5), (1, 4, 5))[1], ['Multi-Cannon and 1 of 3 Pulse Laser turrets activated'])
        self.assertEqual(self._run(self.LASERS, (2, 3), (2, 3))[2], ['1 of 3 Pulse Laser turrets deactivated'])

    def test_guns_that_follow_at_once_are_not_counted(self):
        mon, said = CombatTacticalMonitor(), []
        for now, on in ((0.0, ()), (1.0, (1,)), (1.2, self.LASERS), (1.4, self.LASERS)):
            guns = tuple(SimpleNamespace(entity=e, on=e in on, name='Pulse Laser') for e in self.LASERS)
            said += [text for text, _, _ in mon.update(now=now, combat_active=True, turrets=guns).alerts]
        self.assertEqual(said, ['Pulse Laser turrets activated'])

    def test_a_gap_in_the_readings_is_no_change(self):
        self.assertEqual(self._run(self.LASERS, None, self.LASERS, None, ()), [
            ['Pulse Laser turrets activated'], [], [], [], ['Pulse Laser turrets deactivated']])

    def test_it_is_said_in_quiet_mode_too(self):
        self.assertEqual(self._run(self.LASERS, verbosity='quiet'), [['Pulse Laser turrets activated']])

    def test_turrets_that_were_put_away_say_nothing_and_start_switched_off(self):
        mon, gun = CombatTacticalMonitor(), SimpleNamespace(entity=1, on=True, name=None)
        said = [[a[0] for a in mon.update(now=float(i), combat_active=True, turrets=guns).alerts] for i, guns in enumerate(((gun,), (), (gun,)))]
        self.assertEqual(said, [['Turrets activated'], [], ['Turrets activated']])


class OwnHitTickTests(unittest.TestCase):
    def _run(self, steps):
        """Steps are time, target, our last hit on it, its shields and its hull. The answer is when a tick came."""
        mon, ticks = CombatTacticalMonitor(), []
        for now, target, own_hit, shield, hull in steps:
            res = mon.update(now=now, combat_active=True, target_locked=True, target_name='Speendle', journal_target_active=True,
                             target_handle=target, own_hit=own_hit, target_shield_pct=shield, target_hull_pct=hull)
            ticks += [now] * res.sfx_events.count('hit_confirm')
        return ticks

    def test_only_our_own_hits_tick(self):
        # 2026-12-29: the ticks went on at 3 to 5.6 km, where only the police hit the ship.
        self.assertEqual(self._run([(0, 7, 0, 90, 100), (1, 7, 0, 80, 100), (2, 7, 500, 70, 100), (3, 7, 500, 60, 100), (4, 7, 900, 60, 100)]), [2, 4])

    def test_a_hit_too_small_for_the_gauge_ticks_too(self):
        self.assertEqual(self._run([(0, 7, 500, 90, 100), (1, 7, 600, 90, 100)]), [1])

    def test_an_old_hit_on_a_new_target_does_not_tick(self):
        self.assertEqual(self._run([(0, 7, 500, 90, 100), (1, 8, 700, 90, 100), (2, 7, 500, 90, 100), (3, 7, 710, 90, 100)]), [3])

    def test_a_gap_in_the_reading_makes_no_tick(self):
        self.assertEqual(self._run([(0, 7, 500, 90, 100), (1, 7, None, 90, 100), (2, 7, 500, 80, 100), (3, 7, 600, 80, 100)]), [3])

    def test_without_the_reading_every_loss_ticks_as_before(self):
        self.assertEqual(self._run([(0, 7, None, 90, 100), (1, 7, None, 80, 100)]), [1])


class CombatTacticalAndDynamicKeyTests(unittest.TestCase):
    def test_rear_crossing_vitals_hit_sfx_and_shield_break_with_v2_keys(self):
        mon = CombatTacticalMonitor()
        binds = _make_v2_bindings()

        # Frame 1: acquire lock in front with full shields (HUD-only -> speaks target locked + lock_acquired SFX)
        r1 = mon.update(
            now=10.0, combat_active=True, target_locked=True, target_name='Pirate Eagle',
            journal_target_active=False,
            target_in_front=True, target_off_axis_deg=20.0,
            target_shield_pct=100.0, target_hull_pct='100%', bindings=binds,
        )
        self.assertIn('lock_acquired', r1.sfx_events)
        self.assertTrue(any(k == 'combat:target_locked' for _, _, k in r1.alerts))

        # Frame 2: cross into rear hemisphere -> concise 1-shot rear cue
        r2 = mon.update(
            now=11.0, combat_active=True, target_locked=True, target_name='Pirate Eagle',
            journal_target_active=False,
            target_in_front=False, target_off_axis_deg=115.0,
            target_shield_pct=100.0, target_hull_pct='100%', bindings=binds,
        )
        self.assertTrue(any(k == 'combat:target_behind' for _, _, k in r2.alerts))

        # Frame 3: damage shields to 45% -> hit_confirm SFX + 50% milestone
        r3 = mon.update(
            now=12.0, combat_active=True, target_locked=True, target_name='Pirate Eagle',
            journal_target_active=False,
            target_in_front=True, target_off_axis_deg=15.0,
            target_shield_pct=45.0, target_hull_pct='100%', bindings=binds,
        )
        self.assertIn('hit_confirm', r3.sfx_events)
        self.assertTrue(any(k == 'combat:target_shield_50' for _, _, k in r3.alerts))

        # Frame 4: shields collapse to 0% -> target_shield_down SFX + Enhancement 4 weapon/subsystem cue
        r4 = mon.update(
            now=13.0, combat_active=True, target_locked=True, target_name='Pirate Eagle',
            journal_target_active=False,
            target_in_front=True, target_off_axis_deg=4.0,
            target_shield_pct=0.0, target_hull_pct='95%', bindings=binds,
        )
        self.assertIn('target_shield_down', r4.sfx_events)
        sh_msgs = [txt for txt, _, k in r4.alerts if k == 'combat:target_shield_down']
        self.assertEqual(len(sh_msgs), 1)
        self.assertIn('B', sh_msgs[0])
        self.assertIn('Y', sh_msgs[0])

        # Frame 5: hull drops to 0% -> target_destroyed SFX; subsequent unlock suppresses redundant lock_lost
        r5 = mon.update(
            now=15.0, combat_active=True, target_locked=True, target_name='Pirate Eagle',
            journal_target_active=False,
            target_in_front=True, target_off_axis_deg=3.0,
            target_shield_pct=0.0, target_hull_pct='0%', bindings=binds,
        )
        self.assertIn('target_destroyed', r5.sfx_events)
        mon.update(now=15.2, combat_active=True, target_locked=False, journal_target_active=False, bindings=binds)
        r5_post = mon.update(now=16.0, combat_active=True, target_locked=False, journal_target_active=False, bindings=binds)
        self.assertNotIn('lock_lost', r5_post.sfx_events)
        self.assertFalse(any(k == 'combat:target_lost' for _, _, k in r5_post.alerts))

        # Frame 6: non-destroyed target unlock debounce — 0.2s glitch stays silent, >= 0.6s fires lock_lost
        mon.update(
            now=20.0, combat_active=True, target_locked=True, target_name='Pirate Viper',
            journal_target_active=True, target_in_front=True, target_off_axis_deg=15.0, bindings=binds,
        )
        r6_glitch = mon.update(now=21.0, combat_active=True, target_locked=False, journal_target_active=True, bindings=binds)
        self.assertNotIn('lock_lost', r6_glitch.sfx_events)
        r6_gone = mon.update(now=21.7, combat_active=True, target_locked=False, journal_target_active=True, bindings=binds)
        self.assertIn('lock_lost', r6_gone.sfx_events)

    def test_target_hull_is_spoken_every_ten_percent_with_the_current_value(self):
        for lang, word in (('ko', '표적 선체'), ('en', 'Target hull')):
            with self.subTest(lang=lang), use_language(lang):
                mon = CombatTacticalMonitor()

                def hull(now, pct, **kw):
                    res = mon.update(now=now, combat_active=True, target_locked=True, target_name='Solar Fluke',
                                     target_hull_pct=pct, **{'journal_target_active': False, **kw})
                    return [text for text, _p, key in res.alerts if key.startswith('combat:target_hull')]

                self.assertEqual(hull(1.0, '100%'), [])
                self.assertEqual(hull(2.0, '93%'), [])
                self.assertEqual(hull(3.0, '79%'), [f'{word} 79%'])
                # Four more steps in half a second: one message, with the value at that moment.
                self.assertEqual(hull(3.2, '68%') + hull(3.4, '51%') + hull(3.5, '38%'), [])
                self.assertEqual(hull(4.6, '36%'), [f'{word} 36%'])
                self.assertEqual(hull(9.0, '36%'), [])
                # The journal speaks the hull itself in the live game.
                self.assertEqual(hull(12.0, '12%', journal_target_active=True), [])

    def test_qa_regressions_20hz_parse_pct_scan_reset_live_dedup_faults_audio_fallback_and_weapons(self):
        # 1. BLOCK #1: UIProvider.set_radar_monitoring honors 0.05s (20 Hz) combat cadence
        from elite_access.ui import UIProvider
        prov = UIProvider(ROOT, host_check=lambda _ctx, _h: None)
        prov.set_radar_monitoring(True, interval_s=0.05)
        self.assertAlmostEqual(prov._radar_monitor_interval_s, 0.05)
        prov.set_radar_monitoring(True, interval_s=0.01)
        self.assertAlmostEqual(prov._radar_monitor_interval_s, 0.05)

        # 2. BLOCK #2: _parse_pct never multiplies 0..1 numeric percentages by 100
        from elite_access.combat_tactical_monitor import _parse_pct
        self.assertEqual(_parse_pct(1), 1.0)
        self.assertEqual(_parse_pct(1.0), 1.0)
        self.assertEqual(_parse_pct(0.5), 0.5)
        self.assertEqual(_parse_pct(0), 0.0)

        mon = CombatTacticalMonitor()
        binds = _make_v2_bindings()
        mon.update(
            now=1.0, combat_active=True, target_locked=True, target_name='Pirate Cobra',
            journal_target_active=False, target_shield_pct=10, target_hull_pct=20,
            own_shields_up=False, own_shield_pct=0, own_hull_pct=80, bindings=binds,
        )
        # Drop target shield to 1, hull to 1, and own hull to 1 (numeric int!)
        r_one = mon.update(
            now=2.0, combat_active=True, target_locked=True, target_name='Pirate Cobra',
            journal_target_active=False, target_shield_pct=1, target_hull_pct=1,
            own_shields_up=False, own_shield_pct=0, own_hull_pct=1, bindings=binds,
        )
        self.assertIn('hit_confirm', r_one.sfx_events)
        self.assertTrue(any(k == 'combat:target_hull_10' for _, _, k in r_one.alerts))
        self.assertTrue(any(k == 'combat:withdraw_threshold' for _, _, k in r_one.alerts))

        # 3. BLOCK #3: Sticky _saw_scanning_text clears after scan resolution so direct target switches reset vitals
        for j_active in (False, True):
            m_sw = CombatTacticalMonitor()
            m_sw.update(now=1.0, combat_active=True, target_locked=True, target_name='Sidewinder', journal_target_active=j_active, target_hull_pct=100)
            m_sw.update(now=1.5, combat_active=True, target_locked=True, target_name='Scanning...', journal_target_active=j_active, target_hull_pct=100)
            m_sw.update(now=2.0, combat_active=True, target_locked=True, target_name='Pirate One', journal_target_active=j_active, target_hull_pct=50)
            r_k1 = m_sw.update(now=3.0, combat_active=True, target_locked=True, target_name='Pirate One', journal_target_active=j_active, target_hull_pct=0)
            self.assertIn('target_destroyed', r_k1.sfx_events)
            # Direct switch to second ship (without losing lock for >= 0.6s) MUST reset vitals
            # and announce lock_acquired (+ target_locked voice in HUD-only mode without duplicating Live Galaxy).
            r_sw = m_sw.update(now=3.2, combat_active=True, target_locked=True, target_name='Pirate Two', journal_target_active=j_active, target_hull_pct=100)
            self.assertIn('lock_acquired', r_sw.sfx_events)
            if j_active:
                self.assertFalse(any(k == 'combat:target_locked' for _, _, k in r_sw.alerts))
            else:
                self.assertTrue(any(k == 'combat:target_locked' and 'Pirate Two' in txt for txt, _, k in r_sw.alerts))
            r_k2 = m_sw.update(now=4.0, combat_active=True, target_locked=True, target_name='Pirate Two', journal_target_active=j_active, target_hull_pct=0)
            self.assertIn('target_destroyed', r_k2.sfx_events, msg=f'j_active={j_active} skipped second target kill')

        # 4. MUST #4: SpatialCompassBeacon never yields into silence when combat_audio is disabled/missing
        class _DummyBeacon:
            def __init__(self):
                self.states = []
                self.snaps = []

            def set_combat_state(self, *, pursuit=False, yield_to_crosshair=False, aim_cone_deg=None):
                self.states.append((pursuit, yield_to_crosshair))

            def update_compass(self, snap):
                self.snaps.append(snap)

        class _DummyRt(RadarCompassMixin):
            def __init__(self, combat_audio_obj):
                self.spatial_beacon = _DummyBeacon()
                self.combat_audio = combat_audio_obj
                self.compass_align = None
                self._cached_flight_flags = {'hardpoints': True, 'combat_in_range': True}
                self._latest_radar_snap = SimpleNamespace(
                    visible=True,
                    blips=(SimpleNamespace(targeted=True, affiliation='hostile_red', hardpoints=True, x=0.1, y=0.0, z=0.9, distance_norm=0.2),),
                )
                self._latest_radar_snap_mono = 1e12

        failed_audio = SimpleNamespace(enabled=False, update_crosshair=lambda _s: None, update_hostiles=lambda _h: None)
        rt_fb = _DummyRt(failed_audio)
        cmp_front = SimpleNamespace(active=True, source='radar_target', in_front=True, azimuth_deg=5.0, elevation_deg=0.0, off_axis_deg=5.0)
        rt_fb._push_effective_compass_to_assists(cmp_front)
        self.assertEqual(rt_fb.spatial_beacon.states[-1], (True, False))

        # 5. MUST #5: Live Galaxy (journal_target_active=True) keeps Layer 4 SFX while suppressing dup shield/hull speech
        m_live = CombatTacticalMonitor()
        m_live.update(now=1.0, combat_active=True, target_locked=True, target_name='Pirate Asp', journal_target_active=True, target_shield_pct=100, target_hull_pct=100)
        r_sh50 = m_live.update(now=2.0, combat_active=True, target_locked=True, target_name='Pirate Asp', journal_target_active=True, target_shield_pct=45, target_hull_pct=100)
        self.assertIn('hit_confirm', r_sh50.sfx_events)
        self.assertFalse(any(k == 'combat:target_shield_50' for _, _, k in r_sh50.alerts))
        r_sh0 = m_live.update(now=3.0, combat_active=True, target_locked=True, target_name='Pirate Asp', journal_target_active=True, target_shield_pct=0, target_hull_pct=40)
        self.assertIn('target_shield_down', r_sh0.sfx_events)
        self.assertFalse(any(k in ('combat:target_shield_down', 'combat:target_hull_50') for _, _, k in r_sh0.alerts))

        # 6. MUST #6: Non-critical fault preceding critical fault still triggers withdrawal alert
        m_flt = CombatTacticalMonitor()
        r_flt = m_flt.update(
            now=10.0, combat_active=True, target_locked=True,
            critical_module_damaged=('Cargo Hatch', 'Thrusters'), bindings=binds,
        )
        self.assertTrue(any(k == 'combat:withdraw_threshold' and 'Thrusters' in txt for txt, _, k in r_flt.alerts))

        # 7. MUST #7: Mining tools, Seeker vs Dumbfire missiles, and Shock Cannon mount resolution
        mods = {
            'Modules': [
                {'Slot': 'MediumHardpoint1', 'Item': 'hpt_basicmissilerack_fixed_medium'},
                {'Slot': 'MediumHardpoint2', 'Item': 'hpt_dumbfiremissilerack_fixed_medium'},
                {'Slot': 'MediumHardpoint3', 'Item': 'hpt_shockcannon_gimbal_medium'},
                {'Slot': 'SmallHardpoint1', 'Item': 'hpt_mining_abrblstr_fixed_small'},
                {'Slot': 'MediumHardpoint4', 'Item': 'hpt_mining_seismchrgwarhd_fixed_medium'},
                {'Slot': 'MediumHardpoint5', 'Item': 'hpt_mining_subsurfdispmisle_fixed_medium'},
            ],
        }
        c_seeker = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name='Seeker Missile Rack', status_code=3, tracking=False),)), modules_info=mods)
        self.assertEqual(c_seeker.enter_deg, GIMBAL_CONE_ENTER_DEG)
        c_dumb = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name='Dumbfire Missile Rack', status_code=3, tracking=False),)), modules_info=mods)
        self.assertEqual(c_dumb.enter_deg, FIXED_CONE_ENTER_DEG)
        c_shock = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name='Shock Cannon', status_code=3, tracking=False),)), modules_info=mods)
        self.assertEqual(c_shock.enter_deg, GIMBAL_CONE_ENTER_DEG)
        for m_name in ('Abrasion Blaster', 'Seismic Charge Launcher', 'Sub-surface Displacement Missile'):
            c_m = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name=m_name, status_code=3, tracking=False),)), modules_info=mods)
            self.assertEqual(c_m.enter_deg, FIXED_CONE_ENTER_DEG, msg=f'{m_name} should resolve to fixed')

    def test_training_hud_target_lock_scan_complete_and_clear_cues(self):
        mon = CombatTacticalMonitor()
        # Even before hardpoints deploy (combat_active=False), HUD-only lock speaks concisely
        r_lock = mon.update(
            now=1.0, combat_active=False, target_locked=True, target_name='Sidewinder',
            journal_target_active=False,
        )
        self.assertTrue(any(k == 'combat:target_locked' and 'Sidewinder' in txt for txt, _, k in r_lock.alerts))

        # Transient 'Scanning...' does not spam
        r_scan = mon.update(
            now=2.0, combat_active=False, target_locked=True, target_name='Scanning...',
            journal_target_active=False,
        )
        self.assertEqual(r_scan.alerts, [])

        # Scan finishes -> pilot name + legal plate spoken once
        r_done = mon.update(
            now=3.0, combat_active=False, target_locked=True, target_name='Solar Fluke',
            target_legal_text='WANTED', journal_target_active=False,
        )
        scan_msgs = [txt for txt, _, k in r_done.alerts if k == 'combat:target_scan_complete']
        self.assertEqual(len(scan_msgs), 1)
        self.assertIn('Solar Fluke', scan_msgs[0])
        self.assertIn('WANTED', scan_msgs[0])

        # Sustained unlock (>= 0.6s) announces target cleared once
        mon.update(now=4.0, combat_active=False, target_locked=False, journal_target_active=False)
        r_clr = mon.update(now=4.7, combat_active=False, target_locked=False, journal_target_active=False)
        self.assertTrue(any(k == 'combat:target_lost' for _, _, k in r_clr.alerts))

    def test_deferred_lock_name_wait_and_out_of_range_dedup(self):
        mon = CombatTacticalMonitor()
        # Lock arrives before HUD target_name finishes populating -> waits up to 0.5s
        r0 = mon.update(now=10.0, combat_active=False, target_locked=True, target_name=None, journal_target_active=False)
        self.assertEqual(r0.alerts, [])
        # HUD populates target_name at +0.2s -> speaks full target name cleanly once
        r1 = mon.update(now=10.2, combat_active=False, target_locked=True, target_name='Sidewinder', journal_target_active=False)
        self.assertTrue(any(k == 'combat:target_locked' and 'Sidewinder' in txt for txt, _, k in r1.alerts))

        # Second lock where HUD name stays empty beyond 0.9s -> falls back to bare lock cue
        mon.reset()
        r_e0 = mon.update(now=20.0, combat_active=False, target_locked=True, target_name=None, journal_target_active=False)
        self.assertEqual(r_e0.alerts, [])
        r_e1 = mon.update(now=21.0, combat_active=False, target_locked=True, target_name=None, journal_target_active=False)
        self.assertTrue(any(k == 'combat:target_locked' for _, _, k in r_e1.alerts))

        # When weapon_out_of_range=True (combat_survival_monitor already alerts), suppress duplicate combat:range_out
        mon.reset()
        mon.update(
            now=30.0, combat_active=True, target_locked=True, target_name='Solar Fluke',
            journal_target_active=True, target_distance_text='2.0 km', weapon_out_of_range=False,
        )
        r_dup = mon.update(
            now=45.0, combat_active=True, target_locked=True, target_name='Solar Fluke',
            journal_target_active=True, target_distance_text='4.2 km', weapon_out_of_range=True,
        )
        self.assertFalse(any(k == 'combat:range_out' for _, _, k in r_dup.alerts))

        # Without weapon_out_of_range warning, range exit (> 3.5 km) still alerts cleanly
        mon.reset()
        mon.update(
            now=30.0, combat_active=True, target_locked=True, target_name='Solar Fluke',
            journal_target_active=True, target_distance_text='2.0 km', weapon_out_of_range=False,
        )
        r_ok = mon.update(
            now=45.0, combat_active=True, target_locked=True, target_name='Solar Fluke',
            journal_target_active=True, target_distance_text='4.2 km', weapon_out_of_range=False,
        )
        self.assertTrue(any(k == 'combat:range_out' for _, _, k in r_ok.alerts))

    def test_pause_menu_hidden_radar_skips_phantom_target_loss(self):
        class _FakeEngine:
            def read_state(self, sid):
                return SimpleNamespace(status='current', value=(0 if sid == 'navigation.gui_focus' else False), evidence=())

        class _DummyTactical(TacticalMonitorsMixin):
            def __init__(self):
                self.engine = _FakeEngine()
                self.combat_tactical_monitor = CombatTacticalMonitor()
                self.dashboard_gate = None
                self._latest_radar_snap = None
                self.delivered = []

            def deliver(self, msgs):
                self.delivered.extend(msgs)

        rt = _DummyTactical()
        # Simulate an active locked target right before Pause menu opens
        rt.combat_tactical_monitor.update(
            now=1.0, combat_active=True, target_locked=True, target_name='Solar Fluke', journal_target_active=False,
        )
        # Pause menu hides RadarRenderSystem or stops radar polling (stale ts) / activates UI focus
        rt._latest_radar_snap = SimpleNamespace(visible=False)
        rt._latest_radar_snap_mono = 1.0
        rt._poll_combat_tactical_monitor()
        self.assertTrue(rt.combat_tactical_monitor._was_target_locked)
        self.assertEqual(rt.delivered, [])

        # Stale radar (> 2.5s old while Esc Pause menu stays open with old visible=True) also skips cleanly
        rt._latest_radar_snap = SimpleNamespace(visible=True, blips=())
        rt._latest_radar_snap_mono = 0.1
        rt._poll_combat_tactical_monitor()
        self.assertTrue(rt.combat_tactical_monitor._was_target_locked)
        self.assertEqual(rt.delivered, [])

    def test_run4_polish_collision_reloading_initial_rear_and_uninstalled_modules(self):
        # 1. detect_defense_modules: installed vs uninstalled vs unknown (Training)
        self.assertEqual(detect_defense_modules(None), (None, None))
        self.assertEqual(
            detect_defense_modules({'Modules': [{'Item': 'int_shieldcellbank_size4_class3'}, {'Item': 'hpt_heatsinklauncher_turret_tiny'}]}),
            (True, True),
        )
        self.assertEqual(
            detect_defense_modules({'Modules': [{'Item': 'hpt_multicannon_gimbal_small'}]}),
            (False, False),
        )

        # 2. CombatSurvivalMonitor suppresses repetitive reloading chatter when suppress_reloading=True
        csm = CombatSurvivalMonitor()
        csnap_rl = SimpleNamespace(
            weapons=(SimpleNamespace(name='Multi-Cannon', status_code=4, blocked_by_ui_mode=False, status_text=None),),
            analysis_mode=False, show_firegroup_warning=False,
            missile_locking=False, missile_locked=False,
        )
        self.assertEqual(csm.update(combat_snap=csnap_rl, hardpoints=True, now_mono=2.0, suppress_reloading=True), [])

        # 3. Collision alert requires <= 150m AND target_in_front=True; initial rear lock suppresses dup target_behind
        mon = CombatTacticalMonitor()
        binds = _make_v2_bindings()
        r_init_rear = mon.update(
            now=1.0, combat_active=True, target_locked=True, target_name='New Era',
            journal_target_active=False, target_in_front=False, target_off_axis_deg=154.0,
            target_distance_text='120 m', bindings=binds,
        )
        self.assertFalse(any(k == 'combat:target_behind' for _, _, k in r_init_rear.alerts))
        self.assertFalse(any(k == 'combat:range_collision' for _, _, k in r_init_rear.alerts))

        # 200 m in front does NOT trigger collision; 130 m in front DOES trigger collision
        r_200 = mon.update(
            now=5.0, combat_active=True, target_locked=True, target_name='New Era',
            journal_target_active=False, target_in_front=True, target_off_axis_deg=15.0,
            target_distance_text='200 m', bindings=binds,
        )
        self.assertFalse(any(k == 'combat:range_collision' for _, _, k in r_200.alerts))
        r_130 = mon.update(
            now=6.0, combat_active=True, target_locked=True, target_name='New Era',
            journal_target_active=False, target_in_front=True, target_off_axis_deg=10.0,
            target_distance_text='130 m', bindings=binds,
        )
        self.assertTrue(any(k == 'combat:range_collision' for _, _, k in r_130.alerts))

        # 4. Uninstalled/unknown SCB & Heat Sink never advise nonexistent keys; high-shield grazing hit skips SYS nag
        mon.update(
            now=10.0, combat_active=True, target_locked=True,
            own_shields_up=True, own_shield_pct='90%', pips=(2.0, 2.0, 2.0),
            has_scb=None, has_heatsink=None, bindings=binds,
        )
        r_graze = mon.update(
            now=11.0, combat_active=True, target_locked=True,
            own_shields_up=True, own_shield_pct='82%', pips=(2.0, 2.0, 2.0),
            has_scb=None, has_heatsink=None, bindings=binds,
        )
        self.assertFalse(any(k == 'combat:pips_sys' for _, _, k in r_graze.alerts))

        r_nosc = mon.update(
            now=15.0, combat_active=True, target_locked=True,
            own_shields_up=True, own_shield_pct='32%', own_heat_pct='105%',
            has_scb=False, has_heatsink=False, bindings=binds,
        )
        sh_only = [txt for txt, _, k in r_nosc.alerts if k == 'combat:scb_window']
        ht_only = [txt for txt, _, k in r_nosc.alerts if k == 'combat:overheat_heatsink']
        self.assertEqual(len(sh_only), 1)
        self.assertNotIn('Shift+V', sh_only[0])
        self.assertEqual(len(ht_only), 1)
        self.assertNotIn('Shift+X', ht_only[0])

    def test_scb_window_withdrawal_overheat_and_pips_coaching(self):
        mon = CombatTacticalMonitor()
        binds = _make_v2_bindings()

        # Baseline own shield 70% with full-pip units (StateCatalog format: 0.0..4.0!)
        mon.update(
            now=1.0, combat_active=True, target_locked=True,
            own_shields_up=True, own_shield_pct='70%', own_hull_pct='100%',
            pips=(2.0, 2.0, 2.0), bindings=binds,
        )
        # Drop own shield to 30% with confirmed SCB + Heat Sink installed -> dynamic keys + SYS pips alert
        r_scb = mon.update(
            now=2.0, combat_active=True, target_locked=True,
            own_shields_up=True, own_shield_pct='30%', own_hull_pct='100%',
            pips=(2.0, 2.0, 2.0), has_scb=True, has_heatsink=True, bindings=binds,
        )
        scb_alerts = [txt for txt, _, k in r_scb.alerts if k == 'combat:scb_window']
        self.assertEqual(len(scb_alerts), 1)
        self.assertIn('Shift+V', scb_alerts[0])
        self.assertIn('Shift+X', scb_alerts[0])
        self.assertTrue(any(k == 'combat:pips_sys' for _, _, k in r_scb.alerts))

        # Full SYS (4.0) under fire must NOT nag SYS, and ENG=4.0 behind must NOT nag ENG
        r_full_sys = mon.update(
            now=80.0, combat_active=True, target_locked=True,
            target_in_front=False, target_off_axis_deg=140.0,
            own_shields_up=True, own_shield_pct='25%', own_hull_pct='100%',
            pips=(4.0, 1.0, 1.0), has_scb=True, has_heatsink=True, bindings=binds,
        )
        self.assertFalse(any(k == 'combat:pips_sys' for _, _, k in r_full_sys.alerts))
        self.assertFalse(any(k == 'combat:pips_eng' for _, _, k in r_full_sys.alerts))

        # Heat > 100% + Shields down & Hull 55% + Mass Locked -> Enhancement 2 (Heat Sink + High-Wake withdrawal)
        r_wd = mon.update(
            now=100.0, combat_active=True, target_locked=True,
            own_shields_up=False, own_shield_pct='0%', own_hull_pct='55%',
            own_heat_pct='108%', hardpoints=True, mass_locked=True,
            pips=(4.0, 0.0, 2.0), has_scb=True, has_heatsink=True, bindings=binds,
        )
        heat_alerts = [txt for txt, _, k in r_wd.alerts if k == 'combat:overheat_heatsink']
        wd_alerts = [txt for txt, _, k in r_wd.alerts if k == 'combat:withdraw_threshold']
        self.assertEqual(len(heat_alerts), 1)
        self.assertIn('Shift+X', heat_alerts[0])
        self.assertEqual(len(wd_alerts), 1)
        self.assertIn('Ctrl+U', wd_alerts[0])
        self.assertIn('Ctrl+J', wd_alerts[0])
        if is_korean():
            self.assertIn('하이웨이크', wd_alerts[0])
        else:
            self.assertIn('high-wake', wd_alerts[0])

    def test_existing_monitors_use_dynamic_v2_keys_no_hardcoded_v1_leak(self):
        binds = _make_v2_bindings()
        self.assertIn('Shift+M', format_bound_action(binds, 'PlayerHUDModeToggle') or '')

        # 2. combat_survival_monitor UI mode block -> Shift+M (NOT bare M)
        csm = CombatSurvivalMonitor()
        csnap = SimpleNamespace(
            weapons=(SimpleNamespace(name='Pulse Laser', status_code=3, blocked_by_ui_mode=True, status_text=None),),
            analysis_mode=True, show_firegroup_warning=True,
            missile_locking=False, missile_locked=False,
        )
        ca = csm.update(combat_snap=csnap, hardpoints=True, now_mono=5.0, bindings=binds)
        self.assertTrue(any('Shift+M' in txt for txt, _, _ in ca))
        summary = csm.format_combat_summary(combat_snap=csnap, hardpoints=True, analysis_mode=True, bindings=binds)
        self.assertIn('Shift+M', summary)

        # 3. docking_monitor landing gear -> Ctrl+L (matching PR #96 v2; NOT bare L which yaws right!)
        dock_txt = ManualDockingMonitor.format_status_summary(None, landing_gear=False, bindings=binds)
        self.assertIn('Ctrl+L', dock_txt)

    def test_poll_tactical_dict_modules_info_loadout_and_audio_err_reset(self):
        import time as _t
        from elite_access.combat_arbiter import FIXED_CONE_EXIT_DEG
        from elite_access.runtime.assists import AssistsMixin
        from elite_access.ui import UIProvider

        class _FakeProvider(UIProvider):
            def __init__(self, c, h): self._c, self._h = c, h
            def has_active_ui_context(self): return False
            def latest_combat_snapshot(self, max_age_s=2.5): return self._c
            def latest_hud_snapshot(self, max_age_s=2.5): return self._h
            def latest_compass_snapshot(self, max_age_s=1.5): return None

        class _FakeEngine:
            def __init__(self, m, lo): self._m, self._lo = m, lo
            def read_state(self, sid):
                v = {'navigation.gui_focus': 0, 'vehicle.shields_up': True, 'controls.pips': (2.0, 2.0, 2.0)}
                return SimpleNamespace(status='current', value=v.get(sid, False), evidence=())
            def companion_snapshot(self, k): return self._m if k == 'ModulesInfo' else None
            def loadout_modules(self): return list(self._lo)
            def make_message(self, text, prio, key, scope='status'):
                return SimpleNamespace(text=text, priority=prio, key=key, scope=scope)

        class _DummyRt(TacticalMonitorsMixin):
            def __init__(self, m, lo, h):
                self.engine, self.combat_tactical_monitor = _FakeEngine(m, lo), CombatTacticalMonitor()
                self.dashboard_gate = self.controller = self.combat_audio = None
                self.bindings = _make_v2_bindings()
                self._cached_flight_flags = {'hardpoints': True, 'in_danger': True}
                self._latest_radar_snap = SimpleNamespace(
                    visible=True, blips=(SimpleNamespace(targeted=True, affiliation='hostile_red', hardpoints=True, x=0.0, y=0.0, z=0.5, distance_norm=0.5),),
                )
                self._latest_radar_snap_mono = _t.monotonic()
                csnap = SimpleNamespace(hardpoints=(SimpleNamespace(name='Railgun', status_code=3, tracking=False),))
                self.provider, self.delivered = _FakeProvider(csnap, h), []
            def _refresh_flight_flags_cache(self): return self._cached_flight_flags
            def _radar_combat_flags(self): return (True, True, True, True)
            def _resolve_live_compass_snapshot(self, snap, **_kw): return snap
            def _fresh_heat_pct(self): return None
            def deliver(self, msgs): self.delivered.extend(msgs)
            def record(self, source, kind, payload, **_kw):
                _validate_and_freeze_payload(payload)  # the real log's check, which stops the mod when it fails
                self.recorded = [*getattr(self, 'recorded', ()), (kind, payload)]

        mods_list = [
            {'Slot': 'MediumHardpoint1', 'Item': 'hpt_railgun_fixed_medium'},
            {'Slot': 'Slot04_Size4', 'Item': 'int_shieldcellbank_size4_class3'},
            {'Slot': 'TinyHardpoint1', 'Item': 'hpt_heatsinklauncher_turret_tiny'},
        ]
        for mod_dict, loadout_list in (({'Modules': mods_list}, []), (None, mods_list)):
            rt = _DummyRt(mod_dict, loadout_list, SimpleNamespace(
                target_name='Pirate', target_distance='1.2 km', legal_plate_text=None,
                target_shield_pct=100, target_hull_text='100%', shield_text='80%', hull_text='100%', heat_text='60%',
            ))
            rt._poll_combat_tactical_monitor()
            self.assertEqual(rt._cached_flight_flags['firing_cone_enter_deg'], FIXED_CONE_ENTER_DEG)
            self.assertEqual(rt._cached_flight_flags['firing_cone_exit_deg'], FIXED_CONE_EXIT_DEG)
            rt.provider._h = SimpleNamespace(
                target_name='Pirate', target_distance='1.2 km', legal_plate_text=None,
                target_shield_pct=100, target_hull_text='100%', shield_text='30%', hull_text='100%', heat_text='106%',
                speed_text='64', speed_bars=6, turn_zone=(4, 10),
            )
            rt._poll_combat_tactical_monitor()
            gauges = [p['gauge'] for k, p in rt.recorded if k == 'combat_tactical_alert']
            self.assertEqual(gauges[-1], {'speed': '64', 'bars': 6, 'blue_zone': [4, 10], 'blue_zone_mps': []})
            scb = [m.text for m in rt.delivered if m.key.startswith('combat:scb_window')]
            heat = [m.text for m in rt.delivered if m.key.startswith('combat:overheat_heatsink')]
            self.assertTrue(scb and 'Shift+V' in scb[0] and 'Shift+X' in scb[0])
            self.assertTrue(heat and 'Shift+X' in heat[0])

        class _DummyAssist(AssistsMixin):
            def __init__(self):
                self.spatial_beacon, self.combat_audio, self.bindings = SimpleNamespace(), None, {}
                self.compass_align = SimpleNamespace(set_bindings=lambda _b: None)
                self._combat_audio_error_announced = True
        a = _DummyAssist()
        a._ensure_beacon_and_align()
        try: self.assertFalse(a._combat_audio_error_announced)
        finally:
            if a.combat_audio is not None: a.combat_audio.close()

    def test_review4_beacon_disable_latch_scan_promotion_and_exact_weapon_family(self):
        from elite_access.combat_arbiter import BeaconModeDecision
        from elite_access.runtime.dashboard_sync import DashboardSyncMixin
        from elite_access.runtime.hotkeys import HotkeysMixin

        # 1. [BLOCK] Toggling beacon OFF post-combat clears mode decision, crosshair lock, and spatial combat flags
        class _FakeBeacon:
            def __init__(self, err=None):
                self.enabled = True
                self._err = err
                self.combat_states = [(True, True)]
            def toggle(self):
                self.enabled = False
                return False
            def set_combat_state(self, *, pursuit=False, yield_to_crosshair=False, aim_cone_deg=None):
                self.combat_states.append((pursuit, yield_to_crosshair))
            def status(self):
                return {'enabled': self.enabled, 'backend_error': self._err}

        class _FakeCombatAudio:
            def __init__(self):
                self.enabled = True
                self.crosshair = ['active']
                self.hostiles = ['h1']
            def set_enabled(self, v): self.enabled = bool(v)
            def update_crosshair(self, s): self.crosshair.append(s)
            def update_hostiles(self, h): self.hostiles.append(h)
            def status(self): return {'enabled': self.enabled, 'backend_error': None}

        combat_dec = BeaconModeDecision('combat_crosshair', 'test', False, True, True, True)

        class _DummyHotkey(HotkeysMixin):
            def __init__(self):
                self.spatial_beacon = _FakeBeacon()
                self.combat_audio = _FakeCombatAudio()
                self.compass_align = SimpleNamespace(set_enabled=lambda _v: None, status=lambda: {})
                self.provider = None
                self.engine = SimpleNamespace(make_message=lambda t, p, k, scope='status': SimpleNamespace(text=t, key=k))
                self.state = {}
                self._manual_beacon_enabled = True
                self._escape_align_active = False
                self._escape_probe_active = False
                self._interdiction_auto_beacon_active = False
                self._scoop_auto_beacon_active = False
                self._last_beacon_mode_decision = combat_dec
                self._last_crosshair_locked = True
            def _ensure_beacon_and_align(self): pass
            def _read_valid_state(self, _sid): return False
            def record(self, *_a, **_kw): pass
            def deliver(self, _msgs): pass

        hk = _DummyHotkey()
        hk._handle_compass_beacon_toggle()
        self.assertIsNone(hk._last_beacon_mode_decision)
        self.assertFalse(hk._last_crosshair_locked)
        self.assertEqual(hk.spatial_beacon.combat_states[-1], (False, False))
        self.assertFalse(hk.combat_audio.enabled)
        self.assertIsNone(hk.combat_audio.crosshair[-1])
        self.assertEqual(hk.combat_audio.hostiles[-1], ())

        # Also verify beacon_err branch in _sync_dashboard_context clears latches cleanly
        class _DummySync(DashboardSyncMixin):
            def __init__(self):
                self.engine = SimpleNamespace(
                    catalog_revision=1,
                    read_state=lambda _sid: SimpleNamespace(status='current', value=False, evidence=()),
                    make_message=lambda t, p, k, scope='status': SimpleNamespace(text=t, key=k),
                )
                self.provider = None
                self.dashboard_gate = SimpleNamespace(is_open=False, configure=lambda **_kw: None)
                self.spatial_beacon = _FakeBeacon(err='wasapi_failed')
                self.combat_audio = _FakeCombatAudio()
                self.compass_align = SimpleNamespace(enabled=False, status=lambda: {'enabled': False}, set_enabled=lambda _v: None)
                self.horizon_beacon = None
                self.docking_beacon = None
                self.proximity_beacon = None
                self.post_jump_avoidance = None
                self.bindings = {}
                self._manual_beacon_enabled = True
                self._last_beacon_mode_decision = combat_dec
                self._last_crosshair_locked = True
                self._beacon_error_announced = False
                self._horizon_error_announced = False
                self._docking_error_announced = False
                self._proximity_error_announced = False
                self._combat_audio_error_announced = False
                self._prev_fsd_jump_flag = False
                self._pending_fsd_jump_arrival = None
                self._last_dashboard_sync_key = None
                self._hud_monitor_topic = 'distance'
                self._escape_align_active = False
                self._escape_probe_active = False
                self._scoop_auto_beacon_active = False
                self._interdiction_auto_beacon_active = False
                self._scoop_auto_suppressed = False
                self._interdiction_auto_suppressed = False
                self._fsd_charge_started_mono = None
                self._docking_granted_active = False
                self._docking_pad_live = False
                self._docking_monitor_active = False
                self._orbital_monitor_active = False
                self._orbital_hud_live = False
                self._near_body_for_escape = False
                self._last_valid_near_planet_mono = 0.0
                self._last_orbital_body_name = None
                self._last_orbital_pitch_deg = None
                self._orbital_hold_level = False
                self._ship_destroyed = False
                self._hyperspace_jump_in_progress = False
                self._docking_computer_active = False
                self._horizon_beacon_enabled = False
                self._proximity_audio_enabled = False
            def _engine_catalog_revision(self): return 1
            def _bindings_fingerprint(self): return ()
            def _build_dashboard_sync_key(self, **_kw): return ('k',)
            def _read_valid_state(self, _sid): return False
            def _resolve_toggle_binding(self, _ctx): return (0xBF, False)
            def _refresh_flight_flags_cache(self): return {}
            def _radar_combat_flags(self): return (False, False, False, False)
            def _is_game_foreground(self): return True
            def _sync_dashboard_assists_and_monitors(self, **_kw): pass
            def deliver(self, _msgs): pass
            def record(self, *_a, **_kw): pass

        ds = _DummySync()
        ds._sync_dashboard_context()
        self.assertIsNone(ds._last_beacon_mode_decision)
        self.assertFalse(ds._last_crosshair_locked)
        self.assertEqual(ds.spatial_beacon.combat_states[-1], (False, False))
        self.assertFalse(ds.combat_audio.enabled)

        # 2. [MUST] Live Galaxy ship-class -> pilot-name scan without 'Scanning...' frame keeps vitals & skips dup lock SFX
        m_live = CombatTacticalMonitor()
        m_live.update(now=1.0, combat_active=True, target_locked=True, target_name='Cobra MkIII', journal_target_active=True, target_shield_pct=100, target_hull_pct=100)
        m_live.update(now=1.5, combat_active=True, target_locked=True, target_name='Cobra MkIII', journal_target_active=True, target_shield_pct=40, target_hull_pct=100)
        r_prom = m_live.update(now=2.0, combat_active=True, target_locked=True, target_name='Cmdr Pirate', journal_target_active=True, target_shield_pct=20, target_hull_pct=100)
        self.assertIn('hit_confirm', r_prom.sfx_events)
        self.assertNotIn('lock_acquired', r_prom.sfx_events)
        # Subsequent kill + direct target switch MUST still reset vitals and fire lock_acquired + second kill
        r_k1 = m_live.update(now=3.0, combat_active=True, target_locked=True, target_name='Cmdr Pirate', journal_target_active=True, target_shield_pct=0, target_hull_pct=0)
        self.assertIn('target_destroyed', r_k1.sfx_events)
        r_sw = m_live.update(now=3.2, combat_active=True, target_locked=True, target_name='Pirate Two', journal_target_active=True, target_shield_pct=100, target_hull_pct=100)
        self.assertIn('lock_acquired', r_sw.sfx_events)
        r_k2 = m_live.update(now=4.0, combat_active=True, target_locked=True, target_name='Pirate Two', journal_target_active=True, target_shield_pct=0, target_hull_pct=0)
        self.assertIn('target_destroyed', r_k2.sfx_events)

        # HUD-only legal-plate-first arrival: pilot name resolving next tick keeps vitals & emits no dup lock
        m_hud = CombatTacticalMonitor()
        m_hud.update(now=1.0, combat_active=True, target_locked=True, target_name='Sidewinder', journal_target_active=False, target_hull_pct=100)
        r_leg = m_hud.update(now=2.0, combat_active=True, target_locked=True, target_name='Sidewinder', target_legal_text='WANTED', journal_target_active=False, target_hull_pct=80)
        self.assertTrue(any(k == 'combat:target_scan_complete' for _, _, k in r_leg.alerts))
        r_nam = m_hud.update(now=2.2, combat_active=True, target_locked=True, target_name='Solar Fluke', target_legal_text='WANTED', journal_target_active=False, target_hull_pct=70)
        self.assertIn('hit_confirm', r_nam.sfx_events)
        self.assertNotIn('lock_acquired', r_nam.sfx_events)
        self.assertFalse(any(k in ('combat:target_locked', 'combat:target_scan_complete') for _, _, k in r_nam.alerts))
        # 80% was spoken 0.2 s earlier, so 70% waits its turn.
        self.assertFalse(any(k.startswith('combat:target_hull') for _, _, k in r_nam.alerts))
        r_wait = m_hud.update(now=3.6, combat_active=True, target_locked=True, target_name='Solar Fluke', target_legal_text='WANTED', journal_target_active=False, target_hull_pct=70)
        self.assertTrue(any(k == 'combat:target_hull_70' for _, _, k in r_wait.alerts))

        # 3. [FOLLOW-UP] Exact weapon-family matching prevents fixed Pulse/Cannon widening on mixed loadouts
        mixed_mods = {
            'Modules': [
                {'Slot': 'LargeHardpoint1', 'Item': 'hpt_pulselaserburst_gimbal_large'},
                {'Slot': 'SmallHardpoint1', 'Item': 'hpt_pulselaser_fixed_small'},
                {'Slot': 'MediumHardpoint1', 'Item': 'hpt_multicannon_gimbal_medium'},
                {'Slot': 'MediumHardpoint2', 'Item': 'hpt_shockcannon_gimbal_medium'},
                {'Slot': 'MediumHardpoint3', 'Item': 'hpt_cannon_fixed_medium'},
            ],
        }
        c_fp = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name='Pulse Laser', status_code=3, tracking=False),)), modules_info=mixed_mods)
        self.assertEqual(c_fp.enter_deg, FIXED_CONE_ENTER_DEG)
        c_fc = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name='Cannon', status_code=3, tracking=False),)), modules_info=mixed_mods)
        self.assertEqual(c_fc.enter_deg, FIXED_CONE_ENTER_DEG)
        for g_name in ('Burst Laser', 'Multi-Cannon', 'Shock Cannon'):
            c_g = resolve_firing_cone_deg(SimpleNamespace(hardpoints=(SimpleNamespace(name=g_name, status_code=3, tracking=False),)), modules_info=mixed_mods)
            self.assertEqual(c_g.enter_deg, GIMBAL_CONE_ENTER_DEG, msg=f'{g_name} should remain gimbal')

    def test_review5_unlocked_hostile_background_compass_beacon_off_and_shield_jump(self):
        import time as _t
        from elite_access.ui import UIProvider

        # 1. [BLOCK] Unlocked mid-combat with active background nav compass stays combat_pursuit (allow_compass_align=False)
        dec_unlocked = evaluate_beacon_mode(
            hardpoints=True,
            radar_has_hostile=True,
            radar_target_is_ship=False,
            compass_active=True,
            compass_source='compass',
            compass_in_front=True,
        )
        self.assertEqual(dec_unlocked.mode, 'combat_pursuit')
        self.assertFalse(dec_unlocked.allow_compass_align)
        self.assertTrue(dec_unlocked.suppress_nav_whispers)

        # Deliberate High-Wake retreat (hardpoints stowed) still locks into navigation
        dec_retreat = evaluate_beacon_mode(
            hardpoints=False,
            radar_has_hostile=True,
            radar_target_is_ship=False,
            compass_active=True,
            compass_source='compass',
            compass_in_front=True,
        )
        self.assertEqual(dec_retreat.mode, 'navigation')
        self.assertTrue(dec_retreat.allow_compass_align)

        class _DummyAlign:
            def __init__(self): self.calls = []
            def update_compass(self, snap): self.calls.append(snap)

        class _DummyCompassRt(RadarCompassMixin):
            def __init__(self, hardpoints_on):
                self._manual_beacon_enabled = True
                self.spatial_beacon = None
                self.combat_audio = None
                self.compass_align = _DummyAlign()
                self._cached_flight_flags = {'hardpoints': hardpoints_on, 'cargo_scoop': False, 'in_danger': True}
                self._latest_radar_snap = SimpleNamespace(
                    visible=True,
                    blips=(SimpleNamespace(targeted=False, affiliation='hostile_red', hardpoints=True, x=0.4, y=0.0, z=0.8, distance_norm=0.5),),
                )
                self._latest_radar_snap_mono = _t.monotonic()
                self._latest_radar_target_pos = None
                self._latest_radar_target_mono = 0.0

        bg_compass = SimpleNamespace(active=True, source='compass', in_front=True, azimuth_deg=30.0, elevation_deg=0.0, off_axis_deg=30.0)
        rt_fight = _DummyCompassRt(hardpoints_on=True)
        resolved = rt_fight._resolve_live_compass_snapshot(bg_compass)
        self.assertIs(resolved, bg_compass)  # a hostile ship nobody targeted does not take the beacon

        rt_stowed = _DummyCompassRt(hardpoints_on=False)
        self.assertIs(rt_stowed._resolve_live_compass_snapshot(bg_compass), bg_compass)

        # 2. [MUST] With manual beacon OFF, _poll_combat_tactical_monitor still resolves radar target bearing
        # for front-only 150m collision and rear-crossing alerts.
        class _FakeProvider(UIProvider):
            def __init__(self, h): self._h = h
            def has_active_ui_context(self): return False
            def latest_combat_snapshot(self, max_age_s=2.5): return None
            def latest_hud_snapshot(self, max_age_s=2.5): return self._h
            def latest_compass_snapshot(self, max_age_s=1.5): return None
            def latest_ship_state_snapshot(self, max_age_s=6.0): return None

        class _FakeEngine:
            def read_state(self, sid):
                vals = {'navigation.gui_focus': 0, 'vehicle.shields_up': True}
                return SimpleNamespace(status='current', value=vals.get(sid, False), evidence=())
            def companion_snapshot(self, _k): return None
            def loadout_modules(self): return []
            def make_message(self, text, prio, key, scope='status'):
                return SimpleNamespace(text=text, priority=prio, key=key, scope=scope)

        class _DummyBeaconOffRt(TacticalMonitorsMixin, RadarCompassMixin):
            def __init__(self):
                self.engine = _FakeEngine()
                self.combat_tactical_monitor = CombatTacticalMonitor()
                self.dashboard_gate = self.controller = self.combat_audio = None
                self.bindings = _make_v2_bindings()
                self._manual_beacon_enabled = False
                self._cached_flight_flags = {'hardpoints': True, 'in_danger': True}
                self._latest_radar_snap = SimpleNamespace(
                    visible=True,
                    blips=(SimpleNamespace(targeted=True, affiliation='hostile_red', hardpoints=True, x=0.0, y=0.0, z=0.9, distance_norm=0.3),),
                )
                self._latest_radar_snap_mono = _t.monotonic()
                self._latest_radar_target_pos = (0.0, 0.0, 0.9)
                self._latest_radar_target_mono = self._latest_radar_snap_mono
                self.provider = _FakeProvider(SimpleNamespace(
                    target_name='Pirate', target_distance='120 m', legal_plate_text=None,
                    target_shield_pct=100, target_hull_text='100%', shield_text='100%', hull_text='100%', heat_text='50%',
                ))
                self.delivered = []
            def _refresh_flight_flags_cache(self): return self._cached_flight_flags
            def _fresh_heat_pct(self): return None
            def deliver(self, msgs): self.delivered.extend(msgs)
            def record(self, *_a, **_kw): pass

        rt_off = _DummyBeaconOffRt()
        rt_off._poll_combat_tactical_monitor()
        self.assertTrue(any(m.key.startswith('combat:range_collision') for m in rt_off.delivered))
        # Target crosses behind ship -> rear-crossing alert still fires with manual beacon OFF
        rt_off._latest_radar_target_pos = (0.0, 0.0, -0.9)
        rt_off._latest_radar_target_mono = _t.monotonic()
        rt_off._latest_radar_snap = SimpleNamespace(
            visible=True,
            blips=(SimpleNamespace(targeted=True, affiliation='hostile_red', hardpoints=True, x=0.0, y=0.0, z=-0.9, distance_norm=0.4),),
        )
        rt_off._latest_radar_snap_mono = rt_off._latest_radar_target_mono
        rt_off.provider._h = SimpleNamespace(
            target_name='Pirate', target_distance='400 m', legal_plate_text=None,
            target_shield_pct=100, target_hull_text='100%', shield_text='100%', hull_text='100%', heat_text='50%',
        )
        rt_off._poll_combat_tactical_monitor()
        self.assertTrue(any(m.key.startswith('combat:target_behind') for m in rt_off.delivered))

        # 3. [FOLLOW-UP] Switching from unscanned shield-damaged Target A to undamaged Target B resets shield milestones
        m_sh = CombatTacticalMonitor()
        m_sh.update(now=1.0, combat_active=True, target_locked=True, target_name='Eagle', journal_target_active=False, target_shield_pct=100, target_hull_pct=100)
        r_a50 = m_sh.update(now=2.0, combat_active=True, target_locked=True, target_name='Eagle', journal_target_active=False, target_shield_pct=40, target_hull_pct=100)
        self.assertTrue(any(k == 'combat:target_shield_50' for _, _, k in r_a50.alerts))
        r_sw = m_sh.update(now=2.5, combat_active=True, target_locked=True, target_name='Viper MkIII', journal_target_active=False, target_shield_pct=100, target_hull_pct=100)
        self.assertIn('lock_acquired', r_sw.sfx_events)
        self.assertTrue(any(k == 'combat:target_locked' and 'Viper MkIII' in txt for txt, _, k in r_sw.alerts))
        r_b50 = m_sh.update(now=3.5, combat_active=True, target_locked=True, target_name='Viper MkIII', journal_target_active=False, target_shield_pct=40, target_hull_pct=100)
        self.assertTrue(any(k == 'combat:target_shield_50' for _, _, k in r_b50.alerts))


if __name__ == '__main__':
    unittest.main()
