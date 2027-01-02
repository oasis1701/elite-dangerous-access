"""How much slower or faster the ship flies than its target. The game has no display for this, so the limits are our own choice.

A line comes for a new target once it has been the target for a moment, when the comparison changes, and as an answer whenever the pilot has changed the speed. The target changes
its own speed all the time, so that alone gives no new number.
"""
from __future__ import annotations

from .i18n import pick, t

MATCHED_MPS = 10.0  # the speeds count as matched from this difference down
UNMATCHED_MPS = 20.0  # and as long as it stays below this one
FIRST_S = 2.0  # how long a ship must be the target first, so that its name comes before and fast switching stays free of speeds
HOLD_S = 1.5  # how long a new comparison must last before it is said
GAP_S = 3.0  # the least time between two lines, when the target's speed made the change
OWN_CHANGE_MPS = 10.0  # a change of our own speed that deserves an answer
STEADY_MPS = 3.0  # our speed has settled when it stays within this
STEADY_S = 0.8  # for this long
ANSWER_GAP_S = 1.5  # the least time between a line and such an answer


class SpeedMatch:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._target = 0
        self._target_at = 0.0
        self._said: str | None = None
        self._said_at = 0.0
        self._said_own = 0.0
        self._next: str | None = None
        self._since = 0.0
        self._level: float | None = None  # our speed since it last changed, and from when on
        self._level_at = 0.0

    def update(self, now: float, target: int, own_mps: float | None, target_mps: float | None) -> str | None:
        """The line to say now, or None."""
        if not target or own_mps is None or target_mps is None:
            self._next = self._level = None  # what was seen before a gap does not count as lasting
            return None
        if target != self._target:
            self.reset()
            self._target, self._target_at = target, now
        gap = own_mps - target_mps
        limit = UNMATCHED_MPS if self._said == 'matched' else MATCHED_MPS
        state = 'matched' if abs(gap) <= limit else 'faster' if gap > 0.0 else 'slower'
        if state != self._next:
            self._next, self._since = state, now
        if self._level is None or abs(own_mps - self._level) > STEADY_MPS:
            self._level, self._level_at = own_mps, now
        if self._said is None and now - self._target_at < FIRST_S:
            return None
        waited = now - self._said_at
        changed = state != self._said and now - self._since >= HOLD_S and waited >= GAP_S
        answer = abs(own_mps - self._said_own) >= OWN_CHANGE_MPS and now - self._level_at >= STEADY_S and waited >= ANSWER_GAP_S
        if self._said is not None and not changed and not answer:
            return None
        self._said, self._said_at, self._said_own = state, now, own_mps
        return _text(state, round(abs(gap)))


def _text(state: str, difference: int) -> str:
    if state == 'matched':
        return pick('표적과 속도 일치', 'Matched speed with target')
    if state == 'slower':
        return t('표적보다 {n} 느림', '{n} slower than target', n=difference)
    return t('표적보다 {n} 빠름', '{n} faster than target', n=difference)
