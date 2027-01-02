"""Says when a mission is offered. The game itself gives no sign that can be heard (2027-01-01)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import time

from ..i18n import t
from ..missions import offer_line

# Our own choices.
SETTLE_S = 5.0  # the memory can have a mission from the board before the journal says that it was accepted
PATIENCE_S = 30.0  # so long the line waits behind others


class MissionOffersMixin:
    """Belongs to the worker. Only its own thread calls this."""

    def _poll_mission_offers(self, now: float | None = None) -> None:
        if self.engine is None:
            return
        now = time.monotonic() if now is None else now
        since, said = self.__dict__.setdefault('_offers_since', {}), self.__dict__.setdefault('_offers_said', set())
        offers = {m['MissionID']: m for m in self.engine.missions.offers()}
        for gone in since.keys() - offers.keys():
            del since[gone]
        for number, mission in offers.items():
            if number in said or now - since.setdefault(number, now) < SETTLE_S or not self._is_game_foreground():
                continue
            said.add(number)
            if getattr(getattr(self, 'controller', None), 'verbosity', 'normal') == 'quiet':
                continue
            self.deliver([self.engine.make_message(
                t('임무 제안: {offer}', 'Mission offer: {offer}', offer=offer_line(mission)), 50, f'hud:mission_offer:{number}', scope='session',
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=PATIENCE_S))])
