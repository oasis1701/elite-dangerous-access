"""Unit tests for CombatSurvivalMonitor (weapons, interdiction, scoop HUD, toasts, hyperspace, Alt+T)."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access.combat_survival_monitor import CombatSurvivalMonitor
from elite_access.i18n import use_language


def _weapon(
    name: str = 'Pulse Laser',
    *,
    status_code: int | None = None,
    status_name: str | None = None,
    status_text: str | None = None,
    blocked_by_ui_mode: bool = False,
    tracking: bool = False,
):
    return SimpleNamespace(
        name=name,
        status_code=status_code,
        status_name=status_name,
        status_text=status_text,
        blocked_by_ui_mode=blocked_by_ui_mode,
        tracking=tracking,
    )


def _combat(
    *,
    weapons=(),
    analysis_mode: bool = False,
    show_firegroup_warning: bool = False,
    leading_sight_visible: bool = False,
    subtarget_box_visible: bool = False,
    gunsight_state: int | None = None,
    gunsight_firing: bool = False,
    gunsight_lock_text: str | None = None,
    missile_locking: bool = False,
    missile_locked: bool = False,
):
    return SimpleNamespace(
        weapons=list(weapons),
        analysis_mode=analysis_mode,
        show_firegroup_warning=show_firegroup_warning,
        leading_sight_visible=leading_sight_visible,
        subtarget_box_visible=subtarget_box_visible,
        gunsight_state=gunsight_state,
        gunsight_firing=gunsight_firing,
        gunsight_lock_text=gunsight_lock_text,
        missile_locking=missile_locking,
        missile_locked=missile_locked,
    )


def _survival(
    *,
    interdiction_active: bool = False,
    interdiction_escape_progress: float | None = None,
    interdiction_tether_progress: float | None = None,
    fuel_scoop_active: bool = False,
    fuel_scoop_active_text: str | None = None,
    fuel_scoop_rate_text: str | None = None,
    fuel_scoop_heat_text: str | None = None,
    fuel_scoop_heat_value: float | None = None,
    fuel_scoop_pace: float | None = None,
    notifications=(),
    hyperspace_info=None,
):
    return SimpleNamespace(
        interdiction_active=interdiction_active,
        interdiction_escape_progress=interdiction_escape_progress,
        interdiction_tether_progress=interdiction_tether_progress,
        fuel_scoop_active=fuel_scoop_active,
        fuel_scoop_active_text=fuel_scoop_active_text,
        fuel_scoop_rate_text=fuel_scoop_rate_text,
        fuel_scoop_heat_text=fuel_scoop_heat_text,
        fuel_scoop_heat_value=fuel_scoop_heat_value,
        fuel_scoop_pace=fuel_scoop_pace,
        notifications=list(notifications),
        hyperspace_info=hyperspace_info,
    )


def _hud(
    *,
    target_name: str | None = None,
    target_distance: str | None = None,
    target_shield_state: str | None = None,
    target_shield_pct: float | None = None,
    target_hull_text: str | None = None,
    weapon_charge: float | None = None,
    target_info_lines=(),
    target_module_name: str | None = None,
    target_module_health=None,
    legal_plate_text: str | None = None,
):
    return SimpleNamespace(
        target_name=target_name,
        target_distance=target_distance,
        target_shield_state=target_shield_state,
        target_shield_pct=target_shield_pct,
        target_hull_text=target_hull_text,
        target_info_lines=list(target_info_lines),
        weapon_charge=weapon_charge,
        target_module_name=target_module_name,
        target_module_health=target_module_health,
        legal_plate_text=legal_plate_text,
    )


class CombatSurvivalMonitorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(use_language('ko'))
        self.mon = CombatSurvivalMonitor()

    def test_weapon_status_alerts_grouping_back_in_range_and_ui_mode_block(self):
        # Code 26 without prior out-of-range (6) must stay silent.
        a0 = self.mon.update(
            _combat(weapons=[_weapon('Pulse Laser', status_code=26)]),
            now_mono=1.0,
        )
        self.assertEqual(a0, [])

        # Two Pulse Lasers go out of range simultaneously -> grouped into one alert.
        a1 = self.mon.update(
            _combat(weapons=[
                _weapon('Pulse Laser', status_code=6),
                _weapon('Pulse Laser', status_code=6),
            ]),
            now_mono=2.0,
        )
        self.assertEqual(len(a1), 1)
        self.assertEqual(a1[0][0], 'Pulse Laser 사거리 이탈')
        self.assertEqual(a1[0][2], 'combat:weapon_out_of_range')

        # Repeating same state stays silent.
        self.assertEqual(
            self.mon.update(
                _combat(weapons=[
                    _weapon('Pulse Laser', status_code=6),
                    _weapon('Pulse Laser', status_code=6),
                ]),
                now_mono=3.0,
            ),
            [],
        )

        # Back in range (26) after 6 announces cleanly.
        a2 = self.mon.update(
            _combat(weapons=[
                _weapon('Pulse Laser', status_code=26),
                _weapon('Pulse Laser', status_code=26),
            ]),
            now_mono=4.0,
        )
        self.assertEqual([x[0] for x in a2], ['Pulse Laser 사거리 진입'])
        self.assertEqual(a2[0][2], 'combat:weapon_in_range')

        # Out of ammo (5), reloading (4), thermal overload (9), malfunction (12), low power (8).
        a3 = self.mon.update(
            _combat(weapons=[
                _weapon('Multi-Cannon', status_code=5),
                _weapon('Railgun', status_code=9),
                _weapon('Beam Laser', status_code=12),
                _weapon('Frag Cannon', status_code=4),
                _weapon('Plasma Accelerator', status_code=8),
            ]),
            now_mono=10.0,
        )
        by_key = {k: text for text, _, k in a3}
        self.assertEqual(by_key['combat:weapon_out_of_ammo'], 'Multi-Cannon 탄약 소진')
        self.assertEqual(by_key['combat:weapon_thermal'], 'Railgun 열 과부하')
        self.assertEqual(by_key['combat:weapon_malfunction'], 'Beam Laser 고장')
        self.assertEqual(by_key['combat:weapon_reloading'], 'Frag Cannon 재장전 중')
        self.assertEqual(by_key['combat:weapon_low_power'], 'Plasma Accelerator 전력 부족')

        # Blocked by analysis mode hints M key and respects edge + cooldown.
        a4 = self.mon.update(
            _combat(
                weapons=[_weapon('Pulse Laser', blocked_by_ui_mode=True)],
                analysis_mode=True,
                show_firegroup_warning=True,
            ),
            now_mono=20.0,
        )
        self.assertEqual(len(a4), 1)
        self.assertIn('M 키', a4[0][0])
        self.assertEqual(a4[0][2], 'combat:ui_mode_blocked')
        self.assertEqual(
            self.mon.update(
                _combat(weapons=[_weapon('Pulse Laser', blocked_by_ui_mode=True)], analysis_mode=True),
                now_mono=21.0,
            ),
            [],
        )

        # Missile locking -> locked transitions.
        m1 = self.mon.update(_combat(missile_locking=True), now_mono=25.0)
        self.assertEqual([x[0] for x in m1], ['미사일 조준 중'])
        m2 = self.mon.update(_combat(missile_locking=True, missile_locked=True), now_mono=26.0)
        self.assertEqual([x[0] for x in m2], ['미사일 조준 완료'])

        # Quiet mode keeps thermal/ammo/blocked/locked and filters reloading/locking/out-of-range.
        self.mon.reset()
        q = self.mon.update(
            _combat(
                weapons=[
                    _weapon('Pulse Laser', status_code=6),
                    _weapon('Railgun', status_code=10),
                ],
                missile_locking=True,
            ),
            verbosity='quiet',
            now_mono=30.0,
        )
        self.assertEqual([x[2] for x in q], ['combat:weapon_thermal'])

    def test_interdiction_balance_cooldown_and_critical_tether(self):
        # Initial advantage: escape winning
        a1 = self.mon.update(
            survival_snap=_survival(
                interdiction_active=True,
                interdiction_escape_progress=0.55,
                interdiction_tether_progress=0.30,
            ),
            supercruise=True,
            now_mono=10.0,
        )
        self.assertEqual([x[0] for x in a1], ['탈출 우세'])

        # Transition within 3.5s cooldown is held back.
        a2 = self.mon.update(
            survival_snap=_survival(
                interdiction_active=True,
                interdiction_escape_progress=0.45,
                interdiction_tether_progress=0.45,
            ),
            supercruise=True,
            now_mono=12.0,
        )
        self.assertEqual(a2, [])

        # Once 3.5s passes, contested is announced.
        a3 = self.mon.update(
            survival_snap=_survival(
                interdiction_active=True,
                interdiction_escape_progress=0.45,
                interdiction_tether_progress=0.45,
            ),
            supercruise=True,
            now_mono=13.6,
        )
        self.assertEqual([x[0] for x in a3], ['경합 중'])

        # Losing transition after cooldown.
        a4 = self.mon.update(
            survival_snap=_survival(
                interdiction_active=True,
                interdiction_escape_progress=0.30,
                interdiction_tether_progress=0.55,
            ),
            supercruise=True,
            now_mono=17.5,
        )
        self.assertEqual([x[0] for x in a4], ['위험, 탈출 벡터로 재정렬'])

        # Critical tether >= 0.78 fires high-priority warning immediately.
        a5 = self.mon.update(
            survival_snap=_survival(
                interdiction_active=True,
                interdiction_escape_progress=0.20,
                interdiction_tether_progress=0.80,
            ),
            supercruise=True,
            now_mono=18.0,
        )
        self.assertEqual(len(a5), 1)
        self.assertEqual(a5[0][2], 'survival:interdiction_critical')
        self.assertGreaterEqual(a5[0][1], 90)

        # Inactive resets cleanly.
        self.assertEqual(
            self.mon.update(survival_snap=_survival(interdiction_active=False), supercruise=True, now_mono=20.0),
            [],
        )

    def test_fuel_scoop_rate_and_live_heat_caution_critical(self):
        # Start scooping -> rate announced, below caution heat.
        a1 = self.mon.update(
            survival_snap=_survival(
                fuel_scoop_active=True,
                fuel_scoop_rate_text='0.20 t/s',
                fuel_scoop_heat_value=0.58,
                fuel_scoop_pace=0.30,
            ),
            supercruise=True,
            now_mono=10.0,
        )
        self.assertEqual([x[0] for x in a1], ['연료 채취 속도 0.20 t/s'])

        # Minor rate change stays silent; heat crosses 68% caution.
        a2 = self.mon.update(
            survival_snap=_survival(
                fuel_scoop_active=True,
                fuel_scoop_rate_text='0.22 t/s',
                fuel_scoop_heat_value=0.70,
                fuel_scoop_pace=0.35,
            ),
            supercruise=True,
            now_mono=12.0,
        )
        self.assertEqual([x[2] for x in a2], ['survival:scoop_heat_caution'])
        self.assertIn('70%', a2[0][0])

        # Significant pace/rate jump + critical heat >= 78% via text fallback.
        a3 = self.mon.update(
            survival_snap=_survival(
                fuel_scoop_active=True,
                fuel_scoop_rate_text='0.45 t/s',
                fuel_scoop_heat_text='81%',
                fuel_scoop_heat_value=None,
                fuel_scoop_pace=0.80,
            ),
            supercruise=True,
            now_mono=16.5,
        )
        keys = [x[2] for x in a3]
        self.assertIn('survival:scoop_heat_critical', keys)
        self.assertIn('survival:scoop_rate', keys)
        crit = [x for x in a3 if x[2] == 'survival:scoop_heat_critical'][0]
        self.assertIn('81%', crit[0])
        self.assertGreaterEqual(crit[1], 85)

    def test_notifications_dedup_legal_emphasis_and_hyperspace_info(self):
        n_normal = SimpleNamespace(label='MISSION UPDATED', description='Deliver cargo to Coelho Station', colour=0, show_legal_icon=False)
        n_legal = SimpleNamespace(label='BOUNTY INCURRED', description='400 CR Assault', colour=1, show_legal_icon=True)
        hs = SimpleNamespace(
            destination_system='Shinrarta Dezhra',
            region_name='Inner Orion Spur',
            security_text='Anarchy',
            allegiance_text='Independent',
            warning='Permit Required',
            abort_label='Cancel',
        )

        a1 = self.mon.update(
            survival_snap=_survival(notifications=[n_normal, n_legal], hyperspace_info=hs),
            supercruise=True,
            now_mono=10.0,
        )
        by_key = {k: (text, prio) for text, prio, k in a1}
        self.assertEqual(by_key['survival:notification'][0], 'MISSION UPDATED: Deliver cargo to Coelho Station')
        self.assertEqual(by_key['survival:notification_legal'][0], '법적 경고, BOUNTY INCURRED: 400 CR Assault')
        self.assertGreaterEqual(by_key['survival:notification_legal'][1], 80)
        self.assertIn('Shinrarta Dezhra', by_key['survival:hyperspace_info'][0])
        self.assertIn('Anarchy', by_key['survival:hyperspace_info'][0])
        self.assertIn('Permit Required', by_key['survival:hyperspace_info'][0])
        self.assertGreaterEqual(by_key['survival:hyperspace_info'][1], 80)

        # Identical visible notifications and same hyperspace destination are deduplicated.
        a2 = self.mon.update(
            survival_snap=_survival(notifications=[n_normal, n_legal], hyperspace_info=hs),
            supercruise=True,
            now_mono=12.0,
        )
        self.assertEqual(a2, [])

        # Docked resets everything and returns empty.
        self.assertEqual(
            self.mon.update(
                combat_snap=_combat(weapons=[_weapon('Pulse Laser', status_code=5)]),
                survival_snap=_survival(interdiction_active=True, interdiction_escape_progress=0.1, interdiction_tether_progress=0.9),
                docked=True,
                now_mono=15.0,
            ),
            [],
        )

    def test_the_charge_of_the_weapons_is_said_where_it_is_known(self):
        # 2027-01-01: three lasers ran empty in four seconds, and nothing had told the owner how little was left.
        with use_language('en'):
            say = lambda charge, **more: self.mon.format_combat_summary(None, _hud(weapon_charge=charge), fire_group=0, **more)
            self.assertEqual(say(0.139), 'No target selected. Fire group 1, Weapons charge 14%')
            self.assertEqual(say(0.0), 'No target selected. Fire group 1, Weapons charge 0%')
            for silent in (say(None), say(0.5, supercruise=True)):
                self.assertNotIn('charge', silent)

    def test_format_combat_summary_and_english_parity(self):
        hud = _hud(
            target_name='Anaconda',
            target_distance='1.8km',
            legal_plate_text='WANTED',
            target_shield_pct=42.0,
            target_hull_text='78%',
            target_module_name='Power Plant',
            target_module_health='60%',
        )
        combat = _combat(
            weapons=[
                _weapon('Pulse Laser', status_code=26),
                _weapon('Multi-Cannon', status_code=4),
            ],
            analysis_mode=False,
            missile_locked=True,
        )
        ko_summary = self.mon.format_combat_summary(combat, hud)
        self.assertTrue(ko_summary.startswith('Anaconda, '), ko_summary)
        self.assertIn('1.8km', ko_summary)
        self.assertIn('WANTED', ko_summary)
        self.assertIn('보호막 42%', ko_summary)
        self.assertIn('선체 78%', ko_summary)
        self.assertIn('서브시스템 Power Plant 60%', ko_summary)
        self.assertIn('전투 모드', ko_summary)
        self.assertIn('미사일 조준 완료', ko_summary)
        self.assertIn('Multi-Cannon 재장전 중', ko_summary)

        self.assertIn('도킹 중', self.mon.format_combat_summary(combat, hud, docked=True))

        with use_language('en'):
            en_summary = self.mon.format_combat_summary(combat, hud)
            self.assertTrue(en_summary.startswith('Anaconda, '), en_summary)
            self.assertIn('Shields 42%', en_summary)
            self.assertIn('Hull 78%', en_summary)
            self.assertIn('Subsystem Power Plant 60%', en_summary)
            self.assertIn('Combat mode', en_summary)
            self.assertIn('Missile locked', en_summary)
            self.assertIn('Multi-Cannon reloading', en_summary)

            en_mon = CombatSurvivalMonitor()
            en_weap = en_mon.update(
                _combat(
                    weapons=[_weapon('Beam Laser', status_code=6, blocked_by_ui_mode=True)],
                    analysis_mode=True,
                ),
                now_mono=1.0,
            )
            texts = [x[0] for x in en_weap]
            self.assertTrue(any('press M' in txt for txt in texts))
            self.assertIn('Beam Laser out of range', texts)

            en_surv = en_mon.update(
                survival_snap=_survival(
                    interdiction_active=True,
                    interdiction_escape_progress=0.70,
                    interdiction_tether_progress=0.25,
                    fuel_scoop_active=True,
                    fuel_scoop_rate_text='0.50 t/s',
                    fuel_scoop_heat_value=0.80,
                    notifications=[SimpleNamespace(label='FINE', description='200 CR', colour=1, show_legal_icon=True)],
                    hyperspace_info=SimpleNamespace(
                        destination_system='Sol', region_name='Inner Orion Spur',
                        security_text='High Security', allegiance_text='Federation',
                        warning=None, abort_label=None,
                    ),
                ),
                supercruise=True,
                now_mono=5.0,
            )
            surv_texts = [x[0] for x in en_surv]
            self.assertIn('Escape winning', surv_texts)
            self.assertIn('Fuel scoop rate 0.50 t/s', surv_texts)
            self.assertTrue(any('Fuel scoop heat critical 80%' in txt for txt in surv_texts))
            self.assertIn('Legal warning, FINE: 200 CR', surv_texts)
            self.assertIn('Jumping to Sol, High Security, Federation', surv_texts)

    def test_ui_mode_blocked_suppressed_when_hardpoints_stowed(self):
        snap = _combat(
            analysis_mode=True,
            show_firegroup_warning=True,
            weapons=[_weapon('Pulse Laser', blocked_by_ui_mode=True)],
        )
        # Hardpoints stowed -> MUST NOT fire false analysis-mode weapon alert
        a_stowed = self.mon.update(combat_snap=snap, hardpoints=False, now_mono=10.0)
        self.assertEqual([x[2] for x in a_stowed], [])

        # Hardpoints deployed -> fires immediately!
        a_deployed = self.mon.update(combat_snap=snap, hardpoints=True, now_mono=12.0)
        self.assertEqual([x[2] for x in a_deployed], ['combat:ui_mode_blocked'])

    def test_format_combat_summary_filters_ellipsis_placeholders_and_covers_all_undocked_states(self):
        # Regression for #33: Scaleform placeholder "..." on legalPlate / targetPanel must NEVER
        # produce literal "..." or mask "No target selected".
        placeholder_hud = _hud(
            target_name='...',
            target_distance='---',
            legal_plate_text='...',
            target_info_lines=['...', '…'],
        )
        two_pulses = _combat(
            weapons=[
                _weapon('Pulse Laser', status_code=3, status_text='...'),
                _weapon('Pulse Laser', status_code=3, status_text='---'),
            ],
            analysis_mode=False,
        )
        blocked_pulses = _combat(
            weapons=[
                _weapon('Pulse Laser', blocked_by_ui_mode=True),
                _weapon('Pulse Laser', blocked_by_ui_mode=True),
            ],
            analysis_mode=True,
            show_firegroup_warning=True,
        )

        # KO: all 3 TC-CMB-03 states with and without combat_snap
        with use_language('ko'):
            # 1. Combat + Hardpoints Deployed (with weapons)
            s1 = self.mon.format_combat_summary(
                combat_snap=two_pulses,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=True,
                analysis_mode=False,
                fire_group=0,
            )
            self.assertNotEqual(s1.strip(), '...')
            self.assertNotIn('...', s1)
            self.assertIn('선택된 표적 없음', s1)
            self.assertIn('전투 모드', s1)
            self.assertIn('하드포인트 전개', s1)
            self.assertIn('사격 그룹 1', s1)
            self.assertIn('Pulse Laser', s1)

            # 1b. Combat + Hardpoints Deployed even when combat_snap is None
            s1_none = self.mon.format_combat_summary(
                combat_snap=None,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=True,
                analysis_mode=False,
                fire_group=0,
            )
            self.assertNotIn('...', s1_none)
            self.assertIn('선택된 표적 없음', s1_none)
            self.assertIn('전투 모드', s1_none)
            self.assertIn('하드포인트 전개', s1_none)
            self.assertIn('사격 그룹 1', s1_none)

            # 2. Analysis + Hardpoints Deployed (blocked weapons)
            s2 = self.mon.format_combat_summary(
                combat_snap=blocked_pulses,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=True,
                analysis_mode=True,
                fire_group=0,
            )
            self.assertNotIn('...', s2)
            self.assertIn('선택된 표적 없음', s2)
            self.assertIn('분석 모드', s2)
            self.assertIn('하드포인트 전개', s2)
            self.assertIn('M 키', s2)

            # 3. Analysis + Hardpoints Retracted (suppresses stale blocked warning)
            s3 = self.mon.format_combat_summary(
                combat_snap=blocked_pulses,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=False,
                analysis_mode=True,
                fire_group=0,
            )
            self.assertNotIn('...', s3)
            self.assertIn('선택된 표적 없음', s3)
            self.assertIn('분석 모드', s3)
            self.assertIn('하드포인트 수납', s3)
            self.assertNotIn('차단됨', s3)

            # 4. No target + real legal plate text still says no target + legal status
            legal_only = self.mon.format_combat_summary(
                combat_snap=None,
                hud_snap=_hud(legal_plate_text='WANTED'),
                docked=False,
                hardpoints=False,
                analysis_mode=False,
            )
            self.assertIn('선택된 표적 없음', legal_only)
            self.assertIn('법적 상태 WANTED', legal_only)

        # EN parity for all states
        with use_language('en'):
            e1 = self.mon.format_combat_summary(
                combat_snap=two_pulses,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=True,
                analysis_mode=False,
                fire_group=0,
            )
            self.assertNotIn('...', e1)
            self.assertIn('No target selected', e1)
            self.assertIn('Combat mode', e1)
            self.assertIn('Hardpoints deployed', e1)
            self.assertIn('Fire group 1', e1)
            self.assertIn('Pulse Laser', e1)

            e2 = self.mon.format_combat_summary(
                combat_snap=None,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=True,
                analysis_mode=True,
                fire_group=0,
            )
            self.assertNotIn('...', e2)
            self.assertIn('No target selected', e2)
            self.assertIn('Analysis mode', e2)
            self.assertIn('Hardpoints deployed', e2)

            e3 = self.mon.format_combat_summary(
                combat_snap=blocked_pulses,
                hud_snap=placeholder_hud,
                docked=False,
                hardpoints=False,
                analysis_mode=True,
                fire_group=0,
            )
            self.assertNotIn('...', e3)
            self.assertIn('No target selected', e3)
            self.assertIn('Analysis mode', e3)
            self.assertIn('Hardpoints retracted', e3)
            self.assertNotIn('blocked', e3.lower())

            e_legal = self.mon.format_combat_summary(
                combat_snap=None,
                hud_snap=_hud(legal_plate_text='WANTED'),
                docked=False,
                hardpoints=False,
                analysis_mode=False,
            )
            self.assertIn('No target selected', e_legal)
            self.assertIn('Legal status WANTED', e_legal)


if __name__ == '__main__':
    unittest.main()
