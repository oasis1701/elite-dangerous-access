"""Ship-computer, flight-state, and planetary attitude monitor pollers."""
from __future__ import annotations

import math
import time

from ..destination import is_the_planet
from ..flight_monitor import parse_normal_space_speed_ms
from ..fuel_estimate import format_fuel_runtime
from ..horizon_beacon import HorizonAudioBeacon
from ..i18n import pick
from ..post_jump_avoidance import parse_heat_percent
from ..planetary_monitor import CRITICAL
from ..proximity_beacon import ProximityAudioBeacon
from ..scoop_target_filter import REFERENCE_MAX_AGE_S, ScoopAlarmFilter, fresh_scoop_reference
from ..ui import UIProvider
from ..ui.fss_polling import FSS_GUI_FOCUS

WARNING_FROM = 75  # our own choice: "Slow down" and everything more urgent


class FlightMonitorsMixin:
    """Mixin polling ShipComputerMonitor, FlightStateMonitor, and AttitudeSpeechMonitor."""

    def _flight_alarms_off(self) -> bool:
        """Impact and proximity alarms count only in the ship, in flight, once the game has settled."""
        return bool(
            getattr(self, '_awaiting_cockpit_location', False)
            or self._read_valid_state('context.vehicle') != 'ship'
            or self._read_valid_state('vehicle.docked') is not False
        )

    def _without_canister_alarms(self, snap):
        """The ship computer's snapshot without proximity and impact alarms about the canister being scooped."""
        self._scoop_filter_computer = getattr(self, '_scoop_filter_computer', None) or ScoopAlarmFilter()
        now = time.monotonic()
        fresh = now - float(getattr(self, '_latest_collision_snap_mono', 0.0) or 0.0) <= REFERENCE_MAX_AGE_S
        return self._scoop_filter_computer.apply(
            snap, getattr(self, '_latest_collision_snap', None) if fresh else None,
            fresh_scoop_reference(getattr(self, '_latest_scoop_reference', None), now), now)

    def _poll_ship_computer_monitor(self, *, suppress_speech: bool = False):
        """``suppress_speech`` is for the keys that read the messages out. A warning is spoken all the same."""
        if self.engine is None or self._ship_computer_samples.empty():
            return

        _val = self._read_valid_state

        docked_val = _val('vehicle.docked')
        docked_now = docked_val is True
        # Suppress transient/uninitialized flight impact & proximity alarms while docked,
        # during Main Menu -> Solo Play loading, or before post-LoadGame Location + Status settle.
        suppress_flight_alarms = self._flight_alarms_off()
        supercruise_now = _val('flight.supercruise') is True
        gui_focus_now = _val('navigation.gui_focus')
        dash_open_now = bool(self.dashboard_gate is not None and self.dashboard_gate.is_open)
        is_fg_now = self._is_game_foreground()
        verbosity = getattr(self.controller, 'verbosity', 'normal') if self.controller is not None else 'normal'

        docking_comp_now = bool(getattr(self, '_docking_computer_active', False))
        prox_audio_want = bool(
            getattr(self, '_proximity_audio_enabled', True)
            and not getattr(self, '_proximity_error_announced', False)
            and not suppress_flight_alarms
            and not docking_comp_now
            and not supercruise_now
            and gui_focus_now in (None, 0)
            and not dash_open_now
            and is_fg_now
        )

        scoop_open = _val('controls.cargo_scoop') is True and not supercruise_now
        batched_alerts: list[tuple[str, int, str]] = []
        prox_before = self.ship_computer_monitor.proximity_active() or self.ship_computer_monitor.recent_impact()
        latest_prox_level = 0
        latest_impact = False
        while not self.stop.is_set() and not self._ship_computer_samples.empty():
            try:
                snap = self._ship_computer_samples.get_nowait()
            except Exception:
                break
            if snap is None:
                continue
            settle = getattr(self, 'alarm_settle', None)
            if settle is not None:
                snap = settle.apply(snap, time.monotonic())
            if scoop_open:
                snap = self._without_canister_alarms(snap)
            self._last_generic_hud_message = getattr(snap, 'generic_message', None)
            p_state = getattr(snap, 'proximity_alarm_state', None)
            latest_prox_level = int(p_state) if isinstance(p_state, int) and p_state > 0 else 0
            latest_impact = bool(
                (getattr(snap, 'danger_visible', False) and str(getattr(snap, 'flight_alarm_text', '') or '').strip().upper() == 'IMPACT')
                or 'IMPACT' in str(getattr(snap, 'alarm_text', '') or '').upper()
                or 'IMPACT' in str(getattr(snap, 'flight_alarm_text', '') or '').upper()
            )
            prox_beacon_live = False
            if prox_audio_want and (latest_prox_level > 0 or latest_impact):
                if self.proximity_beacon is None:
                    self.proximity_beacon = ProximityAudioBeacon(enabled=True)
                if self.proximity_beacon.enabled:
                    self.proximity_beacon.update_proximity(latest_prox_level, impact=latest_impact, suppressed=False)
                    if self.proximity_beacon.status().get('backend_error'):
                        self._proximity_error_announced = True
                    else:
                        prox_beacon_live = True
            elif self.proximity_beacon is not None:
                hard_sup = bool(
                    suppress_flight_alarms
                    or gui_focus_now not in (None, 0)
                    or dash_open_now
                    or not is_fg_now
                    or not getattr(self, '_proximity_audio_enabled', True)
                )
                self.proximity_beacon.update_proximity(0, impact=False, suppressed=hard_sup)
                prox_beacon_live = bool(prox_audio_want and self.proximity_beacon.enabled and not self.proximity_beacon.status().get('backend_error'))
            obs_adv = getattr(self, 'obstacle_advisor', None)
            suppress_bare_impact = bool(obs_adv is not None and obs_adv.recently_spoke_impact())
            provider = getattr(self, 'provider', None)
            rad_for_mass = (
                provider.latest_radar_snapshot(max_age_s=2.5)
                if isinstance(provider, UIProvider)
                else None
            )
            nearby_ship_confirmed = bool(
                rad_for_mass is not None
                and getattr(rad_for_mass, 'visible', False)
                and any(
                    getattr(b, 'affiliation', None) in self._SHIP_AFFILIATIONS
                    for b in (getattr(rad_for_mass, 'blips', ()) or ())
                )
            )
            alerts = self.ship_computer_monitor.update(
                snap,
                docked=docked_now,
                verbosity=verbosity,
                suppress_safe_disengage=supercruise_now,
                proximity_audio_active=prox_beacon_live,
                suppress_impact_speech=suppress_bare_impact,
                suppress_flight_alarms=suppress_flight_alarms,
                nearby_ship_confirmed=nearby_ship_confirmed,
                scanner_open=gui_focus_now == FSS_GUI_FOCUS,
            )
            if alerts:
                if docking_comp_now:
                    alerts = [a for a in alerts if a[2] != 'sc:proximity']
                if any(a[2] == 'sc:orbital_drop' for a in alerts) and self._descending_to_glide():
                    alerts = [a for a in alerts if a[2] != 'sc:orbital_drop']
                if gui_focus_now == FSS_GUI_FOCUS:
                    alerts = [a for a in alerts if not self._only_names_found_signal(a[0])
                              and not (a[2] == 'sc:right' and self._only_repeats_count(a[0]))]
                    screen = [a[0] for a in alerts if a[2] == 'sc:middle']
                    if screen and not suppress_speech:
                        self._fss_screen_said = ' '.join(screen), time.monotonic()
                batched_alerts.extend(alerts)
        prox_after = self.ship_computer_monitor.proximity_active() or self.ship_computer_monitor.recent_impact()
        if prox_after != prox_before:
            self._sync_dashboard_context()

        if suppress_speech:  # the monitor counts them as said from now on, so a dropped warning would never come
            batched_alerts = [a for a in batched_alerts if a[1] >= WARNING_FROM]
        if batched_alerts:
            # Merge multiple alerts from the same poll into one message sorted by priority descending
            # so a second priority>=80 alert never interrupts and silences a higher-priority alert.
            # Coalesce redundant heat/fuel_main items per individual alert BEFORE combining so
            # unrelated critical alerts (canopy breach, incoming missile, impact) are never dropped.
            ordered = sorted(batched_alerts, key=lambda item: -item[1])
            now_m = time.monotonic()
            last_at = getattr(self, '_coalesce_last_mono', None)
            if not isinstance(last_at, dict):
                last_at = {}
                self._coalesce_last_mono = last_at
            kept_ordered: list[tuple[str, int, str]] = []
            coalesced_sc: list[tuple[str, str]] = []
            batch_families_kept: set[str] = set()
            for t, p, k in ordered:
                fam = self._heat_alert_family_parts(k, t)
                if fam in ('heat', 'fuel_main', 'sca_on', 'sca_off'):
                    window = self.SCA_ALERT_COALESCE_S if fam in ('sca_on', 'sca_off') else self.HEAT_ALERT_COALESCE_S
                    prev = last_at.get(fam)
                    if (prev is not None and (now_m - prev) < window) or fam in batch_families_kept:
                        coalesced_sc.append((k, fam))
                        continue
                    batch_families_kept.add(fam)
                kept_ordered.append((t, p, k))
            for k, fam in coalesced_sc:
                if fam == 'fuel_main':
                    reason = 'fuel_alert_coalesced'
                elif fam in ('sca_on', 'sca_off'):
                    reason = 'sca_alert_coalesced'
                else:
                    reason = 'heat_alert_coalesced'
                self.record('system', 'speech_discarded', {'key': k, 'reason': reason})
            if not kept_ordered:
                return
            ordered = kept_ordered
            estimator = getattr(self, '_fuel_burn', None)
            fuel_suffix = format_fuel_runtime(estimator.minutes_remaining()) if estimator is not None else ''
            seen_txt: list[str] = []
            has_target_obscured = False
            for t, _p, k in ordered:
                if k == 'sc:target_obscured':
                    has_target_obscured = True
                if fuel_suffix and k.startswith(('sc:fuel_reserves', 'sc:fuel_drained')) and fuel_suffix not in t:
                    t = t + fuel_suffix
                if t not in seen_txt:
                    seen_txt.append(t)
            if has_target_obscured:
                star_adv = getattr(self, 'star_avoidance', None)
                if star_adv is not None:
                    provider_obs = getattr(self, 'provider', None)
                    rad_snap = (
                        provider_obs.latest_radar_snapshot(max_age_s=2.0)
                        if isinstance(provider_obs, UIProvider)
                        else None
                    )
                    near_planet_obs = bool(
                        getattr(self, '_orbital_monitor_active', False)
                        or getattr(self, '_orbital_hud_live', False)
                        or _val('position.altitude') is not None
                    )
                    obscured_hint = star_adv.format_target_obscured_guidance(
                        rad_snap,
                        supercruise=supercruise_now,
                        supercruise_key_label=self._format_bound_action_key('Supercruise'),
                        body_is_planet=near_planet_obs,
                    )
                    # Replace bare English obscured alert with actionable 3D star direction hint.
                    seen_txt = [
                        obscured_hint if 'obscured' in s.lower() else s
                        for s in seen_txt
                    ]
            if any('no hostiles in range' in s.lower() for s in seen_txt):
                provider_nh = getattr(self, 'provider', None)
                rad_nh = (
                    provider_nh.latest_radar_snapshot(max_age_s=2.5)
                    if isinstance(provider_nh, UIProvider)
                    else getattr(self, '_latest_radar_snap', None)
                )
                if rad_nh is not None and getattr(rad_nh, 'visible', False):
                    blips_nh = tuple(getattr(rad_nh, 'blips', ()) or ())
                    ship_blips_nh = tuple(
                        b for b in blips_nh if getattr(b, 'affiliation', None) in self._SHIP_AFFILIATIONS
                    )
                    hostile_nh = sum(1 for b in ship_blips_nh if getattr(b, 'affiliation', None) == 'hostile_red')
                    if ship_blips_nh and hostile_nh == 0:
                        cycle_key = self._format_bound_action_key('CycleNextTarget') or 'G'
                        no_hostile_hint = pick(
                            f'적대 표적 없음, {cycle_key} 키로 다음 함선을 선택하세요',
                            f'No hostile targets in range, press {cycle_key} to cycle next ship',
                        )
                        seen_txt = [
                            no_hostile_hint if 'no hostiles in range' in s.lower() else s
                            for s in seen_txt
                        ]
            if len(ordered) > 1:
                for fam in batch_families_kept:
                    last_at[fam] = now_m
                    opp = self._COALESCE_OPPOSITES.get(fam)
                    if opp:
                        last_at.pop(opp, None)
            combined_text = '. '.join(seen_txt)
            top_prio = ordered[0][1]
            top_key = ordered[0][2]
            msg = self.engine.make_message(combined_text, top_prio, f'{top_key}:{time.monotonic_ns()}', scope='status')
            self.deliver([msg])
            self.record('system', 'ship_computer_alert', {
                'alerts': [{'text': t, 'priority': p, 'key': k} for t, p, k in ordered],
                'combined_text': combined_text,
                'faults': list(self.ship_computer_monitor.runtime_module_faults()),
            })

    def _poll_flight_monitor(self):
        if self.engine is None or self._flight_hud_samples.empty():
            return
        latest = None
        while not self._flight_hud_samples.empty():
            try:
                latest = self._flight_hud_samples.get_nowait()
            except Exception:
                break
        if latest is None:
            return
        parsed_heat = parse_heat_percent(getattr(latest, 'heat_text', None))
        if parsed_heat is not None:
            self._latest_heat_pct = parsed_heat
            self._latest_heat_pct_mono = time.monotonic()
        if self.post_jump_avoidance is not None:
            self.post_jump_avoidance.update_hud(latest)

        _val = self._read_valid_state

        # Refresh main-thread scalar combat/target cache so UIProvider callbacks never touch unlocked StateCatalog.
        self._refresh_flight_flags_cache()
        eng_tgt = None
        if self.engine is not None:
            for sid in ('target.pilot', 'target.ship'):
                t_val = _val(sid)
                if isinstance(t_val, str) and t_val.strip():
                    eng_tgt = t_val.strip()
                    break
        self._cached_engine_target_name = eng_tgt

        latest_cmp = (
            self._resolve_live_compass_snapshot(
                self.provider.latest_compass_snapshot(max_age_s=1.5), for_destination=True,
            )
            if isinstance(self.provider, UIProvider)
            else None
        )
        fuel_main = _val('fuel.main')
        fuel_cap = _val('ship.fuel_capacity')
        fuel_ratio = (
            float(fuel_main) / float(fuel_cap)
            if isinstance(fuel_main, (int, float)) and isinstance(fuel_cap, (int, float)) and fuel_cap > 0
            else None
        )
        sc_mon = getattr(self, 'ship_computer_monitor', None)
        supercruise_now = _val('flight.supercruise') is True
        docked_now = _val('vehicle.docked') is True
        prox_now = (sc_mon.proximity_active() if sc_mon is not None else False)
        impact_now = (sc_mon.recent_impact() if sc_mon is not None else False)
        ship_fb = getattr(self.controller, '_ship_feedback', None) if self.controller is not None else None
        dest_fallback = self._recent_destination_name()
        if not dest_fallback and ship_fb is not None and getattr(ship_fb, 'settlement_docking_armed', False):
            dest_fallback = getattr(ship_fb, 'last_approached_settlement', None)
        alerts = self.flight_monitor.update(
            latest,
            supercruise=supercruise_now,
            docked=docked_now,
            destination_fallback=dest_fallback,
            cargo_scoop=(_val('controls.cargo_scoop') is True),
            compass_snap=latest_cmp,
            generic_message=self._last_generic_hud_message,
            near_planet=(self._orbital_monitor_active or self._orbital_hud_live),
            scooping_fuel=(_val('flight.scooping_fuel') is True),
            fuel_ratio=fuel_ratio,
            supercruise_overcharge=(_val('flight.supercruise_overcharge') is True),
            supercruise_assist=(_val('flight.supercruise_assist') is True),
            proximity_active=prox_now,
            recent_impact=impact_now,
            ship_targeted=(_val('target.locked') is True),
        )
        if getattr(self, '_planet_guiding', False) and self._planet_stage in ('around', 'gate', 'away'):
            # On the way around or away from a planet the distance may grow, and that is right.
            alerts = [a for a in alerts if a[2] != 'flight:sc_receding']
        verbosity = getattr(self.controller, 'verbosity', 'normal') if self.controller is not None else 'normal'
        speed_ms = None
        raw_spd = getattr(latest, 'speed_text', None)
        if isinstance(raw_spd, str) and raw_spd.strip():
            cleaned_spd = raw_spd.strip()
            self._latest_hud_speed_text = cleaned_spd
            speed_ms = parse_normal_space_speed_ms(cleaned_spd.replace(',', '').strip())
        throttle_val = getattr(latest, 'throttle_desired', None)
        if throttle_val is None:
            throttle_val = getattr(latest, 'throttle_ratio', None)
        if (
            not isinstance(throttle_val, bool)
            and isinstance(throttle_val, (int, float))
            and math.isfinite(float(throttle_val))
        ):
            throttle_ratio = float(throttle_val)
        else:
            throttle_ratio = None
        align_up = (getattr(latest, 'cruise_alignment', None) or '').strip().upper()
        if supercruise_now and ('IMPACT' in align_up or impact_now):
            self._last_sc_impact_mono = time.monotonic()
            if callable(getattr(self, '_evaluate_enhanced_beacon', None)):
                self._evaluate_enhanced_beacon(enqueue_speech=True)
        last_mode_dec = getattr(self, '_last_beacon_mode_decision', None)
        combat_now = bool(
            (last_mode_dec is not None and getattr(last_mode_dec, 'is_combat', False))
            or getattr(self, '_cached_combat_context_active', False)
        )
        coach_alerts = [] if combat_now else self.flight_monitor.evaluate_maneuver_coaching(
            latest_cmp,
            speed_ms=speed_ms,
            throttle_ratio=throttle_ratio,
            prox_active=(prox_now or impact_now),
            waypoint_active=(getattr(latest_cmp, 'source', 'compass') == 'waypoint' if latest_cmp is not None else False),
            supercruise=supercruise_now,
            docked=docked_now,
            verbosity=verbosity,
            bindings=self.bindings,
        )
        if coach_alerts:
            alerts = list(alerts) + list(coach_alerts)
        if alerts:
            msgs = [
                self.engine.make_message(text, prio, f'{key}:{time.monotonic_ns()}', scope='status')
                for text, prio, key in alerts
            ]
            self.deliver(msgs)

    def _poll_attitude_monitor(self) -> None:
        if self.engine is None:
            return
        samples_empty = self._orbital_samples.empty()
        if samples_empty:
            if not getattr(self, '_orbital_monitor_active', False):
                return
            now_fb = time.monotonic()
            if (now_fb - getattr(self, '_last_status_planetary_poll_mono', 0.0)) < 0.25:
                return
            self._last_status_planetary_poll_mono = now_fb

        _val = self._read_valid_state

        docked_now = _val('vehicle.docked') is True
        landed_now = _val('vehicle.landed') is True
        supercruise_now = _val('flight.supercruise') is True
        _left, glide_now, leaving = self._flight_mode()
        if leaving:
            supercruise_now = False
        mass_locked_val = _val('flight.mass_locked')
        mass_locked_now = mass_locked_val if isinstance(mass_locked_val, bool) else None
        landing_gear_now = _val('controls.landing_gear') is True
        body_name_val = _val('location.body')
        if isinstance(body_name_val, str) and body_name_val.strip():
            self._last_orbital_body_name = body_name_val.strip()
        body_name = (
            body_name_val.strip()
            if isinstance(body_name_val, str) and body_name_val.strip()
            else self._last_orbital_body_name
        )
        alt_val = _val('position.altitude')
        altitude_m = float(alt_val) if isinstance(alt_val, (int, float)) else None
        alt_mean_radius = _val('position.altitude_mean_radius') is True
        gui_focus_val = _val('navigation.gui_focus')
        gui_focus_now = gui_focus_val if type(gui_focus_val) is int else None
        dash_open_now = bool(self.dashboard_gate is not None and self.dashboard_gate.is_open)
        is_fg_now = self._is_game_foreground()
        hud_snap = (
            self.provider.latest_hud_snapshot(max_age_s=2.5)
            if isinstance(self.provider, UIProvider)
            else None
        )
        compass_snap = (
            self.provider.latest_compass_snapshot(max_age_s=1.5)
            if isinstance(self.provider, UIProvider)
            else None
        )
        verbosity = getattr(self.controller, 'verbosity', 'normal') if self.controller is not None else 'normal'

        # Once docking is granted, only the docking guidance speaks. A pilot who docks by hand still hears the
        # warnings about hitting the ground, and a docking computer needs none.
        docking_computer = bool(getattr(self, '_docking_computer_active', False))
        docking_now = docking_computer or bool(getattr(self, '_docking_granted_active', False))
        guided_stage = self._planet_stage if getattr(self, '_planet_guiding', False) else None
        destination_in_view = getattr(self, '_planet_stage', None) not in (None, 'around', 'away')
        planet_id = getattr(self, '_planet_here_id', None)
        destination_here = planet_id is not None and planet_id == getattr(self, '_status_dest_body_id', None)
        planet_is_goal = is_the_planet(body_name, _val('navigation.destination'))
        latest_by_key: dict[str, tuple[str, int, str]] = {}
        planet_alerts: list[tuple[str, int, str]] = []
        fire_terrain_chime = False
        prev_hold_level = self._orbital_hold_level
        processed_any_sample = False
        raw_cmp = getattr(self, '_latest_raw_compass_snap', None)
        last_mode_att = getattr(self, '_last_beacon_mode_decision', None)
        beacon_combat_tracking = bool(
            getattr(self, 'spatial_beacon', None) is not None
            and self.spatial_beacon.enabled
            and (
                (last_mode_att is not None and getattr(last_mode_att, 'is_combat', False))
                or (
                    raw_cmp is not None
                    and getattr(raw_cmp, 'active', False)
                    and getattr(raw_cmp, 'source', None) in ('radar_target', 'radar_contact', 'tracked')
                )
            )
        )
        on_ground = getattr(self, '_ground_is_tracked', None)
        if callable(on_ground) and on_ground():  # close to the ground the pilot has to hear that the ship is upside down
            beacon_combat_tracking = False
        while not self.stop.is_set() and not self._orbital_samples.empty():
            try:
                snap = self._orbital_samples.get_nowait()
            except Exception:
                break
            processed_any_sample = True
            # The fork's owner wants nose, roll and heading quiet near planets (2026-12-23). Left Alt+P reads
            # them. 'quiet' leaves only the lines about the ship being upside down and upright again.
            add_scanner = getattr(self, '_with_scanner_attitude', None)
            seen = add_scanner(snap, supercruise_now) if callable(add_scanner) else snap
            alerts = self.attitude_monitor.update(seen, docked=docked_now, landed=landed_now, verbosity='quiet')
            if not beacon_combat_tracking and not docking_now:
                for text, prio, key in alerts:
                    latest_by_key[key] = (text, prio, key)
            cue_res = self.planetary_monitor.update(
                snap,
                body_name=body_name,
                altitude_m=altitude_m,
                altitude_from_mean_radius=alt_mean_radius,
                mass_locked=mass_locked_now,
                supercruise=supercruise_now,
                glide_mode=glide_now,
                docked=docked_now,
                landed=landed_now,
                landing_gear=landing_gear_now,
                too_steep=getattr(self, '_ground_too_steep', bool)(),
                hud_snap=hud_snap,
                compass_snap=compass_snap,
                guided_stage=guided_stage,
                destination_in_view=destination_in_view,
                destination_here=destination_here,
                planet_is_goal=planet_is_goal,
                verbosity=verbosity,
            )
            self._orbital_hold_level = cue_res.hold_level
            if cue_res.terrain_ready_chime and not docking_now:
                fire_terrain_chime = True
            for text, prio, key in cue_res.alerts:
                latest_by_key[key] = (text, prio, key)
                planet_alerts.append((text, prio, key))

        if not processed_any_sample and altitude_m is not None:
            cue_res = self.planetary_monitor.update(
                None,
                body_name=body_name,
                altitude_m=altitude_m,
                altitude_from_mean_radius=alt_mean_radius,
                mass_locked=mass_locked_now,
                supercruise=supercruise_now,
                glide_mode=glide_now,
                docked=docked_now,
                landed=landed_now,
                landing_gear=landing_gear_now,
                hud_snap=hud_snap,
                compass_snap=compass_snap,
                guided_stage=guided_stage,
                destination_in_view=destination_in_view,
                destination_here=destination_here,
                planet_is_goal=planet_is_goal,
                verbosity=verbosity,
            )
            self._orbital_hold_level = cue_res.hold_level
            for text, prio, key in cue_res.alerts:
                latest_by_key[key] = (text, prio, key)
                planet_alerts.append((text, prio, key))

        if leaving and not glide_now:
            # For a moment nobody knows whether a glide begins, so only the ground itself may speak.
            latest_by_key = {k: v for k, v in latest_by_key.items() if k in ('planet:pull_up', 'planet:gravity')}
        if not getattr(self, '_glide_confirmed', True):
            latest_by_key.pop('planet:glide_complete', None)
            latest_by_key.pop('planet:glide_early_end', None)
        feedback = getattr(self.controller, '_ship_feedback', None)
        line = getattr(self.planetary_monitor, 'lines_m', {}).get('OC')
        if feedback is not None and line is not None and body_name:
            feedback.orbital_line = (body_name, line)
        if docking_now:
            latest_by_key = {
                k: v for k, v in latest_by_key.items() if v[1] >= CRITICAL and not docking_computer
            }
        if guided_stage is not None:
            self._orbital_hold_level = False  # the guide decides when to go down
        if self._orbital_hold_level != prev_hold_level and self.compass_align is not None:
            self.compass_align.update_context(orbital_hold_level=self._orbital_hold_level)

        if fire_terrain_chime and not self._horizon_error_announced:
            if self.horizon_beacon is None:
                self.horizon_beacon = HorizonAudioBeacon()
                self.horizon_beacon.update_context(
                    docked=docked_now,
                    landed=landed_now,
                    gui_focus=gui_focus_now,
                    dashboard_open=dash_open_now,
                    foreground=is_fg_now,
                )
            self.horizon_beacon.notify_terrain_ready()

        if 'planet:pull_up' in latest_by_key:
            latest_by_key = {
                k: v for k, v in latest_by_key.items()
                if not (k.startswith('attitude:') and v[1] < 65)
            }

        if planet_alerts or fire_terrain_chime:
            self.record('system', 'planetary_cue', {
                'alerts': [{'text': t, 'priority': p, 'key': k} for t, p, k in planet_alerts],
                'terrain_chime': fire_terrain_chime,
            })

        if latest_by_key:
            msgs = [
                self.engine.make_message(text, prio, f'{key}:{time.monotonic_ns()}', scope='status')
                for text, prio, key in latest_by_key.values()
            ]
            self.deliver(msgs)
