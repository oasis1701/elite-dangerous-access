"""Calls one screen reader in a test, the way the mod does it."""
from __future__ import annotations

from typing import Any

from native.scaleform.reading import Focus, Reading


def read(reader: Any, graph: Any, node: dict, cls: str = '', ancestors: tuple = (), texts: tuple[str, ...] = (), *,
         obj: dict | None = None, cache: Any = None, root_class: str | None = None, **given: Any) -> Reading:
    reading = Reading(texts=texts, **given)
    reader(Focus(graph, node, obj, cls, ancestors, root_class, cache), reading)
    return reading
