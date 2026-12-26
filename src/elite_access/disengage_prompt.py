"""Speak the HUD's ``Press [L CTRL]+[J] to disengage`` prompt during Supercruise.

On build b1e9c86c the prompt is the text of ``CockpitGaugePanelApp._content.dockingInfo``.
The cruise panel's alignment label stays ``Alignment`` while the prompt is visible.
"""
from __future__ import annotations

import re

# The live HUD is sampled about every 0.85 s. A prompt missing for less than this is flicker.
DISENGAGE_REARM_S = 3.0

_LEFT_RIGHT_KEY_RE = re.compile(r'\b([LR])[ _]?(CTRL|SHIFT|ALT)\b', re.IGNORECASE)
_KEY_BRACKETS_RE = re.compile(r'\[\s*([^\[\]]+?)\s*\]')
_SPACES_RE = re.compile(r'\s+')


def spoken_disengage_prompt(raw: str | None) -> str | None:
    """Return the prompt with readable key names, or None when ``raw`` is some other text."""
    if not isinstance(raw, str) or '\0' in raw:
        return None
    text = _SPACES_RE.sub(' ', raw).strip()
    lowered = text.lower()
    if 'disengage' not in lowered or not any(word in lowered for word in ('press', 'hold', 'ready')):
        return None
    text = _KEY_BRACKETS_RE.sub(r'\1', text)
    return _LEFT_RIGHT_KEY_RE.sub(
        lambda m: f"{'Left' if m.group(1).upper() == 'L' else 'Right'} {m.group(2).capitalize()}", text,
    )
