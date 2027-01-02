"""Tells a player once in a while that Left Alt and the arrows have more to read on this screen.

The hint comes only while the player rests on something, twice at most for each screen, and never again on a screen where the keys were
used. The count stays on disk, so a restart does not start it over. The numbers here are our own choice.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .i18n import pick, t

REST_SECONDS = 2.0
MOST_HINTS = 2
FEWEST_LINES = 2  # a single line is often only a note such as 'Nothing more to read here'


def hint_text() -> str:
    return pick('왼쪽 알트와 아래 화살표로 자세히 듣기', 'Left Alt and Down Arrow for details')


def lines_here_text(count: int) -> str:
    """For the help command. Empty where there is nothing to read."""
    if count <= 0:
        return ''
    if count == 1:
        return pick('이 화면에서 왼쪽 알트와 아래 화살표로 한 줄을 더 읽습니다. ', 'Left Alt and Down Arrow read one more line here. ')
    return t('이 화면에서 왼쪽 알트와 아래 화살표로 {n}줄을 한 줄씩 읽습니다. ', 'Left Alt and Down Arrow read {n} lines here, one at a time. ', n=count)


class ReaderHint:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._shown: dict[str, int] | None = None
        self._resting: tuple[Any, ...] | None = None
        self._since = 0.0
        self._visited: str | None = None  # the screen that had its hint, until the player leaves it

    def _counts(self) -> dict[str, int]:
        if self._shown is None:
            try:
                found = json.loads(self.path.read_text(encoding='utf-8'))
                self._shown = {k: v for k, v in found.items() if type(v) is int} if isinstance(found, dict) else {}
            except (OSError, ValueError):
                self._shown = {}
        return self._shown

    def _set(self, screen: str, count: int) -> None:
        counts = self._counts()
        if counts.get(screen, 0) >= count:
            return
        counts[screen] = count
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(counts, indent=1), encoding='utf-8')
        except OSError:
            pass  # the count then lasts until the mod is closed

    def used(self, screen: str | None) -> None:
        """The player read a line here and needs no hint any more."""
        if screen:
            self._set(screen, MOST_HINTS)

    def offer(self, place: tuple[str, Any] | None, lines: int, presses: Any, now: float) -> str | None:
        """The hint, if it is time for it. ``place`` is the screen and what has the focus, ``presses`` counts the keys pressed so far."""
        screen = place[0] if place is not None else None
        if screen != self._visited:
            self._visited = None
        resting = (place, presses) if place is not None else None
        if resting != self._resting:
            self._resting, self._since = resting, now
        if (screen is None or self._visited is not None or lines < FEWEST_LINES or now - self._since < REST_SECONDS
                or self._counts().get(screen, 0) >= MOST_HINTS):
            return None
        self._visited = screen
        self._set(screen, self._counts().get(screen, 0) + 1)
        return hint_text()
