"""The typed search on the Navigation tab and the System Map: Ctrl+F, letters, Up and Down, Enter and Escape."""
from __future__ import annotations

import time

from ..environment import journal_directory
from ..i18n import t
from ..nav_search import NavSearch
from ..nav_walk import NavWalk, panel_keys
from ..signal_words import SignalWords
from ..ui import UIProvider

EXTERNAL_PANEL = 2  # GuiFocus
# Our own choice.
TYPING_PAUSE_S = 0.35  # so that a match is not said after every letter
LOOK_AGAIN_S = 0.5
LIST_PATIENCE_S = 3.0
FOCUS_POLL_S = 0.1
RESULT_KEY = 'hud:nav_search_there'  # speech_service.py lets the menu line that follows wait behind this one


class NavSearchMixin:
    """Belongs to the worker. The gate takes the keys, the provider's thread reads the list, and the walk has a thread of its own."""

    _nav_search: NavSearch | None = None
    _nav_walk: NavWalk | None = None
    _nav_on_row = False
    _nav_focus_due = 0.0
    _nav_say_at: float | None = None
    _nav_asked = 0.0
    _nav_opened = 0.0
    _nav_go = _nav_away = _nav_walking = False
    _nav_muted = False  # the menu lines wait while the search is open or the focus runs through the list

    def _nav_quiet(self, message) -> bool:
        """Whether this message is a menu line that the search holds back. Warnings are never held back."""
        return self._nav_muted and getattr(getattr(message, 'lease', None), 'scope', None) == 'current_menu'

    def _on_nav_panel(self) -> bool:
        return self._read_valid_state('navigation.gui_focus') == EXTERNAL_PANEL

    def _on_system_map(self) -> bool:
        return False  # SystemWalkMixin knows

    def _say_nav(self, text: str, key: str = 'hud:nav_search') -> None:
        self.deliver([self.engine.make_message(text, 55, f'{key}:{time.monotonic_ns()}', scope='hud_query')])

    def _sync_nav_search(self) -> None:
        gate = getattr(self, 'dashboard_gate', None)
        if gate is None or not isinstance(self.provider, UIProvider):
            return
        front, open_ = self._is_game_foreground(), self._is_in_game_cockpit() and (self._on_nav_panel() or self._on_system_map())
        now = time.monotonic()
        if not open_:
            self._nav_on_row = False
        elif self._on_system_map():
            self._nav_on_row = not self.provider.in_text_input()
        elif now >= self._nav_focus_due:  # asking wakes the reader, so not in every round
            self._nav_focus_due = now + FOCUS_POLL_S
            focus = self.provider.focus_now()
            if focus is not None:  # it is None for a moment after every key
                self._nav_on_row = str(getattr(focus, 'control_class', None) or '').endswith('LocationRow')
        gate.set_search(ready=bool(front and self._nav_on_row))
        self._follow_nav_walk(gate)
        if self._nav_search is None:
            # The command that opens it was lost, for example because the ship was just destroyed. The state is asked first, because
            # the gate sets it before it sends the command.
            if gate.status()['search'] in ('typing', 'going') and not self._nav_walking and gate.commands.empty():
                gate.set_search(state=None)
            return
        if not open_:
            self._end_nav_search(gate, t('검색 닫힘', 'Search closed'), state='closing')
            return
        if not front:
            self._nav_away = True
            return
        if self._nav_away:
            self._nav_away, self._nav_say_at = False, None
            self._say_nav(t('검색 계속, {text}', 'Search still open, {text}', text=self._nav_search.text).rstrip(', '))
        self._look_at_nav_list(now)
        if not self._nav_search.rows:
            if now - self._nav_opened > LIST_PATIENCE_S:
                self._end_nav_search(gate, t('목록을 읽을 수 없음', 'The list can not be read'))
            return
        if self._nav_go and gate.search_stop.is_set():
            self._end_nav_search(gate, t('검색 취소됨', 'Search cancelled'))
        elif self._nav_go:
            self._start_nav_walk(gate)
        elif self._nav_say_at is not None and now >= self._nav_say_at:
            self._nav_say_at = None
            self._tell_nav_match(self._nav_search.say())

    def _look_at_nav_list(self, now: float) -> None:
        if self._on_system_map():
            if self._map_rows() is not self._nav_search.rows:
                self._nav_search.see(self._map_rows())
            return
        found = self.provider.poll_nav_list(since=self._nav_opened, again=now - self._nav_asked >= LOOK_AGAIN_S)
        if now - self._nav_asked >= LOOK_AGAIN_S:
            self._nav_asked = now
        if found is not None and found.rows and found.rows is not self._nav_search.rows:
            self._nav_search.see(found.rows)

    def _tell_nav_match(self, text: str) -> None:
        self._say_nav(text)
        self.record('system', 'nav_search', {'typed': self._nav_search.text, 'text': text, 'rows': len(self._nav_search.rows),
                                             'matches': len(self._nav_search.matches)})

    def _end_nav_search(self, gate, text: str = '', state: str | None = None) -> None:
        self._nav_search, self._nav_say_at = None, None
        self._nav_go = self._nav_away = self._nav_muted = self._nav_walking = False
        gate.set_search(state=state)
        if text:
            self._say_nav(text, RESULT_KEY)

    def _handle_nav_search_hotkey(self, what: str) -> None:
        gate, now = self.dashboard_gate, time.monotonic()
        if what == 'open':
            if not isinstance(self.provider, UIProvider) or self._nav_walking:
                gate.set_search(state=None)
                return
            words = self._nav_words = getattr(self, '_nav_words', None) or SignalWords()
            words.update(journal_directory())
            self._nav_search, self._nav_opened, self._nav_asked = NavSearch(words), now, 0.0
            self._nav_say_at, self._nav_go, self._nav_away, self._nav_muted = None, False, False, True
            gate.set_search(state='typing')  # the end of the last search may have closed it after the key
            self._say_nav(self._nav_search.say())
            self._look_at_nav_list(now)
            return
        search = self._nav_search
        if search is None:
            gate.set_search(state=None)
        elif what == 'cancel':
            self._end_nav_search(gate, t('검색 취소됨', 'Search cancelled'))
        elif what == 'go':
            self._nav_go = True  # once the list is there
            gate.set_search(state='going')
        elif what in ('up', 'down'):
            self._nav_say_at = None
            self._tell_nav_match(search.step(1 if what == 'down' else -1))
        else:
            search.type(search.text[:-1] if what == 'back' else search.text + what.partition(':')[2])
            self._nav_say_at = now + TYPING_PAUSE_S

    def _start_nav_walk(self, gate) -> None:
        search, self._nav_go, self._nav_say_at = self._nav_search, False, None
        row = search.chosen
        if row is None:
            gate.set_search(state='typing')
            self._tell_nav_match(search.say())
            return
        if self._on_system_map():
            self._end_nav_search(gate)
            self._go_to_found(row.id)
            return
        self._nav_walk = NavWalk(
            read=lambda: self.provider.request_nav_list(timeout=1.0), press=self._send_align_key, open_panel=self._on_nav_panel,
            stop=gate.search_stop, name_of=lambda raw: self._nav_words.name(raw), note=lambda d: self.record('system', 'nav_walk', d))
        self.record('system', 'nav_walk', {'step': 'start', 'typed': search.text, 'id': row.id, 'name': row.name})
        self._nav_search, self._nav_walking = None, True
        self._nav_walk.start(row, panel_keys(self.bindings))

    def _follow_nav_walk(self, gate) -> None:
        walk = self._nav_walk
        for what, text in walk.take() if walk is not None else ():
            if what == 'there':
                self._say_nav(text, RESULT_KEY)
                self._nav_muted = False
                walk.may_open.set()
            else:
                self._end_nav_search(gate, text)
