"""The few seconds in which orbital cruise turns into a glide.

The journal says at once that the ship has left supercruise, but the status flags follow up to three seconds
later (measured 2026-12-24). Until then the mod believed in supercruise, warned about a "planet detour" and
said "Exited supercruise" as if something had gone wrong. The game's own angle scale shows the glide at once:
its blue range then lies completely below the horizon.
"""
from __future__ import annotations

import math
import time
from typing import Any

from ..i18n import pick
from ..planetary_monitor import FOCUS, GLIDE_NOSE_DEG, says_glide

FLAGS_LATE_S = 6.0        # our own choice, twice the delay that was measured
SAID_ONCE_S = 20.0        # the flag's own "Glide engaged" within this time is the same glide
EXIT_KEYS = ('journal:SupercruiseExit', 'ship:supercruise_exit_detail')
GLIDE_KEY = 'ship:glide_mode'


class GlideStartMixin:
    """Belongs to the worker. Only its own thread calls these."""

    def _note_supercruise_left(self, body_type: Any) -> None:
        self._supercruise_left_mono = time.monotonic()
        self._left_near_planet = body_type == 'Planet'
        self._glide_confirmed = False

    def _forget_supercruise_left(self) -> None:
        self._supercruise_left_mono = None
        self._left_near_planet = False
        self._held_exit_words = None
        self._glide_said_mono = -math.inf
        self._glide_confirmed = True

    def _flight_mode(self) -> tuple[bool, bool, bool]:
        """Supercruise, glide, and whether the ship has left supercruise although the flags don't say so yet."""
        supercruise = self._read_valid_state('flight.supercruise') is True
        glide = self._read_valid_state('flight.glide_mode') is True
        if glide:
            self._glide_confirmed = True
        left = getattr(self, '_supercruise_left_mono', None)
        if left is None:
            return supercruise, glide, False
        if not supercruise or time.monotonic() - left > FLAGS_LATE_S:
            self._supercruise_left_mono = None
            return supercruise, glide, False
        if not glide and getattr(self, '_left_near_planet', False):
            latest = getattr(self, '_latest_orbital_snapshot', None)
            glide = says_glide(latest() if callable(latest) else None)
        return False, glide, True

    def _sort_exit_words(self, event_kind: Any, messages: list) -> list:
        """Hold back the words about leaving supercruise near a planet, and drop a second "Glide engaged"."""
        near_planet = self._read_valid_state('position.altitude') is not None
        if event_kind == 'SupercruiseExit' and near_planet and getattr(self, '_left_near_planet', False):
            held = [m for m in messages if m.key in EXIT_KEYS]
            if held:
                self._held_exit_words = held
                messages = [m for m in messages if m.key not in EXIT_KEYS]
        if any(m.key == GLIDE_KEY for m in messages):
            if self._read_valid_state('flight.glide_mode') is True:
                if time.monotonic() - getattr(self, '_glide_said_mono', -math.inf) <= SAID_ONCE_S:
                    messages = [m for m in messages if m.key != GLIDE_KEY]
                self._glide_said_mono = time.monotonic()
            elif near_planet and self._planet_monitor_speaks():
                # "Glide complete" or "Glide ended early" follows at once and says more.
                messages = [m for m in messages if m.key != GLIDE_KEY]
        return messages

    def _planet_monitor_speaks(self) -> bool:
        """The planet monitor rests while a panel or the dashboard is open."""
        gate = getattr(self, 'dashboard_gate', None)
        return bool(getattr(self, '_orbital_monitor_active', False)) and not (gate is not None and gate.is_open) and (
            self._read_valid_state('navigation.gui_focus') in (None, 0))

    def _poll_glide_start(self) -> None:
        supercruise, glide, leaving = self._flight_mode()
        now = time.monotonic()
        if leaving:
            # The words stay held until the flags confirm the glide, in case it fails at once.
            if glide and now - getattr(self, '_glide_said_mono', -math.inf) > SAID_ONCE_S:
                self._glide_said_mono = now
                self._say_now(pick('글라이드 모드 진입', 'Glide engaged'), FOCUS, GLIDE_KEY)
            return
        held, self._held_exit_words = getattr(self, '_held_exit_words', None), None
        if held and not glide:
            for message in held:  # made anew, because a held message grows too old to be spoken
                self._say_now(message.text, message.priority, message.key)

    def _say_now(self, text: str, priority: int, key: str) -> None:
        self.deliver([self.engine.make_message(text, priority, f'{key}:{time.monotonic_ns()}', scope='status')])

    def _descending_to_glide(self) -> bool:
        """True while the nose is where a glide needs it, so that dropping from orbital cruise is its normal start.

        If no glide follows, the held words about leaving supercruise still say that the ship has dropped.
        """
        latest = getattr(self, '_latest_orbital_snapshot', None)
        pitch = getattr(latest() if callable(latest) else None, 'pitch_deg', None)
        return isinstance(pitch, (int, float)) and GLIDE_NOSE_DEG[0] <= pitch <= GLIDE_NOSE_DEG[1]

    def _docking_by_computer(self) -> bool:
        return bool(getattr(self, '_docking_computer_active', False)) and self._read_valid_state('flight.supercruise') is not True
