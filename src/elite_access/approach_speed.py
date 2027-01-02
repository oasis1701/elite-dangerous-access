"""Speed advice for a hand-flown Supercruise approach, based on distance divided by speed.

The HUD's ``_desired`` speed value is not the throttle position in Supercruise. With the
throttle untouched under Supercruise Assist it slid from 0.44 to 0.10 as the ship slowed, so it
cannot tell whether the pilot has slowed down. Distance divided by speed can. It holds near 7
seconds when the speed is right and keeps falling when it is not.
"""
from __future__ import annotations

from .i18n import plural_en, t

SLOW_DOWN_S = 11.5
RIGHT_S = 8.0
TOO_FAST_S = 5.2
RECOVERED_S = 6.5
SLOW_AGAIN_S = 16.0
# A settled approach drifts between about 6.5 and 7.9 seconds, so speeding up again counts
# only below this.
SPEEDING_UP_S = 6.6
# Seconds lost per second of flight. Below this the speed is settling by itself.
_STEADY_RATE = 0.25
_RECOVERING_RATE = -0.1

Alert = tuple[str, int, str]


def _at_current_speed(seconds: float) -> str:
    count = max(1, round(seconds))
    return t('현재 속도로 {ko}초', '{en} at current speed', ko=count, en=plural_en(count, 'second'))


class ApproachSpeedCoach:
    """Say when to slow down, when the speed is right and when it is too fast.

    Each line carries the figure sighted pilots watch, distance divided by current speed. The
    target is about 7 seconds. "Slow down" is spoken again each time the pilot speeds up after
    the speed was right or slow.
    """

    def __init__(self, *, repeat_s: float = 8.0) -> None:
        self._repeat_s = float(repeat_s)
        self.reset()

    def reset(self) -> None:
        self._prev: tuple[float, float] | None = None
        self._slow_down_due = True
        self._right_due = True
        self._settled = False
        self._slow_down_at: float | None = None
        self._too_fast_at: float | None = None
        self._recovering = False

    def _elapsed(self, since: float | None, now: float) -> bool:
        return since is None or now - since >= self._repeat_s

    def _right(self, seconds: float) -> Alert:
        self._recovering = self._right_due = False
        self._slow_down_due = self._settled = True
        return f"{t('속도 적정', 'Speed is right')}, {_at_current_speed(seconds)}", 70, 'flight:speed_right'

    def update(self, seconds: float, now: float, *, can_overshoot: bool, hud_warning: bool = False) -> Alert | None:
        """``can_overshoot`` is False while the ship is slow enough to drop at any distance."""
        prev, self._prev = self._prev, (seconds, now)
        rate = (prev[0] - seconds) / (now - prev[1]) if prev is not None and now > prev[1] else None
        falling = rate is None or rate > _STEADY_RATE

        if self._recovering and seconds >= RECOVERED_S:
            return self._right(seconds)
        if seconds > SLOW_AGAIN_S:
            self._slow_down_due = self._right_due = True
            self._settled = False
            return None
        if seconds <= TOO_FAST_S:
            slowing = rate is not None and rate <= _RECOVERING_RATE
            if can_overshoot and not slowing and not hud_warning and self._elapsed(self._too_fast_at, now):
                self._too_fast_at = now
                self._recovering = True
                return f"{t('접근 과속', 'Too fast')}, {_at_current_speed(seconds)}", 80, 'flight:too_fast'
            return None
        if falling:
            # Slow enough to drop at once, the figure drifts down by itself in the last seconds.
            limit = (SPEEDING_UP_S if can_overshoot else 0.0) if self._settled else SLOW_DOWN_S
            if seconds <= limit and self._slow_down_due and self._elapsed(self._slow_down_at, now):
                self._slow_down_at = now
                self._slow_down_due = self._settled = False
                self._right_due = True
                return f"{t('감속하세요', 'Slow down')}, {_at_current_speed(seconds)}", 80, 'flight:slow_down'
        elif seconds <= RIGHT_S and self._right_due and not self._recovering:
            return self._right(seconds)
        return None
