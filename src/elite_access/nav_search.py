"""The search on the Navigation tab: which places match what was typed, and what to say about them.

It knows nothing about keys or memory. The rows come from ``read_navigation_list`` in ``native/scaleform/screens/navigation.py``.
"""
from __future__ import annotations

import re
from typing import Any, Iterable
import unicodedata

from .i18n import t
from .object_list import distance_text
from .signal_words import SignalWords


def _plain(text: str) -> str:
    """Small letters and digits with single spaces. An apostrophe joins, so that "stephens" finds "Stephen's"."""
    text = unicodedata.normalize('NFKD', text.casefold().replace("'", '').replace('\u2019', ''))
    return ' '.join(re.sub(r'[^\w]|_', ' ', ''.join(c for c in text if not unicodedata.combining(c))).split())


def rank(typed: str, name: str, kind: str) -> int | None:
    """How well a place fits, with 0 as the best, or None. Every typed word has to be found."""
    typed, name, kind = _plain(typed), _plain(name), _plain(kind)
    words = typed.split()
    if not words:
        return None
    if name.startswith(typed):
        return 0
    if all(any(part.startswith(word) for part in name.split()) for word in words):
        return 1
    if all(word in name for word in words):
        return 2
    return 3 if all(word in name or word in kind for word in words) else None


class NavSearch:
    """What was typed and which of the matches is chosen. The chosen place stays chosen while the rows move."""

    def __init__(self, words: SignalWords) -> None:
        self.words, self.text = words, ''
        self.rows: tuple[Any, ...] = ()
        self.matches: list[Any] = []
        self._chosen: int | None = None  # the id of the row

    @property
    def chosen(self) -> Any:
        return next((row for row in self.matches if row.id == self._chosen), None)

    def see(self, rows: Iterable[Any]) -> None:
        self.rows = tuple(rows)
        self._match()

    def type(self, text: str) -> None:
        self.text, self._chosen = text, None
        self._match()

    def _match(self) -> None:
        found = []
        for row in self.rows:
            name = self.words.name(row.name)
            kind = ' '.join(filter(None, (row.kind, row.security, t('임무 목표', 'mission objective') if row.mission else None)))
            fit = rank(self.text, name, kind) if name and row.id is not None else None
            if fit is not None:
                found.append((fit, row))
        self.matches = [row for _fit, row in sorted(found, key=lambda pair: pair[0])]  # equal ones stay in the order of the list
        if self.chosen is None:
            self._chosen = self.matches[0].id if self.matches else None

    def step(self, by: int) -> str:
        """To the next match. At the end it stays, and says the same again."""
        if self.chosen is not None:
            place = self.matches.index(self.chosen) + by
            self._chosen = self.matches[min(max(place, 0), len(self.matches) - 1)].id
        return self.say()

    def say(self) -> str:
        if not _plain(self.text):
            return t('검색', 'Search')
        row = self.chosen
        if row is None:
            unknown = sum(self.words.name(r.name) is None for r in self.rows)
            if unknown:
                return t('{text}: 일치 항목 없음. 이름을 알 수 없는 항목 {n}개', 'Nothing found for {text}. {n} rows have a name that the mod can not read',
                         text=self.text, n=unknown)
            return t('{text}: 일치 항목 없음', 'Nothing found for {text}', text=self.text)
        name = self.words.name(row.name)
        kind = row.kind if row.kind and row.kind.casefold() not in name.casefold() else ''
        return ', '.join(filter(None, (
            name, kind, row.security, distance_text(row.metres) if row.metres is not None else '', t('임무 목표', 'mission objective') if row.mission else '',
            t('현재 목적지', 'locked') if row.locked else '',
            t('{n}개 중 {i}', '{i} of {n}', i=self.matches.index(row) + 1, n=len(self.matches)))))
