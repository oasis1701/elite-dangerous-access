"""What the flights over the Galaxy Map and the System Map share: the thread, the player's say, and when to let go of a key."""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from .i18n import t

Keys = dict[str, tuple[str, tuple[str, ...]] | None]


class Stopped(Exception):
    """Ends the flight. The text says why and is spoken."""


class MapFlight:
    """One flight at a time, on a thread of its own. The worker collects what there is to say with ``take_result``, also on the way.

    It presses only the keys that move the map. It picks nothing, so Space stays with the player, and any key from the player ends it.
    """

    def __init__(self, *, may_press: Callable[[], bool], menu: Callable[[], bool], on_map: Callable[[], bool],
                 press: Callable[[str, tuple[str, ...], float, Callable[[], bool]], bool], human: Callable[[], tuple[bool, int]],
                 note: Callable[[dict], None] = lambda _d: None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._may_press, self._menu, self._on_map, self._press, self._human = may_press, menu, on_map, press, human
        self._note, self._clock, self._sleep = note, clock, sleep
        self._thread: threading.Thread | None = None
        self._result: str | None = None
        self._lock = threading.Lock()
        self._until = 0.0

    def run(self, target: Any, keys: Keys) -> str:
        raise NotImplementedError

    def _name(self, target: Any) -> str:
        raise NotImplementedError

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, target: Any, keys: Keys) -> bool:
        if self.running:
            return False
        self._thread = threading.Thread(target=self._work, args=(target, keys), name='map-flight', daemon=True)
        self._thread.start()
        return True

    def take_result(self) -> str | None:
        with self._lock:
            result, self._result = self._result, None
        return result

    def _work(self, target: Any, keys: Keys) -> None:
        try:
            text = self.run(target, keys)
        except Exception as error:  # the game may close or lose the front in the middle of a key
            self._note({'step': 'error', 'error': type(error).__name__})
            text = t('{name}(으)로 이동 중단됨', 'Going to {name} stopped', name=self._name(target))
        with self._lock:
            self._result = text

    def _hands_off(self) -> bool:
        """Wait until the keys that started this are up. From then on any key ends it."""
        start = self._clock()
        while self._human()[0]:
            if self._clock() - start > 2.0:
                return False
            self._sleep(0.03)
        self._began = self._human()[1]
        return True

    def _player_acted(self) -> bool:
        held, last = self._human()
        return held or last > self._began

    def _let_go(self) -> bool:
        """Asked many times while a key is down. The same key flies the ship, so it must not stay down when the map closes."""
        return self._player_acted() or not self._on_map()

    def _check(self) -> None:
        if self._player_acted():
            raise Stopped(t('취소됨', 'cancelled'))
        if self._clock() > self._until:
            raise Stopped(t('시간이 너무 오래 걸림', 'it took too long'))
        if not self._on_map():
            raise Stopped(t('지도가 닫혔거나 읽을 수 없음', 'the map is closed or can not be read'))
        if not self._may_press():
            raise Stopped(t('입력 중이거나 다른 화면이 열려 있음', 'you are typing or another window is open'))
