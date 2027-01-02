"""Speech for flying at a canister with the cargo scoop open: speed, panel warnings and distances."""
from __future__ import annotations

from .i18n import pick, t

CARGO_SCOOP_MAX_SAFE_SPEED = 40.0
CARGO_SCOOP_DISTANCE_MILESTONES_M: tuple[int, ...] = (500, 250, 100, 50, 25)
COMPASS_LASTS_S = 1.5  # our own choice: one failed reading of the scoop panel does not make the same canister a new one


class CargoScoopMonitor:
    """Tracks one approach at a time. ``FlightStateMonitor`` calls it while the scoop panel is shown."""

    def __init__(self) -> None:
        self._scoop_announced_milestones: set[int] = set()
        self.reset()

    def reset(self) -> None:
        """Start afresh, as after a jump or docking."""
        self._last_scoop_speed_warn_at = -1e9
        self._last_scoop_hud_warning_at = -1e9
        self._compass_since: float | None = None
        self.forget_target()

    def forget_target(self, *, keep_message: bool = False) -> None:
        """Drop the current canister, so the next one gets every callout.

        The panel's message outlives the collected canister. ``keep_message`` remembers that it was spoken."""
        self._scoop_out_of_cone_announced = False
        self._scoop_target_key: str | None = None
        self._scoop_prev_dist_m: float | None = None
        self._scoop_announced_milestones.clear()
        if not keep_message:
            self._last_scoop_hud_warning: str | None = None

    def rest(self, now: float) -> None:
        """The compass shows the destination, so nothing to scoop is targeted. Once that lasts, the next canister is a new one."""
        if self._compass_since is None:
            self._compass_since = now
        elif now - self._compass_since >= COMPASS_LASTS_S:
            self.forget_target(keep_message=True)

    def update(self, snapshot, compass_snap, now: float) -> list[tuple[str, int, str]]:
        """Return the ``(text, priority, key)`` alerts due for this reading of the scoop panel."""
        from .flight_monitor import parse_normal_space_distance_km, parse_normal_space_speed_ms

        self._compass_since = None
        alerts: list[tuple[str, int, str]] = []
        scoop_warn_text = (getattr(compass_snap, 'scoop_warning', None) or '').strip()
        scoop_warn_up = scoop_warn_text.upper()
        speed_ms = parse_normal_space_speed_ms(getattr(snapshot, 'speed_text', None))
        hud_is_fast = ('FAST' in scoop_warn_up or 'SPEED' in scoop_warn_up)
        too_fast = (speed_ms is not None and speed_ms > CARGO_SCOOP_MAX_SAFE_SPEED) or hud_is_fast
        if too_fast and (now - self._last_scoop_speed_warn_at) >= 4.0:
            self._last_scoop_speed_warn_at = now
            if hud_is_fast:
                alerts.append((scoop_warn_text, 75, 'flight:scoop_too_fast'))
            else:
                alerts.append((
                    pick(
                        '화물 스쿠프 속도 초과, 40 이하로 감속하세요',
                        'Cargo scoop speed too high, slow below 40',
                    ),
                    75, 'flight:scoop_too_fast',
                ))
        if scoop_warn_text and not hud_is_fast:
            # A warning repeats while it lasts. "Cargo acquired" is news only once.
            repeat_due = 'ACQUIRED' not in scoop_warn_up and (now - self._last_scoop_hud_warning_at) >= 4.0
            if scoop_warn_text != self._last_scoop_hud_warning or repeat_due:
                self._last_scoop_hud_warning = scoop_warn_text
                self._last_scoop_hud_warning_at = now
                alerts.append((scoop_warn_text, 65, 'flight:scoop_warning'))
        elif not scoop_warn_text:
            self._last_scoop_hud_warning = None

        scoop_tname = getattr(compass_snap, 'target_name', None) or getattr(snapshot, 'target_name', None)
        dist_raw = getattr(compass_snap, 'target_distance', None) or getattr(snapshot, 'target_distance', None)
        has_scoop_target = bool(scoop_tname or dist_raw or getattr(compass_snap, 'active', False))
        if not has_scoop_target:
            self.forget_target(keep_message=True)
        else:
            scoop_key = (scoop_tname.strip().casefold() if isinstance(scoop_tname, str) else '') or '__canister__'
            if scoop_key != self._scoop_target_key:
                self._scoop_target_key = scoop_key
                self._scoop_prev_dist_m = None
                self._scoop_announced_milestones.clear()
                self._scoop_out_of_cone_announced = False

            scoop_ooc = bool(
                getattr(compass_snap, 'scoop_out_of_cone', False)
                or not getattr(compass_snap, 'active', False)
            )
            if scoop_ooc:
                if not self._scoop_out_of_cone_announced:
                    self._scoop_out_of_cone_announced = True
                    az = float(getattr(compass_snap, 'azimuth_deg', 180.0))
                    el = float(getattr(compass_snap, 'elevation_deg', 0.0))
                    dir_tokens: list[str] = []
                    if 10.0 < az < 170.0:
                        dir_tokens.append(pick('오른쪽', 'right'))
                    elif -170.0 < az < -10.0:
                        dir_tokens.append(pick('왼쪽', 'left'))
                    if el >= 10.0:
                        dir_tokens.append(pick('위', 'up'))
                    elif el <= -10.0:
                        dir_tokens.append(pick('아래', 'down'))
                    if dir_tokens:
                        ooc_msg = t(
                            '스쿠프 시야 이탈, {dirs} 방향으로 선회하세요',
                            'Target out of scoop cone, turn {dirs}',
                            dirs=' '.join(dir_tokens),
                        )
                    else:
                        ooc_msg = pick(
                            '스쿠프 시야 밖, 천천히 선회하세요',
                            'Target out of scoop cone, turn slowly',
                        )
                    alerts.append((ooc_msg, 55, 'flight:scoop_out_of_cone'))
            else:
                self._scoop_out_of_cone_announced = False

            dist_km = parse_normal_space_distance_km(dist_raw)
            if dist_km is not None:
                dist_m = dist_km * 1000.0
                if self._scoop_prev_dist_m is not None:
                    # After a miss the ship moves away again, so the next try needs its distances back.
                    self._scoop_announced_milestones = {
                        m for m in self._scoop_announced_milestones if dist_m <= m * 1.1 + 5.0
                    }
                    crossed = [
                        m for m in CARGO_SCOOP_DISTANCE_MILESTONES_M
                        if m not in self._scoop_announced_milestones
                        and self._scoop_prev_dist_m > m >= dist_m
                    ]
                    if crossed:
                        closest = min(crossed)
                        for m in crossed:
                            self._scoop_announced_milestones.add(m)
                        alerts.append((
                            t('{dist}미터', '{dist} meters', dist=closest),
                            50, f'flight:scoop_dist_{closest}',
                        ))
                elif dist_m > 0:
                    # Seed already-passed milestones so opening scoop at 80m doesn't spam 500/250/100m.
                    for m in CARGO_SCOOP_DISTANCE_MILESTONES_M:
                        if dist_m <= m:
                            self._scoop_announced_milestones.add(m)
                self._scoop_prev_dist_m = dist_m
        return alerts
