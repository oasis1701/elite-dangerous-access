"""Livery: what is in a slot, and what an item costs or that the player owns it.

Build b1e9c86c, recorded on 2026-12-26. ``itemInfoPanel`` shows the item under the focus. Its label 'Cost' also stands there without a
price, which means that the player owns the item, as its data says. Prices are in Arx, with a drawing in place of the word.
"""
from __future__ import annotations

from typing import Any
import unicodedata

from native.scaleform._i18n import _pick, _t
from native.scaleform.dom import _find_ancestor
from native.scaleform.memory import _read_dynamic_object_strings
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import _find_class, parts_by_name, text_below, texts_by_name

_TAGS = ('onSaleTag', 'itemsPackLabelContainer', 'notificationLabelContainer', 'odysseyContentContainer')
_SYMBOLS = {'_': 'underscore', '@': 'at sign', '^': 'caret', '-': 'hyphen'}  # Unicode has other names for these
_MORE = ('miscInfoLabel', 'descriptionText', 'infoDescriptionLabel')


def _price(text: str, merc: bool) -> str:
    if not text.replace(',', '').isdigit():
        return text
    amount = f"{int(text.replace(',', '')):,}"
    return _t('{} 머크 코인', '{} Merc Coins', amount) if merc else _t('{} 아크', '{} Arx', amount)


def _name(text: str, image: str) -> str:
    """Bobbleheads in the shape of a letter are called only 'a' or '?', and a screen reader can leave out the second."""
    if len(text) != 1:
        return text
    word = text if text.isalnum() else _SYMBOLS.get(text) or unicodedata.name(text, text).lower()
    return f"{word}, {_pick('보블헤드', 'bobblehead')}" if 'Bobblehead' in image else word


def livery_item(focus: Focus, reading: Reading) -> None:
    """An item: its name, then 'in use', 'owned' or the price. The arrows also read the player's Arx."""
    graph, cache = focus.graph, focus.cache
    content = _find_ancestor(focus.ancestors, classes=('Content',)) or (focus.ancestors[0] if focus.ancestors else None)
    if content is None:
        return
    data: dict[str, Any] = {
        **_read_dynamic_object_strings(graph, focus.obj, '_data', ('owned', 'isEquipped', 'isDisabled', 'isMercCoinsActive'), cache, scalars=True),
        **_read_dynamic_object_strings(graph, focus.obj, '_data', ('label', 'itemImage'), cache)}
    panel = parts_by_name(graph, content[0], ('itemInfoPanel',), skip=('panelHolder',), depth=5).get('itemInfoPanel')
    parts = parts_by_name(graph, panel, ('nameLabel', 'price', *_TAGS, *_MORE), depth=3) if panel is not None else {}
    label, shown = data.get('label') or '', text_below(graph, parts.get('nameLabel'))
    if label and not label.startswith('$') and shown != label:
        parts, shown = {}, label  # the panel still belongs to the item before
    name = _name(shown or ' '.join(reading.texts[:1]), data.get('itemImage') or '')
    price = text_below(graph, parts.get('price'))
    if data.get('isEquipped') is True:
        state = _pick('사용 중', 'in use')
    elif data.get('owned') is True:
        state = _pick('보유 중', 'owned')
    else:
        state = _price(price, data.get('isMercCoinsActive') is True) if price else ''
    tags = [text_below(graph, parts.get(tag)) for tag in _TAGS]
    if data.get('isDisabled') is True:
        reading.enabled = False
    reading.texts, reading.description = tuple(text for text in (name, state, *tags) if text) or reading.texts, None
    amount = ''
    for node, _obj in _find_class(graph, content[0], 'ArcsDisplay', cache, depth=8)[:1]:
        drawn = texts_by_name(graph, node)
        amount = ': '.join(drawn[field] for field in ('labelField', 'arcsLabel') if field in drawn)
    reading.lines = (*reading.texts, *(text for text in (text_below(graph, parts.get(more)) for more in _MORE) if text), *((amount,) if amount else ()))


def livery_slot(focus: Focus, reading: Reading) -> None:
    """'Paint job, empty' or 'Vessel Voice, COVAS Verity'. The game draws the content above the name of the slot."""
    parts = parts_by_name(focus.graph, focus.node, ('mainLabelContainer', 'subLabelContainer'), depth=4)
    texts = tuple(text for text in (text_below(focus.graph, parts.get(name)) for name in ('mainLabelContainer', 'subLabelContainer')) if text)
    if texts:
        reading.texts = texts
