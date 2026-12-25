"""Whether the ship flies slower, faster or as fast as its target. The game has no display for this, so the limits are our own choice.

They were tried on two recorded fights, 25 minutes together, and gave 37 lines.
"""
from __future__ import annotations

from .i18n import pick

MATCHED_MPS = 10.0  # the speeds count as matched from this difference down
UNMATCHED_MPS = 20.0  # and as long as it stays below this one
HOLD_S = 1.5  # how long a change must last before it is said
GAP_S = 3.0  # the least time between two lines about the same target


class SpeedMatch:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._target = 0
        self._said: str | None = None
        self._said_at = 0.0
        self._next: str | None = None
        self._since = 0.0

    def update(self, now: float, target: int, own_mps: float | None, target_mps: float | None) -> str | None:
        """'slower', 'faster' or 'matched' when it has to be said: at once for a new target, later only after a lasting change."""
        if not target or own_mps is None or target_mps is None:
            self._next = None  # what was seen before a gap does not count as lasting
            return None
        if target != self._target:
            self.reset()
            self._target = target
        gap = own_mps - target_mps
        limit = UNMATCHED_MPS if self._said == 'matched' else MATCHED_MPS
        state = 'matched' if abs(gap) <= limit else 'faster' if gap > 0.0 else 'slower'
        if state != self._next:
            self._next, self._since = state, now
        if state == self._said:
            return None
        if self._said is not None and (now - self._since < HOLD_S or now - self._said_at < GAP_S):
            return None
        self._said, self._said_at = state, now
        return state


def speed_match_text(state: str) -> str:
    return {
        'slower': pick('표적보다 느림', 'Slower than target'),
        'faster': pick('표적보다 빠름', 'Faster than target'),
        'matched': pick('표적과 속도 일치', 'Matched speed with target'),
    }[state]
