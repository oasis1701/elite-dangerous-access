"""Low-speed precision coaching for tight spaces in normal space."""
from __future__ import annotations

import math
import time
from typing import Any

from .combat_arbiter import format_precision_speed_warning

PRECISION_SPEED_WARN_MS = 115.0
PRECISION_THROTTLE_WARN_RATIO = 0.65
PRECISION_SPEED_COOLDOWN_S = 12.0


def _is_finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


class ManeuverCoachingMonitor:
    """Cooldown tracker for normal-space precision coaching."""

    def __init__(self) -> None:
        self._last_precision_speed_warn_at: float = -1e9

    def reset(self) -> None:
        self._last_precision_speed_warn_at = -1e9

    def evaluate(
        self,
        compass_snap: Any,
        *,
        speed_ms: float | None = None,
        throttle_ratio: float | None = None,
        prox_active: bool = False,
        waypoint_active: bool = False,
        supercruise: bool = False,
        docked: bool = False,
        verbosity: str = 'normal',
        now_mono: float | None = None,
        bindings: Any = None,
    ) -> list[tuple[str, int, str]]:
        """Return the slow-down cue when flying fast near obstacles or a course waypoint."""
        if docked or supercruise or verbosity == 'quiet':
            return []

        now = time.monotonic() if now_mono is None else float(now_mono)
        alerts: list[tuple[str, int, str]] = []

        # Low-speed precision warning near obstacles or active course waypoints.
        high_speed = (
            (_is_finite_number(speed_ms) and abs(float(speed_ms)) >= PRECISION_SPEED_WARN_MS)
            or (_is_finite_number(throttle_ratio) and abs(float(throttle_ratio)) >= PRECISION_THROTTLE_WARN_RATIO)
        )
        if (
            (prox_active or waypoint_active)
            and high_speed
            and (now - self._last_precision_speed_warn_at) >= PRECISION_SPEED_COOLDOWN_S
        ):
            self._last_precision_speed_warn_at = now
            alerts.append((format_precision_speed_warning(bindings), 65, 'flight:precision_speed_warning'))

        return alerts
