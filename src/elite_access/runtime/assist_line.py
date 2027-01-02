"""Says whether Supercruise Assist flies the ship, waits for it to line up, or is off.

The game's status flag only says that the assist flies right now. After an overshoot it goes off although the
assist is still switched on for the destination (measured 2026-12-24), and "disengaged" was wrong then.

While it waits, the screen says why, and so does this line. The reason can come later than the state, or change.
"""
from __future__ import annotations

import time

from ..destination import supercruise_assist_reason, supercruise_assist_state, supercruise_assist_waiting_text
from ..i18n import pick

SETTLE_S = 1.0  # our own choice: switching it on while lined up says "active" and not "waiting" first
REASON_S = 2.0  # our own choice: this long the line waits for the reason, so that both are said at once
NO_READING_S = 4.0  # without a fresh reading of the ship by then, the last one has to do


class AssistLineMixin:
    """Belongs to the worker. Only its own thread calls these."""

    def _poll_assist_line(self, now: float | None = None) -> None:
        if self.engine is None or not self._is_in_game_cockpit():
            return
        now = time.monotonic() if now is None else now
        state = supercruise_assist_state(self)
        if state is None:
            return
        said = getattr(self, '_assist_said', None)
        if said is None:
            self._assist_said = state  # as the mod found it, which is no news
            return
        if state == said:
            self._assist_next = None
            if state == 'waiting':
                self._say_new_reason(now)
            return
        if getattr(self, '_assist_next', None) != state:
            self._assist_next, self._assist_since = state, now
        if state != 'active':  # the flag is quick, but whether the assist is still switched on is read once a second
            waited = now - self._assist_since
            ship = self._latest_ship_state_snapshot()
            read_at = float(getattr(ship, 'captured_mono', 0.0) or 0.0)
            if waited < SETTLE_S or (read_at <= self._assist_since and waited < NO_READING_S):
                return
            if state == 'waiting' and waited < REASON_S and supercruise_assist_reason(self) is None:
                return
        self._assist_said, self._assist_next = state, None
        self._assist_reason = self._assist_reason_next = supercruise_assist_reason(self) if state == 'waiting' else None
        if getattr(getattr(self, 'controller', None), 'verbosity', 'normal') == 'quiet':
            return
        text, key = {
            'active': (pick('슈퍼크루즈 어시스트 활성화', 'Supercruise Assist active'), 'ship:sca'),
            'waiting': (supercruise_assist_waiting_text(self), 'ship:sca:waiting'),
            'off': (pick('슈퍼크루즈 어시스트 해제', 'Supercruise Assist off'), 'ship:sca'),
        }[state]
        self.deliver([self.engine.make_message(text, 50, key, scope='status')])

    def _say_new_reason(self, now: float) -> None:
        """While the assist waits, say a reason that is new and stays. A prompt that goes away is no news."""
        reason = supercruise_assist_reason(self)
        if reason is None or reason == getattr(self, '_assist_reason', None):
            self._assist_reason_next = None
            return
        if getattr(self, '_assist_reason_next', None) != reason:
            self._assist_reason_next, self._assist_reason_since = reason, now
        if now - self._assist_reason_since < SETTLE_S:
            return
        self._assist_reason, self._assist_reason_next = reason, None
        if getattr(getattr(self, 'controller', None), 'verbosity', 'normal') != 'quiet':
            text = supercruise_assist_waiting_text(self)
            self.deliver([self.engine.make_message(text, 50, 'ship:sca:waiting', scope='status')])
