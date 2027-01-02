"""The one form of all screen readers: where the focus is, and what the mod will say about it.

A reader is a function that takes a ``Focus`` and a ``Reading``. It looks at the focus, and fills in or corrects the reading.
``readers.py`` says which readers belong to which screen and in which order they run. A reader may return True to say that the
focus was its business, so that a reader made of several can stop there.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from native.scaleform.labels import _short_class_name

Ancestors = tuple[tuple[dict, str | None], ...]


@dataclass(slots=True)
class Focus:
    """The focused item and what is around it. Readers never change it."""

    graph: Any
    node: dict
    obj: dict | None = None
    cls: str | None = None
    ancestors: Ancestors = ()  # from the outermost part to the one around the item, each with its class
    root_class: str | None = None
    cache: Any = None
    name: str = ''
    short_cls: str = ''

    def __post_init__(self) -> None:
        self.name = self.node.get('name') or ''
        self.short_cls = _short_class_name(self.cls)


@dataclass(slots=True)
class Reading:
    """What will be said. ``lines`` is for Left Alt and the arrows."""

    texts: tuple[str, ...] = ()
    description: str | None = None
    lines: tuple[str, ...] = ()
    section_name: str | None = None
    section_label: str | None = None
    popup_label: str | None = None
    focused_index: int | None = None
    enabled: bool | None = None  # these three stay as a reader set them, otherwise the fields of the item decide
    toggled: bool | None = None
    expanded: bool | None = None
    can_open: bool = True
    is_text_input: bool = False
    input_value: str | None = None
    is_editing: bool = False
    is_wait_state: bool = False
    slot_id: int | None = None  # tells items with the same words apart. It is never spoken
    aside: str | None = None  # something beside the focus that the player changed
    icon_label: str | None = None  # a name made from the class of the icon, if nothing better turns up
    states: dict[str, Any] = field(default_factory=dict)  # the state fields of the item, for the readers that run last
    found: dict[str, Any] = field(default_factory=dict)  # what one reader leaves for a later one


Reader = Callable[[Focus, Reading], 'bool | None']
