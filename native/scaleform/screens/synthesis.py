"""Synthesis: which versions of a recipe can be made, and what one version needs.

Build b1e9c86c, recorded on 2026-12-26. A row of the list has a light for each of the three grades. ``modulePopUp``
is the window about one recipe. Its ``Perks`` part has a tab for each grade and ``recipeInfo`` for the chosen one,
with the materials as rows of a name, the amount needed (``required``) and the amount on board (``current``).
"""
from __future__ import annotations

from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick, _t
from native.scaleform.dom import _find_ancestor, _find_visible_child, _safe_from_display
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_dynamic_object_strings
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Ancestors, Focus, Reading
from native.scaleform.screens._batch import _children, _find_class, parts_by_name, texts_below, texts_by_name

# The names on the tabs of the window. The rows of the list show the grades only as lights.
_GRADES = (('grade0Available', '기본', 'Basic'), ('grade1Available', '표준', 'Standard'), ('grade2Available', '프리미엄', 'Premium'))


def recipe_row_texts(graph: Any, obj: dict | None, texts: tuple[str, ...], cache: UISessionCache | None) -> tuple[str, ...]:
    """'FSD Injection', 'unavailable', or 'Basic and Standard available' where the lights are on."""
    lights = _read_dynamic_object_strings(graph, obj, '_data', tuple(row[0] for row in _GRADES), cache, scalars=True)
    if not texts or not all(type(lights.get(field)) is bool for field, _ko, _en in _GRADES):
        return texts
    on = [_pick(ko, en) for field, ko, en in _GRADES if lights[field]]
    if not on:
        return (*texts, _pick('제작 불가', 'unavailable'))
    names = on[0] if len(on) == 1 else f"{', '.join(on[:-1])}{_pick(', ', ' and ')}{on[-1]}"
    return (*texts, _t('{} 가능', '{} available', names))


def window_title(graph: Any, ancestors: Ancestors) -> str | None:
    """'FSD Injection, Ship Required' for the buttons of the window, which only had 'Module Details'."""
    window = _find_ancestor(ancestors, names=('modulePopUp',), classes=('ModuleManagementPopup',))
    if window is None:
        return None
    drawn = {kid.get('name'): _clean_text_token(graph.menu.text(kid)) for kid in _children(graph, window[0])
             if kid.get('kind') == 'text' and kid.get('own_visible') is not False}
    return ', '.join(text for text in (drawn.get('moduleLabel'), drawn.get('moduleSubLabel')) if text) or None


def _about(graph: Any, ancestors: Ancestors) -> tuple[str, ...]:
    """What the window says the recipe is for."""
    window = _find_ancestor(ancestors, names=('modulePopUp',), classes=('ModuleManagementPopup',))
    found = parts_by_name(graph, window[0], ('infoField',), skip=('recipeInfo', '_tabList'), depth=6) if window is not None else {}
    return split_lines(' '.join(texts_below(graph, found.get('infoField'))))


def _grade(graph: Any, node: dict, recipe: dict, cache: UISessionCache | None) -> str:
    def number(obj: dict | None) -> Any:
        return _read_dynamic_object_strings(graph, obj, '_data', ('id',), cache, scalars=True).get('id')

    chosen = number(_safe_from_display(graph, recipe))
    if chosen is None:
        return ''
    return next((texts_by_name(graph, tab).get('labelField', '') for tab, obj in _find_class(graph, node, 'PerksTab', cache)
                 if number(obj) == chosen), '')


def recipe_texts(graph: Any, node: dict, cache: UISessionCache | None) -> tuple[str, ...]:
    """'Basic', 'Insufficient Materials', '0 injections available', 'Carbon: 0 of 1' and so on, with every material."""
    recipe = _find_visible_child(graph, node, ('recipeInfo',), max_depth=2)
    if recipe is None:
        return ()
    out = [_grade(graph, node, recipe, cache)]
    labels = {kid.get('name'): _clean_text_token(graph.menu.text(kid)) for kid in _children(graph, recipe)
              if kid.get('kind') == 'text' and kid.get('own_visible') is not False}
    out += [labels.get(name) or '' for name in ('buttonLabel', 'availabilityLabel', 'bonusLabel')]
    for row, _obj in _find_class(graph, recipe, 'RecipeInfoItemRenderer', cache):
        drawn = texts_by_name(graph, row)
        if 'label' in drawn:
            out.append(_t('{0}: {2}개 중 {1}개 보유', '{}: {} of {}', drawn['label'], drawn.get('current', '0'), drawn.get('required', '0')))
    return tuple(text for text in out if text)


def synthesis(focus: Focus, reading: Reading) -> None:
    """A row of the list of recipes, or the window about one of them."""
    graph, cache = focus.graph, focus.cache
    if focus.short_cls == 'ModulePopUpButton':
        reading.popup_label = window_title(graph, focus.ancestors) or reading.popup_label
    elif focus.short_cls == 'PerkListRow':
        reading.texts, reading.description = recipe_row_texts(graph, focus.obj, reading.texts, cache), None
    elif focus.short_cls == 'Perks':
        recipe = recipe_texts(graph, focus.node, cache)
        if recipe:
            reading.texts, reading.lines, reading.description = recipe, recipe + _about(graph, focus.ancestors), None
            reading.focused_index = None  # the part above it and the button below it are no list
