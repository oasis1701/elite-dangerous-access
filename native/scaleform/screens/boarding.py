"""The screen for boarding a ship on foot: its title is the name of the ship, which the items do not have."""
from __future__ import annotations

from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import parts_by_name, text_below


def boarding(focus: Focus, reading: Reading) -> None:
    if focus.ancestors:
        title = parts_by_name(focus.graph, focus.ancestors[0][0], ('titleLabel',), depth=24).get('titleLabel')
        reading.section_label = text_below(focus.graph, title) or reading.section_label
