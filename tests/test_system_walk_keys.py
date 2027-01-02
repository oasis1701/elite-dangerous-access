"""The keys, the search and the lines of the System Map in the worker."""
from __future__ import annotations

from dataclasses import replace
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.dashboard_input import DashboardKeyGate, WALK_KEY_MAP
from elite_access.i18n import use_language
from elite_access.protocol import Observation
from elite_access.runtime.galaxy_walk_keys import GalaxyWalkMixin
from elite_access.runtime.nav_search_keys import NavSearchMixin
from elite_access.runtime.speech_delivery import SpeechDeliveryMixin
from elite_access.runtime.system_walk_keys import SystemWalkMixin
from native.data_flow.models import MapPlace, SystemMapSnapshot
from test_system_walk import ay_indi, owaha

VK = {topic: vk for (vk, _mod), topic in WALK_KEY_MAP.items()}


class Provider:
    def __init__(self) -> None:
        self.map: SystemMapSnapshot | None = None
        self.focus = SimpleNamespace(control_name='map_selection', control_class=None, popup_label=None, section_name=None, description=None, reader_lines=())
        self.galaxy_polls, self.typing = 0, False
        self.answer = None

    def poll_system_map(self):
        """The answer to the look before this one, as the real provider gives it."""
        before = self.answer
        self.answer = replace(self.map, captured_mono=time.monotonic()) if self.map is not None else None
        return before

    def poll_galaxy_map(self, **_wanted):
        self.galaxy_polls += 1

    def focus_now(self):
        return self.focus

    def in_text_input(self):
        return self.typing


class Worker(SystemWalkMixin, GalaxyWalkMixin, NavSearchMixin):
    _menu_messages = SpeechDeliveryMixin._menu_messages

    def __init__(self) -> None:
        self.provider, self.dashboard_gate, self.bindings = Provider(), DashboardKeyGate(), {}
        self.states, self.front, self.spoken, self.pressed = {'navigation.gui_focus': 7}, True, [], []
        self.last_key = 0
        self.engine = SimpleNamespace(make_message=lambda text, _p, key, scope: (text, key))

    def deliver(self, messages):
        self.spoken += [m[0] if isinstance(m, tuple) else m.text for m in messages if isinstance(m, tuple) or not self._said_by_the_map(m)]
    def record(self, source, kind, payload):
        # The real check of the log. An entry that it refuses ends a trip that got there.
        Observation(build_id='b', session_id='s', seq=1, observed_at='2026-12-30T00:00:00Z', source=source, kind=kind, payload=payload)

    def _read_valid_state(self, key): return self.states.get(key)
    def _is_game_foreground(self): return self.front
    def _is_in_game_cockpit(self): return True
    def _human_input_probe(self): return False, self.last_key

    def _send_align_key(self, key, _modifiers, _seconds, until=None):
        self.pressed.append(key)
        self.provider.map = replace(self.provider.map, pointer=(self.target.x, self.target.y), under=self.target.key)
        return True

    def tick(self, seconds: float = 0.0) -> None:
        end = time.monotonic() + seconds
        while True:
            self._system_poll_due = 0.0
            self._sync_walk_keys()
            self._sync_nav_search()
            while not self.dashboard_gate.commands.empty():
                topic = self.dashboard_gate.commands.get().partition(':')[2]
                if topic.startswith('nav:'):
                    self._handle_nav_search_hotkey(topic.partition(':')[2])
                else:
                    self._handle_walk_hotkey(topic)
            if time.monotonic() >= end:
                return
            time.sleep(0.005)

    def key(self, vk: int, ctrl: bool = False) -> bool:
        taken = self.dashboard_gate.handle_key(vk, True, live_modifiers=(False, ctrl, False))
        self.dashboard_gate.handle_key(vk, False, live_modifiers=(False, ctrl, False))
        self.tick()
        return taken


def find(place: MapPlace, name: str) -> MapPlace | None:
    return place if place.name == name else next(filter(None, (find(p, name) for p in place.children)), None)


class SystemMapInTheWorker(unittest.TestCase):
    def setUp(self) -> None:
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)
        for name in ('galaxy_walk_keys', 'nav_search_keys', 'system_walk_keys'):
            patch = mock.patch(f'elite_access.runtime.{name}.UIProvider', Provider)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in (('nav_search_keys.journal_directory', lambda: None),
                            ('system_walk_keys.map_keys', lambda _b: {w: (w, ()) for w in ('left', 'right', 'forward', 'backward', 'in', 'out', 'back')})):
            patch = mock.patch(f'elite_access.runtime.{name}', value)
            patch.start()
            self.addCleanup(patch.stop)
        # The same waits, only shorter.
        for name, value in (('OLD_S', 0.3), ('GRACE_S', 0.25), ('EMPTY_S', 0.1), ('QUIET_AFTER_S', 0.4), ('ROUTE_WAIT_S', 0.2), ('UNREADABLE_S', 0.2), ('NAME_WAIT_S', 0.2), ('CARD_WAIT_S', 0.25), ('CARD_SETTLED_S', 0.08)):
            patch = mock.patch(f'elite_access.runtime.system_walk_keys.{name}', value)
            patch.start()
            self.addCleanup(patch.stop)
        self.w = Worker()
        self.w.provider.map = ay_indi()
        self.w.tick(0.04)

    def line(self, key: str = 'menu', scope: str = 'current_menu'):
        return SimpleNamespace(key=key, text=key, lease=SimpleNamespace(scope=scope))

    def test_opening_is_said_once(self) -> None:
        self.w.tick(0.05)
        self.assertEqual(self.w.spoken, ['System Map, AY Indi AB, 14 places'])
        self.assertTrue(self.w._said_by_the_map(self.line('status:gui_focus', 'status')))

    def test_the_keys_walk_the_system_also_while_the_game_still_says_galaxy_map(self) -> None:
        self.w.states['navigation.gui_focus'] = 6
        self.w.tick(0.04)
        self.assertTrue(self.w.key(VK['walk_right'], ctrl=True))
        self.assertEqual(self.w.spoken[-1], 'AY Indi A A Belt, belt')
        self.w.key(VK['walk_down'], ctrl=True)
        self.assertEqual(self.w.spoken[-1], 'AY Indi B, star')
        self.assertEqual(self.w.provider.galaxy_polls, 0)

    def test_the_galaxy_map_gets_its_keys_back(self) -> None:
        self.w.provider.map, self.w.states['navigation.gui_focus'] = None, 6
        self.w.tick(0.5)
        self.assertFalse(self.w._on_system_map())
        self.assertTrue(self.w._on_galaxy_map())

    def test_search_goes_to_farkas_dock(self) -> None:
        w = self.w
        w.target = find(w.provider.map.top, 'Farkas Dock')
        w.key(ord('F'), ctrl=True)
        for letter in 'FARK':
            self.assertTrue(w.key(ord(letter)))
        w.tick(0.5)
        self.assertEqual(w.spoken[-1], 'Farkas Dock, station, AY Indi A 2, 1 of 1')
        w.key(0x0D)
        w.tick(1.5)
        self.assertEqual(w.spoken[-2:], ['Going to Farkas Dock', 'Farkas Dock, tap Space to open it, hold Space to plot'])
        self.assertEqual(w._system_walk.at.name, 'Farkas Dock')
        self.assertIsNone(w.dashboard_gate.status()['search'])

    def test_ctrl_enter_on_a_settlement_goes_to_its_planet(self) -> None:
        w = self.w
        w.provider.map = owaha()
        w.tick(0.04)
        w._system_walk.go_to(next(g.key for g in find(w.provider.map.top, 'Owaha 2').ground if g.name))
        w.target = find(w.provider.map.top, 'Owaha 2')
        w.key(VK['walk_go'], ctrl=True)
        w.tick(0.5)
        self.assertEqual(w.spoken[-2], 'Going to Owaha 2, where Bloom Biological Institution is')

    def test_ctrl_enter_on_an_unknown_place_on_the_ground_goes_to_its_planet(self) -> None:
        w = self.w
        planet = MapPlace(9003, 'planet', 'P', x=2.0, ground=(MapPlace(9004, 'unknown', type='0x1'),))
        w.provider.map = replace(w.provider.map, top=replace(w.provider.map.top, children=(MapPlace(9005, 'star', 'S', children=(planet,)),)))
        w.tick(0.04)
        w._system_walk.go_to(9004)
        w.target = planet
        w.key(VK['walk_go'], ctrl=True)
        w.tick(0.5)
        self.assertEqual(w.spoken[-2:], ['Going to P', 'P, tap Space to open it, hold Space to plot'])

    def test_ctrl_enter_on_a_settlement_picks_it(self) -> None:
        w = self.w
        site = MapPlace(9010, 'port', 'Soper Hub', face=(2.51, .09))
        planet = MapPlace(9011, 'planet', 'P', x=2.0, ground=(site,))
        w.provider.map = replace(w.provider.map, top=replace(w.provider.map.top, children=(MapPlace(9012, 'star', 'S', children=(planet,)),)), around=9011, face=(1.0, .09))
        w.tick(0.04)
        w._system_walk.go_to(9010)
        w.target = site
        w.key(VK['walk_go'], ctrl=True)
        w.tick(1.5)
        self.assertEqual(w.spoken[-2:], ['Going to Soper Hub', 'Soper Hub, tap Space to open it, hold Space to plot'])
        self.assertEqual(w._system_walk.at.name, 'Soper Hub')

    def test_the_game_names_the_end_of_the_route(self) -> None:
        w = self.w
        planet = find(w.provider.map.top, 'AY Indi A 2')
        for record, name in ((5, 'Soper Hub'), (6, 'Stewart Settlement')):  # both on the same planet
            w.provider.map = replace(w.provider.map, destination=planet.number or 88, destination_record=record, destination_name=name)
            w.tick(0.05)
        self.assertEqual(w.spoken[1:], ['Route plotted to Soper Hub', 'Route plotted to Stewart Settlement'])

    def test_the_name_at_the_end_of_the_route_may_come_a_moment_later(self) -> None:
        w = self.w
        planet = find(w.provider.map.top, 'AY Indi A 2')
        top = w.provider.map.top
        star = find(top, 'AY Indi A')
        star = replace(star, children=tuple(replace(p, number=88) if p is planet else p for p in star.children))
        w.provider.map = replace(w.provider.map, top=replace(top, children=(star,)))
        w.tick(0.04)
        w.provider.map = replace(w.provider.map, destination=88, destination_record=5)
        w.tick(0.05)
        self.assertEqual(w.spoken[1:], [])
        w.provider.map = replace(w.provider.map, destination_name='Soper Hub')
        w.tick(0.05)
        self.assertEqual(w.spoken[1:], ['Route plotted to Soper Hub'])
        w.provider.map = replace(w.provider.map, destination_record=6, destination_name=None)
        w.tick(0.35)
        self.assertEqual(w.spoken[1:], ['Route plotted to Soper Hub', 'Route plotted'])  # never the planet, which is only near it

    def test_a_card_that_opens_is_said(self) -> None:
        w = self.w
        planet = find(w.provider.map.top, 'AY Indi A 2')
        w.provider.map = replace(w.provider.map, opened=planet.key)
        w.tick(0.05)
        self.assertEqual(w.spoken[1:], [])  # its texts come a moment later
        w.provider.focus = SimpleNamespace(**{**w.provider.focus.__dict__, 'reader_lines': ('AY Indi A 2', 'Distance: 19.7Ls', 'First discovered by: Bob', 'Gravity: 0.93G', 'Radius: 5,275km')})
        w.tick(0.15)
        self.assertEqual(w.spoken[1:], ['Card open, AY Indi A 2, Distance: 19.7Ls, First discovered by: Bob, Gravity: 0.93G, Radius: 5,275km'])
        w.tick(0.05)
        self.assertEqual(len(w.spoken), 2)

    def card(self, *lines):
        self.w.provider.focus = SimpleNamespace(**{**self.w.provider.focus.__dict__, 'reader_lines': lines})

    def test_a_card_waits_until_all_its_texts_are_there(self) -> None:
        w = self.w
        self.card('Farkas Dock', 'Distance: 19.6Ls')  # the card before this one
        w.provider.map = replace(w.provider.map, opened=find(w.provider.map.top, 'AY Indi A 2').key)
        w.tick(0.03)
        self.card('AY Indi A 2')
        w.tick(0.03)
        self.card('AY Indi A 2', 'Gravity: 0.93G')
        w.tick(0.03)
        self.assertEqual(w.spoken[1:], [])
        w.tick(0.15)
        self.assertEqual(w.spoken[1:], ['Card open, AY Indi A 2, Gravity: 0.93G'])

    def test_a_card_of_a_place_without_a_name_is_not_the_old_one(self) -> None:
        w = self.w
        self.card('Farkas Dock', 'Distance: 19.6Ls')
        w.tick(0.03)
        w.provider.map = replace(w.provider.map, opened=find(w.provider.map.top, 'AY Indi A 2').children[0].key)
        w.tick(0.12)
        self.assertEqual(w.spoken[1:], [])
        self.card('14 fleet carriers', 'H0Y-4VF')
        w.tick(0.15)
        self.assertEqual(w.spoken[1:], ['Card open, 14 fleet carriers, H0Y-4VF'])

    def test_a_card_without_texts_is_said_by_its_name(self) -> None:
        w = self.w
        w.provider.map = replace(w.provider.map, opened=find(w.provider.map.top, 'Farkas Dock').key)
        w.tick(0.35)
        self.assertEqual(w.spoken[1:], ['Card open, Farkas Dock'])

    def test_a_card_whose_buttons_have_the_focus_is_left_to_the_menu_reader(self) -> None:
        w = self.w
        w.provider.focus = SimpleNamespace(**{**w.provider.focus.__dict__, 'control_name': None, 'section_name': 'rightHandPanel'})
        w.provider.map = replace(w.provider.map, opened=find(w.provider.map.top, 'Farkas Dock').key)
        w.tick(0.35)
        self.assertEqual(w.spoken[1:], [])

    def test_a_carrier_from_the_search_leads_to_its_group(self) -> None:
        w = self.w
        planet = find(w.provider.map.top, 'AY Indi A 2')
        group = replace(planet.children[0], inside=(MapPlace(9001, 'carrier', 'H0Y-4VF'),))
        star = find(w.provider.map.top, 'AY Indi A')
        star = replace(star, children=tuple(replace(p, children=(group, *p.children[1:])) if p is planet else p for p in star.children))
        w.provider.map = replace(w.provider.map, top=replace(w.provider.map.top, children=(star,)))
        w.tick(0.04)
        w.target = group
        w._go_to_found(9001)
        w.tick(0.5)
        self.assertEqual(w.spoken[-2], 'Going to 14 fleet carriers at AY Indi A 2, where H0Y-4VF is')

    def test_an_unknown_place_is_written_to_the_log_once(self) -> None:
        w, log = self.w, []
        w.record = lambda source, kind, payload: log.append((kind, payload)) if 'unknown' in str(payload) else None
        top = w.provider.map.top
        w.provider.map = replace(w.provider.map, top=replace(top, children=(MapPlace(9002, 'unknown', type='0x1234560'), *top.children)))
        w.tick(0.04)
        w.provider.map = replace(w.provider.map, top=replace(w.provider.map.top, x=1.0))
        w.tick(0.04)
        self.assertEqual(log, [('ui_read_limit', {'reader': 'unknown_place', 'part': '0x1234560', 'limit': 0})])

    def test_the_destination_is_named_once(self) -> None:
        w = self.w
        top = w.provider.map.top
        dock = find(top, 'Farkas Dock')
        w.provider.map = replace(w.provider.map, top=replace(top, children=(replace(dock, number=77), *top.children)))
        w.tick(0.04)
        w.provider.map = replace(w.provider.map, destination=77)
        w.tick(0.05)
        self.assertEqual(w.spoken[1:], ['Route plotted to Farkas Dock'])
        w.provider.map = replace(w.provider.map, destination=99)
        w.tick(0.05)
        self.assertEqual(w.spoken[2:], ['Route plotted'])
        w.provider.map = replace(w.provider.map, destination=0)
        w.tick(0.05)
        self.assertEqual(len(w.spoken), 3)

    def test_empty_space_is_said_once_and_the_card_is_held_back(self) -> None:
        w = self.w
        dock = find(w.provider.map.top, 'Farkas Dock').key
        w.provider.map = replace(w.provider.map, under=dock)
        w.tick(0.04)
        w.tick(0.04)
        self.assertFalse(w._nav_quiet(self.line()))
        self.assertEqual(w._system_walk.at.name, 'Farkas Dock')  # the walk follows the pointer
        w.provider.map = replace(w.provider.map, under=0)
        w.tick(0.7)
        self.assertEqual(w.spoken[1:], ['Map cursor, nothing here'])
        self.assertTrue(w._nav_quiet(self.line()))
        self.assertFalse(w._nav_quiet(self.line(scope='flight_guidance')))
        w.provider.focus.control_name = 'backButton'
        self.assertFalse(w._nav_quiet(self.line()))

    def test_nothing_is_claimed_in_another_window_or_when_the_map_is_closed(self) -> None:
        w = self.w
        w.front = False
        w.tick(0.04)
        self.assertFalse(w.dashboard_gate.status()['walk_keys_active'])
        w.front, w.provider.map, w.states['navigation.gui_focus'] = True, None, 0
        w.tick(0.04)
        self.assertFalse(w.dashboard_gate.status()['walk_keys_active'])
        self.assertFalse(w.key(ord('F'), ctrl=True))

    def test_an_old_answer_does_not_count_as_an_open_map(self) -> None:
        w = self.w
        w.provider.poll_system_map = lambda: replace(ay_indi(), captured_mono=time.monotonic() - 5)
        w.tick(0.5)
        self.assertFalse(w._on_system_map())

    # --- found by the review ---
    def test_a_name_that_comes_before_the_reading_is_said_a_moment_later(self) -> None:
        w = self.w
        w.provider.map = replace(w.provider.map, under=find(w.provider.map.top, 'Farkas Dock').key)
        self.assertTrue(w._nav_quiet(self.line('Map cursor, Farkas Dock')))  # the last reading still had nothing under the pointer
        w.tick(0.1)
        self.assertEqual(w.spoken[1:], ['Map cursor, Farkas Dock'])

    def test_a_held_line_over_nothing_is_thrown_away(self) -> None:
        w = self.w
        self.assertTrue(w._nav_quiet(self.line('the open card')))
        w.tick(0.1)
        w.provider.map = replace(w.provider.map, under=find(w.provider.map.top, 'Farkas Dock').key)
        w.tick(0.05)
        self.assertNotIn('the open card', w.spoken)

    def go(self, name: str) -> None:
        self.w.target = find(self.w.provider.map.top, name)
        self.w._system_walk.go_to(self.w.target.key)
        self.w.key(VK['walk_go'], ctrl=True)

    def test_the_card_opened_right_after_a_trip_is_said(self) -> None:
        w = self.w
        self.go('Farkas Dock')
        w.tick(0.5)
        self.assertTrue(w.spoken[-1].startswith('Farkas Dock, tap Space'))
        self.assertTrue(w._nav_quiet(self.line()))  # the menu's own line about the place
        w.last_key += 1
        self.assertFalse(w._nav_quiet(self.line()))
        w.last_key -= 1
        w.provider.focus.control_name = 'closeButton'
        self.assertFalse(w._nav_quiet(self.line()))

    def test_after_a_trip_that_stopped_the_line_about_the_place_is_said(self) -> None:
        w = self.w
        w.provider.map = replace(w.provider.map, under=find(w.provider.map.top, 'AY Indi B').key)
        w.tick(0.04)
        w._system_walk.go_to(find(w.provider.map.top, 'Farkas Dock').key)
        results = [None]
        w._system_flight = SimpleNamespace(running=True, arrived=False, take_result=lambda: results.pop() if results else None)
        self.assertTrue(w._nav_quiet(self.line('Map cursor, AY Indi B')))
        w.tick(0.05)
        self.assertEqual(len(w.spoken), 1)
        w._system_flight.running = False
        results.append('Did not reach Farkas Dock, cancelled')
        w.tick(0.1)
        self.assertEqual(w.spoken[1:], ['Did not reach Farkas Dock, cancelled', 'Map cursor, AY Indi B'])
        self.assertEqual(w._system_walk.at.name, 'AY Indi B')

    def test_the_line_about_what_opened_after_the_map_is_said(self) -> None:
        for gui in (0, 6):
            self.w.states['navigation.gui_focus'] = gui
            self.assertFalse(self.w._said_by_the_map(self.line('status:gui_focus', 'status')))

    def test_every_way_for_menu_lines_holds_back_what_the_trip_passes(self) -> None:
        w, line = self.w, self.line()
        w.stop, w.__class__._is_managed_ui_provider = SimpleNamespace(is_set=lambda: False), staticmethod(lambda _p: True)
        w._drain_current_menu_records = lambda: None
        w.provider.poll_messages = lambda verified_only=False: [line]
        w._system_flight = SimpleNamespace(running=True, take_result=lambda: None)
        SpeechDeliveryMixin._deliver_waiting_menu(w)
        self.assertEqual((w.spoken[1:], SpeechDeliveryMixin._menu_messages(w)), ([], []))
        w._system_flight = None
        w.provider.focus = SimpleNamespace(**{**w.provider.focus.__dict__, 'control_name': None})
        SpeechDeliveryMixin._deliver_waiting_menu(w)
        self.assertEqual(w.spoken[1:], ['menu'])

    def test_the_walk_and_the_search_work_in_the_orrery_but_not_the_pointer(self) -> None:
        w = self.w
        w.states['navigation.gui_focus'] = 8
        w.provider.map = None
        w.tick(0.35)
        w.provider.map = replace(ay_indi(), view='orrery')
        w.tick(0.05)
        self.assertEqual(w.spoken[-1], 'Orrery View, AY Indi AB, 14 places')
        self.assertTrue(w.key(VK['walk_right'], ctrl=True))
        self.assertTrue(w.spoken[-1].startswith('AY Indi A A Belt'))
        w.key(VK['walk_go'], ctrl=True)
        self.assertEqual(w.spoken[-1], 'The pointer can only go to a place in the Map View. Left Arrow leads to the views')
        self.assertEqual(w.pressed, [])
        self.assertTrue(w._said_by_the_map(self.line('status:gui_focus')))  # "Orrery" alone says less

    def test_coming_from_a_panel_to_empty_space_is_said(self) -> None:
        w = self.w
        pointer = w.provider.focus
        w.provider.focus = SimpleNamespace(**{**pointer.__dict__, 'control_name': None, 'section_name': 'leftHandPanel'})
        w.tick(0.05)
        w.provider.focus = pointer
        w.tick(0.2)
        self.assertEqual(w.spoken[1:], ['Map cursor, nothing here'])
        w.tick(0.2)
        self.assertEqual(len(w.spoken), 2)

    def test_a_missed_reading_changes_nothing(self) -> None:
        w = self.w
        w._system_walk.go_to(find(w.provider.map.top, 'Farkas Dock').key)
        w.key(ord('F'), ctrl=True)
        shown, w.provider.map = w.provider.map, None
        w.tick(0.1)
        w.provider.map = shown
        w.tick(0.1)
        self.assertEqual(w.spoken[1:], ['Search'])
        self.assertEqual(w._system_walk.at.name, 'Farkas Dock')

    def test_the_place_is_kept_when_the_map_is_opened_again(self) -> None:
        w = self.w
        w._system_walk.go_to(find(w.provider.map.top, 'Farkas Dock').key)
        shown, w.provider.map, w.states['navigation.gui_focus'] = w.provider.map, None, 0
        w.tick(0.05)
        w.provider.map, w.states['navigation.gui_focus'] = shown, 7
        w.tick(0.05)
        self.assertEqual((len(w.spoken), w._system_walk.at.name), (2, 'Farkas Dock'))

    def test_while_the_map_loads_the_keys_do_not_walk_the_galaxy(self) -> None:
        w = self.w
        w.provider.map = replace(w.provider.map, top=None, loading=True)
        w.states['navigation.gui_focus'] = 6
        w.tick(0.5)
        self.assertFalse(w._on_galaxy_map())
        self.assertTrue(w.key(VK['walk_right'], ctrl=True))
        self.assertEqual((w.spoken[-1], w.provider.galaxy_polls), ('The System Map is still loading', 0))
        self.assertFalse(w.key(ord('F'), ctrl=True))

    def test_a_map_that_can_not_be_read_is_said(self) -> None:
        w = self.w
        w.provider.map = None
        w.tick(0.35)
        self.assertTrue(w.key(VK['walk_right'], ctrl=True))
        self.assertEqual(w.spoken[-1], 'The System Map is still loading')
        w.tick(0.3)
        self.assertTrue(w.key(VK['walk_right'], ctrl=True))
        self.assertEqual(w.spoken[-1], 'The System Map can not be read')

    def test_the_games_own_route_line_is_said_when_the_map_has_nothing_better(self) -> None:
        w = self.w
        line = self.line('ship:nav_route_plotted', 'journal_event')
        w.deliver([line])
        self.assertEqual(len(w.spoken), 1)
        w.tick(0.35)
        self.assertEqual(w.spoken[1:], ['ship:nav_route_plotted'])
        w.deliver([line])
        w.provider.map = replace(w.provider.map, destination=99)
        w.tick(0.35)
        self.assertEqual(w.spoken[2:], ['ship:nav_route_plotted'])  # it says more than "Route plotted"

    def test_no_search_while_somebody_types_and_no_trip_to_the_middle_of_two_stars(self) -> None:
        w = self.w
        w.provider.typing = True
        w.tick(0.04)
        self.assertFalse(w.key(ord('F'), ctrl=True))
        w.provider.typing = False
        w.tick(0.05)
        w._system_walk.go_to(w.provider.map.top.key)
        w.key(VK['walk_go'], ctrl=True)
        self.assertEqual((w.spoken[-1], w.pressed), ('The pointer can not go to AY Indi AB', []))


if __name__ == '__main__':
    unittest.main()
