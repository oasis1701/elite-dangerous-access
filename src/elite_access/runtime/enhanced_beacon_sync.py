"""Thread-safe Enhanced 3D Beacon routing, collider soundscape, and turn countdown mixin."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import is_dataclass, replace
import math
import threading
import time
from typing import Any

from ..destination import same_place
from ..enhanced_beacon import (
    ColliderSoundscapeEngine,
    GuidedBeaconSolution,
    PlanetFacts,
    apply_planet_step,
    ship_angular_speed_deg_s,
)
from ..enhanced_beacon.planet_guide import AROUND, AWAY, GATE, IN_THE_WAY_RADII, STAR_ROOM, Body, Station, body_in_the_way
from ..enhanced_beacon.ring_guide import Ring
from ..flight_monitor import parse_distance_km
from ..i18n import pick
from ..scoop_target_filter import ScoopTargetFilter, fresh_scoop_reference, is_scoop_reading
from ..ui import UIProvider
from .radar_compass import in_hyperspace

SCANNER_PICTURE_S = 2.5  # how long the last picture of the scanner counts
SAY_BLIND_S = 4.0  # our own choice, as for a tracked object
# Our own choices for the planet that the game itself says is nearest in supercruise
NEAR_BODY_S = 3.0  # how long a reading of it counts
NEAR_BODY_RADII = IN_THE_WAY_RADII  # farther away it is a small dot
NO_GROUND_RADIUS_M = 20_000_000.0  # no planet of this size has a ground to land on
# KNOWN LIMIT: the game keeps ships much farther away from white dwarfs and neutron stars than their size says, and nobody has
# measured how far. The older detour, which guesses from the scanner, still leads there. The limit is our own choice.
SMALLEST_STAR_M = 20_000_000.0
BODIES_HELD_S = 3.0  # one missed reading of the bodies must not hand the way to another one
DISTANCE_GAP_S = 2.0  # our own choice: readings farther apart than this say nothing about how the distance changes
STATION_FITS = math.cos(math.radians(10.0))  # our own choice: how far a station may be from where the compass points, as the ship may be turning
STAR_BESIDE = math.cos(math.radians(10.0))  # our own choice: a planet this close to a star's direction may be mistaken for it
PLANET_LOST_S = 8.0  # how long the beacon waits for a new reading, for example after the pilot was in another window
ENTRY_QUIET_S = 3.5  # at most this long after the ship entered supercruise, until the first reading of what is beside it
BALL_MOVED = math.cos(math.radians(25.0))  # our own choice of how far a ball can move on the scanner between two readings
BODY_NUMBER_SHIFT = 55  # below it is the number of the star system
FAR_FROM_PLANET_KM = 100.0  # our own choice: no port to land at is this far away in normal space


class EnhancedBeaconSyncMixin:
    """Mixin coordinating EnhancedBeaconRouter, ColliderSoundscapeEngine, and TurnCountdownMonitor."""

    def _ensure_collider_soundscape_locked(self) -> ColliderSoundscapeEngine | None:
        """Create or return ColliderSoundscapeEngine. Caller must hold ``_enhanced_lock``."""
        stop_ev = getattr(self, 'stop', None)
        if stop_ev is not None and stop_ev.is_set():
            return None
        if not getattr(self, '_proximity_audio_enabled', True):
            return None
        snd = getattr(self, 'collider_soundscape', None)
        if snd is None:
            snd = ColliderSoundscapeEngine(enabled=True)
            self.collider_soundscape = snd
        return snd

    def _ensure_collider_soundscape(self) -> ColliderSoundscapeEngine | None:
        enh_lock = getattr(self, '_enhanced_lock', None)
        if enh_lock is not None:
            with enh_lock:
                return self._ensure_collider_soundscape_locked()
        return self._ensure_collider_soundscape_locked()

    def _play_collider_impact(self, *, intensity: float = 1.0) -> None:
        if not getattr(self, '_proximity_audio_enabled', True):
            return
        if getattr(self, 'engine', None) is None:
            return
        ctx = self._snapshot_enhanced_context(from_callback=False)
        in_game_now = bool(ctx.get('in_game', True))
        docked_now = bool(ctx['docked'])
        supercruise_now = bool(ctx['supercruise'])
        docking_comp_now = bool(ctx.get('docking_computer', False))
        gui_focus_now = ctx['gui_focus']
        dash_open_now = bool(ctx['dash_open'])
        is_fg_now = bool(ctx['is_fg'])
        cockpit_clear = (
            in_game_now
            and not docked_now
            and gui_focus_now in (None, 0)
            and not dash_open_now
            and is_fg_now
        )
        if not cockpit_clear or (docking_comp_now and not supercruise_now):
            return
        enh_lock = getattr(self, '_enhanced_lock', None)
        if enh_lock is not None:
            with enh_lock:
                snd = self._ensure_collider_soundscape_locked()
                if snd is None:
                    return
                sol = getattr(self, '_latest_enhanced_solution', None)
                pos = sol.primary_collider_position if sol is not None else None
        else:
            snd = self._ensure_collider_soundscape_locked()
            if snd is None:
                return
            sol = getattr(self, '_latest_enhanced_solution', None)
            pos = sol.primary_collider_position if sol is not None else None
        snd.update_context(
            docked=docked_now,
            gui_focus=gui_focus_now,
            dashboard_open=dash_open_now,
            foreground=is_fg_now,
        )
        snd.play_impact(pos, intensity=intensity)

    def _beacon_points_at_ship(self, compass: Any) -> bool:
        """True when the beacon guides to a ship on radar, so spoken angles would only talk over a fight."""
        source = getattr(compass, 'source', None)
        if source == 'radar_contact':  # the beacon picks only ships by itself
            return True
        flags = getattr(self, '_radar_combat_flags', None)
        return source == 'radar_target' and callable(flags) and bool(flags()[2])

    def _note_turn_countdown_manual_read(self) -> None:
        enh_lock = getattr(self, '_enhanced_lock', None)
        countdown = getattr(self, 'turn_countdown', None)
        if countdown is None:
            return
        if enh_lock is not None:
            with enh_lock:
                countdown.note_manual_read()
        else:
            countdown.note_manual_read()

    def _reset_turn_countdown(self, *, drain_speech: bool = False) -> None:
        enh_lock = getattr(self, '_enhanced_lock', None)
        countdown = getattr(self, 'turn_countdown', None)
        if enh_lock is not None:
            with enh_lock:
                if countdown is not None:
                    countdown.reset()
        elif countdown is not None:
            countdown.reset()
        if drain_speech:
            q = getattr(self, '_enhanced_speech_queue', None)
            if q is not None:
                self._drain_queue(q)

    def _forget_scoop_canister(self) -> None:
        """Stop ignoring obstacles that fit the last canister. The beacon reads this on another thread."""
        stored = getattr(self, '_latest_scoop_reference', None)
        if (
            getattr(self, '_scoop_filter_beacon', None) is None
            and getattr(self, '_scoop_filter_alerts', None) is None
            and getattr(self, '_scoop_filter_computer', None) is None
            and not is_scoop_reading(stored[0] if stored else None)
        ):
            return
        with getattr(self, '_enhanced_lock', None) or nullcontext():
            self._latest_scoop_reference = None
            self._scoop_filter_beacon = self._scoop_filter_alerts = self._scoop_filter_computer = None

    def _reset_enhanced_beacon_state(
        self,
        *,
        close_soundscape: bool = False,
        clear_seamless: bool = False,
        keep_jump_arrival: bool = False,
    ) -> None:
        enh_lock = getattr(self, '_enhanced_lock', None)
        snd_to_close: ColliderSoundscapeEngine | None = None
        should_disable_auto = False

        def _do_reset() -> None:
            nonlocal snd_to_close, should_disable_auto
            snd = getattr(self, 'collider_soundscape', None)
            if close_soundscape:
                if snd is not None:
                    snd_to_close = snd
                    self.collider_soundscape = None
            else:
                if snd is not None:
                    snd.update_colliders(())
                sb = getattr(self, 'spatial_beacon', None)
                if sb is not None:
                    sb.set_duck_scale(1.0)

            router = getattr(self, 'enhanced_router', None)
            if router is not None:
                router.reset()
            guide = getattr(self, 'planet_guide', None)
            if guide is not None:
                guide.reset()
            self._planet_stage = None
            self._planet_guiding = False
            self._planet_texts = []
            countdown = getattr(self, 'turn_countdown', None)
            if countdown is not None:
                countdown.reset()
            self._latest_enhanced_solution = None
            self._latest_raw_compass_snap = self._latest_scoop_reference = None
            self._scoop_filter_beacon = self._scoop_filter_alerts = self._scoop_filter_computer = None
            self._latest_collision_snap = None
            self._latest_collision_snap_mono = 0.0
            self._latest_radar_snap = None
            self._latest_radar_snap_mono = 0.0
            self._last_scanner_picture = None
            self._last_sc_impact_mono = -1e9
            if not keep_jump_arrival:
                self._last_fsd_jump_arrival_mono = -1e9
            if close_soundscape:
                self._latest_hud_speed_text = None
                self._prev_collision_impact_state = 0
                self._cached_enhanced_ctx = None
            if close_soundscape or clear_seamless:
                was_auto = bool(getattr(self, '_seamless_beacon_auto_active', False))
                self._seamless_beacon_auto_active = False
                if clear_seamless and not close_soundscape and was_auto:
                    should_disable_auto = True

        if enh_lock is not None:
            with enh_lock:
                _do_reset()
        else:
            _do_reset()

        if snd_to_close is not None:
            try:
                snd_to_close.close()
            except Exception:
                pass
        if should_disable_auto and not getattr(self, '_manual_beacon_enabled', False):
            self._last_beacon_mode_decision = None
            self._last_crosshair_locked = False
            combat_audio = getattr(self, 'combat_audio', None)
            if combat_audio is not None:
                combat_audio.set_enabled(False)
                combat_audio.update_crosshair(None)
                combat_audio.update_hostiles(())
            if (
                not getattr(self, '_scoop_auto_beacon_active', False)
                and not getattr(self, '_interdiction_auto_beacon_active', False)
            ):
                sb = getattr(self, 'spatial_beacon', None)
                if sb is not None:
                    if hasattr(sb, 'set_combat_state'):
                        sb.set_combat_state(pursuit=False, yield_to_crosshair=False)
                    if sb.enabled:
                        sb.set_enabled(False)
                ca = getattr(self, 'compass_align', None)
                if ca is not None and not getattr(self, '_escape_align_active', False):
                    ca.set_enabled(False)
                prov = getattr(self, 'provider', None)
                if (
                    isinstance(prov, UIProvider)
                    and not getattr(self, '_escape_align_active', False)
                    and not getattr(self, '_escape_probe_active', False)
                ):
                    prov.set_compass_streaming(False, callback=None)
        q = getattr(self, '_enhanced_speech_queue', None)
        if q is not None:
            self._drain_queue(q)

    def _activate_seamless_beacon(self) -> bool:
        """Auto-enable Enhanced 3D Beacon right after seamless post-jump dethrottle."""
        self._ensure_beacon_and_align()
        sb = getattr(self, 'spatial_beacon', None)
        if sb is None:
            return False
        if not sb.enabled:
            sb.set_enabled(True)
        if not sb.enabled or sb.status().get('backend_error'):
            self._seamless_beacon_auto_active = False
            return False
        self._seamless_beacon_auto_active = True
        combat_audio = getattr(self, 'combat_audio', None)
        if combat_audio is not None:
            combat_audio.set_enabled(True)
        ca = getattr(self, 'compass_align', None)
        if ca is not None:
            ca.set_enabled(True)
        prov = getattr(self, 'provider', None)
        if isinstance(prov, UIProvider):
            prov.set_compass_streaming(True, callback=self._on_compass_sample)
        self._last_dashboard_sync_key = None
        self._sync_dashboard_context()
        if getattr(self, 'enhanced_router', None) is not None:
            sync_rad = getattr(self, '_sync_latest_radar_from_provider', None)
            if callable(sync_rad):
                sync_rad(max_age_s=2.5)
            eval_fn = getattr(self, '_evaluate_enhanced_beacon', None)
            if callable(eval_fn):
                eval_fn(enqueue_speech=False)
        return True

    def _should_preserve_escape_vector(
        self,
        *,
        interdicted_now: bool,
        escape_active: bool,
        combat_mode_now: bool = False,
        supercruise_now: bool = False,
        solution: Any | None = None,
        overheating_now: bool = False,
        scooping_now: bool = False,
        heat_pct: float | None = None,
        obscured_now: bool = False,
    ) -> bool:
        """Return True when raw Escape Vector / combat target must bypass star detour."""
        if interdicted_now or combat_mode_now:
            return True
        if not escape_active:
            return False
        is_jump_align = bool(getattr(self, '_escape_align_is_jump', False))
        hot_hazard = bool(
            overheating_now
            or scooping_now
            or obscured_now
            or (
                not isinstance(heat_pct, bool)
                and isinstance(heat_pct, (int, float))
                and math.isfinite(heat_pct)
                and float(heat_pct) >= 68.0
            )
        )
        if (
            is_jump_align
            and supercruise_now
            and solution is not None
            and bool(getattr(solution, 'detour_active', False))
            and getattr(solution, 'detour_kind', None) == 'hazard_star'
            and hot_hazard
        ):
            return False
        return True

    def _snapshot_enhanced_context(self, *, from_callback: bool = False) -> dict[str, Any]:
        owner_tid = getattr(self, '_owner_thread_id', None)
        is_bg = from_callback or (owner_tid is not None and threading.get_ident() != owner_tid)
        if is_bg:
            cached = getattr(self, '_cached_enhanced_ctx', None)
            if isinstance(cached, dict):
                return cached
            return {
                'in_game': False,
                'docked': False,
                'supercruise': False,
                'glide': False,
                'overheating': False,
                'scooping': False,
                'interdicted': False,
                'docking_computer': False,
                'supercruise_assist': False,
                'gui_focus': 0,
                'dash_open': False,
                'is_fg': True,
                'body_name': None,
                'dest_name': None,
                'near_planet': False,
                'approach_bid': None,
                'dest_bid': None,
                'verbosity': 'normal',
                'post_jump_active': False,
            }

        _val = self._read_valid_state
        docked_now = _val('vehicle.docked') is True
        supercruise_now, glide_now, _leaving = self._flight_mode()
        overheating_now = _val('warning.overheating') is True
        scooping_now = _val('flight.scooping_fuel') is True
        interdicted_now = _val('warning.interdicted') is True
        sca_now = _val('flight.supercruise_assist') is True
        gui_val = _val('navigation.gui_focus')
        gui_focus_now = gui_val if type(gui_val) is int else None
        dash_gate = getattr(self, 'dashboard_gate', None)
        dash_open_now = bool(dash_gate is not None and dash_gate.is_open)
        is_fg_now = self._is_game_foreground()
        body_name_now = _val('location.body')
        dest_name_now = _val('navigation.destination')
        near_planet_now = bool(
            getattr(self, '_orbital_monitor_active', False)
            or getattr(self, '_orbital_hud_live', False)
            or _val('position.altitude') is not None
        )
        ctrl = getattr(self, 'controller', None)
        pja = getattr(self, 'post_jump_avoidance', None)
        in_game_fn = getattr(self, '_is_in_game_cockpit', None)
        vehicle_val = _val('context.vehicle')
        in_game_now = (
            (bool(in_game_fn()) and vehicle_val != 'on_foot')
            if callable(in_game_fn)
            else (vehicle_val in ('ship', 'srv', 'fighter'))
        )
        ctx = {
            'in_game': in_game_now,
            'docked': docked_now,
            'supercruise': supercruise_now,
            'glide': glide_now,
            'overheating': overheating_now,
            'scooping': scooping_now,
            'interdicted': interdicted_now,
            'docking_computer': bool(getattr(self, '_docking_computer_active', False)),
            'supercruise_assist': sca_now,
            'gui_focus': gui_focus_now,
            'dash_open': dash_open_now,
            'is_fg': is_fg_now,
            'body_name': body_name_now,
            'dest_name': dest_name_now,
            'near_planet': near_planet_now,
            'approach_bid': getattr(self, '_current_approach_body_id', None),
            'dest_bid': getattr(self, '_status_dest_body_id', None),
            'verbosity': getattr(ctrl, 'verbosity', 'normal') if ctrl is not None else 'normal',
            'post_jump_active': bool(pja is not None and pja.active),
            'planet': self._read_body_facts(scooping_now, body_name_now) if supercruise_now else None,
            'bodies_checked': supercruise_now and bool(getattr(self, '_bodies_checked', False)),
            'close_planet': supercruise_now and self._close_planet() is not None,
            # Low over a planet in normal space: is the destination somewhere else? None when nobody knows.
            'leaving_planet': self._destination_far_away() if (
                _val('position.altitude') is not None and not supercruise_now and not glide_now) else False,
        }
        self._cached_enhanced_ctx = ctx
        return ctx

    def _destination_far_away(self) -> bool | None:
        """True when the destination is not at this place on the planet. Close to the ground the compass may then point
        straight into it, and the steering would push the nose down. Only for the owner's thread."""
        provider = getattr(self, 'provider', None)
        latest = getattr(provider, 'latest_hud_snapshot', None)
        hud = (latest(max_age_s=2.5, topic='summary') or latest(max_age_s=2.5, topic='distance')) if callable(latest) else None
        distance_km = parse_distance_km(getattr(hud, 'cruise_distance', None))
        now = time.monotonic()
        if distance_km is not None:
            self._destination_far = (now, distance_km > FAR_FROM_PLANET_KM)
        seen_at, far = getattr(self, '_destination_far', (-1e9, None))
        return far if now - seen_at <= 30.0 else None

    @staticmethod
    def _bodies_seen(objects: Any) -> tuple[Body, ...]:
        """The stars, planets and moons in the list of objects, with their real sizes."""
        return tuple(
            Body(o.key[1] >> BODY_NUMBER_SHIFT, o.name, o.radius_m, o.distance_m, (o.unit_ruf[0], o.unit_ruf[2], o.unit_ruf[1]), o.kind == 'star',
                 tuple(Ring(r.number >> BODY_NUMBER_SHIFT, r.name, r.inner_m, r.outer_m, (r.normal_ruf[0], r.normal_ruf[2], r.normal_ruf[1]),
                            (r.axis_ruf[0], r.axis_ruf[2], r.axis_ruf[1])) for r in getattr(o, 'rings', ())),
                 stations=tuple(Station(s.number >> BODY_NUMBER_SHIFT, s.name, s.distance_m, (s.unit_ruf[0], s.unit_ruf[2], s.unit_ruf[1]))
                                for s in getattr(o, 'stations', ())))
            for o in objects or ()
            if o.key[0] == 'body' and getattr(o, 'radius_m', None) is not None and o.unit_ruf is not None)

    def _distance_when(self, shown_m: float, target: Any, read_at: Any, when: float) -> float:
        """The distance to the destination at the moment the planets were read. Only for the owner's thread.

        The two readings are up to 0.8 seconds apart. On 2026-12-28 the ship came closer by 40 megameters a second, and the mod
        put a station so far from its place that the ring around it seemed to be in the way."""
        if not isinstance(read_at, (int, float)):
            return shown_m
        seen = getattr(self, '_distances_read', ())
        if not seen or seen[-1][0] is not target:
            seen = self._distances_read = (*seen[-1:], (target, float(read_at), shown_m))
        if len(seen) < 2 or getattr(seen[0][0], 'target_name', None) != getattr(target, 'target_name', None):
            return shown_m
        (_old, before, was_m), (_new, at, is_m) = seen
        if not 0.05 <= at - before <= DISTANCE_GAP_S or abs(when - at) > DISTANCE_GAP_S:
            return shown_m
        moved = (is_m - was_m) / (at - before) * (when - at)
        return shown_m + max(-0.5 * shown_m, min(0.5 * shown_m, moved))

    @staticmethod
    def _station_of(bodies: tuple[Body, ...], name: str | None, number: Any, shown_m: float, compass: Any) -> Station | None:
        """The destination among the stations of this system. It has to fit the distance on the display and the game's compass,
        because a station in another system can have the same name or number."""
        def same(s: Station) -> bool:
            return bool(name and s.name) and s.name.strip().casefold() == name.casefold()
        near = [s for b in bodies for s in b.stations if 0.5 * shown_m <= s.distance_m <= 2.0 * shown_m
                and sum(p * q for p, q in zip(s.direction, compass.vector)) >= STATION_FITS]
        return next((s for s in near if same(s)), None) or next((s for s in near if s.number == number and not (name and s.name)), None)

    def _bodies_now(self, objects: Any, now: float, store: str) -> tuple[Body, ...]:
        """The bodies, or those of a moment ago when this reading has none. Each thread has a ``store`` of its own."""
        bodies = self._bodies_seen(objects)
        if bodies:
            setattr(self, store, (now, bodies))
            return bodies
        then, last = getattr(self, store, (-1e9, ()))
        return last if now - then <= BODIES_HELD_S else ()

    def _read_body_facts(self, scooping: bool, body_name: Any) -> PlanetFacts | None:
        """The star, planet or moon that matters for the way to the destination. Only for the owner's thread.

        The body nearest to the ship is not always the one in the way. On 2026-12-26 a moon was the nearest one for 40 seconds
        while the ship flew towards the planet that hid Aldrich Station. So everything on the scanner is looked at first."""
        self._bodies_checked = False
        nearest = lambda: self._read_star_facts(scooping) or self._read_planet_facts(body_name)
        around = getattr(self, '_objects_around', None)
        objects = around() if callable(around) else None
        bodies = self._bodies_now(objects, time.monotonic(), '_bodies_held_for_facts')
        compass = getattr(self, '_latest_raw_compass_snap', None)
        provider = getattr(self, 'provider', None)
        latest = getattr(provider, 'latest_hud_snapshot', None)
        hud = (latest(max_age_s=2.5, topic='summary') or latest(max_age_s=2.5, topic='distance')) if callable(latest) else None
        distance_km = parse_distance_km(getattr(hud, 'cruise_distance', None))
        if (not bodies or distance_km is None or not getattr(compass, 'active', False)
                or getattr(compass, 'source', 'compass') != 'compass'):
            return nearest()
        recent_name = getattr(self, '_recent_destination_name', None)
        name = getattr(hud, 'cruise_name', None) or (recent_name() if callable(recent_name) else None)
        name = name.strip() if isinstance(name, str) and name.strip() else None
        same = lambda a, b: isinstance(a, str) and isinstance(b, str) and a.strip().casefold() == b.strip().casefold()
        dest, shown_m = getattr(self, '_status_dest_body_id', None), distance_km * 1000.0
        targeted = getattr(getattr(self, '_latest_ship_state_snapshot', lambda: None)(), 'nav_target', None)
        exact_m = getattr(targeted, 'best_distance_m', None)  # the display rounds to 1.5 megameters from far away
        if isinstance(exact_m, (int, float)) and abs(exact_m - shown_m) <= max(0.03 * shown_m, 3.1e6 if shown_m > 2.9e7 else 0.0):
            shown_m = self._distance_when(float(exact_m), targeted, getattr(self._latest_ship_state_snapshot(), 'captured_mono', None),
                                          float(getattr(self, '_latest_radar_snap_mono', 0.0) or 0.0))
        towards = tuple(compass.vector)
        station = self._station_of(bodies, name, dest, shown_m, compass)
        if station is not None:  # read together with the planets, so nothing has moved in between
            shown_m, towards = station.distance_m, station.direction

        def is_goal(b: Body) -> bool:
            """By name, or by number and distance, because an unscanned planet can be shown under another name. A port has the number too."""
            rounding = max(0.01 * b.distance_m, 1.6e6 if b.distance_m > 2.9e7 else 0.0)  # the display says 0.16Ls
            return same(b.name, name) or (dest == b.number and abs(b.distance_m - shown_m) <= rounding)

        # The destination itself is never in the way, but its rings can be. A star may be left to the older detour.
        bodies = tuple(
            replace(b, is_goal=is_goal(b), rings=tuple(r for r in b.rings if not same(r.name, name)))
            for b in bodies if (b.rings or not is_goal(b)) and (not b.star or self._star_is_ours(b, scooping)))
        self._bodies_checked = True
        last = getattr(getattr(self, 'planet_guide', None), 'body', None)
        found = body_in_the_way(bodies, towards, shown_m, last)
        height = self._read_valid_state('position.altitude')
        landable = next((b for b in bodies if same(b.name, body_name)), None) if (
            getattr(self, '_status_planet_radius_m', None) is not None and isinstance(height, (int, float))) else None
        if found is None and landable is None:  # stay with the last one until something else matters, so that "Path clear" is said
            found = next((b for b in bodies if b.number == last and b.matters), None)
        if found is None and landable is not None and landable.is_goal and landable.number == last:
            found = landable  # the planet itself is the destination, and only its rings were in the way
        if found is None or (landable is not None and found.number == landable.number and not found.is_goal):
            facts = nearest()  # close to a planet to land on, the game gives the height above its ground
            same_one = next((b for b in bodies if facts is not None and facts.planet is not None and same(b.name, facts.planet)), None)
            if same_one is None:
                return facts
            facts = replace(facts, body=same_one.number, planet=self._shown_name(same_one))
            if station is not None and same_one.distance_m > same_one.radius_m:
                facts = replace(facts, radius_m=same_one.radius_m, height_m=same_one.distance_m - same_one.radius_m, distance_m=shown_m,
                                on_ground=False, station=station.number)
            return facts if not same_one.rings else replace(
                facts, rings=self._shown_rings(same_one), distance_m=shown_m,
                on_ground=False if dest is not None and dest != same_one.number else facts.on_ground)
        return PlanetFacts(
            found.radius_m, found.distance_m - found.radius_m, shown_m, name,
            # A port on the ground has the number of its planet, and a station has one of its own.
            False if station is not None or found.star or found.radius_m >= NO_GROUND_RADIUS_M or (dest is not None and dest != found.number) else None,
            planet=self._shown_name(found), star=found.star,
            only_passing=not found.star, body=found.number, rings=self._shown_rings(found), is_goal=found.is_goal,
            station=station.number if station is not None else None)

    def _shown_name(self, body: Body) -> str:
        """Its name, or only its kind where the pilot can't know the name yet."""
        known = getattr(self, '_name_is_known', None)
        if body.name and (not callable(known) or known(body.name)):
            return body.name
        return pick('항성', 'The star') if body.star else pick('행성', 'The planet')

    def _shown_rings(self, body: Body) -> tuple[Ring, ...]:
        known = getattr(self, '_name_is_known', None)
        if body.name and (not callable(known) or known(body.name)):
            return body.rings
        return tuple(replace(r, name=None) for r in body.rings)

    def _star_is_ours(self, star: Any, scooping: bool) -> bool:
        """With room enough, scooping and the arrival after a jump are left to the older detour, and so is a way around that it has begun."""
        if star.radius_m < SMALLEST_STAR_M:
            return False
        far = star.distance_m / star.radius_m
        jumped = time.monotonic() - float(getattr(self, '_last_fsd_jump_arrival_mono', -1e9)) <= 35.0
        leading = getattr(self, '_planet_stage', None)
        close = far < STAR_ROOM.away_enter or leading == 'away'
        older_leads = leading is None and bool(getattr(getattr(self, 'enhanced_router', None), 'leading_around_star', False))
        return 1.0 < far <= NEAR_BODY_RADII and (close or not (scooping or jumped or older_leads))

    def _read_planet_facts(self, body_name: Any) -> PlanetFacts | None:
        """The planet nearby and the destination, as the game reports them. Only for the owner's thread."""
        radius = getattr(self, '_status_planet_radius_m', None)
        height = self._read_valid_state('position.altitude')
        provider = getattr(self, 'provider', None)
        latest = getattr(provider, 'latest_hud_snapshot', None)
        # Left Alt+S and other keys store readings without the destination, so ask for the kinds that have it.
        hud = (latest(max_age_s=2.5, topic='summary') or latest(max_age_s=2.5, topic='distance')) if callable(latest) else None
        distance_km = parse_distance_km(getattr(hud, 'cruise_distance', None))
        body = self._close_planet()
        if distance_km is None:
            return None
        # Close to a planet to land on, the game gives the height above its ground. For all others it says nothing or zero.
        passing = radius is None or not isinstance(height, (int, float))
        if passing:
            if body is None or body.distance_m <= body.radius_m:
                return None
            radius, height = body.radius_m, body.distance_m - body.radius_m
        recent_name = getattr(self, '_recent_destination_name', None)
        name = getattr(hud, 'cruise_name', None) or (recent_name() if callable(recent_name) else None)
        if isinstance(name, str) and isinstance(body_name, str) and name.strip().casefold() == body_name.strip().casefold():
            return None  # the planet itself is the destination
        name = name.strip() if isinstance(name, str) and name.strip() else None
        planet = body.name if body is not None and body.name else None
        if passing and name and planet and name.casefold() == planet.casefold():
            return None
        solid = radius < NO_GROUND_RADIUS_M
        approach, dest = getattr(self, '_current_approach_body_id', None), getattr(self, '_status_dest_body_id', None)
        return PlanetFacts(
            radius, float(height), distance_km * 1000.0, name,
            False if not solid else True if approach is not None and approach == dest else None,
            planet=planet, only_passing=passing and solid,
        )

    def _read_star_facts(self, scooping: bool) -> PlanetFacts | None:
        """The star beside the ship and a destination far beyond it. With room enough, scooping and the arrival after a jump
        are left to the older detour, and so is a way around that it has begun."""
        star = self._near_body()
        if star is None or not star.is_star or not star.same_place or star.radius_m is None or star.radius_m < SMALLEST_STAR_M:
            return None
        if not self._star_is_ours(star, scooping):
            return None
        provider = getattr(self, 'provider', None)
        latest = getattr(provider, 'latest_hud_snapshot', None)
        hud = (latest(max_age_s=2.5, topic='summary') or latest(max_age_s=2.5, topic='distance')) if callable(latest) else None
        distance_km = parse_distance_km(getattr(hud, 'cruise_distance', None))
        name = getattr(hud, 'cruise_name', None)
        name = name.strip() if isinstance(name, str) and name.strip() else None
        if distance_km is None or (name and name.casefold() == star.name.casefold()):
            return None
        return PlanetFacts(star.radius_m, star.distance_m - star.radius_m, distance_km * 1000.0, name, False,
                           planet=star.name or pick('항성', 'The star'), star=True)

    def _near_body(self) -> Any:
        """The star or planet that slows the ship down, or None when the game version does not tell or the reading is old."""
        latest = getattr(self, '_latest_ship_state_snapshot', None)
        body = getattr(latest() if callable(latest) else None, 'near_body', None)
        return body if body is not None and time.monotonic() - body.captured_mono <= NEAR_BODY_S else None

    def _close_planet(self) -> Any:
        body = self._near_body()
        if body is None or not body.is_planet or body.distance_m is None or body.radius_m is None:
            return None
        if not body.same_place:
            return None  # the scanner may show another body, even a star
        return body if body.distance_m <= NEAR_BODY_RADII * body.radius_m else None

    def _lost_the_planet(self, planet: Any, now: float) -> bool:
        """The beacon was leading past a planet and the reading of it is gone. The older way around could lead back to it."""
        numbered = getattr(getattr(self, 'planet_guide', None), 'body', None) is not None
        if planet is not None or getattr(self, '_planet_stage', None) not in ('around', 'away') or (self._near_body() is not None and not numbered):
            self._planet_lost_since = None
            return False
        if getattr(self, '_planet_lost_since', None) is None:
            self._planet_lost_since = now
        return now - self._planet_lost_since < PLANET_LOST_S

    def _just_entered(self, supercruise: bool, after_jump: bool, now: float) -> bool:
        """In the first moments of supercruise nobody knows yet whether a planet or star beside the ship is in the way."""
        if not supercruise:
            self._sc_entered = None
        elif getattr(self, '_sc_entered', None) is None:
            self._sc_entered = (now, not after_jump and self._near_body() is not None)
        entered = getattr(self, '_sc_entered', None)
        if entered is None or not entered[1] or now - entered[0] >= ENTRY_QUIET_S:
            return False
        body = self._near_body()
        if body is None or body.distance_m is None:
            return True
        return body.same_place and body.radius_m is not None and body.distance_m <= NEAR_BODY_RADII * body.radius_m

    def _update_planet_guide(self, facts: PlanetFacts | None, compass: Any, radar: Any, now: float) -> Any:
        """One decision about the planet for this moment, or None. The caller holds ``_enhanced_lock``."""
        guide = getattr(self, 'planet_guide', None)
        if guide is None:
            return None
        body = self._ball_of_the_planet(radar)
        # The model of the star system has the exact direction, also when the scanner's largest ball is another body.
        number = getattr(facts, 'body', None)
        bodies = self._bodies_seen(getattr(radar, 'surroundings', None))
        seen = next((b for b in bodies if b.number == number), None)
        exact = seen.direction if seen is not None else None
        if seen is not None and facts.rings:  # the ship has turned since the facts were read
            turned = {r.number: r for r in seen.rings}
            facts = replace(facts, rings=tuple(replace(r, normal=turned[r.number].normal, axis=turned[r.number].axis) for r in facts.rings if r.number in turned))
        if number is not None and exact is None:  # the body is missing in this reading, so take the ball where it just was
            held = getattr(self, '_direction_held', None)
            if held is not None and held[0] == number and now - held[1] <= BODIES_HELD_S:
                balls = [(b.x, b.z, b.y) for b in getattr(radar, 'spheres', ()) or ()]
                near = [w for w in (tuple(v / (math.hypot(*ball) or 1.0) for v in ball) for ball in balls)
                        if sum(p * q for p, q in zip(w, held[2])) >= BALL_MOVED]
                exact = max(near, key=lambda w: sum(p * q for p, q in zip(w, held[2]))) if near else held[2]
        if exact is not None:
            self._direction_held = (number, now, exact)
        usable = (
            (exact is not None or (body is not None and not getattr(body, 'is_hazard', False)))
            and compass is not None and getattr(compass, 'active', False)
            and getattr(compass, 'source', 'compass') == 'compass'
        )
        station = next((s for b in bodies for s in b.stations if s.number == facts.station and sum(
            p * q for p, q in zip(s.direction, compass.vector)) >= STATION_FITS), None) if (
            usable and seen is not None and facts.station is not None and seen.distance_m > facts.radius_m) else None
        if station is not None:  # both from this very reading
            facts = replace(facts, height_m=seen.distance_m - facts.radius_m, distance_m=station.distance_m)
        down = None if not usable else exact if exact is not None else (body.x, body.z, body.y)  # the scanner has up and forward the other way round
        guided_before, star = self._planet_stage is not None, bool(getattr(facts, 'star', False))
        step = guide.update(facts, down, None if not usable else station.direction if station is not None else tuple(compass.vector), now=now)
        if step is not None and not guided_before and not (star and step.stage == 'direct'):  # then the star stays with the older detour
            self.enhanced_router.release_planet(star)
        return step

    def _checked_planets(self, radar: Any, now: float) -> tuple[tuple[float, float, float], ...]:
        """Directions of the planets that the guide has checked. One beside a star is left out, because a ball there may be the star."""
        bodies = self._bodies_now(getattr(radar, 'surroundings', None), now, '_bodies_held_for_router')
        stars = [b.direction for b in bodies if b.star]
        return tuple(
            b.direction for b in bodies if not b.star and b.distance_m <= NEAR_BODY_RADII * b.radius_m
            and not any(sum(p * q for p, q in zip(b.direction, s)) >= STAR_BESIDE for s in stars))

    def _ball_of_the_planet(self, radar: Any) -> Any:
        """The planet on the scanner. With a moon beside it, the game's own direction tells which one it is."""
        if radar is None or not getattr(radar, 'visible', False):
            return None
        balls = [b for b in getattr(radar, 'spheres', ()) or () if not getattr(b, 'is_hazard', False)]
        planet = self._near_body() if len(balls) > 1 else None
        if planet is None or planet.direction is None or not planet.same_place:
            return getattr(radar, 'primary_body', None)
        right, forward, up = planet.direction
        return max(balls, key=lambda b: (b.x * right + b.z * forward + b.y * up) / (math.hypot(b.x, b.y, b.z) or 1.0))

    def _scanner_picture(self, picture: Any, seen_at: float, now: float) -> Any:
        """What the scanner shows, or showed within the last seconds, so that one missed reading changes nothing."""
        if picture is not None:
            self._last_scanner_picture = (picture, seen_at if seen_at > 0.0 else now)
        last = getattr(self, '_last_scanner_picture', None)
        return last[0] if last is not None and now - last[1] <= SCANNER_PICTURE_S else None

    @staticmethod
    def _quiet_solution(compass: Any) -> GuidedBeaconSolution:
        """The beacon points at nothing. The way around stays open in the router until the scanner is back."""
        quiet = replace(compass, active=False, source='no_scanner') if is_dataclass(compass) else None
        return GuidedBeaconSolution(guided_snapshot=quiet)

    def _what_is_missing(self, facts: Any, compass: Any, now: float) -> dict[str, Any]:
        """For the session log. On 2026-12-28 the beacon paused although the game's scanner was on, and nothing told why."""
        picture = getattr(self, '_last_scanner_picture', None)
        bodies = self._bodies_seen(getattr(picture[0], 'surroundings', None)) if picture is not None else ()
        guide, body = getattr(self, 'planet_guide', None), self._near_body()
        hud = getattr(getattr(self, 'provider', None), 'latest_hud_snapshot', None)
        hud = (hud(max_age_s=2.5, topic='summary') or hud(max_age_s=2.5, topic='distance')) if callable(hud) else None
        return {
            'picture_age_s': round(now - picture[1], 1) if picture is not None else None,
            'bodies': [b.number for b in bodies], 'body': getattr(guide, 'body', None), 'stage': getattr(self, '_planet_stage', None),
            'planet_facts': facts is not None, 'distance': bool(getattr(hud, 'cruise_distance', None)), 'near_body': body is not None,
            'compass': getattr(compass, 'source', 'compass') if getattr(compass, 'active', False) else None,
        }

    def _note_blind_beacon(self, blind: bool, audible: bool, now: float, facts: Any = None, compass: Any = None) -> None:
        """Say once why the beacon went quiet."""
        if not blind:
            self._beacon_blind_since, self._beacon_blind_said = None, False
        elif not audible:
            self._beacon_blind_since = None  # after a panel the scanner gets its time to be read
        elif not getattr(self, '_beacon_blind_said', False):
            if getattr(self, '_beacon_blind_since', None) is None:
                self._beacon_blind_since = now
            speech = getattr(self, '_enhanced_speech_queue', None)
            if now - self._beacon_blind_since >= SAY_BLIND_S and speech is not None:
                self._beacon_blind_said = True
                self._blind_note = self._what_is_missing(facts, compass, now)
                speech.put((pick('스캐너 정보 없음, 비콘 멈춤', 'No scanner reading, beacon paused'), 70, 'beacon:no_scanner'))

    def _evaluate_enhanced_beacon(
        self,
        *,
        compass_snap=None,
        enqueue_speech: bool = True,
        from_callback: bool = False,
        beacon_mode_decision=None,
    ):
        """Thread-safe Enhanced 3D Beacon routing, collider soundscape, ducking, and countdown."""
        stop_ev = getattr(self, 'stop', None)
        if stop_ev is not None and stop_ev.is_set():
            return None
        engine = getattr(self, 'engine', None)
        enh_lock = getattr(self, '_enhanced_lock', None)
        router = getattr(self, 'enhanced_router', None)
        if engine is None or enh_lock is None or router is None:
            return None
        if (getattr(self, '_cached_flight_flags', None) or {}).get('srv'):
            # Everything from here on leads ships through space. Whoever drives has sounds of their own and asks for directions with a key.
            with enh_lock:
                self._latest_enhanced_solution = None
            return None

        owner_tid = getattr(self, '_owner_thread_id', None)
        is_bg = from_callback or (owner_tid is not None and threading.get_ident() != owner_tid)
        ctx = self._snapshot_enhanced_context(from_callback=is_bg)

        in_game_now = bool(ctx.get('in_game', True))
        docked_now = bool(ctx['docked'])
        supercruise_now = bool(ctx['supercruise'])
        glide_now = bool(ctx['glide'])
        overheating_now = bool(ctx['overheating'])
        scooping_now = bool(ctx['scooping'])
        interdicted_now = bool(ctx.get('interdicted', False))
        docking_comp_now = bool(ctx.get('docking_computer', False))
        sca_now = bool(ctx.get('supercruise_assist', False))
        gui_focus_now = ctx['gui_focus']
        dash_open_now = bool(ctx['dash_open'])
        is_fg_now = bool(ctx['is_fg'])
        body_name_now = ctx['body_name']
        dest_name_now = ctx['dest_name']
        near_planet_now = bool(ctx['near_planet'])
        approach_bid = ctx['approach_bid']
        dest_bid = ctx['dest_bid']
        verbosity = str(ctx.get('verbosity') or 'normal')
        post_jump_active = bool(ctx['post_jump_active'])

        ship_snap = self._latest_ship_state_snapshot()
        ship_physics = getattr(ship_snap, 'physics', None) if ship_snap is not None else None
        nav_target = getattr(ship_snap, 'nav_target', None) if ship_snap is not None else None
        native_speed_ms = getattr(ship_snap, 'best_speed_m_s', None) if ship_snap is not None else None

        if not dest_name_now and nav_target is not None and getattr(nav_target, 'target_name', ''):
            dest_name_now = nav_target.target_name
        same_body_dest = bool(
            same_place(approach_bid, dest_bid, body_name_now, dest_name_now)
            or (
                nav_target is not None
                and getattr(nav_target, 'target_type_name', '') in ('planet', 'surface_or_signal')
            )
        )
        landing_approach_now = bool(near_planet_now and (glide_now or same_body_dest))
        star_adv = getattr(self, 'star_avoidance', None)
        obscured_now = bool(star_adv is not None and star_adv.is_obscured_armed())
        sc_mon = getattr(self, 'ship_computer_monitor', None)
        now_m = time.monotonic()
        impact_now = bool(
            (sc_mon is not None and sc_mon.recent_impact())
            or (now_m - float(getattr(self, '_last_sc_impact_mono', -1e9))) <= 3.5
        )
        recent_jump_now = bool((now_m - float(getattr(self, '_last_fsd_jump_arrival_mono', -1e9))) <= 35.0)

        with enh_lock:
            if stop_ev is not None and stop_ev.is_set():
                return None
            if not in_game_now:
                existing_snd = getattr(self, 'collider_soundscape', None)
                if existing_snd is not None:
                    existing_snd.update_context(
                        docked=docked_now,
                        gui_focus=gui_focus_now,
                        dashboard_open=dash_open_now,
                        foreground=False,
                    )
                    existing_snd.update_colliders(())
                    if not is_bg and isinstance(getattr(self, 'state', None), dict):
                        self.state['collider_soundscape'] = existing_snd.status()
                ca = getattr(self, 'compass_align', None)
                if ca is not None:
                    ca.update_compass(None)
                self._latest_enhanced_solution = None
                return None
            if in_hyperspace(self):
                self._last_scanner_picture = None
                return None  # the jump has begun, so there is nothing to steer to until the arrival
            raw_cmp = compass_snap if compass_snap is not None else getattr(self, '_latest_raw_compass_snap', None)
            rad_snap = getattr(self, '_latest_radar_snap', None)
            rad_ts = float(getattr(self, '_latest_radar_snap_mono', 0.0) or 0.0)
            # The copy in the ship snapshot is no newer than this, whatever that snapshot's own time says.
            rad_snap = self._scanner_picture(rad_snap, rad_ts, now_m)
            col_snap = getattr(self, '_latest_collision_snap', None)
            col_ts = float(getattr(self, '_latest_collision_snap_mono', 0.0) or 0.0)
            if col_snap is not None and col_ts > 0.0 and (now_m - col_ts) > 2.5:
                col_snap = None
            spd_txt = getattr(self, '_latest_hud_speed_text', None)
            fresh_heat = self._fresh_heat_pct()
            if not supercruise_now:
                scoop_filter = getattr(self, '_scoop_filter_beacon', None)
                scoop_ref = compass_snap if compass_snap is not None else fresh_scoop_reference(
                    getattr(self, '_latest_scoop_reference', None), now_m)
                if scoop_filter is None and is_scoop_reading(scoop_ref):
                    scoop_filter = self._scoop_filter_beacon = ScoopTargetFilter()
                if scoop_filter is not None:
                    col_snap = scoop_filter.apply(col_snap, scoop_ref, now_m)
                without_tracked = getattr(self, '_without_tracked_obstacle', None)
                if callable(without_tracked):
                    col_snap = without_tracked(col_snap)
            # Without a picture nobody knows whether the star or planet is still in the way. Only a new one may say "Path clear".
            blind = supercruise_now and rad_snap is None and not interdicted_now and not getattr(self, '_escape_align_active', False) and (
                router.leading_around or getattr(self, '_planet_stage', None) in ('around', 'gate', 'away'))
            self._beacon_blind = blind
            if rad_snap is None and not supercruise_now and router.leading_around:
                router.forget_way()  # in normal space the beacon needs no scanner to point at the destination
            just_left = self._just_entered(supercruise_now, recent_jump_now, now_m)
            if not supercruise_now and getattr(self, '_beacon_was_sc', False):
                router.forget_way()  # after an emergency stop the planet is still there, so the path is not clear
            self._beacon_was_sc = supercruise_now
            planet = None
            star_facts = bool(getattr(ctx.get('planet'), 'star', False))
            if blind:
                pass
            elif supercruise_now:
                planet = self._update_planet_guide(ctx.get('planet'), raw_cmp, rad_snap, now_m)
            elif getattr(self, 'planet_guide', None) is not None:
                self.planet_guide.reset()
            lost = supercruise_now and self._lost_the_planet(planet, now_m)
            if planet is None and (just_left or lost) and not interdicted_now and getattr(raw_cmp, 'source', 'compass') == 'compass':
                blind = self._beacon_blind = True
            scoop_star = self._star_to_scoop() if supercruise_now else None
            solution = self._quiet_solution(raw_cmp) if blind else router.evaluate(
                raw_cmp,
                radar_snap=rad_snap,
                collision_snap=col_snap,
                supercruise=supercruise_now,
                speed_text=spd_txt,
                speed_ms_native=native_speed_ms,
                ship_physics=ship_physics,
                nav_target=nav_target,
                landing_approach=landing_approach_now,
                body_is_planet=near_planet_now or bool(ctx.get('close_planet', False)),
                recent_jump_arrival=recent_jump_now,
                impact=impact_now,
                overheating=overheating_now,
                scooping=scooping_now or scoop_star is not None,
                scoop_star=scoop_star,
                heat_pct=fresh_heat,
                obscured_armed=obscured_now,
                planet_guided=self._ball_of_the_planet(rad_snap) if planet is not None else None,
                guide_leads=planet is not None and planet.stage in ('around', 'away'),
                known_planets=self._checked_planets(rad_snap, now_m)
                if ctx.get('bodies_checked') and getattr(raw_cmp, 'source', 'compass') == 'compass' else (),
            )
            if planet is not None:
                solution = apply_planet_step(solution, planet, raw_cmp)
                if star_facts and planet.stage == 'direct':
                    solution = replace(solution, planet_stage=None)  # a star beside the ship can still be hot, so its warnings must speak
            self._latest_enhanced_solution = solution
            if not is_bg and isinstance(getattr(self, 'state', None), dict):
                self.state['enhanced_beacon'] = solution.to_record()

            # Resolve combat / interdiction / escape-align isolation before collider chimes & beacon updates
            dec = (
                beacon_mode_decision
                if beacon_mode_decision is not None
                else getattr(self, '_last_beacon_mode_decision', None)
            )
            combat_mode_now = bool(dec is not None and getattr(dec, 'is_combat', False))
            suppress_whispers = bool(
                combat_mode_now
                or (dec is not None and getattr(dec, 'suppress_nav_whispers', False))
            )
            escape_active = bool(getattr(self, '_escape_align_active', False))
            preserve_escape_vec = self._should_preserve_escape_vector(
                interdicted_now=interdicted_now,
                escape_active=escape_active,
                combat_mode_now=combat_mode_now,
                supercruise_now=supercruise_now,
                solution=solution,
                overheating_now=overheating_now,
                scooping_now=scooping_now,
                heat_pct=fresh_heat,
                obscured_now=obscured_now,
            )
            play_clear_chime = bool(
                (solution.path_just_cleared or (planet is not None and planet.came_into_view and not (star_facts and solution.detour_active))) and not preserve_escape_vec
            )
            sb = getattr(self, 'spatial_beacon', None)
            beacon_live = bool(sb is not None and sb.enabled)
            # Whether the beacon really leads around the obstacle, so that no second warning is needed.
            self._beacon_leads_around = bool(
                beacon_live and (solution.detour_active or solution.planet_stage) and not preserve_escape_vec
            )
            if not blind:
                self._planet_stage = solution.planet_stage
            self._planet_guiding = bool(beacon_live and solution.planet_stage and not preserve_escape_vec)
            self._beacon_overruled = preserve_escape_vec  # an interdiction or a jump decides where it points
            still_led = star_facts and solution.detour_active and planet is not None and planet.stage == 'direct'
            if planet is not None and planet.text and not still_led:  # the older detour says itself when the path is clear
                if self._planet_guiding or (star_facts and beacon_live and not preserve_escape_vec):
                    self._planet_texts.append((now_m, planet.text))
                else:
                    self.planet_guide.forget_said()

            # 1. Update 3D collider soundscape (muted during normal-space docking computer;
            #    omit hazard_star loop while the safe-direction guide beacon is off so players
            #    never hear an orphaned star-location rumble without a guide tone). Planets stay
            #    silent, because the fork's owner wants only the beacon to guide around them.
            cockpit_clear = (
                in_game_now
                and not docked_now
                and gui_focus_now in (None, 0)
                and not dash_open_now
                and is_fg_now
            )
            by_computer = docking_comp_now and not supercruise_now  # the docking computer flies, so nobody follows the beacon
            # Nothing else may silence the beacon: the fork's owner wants the pilot to switch it (2026-12-23). Only the
            # key presses that turn the ship towards the destination rest low over a planet, where it can lie below the ground.
            leaving_planet = ctx.get('leaving_planet', False)
            if preserve_escape_vec or combat_mode_now or getattr(raw_cmp, 'source', 'compass') != 'compass':
                leaving_planet = False  # it points at something else than the destination
            steering_rests = by_computer or leaving_planet is not False
            soundscape_allowed = cockpit_clear and not by_computer
            silent_kinds = ('planet_body',) if beacon_live else ('planet_body', 'hazard_star')
            soundscape_colliders = tuple(c for c in solution.colliders if c.kind not in silent_kinds)
            if getattr(self, '_proximity_audio_enabled', True) and soundscape_allowed and (soundscape_colliders or play_clear_chime):
                snd = self._ensure_collider_soundscape_locked()
                if snd is not None:
                    snd.update_context(
                        docked=docked_now,
                        gui_focus=gui_focus_now,
                        dashboard_open=dash_open_now,
                        foreground=is_fg_now,
                    )
                    snd.update_colliders(soundscape_colliders)
                    if play_clear_chime:
                        snd.play_path_clear_chime()
                    if not is_bg and isinstance(getattr(self, 'state', None), dict):
                        self.state['collider_soundscape'] = snd.status()
            else:
                existing_snd = getattr(self, 'collider_soundscape', None)
                if existing_snd is not None:
                    existing_snd.update_context(
                        docked=docked_now,
                        gui_focus=gui_focus_now,
                        dashboard_open=dash_open_now,
                        foreground=is_fg_now,
                    )
                    existing_snd.update_colliders(())
                    if not is_bg and isinstance(getattr(self, 'state', None), dict):
                        self.state['collider_soundscape'] = existing_snd.status()

            # 2. Update 3D guide beacon (preserve Escape Vector / combat target unducked & undeflected)
            effective_cmp = (
                raw_cmp
                if preserve_escape_vec
                else (solution.guided_snapshot if solution.guided_snapshot is not None else raw_cmp)
            )
            if sb is not None:
                sb.set_duck_scale(1.0 if preserve_escape_vec else solution.beacon_duck_scale)
                if not (combat_mode_now and compass_snap is None):
                    sb.update_compass(
                        None if by_computer else effective_cmp,
                        # Around a planet the chime says that the ship is on the right way, as always.
                        suppress_lock_chime=(
                            solution.detour_active and solution.detour_kind not in (AROUND, GATE, AWAY)
                            and not preserve_escape_vec
                        ),
                    )

            # 3. Update CompassAlignAssist (preserve interdiction suspension, escape vector, & pure-audio combat)
            ca = getattr(self, 'compass_align', None)
            if ca is not None:
                allow_align = True if dec is None else bool(getattr(dec, 'allow_compass_align', True))
                eff_src = getattr(effective_cmp, 'source', None) if effective_cmp is not None else None
                if steering_rests or combat_mode_now or (not allow_align and not escape_active) or eff_src in ('radar_target', 'radar_contact', 'tracked'):
                    ca.update_compass(None)
                elif escape_active and preserve_escape_vec:
                    ca.update_context(suspended=(post_jump_active or interdicted_now or sca_now))
                    ca.update_compass(raw_cmp)
                elif solution.detour_active or (escape_active and not preserve_escape_vec):
                    ca.update_context(suspended=True)
                    ca.update_compass(None)
                else:
                    star_blocks = bool(getattr(self, '_star_blocks_forward_path', False)) and supercruise_now
                    ca.update_context(suspended=(post_jump_active or interdicted_now or star_blocks or sca_now))
                    ca.update_compass(effective_cmp)

            self._note_blind_beacon(blind, cockpit_clear and beacon_live and not by_computer and enqueue_speech, now_m,
                                    ctx.get('planet'), raw_cmp)

            # 4. Real-time turning countdown + detour/path-clear transitions (delivered on main thread)
            cd_path_clear = False if preserve_escape_vec else solution.path_just_cleared
            if (
                enqueue_speech
                and cockpit_clear
                and beacon_live
                and not by_computer
                and not suppress_whispers
                and (effective_cmp is not None or cd_path_clear)
            ):
                planet_queue = getattr(self, '_enhanced_speech_queue', None)
                pending, self._planet_texts = getattr(self, '_planet_texts', []), []
                for said_at, text in pending:
                    if planet_queue is not None and now_m - said_at <= 5.0:
                        planet_queue.put((text, 67, 'beacon:planet'))
                countdown = getattr(self, 'turn_countdown', None)
                if countdown is not None:
                    detour_now = False if preserve_escape_vec else solution.detour_active
                    cue = countdown.update(
                        effective_cmp,
                        detour_active=detour_now,
                        detour_kind=(None if preserve_escape_vec else solution.detour_kind),
                        detour_entered=(False if preserve_escape_vec else solution.detour_entered),
                        path_just_cleared=cd_path_clear,
                        verbosity=verbosity,
                        angular_speed_deg_s=ship_angular_speed_deg_s(getattr(ship_snap, 'engine', None)),
                        # The ticks and the tone already say where a targeted ship is.
                        say_directions=detour_now or not self._beacon_points_at_ship(effective_cmp),
                        has_goal=bool(getattr(raw_cmp, 'active', False)),
                        precise=getattr(sb, 'precise', False) is True,
                    )
                    eq = getattr(self, '_enhanced_speech_queue', None)
                    if cue is not None and eq is not None:
                        eq.put(cue)
            return solution

    def _drain_enhanced_speech(self) -> None:
        engine = getattr(self, 'engine', None)
        q = getattr(self, '_enhanced_speech_queue', None)
        if engine is None or q is None or q.empty():
            return
        note, self._blind_note = getattr(self, '_blind_note', None), None
        if note is not None:
            self.record('system', 'beacon_paused', note)
        sb = getattr(self, 'spatial_beacon', None)
        dash_gate = getattr(self, 'dashboard_gate', None)
        gui_val = self._read_valid_state('navigation.gui_focus')
        last_dec = getattr(self, '_last_beacon_mode_decision', None)
        combat_suppress = bool(
            last_dec is not None
            and (getattr(last_dec, 'is_combat', False) or getattr(last_dec, 'suppress_nav_whispers', False))
        )
        in_game_fn = getattr(self, '_is_in_game_cockpit', None)
        vehicle_val = self._read_valid_state('context.vehicle')
        in_game_now = (
            (bool(in_game_fn()) and vehicle_val != 'on_foot')
            if callable(in_game_fn)
            else True
        )
        can_speak = bool(
            in_game_now
            and not in_hyperspace(self)
            and sb is not None
            and sb.enabled
            and not combat_suppress
            and not (dash_gate is not None and dash_gate.is_open)
            and not (type(gui_val) is int and gui_val != 0)
            and self._is_game_foreground()
        )
        if not can_speak:
            self._drain_queue(q)
            return
        stop_ev = getattr(self, 'stop', None)
        latest_by_kind: list[tuple[str, int, str]] = []
        while not (stop_ev is not None and stop_ev.is_set()) and not q.empty():
            try:
                item = q.get_nowait()
            except Exception:
                break
            if item is not None:
                latest_by_kind.append(item)
        if not latest_by_kind:
            return
        best = max(latest_by_kind, key=lambda x: (x[1], latest_by_kind.index(x)))
        text, prio, key = best
        with_beacon = getattr(self, '_path_clear_with_beacon', None)
        if key == 'beacon:path_clear' and callable(with_beacon):
            text = with_beacon(text)
        if key == 'beacon:detour_enter':
            self._detour_said_at = time.monotonic()
        msg = engine.make_message(text, prio, f'{key}:{time.monotonic_ns()}', scope='flight_guidance')
        self.deliver([msg])
