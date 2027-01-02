"""Player-triggered HUD, compass, route, planetary, docking, radar, and combat hotkeys."""
from __future__ import annotations

import time
from pathlib import Path

from ..accessibility import INFO
from ..combat_arbiter import format_beacon_mode_label
from ..dashboard import SCOOPABLE_STAR_CLASSES
from ..destination import beacon_place_line, build_destination_readout
from ..enhanced_beacon import format_turn_directive
from ..flight_monitor import format_route_readiness
from ..fuel_estimate import format_fuel_runtime
from ..horizon_beacon import HorizonAudioBeacon
from ..i18n import pick, t
from ..line_reader import LineReader
from ..object_list import distance_text
from ..srv.bearing import level_snapshot
from ..reader_hint import ReaderHint
from ..ui import UIProvider
from .constants import drives
from .galaxy_walk_keys import WALK_TOPICS
from .monitors_flight import WARNING_FROM
from .object_tracking import OBJECT_TOPICS


class HotkeysMixin:
    """Mixin handling player-triggered keyboard hotkeys and beacon toggles."""

    def _hotkey_out_of_game_blocked(self) -> bool:
        fn = getattr(self, '_has_explicit_out_of_game_evidence', None)
        return bool(callable(fn) and fn())

    def _refresh_destination(self) -> bool:
        """Read the locked destination afresh, so a hotkey never names the previous one."""
        if isinstance(self.provider, UIProvider):
            self.provider.request_ship_state_snapshot(timeout=0.5)
            return bool(self._refresh_owner_after_blocking_call())
        return True

    def _driver_compass(self):
        """What the beacon is on while the pilot drives an SRV, or None in the ship."""
        if not drives(self._read_valid_state):
            return None
        snap = getattr(self, '_last_compass_snap', None)
        if isinstance(self.provider, UIProvider):
            snap = self.provider.latest_compass_snapshot(max_age_s=1.5) or self.provider.request_compass_snapshot(timeout=0.5)
            if not self._refresh_owner_after_blocking_call():
                return None
        return self._resolve_live_compass_snapshot(snap, allow_radar_fallback=True)

    def _driver_place_line(self, compass) -> str | None:
        """Name and distance of a target, a tracked object or the waypoint. None for everything else, which has lines of its own."""
        source = getattr(compass, 'source', None) if getattr(compass, 'active', False) else None
        if source == 'location_pointer':
            return beacon_place_line(pick('목표 지점', 'Waypoint'), None, compass.azimuth_deg, compass.side_only)
        if source not in ('radar_target', 'tracked') or not drives(self._read_valid_state):
            return None
        name, distance = compass.target_name, compass.target_distance
        if source == 'radar_target':
            found = next((o for o in self._objects_around() or () if o.is_target), None)
            name = self._target_name() or name
            distance = distance_text(found.distance_m) if found is not None else distance
        name = name or pick('표적', 'target')
        return beacon_place_line(name[:1].upper() + name[1:], distance, compass.azimuth_deg, False)

    def _resting_ground_line(self, effective) -> str | None:
        """Where the flat ground is while the beacon to it rests, which it does on the last meters."""
        line = getattr(self, '_ground_place_line', None)
        return None if line is None or (effective is not None and effective.active) else line()

    def _handle_compass_angle_hotkey(self):
        if self._hotkey_out_of_game_blocked():
            return
        snap = None
        if isinstance(self.provider, UIProvider):
            snap = self.provider.request_compass_snapshot(timeout=0.5)
            if not self._refresh_owner_after_blocking_call():
                return
            self._sync_latest_radar_from_provider(max_age_s=2.5)
            if snap is not None:
                try:
                    self._on_compass_sample(snap, from_callback=False, enqueue_speech=False)
                except TypeError:
                    self._on_compass_sample(snap)
        effective = self._resolve_live_compass_snapshot(snap, allow_radar_fallback=True)
        eff_source = getattr(effective, 'source', 'compass') if effective is not None else 'compass'
        interdicted_angle = self._read_valid_state('warning.interdicted') is True
        escape_active_angle = bool(getattr(self, '_escape_align_active', False))
        last_dec_angle = getattr(self, '_last_beacon_mode_decision', None)
        combat_mode_angle = bool(last_dec_angle is not None and getattr(last_dec_angle, 'is_combat', False))
        sol_angle = getattr(self, '_latest_enhanced_solution', None)
        if (
            effective is not None
            and effective is not snap
            and not interdicted_angle
            and not combat_mode_angle
            and eff_source not in ('radar_target', 'radar_contact', 'tracked')
            and callable(getattr(self, '_evaluate_enhanced_beacon', None))
        ):
            sol_angle = self._evaluate_enhanced_beacon(compass_snap=effective, enqueue_speech=False)
        preserve_fn_angle = getattr(self, '_should_preserve_escape_vector', None)
        if callable(preserve_fn_angle):
            star_adv_angle = getattr(self, 'star_avoidance', None)
            heat_fn_angle = getattr(self, '_fresh_heat_pct', None)
            preserve_escape_vec = preserve_fn_angle(
                interdicted_now=interdicted_angle,
                escape_active=escape_active_angle,
                combat_mode_now=combat_mode_angle,
                supercruise_now=(self._read_valid_state('flight.supercruise') is True),
                solution=sol_angle,
                overheating_now=(self._read_valid_state('warning.overheating') is True),
                scooping_now=(self._read_valid_state('flight.scooping_fuel') is True),
                heat_pct=(heat_fn_angle() if callable(heat_fn_angle) else None),
                obscured_now=bool(star_adv_angle is not None and star_adv_angle.is_obscured_armed()),
            )
        else:
            preserve_escape_vec = bool(interdicted_angle or escape_active_angle)
        if effective is None:
            sol = None
            display_snap = None
        elif preserve_escape_vec or combat_mode_angle or eff_source in ('radar_target', 'radar_contact', 'tracked'):
            sol = None
            display_snap = effective
        else:
            sol = sol_angle
            display_snap = (
                sol.guided_snapshot
                if (sol is not None and sol.guided_snapshot is not None)
                else effective
            )
        if eff_source in ('radar_target', 'radar_contact', 'tracked'):
            dest_name = effective.target_name or None
        elif eff_source in ('cargo_scoop', 'location_pointer') and effective.target_name:
            dest_name = effective.target_name
        else:
            dest_name = None  # Left Alt + D names the destination.
        lock_hint = self._radar_lock_key_hint() if eff_source == 'radar_contact' else None
        if drives(self._read_valid_state):
            sol, display_snap = None, level_snapshot(effective)
        text = format_turn_directive(
            display_snap,
            destination_name=dest_name,
            detour_active=bool(sol is not None and sol.detour_active),
            detour_kind=(sol.detour_kind if sol is not None else None),
            safe_disengage_ready=bool(sol is not None and getattr(sol, 'safe_disengage_ready', False)),
            lock_key_hint=lock_hint,
            precise=getattr(getattr(self, 'spatial_beacon', None), 'precise', False) is True,
        )
        if drives(self._read_valid_state) and eff_source == 'location_pointer':
            text = self._driver_place_line(effective) or text
        resting = self._resting_ground_line(effective)
        if resting is not None:
            text = resting
        elif display_snap is None and isinstance(self.provider, UIProvider) and self._read_valid_state('context.vehicle') == 'ship':  # without a destination there is a reading that says so
            text = pick('나침반을 지금 읽을 수 없습니다', "The compass can't be read right now")
        if callable(getattr(self, '_note_turn_countdown_manual_read', None)):
            self._note_turn_countdown_manual_read()
        msg = self.engine.make_message(text, 55, f'hud:compass_angle:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        # The on-demand read already spoke the current angle: consume the hotkey press as
        # "already whispered" and restart the whisper cooldown so the idle whisper never
        # repeats the same angle ~0.8 s later.
        self._last_whisper_mono = time.monotonic()
        try:
            _held, last_human_ns = self._human_input_probe()
        except Exception:
            last_human_ns = 0
        if last_human_ns > 0:
            self._last_whispered_input_ns = last_human_ns
        self.record('system', 'compass_angle_read', {
            'text': text,
            'snapshot': None if display_snap is None else display_snap.to_record(),
        })

    def _handle_compass_beacon_toggle(self):
        if self._hotkey_out_of_game_blocked():
            return
        self._ensure_beacon_and_align()

        enabled = self.spatial_beacon.toggle()
        self._manual_beacon_enabled = enabled
        if getattr(self, 'combat_audio', None) is not None:
            self.combat_audio.set_enabled(enabled)
        interdicted_active = self._read_valid_state('warning.interdicted') is True
        sca_active = self._read_valid_state('flight.supercruise_assist') is True
        if not enabled:
            self._seamless_beacon_auto_active = False
            self._last_beacon_mode_decision = None
            self._last_crosshair_locked = False
            if hasattr(self.spatial_beacon, 'set_combat_state'):
                self.spatial_beacon.set_combat_state(pursuit=False, yield_to_crosshair=False)
            if getattr(self, 'combat_audio', None) is not None:
                self.combat_audio.update_crosshair(None)
                self.combat_audio.update_hostiles(())
            self._scoop_auto_beacon_active = False
            self._interdiction_auto_beacon_active = False
            if callable(getattr(self, '_reset_turn_countdown', None)):
                self._reset_turn_countdown(drain_speech=True)
            if self._read_valid_state('controls.cargo_scoop') is True:
                self._scoop_auto_suppressed = True
            if interdicted_active:
                self._interdiction_auto_suppressed = True
            if callable(getattr(self, '_evaluate_enhanced_beacon', None)) and getattr(self, 'enhanced_router', None) is not None:
                self._evaluate_enhanced_beacon(enqueue_speech=False)
            elif getattr(self, 'collider_soundscape', None) is not None:
                prev_sol = getattr(self, '_latest_enhanced_solution', None)
                prev_cols = getattr(prev_sol, 'colliders', ()) if prev_sol is not None else ()
                self.collider_soundscape.update_colliders(
                    tuple(c for c in prev_cols if getattr(c, 'kind', None) != 'hazard_star')
                )
        self.compass_align.set_enabled((enabled or self._escape_align_active) and not interdicted_active)
        if hasattr(self.compass_align, 'update_context'):
            sc_now_toggle = self._read_valid_state('flight.supercruise') is True
            sol_now_toggle = getattr(self, '_latest_enhanced_solution', None)
            last_dec_t = getattr(self, '_last_beacon_mode_decision', None)
            preserve_fn_t = getattr(self, '_preserve_escape_vector_for_align', None)
            if callable(preserve_fn_t):
                preserve_t = preserve_fn_t(
                    interdicted_now=interdicted_active,
                    escape_active=bool(getattr(self, '_escape_align_active', False)),
                    combat_mode_now=bool(last_dec_t is not None and getattr(last_dec_t, 'is_combat', False)),
                    supercruise_now=sc_now_toggle,
                    solution=sol_now_toggle,
                    overheating_now=(self._read_valid_state('warning.overheating') is True),
                    scooping_now=(self._read_valid_state('flight.scooping_fuel') is True),
                )
            else:
                preserve_t = bool(interdicted_active or getattr(self, '_escape_align_active', False))
            detour_susp_t = bool(sol_now_toggle is not None and getattr(sol_now_toggle, 'detour_active', False)) and not preserve_t
            star_susp_t = bool(getattr(self, '_star_blocks_forward_path', False)) and sc_now_toggle and not preserve_t
            self.compass_align.update_context(suspended=(interdicted_active or sca_active or detour_susp_t or star_susp_t))
        if isinstance(self.provider, UIProvider):
            want_stream = (
                enabled
                or self._escape_align_active
                or self._escape_probe_active
                or self._interdiction_auto_beacon_active
            )
            self.provider.set_compass_streaming(
                want_stream,
                callback=(self._on_compass_sample if want_stream else None),
            )

        if enabled:
            self._sync_dashboard_context()
            snap = None
            if isinstance(self.provider, UIProvider):
                snap = self.provider.request_compass_snapshot(timeout=0.5)
                if not self._refresh_owner_after_blocking_call():
                    return
                self._sync_latest_radar_from_provider(max_age_s=2.5)
                if snap is not None:
                    try:
                        self._on_compass_sample(snap, from_callback=False, enqueue_speech=False)
                    except TypeError:
                        self._on_compass_sample(snap)
            effective = self._resolve_live_compass_snapshot(snap, allow_radar_fallback=True)
            if effective is not None and effective is not snap:
                try:
                    self._push_effective_compass_to_assists(effective, from_callback=False, enqueue_speech=False)
                except TypeError:
                    self._push_effective_compass_to_assists(effective)
            eff_source = getattr(effective, 'source', 'compass') if effective is not None else 'compass'
            last_dec = getattr(self, '_last_beacon_mode_decision', None)
            combat_mode_now = bool(last_dec is not None and getattr(last_dec, 'is_combat', False))
            sol_toggle = getattr(self, '_latest_enhanced_solution', None)
            preserve_fn_toggle = getattr(self, '_should_preserve_escape_vector', None)
            if callable(preserve_fn_toggle):
                star_adv_toggle = getattr(self, 'star_avoidance', None)
                heat_fn_toggle = getattr(self, '_fresh_heat_pct', None)
                preserve_escape_vec = preserve_fn_toggle(
                    interdicted_now=interdicted_active,
                    escape_active=bool(getattr(self, '_escape_align_active', False)),
                    combat_mode_now=combat_mode_now,
                    supercruise_now=(self._read_valid_state('flight.supercruise') is True),
                    solution=sol_toggle,
                    overheating_now=(self._read_valid_state('warning.overheating') is True),
                    scooping_now=(self._read_valid_state('flight.scooping_fuel') is True),
                    heat_pct=(heat_fn_toggle() if callable(heat_fn_toggle) else None),
                    obscured_now=bool(star_adv_toggle is not None and star_adv_toggle.is_obscured_armed()),
                )
            else:
                preserve_escape_vec = bool(interdicted_active or getattr(self, '_escape_align_active', False))
            if effective is None:
                sol = None
                display_snap = None
            elif preserve_escape_vec or combat_mode_now or eff_source in ('radar_target', 'radar_contact', 'tracked'):
                sol = None
                display_snap = effective
            else:
                sol = sol_toggle
                display_snap = (
                    sol.guided_snapshot
                    if (sol is not None and sol.guided_snapshot is not None)
                    else effective
                )
            if eff_source in ('radar_target', 'radar_contact', 'tracked'):
                dest_name = effective.target_name or None
            elif eff_source in ('cargo_scoop', 'location_pointer') and effective.target_name:
                dest_name = effective.target_name
            else:
                dest_name = None  # Left Alt + D names the destination.
            lock_hint = self._radar_lock_key_hint() if eff_source == 'radar_contact' else None
            if drives(self._read_valid_state):
                sol, display_snap = None, level_snapshot(effective)
            direction = format_turn_directive(
                display_snap,
                destination_name=dest_name,
                detour_active=bool(sol is not None and sol.detour_active),
                detour_kind=(sol.detour_kind if sol is not None else None),
                safe_disengage_ready=bool(sol is not None and getattr(sol, 'safe_disengage_ready', False)),
                lock_key_hint=lock_hint,
                precise=getattr(self.spatial_beacon, 'precise', False) is True,
            )
            direction = self._resting_ground_line(effective) or direction
            if callable(getattr(self, '_note_turn_countdown_manual_read', None)):
                self._note_turn_countdown_manual_read()
            if combat_mode_now:
                mode_lbl = format_beacon_mode_label(last_dec.mode)
                text = t('3D 비콘 켜짐, {mode}, {direction}', '3D beacon on, {mode}, {direction}', mode=mode_lbl, direction=direction)
            else:
                text = t('3D 나침반 비콘 켜짐, {direction}', '3D compass beacon on, {direction}', direction=direction)
            star_adv_c = getattr(self, 'star_avoidance', None)
            if not combat_mode_now and star_adv_c is not None and star_adv_c.is_obscured_armed() and not (sol is not None and sol.detour_active):
                text += pick(', 주의: 목적지가 천체에 가려 있습니다', ', warning: destination is obscured')
        elif self.spatial_beacon.status().get('backend_error'):
            self._beacon_error_announced = True
            text = pick(
                '3D 나침반 비콘 오디오를 시작할 수 없습니다.',
                'Could not start 3D compass beacon audio.',
            )
        else:
            text = pick('3D 나침반 비콘 꺼짐', '3D compass beacon off')

        self.state['spatial_beacon'] = self.spatial_beacon.status()
        self.state['compass_align'] = self.compass_align.status()
        msg = self.engine.make_message(text, 55, f'hud:compass_beacon:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'spatial_beacon_toggle', {
            'enabled': enabled,
            'text': text,
            'status': self.state['spatial_beacon'],
            'align': self.state['compass_align'],
        })

    def _handle_route_status_hotkey(self):
        if self._hotkey_out_of_game_blocked():
            return
        _val = self._read_valid_state
        if drives(_val):  # the route through the galaxy is of no use there
            self._handle_srv_route_hotkey()
            return

        fuel_cap = None
        if self.controller is not None and getattr(self.controller, '_ship_feedback', None) is not None:
            fuel_cap = getattr(self.controller._ship_feedback, '_fuel_capacity', None)

        text = format_route_readiness(
            system_name=_val('location.system'),
            fuel_main=_val('fuel.main'),
            fuel_capacity=fuel_cap,
            supercruise=(_val('flight.supercruise') is True),
            docked=(_val('vehicle.docked') is True),
            mass_locked=(_val('flight.mass_locked') is True),
            fsd_cooldown=(_val('flight.fsd_cooldown') is True),
            fsd_charging=(_val('flight.fsd_charging') is True),
            nav_route=self.engine.companion_snapshot('NavRoute'),
            scoopable_classes=SCOOPABLE_STAR_CLASSES,
            landing_gear=(_val('controls.landing_gear') is True),
            cargo_scoop=(_val('controls.cargo_scoop') is True),
            hardpoints=(_val('controls.hardpoints') is True),
        )
        fuel_burn = getattr(self, '_fuel_burn', None)
        if fuel_burn is not None and _val('vehicle.docked') is not True:
            text += format_fuel_runtime(fuel_burn.minutes_remaining())
        msg = self.engine.make_message(text, 55, f'hud:route_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'route_status_read', {'text': text})

    def _apply_ship_messages(self, snap) -> None:
        """Take in a reading made for a key. The monitor counts its warnings as said, so say the urgent ones."""
        settle = getattr(self, 'alarm_settle', None)
        if settle is not None:
            snap = settle.apply(snap, time.monotonic())
        self._last_generic_hud_message = getattr(snap, 'generic_message', None)
        docked_now = self._read_valid_state('vehicle.docked') is True
        verbosity = getattr(self.controller, 'verbosity', 'normal') if self.controller is not None else 'normal'
        alerts = self.ship_computer_monitor.update(
            snap, docked=docked_now, verbosity=verbosity, suppress_safe_disengage=True,
            suppress_flight_alarms=self._flight_alarms_off(),
        )
        by_computer = bool(getattr(self, '_docking_computer_active', False))
        urgent = sorted((a for a in alerts or () if a[1] >= WARNING_FROM and not (by_computer and a[2] == 'sc:proximity')), key=lambda a: -a[1])
        if urgent:
            text = '. '.join(dict.fromkeys(a[0] for a in urgent))
            self.deliver([self.engine.make_message(text, urgent[0][1], f'{urgent[0][2]}:{time.monotonic_ns()}', scope='status')])

    def _ship_messages_unread(self, snap, had_queued: bool) -> bool:
        """Whether the answer would rest on nothing read in the last seconds."""
        return bool(snap is None and not had_queued and isinstance(self.provider, UIProvider)
                    and self._read_valid_state('context.vehicle') == 'ship'
                    and self.provider.latest_ship_computer_snapshot(max_age_s=2.5) is None)

    def _handle_ship_messages_hotkey(self):
        if self._hotkey_out_of_game_blocked():
            return
        snap = None
        if isinstance(self.provider, UIProvider):
            snap = self.provider.request_ship_computer_snapshot(timeout=0.6)
            if not self._refresh_owner_after_blocking_call():
                return
        # Drain FIFO-queued periodic & on-demand snapshots first to preserve exact ordering.
        had_queued = not self._ship_computer_samples.empty()
        self._poll_ship_computer_monitor(suppress_speech=True)
        # If periodic monitoring was paused (e.g. from a panel), apply the fresh on-demand snapshot once.
        if snap is not None and not had_queued and not self._sc_monitor_active:
            self._apply_ship_messages(snap)
        text = self.ship_computer_monitor.format_recent_summary(unread=self._ship_messages_unread(snap, had_queued))
        msg = self.engine.make_message(text, 55, f'hud:ship_messages:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'ship_computer_messages_read', {
            'text': text,
            'faults': list(self.ship_computer_monitor.runtime_module_faults()),
            'snapshot': None if snap is None else snap.to_record(),
        })

    def _handle_objectives_hotkey(self):
        if self._hotkey_out_of_game_blocked():
            return
        snap = None
        if isinstance(self.provider, UIProvider):
            snap = self.provider.request_ship_computer_snapshot(timeout=0.6)
            if not self._refresh_owner_after_blocking_call():
                return
        had_queued = not self._ship_computer_samples.empty()
        self._poll_ship_computer_monitor(suppress_speech=True)
        if snap is not None and not had_queued and not self._sc_monitor_active:
            self._apply_ship_messages(snap)
        text = self.ship_computer_monitor.format_objectives_summary(
            snapshot=snap, unread=self._ship_messages_unread(snap, had_queued))
        msg = self.engine.make_message(text, 55, f'hud:objectives:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'objectives_read', {
            'text': text,
            'objectives': list(self.ship_computer_monitor.active_objectives()),
            'snapshot': None if snap is None else snap.to_record(),
        })

    def _handle_planetary_status_hotkey(self):
        if self._hotkey_out_of_game_blocked():
            return
        from native.scaleform.hud.orbital import format_orbital_hud

        _val = self._read_valid_state

        snap = None
        if isinstance(self.provider, UIProvider):
            snap = self.provider.request_orbital_snapshot(timeout=0.8)
            if not self._refresh_owner_after_blocking_call():
                return
            if snap is None:
                snap = self._latest_orbital_snapshot()
        body_name = _val('location.body')
        altitude_m = _val('position.altitude')
        heading_deg = _val('position.heading')
        mass_locked = _val('flight.mass_locked') is True
        supercruise, glide_mode, _leaving = self._flight_mode()
        above_orbital_cruise = bool(
            supercruise and not glide_mode and snap is not None and getattr(snap, 'active', False)
            and getattr(snap, 'pitch_deg', None) is None and getattr(snap, 'roll_deg', None) is None)
        add_scanner = getattr(self, '_with_scanner_attitude', None)
        if above_orbital_cruise and callable(add_scanner):
            snap = add_scanner(snap, supercruise)
        text = format_orbital_hud(
            snap,
            body_name=body_name if isinstance(body_name, str) else None,
            altitude_m=altitude_m if isinstance(altitude_m, (int, float)) else None,
            heading_deg=float(heading_deg) if isinstance(heading_deg, (int, float)) else None,
            mass_locked=mass_locked,
            glide_mode=glide_mode,
            supercruise=supercruise,
            above_orbital_cruise=above_orbital_cruise,
        )
        msg = self.engine.make_message(text, 55, f'hud:planetary_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'planetary_status_read', {
            'text': text,
            'snapshot': None if snap is None else snap.to_record(),
        })

    def _handle_attitude_beacon_toggle(self):
        if self._hotkey_out_of_game_blocked():
            return
        from native.scaleform.hud.orbital import format_pitch_korean, format_roll_korean

        self._horizon_beacon_enabled = not self._horizon_beacon_enabled
        if self._horizon_beacon_enabled:
            if self.horizon_beacon is None:
                self.horizon_beacon = HorizonAudioBeacon()
                self._horizon_error_announced = False
            enabled = self.horizon_beacon.set_enabled(True)
            if not enabled:
                self._horizon_beacon_enabled = False
        else:
            enabled = False
            if self.horizon_beacon is not None:
                self.horizon_beacon.set_enabled(False)

        self._sync_dashboard_context()

        if enabled:
            snap = None
            if isinstance(self.provider, UIProvider):
                snap = self.provider.request_orbital_snapshot(timeout=0.5)
                if not self._refresh_owner_after_blocking_call():
                    return
                if snap is not None and self.horizon_beacon is not None:
                    self.horizon_beacon.update_orbital(snap)
            if snap is not None and getattr(snap, 'active', False):
                p_deg = getattr(snap, 'pitch_deg', None)
                r_deg = getattr(snap, 'roll_deg', None)
                is_level = (
                    p_deg is not None
                    and r_deg is not None
                    and isinstance(p_deg, (int, float))
                    and isinstance(r_deg, (int, float))
                    and abs(p_deg) < 1.5
                    and abs(r_deg) < 1.5
                )
                if is_level:
                    detail = pick('현재 완전 수평', 'currently dead level')
                else:
                    p_txt = format_pitch_korean(p_deg)
                    r_txt = format_roll_korean(r_deg)
                    detail = ', '.join(x for x in (p_txt, r_txt) if x)
                text = (
                    t('수평 유도음 켜짐, {detail}', 'Horizon audio beacon on, {detail}', detail=detail)
                    if detail
                    else pick('수평 유도음 켜짐', 'Horizon audio beacon on')
                )
            else:
                text = pick(
                    '수평 유도음 켜짐, 행성 지평선 HUD 활성화 시 작동합니다',
                    'Horizon audio beacon on, active when planetary horizon HUD appears',
                )
        elif self.horizon_beacon is not None and self.horizon_beacon.status().get('backend_error'):
            self._horizon_error_announced = True
            text = pick(
                '수평 유도음 오디오를 시작할 수 없습니다.',
                'Could not start horizon audio beacon.',
            )
        else:
            text = pick('수평 유도음 꺼짐', 'Horizon audio beacon off')

        if self.horizon_beacon is not None:
            self.state['horizon_beacon'] = self.horizon_beacon.status()
        msg = self.engine.make_message(text, 55, f'hud:attitude_beacon:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'horizon_beacon_toggle', {
            'enabled': enabled,
            'text': text,
            'status': self.state.get('horizon_beacon'),
        })

    def _over_open_ground(self) -> bool:
        """Near a planet to land on, in normal flight and without a landing pad."""
        height = self._read_valid_state('position.altitude')
        return (
            isinstance(height, (int, float)) and getattr(self, '_status_planet_radius_m', None) is not None
            and self._read_valid_state('position.altitude_mean_radius') is not True
            and not any(self._flight_mode()[:2]) and self._docking_pad_number is None
            and not getattr(self, '_docking_granted_active', False) and not getattr(self, '_docking_pad_live', False))

    def _landing_text(self, landing_gear: bool) -> str | None:
        """The answer of Left Alt+L over open ground, or None when the game was left while waiting."""
        from native.scaleform.hud.orbital import format_landing

        snap = None
        if landing_gear and isinstance(self.provider, UIProvider):
            snap = self.provider.request_orbital_snapshot(timeout=0.8)
            if not self._refresh_owner_after_blocking_call():
                return None
        height = self._read_valid_state('position.altitude')
        if not isinstance(height, (int, float)):
            return pick('고도를 지금 읽을 수 없음', "The altitude can't be read right now")
        return format_landing(snap, altitude_m=float(height), sink_mps=self.planetary_monitor.sink_mps, landing_gear=landing_gear,
                              slope_deg=getattr(self, '_ground_slope', lambda: None)())

    def _handle_docking_status_hotkey(self) -> None:
        if self._hotkey_out_of_game_blocked():
            return
        _val = self._read_valid_state

        landing_gear_now = _val('controls.landing_gear') is True
        docked_now = _val('vehicle.docked') is True
        landed_now = _val('vehicle.landed') is True
        supercruise_now = _val('flight.supercruise') is True
        pad_snap = None
        hud_snap = None
        pad_unread = False

        # Fast-path states where a station docking pad alignment hologram cannot be active:
        # avoids triggering a cold DockingHudCtrl vtable scan (>600ms) + Scaleform HUD wait (>500ms).
        if docked_now:
            text = pick('현재 도킹 완료 상태입니다.', 'Currently docked.')
        elif landed_now:
            text = pick('현재 착륙 완료 상태입니다.', 'Currently landed.')
        elif self._over_open_ground():
            text = self._landing_text(landing_gear_now)
            if text is None:
                return
        elif supercruise_now:
            text = self.docking_monitor.format_status_summary(
                None,
                landing_gear=landing_gear_now,
                pad_number=None,
                bindings=self.bindings,
            )
        else:
            docking_expected = bool(
                getattr(self, '_docking_granted_active', False)
                or getattr(self, '_docking_pad_live', False)
                or (self._docking_pad_number is not None)
                or landing_gear_now
            )
            if isinstance(self.provider, UIProvider):
                if docking_expected:
                    pad_snap = self.provider.request_docking_snapshot(timeout=0.6)
                    if not self._refresh_owner_after_blocking_call():
                        return
                    if pad_snap is None:
                        pad_snap = self.provider.latest_docking_snapshot(max_age_s=2.0)
                    pad_unread = pad_snap is None
                    hud_snap = self.provider.request_hud_snapshot(topic='docking', timeout=0.5)
                    if not self._refresh_owner_after_blocking_call():
                        return
                    if hud_snap is None:
                        hud_snap = self.provider.latest_hud_snapshot(max_age_s=2.5, topic='docking')
                else:
                    # Non-docking normal space: skip cold native vtable scan unless HUD docking info
                    # is visible (e.g. mid-docking re-attach before Journal DockingGranted was observed).
                    pad_snap = self.provider.latest_docking_snapshot(max_age_s=2.0)
                    hud_snap = self.provider.request_hud_snapshot(topic='docking', timeout=0.35)
                    if not self._refresh_owner_after_blocking_call():
                        return
                    if hud_snap is None:
                        hud_snap = self.provider.latest_hud_snapshot(max_age_s=2.5, topic='docking')
                    hud_has_docking = bool(
                        hud_snap is not None
                        and (
                            getattr(hud_snap, 'docking_info_text', None)
                            or getattr(hud_snap, 'docking_speed_text', None)
                        )
                    )
                    if pad_snap is None and hud_has_docking:
                        pad_snap = self.provider.request_docking_snapshot(timeout=0.5)
                        if not self._refresh_owner_after_blocking_call():
                            return
                        if pad_snap is None:
                            pad_snap = self.provider.latest_docking_snapshot(max_age_s=2.0)
            text = self.docking_monitor.format_status_summary(
                pad_snap,
                docking_info_text=(getattr(hud_snap, 'docking_info_text', None) if hud_snap is not None else None),
                docking_speed_text=(getattr(hud_snap, 'docking_speed_text', None) if hud_snap is not None else None),
                landing_gear=landing_gear_now,
                pad_number=self._docking_pad_number,
                bindings=self.bindings,
                unread=pad_unread,
            )
        msg = self.engine.make_message(text, 55, f'hud:docking_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'docking_status_read', {
            'text': text,
            'pad_number': self._docking_pad_number,
            'snapshot': None if pad_snap is None else pad_snap.to_record(),
        })

    def _handle_radar_status_hotkey(self) -> None:
        if self._hotkey_out_of_game_blocked():
            return
        if self.engine is None:
            return
        snap = (
            self.provider.latest_radar_snapshot(max_age_s=2.5)
            if isinstance(self.provider, UIProvider)
            else None
        )
        star_adv = getattr(self, 'star_avoidance', None)
        near_planet_rad = bool(
            getattr(self, '_orbital_monitor_active', False)
            or getattr(self, '_orbital_hud_live', False)
            or self._read_valid_state('position.altitude') is not None
        )
        hud_tname, hud_tdist = self._fresh_hud_target_meta(max_age_s=3.5)
        text = (
            star_adv.format_radar_summary(
                snap,
                body_is_planet=near_planet_rad,
                target_name=hud_tname,
                target_distance=hud_tdist,
                unread=bool(getattr(self, '_radar_monitor_active', False)),  # it rests in panels, when docked and outside the ship
            )
            if star_adv is not None
            else pick('현재 3D 레이더가 비활성 상태입니다', '3D radar is currently inactive')
        )
        msg = self.engine.make_message(text, 55, f'hud:radar_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'radar_status_read', {
            'text': text,
            'radar': snap.to_record() if snap is not None else None,
        })

    def _handle_star_status_hotkey(self) -> None:
        if self._hotkey_out_of_game_blocked() or self.engine is None:
            return
        from ..radar_readouts import build_star_status_readout

        text, snap = build_star_status_readout(self, max_age_s=2.5)
        msg = self.engine.make_message(text, 55, f'hud:star_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'star_status_read', {
            'text': text,
            'radar': snap.to_record() if snap is not None else None,
        })

    def _handle_hostile_status_hotkey(self) -> None:
        if self._hotkey_out_of_game_blocked() or self.engine is None:
            return
        from ..radar_readouts import build_hostile_status_readout

        text, snap = build_hostile_status_readout(self, max_age_s=2.5)
        msg = self.engine.make_message(text, 55, f'hud:hostile_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'hostile_status_read', {
            'text': text,
            'radar': snap.to_record() if snap is not None else None,
        })

    def _handle_combat_status_hotkey(self) -> None:
        if self._hotkey_out_of_game_blocked():
            return
        _val = self._read_valid_state

        docked_now = _val('vehicle.docked') is True
        supercruise_now = _val('flight.supercruise') is True
        hardpoints_raw = _val('controls.hardpoints')
        hardpoints_now = hardpoints_raw if isinstance(hardpoints_raw, bool) else None
        analysis_raw = _val('controls.hud_analysis_mode')
        analysis_mode_now = analysis_raw if isinstance(analysis_raw, bool) else None
        fire_group_raw = _val('controls.fire_group')
        fire_group_now = fire_group_raw if type(fire_group_raw) is int else None

        combat_snap = None
        hud_snap = None
        if not docked_now and isinstance(self.provider, UIProvider):
            if not supercruise_now:
                combat_snap = self.provider.request_combat_snapshot(timeout=0.6)
                if not self._refresh_owner_after_blocking_call():
                    return
                if combat_snap is None:
                    combat_snap = self.provider.latest_combat_snapshot(max_age_s=2.5)
            hud_snap = self.provider.request_hud_snapshot(topic='combat', timeout=0.6)
            if not self._refresh_owner_after_blocking_call():
                return
            if hud_snap is None:
                hud_snap = self.provider.latest_hud_snapshot(max_age_s=2.5, topic='combat')
        text = self.combat_survival_monitor.format_combat_summary(
            combat_snap=combat_snap,
            hud_snap=hud_snap,
            docked=docked_now,
            hardpoints=hardpoints_now,
            analysis_mode=analysis_mode_now,
            fire_group=fire_group_now,
            supercruise=supercruise_now,
            bindings=self.bindings,
        )
        msg = self.engine.make_message(text, 55, f'hud:combat_status:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'combat_status_read', {
            'text': text,
            'docked': docked_now,
            'supercruise': supercruise_now,
            'hardpoints': hardpoints_now,
            'analysis_mode': analysis_mode_now,
            'fire_group': fire_group_now,
            'has_combat_snap': combat_snap is not None,
            'has_hud_snap': hud_snap is not None,
        })

    def _sync_line_reader(self) -> LineReader:
        """Point the line reader at what this screen offers, and claim its keys only while there is something."""
        reader = getattr(self, '_line_reader', None)
        if reader is None:
            reader = self._line_reader = LineReader()
        text = self.provider.current_reader_lines() if isinstance(self.provider, UIProvider) else None
        active = reader.set_text(text)
        if self.dashboard_gate is not None:
            self.dashboard_gate.configure(line_reader_active=active)
        return reader

    def _reader_place(self) -> tuple | None:
        return self.provider.reader_place() if isinstance(self.provider, UIProvider) else None

    def _reader_hints(self) -> ReaderHint:
        hints = getattr(self, '_reader_hint', None)
        if hints is None:
            hints = self._reader_hint = ReaderHint(Path(getattr(self, 'project', '.')) / 'runtime' / 'reader-hints.json')
        return hints

    def _offer_reader_hint(self, reader: LineReader) -> None:
        """Say that there is more to read once the player rests here. It waits for the line before it, and any key ends it."""
        place = self._reader_place()
        if (getattr(getattr(self, 'controller', None), 'verbosity', 'normal') == 'quiet' or self._hotkey_out_of_game_blocked()
                or not self._is_game_foreground() or getattr(self, '_nav_muted', False)):
            place = None
        presses = getattr(getattr(getattr(self, 'input_observer', None), 'gate', None), 'keydown_press_seq', None)
        text = self._reader_hints().offer(place, reader.count, presses() if callable(presses) else None, time.monotonic())
        if text is not None:
            self.deliver([self.engine.make_message(text, INFO, 'system:reader_hint', scope='status')])
            self.record('system', 'reader_hint', {'screen': place[0]})

    def _handle_line_reader_hotkey(self, step: int) -> None:
        text = self._sync_line_reader().move(step)
        if text is None:
            return
        place = self._reader_place()
        self._reader_hints().used(place[0] if place else None)
        self.deliver([self.engine.make_message(text, 55, f'hud:line_reader:{time.monotonic_ns()}', scope='hud_query')])
        self.record('system', 'details_line_read', {'step': step, 'text': text})

    def _handle_hud_hotkey(self, topic: str):
        if self._hotkey_out_of_game_blocked():
            return
        if topic in ('line_next', 'line_previous'):
            self._handle_line_reader_hotkey(1 if topic == 'line_next' else -1)
            return
        if topic in OBJECT_TOPICS:
            self._handle_object_hotkey(topic)
            return
        if topic.startswith('nav:'):
            self._handle_nav_search_hotkey(topic.partition(':')[2])
            return
        if topic in WALK_TOPICS:
            self._handle_walk_hotkey(topic)
            return
        if topic == 'compass_beacon':
            self._handle_compass_beacon_toggle()
            return
        if topic == 'flat_ground':
            if self._read_valid_state('context.vehicle') == 'srv':
                if not self._hotkey_out_of_game_blocked():
                    self._handle_srv_shot_hotkey()
            else:
                self._handle_flat_ground_hotkey()
            return
        if topic == 'beacon_switch':
            self._handle_beacon_switch_hotkey()
            return
        if topic == 'compass_angle':
            self._handle_compass_angle_hotkey()
            return
        if topic == 'route_status':
            self._handle_route_status_hotkey()
            return
        if topic == 'ship_messages':
            self._handle_ship_messages_hotkey()
            return
        if topic == 'objectives':
            self._handle_objectives_hotkey()
            return
        if topic == 'planetary_status':
            self._handle_planetary_status_hotkey()
            return
        if topic == 'attitude_beacon':
            self._handle_attitude_beacon_toggle()
            return
        if topic == 'docking_status':
            self._handle_docking_status_hotkey()
            return
        if topic == 'combat_status':
            self._handle_combat_status_hotkey()
            return
        if topic == 'radar_status':
            self._handle_radar_status_hotkey()
            return
        if topic == 'star_status':
            self._handle_star_status_hotkey()
            return
        if topic == 'hostile_status':
            self._handle_hostile_status_hotkey()
            return
        from native.scaleform.hud.telemetry_format import format_hud_telemetry

        _recent_value = self._read_valid_state

        dest_fallback = _recent_value('navigation.destination')
        if not isinstance(dest_fallback, str) or not dest_fallback.strip():
            dest_fallback = None
        docked = _recent_value('vehicle.docked') is True
        supercruise = _recent_value('flight.supercruise') is True

        if topic == 'distance' and not self._refresh_destination():
            return
        req_topic = topic
        if topic == 'distance':
            req_topic = 'summary' if supercruise else 'destination'
        snap = None
        if isinstance(self.provider, UIProvider):
            snap = self.provider.request_hud_snapshot(topic=req_topic, timeout=0.8)
            if not self._refresh_owner_after_blocking_call():
                return
        if self.dashboard is not None:
            self.dashboard.set_hud_snapshot(snap)

        flight_mon = getattr(self, 'flight_monitor', None)
        receding = bool(getattr(flight_mon, 'supercruise_receding', False))
        if topic == 'distance' and (driver_line := self._driver_place_line(self._driver_compass())) is not None:
            text = driver_line
        elif topic == 'distance' and (ground_line := self._ground_place_line()) is not None:
            text = ground_line
        elif topic == 'distance':
            text = build_destination_readout(self, snap, supercruise=supercruise, receding=receding)
        else:
            text = format_hud_telemetry(
                snap,
                topic,
                destination_fallback=dest_fallback,
                docked=docked,
                supercruise=supercruise,
                receding=receding,
                shields_up=_recent_value('vehicle.shields_up'),
            )
        sc_mon = getattr(self, 'ship_computer_monitor', None)
        if topic in ('speed', 'summary') and not docked and sc_mon is not None and sc_mon.proximity_active():
            text = f"{text}, {pick('근접 경고 중', 'proximity warning')}"
        msg = self.engine.make_message(text, 55, f'hud:{topic}:{time.monotonic_ns()}', scope='hud_query')
        self.deliver([msg])
        self.record('system', 'hud_telemetry_read', {
            'topic': topic,
            'text': text,
            'snapshot': None if snap is None else snap.to_record(),
        })
