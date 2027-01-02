"""Galaxy Map: the Powerplay card of a system, which the game draws as a tug of war, as sentences.

Build b1e9c86c, recorded on 2026-12-26 on a system that one Power controls. ``underminingPower`` and
``fortifyingPower`` face each other with their scores below them, and ``occupancyBar`` shows on a line of four
stages how strong the hold on the system is. Systems without this drawing are read like any other card.
"""
from __future__ import annotations

from typing import Any

from native.scaleform._i18n import _pick, _t
from native.scaleform.dom import _safe_from_display
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import parts_by_name

_PARTS = ('stateLabel', 'longSystemDescriptionLbl', 'underminingPower', 'fortifyingPower', 'undermineScore', 'fortifyScore',
          'controlLabel', 'territoryDefenceLabel', 'frontlineLabel', 'occupancyBar', 'yourPowerContainer')


def powerplay_parts(graph: Any, card: dict) -> dict[str, dict] | None:
    """The parts of the drawing, or None when the card shows something else."""
    found = parts_by_name(graph, card, _PARTS, skip=('_skinContainer', 'panelsMenu'), depth=32)
    return found if 'fortifyingPower' in found and 'underminingPower' in found else None


def _side(texts: list[tuple[str, str]], score: str, points: str) -> str:
    """'Controlling Power: Aisling Duval, Reinforcing: 0 Control Points'."""
    by_owner: dict[str, str] = {}
    for owner, text in texts:
        by_owner.setdefault(owner, text)
    who = ': '.join(by_owner[name] for name in ('header', 'powerlabel') if name in by_owner)
    act = by_owner.get('underminingLabel', '')
    return ', '.join(part for part in (who, f'{act}: {score} {points}'.strip() if score else act) if part)


def _stage(graph: Any, bar: dict, stages: list[str], cache: UISessionCache | None) -> str:
    """'Exploited, 25% of the way to Fortified'. The four stages are equally long on the game's bar."""
    obj = _safe_from_display(graph, bar)
    place = _read_field_fast(graph, obj, '_currentPos', 'number', cache) if obj is not None else None
    if not isinstance(place, (int, float)) or isinstance(place, bool) or not 0 <= place <= 1 or len(stages) != 4:
        return ''
    index = min(int(place * 4), 3)
    percent = int((place * 4 - index) * 100)
    if index == 3:
        return _t('{}, 최고 단계의 {}%', '{}, {}% of the highest stage', stages[3], percent)
    return _t('{0}, {2}까지 {1}%', '{}, {}% of the way to {}', stages[index], percent, stages[index + 1])


def powerplay_lines(graph: Any, parts: dict[str, dict], read: Any, cache: UISessionCache | None) -> list[str]:
    """``read`` gives the visible texts of a part with the names of their labels."""
    def text(name: str) -> str:
        return ' '.join(value for _owner, value in read(parts[name])) if name in parts else ''

    points = text('controlLabel')
    state = text('stateLabel')
    stages = [value for _owner, value in read(parts['occupancyBar'])] if 'occupancyBar' in parts else []
    stage = _stage(graph, parts['occupancyBar'], stages, cache) if stages else ''
    state = stage if stage.startswith(f'{state},') else ', '.join(part for part in (state, stage) if part)
    lines = [f"{_pick('단계', 'State')}: {state}" if state else '', text('longSystemDescriptionLbl'),
             _side(read(parts['fortifyingPower']), text('fortifyScore'), points),
             _side(read(parts['underminingPower']), text('undermineScore'), points),
             text('territoryDefenceLabel'), text('frontlineLabel')]
    if 'yourPowerContainer' in parts:
        own = [value for _owner, value in read(parts['yourPowerContainer'])]
        lines.append(f'{own[0]}: {own[1]}' if len(own) > 1 else ' '.join(own))
        lines.extend(own[2:])
    return [line for line in lines if line]
