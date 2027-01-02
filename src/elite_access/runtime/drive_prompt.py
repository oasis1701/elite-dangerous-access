"""Speaks the prompt in the middle of the cockpit display in the game's own words (agreed with the owner, 2026-12-25).

The game shows there what the drive, the docking computer or Supercruise Assist is doing or waiting for, such as "Throttle up to
engage" or "Waiting in queue". On foot it shows what a key does here, such as "Press [E] to Board Ship". Any prompt is spoken, also one nobody has seen yet, unless another part of the mod already says it.
"""
from __future__ import annotations

import re
import time
from typing import Any

from ..destination import supercruise_assist_state
from ..ship_computer_monitor import clean_objective_text, clean_ship_computer_text

# These times are our own choices.
SETTLE_S = 1.0  # a prompt that is gone sooner is not worth saying
GONE_S = 3.0  # after this long without it, the same prompt counts as new
LABEL_SETTLE_S, LABEL_GONE_S = 0.2, 1.0  # the label beside a thing comes and goes with the look, and the game clicks each time
FRESH_S = 2.5

# What says these today. They are listed in research/docs/game-messages.md, to be joined later.
SAID_ELSEWHERE = (
    'supercruise assist active',  # runtime/assist_line.py
    'charging',  # ship_feedback.py, "FSD charging"
    'auto dock in progress',  # ship_feedback.py, "Auto docking engaged"
    'auto launch in progress',  # ship_feedback.py
    'align with escape vector',  # runtime/dashboard_tactical_sync.py, "Beacon on escape vector"
)


def _without_brackets(text: str | None) -> str | None:
    return re.sub(r'\[([^\[\]]+)\]', r'\1', text) if text else None


def foot_prompt(found: Any) -> tuple[str | None, bool]:
    """The prompt on foot, or the label beside a thing, with the key but without the brackets around it, and whether it is a label."""
    prompt, label = (_without_brackets(clean_objective_text(getattr(found, name, None))) for name in ('foot_prompt', 'foot_label'))
    return prompt or label, prompt is None and label is not None


class DrivePromptMixin:
    """Belongs to the worker. Only its own thread calls this."""

    def _poll_drive_prompt(self, now: float | None = None) -> None:
        latest = getattr(getattr(self, 'provider', None), 'latest_ship_computer_snapshot', None)
        if self.engine is None or not callable(latest) or not self._is_in_game_cockpit():
            return
        now = time.monotonic() if now is None else now
        found = latest(max_age_s=FRESH_S)
        if found is None:  # behind another window nothing is read, so nobody knows whether the prompt is still there
            self._prompt_next = None
            return
        prompt, is_label = clean_ship_computer_text(getattr(found, 'drive_prompt', None)), False
        if prompt is None:
            prompt, is_label = foot_prompt(found)
        said = getattr(self, '_prompt_said', None)
        if prompt is not None and prompt == said:
            self._prompt_next = self._prompt_gone = None
            return
        if said is not None:
            gone = getattr(self, '_prompt_gone', None)
            self._prompt_gone = now if gone is None else gone
            if now - self._prompt_gone >= (LABEL_GONE_S if getattr(self, '_prompt_was_label', False) else GONE_S):
                self._prompt_said = self._prompt_gone = None
        if prompt is None or prompt.casefold().startswith(SAID_ELSEWHERE) or supercruise_assist_state(self) == 'waiting':
            self._prompt_next = None  # while the assist waits, its own line gives the prompt as the reason
            return
        if getattr(self, '_prompt_next', None) != prompt:
            self._prompt_next, self._prompt_since = prompt, now
        if now - self._prompt_since < (LABEL_SETTLE_S if is_label else SETTLE_S):
            return
        self._prompt_said, self._prompt_next, self._prompt_gone, self._prompt_was_label = prompt, None, None, is_label
        if getattr(getattr(self, 'controller', None), 'verbosity', 'normal') != 'quiet':
            self.deliver([self.engine.make_message(prompt, 60, 'sc:drive_prompt', scope='status')])
