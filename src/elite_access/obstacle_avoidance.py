"""Obstacle avoidance guidance and lightweight 3D flight trajectory recorder.

Consumes pure read-only ``CollisionSpatialSnapshot`` updates from
``native.collision_bridge`` and provides two focused capabilities:
1. ``ObstacleAvoidanceAdvisor``: translates live forward obstruction / imminent
   impact distance (meters) and obstacle wall surface normal into concise,
   bilingual (KO/EN) evasion directives with hysteresis and cooldown so NVDA
   speech stays urgent, actionable, and never spams.
2. ``FlightTrajectoryRecorder``: emits compact 3D world-space trajectory samples
   ``(x, y, z, fwd, up, step_m, total_m, speed_mps, impact/prox state)`` into
   ``observations.jsonl`` only on meaningful movement or state transitions,
   safely resetting segments across respawns/teleports.
"""
from __future__ import annotations

import math
import time
from typing import Any

from .i18n import pick


_ESCAPE_LABELS: dict[str, tuple[str, str]] = {
    'up': ('위로 회피', 'evade up'),
    'down': ('아래로 회피', 'evade down'),
    'left': ('왼쪽으로 회피', 'evade left'),
    'right': ('오른쪽으로 회피', 'evade right'),
    'up_left': ('왼쪽 위로 회피', 'evade up left'),
    'up_right': ('오른쪽 위로 회피', 'evade up right'),
    'down_left': ('왼쪽 아래로 회피', 'evade down left'),
    'down_right': ('오른쪽 아래로 회피', 'evade down right'),
    'reverse': ('감속 또는 후진', 'reverse throttle'),
    'away': ('방향 전환', 'turn away'),  # a flat surface that is still far away
}

# The game says when something is close (its proximity warning, or its stronger obstacle warning). These two are our own.
CLOSE_GAP_S = 1.5  # at least this long between a warning and the one for being close
CLOSE_OVER_S = 3.0  # not close for this long, and the next time counts as new


def format_escape_directive(code: str | None) -> str | None:
    """Format a normalized escape direction code into bilingual KO/EN directive text."""
    if not code:
        return None
    pair = _ESCAPE_LABELS.get(str(code))
    if pair is None:
        return None
    return pick(pair[0], pair[1])


def _format_distance_m(dist_m: float) -> str:
    if dist_m >= 995.0:
        return pick(f'{dist_m / 1000.0:.1f}킬로미터', f'{dist_m / 1000.0:.1f} kilometers')
    if dist_m >= 100.0:
        rounded = int(round(dist_m / 10.0) * 10)
    elif dist_m >= 20.0:
        rounded = int(round(dist_m / 5.0) * 5)
    else:
        rounded = max(1, int(round(dist_m)))
    return pick(f'{rounded}미터', '1 meter' if rounded == 1 else f'{rounded} meters')


class ObstacleAvoidanceAdvisor:
    """Stateful advisor turning native CollisionWarning snapshots into actionable evasion alerts."""

    def __init__(
        self,
        *,
        impact_repeat_s: float = 3.2,
        obstruction_repeat_s: float = 4.0,
        direction_change_min_s: float = 1.2,
    ) -> None:
        self.impact_repeat_s = max(0.5, float(impact_repeat_s))
        self.obstruction_repeat_s = max(0.5, float(obstruction_repeat_s))
        self.direction_change_min_s = max(0.3, float(direction_change_min_s))
        self._last_impact_state: int = 0
        self._last_spoken_state: int = 0
        self._last_spoken_dir: str | None = None
        self._last_spoken_dist: float | None = None
        self._last_spoken_mono: float = -1e9
        self._last_impact_spoken_mono: float = -1e9
        self._last_text: str | None = None
        self._last_close_mono: float = -1e9
        self._close_said = False

    def reset(self) -> None:
        self._last_close_mono = -1e9
        self._close_said = False
        self._last_impact_state = 0
        self._last_spoken_state = 0
        self._last_spoken_dir = None
        self._last_spoken_dist = None
        self._last_spoken_mono = -1e9
        self._last_impact_spoken_mono = -1e9
        self._last_text = None

    def recently_spoke_impact(self, now: float | None = None, *, window_s: float = 2.5) -> bool:
        """Return True if this advisor recently spoke an impact/obstruction alert."""
        ts = time.monotonic() if now is None else float(now)
        return (ts - self._last_impact_spoken_mono) <= float(window_s)

    def update(
        self,
        snapshot: Any,
        *,
        docked: bool = False,
        supercruise: bool = False,
        audio_evasion_active: bool = False,
        now: float | None = None,
    ) -> tuple[str, int, str] | None:
        """Evaluate one CollisionSpatialSnapshot and optionally return ``(text, priority, key)``."""
        ts = time.monotonic() if now is None else float(now)
        if snapshot is None or docked or supercruise:
            self._last_impact_state = 0
            return None

        state = int(getattr(snapshot, 'impact_state', 0) or 0)
        dist = getattr(snapshot, 'impact_distance_m', None)
        esc_code = getattr(snapshot, 'escape_direction_code', None)
        close = state == 2 or int(getattr(snapshot, 'proximity_state', 0) or 0) >= 1
        if close:
            self._last_close_mono = ts
        elif ts - self._last_close_mono >= CLOSE_OVER_S:
            self._close_said = False
        if state not in (1, 2):
            self._last_impact_state = 0
            return None
        if esc_code == 'reverse' and not close:
            esc_code = 'away'

        prev_state = self._last_impact_state
        self._last_impact_state = state

        # Fail closed when we have neither distance nor direction so we don't emit
        # redundant bare warnings (ship_computer_monitor already handles bare IMPACT).
        has_dist = isinstance(dist, (int, float)) and math.isfinite(dist) and dist > 0.0
        directive = format_escape_directive(esc_code)
        if not has_dist and directive is None:
            return None

        elapsed = ts - self._last_spoken_mono
        close_due = close and not self._close_said and elapsed >= CLOSE_GAP_S
        if audio_evasion_active:
            # Spatialized rhythmic evasion audio handles continuous left/right/up/down
            # steering; keep NVDA speech minimal so it never spams or talks over audio.
            self._last_impact_spoken_mono = ts
            is_reverse = (esc_code == 'reverse')
            if is_reverse:
                if elapsed < 3.5 and not close_due:
                    return None
                text = pick('감속 또는 후진', 'Reverse throttle')
                if has_dist:
                    text = f'{text}, {_format_distance_m(float(dist))}'
                priority = 88
                key = 'collision:reverse_evade'
                self._close_said = True
                self._last_spoken_state = state
                self._last_spoken_dir = esc_code
                self._last_spoken_dist = float(dist) if has_dist else None
                self._last_spoken_mono = ts
                self._last_text = text
                return (text, priority, key)

            entry_due = (prev_state == 0) and (elapsed >= 6.0)
            critical_close = (
                state == 2
                and prev_state < 2
                and has_dist
                and float(dist) <= 20.0
                and elapsed >= 4.0
            )
            if not (entry_due or critical_close or close_due):
                return None

            parts: list[str] = []
            if state == 2:
                parts.append(pick('충돌 위험', 'Impact alert'))
                priority = 88
                key = 'collision:impact_evade'
            else:
                parts.append(pick('전방 장애물', 'Obstacle ahead'))
                priority = 78
                key = 'collision:obstruction_evade'
            if has_dist:
                parts.append(_format_distance_m(float(dist)))
            if directive is not None:
                parts.append(directive)
            text = ', '.join(parts)
            self._close_said = self._close_said or close
            self._last_spoken_state = state
            self._last_spoken_dir = esc_code
            self._last_spoken_dist = float(dist) if has_dist else None
            self._last_spoken_mono = ts
            self._last_text = text
            return (text, priority, key)

        escalated = (prev_state == 0) or (state > prev_state)
        dir_changed = (
            directive is not None
            and esc_code != self._last_spoken_dir
            and elapsed >= self.direction_change_min_s
        )
        dist_closing_fast = (
            has_dist
            and self._last_spoken_dist is not None
            and self._last_spoken_dist > 1.0
            and float(dist) <= (self._last_spoken_dist * 0.65)
            and elapsed >= 1.5
        )
        repeat_interval = self.impact_repeat_s if state == 2 else self.obstruction_repeat_s
        periodic_due = elapsed >= repeat_interval

        if not (escalated or dir_changed or dist_closing_fast or periodic_due or close_due):
            return None

        parts: list[str] = []
        if state == 2:
            parts.append(pick('충돌 위험', 'Impact alert'))
            priority = 88
            key = 'collision:impact_evade'
        else:
            parts.append(pick('전방 장애물', 'Obstacle ahead'))
            priority = 78
            key = 'collision:obstruction_evade'

        if has_dist:
            parts.append(_format_distance_m(float(dist)))
        if directive is not None:
            parts.append(directive)

        text = ', '.join(parts)
        self._close_said = self._close_said or close
        self._last_spoken_state = state
        self._last_spoken_dir = esc_code
        self._last_spoken_dist = float(dist) if has_dist else None
        self._last_spoken_mono = ts
        self._last_impact_spoken_mono = ts
        self._last_text = text
        return (text, priority, key)

    def status(self) -> dict[str, Any]:
        return {
            'impact_state': self._last_impact_state,
            'last_spoken_state': self._last_spoken_state,
            'last_spoken_dir': self._last_spoken_dir,
            'last_spoken_dist_m': round(self._last_spoken_dist, 1) if self._last_spoken_dist is not None else None,
            'last_text': self._last_text,
        }


class FlightTrajectoryRecorder:
    """Compact 3D world-space flight trajectory sampler for post-flight analysis."""

    def __init__(
        self,
        *,
        min_step_m: float = 5.0,
        max_interval_s: float = 3.0,
        idle_move_threshold_m: float = 0.5,
        teleport_jump_m: float = 5000.0,
    ) -> None:
        self.min_step_m = max(0.5, float(min_step_m))
        self.max_interval_s = max(0.5, float(max_interval_s))
        self.idle_move_threshold_m = max(0.1, float(idle_move_threshold_m))
        self.teleport_jump_m = max(100.0, float(teleport_jump_m))
        self._last_pos: tuple[float, float, float] | None = None
        self._last_emit_mono: float = -1e9
        self._last_impact_state: int = 0
        self._last_prox_state: int = 0
        self.total_distance_m: float = 0.0
        self.point_count: int = 0
        self.segment_count: int = 0

    def reset(self) -> None:
        self._last_pos = None
        self._last_emit_mono = -1e9
        self._last_impact_state = 0
        self._last_prox_state = 0
        self.total_distance_m = 0.0
        self.point_count = 0
        self.segment_count = 0

    def update(
        self,
        snapshot: Any,
        *,
        now: float | None = None,
    ) -> dict[str, Any] | None:
        """Process one CollisionSpatialSnapshot; return compact record dict when logging is warranted."""
        if snapshot is None:
            return None
        pos = getattr(snapshot, 'ship_position', None)
        fwd = getattr(snapshot, 'ship_forward', None)
        up = getattr(snapshot, 'ship_up', None)
        if not (
            isinstance(pos, tuple) and len(pos) == 3 and all(math.isfinite(x) for x in pos)
            and isinstance(fwd, tuple) and len(fwd) == 3 and all(math.isfinite(x) for x in fwd)
            and isinstance(up, tuple) and len(up) == 3 and all(math.isfinite(x) for x in up)
        ):
            return None

        ts = time.monotonic() if now is None else float(now)
        impact_state = int(getattr(snapshot, 'impact_state', 0) or 0)
        prox_state = int(getattr(snapshot, 'proximity_state', 0) or 0)
        impact_dist = getattr(snapshot, 'impact_distance_m', None)
        esc_dir = getattr(snapshot, 'escape_direction_code', None)

        reason: str | None = None
        step_m = 0.0
        speed_mps = 0.0
        segment_reset = False

        if self._last_pos is None:
            reason = 'start'
            self.segment_count += 1
        else:
            dx = pos[0] - self._last_pos[0]
            dy = pos[1] - self._last_pos[1]
            dz = pos[2] - self._last_pos[2]
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
            dt = max(1e-3, ts - self._last_emit_mono)
            if dist > self.teleport_jump_m:
                reason = 'segment_reset'
                segment_reset = True
                self.segment_count += 1
                step_m = 0.0
                speed_mps = 0.0
            else:
                step_m = dist
                speed_mps = dist / dt
                state_changed = (impact_state != self._last_impact_state) or (prox_state != self._last_prox_state)
                if dist >= self.min_step_m:
                    reason = 'distance'
                elif state_changed:
                    reason = 'alert_state'
                elif dt >= self.max_interval_s and dist >= self.idle_move_threshold_m:
                    reason = 'interval'

        if reason is None:
            return None

        if not segment_reset:
            self.total_distance_m += step_m
        self._last_pos = pos
        self._last_emit_mono = ts
        self._last_impact_state = impact_state
        self._last_prox_state = prox_state
        self.point_count += 1

        return {
            'x': round(pos[0], 1),
            'y': round(pos[1], 1),
            'z': round(pos[2], 1),
            'fwd': [round(fwd[0], 3), round(fwd[1], 3), round(fwd[2], 3)],
            'up': [round(up[0], 3), round(up[1], 3), round(up[2], 3)],
            'step_m': round(step_m, 1),
            'total_m': round(self.total_distance_m, 1),
            'speed_mps': round(speed_mps, 1),
            'impact_state': impact_state,
            'proximity_state': prox_state,
            'impact_dist_m': round(float(impact_dist), 1) if isinstance(impact_dist, (int, float)) and math.isfinite(impact_dist) else None,
            'escape_dir': esc_dir,
            'segment': self.segment_count,
            'reason': reason,
        }

    def status(self) -> dict[str, Any]:
        return {
            'point_count': self.point_count,
            'segment_count': self.segment_count,
            'total_distance_m': round(self.total_distance_m, 1),
            'last_position': [round(x, 1) for x in self._last_pos] if self._last_pos is not None else None,
        }
