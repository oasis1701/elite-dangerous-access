"""Moving the pointer of the System Map to a place with the game's own keys, when the player asks for it.

The map pulls the pointer back to the nearest place as soon as no key is down, and the pointer glides on a little. So a key is held for the
whole way, and it goes up as far before the place as the pointer glided the last time.

What stands on the ground can only be picked after zooming in on its planet. The same keys then turn the view around the planet, and the game
picks what lies straight ahead. So the way there is the same, only on a globe.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable

from .i18n import t
from .map_flight import Keys, MapFlight, Stopped

# All numbers are our own choice. The first trip in the game took 2.4 seconds on 2026-12-30, with 2 to 4 units a second.
MOST_SECONDS = 30.0
MOST_PRESSES = 40
LONGEST_PRESS_S = 1.9  # InputGuard takes no more than 2
SHORTEST_PRESS_S = 0.03
NEAR = 0.03
SHORT_WAY = 0.6
SHARE = 0.85  # of a short way, so that it rather stops short than goes past
SETTLE_S = 0.15
LATE_S = 0.35  # a reading older than this does not count, and the key goes up
MOST_IN_VAIN = 4
STILL = 0.01
THERE = 0.03  # on the globe. The game picks the nearest place, so nothing better comes after this
MOST_ZOOMS = 4
MOST_BACKS = 3  # a page inside a panel needs two
BACK_S = 1.0  # how long the game has for each. A second key too early would close the map


@dataclass(frozen=True)
class Goal:
    """Where to go. A place on the ground also has its planet, and how far east and north it is there."""

    key: int
    name: str
    x: float = 0.0
    y: float = 0.0
    face: tuple[float, float] | None = None
    planet: Any = None


def _turned(angle: float) -> float:
    return (angle + math.pi) % (2 * math.pi) - math.pi


class SystemFlight(MapFlight):
    def __init__(self, *, look: Callable[[], Any], in_panel: Callable[[], bool] = lambda: False, **more: Any) -> None:
        super().__init__(**more)
        self._in_panel = in_panel  # whether it is certain that a side panel has the focus
        self._look_now = look  # the newest reading, without waiting
        self.arrived = False  # whether the last trip got there

    def _name(self, place: Any) -> str:
        return place.name

    def _fresh(self) -> Any:
        """The newest reading, or None when the map is closed or the readings stopped."""
        seen = self._look_now()
        return seen if seen is not None and self._clock() - seen.captured_mono <= LATE_S else None

    def _settled(self) -> Any:
        """A reading from after this moment."""
        asked = self._clock()
        while self._clock() - asked < 1.0:
            self._check()
            seen = self._look_now()
            if seen is not None and seen.captured_mono >= asked:
                return seen
            self._sleep(0.02)
        raise Stopped(t('지도를 읽을 수 없음', 'the map can not be read'))

    def run(self, place: Any, keys: Keys) -> str:
        """Go there and return what to say."""
        name, self.arrived = place.name, False
        self._until = self._clock() + MOST_SECONDS
        if not self._hands_off():
            return t('{name}: 키를 놓고 다시 시도', '{name}: let go of the keys and try again', name=name)
        self._pressed = False
        try:
            self._leave_panel(keys)
            self._go(place, keys)
            self.arrived = True
            return t('{name}, 스페이스를 짧게 누르면 열기, 길게 누르면 경로 설정', '{name}, tap Space to open it, hold Space to plot', name=name)
        except Stopped as why:
            self._note({'step': 'stopped', 'why': str(why)})
            if not self._pressed:
                return t('{name}(으)로 이동 안 됨, {why}', 'Not going to {name}, {why}', name=name, why=why)
            return t('{name}에 도달하지 못함, {why}', 'Did not reach {name}, {why}', name=name, why=why)

    def _leave_panel(self, keys: Keys) -> None:
        """Go back from the buttons beside a card to the map. On the map itself the same key would close it."""
        for _ in range(MOST_BACKS):
            if not self._menu():
                return
            if not self._in_panel() or keys.get('back') is None:
                break
            self._hold('back', keys, 0.08, lambda _now: False)
            pressed = self._clock()
            while self._in_panel() and self._clock() - pressed < BACK_S:
                self._check()
                self._sleep(0.03)
            self._sleep(SETTLE_S)
        if self._menu():
            raise Stopped(t('메뉴에 포커스가 있음. 백스페이스로 지도로 돌아감', 'a menu has the focus. Backspace leads back to the map'))

    def _go(self, place: Goal, keys: Keys) -> None:
        planet, seen = place.planet, self._settled()
        for way in ('in', 'out') if planet is not None else ():
            self._key(way, keys)
        if seen.around and seen.around != (planet.key if planet is not None else 0):
            self._zoom('out', keys, lambda now: not now.around)
        if planet is None:
            self._steer(place.key, keys, lambda now: (place.x - now.pointer[0], place.y - now.pointer[1]))
            return
        if not self._settled().around:
            self._steer(planet.key, keys, lambda now: (planet.x - now.pointer[0], planet.y - now.pointer[1]))
            self._zoom('in', keys, lambda now: now.around)
        self._steer(place.key, keys, lambda now: (_turned(place.face[0] - now.face[0]), place.face[1] - now.face[1]), globe=planet.key)

    @staticmethod
    def _key(way: str, keys: Keys) -> tuple[str, tuple[str, ...]]:
        key = keys.get(way)
        if key is None:
            raise Stopped(t('지도를 움직이는 키가 없음', 'a key that moves the map has no keyboard binding'))
        return key

    def _hold(self, way: str, keys: Keys, seconds: float, done: Callable[[Any], bool]) -> Any:
        """Hold a key until ``done``. Returns the reading from when it went up."""
        key = self._key(way, keys)

        def enough() -> bool:
            if self._let_go():
                return True
            now = self._fresh()
            return now is None or done(now)

        self._check()
        self._pressed = True
        try:
            in_front = self._press(*key, seconds, enough)
        except ValueError:  # InputGuard does not know every key
            raise Stopped(t('모드가 {key} 키를 누를 수 없음', 'the mod can not press the key {key}', key=key[0].removeprefix('Key_'))) from None
        if not in_front:
            raise Stopped(t('게임이 앞에 있지 않음', 'the game is not in front'))
        up = self._fresh()
        if up is None and not self._player_acted() and self._on_map():
            raise Stopped(t('지도를 읽을 수 없음', 'the map can not be read'))
        self._check()
        return up

    def _zoom(self, way: str, keys: Keys, done: Callable[[Any], bool]) -> None:
        for _ in range(MOST_ZOOMS):
            self._hold(way, keys, LONGEST_PRESS_S, done)
            self._sleep(SETTLE_S)
            if done(self._settled()):
                self._note({'step': f'zoom {way}'})
                return
        raise Stopped(t('지도가 확대/축소되지 않음', 'the map does not zoom'))

    def _steer(self, key: int, keys: Keys, away_from: Callable[[Any], tuple[float, float]], globe: int = 0) -> None:
        """Press until the game has this place. ``away_from`` says how far it still is, to the right and up, or east and north on this planet."""
        in_vain, glide, speed = 0, [0.0, 0.0], 0.0
        for _ in range(MOST_PRESSES):
            seen = self._settled()
            away = away_from(seen)
            if seen.around != globe:
                raise Stopped(t('지도가 다른 곳을 확대함', 'the map zoomed in on something else') if seen.around else t('시점이 행성을 벗어남', 'the view left the planet'))
            if seen.under == key:
                self._sleep(SETTLE_S)
                if self._settled().under == key:
                    self._note({'step': 'there', 'away': [round(v, 2) for v in away]})
                    return
                continue
            if globe and math.hypot(*away) < THERE:
                raise Stopped(t('다른 장소가 너무 가까움', 'another place is too close to it') if seen.under else t('게임이 선택하지 않음', 'the game does not pick it'))
            axis = 0 if abs(away[0]) >= abs(away[1]) else 1
            left, sign = abs(away[axis]), 1 if away[axis] > 0 else -1
            way = ('right' if sign > 0 else 'left') if axis == 0 else ('forward' if sign > 0 else 'backward')
            early = max(NEAR, min(glide[axis], 0.7 * left)) if not globe else min(glide[axis], 0.7 * left)
            # On a short way the readings come too late to stop in time, so the time decides. On a long one it is only a limit.
            enough = left / speed * (SHARE if left < SHORT_WAY else 1.5) if speed else LONGEST_PRESS_S
            began = self._clock()
            up = self._hold(way, keys, min(LONGEST_PRESS_S, max(SHORTEST_PRESS_S, enough)), lambda now: away_from(now)[axis] * sign <= early)
            held = max(self._clock() - began, 0.01)
            self._sleep(SETTLE_S)
            after = away_from(self._settled())
            moved = left - after[axis] * sign
            glide[axis] = min(0.8, max(0.0, (away_from(up)[axis] - after[axis]) * sign)) if up is not None else glide[axis]
            speed = moved / held if moved > STILL else speed
            self._note({'step': way, 'away': round(left, 2), 'held': round(held, 3), 'moved': round(moved, 2), 'glide': round(glide[axis], 2)})
            in_vain = in_vain + 1 if math.dist(after, away) < STILL else 0
            if in_vain >= MOST_IN_VAIN:
                raise Stopped(t('포인터가 움직이지 않음', 'the pointer does not move'))
        raise Stopped(t('시간이 너무 오래 걸림', 'it took too long'))
