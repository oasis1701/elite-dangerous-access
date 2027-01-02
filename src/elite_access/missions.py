"""Which missions the pilot has accepted, which are only offered, and the words for both.

The game's memory holds both in one list, and nothing in an entry tells them apart (build b1e9c86c, 2027-01-01). A messenger offers a
mission in space, and the entry is there long before the pilot meets them. The journal writes down every mission that was accepted,
so an entry of the memory that the journal does not have is an offer.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Callable, Mapping

from .i18n import format_credits, join_names, pick, plural_en, t

ENDED = ('MissionCompleted', 'MissionFailed', 'MissionAbandoned')
EVENTS = ('LoadGame', 'Missions', 'MissionAccepted', 'MissionRedirected', *ENDED)


class MissionBook:
    """Takes the events of the journal and the list of the memory, which comes as a ``Missions`` event with ``FromMemory``."""

    def __init__(self) -> None:
        self._accepted: dict[int, dict[str, Any]] = {}
        self._memory: dict[int, dict[str, Any]] = {}
        self._ended: set[int] = set()  # the memory can hold them a little longer
        self._told = False  # whether the journal has said which missions this commander has

    def see(self, data: Mapping[str, Any]) -> dict[str, Any] | None:
        """Take one event. Returns the mission that it ended."""
        event, number = data.get('event'), data.get('MissionID')
        if event == 'LoadGame':
            self._told = False  # maybe another commander, and the list follows a moment later
        elif event == 'Missions' and isinstance(data.get('Active'), list):
            listed = self._by_number(data['Active'])
            if data.get('FromMemory'):
                self._memory = listed
            else:
                self._accepted = {n: self._joined(self._accepted.get(n), entry) for n, entry in listed.items()}
                self._ended = {n for key in ('Failed', 'Complete') for n in self._by_number(data.get(key))}
                self._told = True
        elif type(number) is not int:
            return None
        elif event == 'MissionAccepted':
            self._accepted[number] = copy.deepcopy(dict(data))
        elif event == 'MissionRedirected':
            new = {k: data[k] for k in ('NewDestinationSystem', 'NewDestinationStation') if isinstance(data.get(k), str) and data[k].strip()}
            if number in self._accepted:
                self._accepted[number].update(new)
        elif event in ENDED:
            self._ended.add(number)
            in_memory = self._memory.pop(number, None)
            return self._accepted.pop(number, None) or in_memory
        return None

    def active(self) -> list[dict[str, Any]]:
        """The accepted missions. Until the journal has told them, everything in the memory counts as one, as nobody knows better."""
        numbers = self._accepted if self._told else {**self._memory, **self._accepted}
        return [self._joined(self._accepted.get(n), self._memory.get(n)) for n in numbers if n not in self._ended]

    def offers(self) -> list[dict[str, Any]]:
        return [copy.deepcopy(m) for n, m in self._memory.items() if n not in self._accepted and n not in self._ended] if self._told else []

    def catch_up(self, folder: Path | None) -> None:
        """Read from the journal what happened before the mod was started, from the newest list of missions on."""
        found: list[dict[str, Any]] = []
        try:
            files = sorted(folder.glob('Journal.*.log'), key=lambda p: (p.stat().st_mtime, p.name), reverse=True) if folder else []
            for path in files:
                events = [e for e in map(self._parsed, path.read_bytes().splitlines()) if e]
                found[:0] = events
                if any(e['event'] == 'Missions' for e in events):
                    break
        except OSError:
            return  # without the whole story nothing may be called an offer
        for event in found:
            self.see(event)

    @staticmethod
    def _parsed(line: bytes) -> dict[str, Any] | None:
        if b'Mission' not in line and b'"LoadGame"' not in line:
            return None
        try:
            event = json.loads(line)
        except ValueError:
            return None  # the game may be writing the last line
        return event if isinstance(event, dict) and event.get('event') in EVENTS else None

    @staticmethod
    def _by_number(entries: Any) -> dict[int, dict[str, Any]]:
        return {e['MissionID']: copy.deepcopy(e) for e in entries or () if isinstance(e, dict) and type(e.get('MissionID')) is int}

    @staticmethod
    def _joined(old: Mapping[str, Any] | None, new: Mapping[str, Any] | None) -> dict[str, Any]:
        """The newer entry with what only the older one has, because the lists leave out what was said when a mission was accepted."""
        return copy.deepcopy({**(old or {}), **{k: v for k, v in (new or {}).items() if v or not (old or {}).get(k)}})


_CAMEL_BOUNDARY = re.compile(r'(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')


def _humanize(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ''
    low = cleaned.casefold()
    if cleaned.startswith('$') or cleaned.endswith(';') or low.startswith('mission_') or low.endswith('_name') or '_' in cleaned:
        cleaned = cleaned.strip('$').rstrip(';').strip()
        if cleaned.casefold().startswith('mission_'):
            cleaned = cleaned[len('mission_'):]
        if cleaned.casefold().endswith('_name'):
            cleaned = cleaned[:-len('_name')]
        parts: list[str] = []
        for part in cleaned.split('_'):
            part = part.strip()
            if not part:
                continue
            parts.append(_CAMEL_BOUNDARY.sub(' ', part))
        return ' '.join(parts).strip()
    return cleaned


def mission_name(mission: Mapping[str, Any]) -> str:
    for key in ('LocalisedName', 'Name_Localised'):
        val = mission.get(key)
        if isinstance(val, str):
            stripped = val.strip()
            if stripped and not stripped.startswith('$'):
                return stripped
    raw_name = mission.get('Name')
    if isinstance(raw_name, str):
        humanized = _humanize(raw_name)
        if humanized:
            return humanized
    return t('임무 {mid}', 'Mission {mid}', mid=mission.get('MissionID'))


def _expiry(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def mission_detail(mission: Mapping[str, Any], now: datetime | None) -> str:
    """One mission with its verified destination and remaining time (only fields that exist)."""
    parts = [mission_name(mission)]
    system = mission.get('NewDestinationSystem') or mission.get('DestinationSystem')
    station = mission.get('NewDestinationStation') or mission.get('DestinationStation')
    dest = [v.strip() for v in (system, station) if isinstance(v, str) and v.strip() and not v.strip().startswith('$')]
    if dest:
        parts.append(t('목적지 {dest}', 'destination {dest}', dest=', '.join(dest)))
    expiry = _expiry(mission.get('Expiry'))
    if expiry is not None and now is not None:
        remaining = (expiry - now).total_seconds()
        if remaining <= 0:
            parts.append(pick('기한 만료', 'expired'))
        else:
            mins = max(1, int(remaining // 60))
            hours, mins_rem = divmod(mins, 60)
            if hours:
                parts.append(t('남은 시간 {h}시간 {m}분', '{h} h {m} min left', h=hours, m=mins_rem))
            else:
                parts.append(t('남은 시간 {m}분', '{m} min left', m=mins))
    return ', '.join(parts)


def offer_line(mission: Mapping[str, Any]) -> str:
    reward = mission.get('Reward')
    return ', '.join(filter(None, (mission_name(mission), format_credits(reward) if type(reward) is int and reward > 0 else '')))


def offer_detail(mission: Mapping[str, Any]) -> str:
    """An offer with its destination, which is not the place where it can be accepted."""
    name, _, place = mission_detail(mission, None).partition(', ')
    return ', '.join((offer_line(mission), pick('수락하면', 'once accepted'), place)) if place else offer_line(mission)


def offers_line(offers: list[dict[str, Any]], words: Callable[[Mapping[str, Any]], str]) -> str:
    return t('임무 제안 {n}건: {names}', '{n_en}: {names}', n=len(offers), n_en=plural_en(len(offers), 'mission offer'),
             names=join_names([words(m) for m in offers], sep=' / '))
