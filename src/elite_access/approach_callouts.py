"""Distance callouts on the way in to a destination in Supercruise."""
from __future__ import annotations

from .i18n import pick

DROP_RANGE_KM = 1_000.0
LIGHT_SECOND_KM = 299_792.458
APPROACH_MILESTONES_KM: tuple[float, ...] = (LIGHT_SECOND_KM, 100_000.0, 10_000.0, 5_000.0, DROP_RANGE_KM, 500.0)
# A milestone can speak again only after the ship has backed off this far beyond it.
_REARM_RATIO = 1.25


def format_milestone(km: float) -> str:
    """Name a milestone, for example ``10 megameters`` or ``500 kilometers``."""
    if km == LIGHT_SECOND_KM:
        return pick('1광초', '1 light second')
    if km >= 1_000.0:
        count = round(km / 1_000.0)
        return pick(f'{count}메가미터', f'{count} megameter' if count == 1 else f'{count} megameters')
    return pick(f'{round(km)}킬로미터', f'{round(km)} kilometers')


class ApproachCallouts:
    """Report each milestone once as the distance to one destination falls through it."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._target_key: str | None = None
        self._prev_km: float | None = None
        self._passed: set[float] = set()

    def update(self, distance_km: float | None, target_key: str | None) -> float | None:
        """Return the closest milestone crossed since the last sample, or None."""
        if distance_km is None or distance_km <= 0.0:
            return None
        if target_key != self._target_key:
            self.reset()
            self._target_key = target_key
        prev, self._prev_km = self._prev_km, distance_km
        self._passed = {m for m in self._passed if distance_km <= m * _REARM_RATIO}
        if prev is None:
            self._passed.update(m for m in APPROACH_MILESTONES_KM if distance_km <= m)
            return None
        crossed = [m for m in APPROACH_MILESTONES_KM if distance_km <= m < prev and m not in self._passed]
        self._passed.update(crossed)
        return min(crossed) if crossed else None
