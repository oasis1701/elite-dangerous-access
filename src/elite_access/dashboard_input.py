"""Pure modal key-interception gate for the '/' dashboard.

Called synchronously from WindowsInputObserver._callback only when the owned
Elite Dangerous window is foreground and the key is not injected. Never performs
I/O, NVDA calls, or blocking waits.
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Callable, Iterable

from .dashboard import (
    QUICK_KEY_MAP, VK_DOWN, VK_ESCAPE, VK_LEFT, VK_OEM_2, VK_RETURN,
    VK_RIGHT, VK_SPACE, VK_UP,
)

_VK_SHIFT = frozenset({0x10, 0xA0, 0xA1})
_VK_CTRL = frozenset({0x11, 0xA2, 0xA3})
_VK_LEFT_ALT = 0xA4
_VK_RIGHT_ALT = 0xA5
_VK_ALT = frozenset({0x12, _VK_LEFT_ALT, _VK_RIGHT_ALT})
_VK_MODIFIERS = _VK_SHIFT | _VK_CTRL | _VK_ALT
VK_TAB = 0x09
VK_DIVIDE = 0x6F  # Numpad '/' key

# One-stroke flight telemetry hotkeys outside the '/' modal dashboard (Left Alt + letter).
# Strictly Left Alt only so Right Alt (Korean Hangul/English toggle) is never affected.
FLIGHT_HOTKEY_MAP: dict[str, str] = {
    's': 'speed',
    'd': 'distance',
    'h': 'vitals',
    'v': 'summary',
    'c': 'compass_beacon',
    'g': 'compass_angle',
    'r': 'route_status',
    'm': 'ship_messages',
    'o': 'objectives',
    'p': 'planetary_status',
    'a': 'attitude_beacon',
    'l': 'docking_status',
    't': 'combat_status',
    'b': 'radar_status',
    'f': 'star_status',
    'e': 'hostile_status',
    'q': 'beacon_switch',
    'n': 'flat_ground',
}

# Left Alt + arrows step through the open Details text or the Fire Groups summary. They are claimed only while there is
# text to read, so everywhere else the game still receives them.
LINE_READER_VK_MAP: dict[int, str] = {
    VK_UP: 'line_previous',
    VK_DOWN: 'line_next',
}


VK_PRIOR, VK_NEXT, VK_END, VK_HOME = 0x21, 0x22, 0x23, 0x24
# The object list, by key and whether Ctrl or Shift is held. Claimed only in the cockpit, so panels and maps still get them.
OBJECT_KEY_MAP: dict[tuple[int, str], str] = {
    (VK_NEXT, ''): 'object_next', (VK_PRIOR, ''): 'object_previous',
    (VK_NEXT, 'ctrl'): 'object_category_next', (VK_PRIOR, 'ctrl'): 'object_category_previous',
    (VK_PRIOR, 'shift'): 'object_range_up', (VK_NEXT, 'shift'): 'object_range_down',
    (VK_HOME, ''): 'object_track', (VK_END, ''): 'object_where',
}

# Walking from star to star, with Ctrl. Claimed only while the Galaxy Map is open and nobody types there.
WALK_KEY_MAP: dict[tuple[int, str], str] = {
    (VK_UP, 'ctrl'): 'walk_centre', (VK_DOWN, 'ctrl'): 'walk_rim',
    (VK_LEFT, 'ctrl'): 'walk_left', (VK_RIGHT, 'ctrl'): 'walk_right',
    (VK_PRIOR, 'ctrl'): 'walk_up', (VK_NEXT, 'ctrl'): 'walk_down',
    (VK_HOME, 'ctrl'): 'walk_ship', (VK_END, 'ctrl'): 'walk_where',
    (VK_RETURN, 'ctrl'): 'walk_go',
}


# The search on the Navigation tab. While it is open the letters are for the search, although the panel would use them as W, A, S and D.
VK_BACK, VK_F = 0x08, ord('F')
SEARCH_KEY_MAP: dict[int, str] = {VK_BACK: 'back', VK_UP: 'up', VK_DOWN: 'down', VK_RETURN: 'go', VK_ESCAPE: 'cancel'}
SEARCH_CHARS: dict[int, str] = {
    VK_SPACE: ' ', 0xBD: '-', 0x6D: '-', **{vk: chr(vk).lower() for vk in (*range(0x30, 0x3A), *range(0x41, 0x5B))},
    **{0x60 + n: str(n) for n in range(10)},
}
# Keys that belong to Windows or the screen reader: Pause, Caps Lock, Print Screen, Insert, the Windows keys, F1 to F24, the locks, media keys.
SEARCH_PASSES = frozenset({0x13, 0x14, 0x2C, 0x2D, 0x5B, 0x5C, 0x5D, *range(0x70, 0x92), *range(0xA6, 0xB8)})
SEARCH_GOING_S = 25.0  # our own choice: longer than any walk, so that a fault never keeps the keyboard
SEARCH_CLOSING_S = 1.0  # our own choice: when the panel closes by itself, the player goes on typing until "Search closed" is heard


class DashboardKeyGate:
    """Thread-safe modal key filter for the '/' dashboard, flight hotkeys, and boost safety guard."""

    def __init__(self, *, wake_event: threading.Event | None = None,
                 toggle_vk: int = VK_OEM_2, require_alt: bool = False,
                 _clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._clock = _clock
        self._open = False
        self._in_game_blocked = False
        self._text_input_blocked = False
        self._line_reader_active = False
        self._object_keys_active = False
        self._walk_keys_active = False
        self._search_ready = False
        self._search: str | None = None  # 'typing', 'going' or 'closing'
        self._passed_down: set[int] = set()  # held keys that the game got, so it has to get their repeats and their release too
        self._search_until = 0.0
        self.search_stop = threading.Event()  # set by any key while the mod goes to a row
        self._toggle_vk = toggle_vk
        self._require_alt = require_alt
        self._held_modifiers: set[int] = set()
        self._suppressed_vks: set[int] = set()
        self._toggle_attempts = 0
        self._last_reject_reason: str | None = None
        self._boost_guard_enabled: bool = True
        self._boost_guard_active: bool = False
        self._boost_guard_reason: str | None = None
        self._boost_guard_vk: int = VK_TAB
        self._boost_override_window_s: float = 1.5
        self._boost_override_until: float = 0.0
        self._boost_guard_blocks: int = 0
        self._flight_repeat_active: bool = False
        self._flight_axis_vks: frozenset[int] = frozenset()
        self._held_flight_repeat_vks: set[int] = set()
        self._flight_repeat_suppressed_count: int = 0
        self.commands: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.wake_event = wake_event or threading.Event()

    def status(self) -> dict:
        with self._lock:
            return {
                'open': self._open,
                'toggle_vk': self._toggle_vk,
                'require_alt': self._require_alt,
                'in_game_blocked': self._in_game_blocked,
                'text_input_blocked': self._text_input_blocked,
                'line_reader_active': self._line_reader_active,
                'object_keys_active': self._object_keys_active,
                'walk_keys_active': self._walk_keys_active,
                'search': self._search,
                'toggle_attempts': self._toggle_attempts,
                'last_reject_reason': self._last_reject_reason,
                'boost_guard_enabled': self._boost_guard_enabled,
                'boost_guard_active': self._boost_guard_active,
                'boost_guard_reason': self._boost_guard_reason,
                'boost_guard_vk': self._boost_guard_vk,
                'boost_guard_blocks': self._boost_guard_blocks,
                'flight_repeat_active': self._flight_repeat_active,
                'flight_axis_vks_count': len(self._flight_axis_vks),
                'flight_repeat_suppressed_count': self._flight_repeat_suppressed_count,
            }

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._open

    def configure(self, *, toggle_vk: int | None = None, require_alt: bool | None = None,
                  text_input_blocked: bool | None = None,
                  in_game_blocked: bool | None = None,
                  line_reader_active: bool | None = None,
                  object_keys_active: bool | None = None,
                  walk_keys_active: bool | None = None) -> None:
        with self._lock:
            if object_keys_active is not None:
                self._object_keys_active = bool(object_keys_active)
            if walk_keys_active is not None:
                self._walk_keys_active = bool(walk_keys_active)
            if line_reader_active is not None:
                self._line_reader_active = bool(line_reader_active)
            if toggle_vk is not None:
                self._toggle_vk = toggle_vk
            if require_alt is not None:
                self._require_alt = bool(require_alt)
            if in_game_blocked is not None:
                self._in_game_blocked = bool(in_game_blocked)
                if self._in_game_blocked:
                    self._held_flight_repeat_vks.clear()
                    self._boost_override_until = 0.0
            if text_input_blocked is not None:
                self._text_input_blocked = bool(text_input_blocked)

    def set_search(self, *, ready: bool | None = None, state: str | None = '') -> None:
        """``ready`` lets Ctrl+F open the search. ``state`` is 'typing', 'going', 'closing' or None. Losing the front does not close it."""
        with self._lock:
            if ready is not None:
                self._search_ready = bool(ready)
            if state != '':
                self._search = state
                self._search_until = self._clock() + (SEARCH_CLOSING_S if state == 'closing' else SEARCH_GOING_S)

    def _search_key(self, vk: int, alt_down: bool, ctrl_down: bool, shift_down: bool) -> bool | None:
        """Whether the search takes this key. None when the key is none of its business."""
        if ctrl_down and vk == VK_F and not alt_down and not shift_down and self._search != 'going' and (self._search or self._search_ready):
            if vk not in self._suppressed_vks:
                self._suppressed_vks.add(vk)
                self._search = 'typing'
                self._enqueue('hud:nav:open')
            return True
        if self._search is None or alt_down or ctrl_down or vk in SEARCH_PASSES or vk in self._passed_down:
            return None
        if self._search != 'typing' and self._clock() > self._search_until:
            self._search = None
            return None
        if vk in self._suppressed_vks:  # a held key counts once
            return True
        self._suppressed_vks.add(vk)
        if self._search == 'going':
            self.search_stop.set()
        if self._search != 'typing':
            return True
        what = SEARCH_KEY_MAP.get(vk)
        if what == 'go':  # what is typed from here on would come too late
            self._search, self._search_until = 'going', self._clock() + SEARCH_GOING_S
            self.search_stop.clear()
        elif what == 'cancel':
            self._search = None
        if what is not None:
            self._enqueue(f'hud:nav:{what}')
        elif vk in SEARCH_CHARS:
            self._enqueue(f'hud:nav:char:{SEARCH_CHARS[vk]}')
        return True

    def configure_boost_guard(
        self,
        *,
        enabled: bool | None = None,
        active: bool | None = None,
        reason: str | None = None,
        boost_vk: int | None = None,
        override_window_s: float | None = None,
    ) -> None:
        """Configure the Tab boost misfire safety guard (double-tap within window overrides)."""
        with self._lock:
            if enabled is not None:
                self._boost_guard_enabled = bool(enabled)
                if not self._boost_guard_enabled:
                    self._boost_override_until = 0.0
            if active is not None:
                new_active = bool(active)
                if not new_active:
                    self._boost_override_until = 0.0
                    if reason is None:
                        self._boost_guard_reason = None
                self._boost_guard_active = new_active
            if reason is not None:
                self._boost_guard_reason = str(reason) if reason else None
            if boost_vk is not None:
                self._boost_guard_vk = int(boost_vk)
            if override_window_s is not None:
                self._boost_override_window_s = max(0.0, float(override_window_s))

    def configure_flight_repeat_filter(
        self,
        *,
        active: bool | None = None,
        axis_vks: Iterable[int] | None = None,
    ) -> None:
        """Suppress OS key auto-repeat for verified flight-axis keys during pure cockpit flight.

        Passes initial KEY_DOWN and final KEY_UP through untouched so ship steering stays
        responsive while preventing Windows 30 Hz repeat KEY_DOWN events from cancelling NVDA
        speech (such as continuous turn countdowns). Automatically clears on UI/dashboard open,
        docking, text input, or foreground loss.
        """
        with self._lock:
            if axis_vks is not None:
                cleaned = frozenset(
                    int(vk)
                    for vk in axis_vks
                    if type(vk) is int and 1 <= vk <= 255 and vk not in _VK_MODIFIERS
                )
                if cleaned != self._flight_axis_vks:
                    self._flight_axis_vks = cleaned
                    self._held_flight_repeat_vks.clear()
            if active is not None:
                new_active = bool(active)
                if not new_active:
                    self._held_flight_repeat_vks.clear()
                self._flight_repeat_active = new_active

    def force_close(self) -> None:
        """Close dashboard immediately on foreground loss, stop, or error."""
        with self._lock:
            was_open = self._open
            self._open = False
            self._held_modifiers.clear()
            self._suppressed_vks.clear()
            self._held_flight_repeat_vks.clear()
            self._passed_down.clear()
            self._flight_repeat_active = False
            self._line_reader_active = False
            self._object_keys_active = self._walk_keys_active = False
            self._boost_override_until = 0.0
        if was_open:
            self.commands.put('force_close')
            self.wake_event.set()

    def close_from_worker(self) -> None:
        """Sync closed state back to the hook gate after worker-initiated auto-close.

        Preserve ``_suppressed_vks`` so keys still physically held across an
        auto-closing activation (for example Space/Enter) keep having their OS
        auto-repeat KEY_DOWN and final KEY_UP swallowed until release.
        """
        with self._lock:
            self._open = False

    def _enqueue(self, command: str) -> None:
        self.commands.put(command)
        self.wake_event.set()

    def press_mod_key(self, letter: str) -> bool:
        """Do what Left Alt and this letter do, for a button of a stick. Whether the game is in front is for the caller to check."""
        with self._lock:
            topic = FLIGHT_HOTKEY_MAP.get(letter)
            if topic is None or self._open or self._in_game_blocked or self._text_input_blocked:
                return False
            self._enqueue(f'hud:{topic}')
            return True

    def _is_toggle_vk(self, vk: int) -> bool:
        if vk == self._toggle_vk:
            return True
        return self._toggle_vk == VK_OEM_2 and vk == VK_DIVIDE

    def handle_key(self, vk: int, is_down: bool, *,
                   live_modifiers: tuple[bool, bool, bool] | None = None,
                   alt_sides: tuple[bool, bool] | None = None) -> bool:
        """Return True iff the key event should be consumed by the dashboard or flight hotkeys."""
        taken = self._takes(vk, is_down, live_modifiers, alt_sides)
        with self._lock:
            if is_down and not taken:
                self._passed_down.add(vk)
            elif not is_down:
                self._passed_down.discard(vk)
        return taken

    def _takes(self, vk: int, is_down: bool, live_modifiers: tuple[bool, bool, bool] | None, alt_sides: tuple[bool, bool] | None) -> bool:
        with self._lock:
            if vk in _VK_MODIFIERS:
                if is_down:
                    self._held_modifiers.add(vk)
                else:
                    self._held_modifiers.discard(vk)
                return False

            if not is_down:
                self._held_flight_repeat_vks.discard(vk)
                if vk in self._suppressed_vks:
                    self._suppressed_vks.discard(vk)
                    return True
                return False

            if live_modifiers is not None:
                alt_down, ctrl_down, shift_down = (bool(live_modifiers[0]), bool(live_modifiers[1]), bool(live_modifiers[2]))
            else:
                alt_down = bool(self._held_modifiers & _VK_ALT)
                ctrl_down = bool(self._held_modifiers & _VK_CTRL)
                shift_down = bool(self._held_modifiers & _VK_SHIFT)

            if alt_sides is not None:
                left_alt_down, right_alt_down = bool(alt_sides[0]), bool(alt_sides[1])
            else:
                left_alt_down = _VK_LEFT_ALT in self._held_modifiers
                right_alt_down = _VK_RIGHT_ALT in self._held_modifiers

            if not self._open:
                taken = self._search_key(vk, alt_down, ctrl_down, shift_down)
                if taken is not None:
                    return taken

            is_toggle = self._is_toggle_vk(vk)
            if is_toggle and vk in self._suppressed_vks:
                # Suppress OS key-repeat while the initial toggle press is still held.
                return True
            if is_toggle:
                self._toggle_attempts += 1

            # Letters are always left to the Galaxy Map, so there the walk's own flag says whether somebody types.
            special_keys = (WALK_KEY_MAP if self._walk_keys_active
                            else OBJECT_KEY_MAP if self._object_keys_active and not self._text_input_blocked else None)
            if (special_keys and not self._open and not alt_down and not (ctrl_down and shift_down)
                    and not self._in_game_blocked):
                topic = special_keys.get((vk, 'ctrl' if ctrl_down else 'shift' if shift_down else ''))
                if topic is not None:
                    if vk not in self._suppressed_vks:  # a held key counts once
                        self._suppressed_vks.add(vk)
                        self._enqueue(f'hud:{topic}')
                    return True

            # Never interfere with Ctrl+Alt+* global hotkeys or arbitrary Ctrl chords.
            if ctrl_down:
                self._held_flight_repeat_vks.discard(vk)
                if is_toggle:
                    self._last_reject_reason = 'ctrl_down'
                return False

            if is_toggle:
                if alt_down != self._require_alt:
                    self._last_reject_reason = 'alt_mismatch'
                    return False
                if shift_down:
                    self._last_reject_reason = 'shift_down'
                    return False
                if not self._open and self._text_input_blocked:
                    self._last_reject_reason = 'text_input_blocked'
                    return False
                if not self._open and self._in_game_blocked:
                    self._last_reject_reason = 'not_in_game'
                    return False
                self._last_reject_reason = None
                self._open = not self._open
                if self._open:
                    self._held_flight_repeat_vks.clear()
                self._suppressed_vks.add(vk)
                self._enqueue('toggle')
                return True

            if not self._open:
                if vk in self._suppressed_vks:
                    # Suppress OS key-repeat for any still-held suppressed key
                    # (e.g. Space/Enter held across worker auto-close, Escape,
                    # Left Alt + letter flight hotkeys, or blocked boost Tab).
                    return True
                # One-stroke flight telemetry hotkeys: Left Alt + letter, or an arrow while Details text is open.
                if left_alt_down and not right_alt_down and not shift_down and not self._in_game_blocked:
                    if not 0x41 <= vk <= 0x5A:
                        # The arrows type nothing, so they also work on the Galaxy Map, where letters are left alone.
                        # There is nothing to read line by line while a text field has the focus.
                        topic = LINE_READER_VK_MAP.get(vk) if self._line_reader_active else None
                    else:
                        topic = None if self._text_input_blocked else FLIGHT_HOTKEY_MAP.get(chr(vk).lower())
                    if topic is not None:
                        self._suppressed_vks.add(vk)
                        self._enqueue(f'hud:{topic}')
                        return True
                # Tab boost misfire safety guard (near stations / landing gear deployed).
                if (not self._in_game_blocked and not self._text_input_blocked
                        and not alt_down and not ctrl_down and not shift_down
                        and self._boost_guard_enabled and self._boost_guard_active
                        and vk == self._boost_guard_vk):
                    now = float(self._clock())
                    if self._boost_override_until <= 0.0 or now > self._boost_override_until:
                        self._suppressed_vks.add(vk)
                        self._boost_override_until = (
                            now + self._boost_override_window_s if self._boost_override_window_s > 0.0 else 0.0
                        )
                        self._boost_guard_blocks += 1
                        self._enqueue('boost_guard_blocked')
                        return True
                    self._boost_override_until = 0.0
                    self._enqueue('boost_guard_override')
                    return False
                # Pure cockpit flight continuous-axis OS auto-repeat filter: pass initial
                # KEY_DOWN through to Elite Dangerous, swallow only subsequent OS repeat
                # KEY_DOWN events while the key remains physically held so NVDA speech
                # (e.g., turn countdowns) is not cancelled at 30 Hz.
                if (
                    self._flight_repeat_active
                    and not self._in_game_blocked
                    and not self._text_input_blocked
                    and not alt_down
                    and not ctrl_down
                    and not shift_down
                    and vk in self._flight_axis_vks
                ):
                    if vk in self._held_flight_repeat_vks:
                        self._flight_repeat_suppressed_count += 1
                        return True
                    self._held_flight_repeat_vks.add(vk)
                return False

            if vk == VK_ESCAPE:
                self._open = False
                self._suppressed_vks.add(vk)
                self._enqueue('close')
                return True

            nav = {
                VK_UP: 'up',
                VK_DOWN: 'down',
                VK_LEFT: 'left',
                VK_RIGHT: 'right',
                VK_RETURN: 'activate',
                VK_SPACE: 'activate',
            }.get(vk)
            if nav is not None and not alt_down:
                if nav == 'activate' and vk in self._suppressed_vks:
                    return True
                self._suppressed_vks.add(vk)
                self._enqueue(nav)
                return True

            if 0x41 <= vk <= 0x5A and not alt_down:
                letter = chr(vk).lower()
                topic = QUICK_KEY_MAP.get(letter)
                if topic is not None:
                    self._suppressed_vks.add(vk)
                    self._enqueue(f'quick:{topic}')
                    return True
                # Consume other plain letters while modal dashboard is open so they
                # do not leak into ship controls accidentally.
                self._suppressed_vks.add(vk)
                return True

            return False
