"""The game's words for the codes of signals, such as $USS_Mission; for "Mission:". The search and the beacon both use them."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Mapping

NEWEST_JOURNALS = 3  # our own choice. A system tells its signals on every arrival, so the words are in the newest files.
# What the game draws for a body that nobody scanned. Seen on build b1e9c86c on 2026-12-30.
# The $USS_Type_ codes belong to sources that the game has identified. Their words are from the journal and the list, 2027-01-02.
SHOWN_AS = {'$EXT_PANEL_location_not_scanned;': 'Unexplored', '$USS_Mission;': 'Mission:', '$USS_Type_MissionTarget;': 'Target',
            '$USS_Type_WeaponsFire;': 'Weapons fire', '$USS_Type_Salvage;': 'Degraded emissions', '$USS_Type_ValuableSalvage;': 'Encoded emissions',
            '$USS_Type_Convoy;': 'Convoy dispersal pattern'}
SOURCE = 'Unidentified signal source'  # the game's text for all kinds of sources that were in the list (2027-01-01)
# A source that is not identified yet can be just $USS;. The game shows the name of one with $USS_Type_, so SOURCE would be wrong there.
_SOURCE_CODE = re.compile(r'\$USS(?:_(?!Type_)\w+)?;')
_THREAT = re.compile(r'\$USS_ThreatLevel:#threatLevel=(\d+);')


def signal_word(code: str, words: Mapping[str, str] = SHOWN_AS) -> str | None:
    """What the game shows for one code, or None when that is not known."""
    threat = _THREAT.fullmatch(code)
    if threat:
        return f'[Threat {threat[1]}]'
    return words.get(code) or (SOURCE if _SOURCE_CODE.fullmatch(code) else None)


class SignalWords:
    """The words for the codes that the list uses for signals, as the game's journal has them.

    The journal says "Unidentified signal source" for a source that the game does not name either, although its code tells what it is.
    """

    def __init__(self) -> None:
        from native.scaleform.screens.navigation import without_size  # not at the top, because the mod starts without the screen readers
        self._without_size = without_size
        self._words = dict(SHOWN_AS)
        self._read: dict[Path, int] = {}

    def update(self, folder: Path | None) -> None:
        """Read what is new in the newest journals."""
        try:
            files = sorted(folder.glob('Journal.*.log'), key=lambda p: p.stat().st_mtime)[-NEWEST_JOURNALS:] if folder else ()
            for path in files:
                with path.open('rb') as file:
                    file.seek(self._read.get(path, 0))
                    data = file.read()
                whole = data.rfind(b'\n') + 1  # the game may be writing the last line
                self._read[path] = self._read.get(path, 0) + whole
                for line in data[:whole].splitlines():
                    if (b'"FSSSignalDiscovered"' in line or b'"USSDrop"' in line) and b'_Localised"' in line:
                        self._learn(line)
        except OSError:
            pass  # the words known so far still count

    def _learn(self, line: bytes) -> None:
        try:
            event = json.loads(line)
        except ValueError:
            return
        for key in ('SignalName', 'USSType'):
            code, words = event.get(key), event.get(f'{key}_Localised')
            if isinstance(code, str) and isinstance(words, str) and words.strip():
                self._words[code] = words.strip()

    def name(self, raw: str) -> str | None:
        """The name as the game shows it, or None for a code without known words."""
        if not raw.startswith('$'):
            return self._without_size(raw) or None
        if raw in self._words:
            return self._words[raw]
        known = [signal_word(code, self._words) for code in raw.split()]  # the source of a mission has two or three
        return None if None in known else ' '.join(known)
