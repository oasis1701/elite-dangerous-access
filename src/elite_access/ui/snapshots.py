"""UIProvider telemetry monitoring controls and snapshot request/cache APIs."""
from __future__ import annotations

import time


class SnapshotsMixin:
    def request_hud_snapshot(self, *, topic: str = 'all', timeout: float = 0.8):
        """Request a fresh on-demand HUD telemetry snapshot on the single collector worker."""
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            self._hud_req_topic = topic
            self._hud_done_event.clear()
            self._hud_req_event.set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        if not self._hud_done_event.wait(timeout):
            return self.latest_hud_snapshot(max_age_s=2.0, topic=topic)
        return self.latest_hud_snapshot(max_age_s=2.0, topic=topic)

    def latest_hud_snapshot(self, *, max_age_s: float = 2.0, topic: str | None = None):
        now_ns = time.monotonic_ns()
        max_age_ns = int(max_age_s * 1_000_000_000)
        with self._lock:
            if topic is None:
                snap = self._last_hud_snapshot
                ts = self._last_hud_ns
            else:
                entry = self._hud_cache.get(topic)
                valid_entry = entry if (entry is not None and 0 <= now_ns - entry[1] <= max_age_ns) else None
                if topic == 'all':
                    return valid_entry[0] if valid_entry is not None else None
                all_entry = self._hud_cache.get('all')
                valid_all = all_entry if (all_entry is not None and 0 <= now_ns - all_entry[1] <= max_age_ns) else None
                if valid_entry is not None and valid_all is not None:
                    return valid_all[0] if valid_all[1] > valid_entry[1] else valid_entry[0]
                if valid_entry is not None:
                    return valid_entry[0]
                if valid_all is not None:
                    return valid_all[0]
                return None
        if snap is None or ts is None:
            return None
        if 0 <= now_ns - ts <= max_age_ns:
            return snap
        return None

    def set_compass_streaming(self, enabled: bool, *, callback=None) -> None:
        """Enable or disable ~15 Hz compass polling on the single collector worker."""
        with self._lock:
            self._compass_streaming = bool(enabled)
            if callback is not None or not enabled:
                self._compass_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def set_hud_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 1.25,
        topic: str = 'distance',
    ) -> None:
        """Enable lightweight periodic HUD telemetry polling while flying."""
        clean_topic = topic if isinstance(topic, str) and topic.strip() else 'distance'
        with self._lock:
            self._hud_monitor_enabled = bool(enabled)
            self._hud_monitor_interval_s = max(0.35, float(interval_s))
            self._hud_monitor_topic = clean_topic
            if callback is not None or not enabled:
                self._hud_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def set_ship_computer_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 1.0,
    ) -> None:
        """Enable lightweight periodic CockpitInfoPanelApp ship computer monitoring."""
        with self._lock:
            self._sc_monitor_enabled = bool(enabled)
            self._sc_monitor_interval_s = max(0.2, float(interval_s))
            if callback is not None or not enabled:
                self._sc_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def reset_ship_computer_state(self) -> None:
        """Reset cached ship-computer log cursor across LoadGame / Died / Resurrect."""
        with self._lock:
            self._sc_last_log_index = None
            self._sc_reset_pending = True
            self._last_sc_snapshot = None
            self._last_sc_ns = None
            self._wake.set()

    def request_ship_computer_snapshot(self, *, timeout: float = 0.6):
        """Request one fresh ShipComputerSnapshot on the single collector worker.

        Returns the newly read snapshot only if a fresh read completed; returns ``None``
        on timeout or read failure so callers never replay a stale cached snapshot.
        """
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            start_seq = self._sc_read_seq
            self._sc_done_event.clear()
            self._sc_req_event.set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        if not self._sc_done_event.wait(timeout):
            return None
        with self._lock:
            if self._sc_read_seq <= start_seq:
                return None
            return self._last_sc_snapshot

    def latest_ship_computer_snapshot(self, *, max_age_s: float = 2.0):
        with self._lock:
            snap = self._last_sc_snapshot
            ts = self._last_sc_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def request_compass_snapshot(self, *, timeout: float = 0.5):
        """Request one immediate CompassSnapshot on the single collector worker."""
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            self._compass_done_event.clear()
            self._compass_req_event.set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        self._compass_done_event.wait(timeout)
        return self.latest_compass_snapshot(max_age_s=1.5)

    def latest_compass_snapshot(self, *, max_age_s: float = 1.5):
        with self._lock:
            snap = self._last_compass_snapshot
            ts = self._last_compass_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def set_orbital_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 0.14,
    ) -> None:
        """Enable lightweight periodic OrbitalHudApp attitude/altitude polling near planets."""
        with self._lock:
            self._orbital_monitor_enabled = bool(enabled)
            self._orbital_monitor_interval_s = max(0.08, float(interval_s))
            if callback is not None or not enabled:
                self._orbital_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def request_orbital_snapshot(self, *, timeout: float = 0.6):
        """Request one fresh full OrbitalHudSnapshot on the single collector worker."""
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            start_seq = self._orbital_read_seq
            self._orbital_done_event.clear()
            self._orbital_req_event.set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        if not self._orbital_done_event.wait(timeout):
            return None
        with self._lock:
            if self._orbital_read_seq <= start_seq:
                return None
            return self._last_orbital_snapshot

    def latest_orbital_snapshot(self, *, max_age_s: float = 2.0, full_only: bool = False):
        with self._lock:
            snap = self._last_full_orbital_snapshot if full_only else self._last_orbital_snapshot
            ts = self._last_full_orbital_ns if full_only else self._last_orbital_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def set_docking_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 0.25,
    ) -> None:
        """Enable lightweight periodic pure-RPM DockingHudCtrl/ShipDockingComponent polling."""
        with self._lock:
            self._docking_monitor_enabled = bool(enabled)
            self._docking_monitor_interval_s = max(0.08, float(interval_s))
            if callback is not None or not enabled:
                self._docking_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def request_docking_snapshot(self, *, timeout: float = 0.6):
        """Request one fresh DockingPadSnapshot on the single collector worker."""
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            start_seq = self._docking_read_seq
            self._docking_done_event.clear()
            self._docking_req_event.set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        if not self._docking_done_event.wait(timeout):
            return None
        with self._lock:
            if self._docking_read_seq <= start_seq:
                return None
            return self._last_docking_snapshot

    def latest_docking_snapshot(self, *, max_age_s: float = 2.0):
        with self._lock:
            snap = self._last_docking_snapshot
            ts = self._last_docking_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def set_collision_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 0.28,
    ) -> None:
        """Enable lightweight periodic pure-RPM CollisionWarning + 3D transform polling."""
        with self._lock:
            self._collision_monitor_enabled = bool(enabled)
            self._collision_monitor_interval_s = max(0.12, float(interval_s))
            if callback is not None or not enabled:
                self._collision_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def latest_collision_snapshot(self, *, max_age_s: float = 2.0):
        with self._lock:
            snap = self._last_collision_snapshot
            ts = self._last_collision_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def set_radar_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 0.35,
    ) -> None:
        """Enable lightweight periodic pure-RPM RadarRenderSystem 3D radar polling."""
        with self._lock:
            self._radar_monitor_enabled = bool(enabled)
            self._radar_monitor_interval_s = max(0.05, float(interval_s))
            if callback is not None or not enabled:
                self._radar_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def latest_radar_snapshot_with_timestamp(self, *, max_age_s: float = 2.0):
        with self._lock:
            snap = self._last_radar_snapshot
            ts = self._last_radar_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap, ts
        return None

    def latest_radar_snapshot(self, *, max_age_s: float = 2.0):
        pair = self.latest_radar_snapshot_with_timestamp(max_age_s=max_age_s)
        return pair[0] if pair is not None else None

    def set_combat_survival_monitoring(
        self,
        enabled: bool,
        *,
        callback=None,
        interval_s: float = 0.9,
        read_combat: bool = True,
    ) -> None:
        """Enable lightweight periodic CombatHudSnapshot & SurvivalHudSnapshot polling."""
        with self._lock:
            self._cs_monitor_enabled = bool(enabled)
            self._cs_monitor_interval_s = max(0.25, float(interval_s))
            self._cs_monitor_read_combat = bool(read_combat)
            if callback is not None or not enabled:
                self._cs_monitor_callback = callback if enabled else None
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def request_combat_snapshot(self, *, timeout: float = 0.6):
        """Request one fresh CombatHudSnapshot on the single collector worker."""
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            start_seq = self._combat_read_seq
            self._combat_done_event.clear()
            self._combat_req_event.set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        if not self._combat_done_event.wait(timeout):
            return None
        with self._lock:
            if self._combat_read_seq <= start_seq:
                return None
            return self._last_combat_snapshot

    def latest_combat_snapshot(self, *, max_age_s: float = 2.5):
        with self._lock:
            snap = self._last_combat_snapshot
            ts = self._last_combat_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def _request_fresh(self, name: str, timeout: float, **wanted):
        """Ask the collector worker for one new reading of ``name`` and wait for it. ``_serve_request`` is the other end.

        A reading that was already under way does not count, because it was made before and maybe for something else. One caller at a time.
        """
        done, until = getattr(self, f'_{name}_done_event'), time.monotonic() + timeout
        with self._lock:
            thread = self._thread
            if (thread is None or not thread.is_alive() or self._cancel.is_set()
                    or (self._host_stop is not None and self._host_stop.is_set())):
                return None
            needed = self._fresh_turns.get(name, 0) + 1
            self._fresh_wanted[name] = wanted
            getattr(self, f'_{name}_req_event').set()
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()
        while True:
            with self._lock:
                turn, answer = self._fresh_answers.get(name, (0, None))
                if turn >= needed:
                    return answer
                done.clear()
            if self._cancel.is_set() or not done.wait(max(0.0, until - time.monotonic())):
                return None

    def request_survival_snapshot(self, *, timeout: float = 0.6):
        """Request one fresh SurvivalHudSnapshot on the single collector worker."""
        return self._request_fresh('survival', timeout)

    def request_galaxy_map_snapshot(self, *, timeout: float = 1.5):
        """Request the Galaxy Map's camera and wait for it."""
        return self._request_fresh('galaxy_map', timeout)

    def poll_galaxy_map(self, **wanted):
        """The last reading of the Galaxy Map, without waiting. Asks for a new one, which a later call gets.

        ``wanted`` can be the stars within ``radius`` ``around`` a place, and ``systems`` by their address. The reading says when it was
        made and around which place, so the caller can tell whether it is the one that was asked for.
        """
        with self._lock:
            if wanted or not self._galaxy_map_req_event.is_set():
                self._fresh_wanted['galaxy_map'] = wanted
                self._galaxy_map_req_event.set()
                self._wake.set()
            return self._last_galaxy_map_snapshot

    def poll_system_map(self):
        """The answer to the last look at the System Map, without waiting, and asks for the next. None when the map was closed then."""
        with self._lock:
            self._ask_again('system_map')
            return self._fresh_answers.get('system_map', (0, None))[1]

    def request_nav_list(self, *, timeout: float = 1.0):
        """Request every row of the open Navigation tab, or the name in its Details window, and wait for it."""
        return self._request_fresh('nav_list', timeout)

    def poll_nav_list(self, *, since: float, again: bool):
        """The last reading of the Navigation tab made after ``since`` on the monotonic clock, without waiting. ``again`` asks for a new one."""
        with self._lock:
            if again:
                self._ask_again('nav_list')
            made = self._last_nav_list_ns
            return self._last_nav_list_snapshot if made is not None and made >= since * 1_000_000_000 else None

    def _ask_again(self, name: str) -> None:
        """Ask for one more reading, unless one is waiting already. The caller holds the lock."""
        asked = getattr(self, f'_{name}_req_event')
        if not asked.is_set():
            self._fresh_wanted[name] = {}
            asked.set()
            self._wake.set()

    def latest_survival_snapshot(self, *, max_age_s: float = 2.5):
        with self._lock:
            snap = self._last_survival_snapshot
            ts = self._last_survival_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def latest_data_flow_snapshot(self, *, max_age_s: float = 15.0):
        """Return latest read-only DataFlowSnapshot from DataFlowHub (or None if stale)."""
        with self._lock:
            snap = self._last_data_flow_snapshot
            ts = self._last_data_flow_ns
        if snap is None or ts is None:
            return None
        if 0 <= time.monotonic_ns() - ts <= int(max_age_s * 1_000_000_000):
            return snap
        return None

    def query_data_flow(self, domain: str, *, max_age_s: float = 15.0):
        """Query a single domain view from the latest DataFlowSnapshot."""
        snap = self.latest_data_flow_snapshot(max_age_s=max_age_s)
        if snap is None:
            return None
        return snap.query(domain)

    def drain_data_flow_events(self) -> list:
        """Drain all pending native state-delta events produced by DataFlowHub."""
        with self._lock:
            out = list(self._data_flow_events)
            self._data_flow_events.clear()
            return out
