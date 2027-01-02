"""Walking from star to star on the Galaxy Map."""
from __future__ import annotations

import math
import random
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from elite_access.dashboard_input import DashboardKeyGate
from elite_access.galaxy_walk import DIRECTIONS, OPPOSITE, GalaxyWalk
from elite_access.protocol import Observation
from elite_access.runtime.galaxy_walk_keys import WALK_TOPICS, GalaxyWalkMixin
from elite_access.ui.request_polling import RequestPollingMixin
from elite_access.ui.snapshots import SnapshotsMixin
from native.data_flow.models import GalaxyMapCameraView, GalaxyMapSnapshot, GalaxyMapStarView


def star(number, name, place, kind='G'):
    return GalaxyMapStarView(system_address=number, star_system=name, star_class=kind, star_pos=place)


HOME = star(1, 'Home', (0.0, 0.0, 0.0))
CORE = star(2, 'Core', (0.0, 2.0, 6.0), 'M')
HIGH = star(3, 'High', (1.0, 5.0, 0.0), 'TTS')
RIGHT = star(4, 'Right', (8.0, 0.0, 0.0))
BESIDE = star(5, 'Beside', (0.0, 2.0, 4.0))  # nearer to Core than Home is
STARS = (HOME, CORE, HIGH, RIGHT)


def look(w, stars=STARS, ship=HOME, picked=None, loaded=True):
    """Read for the walk what it wants, like the reader does."""
    ship_address = ship.system_address if ship else None
    for _ in range(3):
        wanted = w.wanted()
        near = tuple(s for s in stars if wanted['around'] and math.dist(s.star_pos, wanted['around']) <= wanted['radius'])
        if w.see(GalaxyMapSnapshot(
                camera=GalaxyMapCameraView(selected_system_address=picked), around=wanted['around'], stars=near, all_loaded=loaded,
                systems=tuple(s for s in stars if s.system_address in (ship_address, picked)), ship_system=ship_address)):
            return True
    return False


def walk(stars=STARS, **kwargs):
    w = GalaxyWalk()
    look(w, stars, **kwargs)
    return w


def go(w, way, stars=STARS, **kwargs):
    assert look(w, stars, **kwargs)
    return w.move(way)


class Walking(unittest.TestCase):
    def test_says_name_distance_type_and_where_it_starts(self):
        w = walk()
        self.assertEqual(go(w, 'centre'), 'Core, 6.3 light years from Home, class M, can refuel')
        self.assertEqual(go(w, 'rim'), 'Home, back, 6.3 light years from Core, class G, can refuel, your ship is here')

    def test_up_is_a_move_of_its_own(self):
        w = walk()
        self.assertEqual(go(w, 'up'), 'High, 5.1 light years from Home, class TTS, no fuel')
        self.assertTrue(go(w, 'down').startswith('Home, back'))

    def test_says_a_second_direction_that_counts(self):
        stars = (HOME, star(9, 'Slanted', (3.0, -2.0, 4.0)))
        self.assertTrue(go(walk(stars), 'centre', stars).endswith('also right and down'))

    def test_back_goes_to_the_star_it_came_from_and_not_to_a_nearer_one(self):
        w = walk()
        go(w, 'centre')
        self.assertTrue(go(w, 'rim', (*STARS, BESIDE)).startswith('Home, back'))

    def test_every_star_lies_in_exactly_one_direction(self):
        rng = random.Random(1)
        places = [tuple(float(rng.randint(-3, 3)) for _ in range(3)) for _ in range(200)]  # whole numbers give many ties
        for place in places:
            if place == (0.0, 0.0, 0.0):
                continue
            stars = (HOME, star(2, 'Other', place))
            w = walk(stars)
            found = [way for way in DIRECTIONS if w._nearest(way) is not None]
            self.assertEqual(len(found), 1, place)
            w.at = stars[1]
            self.assertIsNotNone(w._nearest(OPPOSITE[found[0]]))

    def test_never_leaps_to_a_star_far_away(self):
        stars = (*STARS, star(8, 'Stray', (-119.0, 0.0, 0.0)))
        w = walk(stars)
        self.assertEqual(go(w, 'left', stars), 'No star left from Home within 20 light years')
        self.assertEqual(w.at, HOME)
        self.assertTrue(go(w, 'left', stars, loaded=False).endswith('but the map has not loaded all of it yet'))

    def test_after_a_step_the_stars_around_have_to_be_read_again(self):
        w = walk()
        self.assertEqual(w.wanted()['around'], HOME.star_pos)
        w.move('centre')
        self.assertFalse(w.see(GalaxyMapSnapshot(around=HOME.star_pos, stars=STARS, ship_system=1)))
        self.assertEqual(w.wanted(), {'around': CORE.star_pos, 'radius': 20.0})

    def test_where_and_back_to_the_ship(self):
        w = walk()
        go(w, 'centre')
        self.assertEqual(w.where(), 'Core, class M, can refuel. Your ship is at Home, 6.3 light years, away from the centre')
        self.assertEqual(w.to_ship(), 'Home, class G, can refuel. Your ship is here')

    def test_picking_a_system_or_jumping_moves_the_walk(self):
        w = walk()
        go(w, 'centre')
        look(w, picked=4)
        self.assertEqual(w.at, RIGHT)
        go(w, 'left', picked=4)
        moved = w.at
        look(w, picked=4)  # still the same pick
        self.assertEqual(w.at, moved)
        look(w, ship=HIGH, picked=4)
        self.assertEqual(w.at, HIGH)

    def test_without_the_ship_or_a_pick_there_is_no_place_to_start(self):
        self.assertFalse(look(GalaxyWalk(), ship=None))
        w = walk(ship=None, picked=4)
        self.assertTrue(w.where().endswith('The way to your ship is not known'))
        self.assertEqual(w.to_ship(), "Your ship's system is not known")


class Keys(unittest.TestCase):
    def press(self, gate, vk, **held):
        used = gate.handle_key(vk, True, live_modifiers=(held.get('alt', False), held.get('ctrl', False), held.get('shift', False)))
        gate.handle_key(vk, False)
        return gate.commands.get_nowait() if used else None

    def test_only_with_ctrl_and_only_on_the_map(self):
        gate = DashboardKeyGate()
        gate.configure(text_input_blocked=True)  # as the worker sets it on the Galaxy Map
        self.assertIsNone(self.press(gate, 0x26, ctrl=True))
        gate.configure(walk_keys_active=True)
        said = [self.press(gate, vk, ctrl=True) for vk in (0x26, 0x28, 0x25, 0x27, 0x21, 0x22, 0x24, 0x23, 0x0D)]
        self.assertEqual(said, [f'hud:walk_{w}' for w in ('centre', 'rim', 'left', 'right', 'up', 'down', 'ship', 'where', 'go')])
        self.assertTrue(all(s.split(':')[1] in WALK_TOPICS for s in said))
        for vk in (0x26, 0x21, 0x24, 0x0D):  # the game's own keys for its panels
            self.assertIsNone(self.press(gate, vk))
            self.assertIsNone(self.press(gate, vk, ctrl=True, shift=True))
            self.assertIsNone(self.press(gate, vk, ctrl=True, alt=True))


class _Worker(GalaxyWalkMixin):
    def __init__(self):
        self.states = {'navigation.gui_focus': 6}
        self.dashboard_gate, self.typing, self.front = DashboardKeyGate(), False, True
        self.provider = SimpleNamespace(in_text_input=lambda: self.typing)
        self.engine = SimpleNamespace(make_message=lambda text, priority, key, scope: text)
        self.spoken = []
        self.deliver = self.spoken.extend

    def record(self, source, kind, payload):
        # The real check of the log. An entry that it refuses stops the mod.
        Observation(build_id='b', session_id='s', seq=1, observed_at='2026-12-26T00:00:00Z', source=source, kind=kind, payload=payload)

    def _is_game_foreground(self): return self.front
    def _is_in_game_cockpit(self): return True
    def _read_valid_state(self, key): return self.states.get(key)

    def claimed(self):
        self._sync_walk_keys()
        return self.dashboard_gate.status()['walk_keys_active']


class Worker(unittest.TestCase):
    def test_claims_the_keys_only_on_the_open_map(self):
        w = _Worker()
        self.assertTrue(w.claimed())
        w.typing = True
        self.assertFalse(w.claimed())
        w.typing, w.states['navigation.gui_focus'] = False, 7
        self.assertFalse(w.claimed())
        w.states['navigation.gui_focus'], w.front = 6, False
        self.assertFalse(w.claimed())

    def test_speaks_even_when_nothing_was_read(self):
        w = _Worker()
        w._handle_walk_hotkey('walk_up')
        self.assertEqual(w.spoken, ['The stars of the map can not be read'])


class _Provider(SnapshotsMixin, RequestPollingMixin):
    """The real asking and answering, with a collector that needs ``delays`` seconds for each reading."""

    def __init__(self, delays=(0.0,)):
        self._lock, self._cancel, self._wake = threading.RLock(), threading.Event(), threading.Event()
        self._host_stop = self._input_gate = self._context = self._last_galaxy_map_snapshot = None
        self._galaxy_map_req_event, self._galaxy_map_done_event = threading.Event(), threading.Event()
        self._fresh_wanted, self._fresh_turns, self._fresh_answers = {}, {}, {}
        self.delays, self.readings, self.ship, self.fails = list(delays), 0, 1, False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._cancel.is_set():
            if not self._serve_request('galaxy_map', self._read):
                time.sleep(0.001)

    def _read(self, _context, around=None, radius=0.0):
        ship = self.ship
        time.sleep(self.delays[min(self.readings, len(self.delays) - 1)])
        self.readings += 1
        if self.fails:
            return None
        stars = tuple(s for s in STARS if around is not None and math.dist(s.star_pos, around) <= radius)
        return GalaxyMapSnapshot(captured_mono=time.monotonic(), camera=GalaxyMapCameraView(zoom=self.readings), ship_system=ship, around=around,
                                 stars=stars, all_loaded=True, systems=STARS), 0

    in_text_input = staticmethod(lambda: False)
    focus_now = staticmethod(lambda: None)


class AskAndAnswer(unittest.TestCase):
    def start(self, *delays):
        w = _Worker()
        w.provider = _Provider(delays or (0.0,))
        self.addCleanup(w.provider._cancel.set)
        patch = mock.patch('elite_access.runtime.galaxy_walk_keys.UIProvider', _Provider)
        patch.start()
        self.addCleanup(patch.stop)
        return w

    def run_until_said(self, w, number=1, seconds=3.0):
        """Returns the longest time the worker was held up."""
        end, longest = time.monotonic() + seconds, 0.0
        while len(w.spoken) < number and time.monotonic() < end:
            began = time.perf_counter()
            w._answer_walk_keys()
            longest = max(longest, time.perf_counter() - began)
            time.sleep(0.005)
        return longest

    def test_a_slow_first_reading_neither_fails_nor_holds_up_the_worker(self):
        w = self.start(0.6, 0.0)
        began = time.perf_counter()
        w._handle_walk_hotkey('walk_centre')
        self.assertLess(max(time.perf_counter() - began, self.run_until_said(w)), 0.2)
        self.assertEqual(w.spoken, ['Core, 6.3 light years from Home, class M, can refuel'])

    def test_quick_presses_are_answered_one_after_the_other(self):
        w = self.start(0.02)
        for topic in ('walk_centre', 'walk_rim', 'walk_where'):
            w._handle_walk_hotkey(topic)
        self.run_until_said(w, 3)
        self.assertEqual([s.split(',')[0] for s in w.spoken], ['Core', 'Home', 'Home'])

    def test_a_reading_from_before_the_key_does_not_count(self):
        w = self.start()
        w._handle_walk_hotkey('walk_where')
        self.run_until_said(w)
        time.sleep(0.05)
        w.provider.ship, w.spoken[:] = 4, []
        time.sleep(0.05)
        w._handle_walk_hotkey('walk_where')
        self.assertEqual(w.spoken, [])
        self.run_until_said(w)
        self.assertTrue(w.spoken[0].startswith('Right, '))

    def test_gives_up_once_and_forgets_the_other_keys(self):
        w = self.start()
        w.provider.fails = True
        with mock.patch('elite_access.runtime.galaxy_walk_keys.KEY_PATIENCE_S', 0.1):
            for topic in ('walk_up', 'walk_down'):
                w._handle_walk_hotkey(topic)
            self.run_until_said(w)
            self.run_until_said(w, 2, seconds=0.2)
        self.assertEqual(w.spoken, ['The stars of the map can not be read'])

    def test_closing_the_map_drops_the_keys_that_wait(self):
        w = self.start(0.05)
        w._handle_walk_hotkey('walk_up')
        w.states['navigation.gui_focus'] = 0
        self.run_until_said(w, seconds=0.2)
        self.assertEqual((w.spoken, w._walk_waiting), ([], []))

    def test_a_reading_under_way_is_not_taken_for_the_one_asked_for(self):
        w = self.start(0.1)
        w.provider.poll_galaxy_map()
        time.sleep(0.03)  # the first reading has begun
        self.assertEqual(w.provider.request_galaxy_map_snapshot(timeout=1.0).camera.zoom, 2)
        self.assertIsNone(w.provider.request_galaxy_map_snapshot(timeout=0.02))
        self.assertEqual(w.provider.request_galaxy_map_snapshot(timeout=1.0).camera.zoom, 4)


class WatchTheMap(unittest.TestCase):
    def setUp(self):
        self.w, self.now, self.pick, self.over = _Worker(), 0.0, 1, 1
        self.section, self.at, self.results, self.stars = 'gmNameSearchComponent', 'nextButton', None, STARS
        self.w.provider = SimpleNamespace(
            in_text_input=lambda: False,
            focus_now=lambda: self.section and SimpleNamespace(section_name=self.section, control_name=self.at, description=self.results),
            poll_galaxy_map=lambda **_: GalaxyMapSnapshot(
                camera=GalaxyMapCameraView(hovered_system_address=self.over, selected_system_address=self.pick), systems=self.stars, ship_system=1))
        for name, value in (('UIProvider', SimpleNamespace), ('time', SimpleNamespace(monotonic=lambda: self.now, monotonic_ns=lambda: 0))):
            patch = mock.patch(f'elite_access.runtime.galaxy_walk_keys.{name}', value)
            patch.start()
            self.addCleanup(patch.stop)

    def look(self, times=4):
        for _ in range(times):
            self.now += 0.5
            self.w._watch_map()

    def said(self):
        spoken, self.w.spoken[:] = list(self.w.spoken), []
        return spoken

    def on_map(self):
        self.section, self.at = 'galaxyMapOverlay', 'map_selection'
        self.look()

    def test_says_a_new_pick_once(self):
        self.look()
        self.assertEqual(self.said(), [])
        self.pick = 2
        self.look()
        self.assertEqual(self.said(), ['Core selected'])

    def test_the_system_picked_when_the_map_opens_is_not_news(self):
        self.pick = None
        self.look()
        self.pick = 1
        self.look()
        self.assertEqual(self.said(), [])

    def test_a_quick_press_right_after_the_search_box_counts(self):
        self.at, self.results = 'searchField', 'Results available'
        self.look()
        self.at, self.pick = 'nextButton', 2
        self.look(times=1)
        self.assertEqual(self.said(), ['Core selected'])

    def test_is_silent_in_the_search_box(self):
        self.look()
        self.pick, self.over, self.at = 2, 2, 'searchField'
        self.look()
        self.at = 'nextButton'
        self.look()
        self.assertEqual(self.said(), [])

    def test_says_each_star_that_comes_under_the_centre(self):
        self.on_map()
        self.assertEqual(self.said(), [])  # the star that is there when the map opens
        self.over = 2
        self.look()
        self.assertEqual(self.said(), ['Core, class M, can refuel'])
        self.over = None
        self.look()
        self.assertEqual(self.said(), [])
        self.over = 2  # the game clicks again too
        self.look()
        self.assertEqual(self.said(), ['Core, class M, can refuel'])

    def test_says_the_stars_while_nothing_is_picked(self):
        self.pick = None
        self.test_says_each_star_that_comes_under_the_centre()

    def test_a_held_key_that_moves_the_map_does_not_silence_it(self):
        self.on_map()
        self.section, self.over = None, 2  # the focus is unknown after a key
        self.look()
        self.assertEqual(self.said(), ['Core, class M, can refuel'])

    def test_an_unknown_focus_in_the_search_says_nothing(self):
        self.look()
        self.section, self.over = None, 2
        self.look()
        self.assertEqual(self.said(), [])

    def test_a_pick_on_the_map_is_not_called_a_search_result(self):
        self.on_map()
        self.pick = 2
        self.look()
        self.assertEqual(self.said(), [])

    def test_a_star_without_a_name_yet_is_said_when_it_has_one(self):
        self.on_map()
        self.over, self.stars = 2, ()
        self.look()
        self.assertEqual(self.said(), [])
        self.stars = STARS
        self.look()
        self.assertEqual(self.said(), ['Core, class M, can refuel'])

    def test_says_when_it_is_the_star_of_the_walk(self):
        self.w._galaxy_walk = walk()
        go(self.w._galaxy_walk, 'centre')
        self.on_map()
        self.over = 2
        self.look()
        self.assertEqual(self.said(), ['Core, class M, can refuel, the star you walked to'])

    def test_the_walk_goes_on_from_the_star_that_was_flown_to(self):
        self.on_map()
        self.over = 4
        self.look()
        self.assertEqual(self.w._galaxy_walk.at, RIGHT)
        self.assertEqual(go(self.w._galaxy_walk, 'left'), 'Home, 8.0 light years from Right, class G, can refuel, your ship is here')

    def test_stars_on_the_way_are_not_said_while_the_mod_flies(self):
        self.on_map()
        self.w._galaxy_flight = SimpleNamespace(running=True, take_result=lambda: None)
        for self.over in (2, 3, 4):
            self.now += 0.5
            self.w._sync_walk_keys()
        self.assertEqual(self.said(), [])
        far = ['150 light years left']
        self.w._galaxy_flight.take_result = lambda: far.pop() if far else None
        self.w._sync_walk_keys()
        self.w._sync_walk_keys()
        self.assertEqual(self.said(), ['150 light years left'])
        results = ['Right, press Space to open it']
        self.w._galaxy_flight = SimpleNamespace(running=False, take_result=lambda: results.pop() if results else None)
        for _ in range(4):
            self.now += 0.5
            self.w._sync_walk_keys()
        self.assertEqual(self.said(), ['Right, press Space to open it'])

    def test_the_mod_moves_the_map_only_while_nobody_types(self):
        self.section, self.at = 'leftHandPanel', 'x'
        self.assertEqual((self.w._may_move_map(), self.w._in_map_menu()), (True, True))
        self.at = 'map_selection'
        self.assertFalse(self.w._in_map_menu())
        self.w.provider.in_text_input = lambda: True
        self.assertFalse(self.w._may_move_map())
        self.w.provider.in_text_input = lambda: False
        self.w.states['navigation.gui_focus'] = 7
        self.assertFalse(self.w._may_move_map())

    def test_another_screen_is_left_alone(self):
        self.on_map()
        self.w.states['navigation.gui_focus'], self.over = 7, 2
        self.look()
        self.assertEqual(self.said(), [])


if __name__ == '__main__':
    unittest.main()
