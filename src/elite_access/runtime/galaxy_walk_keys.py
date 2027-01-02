"""The keys that walk from star to star on the Galaxy Map."""
from __future__ import annotations

import math
import time

from ..galaxy_flight import GalaxyFlight, map_keys
from ..galaxy_walk import DIRECTIONS, GalaxyWalk, under_centre, unreadable
from ..i18n import t
from ..ui import UIProvider

GALAXY_MAP = 6  # GuiFocus
MAP_POLL_S = 0.15  # our own choice
KEY_PATIENCE_S = 5.0  # our own choice: how long a key waits for the stars. The first reading takes longest.
MOST_WAITING = 5  # our own choice: keys pressed faster than the stars are read
WALK_TOPICS = {**{f'walk_{way}': way for way in DIRECTIONS}, 'walk_where': None, 'walk_ship': None, 'walk_go': None}


class GalaxyWalkMixin:
    """Belongs to the worker."""

    def _sync_walk_keys(self) -> None:
        """Claim the keys only while the Galaxy Map is open and nobody types there."""
        gate = getattr(self, 'dashboard_gate', None)
        if gate is None:
            return
        typing = getattr(self.provider, 'in_text_input', None)
        self._sync_system_map()
        gate.configure(walk_keys_active=bool(
            self._is_game_foreground() and self._is_in_game_cockpit() and (self._on_galaxy_map() or self._system_map_in_front())
            and not (callable(typing) and typing())))
        flight = getattr(self, '_galaxy_flight', None)
        said = flight.take_result() if flight is not None else None
        if said:
            self._map_watch = None
            self._say_walk(said)
        if flight is not None and flight.running:
            self._map_watch = None  # the stars on the way are not said
            return
        self._answer_walk_keys()
        self._watch_map()

    def _watch_map(self) -> None:
        """Say the star under the centre of the map when the game clicks, and the system it picks from its search results.

        Nothing else names the star that Space would open. In the search, the game may move on to "Next search result" after Space on a
        result, and nothing else tells that the press worked.
        """
        now = time.monotonic()
        if now < getattr(self, '_map_watch_due', 0.0) or not isinstance(self.provider, UIProvider) or getattr(self, '_walk_waiting', None):
            return
        self._map_watch_due = now + MAP_POLL_S
        on_map = self._is_game_foreground() and self._on_galaxy_map()
        focus = self.provider.focus_now() if on_map else None
        if on_map and focus is None and getattr(self, '_map_in_search', True):
            return  # a key was just pressed
        # On the map itself a held key, which moves the map, must not stop this. The focus is not known then, and it stays where it was.
        in_search = self._map_in_search = focus is not None and focus.section_name == 'gmNameSearchComponent' if on_map else True
        # In the search box it watches from the moment there are results, which the description says.
        if not on_map or in_search and focus.control_name == 'searchField' and not focus.description:
            self._map_watch = None
            return
        snapshot = self.provider.poll_galaxy_map()
        if snapshot is None:
            return
        camera, stars = snapshot.camera, {s.system_address: s for s in snapshot.systems}
        new = camera.hovered_system_address, camera.selected_system_address
        old, polls = getattr(self, '_map_watch', None) or (None, 0)
        # The first answers can be from before. On the map itself nothing is picked most of the time, and that is no reason to wait.
        if old is None or in_search and old[1] is None or polls < 2:
            self._map_watch = (new, polls + 1)
            return
        star = stars.get(new[1 if in_search else 0])
        changed = new[1] != old[1] if in_search else new[0] != old[0]
        if changed and star is None and new[1 if in_search else 0]:
            return  # its name can not be read yet
        self._map_watch = (new, polls)
        if not changed or star is None:
            return
        if in_search:
            self._say_walk(t('{name} 선택됨', '{name} selected', name=star.star_system))
        else:
            walk = self._walk()
            text = under_centre(star, walk)
            walk.follow(snapshot, star)
            self._say_walk(text)
            self.record('system', 'galaxy_hover', {'text': text, 'at': list(star.star_pos), 'centre': list(camera.pivot_pos), 'yaw': round(camera.yaw_deg, 1)})

    def _say_walk(self, text: str) -> None:
        self.deliver([self.engine.make_message(text, 55, f'hud:galaxy_walk:{time.monotonic_ns()}', scope='hud_query')])

    def _walk(self) -> GalaxyWalk:
        if getattr(self, '_galaxy_walk', None) is None:
            self._galaxy_walk = GalaxyWalk()
        return self._galaxy_walk

    def _on_galaxy_map(self) -> bool:
        return self._read_valid_state('navigation.gui_focus') == GALAXY_MAP and not self._system_map_in_front()

    def _system_map_in_front(self) -> bool:
        return False  # SystemWalkMixin knows

    def _sync_system_map(self) -> None:
        pass

    def _may_move_map(self) -> bool:
        """The keys that move the map would write into a text box and could act in a pop-up. In the map's menus they do nothing else."""
        focus = self.provider.focus_now()
        return (self._on_galaxy_map() and not self.provider.in_text_input()
                and not getattr(focus, 'popup_label', None))

    def _in_map_menu(self) -> bool:
        focus = self.provider.focus_now()
        return focus is not None and focus.control_name != 'map_selection'

    def _map_camera(self):
        snapshot = self.provider.request_galaxy_map_snapshot(timeout=1.0)
        return snapshot.camera if snapshot is not None else None

    def _go_to_star(self, star, camera) -> str:
        if getattr(self, '_galaxy_flight', None) is None:
            self._galaxy_flight = GalaxyFlight(
                camera=self._map_camera, may_press=self._may_move_map, menu=self._in_map_menu, on_map=self._on_galaxy_map,
                press=self._send_align_key, human=self._human_input_probe,
                note=lambda d: self.record('system', 'galaxy_flight', d))
        self._galaxy_flight.start(star, map_keys(self.bindings))
        return t('{name}(으)로 이동 중, {far:.0f}광년', 'Going to {name}, {far:.0f} light years', name=star.star_system,
                 far=math.dist(camera.pivot_pos, star.star_pos))

    def _handle_walk_hotkey(self, topic: str) -> None:
        """Put the key in line. The stars are read elsewhere meanwhile, so that no warning has to wait for them."""
        if self._system_map_in_front():
            self._handle_system_walk(topic)
            return
        if not isinstance(self.provider, UIProvider):
            self._say_walk(unreadable())
            return
        waiting = self._walk_waiting = getattr(self, '_walk_waiting', None) or []
        if len(waiting) < MOST_WAITING:
            waiting.append((topic, time.monotonic()))
        self._answer_walk_keys()

    def _answer_walk_keys(self) -> None:
        """Answer the key that waits longest, once the stars around the place of the walk are known."""
        waiting = getattr(self, '_walk_waiting', None)
        flight = getattr(self, '_galaxy_flight', None)
        if not waiting or flight is not None and flight.running:  # the key ends the flight, which says so first
            return
        if not self._on_galaxy_map():
            waiting.clear()
            return
        (topic, pressed), walk, now = waiting[0], self._walk(), time.monotonic()
        snapshot = self.provider.poll_galaxy_map(**walk.wanted())
        # The last reading can be from before the key, or around the star that the walk has left.
        ready = snapshot is not None and snapshot.captured_mono >= pressed and walk.see(snapshot)
        if not ready and now - pressed < KEY_PATIENCE_S:
            return
        way = WALK_TOPICS[topic]
        text = (unreadable() if not ready else walk.move(way) if way else walk.where() if topic == 'walk_where'
                else self._go_to_star(walk.at, snapshot.camera) if topic == 'walk_go' else walk.to_ship())
        if ready:
            waiting.pop(0)
        else:
            waiting.clear()
        self._say_walk(text)
        self.record('system', 'galaxy_walk', {'topic': topic, 'text': text, 'stars': len(walk.stars), 'loaded': walk.all_loaded,
                                              'took_s': round(now - pressed, 3)})
