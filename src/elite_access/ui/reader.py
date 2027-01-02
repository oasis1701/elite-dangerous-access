"""Host-owned read-only Scaleform and native bridge reader."""
from __future__ import annotations

from dataclasses import replace as _dc_replace
import os
from pathlib import Path
import sys
import time
import uuid

from ..product_provider import ProductContext, ProviderStopProof
from . import collector_loader as _loader
from .collector_loader import _accepts_kwarg

EXTERNAL_PANEL = 2  # GuiFocus
HUMAN_SHIPS_EVERY_S = 1.0  # our own choice


def resolve_wanted_words(cache, look_up, now: float) -> bool:
    """Look up the keys that the last reading had no words for. Returns whether there are new ones, so that it is worth reading again.

    It has to wait until after the reading, because the look-up is a reading of its own. ``look_up`` gives None when that failed.
    Then it is tried again, at first soon and later every few seconds, so that one bad moment does not cost a name for good."""
    wanted, cache.words_wanted = cache.words_wanted, set()
    if not wanted or now < cache.words_again_at:
        return False
    found = look_up(wanted)
    if found is None:
        cache.words_failed += 1
        cache.words_again_at = now + min(0.1 * 2 ** cache.words_failed, 5.0)
        return False
    cache.words_failed, cache.words_again_at = 0, float('-inf')
    cache.words.update({key: ' '.join((found.get(key) or '').replace('\0', ' ').split()) for key in wanted})
    return True


class _DefaultScaleformReader:
    """Owns one read-only ModuleWatchSession + UISessionCache on the provider worker thread."""

    def __init__(self, project: Path) -> None:
        self.project = Path(project).resolve()
        proj_str = str(self.project)
        if proj_str not in sys.path:
            sys.path.insert(0, proj_str)
        self._session = None
        self._cache = None
        self._root_hub = None
        self._object_texts: dict = {}  # names of things around the ship, by the game's key
        self._ship_hub = None
        self._kept_radar = None  # where the radar was, for when only the collector restarts
        self._data_hub = None
        self._fss_screen = None
        self._fss_signals = None
        self._collector_sha: str | None = None

    def _ensure_session(self, context: ProductContext):
        if self._session is not None:
            if (
                self._session.packet_id is not None
                and not self._session.connection_failed
                and not self._session.closed
                and getattr(self._session, 'supports_packet_discard', False)
            ):
                try:
                    self._session.discard()
                except Exception:
                    pass
            if (
                self._session.packet_id is not None
                or self._session.connection_failed
                or self._session.closed
            ):
                self.close()
        if self._session is None:
            from native.module_watch import ModuleWatchSession
            from native.scaleform.models import UISessionCache

            collector, actual_sha = _loader._resolve_collector_binary(self.project)
            self._collector_sha = actual_sha
            out_log = None
            if os.environ.get('ELITE_ACCESS_RAW_COLLECTOR_LOG') == '1':
                out_dir = self.project / 'runtime' / 'ui-handler' / context.session_id
                out_dir.mkdir(parents=True, exist_ok=True)
                out_log = out_dir / f'gen-{context.generation}-{uuid.uuid4().hex[:8]}.raw.jsonl'
            game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
            session_kwargs = {'output': out_log}
            if _accepts_kwarg(ModuleWatchSession, 'metrics'):
                session_kwargs['metrics'] = False
            session = ModuleWatchSession(collector, game, context.build_id, **session_kwargs)
            session.max_pipeline_reads = 128
            session.max_pipeline_bytes = 12288
            session.__enter__()
            self._session = session
            self._cache = UISessionCache(session.module_base)
            if self._ship_hub is not None:
                self._ship_hub.invalidate()
            if self._data_hub is not None:
                self._data_hub.invalidate()
            self._fss_screen = None
            self._fss_signals = None
        return self._session, self._cache

    def read_focus(self, context: ProductContext, *, gui_focus: int | None, should_abort=None):
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        if gui_focus == EXTERNAL_PANEL:
            self._note_human_ships(session, context, cache)
        snapshot = handler.read_active_ui_focus(
            session, game=game, gui_focus=gui_focus, cache=cache, should_abort=should_abort,
        )
        if cache.words_wanted and resolve_wanted_words(cache, lambda keys: self._look_up_words(session, {**game, 'build_id': context.build_id}, keys), time.monotonic()):
            snapshot = handler.read_active_ui_focus(session, game=game, gui_focus=gui_focus, cache=cache, should_abort=should_abort)
        if snapshot is None:
            return None
        return snapshot, time.monotonic_ns()

    def _look_up_words(self, session, game, keys) -> dict[str, str] | None:
        from native.component_lists import packet

        words = self._ensure_root_hub().localisation
        return packet(session, lambda: {key: words.resolve_text(session, game, key, drop_unresolved=True) for key in keys}
                      if words.ensure_loaded(session, game) is not None else None)

    def read_nav_list(self, context: ProductContext):
        """Every row of the open Navigation tab with the focused one, or the name of the place in its Details window."""
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        cache.nav_list_wanted, cache.nav_list = True, None
        try:
            snapshot = handler.read_active_ui_focus(session, game=game, gui_focus=EXTERNAL_PANEL, cache=cache)
            found = cache.nav_list if snapshot is not None else None  # without one, the reading was not confirmed
        finally:
            cache.nav_list_wanted, cache.nav_list = False, None
        return None if found is None else (found, time.monotonic_ns())

    @staticmethod
    def _note_human_ships(session, context, cache) -> None:
        """For the Contacts tab. It is a reading of its own, so that the row is spoken also when this one fails."""
        now = time.monotonic()
        if now - cache.human_ships_at < HUMAN_SHIPS_EVERY_S:
            return
        cache.human_ships_at = now
        try:
            from native.surroundings import read_human_ships

            found = read_human_ships(session, context.build_id)
        except Exception:
            return
        if found is not None:
            cache.human_ships |= found  # a number belongs to one ship for good, so one missed reading takes nothing away

    @staticmethod
    def _format_ship_state_speed_text(speed_m_s: float | None) -> str | None:
        if speed_m_s is None:
            return None
        try:
            spd = float(speed_m_s)
        except (TypeError, ValueError):
            return None
        if spd != spd or spd < 0.0:
            return None
        c_m_s = 299_792_458.0
        if spd >= 0.01 * c_m_s:
            return f'{spd / c_m_s:.2f}c'
        if spd >= 1_000_000.0:
            return f'{spd / 1_000_000.0:.2f}Mm/s'
        if spd >= 10_000.0:
            return f'{spd / 1_000.0:.1f}km/s'
        return f'{int(round(spd))}'

    @classmethod
    def _merge_hud_with_ship_state(cls, hud_snap, ship_snap, handler_mod):
        """Fill missing core HUD telemetry fields from 1-hop ShipStateHub without overwriting Scaleform values."""
        if ship_snap is None:
            return hud_snap
        speed_txt = getattr(hud_snap, 'speed_text', None) if hud_snap is not None else None
        heat_txt = getattr(hud_snap, 'heat_text', None) if hud_snap is not None else None
        heat_warn = bool(getattr(hud_snap, 'heat_warning', False)) if hud_snap is not None else False
        tgt_name = getattr(hud_snap, 'target_name', None) if hud_snap is not None else None
        tgt_dist = getattr(hud_snap, 'target_distance', None) if hud_snap is not None else None

        changed = False
        if speed_txt is None:
            alt_spd = cls._format_ship_state_speed_text(getattr(ship_snap, 'best_speed_m_s', None))
            if alt_spd is not None:
                speed_txt = alt_spd
                changed = True
        if heat_txt is None:
            best_heat = getattr(ship_snap, 'best_heat_percent', None)
            if isinstance(best_heat, (int, float)):
                heat_txt = f'{int(round(float(best_heat)))}%'
                changed = True
        if not heat_warn:
            heat_v = getattr(ship_snap, 'heat', None)
            if heat_v is not None and bool(getattr(heat_v, 'overheating', False)):
                heat_warn = True
                changed = True
        nav_t = getattr(ship_snap, 'nav_target', None)
        if nav_t is not None and bool(getattr(nav_t, 'has_locked_target', False)):
            # A name on the HUD can be a selected ship, which is not where the destination's distance belongs.
            is_destination = tgt_name is None or tgt_name == getattr(nav_t, 'target_name', None)
            if tgt_name is None and getattr(nav_t, 'target_name', None):
                tgt_name = nav_t.target_name
                changed = True
            if is_destination and tgt_dist is None and getattr(nav_t, 'best_distance_m', None) is not None:
                d_str = _loader._ship_state_hub_mod().format_nav_distance(nav_t.best_distance_m)
                if d_str:
                    tgt_dist = d_str
                    changed = True

        if not changed:
            return hud_snap
        if hud_snap is None:
            from native.scaleform.models import HudTelemetrySnapshot
            return HudTelemetrySnapshot(
                speed_text=speed_txt,
                heat_text=heat_txt,
                heat_warning=heat_warn,
                target_name=tgt_name,
                target_distance=tgt_dist,
                validated=True,
                elapsed_ms=0,
            )
        return _dc_replace(
            hud_snap,
            speed_text=speed_txt,
            heat_text=heat_txt,
            heat_warning=heat_warn,
            target_name=tgt_name,
            target_distance=tgt_dist,
        )

    def _driver_nose(self):
        """Which way the SRV points, or None while the pilot is not in one."""
        return self._ship_hub.srv.driver_nose() if self._ship_hub is not None else None

    _hud_was_driving = False

    def read_hud(self, context: ProductContext, *, topic: str = 'all', max_attempts: int = 3):
        """Read the gauges. The topic 'destination' is 'distance' with the markers in space, for a key press and not for polling."""
        with_markers = topic == 'destination'
        topic = 'distance' if with_markers else topic
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        snapshot = None
        driving = {'in_srv': True} if self._driver_nose() is not None else {}
        if bool(driving) != self._hud_was_driving:  # the gauges of the SRV and of the ship are two, and the found ones stay in use
            self._hud_was_driving = bool(driving)
            for name in ('telemetry', 'compass'):
                getattr(cache, 'hud_roots_fast', {}).pop(name, None)
        for _attempt in range(max(1, int(max_attempts))):
            snapshot = handler.read_hud_telemetry(session, game=game, topic=topic, cache=cache, **driving)
            if snapshot is not None:
                break
        need_speed = topic in ('all', 'speed', 'summary')
        need_heat = topic in ('all', 'vitals', 'summary')
        need_distance = topic in ('all', 'distance', 'summary')
        needs_ship_fallback = (
            snapshot is None
            or (need_speed and snapshot.speed_text is None)
            or (need_heat and snapshot.heat_text is None)
            or (need_distance and snapshot.target_distance is None)
        )
        if needs_ship_fallback and topic != 'srv' and not driving:  # those are the readings of the ship
            try:
                ss_res = self.read_ship_state_snapshot(
                    context,
                    include_status=False,
                    include_collision=False,
                    include_docking=False,
                    include_radar=False,
                    include_telemetry=True,
                    include_components=False,
                )
                if ss_res is not None:
                    snapshot = self._merge_hud_with_ship_state(snapshot, ss_res[0], handler)
            except Exception:
                pass
        if with_markers and snapshot is not None and not snapshot.cruise_distance and not driving:
            # Outside supercruise the gauges give only the distance of the target, which can be another place.
            try:
                sights = self.read_combat_hud(context, with_markers=True)
                if sights is not None:
                    snapshot = _dc_replace(snapshot, markers=sights[0].target_sights.markers)
            except Exception:
                pass
        if snapshot is not None:
            return snapshot, time.monotonic_ns()
        return None

    def read_compass(self, context: ProductContext):
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        nose = self._driver_nose()
        driving = {'driver_nose': nose} if nose is not None else {}
        for _attempt in range(2):
            snapshot = handler.read_compass_state(session, game=game, cache=cache, **driving)
            if snapshot is not None:
                return snapshot, time.monotonic_ns()
        return None

    def read_ship_computer(
        self,
        context: ProductContext,
        *,
        last_log_index: int | None = None,
        max_attempts: int = 2,
    ):
        session, cache = self._ensure_session(context)
        hub = self._ensure_ship_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        for _attempt in range(max(1, int(max_attempts))):
            snapshot = hub.read_ship_computer(
                session,
                game,
                cache=cache,
                last_log_index=last_log_index,
            )
            if snapshot is not None:
                return snapshot, time.monotonic_ns()
        return None

    def reset_ship_computer(self) -> None:
        if self._ship_hub is not None:
            self._ship_hub.reset_ship_computer()

    def read_orbital(
        self,
        context: ProductContext,
        *,
        fast_attitude: bool = False,
        max_attempts: int = 2,
    ):
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        for _attempt in range(max(1, int(max_attempts))):
            snapshot = handler.read_orbital_hud(
                session, game=game, cache=cache, fast_attitude=fast_attitude,
            )
            if snapshot is not None:
                return snapshot, time.monotonic_ns()
        if not fast_attitude:
            # During rapid Orbital Cruise or Glide descent, altimeter/locationInfo text can mutate
            # mid-frame and trip end_retry; fall back to a compact attitude-only packet so live
            # pitch/roll/heading remain available instead of returning None.
            snapshot = handler.read_orbital_hud(
                session, game=game, cache=cache, fast_attitude=True,
            )
            if snapshot is not None:
                return snapshot, time.monotonic_ns()
        return None

    def read_fss(self, context: ProductContext, *, with_text: bool = True, opened: bool = False):
        """Scanner state and, when asked for, what its screen writes. ``opened``: it was opened since the last call."""
        from native import fss_bridge

        session, _cache = self._ensure_session(context)
        if opened:
            self._fss_signals = self._fss_screen = None
        if self._fss_signals is None:
            self._fss_signals = fss_bridge.FssSignals()
        ship = self._ship_hub.latest_snapshot() if self._ship_hub is not None else None
        snapshot = fss_bridge.read_fss_state(session, self._fss_signals, getattr(ship, 'near_body', None))
        if snapshot is None or not with_text:
            return snapshot, None
        if self._fss_screen is None:
            self._fss_screen = fss_bridge.FssScreen()
        return snapshot, self._fss_screen.read_text(session)

    def _ensure_ship_hub(self):
        if self._ship_hub is None:
            self._ship_hub = _loader._ship_state_hub_mod().ShipStateHub()
            if self._kept_radar is not None:
                self._ship_hub.radar_cache, self._kept_radar = self._kept_radar, None
        return self._ship_hub

    def _ensure_data_hub(self):
        if self._data_hub is None:
            ship_hub = self._ensure_ship_hub()
            self._data_hub = _loader._data_flow_hub_mod().DataFlowHub(
                status_bridge=ship_hub.status_bridge,
            )
        return self._data_hub

    def read_data_flow_snapshot(
        self,
        context: ProductContext,
        *,
        ship_snapshot=None,
        status_snapshot=None,
    ):
        """Read unified read-only DataFlowSnapshot + delta events via DataFlowHub."""
        session, _cache = self._ensure_session(context)
        hub = self._ensure_data_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        snap = hub.read_snapshot(
            session,
            game,
            ship_snapshot=ship_snapshot,
            status_snapshot=status_snapshot,
        )
        events = hub.drain_events()
        if snap is None and not events:
            return None
        # After a failed reading the hub returns the snapshot from before, which must not pass for a new one.
        return snap, events, time.monotonic_ns() if snap is None else int(snap.captured_mono * 1_000_000_000)

    def read_galaxy_map(self, context: ProductContext, **wanted):
        """Read the camera of the Galaxy Map and the stars around a place."""
        session, _cache = self._ensure_session(context)
        snap = self._ensure_data_hub().read_galaxy_map(session, {
            'pid': context.pid, 'creation': context.creation, 'path': context.executable, 'build_id': context.build_id}, **wanted)
        return None if snap is None else (snap, time.monotonic_ns())

    def read_system_map(self, context: ProductContext):
        """Read every place on the open System Map and its pointer."""
        session, _cache = self._ensure_session(context)
        snap = self._ensure_data_hub().read_system_map(session, {
            'pid': context.pid, 'creation': context.creation, 'path': context.executable, 'build_id': context.build_id})
        return None if snap is None else (snap, time.monotonic_ns())

    def read_docking_pad(
        self,
        context: ProductContext,
        *,
        read_component_when_inactive: bool = False,
    ):
        session, _cache = self._ensure_session(context)
        hub = self._ensure_ship_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        snapshot = hub.read_docking(
            session,
            game,
            read_component_when_inactive=read_component_when_inactive,
        )
        if snapshot is None:
            return None
        return snapshot, time.monotonic_ns()

    def read_combat_hud(self, context: ProductContext, *, max_attempts: int = 2, with_markers: bool = False):
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        from native.menu_watch_probe import PacketAnchorChanged as _default_anchor_exc
        anchor_exc = getattr(handler, 'PacketAnchorChanged', None) or _default_anchor_exc
        retry_excs = (anchor_exc,) if isinstance(anchor_exc, type) and issubclass(anchor_exc, Exception) else ()
        for _attempt in range(max(1, int(max_attempts))):
            try:
                snapshot = handler.read_combat_hud(session, game=game, cache=cache, **({'with_markers': True} if with_markers else {}))
            except retry_excs:
                snapshot = None
            if snapshot is not None:
                return snapshot, time.monotonic_ns()
        # Fallback: read CockpitHUDRingApp alone if TargetSightsApp churn invalidated the packet.
        try:
            snapshot = handler.read_combat_hud(
                session, game=game, cache=cache, include_target_sights=False,
            )
        except TypeError:
            return None
        except retry_excs:
            return None
        if snapshot is None:
            return None
        return snapshot, time.monotonic_ns()

    def read_survival_hud(self, context: ProductContext):
        handler = _loader._scaleform_handler()
        session, cache = self._ensure_session(context)
        game = {'pid': context.pid, 'creation': context.creation, 'path': context.executable}
        snapshot = handler.read_survival_hud(session, game=game, cache=cache)
        if snapshot is None:
            return None
        return snapshot, time.monotonic_ns()

    def read_collision_spatial(self, context: ProductContext):
        session, _cache = self._ensure_session(context)
        hub = self._ensure_ship_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        snapshot = hub.read_collision(session, game)
        if snapshot is None:
            return None
        return snapshot, time.monotonic_ns()

    def read_radar_snapshot(self, context: ProductContext):
        session, _cache = self._ensure_session(context)
        hub = self._ensure_ship_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        snapshot = hub.read_radar(session, game)
        if snapshot is None:
            return None
        return self._with_object_names(session, game, snapshot), time.monotonic_ns()

    def read_ground(self, context: ProductContext, source: str):
        """Where the SRV or the ship is, or None, and the new grids of the ground."""
        session, _cache = self._ensure_session(context)
        return self._ensure_ship_hub().read_ground(source, session, {'pid': context.pid, 'creation': context.creation, 'build_id': context.build_id})

    def read_ground_again(self, source: str) -> None:
        if self._ship_hub is not None:
            self._ship_hub.read_ground_again(source)

    def _with_object_names(self, session, game, snapshot):
        """Give the things around the ship and our turrets the game's own names. The radar goes on without them when they cannot be read."""
        around, turrets = getattr(snapshot, 'surroundings', None) or (), getattr(snapshot, 'turrets', None) or ()
        objects = (*around, *turrets)
        if not any(o.name_key for o in objects):
            return snapshot
        try:
            from native.surroundings import with_names

            texts = self._ensure_root_hub().localisation
            named = with_names(session, objects, lambda key: texts.resolve_text(session, game, f'${key};', drop_unresolved=True),
                               self._object_texts, time.monotonic())
        except Exception:
            return snapshot
        new = {'surroundings': named[:len(around)], 'turrets': named[len(around):]}
        return _dc_replace(snapshot, **{k: v for k, v in new.items() if getattr(snapshot, k, None)})

    def _ensure_root_hub(self):
        if self._root_hub is None:
            self._root_hub = _loader._root_hub_mod().UIRootHub()
        return self._root_hub

    def read_live_status(self, context: ProductContext):
        """Read live StatusManager directly from RAM (~0.16ms) via ShipStateHub."""
        session, _cache = self._ensure_session(context)
        hub = self._ensure_ship_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        snap = hub.read_status(session, game)
        if snap is None:
            return None
        return snap, time.monotonic_ns()

    def read_ship_state_snapshot(
        self,
        context: ProductContext,
        *,
        include_status: bool = True,
        include_collision: bool = False,
        include_docking: bool = False,
        include_radar: bool = False,
        include_telemetry: bool = True,
        include_components: bool = False,
    ):
        """Read unified direct-memory ShipStateSnapshot via ShipStateHub."""
        session, _cache = self._ensure_session(context)
        hub = self._ensure_ship_hub()
        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        snap = hub.read_snapshot(
            session,
            game,
            include_status=include_status,
            include_collision=include_collision,
            include_docking=include_docking,
            include_radar=include_radar,
            include_telemetry=include_telemetry,
            include_components=include_components,
        )
        if snap is None:
            return None
        return snap, time.monotonic_ns()

    def read_outfitting_root(self, context: ProductContext):
        """Read live /outfitting DataStore + 179k NativeLocalisation semantic view."""
        res = self.read_ui_root_snapshot(
            context,
            include_outfitting=True,
            include_mission_board=False,
            include_role_panel=False,
            include_player_data=False,
            include_audio_player=False,
            include_station_menu=False,
            include_external_panel=False,
            include_map_ui=False,
            include_codex=False,
            include_main_menu=False,
            include_extra_contexts=False,
            include_components=False,
        )
        if res is None or res[0].outfitting is None:
            return None
        return res[0].outfitting, res[1]

    def read_ui_root_snapshot(
        self,
        context: ProductContext,
        *,
        include_outfitting: bool = True,
        include_outfitting_items: bool = True,
        include_mission_board: bool = True,
        include_role_panel: bool = True,
        include_player_data: bool = True,
        include_audio_player: bool = True,
        include_station_menu: bool = True,
        include_external_panel: bool = True,
        include_map_ui: bool = True,
        include_codex: bool = True,
        include_main_menu: bool = True,
        include_powerplay: bool = False,
        include_extra_contexts: bool = True,
        include_components: bool = False,
        max_attempts: int = 2,
        timeout_ms: int = 3000,
    ):
        """Read unified direct-memory UIRootSnapshot inside one bounded collector packet."""
        from native.menu_watch_probe import PacketAnchorChanged
        from ..native_client import NativeReadError

        game = {
            'pid': context.pid,
            'creation': context.creation,
            'path': context.executable,
            'build_id': context.build_id,
        }
        attempts = max(1, int(max_attempts))
        budget_ms = max(100, int(timeout_ms))
        last_err: Exception | None = None
        for _attempt in range(attempts):
            session, _cache = self._ensure_session(context)
            hub = self._ensure_root_hub()
            fast = bool(getattr(session, 'supports_fast_packet', False))
            session.begin(6000, budget_ms, fast=fast)
            try:
                snap = hub.read_snapshot(
                    session,
                    game,
                    include_outfitting=include_outfitting,
                    include_outfitting_items=include_outfitting_items,
                    include_mission_board=include_mission_board,
                    include_role_panel=include_role_panel,
                    include_player_data=include_player_data,
                    include_audio_player=include_audio_player,
                    include_station_menu=include_station_menu,
                    include_external_panel=include_external_panel,
                    include_map_ui=include_map_ui,
                    include_codex=include_codex,
                    include_main_menu=include_main_menu,
                    include_powerplay=include_powerplay,
                    include_extra_contexts=include_extra_contexts,
                    include_components=include_components,
                )
                end_fn = getattr(session, 'end_retry', None) or getattr(session, 'end', None)
                end_res = end_fn() if callable(end_fn) else None
                if isinstance(end_res, dict) and end_res.get('validated', True) is not True:
                    continue
                return snap, time.monotonic_ns()
            except (PacketAnchorChanged, NativeReadError) as exc:
                last_err = exc
                continue
            finally:
                if getattr(session, 'packet_id', None) is not None:
                    try:
                        session.discard()
                    except Exception:
                        pass
        if last_err is not None:
            raise last_err
        return None

    def close(self) -> ProviderStopProof:
        session = self._session
        self._session = None
        self._cache = None
        if self._root_hub is not None:
            self._root_hub.invalidate()
            self._root_hub = None
            self._object_texts = {}
        if self._ship_hub is not None:
            radar = getattr(self._ship_hub, 'radar_cache', None)
            self._kept_radar = radar.carried_over() if hasattr(radar, 'carried_over') else None
            self._ship_hub.invalidate()
            self._ship_hub = None
        if self._data_hub is not None:
            self._data_hub.invalidate()
            self._data_hub = None
        if session is None:
            return ProviderStopProof(
                no_attach_verified=True,
                recovery_required=False,
                detail='ui_provider_collector_not_opened',
            )
        try:
            session.__exit__(None, None, None)
            return ProviderStopProof(
                no_attach_verified=True,
                recovery_required=False,
                detail='read_only_collector_closed_no_game_exit_requested',
            )
        except Exception as error:
            return ProviderStopProof(detail='ui_provider_close_' + type(error).__name__)
