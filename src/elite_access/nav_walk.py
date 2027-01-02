"""Going to a row of the Navigation tab with the game's own arrow keys, and opening its Details window.

The rows change places while the ship flies, so the walk follows the id of the row. After every run of presses it reads the list again and
goes by what stands there now. Space is pressed only when two readings in a row have the focus on the place, and afterwards the name in
the Details window is compared. It presses none of the buttons in there.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from .i18n import t

Key = tuple[str, tuple[str, ...]]
# All numbers are our own choice. The game took every press of 17 ms with 17 ms between them on 2026-12-30, docked, 80 of 80.
PRESS_S = PAUSE_S = 0.017
SETTLE_S = 0.08  # after a run of presses, and between the two looks before Space
OPEN_PRESS_S = 0.06
OPEN_WAIT_S = 2.0
MOST_SECONDS = 15.0
MOST_BAD_READINGS = 6
ARROWS = {'Key_UpArrow', 'Key_DownArrow', 'Key_Up', 'Key_Down'}
ACTIONS = {'up': 'UI_Up', 'down': 'UI_Down', 'open': 'UI_Select'}


class Stopped(Exception):
    """Ends the walk. The text says why and is spoken."""


def panel_keys(bindings: Any) -> dict[str, Key | None]:
    """The keys that move through the panel. An arrow comes before W and S, because those fly the ship if the panel closes meanwhile."""
    contexts = bindings.get('actions_by_context') if isinstance(bindings, dict) else None
    places = [*contexts.values()] if isinstance(contexts, dict) else []
    places.append(bindings.get('actions') if isinstance(bindings, dict) else None)

    def key_for(action: str) -> Key | None:
        found = [(entry['key'].strip(), tuple(m for m in entry.get('modifiers') or () if isinstance(m, str) and m))
                 for place in places if isinstance(place, dict) for entry in place.get(action) or ()
                 if isinstance(entry, dict) and entry.get('device') in (None, 'Keyboard')
                 and isinstance(entry.get('key'), str) and entry['key'].strip() not in ('', '{NoDevice}')]
        return next((key for key in found if key[0] in ARROWS), found[0] if found else None)

    return {way: key_for(action) for way, action in ACTIONS.items()}


def shorter_way(at: int, to: int, count: int) -> int:
    """How many rows down, or up when negative. The list goes round at its ends."""
    down = (to - at) % count
    return down if down <= count - down else down - count


class NavWalk:
    """One walk, on a thread of its own. The worker collects what there is to say with ``take``.

    ``stop`` is set by any key. The key gate clears it at Enter and not the walk, so that a key pressed before the first step counts too.
    """

    def __init__(self, *, read: Callable[[], Any], press: Callable[[str, tuple[str, ...], float], bool], open_panel: Callable[[], bool],
                 stop: threading.Event, name_of: Callable[[str], str | None], note: Callable[[dict], None] = lambda _d: None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
        self._read, self._press, self._open_panel, self._stop, self._name_of = read, press, open_panel, stop, name_of
        self._note, self._clock, self._sleep = note, clock, sleep
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._news: list[tuple[str, str]] = []
        self.may_open = threading.Event()  # set once the worker has said the name, so that the game's line comes after it

    def start(self, row: Any, keys: dict[str, Key | None]) -> None:
        self._thread = threading.Thread(target=self._work, args=(row, keys), name='nav-walk', daemon=True)
        self._thread.start()

    def take(self) -> list[tuple[str, str]]:
        """What happened since the last call: ('there', name), then ('end', text), which is empty when all went well."""
        with self._lock:
            news, self._news = self._news, []
        return news

    def _tell(self, what: str, text: str) -> None:
        with self._lock:
            self._news.append((what, text))

    def _work(self, row: Any, keys: dict[str, Key | None]) -> None:
        name = self._name_of(row.name) or ''
        try:
            self._go(row, keys)
            self._tell('there', name)
            self._open(row, name, keys['open'])
            self._tell('end', '')
        except Stopped as why:
            self._note({'step': 'stopped', 'why': str(why)})
            self._tell('end', self._where_it_stopped() if self._stop.is_set() else str(why))
        except Exception as error:  # the game may close or lose the front in the middle of a key
            self._note({'step': 'error', 'error': type(error).__name__})
            self._tell('end', t('{name}(으)로 이동 중단됨', 'Going to {name} stopped', name=name))

    def _where_it_stopped(self) -> str:
        seen = self._read()
        if seen is None or seen.focused is None or not 0 <= seen.focused < len(seen.rows):
            return t('중지됨', 'Stopped')
        return t('{name}에서 중지됨', 'Stopped at {name}', name=self._name_of(seen.rows[seen.focused].name) or t('알 수 없음', 'unknown'))

    def _check(self) -> None:
        if self._stop.is_set():
            raise Stopped(t('중지됨', 'Stopped'))
        if not self._open_panel():
            raise Stopped(t('탐색 패널이 닫힘', 'The Navigation tab was closed'))

    def _hit(self, key: Key, seconds: float) -> None:
        self._check()
        if not self._press(*key, seconds):
            raise Stopped(t('게임이 앞에 있지 않음', 'The game is not in front'))

    def _go(self, row: Any, keys: dict[str, Key | None]) -> None:
        if None in keys.values():
            raise Stopped(t('패널을 움직이는 키보드 키가 없음', 'A key that moves through the panel has no keyboard binding'))
        until, bad, there, name = self._clock() + MOST_SECONDS, 0, False, self._name_of(row.name)
        while True:
            self._check()
            if self._clock() > until:
                raise Stopped(t('{name}에 도달하지 못함, 목록이 계속 바뀜', 'Did not reach {name}, the list keeps changing', name=name))
            seen = self._read()
            rows = seen.rows if seen is not None else ()
            place = next((i for i, r in enumerate(rows) if r.id == row.id and r.name == row.name), None)
            if place is None or seen.focused is None or not 0 <= seen.focused < len(rows):
                bad, there = bad + 1, False
                if bad >= MOST_BAD_READINGS:
                    raise Stopped(t('{name}이(가) 더 이상 목록에 없음', '{name} is no longer in the list', name=name) if rows and place is None
                                  else t('목록을 읽을 수 없음', 'The list can not be read'))
                self._sleep(SETTLE_S)
                continue
            bad, way = 0, shorter_way(seen.focused, place, len(rows))
            self._note({'step': 'look', 'at': seen.focused, 'to': place, 'rows': len(rows), 'way': way})
            if way == 0:
                if there:
                    return
                there = True
                self._sleep(SETTLE_S)
                continue
            there = False
            for _ in range(abs(way)):
                self._hit(keys['down' if way > 0 else 'up'], PRESS_S)
                self._sleep(PAUSE_S)
            self._sleep(SETTLE_S)

    def _open(self, row: Any, name: str, key: Key) -> None:
        self.may_open.wait(1.0)
        seen = self._read()  # saying the name took a moment, and the rows may have moved in it
        if seen is None or seen.focused is None or not 0 <= seen.focused < len(seen.rows) or seen.rows[seen.focused].id != row.id:
            raise Stopped(t('목록이 바뀜, 다시 시도하세요', 'The list has just changed, try again'))
        self._hit(key, OPEN_PRESS_S)
        until = self._clock() + OPEN_WAIT_S
        while self._clock() < until:
            self._sleep(SETTLE_S)
            seen = self._read()
            if seen is not None and seen.title:
                self._note({'step': 'open', 'title': seen.title})
                if seen.title != row.name and self._name_of(seen.title) != name:
                    raise Stopped(t('주의: 다른 장소가 열림, {name}', 'Careful, another place is open, {name}',
                                    name=self._name_of(seen.title) or t('알 수 없음', 'unknown')))
                return
        raise Stopped(t('세부 정보 창이 열리지 않음', 'The Details window did not open'))
