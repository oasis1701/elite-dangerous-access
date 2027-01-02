"""The System Map in the worker: its walk, its search, moving the pointer, and what is said there."""
from __future__ import annotations

import time
from typing import Any

from ..galaxy_flight import map_keys
from ..i18n import t
from ..system_flight import Goal, SystemFlight
from ..system_walk import SystemWalk, describe, rows
from ..ui import UIProvider

SYSTEM_MAPS = (7, 8)  # the Map View and the Orrery
MAPS = (6, *SYSTEM_MAPS)  # GuiFocus. It stays on the Galaxy Map for some seconds after the System Map opened, so the map itself is asked.
# All numbers are our own choice.
POLL_OPEN_S, POLL_CLOSED_S = 0.1, 0.2
OLD_S = 1.0  # a reading older than this says nothing about now
GRACE_S = 0.8  # how long the last reading counts when one is missed. A missing reading means "not known" and not "closed"
UNREADABLE_S = 3.0  # how long there may be no reading at all before the map counts as unreadable
EMPTY_S = 0.4  # how long the pointer is over nothing before that is said
QUIET_AFTER_S = 1.0  # after a trip, so that its end is not said twice. The player's next key ends it
ROUTE_WAIT_S = 1.5  # how long the game's line about a route waits for the name of the place
NAME_WAIT_S = 1.3  # how long a new end of the route waits for its name, which comes with the places once a second
CARD_WAIT_S = 2.0  # how long a card that opened waits for its texts
CARD_SETTLED_S = 0.4  # how long they have to stay the same, because they come one after the other
SIDE_PANELS = ('leftHandPanel', 'rightHandPanel')
ROUTE_KEY = 'ship:nav_route_plotted'
WAYS = {'walk_right': 'out', 'walk_left': 'in', 'walk_rim': 'down', 'walk_centre': 'up', 'walk_down': 'next_star', 'walk_up': 'previous_star'}


class SystemWalkMixin:
    """Belongs to the worker. It comes before the mixins of the Galaxy Map and of the search, which ask it what is open."""

    _system_map: Any = None  # the last good reading of the open map
    _system_busy = ''  # 'loading' or 'unreadable' while the map is open without a reading
    _system_unread_since: float | None = None
    _system_walk: SystemWalk | None = None
    _system_flight: SystemFlight | None = None
    _system_poll_due = 0.0
    _system_rows: tuple[Any, tuple] = (None, ())
    _system_empty_since: float | None = None
    _system_empty_said = True
    _system_quiet: tuple[float, int] = (0.0, 0)  # until when, and the player's last key before it began
    _system_held: tuple[Any, float] | None = None  # a menu line that waits for a newer reading of the pointer, and since when
    _system_route: tuple[Any, float] | None = None  # the game's line about a route, and since when it waits
    _system_card: tuple[int, float] | None = None  # the place whose card opened and is not said yet, and since when
    _system_card_lines: tuple[tuple[str, ...], float] = ((), 0.0)  # the lines of the open card, and since when they are the same
    _system_card_before: tuple[str, ...] = ()  # those of the card before it
    _system_end: tuple[int, int] = (0, 0)  # the end of the route that was said last
    _system_end_since: float | None = None  # since when a new one waits for its name
    _system_named_at = -1e9  # when the mod last named the place where the route ends
    _system_unknown: tuple[str, ...] = ()  # the types of unknown places that are in the log
    _system_follow = False  # after a trip the walk goes to what the pointer is on

    def _on_system_map(self) -> bool:
        return self._system_map is not None

    def _system_map_in_front(self) -> bool:
        """Also while it loads or can't be read. The keys of the Galaxy Map rest then."""
        return self._system_map is not None or bool(self._system_busy)

    def _system_look(self) -> Any:
        """The newest reading, which has no places while the map loads. None when the map is closed or was not read."""
        if self._read_valid_state('navigation.gui_focus') not in MAPS:
            return None
        seen = self.provider.poll_system_map()
        return seen if seen is not None and time.monotonic() - seen.captured_mono <= OLD_S else None

    def _system_answer(self) -> Any:
        """The newest reading with places, for the trips. These stop at once when one is missing."""
        seen = self._system_look()
        return seen if seen is not None and not seen.loading else None

    def _sync_system_map(self) -> None:
        if not isinstance(self.provider, UIProvider):
            return
        now = time.monotonic()
        self._end_of_trip(now)
        if now >= self._system_poll_due:
            before, seen = self._system_map, self._system_look()
            self._take_reading(before, seen, now)
            self._system_poll_due = now + (POLL_OPEN_S if self._system_map_in_front() else POLL_CLOSED_S)
            if self._system_map is not None and self._system_map is not before:
                self._see_system_map(before, self._system_map, now)
        if self._system_route is not None and (not self._on_system_map() or now - self._system_route[1] >= ROUTE_WAIT_S):
            self._release_route_line()

    def _take_reading(self, before: Any, seen: Any, now: float) -> None:
        gui = self._read_valid_state('navigation.gui_focus')
        if seen is not None and not seen.loading:
            self._system_map, self._system_busy, self._system_unread_since = seen, '', None
        elif seen is None and gui in MAPS and before is not None and now - before.captured_mono <= GRACE_S:
            pass
        else:
            self._system_map = self._system_held = None
            self._system_unread_since = (self._system_unread_since or now) if seen is None and gui in SYSTEM_MAPS else None
            if seen is not None:
                self._system_busy = 'loading'  # the map itself says so, however long it takes
            elif self._system_unread_since is not None:
                self._system_busy = 'loading' if now - self._system_unread_since < UNREADABLE_S else 'unreadable'
            else:
                self._system_busy = ''

    def _end_of_trip(self, now: float) -> None:
        flight = self._system_flight
        said = flight.take_result() if flight is not None else None
        if not said:
            return
        self._say_walk(said)
        self._system_follow = True
        if flight.arrived:  # the menu's own line about the place would say the same again
            self._system_held, self._system_quiet = None, (now + QUIET_AFTER_S, self._human_input_probe()[1])
        elif self._system_held is not None:
            self._system_held = self._system_held[0], now

    def _see_system_map(self, before: Any, new: Any, now: float) -> None:
        walk = self._system_walk = self._system_walk or SystemWalk()
        walk.see(new)
        for kind in walk.unknown():
            if kind not in self._system_unknown:
                self._system_unknown += (kind,)
                self.record('system', 'ui_read_limit', {'reader': 'unknown_place', 'part': kind, 'limit': 0})
        if before is None or before.system != new.system:
            self._system_empty_since, self._system_empty_said = None, True
            self._system_end, self._system_end_since = (new.destination, new.destination_record), None
            self._say_walk(walk.opened())
            self.record('system', 'system_map', {'text': walk.opened(), 'cut': new.cut})
            return
        self._judge_end_of_route(new, now)
        self._judge_card(before, new, now)
        flight = self._system_flight
        if flight is not None and flight.running:
            self._system_empty_said = True
            return
        self._follow_pointer(before, new, now)
        self._judge_held_line(new, now)

    def _judge_held_line(self, new: Any, now: float) -> None:
        """Say the line that waited, now that a reading from after it tells whether the pointer is on something."""
        if self._system_held is None or new.captured_mono <= self._system_held[1]:  # the clock of Windows moves in steps of 16 ms
            return
        focus = self.provider.focus_now()
        if focus is None and now - self._system_held[1] < 1.0:  # it is not known for a moment after every key
            return
        message, self._system_held = self._system_held[0], None
        if new.under or focus is not None and focus.control_name != 'map_selection':
            self.deliver([message])

    def _judge_card(self, before: Any, new: Any, now: float) -> None:
        """Say that a card opened. The pointer keeps the focus then, so the menu reader has nothing new to say."""
        if new.opened != before.opened:
            self._system_card, self._system_card_before = (new.opened, now) if new.opened else None, self._system_card_lines[0]
        focus = self.provider.focus_now()
        lines = tuple(getattr(focus, 'reader_lines', None) or ()) if focus is not None else self._system_card_lines[0]
        if lines != self._system_card_lines[0]:
            self._system_card_lines = lines, now
        if self._system_card is None:
            return
        place = self._system_walk.place(self._system_card[0])
        if focus is not None and focus.control_name != 'map_selection':  # the buttons beside it say more
            self._system_card = None
            return
        ours = lines[0] == place.name if lines and place is not None and place.name else lines != self._system_card_before
        ready = bool(lines) and ours and now - self._system_card_lines[1] >= CARD_SETTLED_S
        if not ready and now - self._system_card[1] < CARD_WAIT_S:
            return
        self._system_card = None
        said = lines if lines and ours else (place.name,) if place is not None and place.name else ()
        self._say_walk(', '.join([t('카드 열림', 'Card open'), *said]))

    def _judge_end_of_route(self, new: Any, now: float) -> None:
        end = new.destination, new.destination_record
        if end == self._system_end:
            self._system_end_since = None
            return
        if self._system_end_since is None:
            self._system_end_since = now
        if new.destination_record and not new.destination_name and now - self._system_end_since < NAME_WAIT_S:
            return
        self._system_end, self._system_end_since = end, None
        if new.destination:
            self._say_destination(new, now)

    def _say_destination(self, new: Any, now: float) -> None:
        name, here = new.destination_name or self._system_walk.name_of(new.destination, bool(new.destination_record)), new.ship_system == new.system
        if name is None and self._system_route is not None:  # the game's line says more
            self._release_route_line()
            return
        if here:
            text = t('{name} 목표로 설정됨', 'Target set, {name}', name=name) if name else t('목표 설정됨', 'Target set')
        else:
            text = t('{name}까지 경로 설정 완료', 'Route plotted to {name}', name=name) if name else t('경로 설정 완료', 'Route plotted')
        if name:
            self._system_route, self._system_named_at = None, now
        self._say_walk(text)
        self.record('system', 'system_map', {'text': text, 'destination': f'{new.destination:#x}'})

    def _release_route_line(self) -> None:
        message, self._system_route = self._system_route[0], None
        self._system_route_free = True
        try:
            self.deliver([message])
        finally:
            self._system_route_free = False

    _system_route_free = False

    def _follow_pointer(self, before: Any, new: Any, now: float) -> None:
        """The walk goes on from what the pointer is on. The menu reader names that, but over nothing it would read the open card again."""
        if new.under:
            if new.under != before.under or self._system_follow:
                self._system_walk.go_to(new.under)
            self._system_empty_since, self._system_empty_said, self._system_follow = None, False, False
        elif (focus := self.provider.focus_now()) is not None and focus.control_name != 'map_selection':
            self._system_empty_since, self._system_empty_said = None, False  # back from here to the map, the player hears where that is
        elif self._system_empty_since is None:
            self._system_empty_since = now
        elif not self._system_empty_said and now - self._system_empty_since >= EMPTY_S and self._pointer_has_focus():
            self._system_empty_said = True
            self._say_walk(t('지도 커서, 아무것도 없음', 'Map cursor, nothing here'))

    def _side_panel_has_focus(self) -> bool:
        focus = self.provider.focus_now()
        return focus is not None and focus.control_name != 'map_selection' and focus.section_name in SIDE_PANELS and not focus.popup_label

    def _pointer_has_focus(self) -> bool:
        focus = self.provider.focus_now()
        return focus is not None and focus.control_name == 'map_selection'

    def _nav_quiet(self, message: Any) -> bool:
        if super()._nav_quiet(message):
            return True
        if not self._on_system_map() or getattr(getattr(message, 'lease', None), 'scope', None) != 'current_menu':
            return False
        focus = self.provider.focus_now()
        if focus is not None and focus.control_name != 'map_selection':  # a menu, a card or a small window
            return False
        flight, now = self._system_flight, time.monotonic()
        moving = flight is not None and flight.running
        if not moving and now < self._system_quiet[0] and self._human_input_probe()[1] <= self._system_quiet[1]:
            return True
        if not moving and self._system_map.under:
            return False
        self._system_held = message, now  # the reading of the pointer is a little older than the line
        return True

    def _said_by_the_map(self, message: Any) -> bool:
        """Whether this line says less than what the open map says itself. The game's line about a route waits for that."""
        key = str(getattr(message, 'key', ''))
        if not self._on_system_map() or self._system_route_free:
            return False
        if key.startswith('status:gui_focus'):
            return self._read_valid_state('navigation.gui_focus') in SYSTEM_MAPS
        if not key.startswith(ROUTE_KEY):
            return False
        now = time.monotonic()
        if now - self._system_named_at > 2 * ROUTE_WAIT_S:
            self._system_route = message, now
        return True

    def _handle_system_walk(self, topic: str) -> None:
        walk, flight = self._system_walk, self._system_flight
        if self._system_map is None:
            self._say_walk(t('성계 지도 로딩 중', 'The System Map is still loading') if self._system_busy == 'loading'
                           else t('성계 지도를 읽을 수 없음', 'The System Map can not be read'))
            return
        if flight is not None and flight.running:  # the key ends the flight, which says so
            return
        if topic == 'walk_go':
            self._go_on_system_map()
            return
        text = walk.move(WAYS[topic]) if topic in WAYS else walk.where() if topic == 'walk_where' else walk.first()
        self._say_walk(text)
        self.record('system', 'system_walk', {'topic': topic, 'text': text})

    def _go_on_system_map(self, key: int = 0) -> None:
        """Move the pointer to where the walk is. ``key`` is the carrier that was wanted when that is a group."""
        if self._system_map.view != 'map':
            self._say_walk(t('포인터는 지도 보기에서만 이동 가능. 왼쪽 화살표로 보기 목록 열기', 'The pointer can only go to a place in the Map View. Left Arrow leads to the views'))
            return
        stop = self._system_walk.stop
        place, name = stop.place, stop.place.name or describe(stop)
        wanted = next((c.name for c in place.inside if c.key == key), None)
        if wanted:
            name = t('{site}이(가) 있는 {planet}', '{planet}, where {site} is', planet=name, site=wanted)
        if place.kind == 'centre':  # nothing is drawn there
            self._say_walk(t('포인터가 {name}(으)로 갈 수 없음', 'The pointer can not go to {name}', name=name))
            return
        goal = Goal(place.key, name, place.x, place.y)
        if stop.on_ground and place.face is not None:
            goal = Goal(place.key, name, face=place.face, planet=stop.around)
        elif stop.on_ground:
            planet = stop.around.name or describe(stop)
            there = t('{site}이(가) 있는 {planet}', '{planet}, where {site} is', planet=planet, site=place.name) if place.name else planet
            goal = Goal(stop.around.key, there, stop.around.x, stop.around.y)
        if self._system_flight is None:
            self._system_flight = SystemFlight(
                look=self._system_answer, may_press=self._may_move_pointer, menu=lambda: not self._pointer_soon(), in_panel=self._side_panel_has_focus, press=self._send_align_key,
                on_map=lambda: self._system_answer() is not None, human=self._human_input_probe, note=lambda d: self.record('system', 'system_flight', d))
        self._say_walk(t('{name}(으)로 이동 중', 'Going to {name}', name=goal.name))
        self._system_flight.start(goal, map_keys(self.bindings))

    def _pointer_soon(self) -> bool:
        """Whether the pointer has the focus. It is not known for a moment after every key."""
        end = time.monotonic() + 0.6
        while self.provider.focus_now() is None and time.monotonic() < end:
            time.sleep(0.02)
        return self._pointer_has_focus()

    def _may_move_pointer(self) -> bool:
        focus = self.provider.focus_now()
        return self._system_answer() is not None and not self.provider.in_text_input() and not getattr(focus, 'popup_label', None)

    def _map_rows(self) -> tuple:
        """The places for the search. They are the same object as long as the map has not changed."""
        if self._system_rows[0] is not self._system_map.top:
            self._system_rows = self._system_map.top, rows(self._system_map)
        return self._system_rows[1]

    def _go_to_found(self, key: int) -> None:
        self._system_walk.go_to(key)
        self._go_on_system_map(key)
