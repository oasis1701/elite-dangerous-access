"""Moving the Galaxy Map to a star with the game's own keys, when the player asks for it.

After each short press the place under the centre is read again, and the next press depends only on that. It ends when the game itself says
that the star is under the centre. It picks nothing: Space stays with the player. Any key from the player ends it. The way of steering
follows ``galaxy_map_snap.py`` of the main project.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from .i18n import t
from .map_flight import Keys, MapFlight, Stopped
from .post_jump_avoidance_helpers import _first_keyboard_entry

ACTIONS = {'forward': 'CamTranslateForward', 'backward': 'CamTranslateBackward', 'left': 'CamTranslateLeft', 'right': 'CamTranslateRight',
           'up': 'CamTranslateUp', 'down': 'CamTranslateDown', 'in': 'CamZoomIn', 'out': 'CamZoomOut', 'back': 'UI_Back'}
# All numbers are our own choice.
FIRST_SPEED = 20.0  # light years a second, until the first press has shown the real one
SHORTEST_PRESS_S, LONGEST_PRESS_S, FIRST_PRESS_S = 0.03, 0.7, 0.15
SHARE = 0.85  # of the way, so that it rather stops short than goes past
CLOSE_LY = 0.15  # nearer than this no press helps
STILL_LY = 0.02
MOST_SECONDS = 25.0  # without getting nearer. A star 300 light years away takes most of a minute.
SAY_EVERY_S = 10.0  # how far it still is, because the game also clicks at the stars on the way
MOST_IN_VAIN = 5  # presses in a row that did not move the map, or moved it the wrong way


def map_keys(bindings: Any) -> Keys:
    """The keys that move the map. None for one that has no key, because a guess could press anything."""
    contexts = bindings.get('actions_by_context') if isinstance(bindings, dict) else None
    places = [*contexts.values(), bindings.get('actions')] if isinstance(contexts, dict) else [bindings.get('actions')] if isinstance(bindings, dict) else []
    return {way: next(filter(None, (_first_keyboard_entry(p, action) for p in places if isinstance(p, dict))), None)
            for way, action in ACTIONS.items()}


def way_to(camera: Any, place: tuple[float, float, float]) -> dict[str, float]:
    """How far the star is forward, right and up from the centre of the map, as the keys move it. The picture may be turned."""
    dx, dy, dz = (b - a for a, b in zip(camera.pivot_pos, place))
    sin, cos = math.sin(math.radians(camera.yaw_deg)), math.cos(math.radians(camera.yaw_deg))
    return {'forward': dx * sin + dz * cos, 'right': dx * cos - dz * sin, 'up': dy}


OTHER_WAY = {'forward': 'backward', 'right': 'left', 'up': 'down'}


class GalaxyFlight(MapFlight):
    """To a star, press by press."""

    def __init__(self, *, camera: Callable[[], Any], **more: Any) -> None:
        super().__init__(**more)
        self._camera = camera

    def _name(self, star: Any) -> str:
        return star.star_system

    def run(self, star: Any, keys: Keys) -> str:
        """Fly there and return what to say."""
        name, start = star.star_system, self._clock()
        self._until, self._say_due, self._nearest = start + MOST_SECONDS, start + SAY_EVERY_S, math.inf
        if not self._hands_off():
            return t('{name}: 키를 놓고 다시 시도', '{name}: let go of the keys and try again', name=name)
        self._left: float | None = None
        try:
            self._fly(star, keys)
            if self._menu():  # there Space would press what has the focus
                return t('{name} 지도 중앙에 있음, 메뉴에 포커스가 있음', '{name} is under the centre, but a menu has the focus', name=name)
            return t('{name}, 스페이스로 열기', '{name}, press Space to open it', name=name)
        except Stopped as why:
            self._note({'step': 'stopped', 'why': str(why), 'left': self._left})
            if self._left is None:
                return t('{name}(으)로 이동 안 됨, {why}', 'Not going to {name}, {why}', name=name, why=why)
            return t('{name}에 도달하지 못함, {why}, {left:.1f}광년 남음', 'Did not reach {name}, {why}, {left:.1f} light years left',
                     name=name, why=why, left=self._left)

    def _look(self) -> Any:
        """The camera once it stands still. The map can glide on after a press."""
        last, failed = None, 0
        while True:
            self._check()
            camera = self._camera()
            if camera is None:
                failed += 1
                if failed >= 6:
                    raise Stopped(t('지도를 읽을 수 없음', 'the map can not be read'))
            elif last is not None and math.dist(camera.pivot_pos, last.pivot_pos) < STILL_LY:
                return camera
            last = camera or last
            self._sleep(0.05)

    def _report(self) -> None:
        now = self._clock()
        if self._left <= self._nearest - 1.0:
            self._nearest, self._until = self._left, now + MOST_SECONDS
        if now >= self._say_due:
            self._say_due = now + SAY_EVERY_S
            with self._lock:
                self._result = t('{left:.0f}광년 남음', '{left:.0f} light years left', left=self._left)

    def _fly(self, star: Any, keys: Keys) -> None:
        speeds: dict[str, float] = {}
        camera, in_vain, close = self._look(), 0, 0
        while camera.hovered_system_address != star.system_address:
            away = way_to(camera, star.star_pos)
            self._left = round(math.dist(camera.pivot_pos, star.star_pos), 1)
            self._report()
            axis = max(away, key=lambda a: abs(away[a]))
            plane = 'up' if axis == 'up' else 'flat'  # up and down can be slower than the sides, so their speeds are learnt apart
            if abs(away[axis]) < max(CLOSE_LY, 0.6 * SHORTEST_PRESS_S * speeds.get(plane, 0.0)):
                close += 1
                if close >= 5:
                    raise Stopped(t('게임이 그 별을 잡지 않음', 'the game does not catch the star'))
                self._sleep(0.1)
                camera = self._look()
                continue
            way = axis if away[axis] > 0 else OTHER_WAY[axis]
            if keys.get(way) is None:
                raise Stopped(t('지도를 움직이는 키가 없음', 'a key that moves the map has no keyboard binding'))
            key, modifiers = keys[way]
            longest = LONGEST_PRESS_S if plane in speeds else FIRST_PRESS_S
            seconds = min(longest, max(SHORTEST_PRESS_S, SHARE * abs(away[axis]) / speeds.get(plane, FIRST_SPEED)))
            self._check()
            if not self._press(key, modifiers, seconds, self._let_go):
                raise Stopped(t('게임이 앞에 있지 않음', 'the game is not in front'))
            self._sleep(0.05)
            camera = self._look()
            moved = (away[axis] - way_to(camera, star.star_pos)[axis]) * (1 if away[axis] > 0 else -1)
            self._note({'step': way, 'away': round(away[axis], 2), 'seconds': round(seconds, 3), 'moved': round(moved, 2),
                        'zoom': round(camera.zoom, 1), 'under': camera.hovered_system_address})
            in_vain = in_vain + 1 if moved < STILL_LY else 0
            if in_vain >= MOST_IN_VAIN:
                raise Stopped(t('지도가 움직이지 않음', 'the map does not move'))
            if moved >= STILL_LY:
                speeds[plane] = moved / seconds
        self._note({'step': 'there', 'left': round(math.dist(camera.pivot_pos, star.star_pos), 2)})
