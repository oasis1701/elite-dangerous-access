"""Details pop-up (InfoPopup) of the External Panel: facts and description beside the focused button."""
from __future__ import annotations

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform._i18n import _pick
from native.scaleform.dom import _find_ancestor, _safe_from_display
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _safe_short_class_name
from native.scaleform.models import UIReadAborted, UISessionCache

_MAX_NODES = 160
_MAX_DEPTH = 14


def _peek_location_details_focus(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    short_cls: str,
    texts: tuple[str, ...],
    description: str | None,
    cache: UISessionCache | None,
) -> tuple[tuple[str, ...], str | None]:
    """Return the focused control's texts and the pop-up's details, with nothing in both."""
    if short_cls != 'ScrollPane':
        return texts, _peek_location_details(graph, ancestors, texts, description, cache)
    # The text area's own texts are the details again, unsorted, so name the area instead.
    label = (_pick('텍스트 영역', 'Text area'),)
    details = _peek_location_details(graph, ancestors, label, None, cache)
    return (label, details) if details else (texts, description)


def _peek_location_details(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    texts: tuple[str, ...],
    description: str | None,
    cache: UISessionCache | None,
) -> str | None:
    """Return the pop-up's facts and body text, or ``description`` when there is nothing to add."""
    popup = _find_ancestor(ancestors, classes=('InfoPopup',))
    if popup is None or description:
        return description
    facts: list[str] = []
    body: list[str] = []
    seen: set[int] = set()

    def text_of(node: dict) -> str | None:
        return _clean_text_token(graph.menu.text(node))

    def walk(node: dict, depth: int, fact: dict[str, str] | None) -> None:
        if node['address'] in seen or len(seen) >= _MAX_NODES or depth > _MAX_DEPTH or node.get('own_visible') is False:
            return
        seen.add(node['address'])
        if node.get('kind') == 'text':
            value = text_of(node)
            if value and fact is not None:
                fact[node.get('name') or ''] = value
            elif value:
                body.append(value)
            return
        # buttonsLabel shows the focused button's caption, which is already spoken.
        if node.get('kind') != 'container' or node.get('name') == 'buttonsLabel':
            return
        short = _safe_short_class_name(graph, _safe_from_display(graph, node), cache) or ''
        if short.endswith('Button'):
            return
        own_fact: dict[str, str] | None = {} if short == 'LocationPanelStat' else None
        for child in graph.menu.children(node):
            walk(child, depth + 1, own_fact if own_fact is not None else fact)
        if own_fact and own_fact.get('labelField') and own_fact.get('valueField'):
            facts.append(f"{own_fact['labelField']}: {own_fact['valueField'].rstrip('.')}")

    try:
        walk(popup[0], 0, None)
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return description
    # The first text is the title, which is the row the player just opened.
    skip = {t.casefold() for t in texts}
    rest = [t for t in body[1:] if t.casefold() not in skip]
    # The game lists the facts in either direction, so sort them to keep one spoken order.
    parts = [f'{t}.' for t in sorted(facts, key=str.casefold)] + rest
    return ' '.join(parts) or description
