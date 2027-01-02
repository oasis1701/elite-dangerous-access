"""Galaxy Map and System Map: the card on the right about the chosen system or body, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``rightHandPanel.panelsContainer`` holds the open card. Its header has the
kind of card (``containerLabel``) and the name (``systemLabel``), and the facts sit up to 20 levels below it, as
labels that end with a colon and the values after them.

The panels on the left are read the same way since 2026-12-30: Factions, Points of Interest, Powerplay Information and the others.
"""
from __future__ import annotations

from typing import Any, Callable

from native.scaleform._i18n import _pick, _t
from native.scaleform.cuts import note_limit
from native.scaleform.dom import _find_ancestor, _find_visible_child
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import _LIVE_ERRORS, _children, panel_details
from native.scaleform.screens.map_powerplay import powerplay_lines, powerplay_parts

# The skin of a label holds its text, so only the parts for scrolling and focus are left out, and one button.
_SKIPPED = frozenset({'discoveryButton', 'vScrollbar', 'hScrollbar', 'focusIndicator', 'background'})
_MAX_PARTS = 700  # a card of a system has about 180
_SEVERAL = frozenset({'valueLabel', 'economies'})  # values below each other in one text
# Texts that belong together, in the order they are said. The game draws them in another one.
_ENTRIES = (
    ('factionNameLabel', 'influenceLabel', 'labelField'),
    ('interestName', 'interestType', 'interestDistance', 'interestFaction'),
    ('nestedComboBoxLvl2', 'nestedComboBoxLvl1', 'nestedComboBoxLvl0', 'importExportLabel', 'priceLabel'),
)
_ENTRY_OF = {owner: entry for entry in _ENTRIES for owner in entry}


def _card_texts(graph: Any, card: dict) -> list[tuple[str, str]]:
    """The visible texts in drawing order, each with the name of the part it belongs to."""
    found: list[tuple[str, str]] = []
    stack, count = [(card, '')], 0
    while stack:
        node, owner = stack.pop()
        count += 1
        if count > _MAX_PARTS:
            note_limit('map_card', card, _MAX_PARTS)
            break
        name = node.get('name') or ''
        if name and name not in ('textField', 'currentSelectionTF') and not name.startswith('instance'):
            owner = name
        if node.get('kind') == 'text':
            raw = graph.menu.text(node)
            if owner in _SEVERAL or name in _SEVERAL:  # two economies stand below each other
                raw = ', '.join(piece.strip() for piece in raw.replace('\r', '\n').split('\n') if piece.strip())
            text = _clean_text_token(raw)
            if text:
                found.append((owner, text))
        elif node.get('kind') == 'container':
            stack.extend((kid, owner) for kid in reversed(_children(graph, node))
                         if kid.get('own_visible') is not False and (kid.get('name') or '') not in _SKIPPED)
    return found


def _entries_joined(texts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """One text for each entry of a list, such as a faction with its influence."""
    out: list[tuple[str, str]] = []
    parts: dict[str, str] = {}

    def close() -> None:
        if parts:
            entry = _ENTRY_OF[next(iter(parts))]
            out.append(('entry', ', '.join(parts[owner].replace(' | ', ', ') for owner in entry if owner in parts)))
            parts.clear()

    for owner, text in texts:
        entry = _ENTRY_OF.get(owner)
        if owner == 'labelField' and not parts:  # many other things call their text so
            entry = None
        if parts and (entry is None or owner in parts or entry is not _ENTRY_OF[next(iter(parts))]):
            close()
        if entry is None:
            out.append((owner, text))
        else:
            parts[owner] = text
    close()
    return out


def card_lines(graph: Any, card: dict | None, cache: UISessionCache | None = None) -> tuple[str, ...]:
    """'Madngela', 'Distance: 169.98Ly', 'Allegiance: Empire' and so on, without the kind of card."""
    texts = _card_texts(graph, card) if card is not None else []
    if any(owner == 'mainHeadingLabel' for owner, _text in texts):  # the heading above it is the name of the group
        texts = [(owner, text) for owner, text in texts if owner != 'headingLabel']
    is_drawing = any(owner == 'fortifyScore' for owner, _text in texts)
    drawing = powerplay_parts(graph, card) if is_drawing else None
    if drawing is not None:  # the header stays, and the drawing below it is said in other words
        end = next((i for i, (owner, _text) in enumerate(texts) if owner == 'stateLabel'), len(texts))
        texts = texts[:end]
    else:
        texts = _entries_joined(texts)
    kind = next((text for owner, text in texts if owner == 'containerLabel'), None)
    lines: list[str] = [text for owner, text in texts if owner == 'systemLabel'][:1]
    label = ''
    for owner, text in texts:
        if text == kind or owner in ('containerLabel', 'systemLabel'):
            continue
        if text.endswith(':'):
            label = text  # one before it without a value says nothing
            continue
        line = f'{label} {text}' if label else text
        label = ''
        if line not in lines:
            lines.append(line)
    if drawing is not None:
        lines += powerplay_lines(graph, drawing, lambda part: _card_texts(graph, part), cache)
    return tuple(lines)


def spoken_card(graph: Any, card: dict | None, cache: UISessionCache | None = None) -> tuple[str, ...]:
    """All facts for the spoken line, as the owner wants it. Left Alt with the arrows reads them one by one."""
    graph.cut_texts = lines = card_lines(graph, card, cache)  # kept for the arrows, although nothing is cut
    return lines


def page_name(graph: Any, card: dict) -> str | None:
    """What the open page is called, as on its button."""
    texts = _card_texts(graph, card)
    return next((text for wanted in ('containerLabel', 'mainHeadingLabel', 'headingLabel') for owner, text in texts if owner == wanted), None)


def open_left_panel(graph: Any, side: dict, cache: UISessionCache | None) -> dict | None:
    from native.scaleform.screens.map_panels import _find_active_lhs_panel

    return _find_active_lhs_panel(graph, None, side, cache)[1]


CARD_EVERY_S = 0.3  # our own choice: how long the lines of an open card count before they are read again


def open_card(cache: UISessionCache | None, page: int | None, read: Callable[[], tuple[str, ...]], now: float) -> tuple[str, ...]:
    """The lines of the open page, read again soon because its texts come one after the other, and at once for another page."""
    if page is None:
        if cache is not None:
            cache.open_card = None
        return ()
    kept = cache.open_card if cache is not None else None
    if kept is not None and kept[0] == page and now - kept[1] < CARD_EVERY_S:
        return kept[2]
    try:
        lines = tuple(read())
    except _LIVE_ERRORS:
        raise
    except Exception:  # a text that can't be read must not silence what has the focus
        lines = ()
    if cache is not None:
        cache.open_card = page, now, lines
    return lines


def map_card(focus: Focus, reading: Reading) -> None:
    """The open page, for the arrows, while the focus is on the buttons beside it."""
    right = focus.short_cls == 'RHSMenuButton'
    side = (_find_ancestor(focus.ancestors, names=('rightHandPanel' if right else 'leftHandPanel',))
            if focus.short_cls in ('LHSMenuButton', 'RHSMenuButton') else None)
    if side is None:
        return

    card = (_find_visible_child(focus.graph, side[0], ('panelsContainer',), max_depth=4) if right
            else open_left_panel(focus.graph, side[0], focus.cache))
    page = next((kid for kid in _children(focus.graph, card) if kid.get('own_visible') is not False), card) if right and card is not None else card

    def read() -> dict[str, Any]:
        def lines() -> tuple[str, ...]:
            name, found = page_name(focus.graph, card), card_lines(focus.graph, card, focus.cache)
            return (_t('열린 페이지: {name}', 'Open page: {name}', name=name), *found) if found and name and name not in reading.texts else found
        return {'lines': open_card(None, page['address'], lines, 0.0)} if card is not None else {}

    page = panel_details(focus.cache, ('map_card', focus.short_cls, reading.texts, page and page['address']), quick=dict, full=read)
    # On the right a page is always open, and its texts come a moment later. On the left there may be none.
    reading.lines = tuple(page.get('lines') or ()) or ((_pick('아직 정보 없음', 'No details shown yet'),) if right else ())
