"""What the mod says by itself while the pilot drives: the throttle, the hull, standing still and lying on a side.

It knows the game only by the states it is given, one for each reading of the gauges. The times and limits are our own choices.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from ..i18n import pick, t

REST_S = 0.25  # two readings of the gauges with the same throttle
LEAST_CHANGE_PCT = 3  # a flight stick trembles
NEARLY_ZERO = 0.015
HULL_REST_S = 0.5
STUCK_THROTTLE, STUCK_MS = 0.05, 0.3
STUCK_S, STUCK_AGAIN_S = 2.0, 10.0
ON_ITS_SIDE_DEG, UPRIGHT_DEG = 70.0, 45.0  # the owner's SRV lay at 109 degrees. Slopes to drive on are less steep than 40
ON_ITS_SIDE_S, UPRIGHT_S = 1.0, 0.5
BOARD_S, BOARD_AGAIN_S = 0.25, 2.0  # how long the light has to be on, and how long off before it counts as new

Line = tuple[str, int, str]  # text, priority and key


@dataclass(frozen=True)
class DriveState:
    throttle: float | None  # the lever between -1 and 1, as on the gauge
    hull_pct: int | None
    forward_ms: float
    lean_deg: float | None  # between the roof and straight up. None in the air
    braking: bool  # the hand brake is on, or the brake key is held
    can_board: bool | None = None  # the light next to "Board Ship" on the gauges


class DriveSpeech:
    def __init__(self) -> None:
        self._throttle_said: int | None = None
        self._hull_said: int | None = None
        self._hull_seen: int | None = None
        self._tipped = False
        self._board_said: bool | None = None
        self.pause()

    def pause(self) -> None:
        """Nothing was read for a while. Whatever takes time starts anew, and what was said stays said."""
        self._throttle_next: tuple[int, float] | None = None
        self._dropped_at: float | None = None
        self._stuck_since: float | None = None
        self._stuck_said: float | None = None
        self._leaning: tuple[bool, float] | None = None
        self._board_since: float | None = None

    @property
    def knows_hull(self) -> bool:
        return self._hull_seen is not None

    def update(self, state: DriveState, now: float) -> list[Line]:
        return [*self._throttle(state, now), *self._hull(state, now), *self._stance(state, now), *self._standing(state, now), *self._boarding(state, now)]

    def _throttle(self, state: DriveState, now: float) -> list[Line]:
        if state.throttle is None or not math.isfinite(state.throttle):
            return []
        pct = 0 if abs(state.throttle) < NEARLY_ZERO else round(state.throttle * 100)
        if self._throttle_said is None:
            self._throttle_said = pct
        if abs(pct - self._throttle_said) < LEAST_CHANGE_PCT and (pct != 0 or self._throttle_said == 0):
            self._throttle_next = None
            return []
        if self._throttle_next is None or abs(pct - self._throttle_next[0]) > 1:
            self._throttle_next = (pct, now)
        if now - self._throttle_next[1] < REST_S:
            return []
        from native.scaleform.hud.telemetry_format import format_throttle_value
        self._throttle_said, self._throttle_next = pct, None
        text = format_throttle_value(max(-1.0, min(1.0, pct / 100)))
        return [(text, 50, 'srv:throttle')] if text else []

    def _hull(self, state: DriveState, now: float) -> list[Line]:
        hull = state.hull_pct
        if hull is None:
            return []
        before, self._hull_seen = self._hull_seen, hull
        if self._hull_said is None or hull > self._hull_said:
            self._hull_said = hull
        if hull == self._hull_said:
            self._dropped_at = None
            return []
        if self._dropped_at is None or before is None or hull < before:
            self._dropped_at = now
        if now - self._dropped_at < HULL_REST_S:
            return []
        self._hull_said, self._dropped_at = hull, None
        return [(t('선체 {pct}퍼센트', 'Hull {pct} percent', pct=hull), 80, 'srv:hull')]

    def _stance(self, state: DriveState, now: float) -> list[Line]:
        lean = state.lean_deg
        tips = None if lean is None else True if lean > ON_ITS_SIDE_DEG else False if lean < UPRIGHT_DEG else None
        if tips is None or tips == self._tipped:
            self._leaning = None
            return []
        if self._leaning is None or self._leaning[0] != tips:
            self._leaning = (tips, now)
        if now - self._leaning[1] < (ON_ITS_SIDE_S if tips else UPRIGHT_S):
            return []
        self._tipped, self._leaning = tips, None
        if tips:
            return [(pick('옆으로 넘어짐', 'On its side'), 80, 'srv:stance')]
        return [(pick('바로 섬', 'Upright'), 60, 'srv:stance')]

    def _boarding(self, state: DriveState, now: float) -> list[Line]:
        """The light was on 9 meters from the ship and off when the owner had driven away (27 December 2026)."""
        if state.can_board is None or state.can_board == self._board_said:
            self._board_since = None
            return []
        if self._board_said is None:  # the SRV has just come out, so of course it can go back in
            self._board_said = state.can_board
            return []
        self._board_since = now if self._board_since is None else self._board_since
        if now - self._board_since < (BOARD_S if state.can_board else BOARD_AGAIN_S):
            return []
        self._board_said, self._board_since = state.can_board, None
        return [(pick('함선 탑승', 'Board Ship'), 60, 'srv:board')] if state.can_board else []

    def _standing(self, state: DriveState, now: float) -> list[Line]:
        """A speed is set, and the SRV does not get away."""
        stuck = (state.throttle is not None and abs(state.throttle) > STUCK_THROTTLE and abs(state.forward_ms) < STUCK_MS
                 and not state.braking and state.lean_deg is not None and state.lean_deg <= ON_ITS_SIDE_DEG)
        if not stuck:
            self._stuck_since = self._stuck_said = None
            return []
        if self._stuck_since is None:
            self._stuck_since = now
        if now - self._stuck_since < STUCK_S or (self._stuck_said is not None and now - self._stuck_said < STUCK_AGAIN_S):
            return []
        self._stuck_said = now
        return [(pick('움직이지 않음', 'Not moving'), 60, 'srv:stuck')]
