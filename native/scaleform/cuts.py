"""Keep spoken lines short without hiding anything, and note when a memory read stops at its limit.

A screen reader that names only the first part of a list calls spoken_part or spoken_desc. The line then
ends with 'and 5 more', and Left Alt with the arrows reads the whole list.
"""
from __future__ import annotations

from typing import Any, Iterable

from native.scaleform._i18n import _t

# A spoken line may have at most 4096 characters. This leaves room for what is added to it later.
MAX_LINE_CHARS = 3500
_MAX_NOTES = 200
_noted: set[tuple[str, str, int]] = set()
_new_notes: list[dict[str, Any]] = []


def more_text(count: int) -> str:
    return _t('외 {}개', 'and {} more', count)


def spoken_part(graph: Any, texts: Iterable[str], limit: int) -> tuple[str, ...]:
    """The first texts for the spoken line. The rest is counted and kept for Left Alt and the arrows."""
    texts = tuple(texts)
    if len(texts) > limit:
        graph.cut_texts = texts
    return texts[:limit]


def spoken_desc(graph: Any, parts: Iterable[str], limit: int) -> list[str]:
    """Like spoken_part for a description, which carries 'and 5 more' as its own last part."""
    parts = list(parts)
    if len(parts) <= limit:
        return parts
    graph.cut_lines = tuple(parts)
    return [*parts[:limit], more_text(len(parts) - limit)]


def more_and_lines(graph: Any, texts: tuple[str, ...], description: str | None) -> tuple[int, tuple[str, ...]]:
    """How many texts the line leaves out, and all lines for Left Alt and the arrows when it leaves some out."""
    desc = description or ''
    cut, lines = getattr(graph, 'cut_texts', ()), getattr(graph, 'cut_lines', ())
    if cut or lines:
        graph.cut_texts = graph.cut_lines = ()  # the next read of the same screen starts afresh
    if cut and cut[0] in texts:  # otherwise another text took its place
        missing = sum(1 for text in cut if text not in texts and text not in desc)
        extra = tuple(text for text in texts if text not in cut)
        return missing, (*cut, *extra, *_sentences(desc))
    if lines and lines[0] in desc:
        return 0, (*texts, *lines)
    if len(desc) + sum(map(len, texts)) > MAX_LINE_CHARS:
        return 0, (*texts, *_sentences(desc))
    return 0, ()


def _sentences(text: str) -> tuple[str, ...]:
    return tuple(part for part in text.replace('. ', '.\n').split('\n') if part.strip())


def fit_line(text: str) -> str:
    """A longer line can't be spoken at all."""
    if len(text) <= MAX_LINE_CHARS:
        return text
    return text[:MAX_LINE_CHARS].rsplit(' ', 1)[0].rstrip(',') + _t(' 등', ', and more')


def note_limit(reader: str, node: dict | None, limit: int) -> None:
    """Remember once for each place that a read stopped although there was more to read."""
    key = (reader, str((node or {}).get('name') or ''), limit)
    if key in _noted or len(_noted) >= _MAX_NOTES:
        return
    _noted.add(key)
    _new_notes.append({'reader': key[0], 'part': key[1], 'limit': limit})


def take_limit_notes() -> list[dict[str, Any]]:
    """The notes since the last call, for the session log."""
    if not _new_notes:
        return []
    notes = _new_notes[:]
    del _new_notes[:len(notes)]
    return notes
