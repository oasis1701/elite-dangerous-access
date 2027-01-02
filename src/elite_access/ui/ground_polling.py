"""Polling of the ground: where the ship or the SRV is, and a few grids of the ground at a time."""
from __future__ import annotations

import time


class GroundPollingMixin:
    def set_ground_monitoring(self, source: str, callback=None, *, interval_s: float = 0.15) -> None:
        """``source`` is 'srv' or 'ship', and only one of them has something to read at a time. Without a callback it is switched off.

        ``callback`` gets the reading and the new grids on the provider's thread. Without an SRV or a ship over the ground the reading is
        None. When the callback returns True, all grids are read again."""
        with self._lock:
            if callback is None:
                self._ground_callbacks.pop(source, None)
            else:
                self._ground_callbacks[source] = callback
                self._ground_interval_s = max(0.05, float(interval_s))
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def _ground_wait_s(self, loop_state) -> float | None:
        """How long until the next reading, or None while nobody asks for one."""
        with self._lock:
            return loop_state.last_ground_poll + self._ground_interval_s - time.monotonic() if self._ground_callbacks else None

    def _poll_ground(self, reader, loop_state) -> None:
        with self._lock:
            callbacks = tuple(self._ground_callbacks.items())
        wait, read = self._ground_wait_s(loop_state), getattr(reader, 'read_ground', None)
        if wait is None or wait > 0.0 or not callable(read):
            return
        if self._input_gate is not None and not self._input_gate.is_foreground_active():
            return
        loop_state.last_ground_poll = time.monotonic()
        for source, callback in callbacks:
            try:
                if callback(*read(self._context, source)):
                    reader.read_ground_again(source)
            except Exception:
                pass
