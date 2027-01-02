"""Landing on open ground: joins the ground, the beacon and speech (agreed with the owner, 2026-12-27).

The provider's thread reads the ship several times a second and moves the beacon at once. Speech comes from the worker's own thread.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from ..i18n import pick, t
from ..landing.guide import FlatGuide
from ..landing.square import TOO_STEEP_DEG
from ..ui import UIProvider
from .beacon_line import BeaconSubject
from .object_tracking import GROUND, UNREAD, Tracked

HIGHEST_M = 500.0  # the game stops measuring where the ship is over the ground somewhere between 550 and 750 meters
LEFT_M = 1000.0  # our own choice: this high, the pilot has given up landing here


class LandingMixin:
    """Belongs to the worker."""

    _flat_guide: FlatGuide | None = None
    _landing_monitor_active = False
    _landing_read = False  # whether the ground could be read at all, which it can't on other game versions
    _landing_gear_was_down = False

    @staticmethod
    def _landing_aside(work: Callable[[], None]) -> None:
        threading.Thread(target=work, name='elite-flat-ground', daemon=True).start()

    def _sync_landing_monitoring(self, *, vehicle_ctx: str | None, open_screen: bool) -> None:
        """Read the ground while the ship may land. ``open_screen`` is a panel, a map or the mod's own dashboard."""
        if not isinstance(self.provider, UIProvider):
            return
        value = self._read_valid_state
        guide, height = self._flat_guide, value('position.altitude')
        want = (vehicle_ctx == 'ship' and not open_screen and value('vehicle.landed') is not True and value('vehicle.docked') is not True
                and self._over_open_ground() and height <= HIGHEST_M
                and (value('controls.landing_gear') is True or (guide is not None and guide.busy)))
        if want and guide is None:
            self._flat_guide = FlatGuide(self._landing_aside)
        if want != self._landing_monitor_active:
            self._landing_monitor_active = want
            self.provider.set_ground_monitoring('ship', self._on_landing_sample if want else None)
        if guide is not None and (vehicle_ctx not in ('ship', None) or value('flight.supercruise') is True or value('vehicle.docked') is True):
            self._end_landing()

    def _end_landing(self) -> None:
        """The pilot is somewhere else. This lets go of the ground too, which is large."""
        guide, self._flat_guide = self._flat_guide, None
        if guide is not None:
            guide.end()

    def _on_landing_sample(self, reading: Any, grids: tuple) -> bool:
        """Runs on the provider's thread. True when all grids have to be read again."""
        guide = self._flat_guide
        if guide is None:
            return False
        self._landing_read = self._landing_read or reading is not None
        again = guide.feed(reading, grids, time.monotonic())
        if self._ground_is_tracked() and self._is_beacon_tracking_active():
            compass = self._resolve_live_compass_snapshot(getattr(self, '_last_compass_snap', None), from_callback=True)
            self._push_effective_compass_to_assists(compass, from_callback=True)
        return again

    # --- the slope right below --------------------------------------------------------------------------------

    def _ground_slope(self) -> float | None:
        """The slope that the game has measured below the ship, in degrees."""
        guide = self._flat_guide
        reading = guide.reading(time.monotonic()) if guide is not None else None
        return reading.footing.slope_deg if reading is not None and reading.footing is not None else None

    def _ground_too_steep(self) -> bool:
        """Whether the notes for good ground have to stay quiet. Where the slope could be read but was not, nobody can promise good ground."""
        if not self._landing_read:
            return False
        slope = self._ground_slope()
        return slope is None or slope > TOO_STEEP_DEG

    # --- the key ----------------------------------------------------------------------------------------------

    def _why_no_flat_ground(self) -> str | None:
        from native.landing_reader import KNOWN_LANDING_PLACES_BY_BUILD

        value = self._read_valid_state
        if value('context.vehicle') != 'ship':
            return pick('함선에서만 가능', 'Only in the ship')
        if value('vehicle.landed') is True:
            return pick('현재 착륙 완료 상태입니다.', 'Currently landed.')
        if value('vehicle.docked') is True or not self._over_open_ground():
            return pick('착륙할 수 있는 지형 위가 아님', 'Not over open ground')
        if self.install.get('build_id') not in KNOWN_LANDING_PLACES_BY_BUILD:
            return pick('이 게임 버전에서는 지원되지 않음', 'Not supported on this game version')
        if value('position.altitude') > HIGHEST_M:
            return t('너무 높음, {n}미터 아래로 내려가세요', 'Too high, go below {n} meters', n=round(HIGHEST_M))
        return None

    def _handle_flat_ground_hotkey(self) -> None:
        if self._hotkey_out_of_game_blocked():
            return
        why = self._why_no_flat_ground()
        if why is not None:
            self._say_landing(why, answer=True)
            return
        if self._flat_guide is None:
            self._flat_guide = FlatGuide(self._landing_aside)
        self._flat_guide.ask(time.monotonic())  # the answer comes from _poll_landing

    def _say_landing(self, text: str, *, answer: bool = False) -> None:
        now = time.monotonic_ns()
        self.deliver([self.engine.make_message(text, 55, f'hud:flat_ground:{now}', scope='hud_query') if answer
                      else self.engine.make_message(text, 50, 'landing:guide', scope='status')])
        self.record('system', 'landing_line', {'text': text})

    # --- on the way -------------------------------------------------------------------------------------------

    def _ground_is_tracked(self) -> bool:
        tracked = getattr(self, '_tracked_object', None)
        return tracked is not None and tracked.key[0] == GROUND

    def _poll_landing(self) -> None:
        guide = self._flat_guide
        if self.engine is None:
            return
        if guide is None or (guide.place is not None and not self._ground_is_tracked()):  # landed, or something else has the beacon
            if guide is not None and (not guide.asking or guide.asks_by_itself):
                guide.end()
        if self._ground_is_tracked() and (guide is None or guide.place is None or self._gives_up_landing()):
            text = self._end_tracking(pick('추적 중지', 'Tracking stopped'))
            if guide is not None:
                guide.end()
            self._say_landing(text)
        if guide is None:
            return
        gear = self._read_valid_state('controls.landing_gear')
        before = guide.place
        for text in guide.lines(time.monotonic(), gear is not False):
            place = guide.place  # the thread that reads the game may take it away at any time
            found = place is not None and place is not before
            if found:
                text += self._track_ground(place, gear is True)
            self._say_landing(text, answer=found)

    def _gives_up_landing(self) -> bool:
        gear, height = self._read_valid_state('controls.landing_gear'), self._read_valid_state('position.altitude')
        raised = gear is False and self._landing_gear_was_down
        if gear is not None:
            self._landing_gear_was_down = gear
        return raised or (isinstance(height, (int, float)) and height > LEFT_M)

    def _track_ground(self, place: Any, gear_down: bool) -> str:
        """Put the beacon on the place, as for any object that is tracked. What has to be added to the line comes back."""
        name = pick('평지', 'flat ground')
        self._landing_gear_was_down = gear_down
        objects, around = self._objects_around(), getattr(self, '_object_list', None)
        self._tracked_object = Tracked((GROUND, place.serial), name, UNREAD if objects is None else self._game_target(objects), False)
        if around is not None:
            around.chosen = None  # so that Home stops this, and does not track something that was picked long ago
        self._tracked_seen = self._tracked_missing_since = None
        self._beacon_choice = None  # the last thing picked gets the beacon
        self._point_beacon_afresh()
        if self.spatial_beacon is None or not self.spatial_beacon.enabled:
            return pick(', 비콘이 꺼져 있습니다', ', the beacon is off')
        self._beacon_line_monitor().mark_said(BeaconSubject(('tracked', self._tracked_object.key), name))
        return ''

    def _why_ground_unread(self) -> str:
        height = self._read_valid_state('position.altitude')
        if isinstance(height, (int, float)) and height > HIGHEST_M:
            return pick('너무 높음, 평지 비콘 멈춤', 'Too high, beacon for the flat ground paused')
        return pick('지형을 읽을 수 없음, 평지 비콘 멈춤', "The ground can't be read, beacon for the flat ground paused")

    def _ground_aim(self) -> Any:
        """Where the tracked ground is. Safe on every thread."""
        guide = self._flat_guide
        return guide.aim(time.monotonic()) if guide is not None else None
