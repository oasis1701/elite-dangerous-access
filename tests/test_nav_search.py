"""The typed search on the Navigation tab: what matches, the keys, the way to the row, and the worker's part."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.dashboard_input import DashboardKeyGate
from elite_access.i18n import use_language
from elite_access.nav_search import NavSearch
from elite_access.nav_walk import NavWalk, panel_keys, shorter_way
from elite_access.object_list import LIGHT_YEAR_M
from elite_access.runtime.nav_search_keys import NavSearchMixin
from elite_access.signal_words import SignalWords
from native.scaleform.screens.navigation import NavList, NavRow

SITE = {'$MULTIPLAYER_SCENARIO14_TITLE;': 'Resource Extraction Site', '$MULTIPLAYER_SCENARIO78_TITLE;': 'Resource Extraction Site [High]',
        '$USS_HighGradeEmissions;': 'Unidentified signal source'}
ROWS = (
    NavRow(1, 'Owaha', 'star', None, 1e11), NavRow(2, 'Staff Extraction Hub +', 'small settlement', 'high security', 2e9), NavRow(3, '$MULTIPLAYER_SCENARIO14_TITLE;', None, None, 3e10),
    NavRow(4, '$MULTIPLAYER_SCENARIO78_TITLE;', None, None, 4e10), NavRow(5, 'Stephan Depot', "O'Neill station", None, 792.2),
    NavRow(6, 'Stephens Terminal', 'outpost', None, 1.8e11, locked=True), NavRow(7, "Hikaru's legacy T9Q-21M", 'fleet carrier', None, 1e11),
    NavRow(8, '$USS_HighGradeEmissions;', None, None, 1e11), NavRow(9, 'Pladset', 'star system', None, 3.49 * LIGHT_YEAR_M, mission=True),
)


def words(extra=()):
    found = SignalWords()
    found._words.update(SITE)
    found._words.update(extra)
    return found


def search(text, rows=ROWS):
    s = NavSearch(words())
    s.see(rows)
    s.type(text)
    return s


class Matching(unittest.TestCase):
    def ids(self, text):
        return [r.id for r in search(text).matches]

    def test_parts_of_names_and_the_kind(self):
        for text, ids in {'extra': [2, 3, 4], 'extra high': [4, 2], 'RESOURCE': [3, 4], 'site [high]': [4], 'step': [5, 6], 'depot': [5], 'hikarus': [7],
                          "hikaru's": [7], 't9q-21': [7], 'outpost': [6], 'carrier': [7], 'high security': [2], 'small': [2], 'mission': [9], 'zzz': [], '': [], '-': []}.items():
            with self.subTest(text=text):
                self.assertEqual(self.ids(text), ids)

    def test_better_matches_come_first(self):
        rows = (NavRow(1, 'Boston'), NavRow(2, 'New Ton'), NavRow(3, 'Tonga'), NavRow(4, 'Other', 'ton of things'))
        self.assertEqual([r.id for r in search('ton', rows).matches], [3, 2, 1, 4])

    def test_never_says_what_the_game_does_not_show(self):
        self.assertEqual(self.ids('emissions'), [])
        self.assertTrue(search('unidentified').say().startswith('Unidentified signal source, '))

    def test_the_signal_of_a_mission(self):
        rows = (NavRow(1, '$USS_WeaponsFire;', None, None, 7e10), NavRow(2, '$USS_Mission; $USS_TradingBeacon;', None, None, 98596462592.0, mission=True))
        found = search('mission', rows)
        self.assertEqual([r.id for r in found.matches], [2])
        self.assertEqual(found.say(), 'Mission: Unidentified signal source, 329 light seconds, mission objective, 1 of 1')
        self.assertEqual(search('trading', rows).matches, [])  # the game does not show what it is

    def test_the_signals_of_a_mission_as_the_running_game_had_them(self):
        """2027-01-02: only the moons were found, because of the threat level and because of the code without a kind."""
        rows = (NavRow(1, 'LHS 1604 B 5 d', 'landable moon', None, 2.4e11, mission=True),
                NavRow(2, '$USS_Mission; $USS_Type_MissionTarget; $USS_ThreatLevel:#threatLevel=2;', None, None, 2.4e11, mission=True),
                NavRow(3, '$USS_Mission; $USS;', None, None, 2.4e11, mission=True), NavRow(4, '$USS;', None, None, 7e10))
        for lang in ('en', 'ko'):
            with self.subTest(lang=lang), use_language(lang):
                for typed in ('mission', 'miss'):
                    found = search(typed, rows)
                    self.assertEqual([r.id for r in found.matches][:2], [2, 3])  # before the moon
                    self.assertTrue(found.say().startswith('Mission: Target [Threat 2], '))
                    self.assertTrue(found.step(1).startswith('Mission: Unidentified signal source, '))
        with use_language('en'):
            self.assertEqual([r.id for r in search('mission', rows).matches], [2, 3, 1])
            self.assertEqual([r.id for r in search('unidentified', rows).matches], [4, 3])

    def test_an_identified_source_without_known_words_is_not_called_unidentified(self):
        """The game shows the name of such a source, so the mod must not say that nobody knows it."""
        rows = (NavRow(1, '$USS_Type_VeryValuableSalvage; $USS_ThreatLevel:#threatLevel=0;', None, None, 7e10),
                NavRow(2, '$USS_Type_VeryValuableSalvage;', None, None, 8e10))
        found = search('unidentified', rows)
        self.assertEqual(found.matches, [])
        self.assertEqual(found.say(), 'Nothing found for unidentified. 2 rows have a name that the mod can not read')

    def test_the_journal_names_the_kinds_of_sources(self):
        found = SignalWords()
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'Journal.1.log').write_text(''.join(json.dumps(event) + '\n' for event in (
                {'event': 'USSDrop', 'USSType': '$USS_Type_MissionTarget;', 'USSType_Localised': 'Ziel', 'USSThreat': 2},
                {'event': 'FSSSignalDiscovered', 'SignalName': '$USS_PowerConvoy;', 'SignalName_Localised': 'Unidentified signal source',
                 'USSType': '$USS_Type_PowerConvoy;', 'USSType_Localised': 'Power Convoy'})), encoding='utf-8')
            found.update(Path(folder))
        self.assertEqual(found.name('$USS_Mission; $USS_Type_MissionTarget; $USS_ThreatLevel:#threatLevel=2;'), 'Mission: Ziel [Threat 2]')
        self.assertEqual(found.name('$USS_Type_PowerConvoy; $USS_ThreatLevel:#threatLevel=5;'), 'Power Convoy [Threat 5]')
        self.assertEqual(found.name('$USS_PowerConvoy;'), 'Unidentified signal source')  # not before the game says it

    def test_what_is_said(self):
        s = search('step')
        self.assertEqual(s.say(), "Stephan Depot, O'Neill station, 790 m, 1 of 2")
        self.assertEqual(s.step(1), 'Stephens Terminal, outpost, 600 light seconds, locked, 2 of 2')
        self.assertEqual(s.step(1), 'Stephens Terminal, outpost, 600 light seconds, locked, 2 of 2')
        self.assertEqual(search('pla').say(), 'Pladset, star system, 3.49 light years, mission objective, 1 of 1')
        self.assertEqual(search('hub').say(), 'Staff Extraction Hub, small settlement, high security, 6.7 light seconds, 1 of 1')
        self.assertEqual(search('zzz').say(), 'Nothing found for zzz')
        self.assertEqual(search('').say(), 'Search')

    def test_says_when_a_name_is_not_known(self):
        s = search('zzz', (*ROWS, NavRow(10, '$NEW_THING;'), NavRow(None, '')))
        self.assertEqual(s.say(), 'Nothing found for zzz. 2 rows have a name that the mod can not read')

    def test_the_chosen_place_stays_when_the_rows_move(self):
        s = search('step')
        s.step(1)
        s.see(reversed(ROWS))
        self.assertEqual((s.chosen.id, s.say()[-6:]), (6, '1 of 2'))
        s.see(ROWS[:5])
        self.assertEqual(s.chosen.id, 5)

    def test_words_from_the_journal(self):
        def line(code, text):
            return json.dumps({'event': 'FSSSignalDiscovered', 'SignalName': code, 'SignalName_Localised': text}, separators=(',', ':')) + '\n'
        with tempfile.TemporaryDirectory() as folder:
            path, found = Path(folder) / 'Journal.1.log', SignalWords()
            path.write_text(line('$A;', 'Nav Beacon') + '{broken "FSSSignalDiscovered" "SignalName_Localised"\n' + line('$B;', 'Later')[:20])
            found.update(Path(folder))
            self.assertEqual((found.name('$A;'), found.name('$B;'), found.name('Sol'), found.name('')), ('Nav Beacon', None, 'Sol', None))
            path.write_text(path.read_text()[:-20] + line('$B;', 'Later'))
            found.update(Path(folder))
            self.assertEqual(found.name('$B;'), 'Later')
            found.update(Path(folder) / 'gone')
            found.update(None)


class Keys(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.gate = DashboardKeyGate(_clock=lambda: self.now)

    def press(self, vk, alt=False, ctrl=False, shift=False):
        vk = ord(vk) if isinstance(vk, str) else vk
        taken = self.gate.handle_key(vk, True, live_modifiers=(alt, ctrl, shift), alt_sides=(alt, False))
        self.assertEqual(self.gate.handle_key(vk, False, live_modifiers=(alt, ctrl, shift), alt_sides=(alt, False)), taken)
        return taken

    def said(self):
        out = []
        while not self.gate.commands.empty():
            out.append(self.gate.commands.get())
        return out

    def test_ctrl_f_only_on_a_row_of_the_list(self):
        self.assertFalse(self.press('F', ctrl=True))
        self.gate.set_search(ready=True)
        self.assertFalse(self.press('F'))
        self.assertTrue(self.press('F', ctrl=True))
        self.assertEqual(self.said(), ['hud:nav:open'])

    def test_the_game_gets_none_of_the_typing(self):
        self.gate.set_search(ready=True)
        self.press('F', ctrl=True)
        for vk in ('S', '7', 0x20, 0xBD, 0x08, 0x26, 0x28, 0x09, 0xBF, 0x24, 0x0D):  # Tab, slash and Home do nothing
            self.assertTrue(self.press(vk), vk)
        self.assertEqual(self.said()[1:], ['hud:nav:' + w for w in ('char:s', 'char:7', 'char: ', 'char:-', 'back', 'up', 'down', 'go')])

    def test_windows_and_the_screen_reader_keep_their_keys(self):
        self.gate.set_search(ready=True, state='typing')
        self.assertFalse(self.press(0x09, alt=True))
        self.assertFalse(self.press(0x78, alt=True, ctrl=True))
        for vk in (0x2D, 0x14, 0x5B, 0x70, 0xAD):
            self.assertFalse(self.press(vk), vk)
        self.gate.force_close()  # another window came to the front
        self.assertTrue(self.press('S'))

    def test_a_held_letter_counts_once(self):
        self.gate.set_search(state='typing')
        for _ in range(3):
            self.assertTrue(self.gate.handle_key(ord('E'), True, live_modifiers=(False,) * 3))
        self.assertEqual(self.said(), ['hud:nav:char:e'])

    def test_any_key_stops_the_walk_and_a_fault_gives_the_keyboard_back(self):
        self.gate.set_search(state='typing')
        self.gate.handle_key(0x0D, True, live_modifiers=(False,) * 3)
        self.gate.handle_key(0x0D, True, live_modifiers=(False,) * 3)  # still held
        self.assertFalse(self.gate.search_stop.is_set())
        self.assertTrue(self.press('W'))
        self.assertTrue(self.gate.search_stop.is_set())
        self.now = 60.0
        self.assertFalse(self.press('W'))

    def test_letters_do_not_reach_the_ship_right_after_the_panel_closed(self):
        self.gate.set_search(state='closing')
        self.assertTrue(self.press('W') and self.press(0x20))
        self.assertEqual(self.said(), [])
        self.now = 1.1
        self.assertFalse(self.press('W'))

    def test_a_key_that_the_game_got_is_also_released_there(self):
        plain, ctrl = (False,) * 3, (False, True, False)
        self.gate.set_search(ready=True)
        self.assertFalse(self.gate.handle_key(ord('W'), True, live_modifiers=plain))  # held when the search opens
        self.press('F', ctrl=True)
        self.assertFalse(self.gate.handle_key(ord('S'), True, live_modifiers=ctrl))
        for vk in 'WS':
            self.assertFalse(self.gate.handle_key(ord(vk), True, live_modifiers=plain))
            self.assertFalse(self.gate.handle_key(ord(vk), False, live_modifiers=plain))
            self.assertTrue(self.press(vk))

    def test_escape_closes(self):
        self.gate.set_search(state='typing')
        self.assertTrue(self.press(0x1B))
        self.assertFalse(self.press('W'))


class Panel:
    """Stands in for the game: a list that the keys move through, and its Details window."""

    def __init__(self, count=90, at=2, loses=()):
        self.rows, self.at, self.title, self.open = [NavRow(i, f'Place {i}') for i in range(count)], at, None, True
        self.presses, self.now, self.stop, self.before, self.loses, self.reads = [], 0.0, threading.Event(), {}, set(loses), 0

    def read(self):
        self.reads += 1
        self.now += 0.02
        self.before.pop(f'read {self.reads}', lambda: None)()
        return NavList(title=self.title) if self.title else NavList(tuple(self.rows), self.at)

    def press(self, key, _modifiers, _seconds):
        self.presses.append(key)
        self.before.pop(f'press {len(self.presses)}', lambda: None)()
        if len(self.presses) in self.loses:
            return True
        if key == 'open':
            self.title = self.rows[self.at].name
        else:
            self.at = (self.at + (1 if key == 'down' else -1)) % len(self.rows)
        return True

    def sleep(self, seconds):
        self.now += seconds

    def shuffle(self):
        """Another place comes to the front of the list, and the focus stays on its number."""
        self.rows.insert(0, self.rows.pop())

    def go(self, to):
        self.walk = NavWalk(read=self.read, press=self.press, open_panel=lambda: self.open, stop=self.stop, name_of=lambda raw: raw,
                            clock=lambda: self.now, sleep=self.sleep)
        self.walk.may_open.set()
        self.walk._work(self.rows[to] if isinstance(to, int) else to, {way: (way, ()) for way in ('up', 'down', 'open')})
        return self.walk.take()


class Walk(unittest.TestCase):
    def test_takes_the_shorter_way_round(self):
        self.assertEqual([shorter_way(*x) for x in ((2, 5, 90), (5, 2, 90), (2, 88, 90), (88, 2, 90), (0, 45, 90), (0, 0, 1))], [3, -3, -4, 4, 45, 0])
        game = Panel()
        self.assertEqual(game.go(87), [('there', 'Place 87'), ('end', '')])
        self.assertEqual(game.presses, ['up'] * 5 + ['open'])

    def test_follows_the_place_when_rows_move(self):
        for when in ('press 1', 'press 20', 'press 40', 'read 2', 'read 3', 'read 4'):
            with self.subTest(when=when):
                game = Panel()
                game.before[when] = game.shuffle
                self.assertEqual(game.go(42)[-1], ('end', '') if when != 'read 4' else ('end', 'The list has just changed, try again'))
                self.assertEqual(game.title, 'Place 42' if when != 'read 4' else None)

    def test_makes_up_for_lost_presses(self):
        game = Panel(loses=(3, 7, 11))
        self.assertEqual((game.go(30)[-1], game.title), (('end', ''), 'Place 30'))

    def test_says_when_the_wrong_place_opened(self):
        game = Panel()
        game.before['press 4'] = game.shuffle  # in the very moment of Space
        self.assertEqual(game.go(5)[-1], ('end', 'Careful, another place is open, Place 4'))

    def test_a_place_that_is_gone(self):
        game = Panel()
        self.assertEqual(game.go(NavRow(500, 'Gone')), [('end', 'Gone is no longer in the list')])
        self.assertEqual(game.presses, [])

    def test_a_key_or_a_closed_panel_stops_it(self):
        game = Panel()
        game.before['press 5'] = game.stop.set
        self.assertEqual(game.go(40), [('end', 'Stopped at Place 7')])
        game = Panel()
        game.before['press 5'] = lambda: setattr(game, 'open', False)
        self.assertEqual((game.go(40), len(game.presses)), ([('end', 'The Navigation tab was closed')], 5))

    def test_a_list_that_never_rests_ends_it(self):
        game = Panel()
        real = game.read
        game.read = lambda: (game.shuffle(), real())[1]
        self.assertIn('keeps changing', game.go(40)[-1][1])
        self.assertNotIn('open', game.presses)

    def test_arrows_before_letters(self):
        keys = [{'device': 'Keyboard', 'key': 'Key_W'}, {'device': 'Keyboard', 'key': 'Key_UpArrow'}]
        found = panel_keys({'actions': {'UI_Up': keys, 'UI_Down': keys[:1], 'UI_Select': [{'device': '{NoDevice}', 'key': ''}]}})
        self.assertEqual(found, {'up': ('Key_UpArrow', ()), 'down': ('Key_W', ()), 'open': None})
        self.assertEqual(set(panel_keys(None).values()), {None})


class Provider:
    def __init__(self):
        self.panel, self.focus = Panel(), SimpleNamespace(control_class='components.itemRenderers::LocationRow')

    def focus_now(self):
        return self.focus

    def poll_nav_list(self, *, since, again):
        return self.panel.read()

    def request_nav_list(self, *, timeout):
        return self.panel.read()


class Worker(NavSearchMixin):
    def __init__(self):
        self.provider, self.dashboard_gate, self.gui, self.front, self.spoken, self.bindings = Provider(), DashboardKeyGate(), 2, True, [], {}
        self.engine = SimpleNamespace(make_message=lambda text, _p, key, scope: (text, key))

    def deliver(self, messages):
        self.spoken += [m[0] for m in messages]

    def record(self, *_a):
        pass

    def _read_valid_state(self, _key):
        return self.gui

    def _is_game_foreground(self):
        return self.front

    def _is_in_game_cockpit(self):
        return True

    def _send_align_key(self, key, modifiers, seconds):
        return self.provider.panel.press(key, modifiers, seconds)

    def type(self, *keys):
        for vk in keys:
            for down in (True, False):
                self.dashboard_gate.handle_key(ord(vk) if isinstance(vk, str) else vk, down, live_modifiers=(False, vk == 'F', False))
        self.tick()

    def tick(self, wait=0.0):
        end = time.monotonic() + wait
        while True:
            self._sync_nav_search()
            while not self.dashboard_gate.commands.empty():
                self._handle_nav_search_hotkey(self.dashboard_gate.commands.get().split(':', 2)[2])
            if time.monotonic() >= end:
                return
            time.sleep(0.005)


class InTheWorker(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch('elite_access.runtime.nav_search_keys.UIProvider', Provider),
                      mock.patch('elite_access.runtime.nav_search_keys.journal_directory', lambda: None),
                      mock.patch('elite_access.runtime.nav_search_keys.panel_keys', lambda _b: {w: (w, ()) for w in ('up', 'down', 'open')})):
            patch.start()
            self.addCleanup(patch.stop)
        self.w = Worker()
        self.w.tick()

    def menu_line(self):
        return SimpleNamespace(lease=SimpleNamespace(scope='current_menu'))

    def test_enter_without_a_match_goes_on_with_the_search(self):
        w = self.w
        w.type('F', 'P', 'L', '8', '7')
        self.assertTrue(w._nav_quiet(self.menu_line()))
        self.assertFalse(w._nav_quiet(SimpleNamespace(lease=SimpleNamespace(scope='flight_guidance'))))
        self.assertEqual(w.spoken, ['Search'])  # nothing after every letter
        w.type(0x08, 0x08, 'X', 0x0D)
        w.tick(0.5)
        self.assertEqual((w.spoken, w.provider.panel.title), (['Search', 'Nothing found for plx'], None))
        w.type(0x08)
        self.assertEqual(w._nav_search.text, 'pl')

    def test_goes_there_and_gives_the_keys_back(self):
        w = self.w
        w.type('F', 'P', 'L', 'A', 'C', 'E', 0x20, '8', '7')
        w.tick(0.5)
        self.assertEqual(w.spoken[-1], 'Place 87, 1 of 1')
        w.type(0x0D)
        w.tick(1.5)
        self.assertEqual((w.spoken[-1], w.provider.panel.title), ('Place 87', 'Place 87'))
        self.assertFalse(w._nav_quiet(self.menu_line()))
        self.assertIsNone(w.dashboard_gate.status()['search'])

    def test_a_key_pressed_right_after_enter_still_stops_it(self):
        w = self.w
        w.type('F', 'P', 'L')
        for vk in (0x0D, 0x1B):
            for down in (True, False):
                w.dashboard_gate.handle_key(vk, down, live_modifiers=(False,) * 3)
        w.tick(0.3)
        self.assertEqual((w.spoken[-1], w.provider.panel.presses, w.dashboard_gate.status()['search']), ('Search cancelled', [], None))

    def test_stays_open_while_another_window_is_in_front(self):
        w = self.w
        w.type('F', 'P', 'L')
        w.front = False
        w.tick(0.5)
        w.front = True
        w.tick()
        self.assertEqual(w.spoken, ['Search', 'Search still open, pl'])

    def test_ends_when_the_panel_closes(self):
        w = self.w
        w.type('F', 'P')
        w.gui = 0
        w.tick()
        self.assertEqual((w.spoken[-1], w.dashboard_gate.status()['search'], w._nav_muted), ('Search closed', 'closing', False))

    def test_escape_and_ctrl_f_in_one_round_open_a_new_search(self):
        w = self.w
        w.type('F', 'P')
        w.type(0x1B, 'F', 'Q')
        self.assertEqual((w._nav_search.text, w.dashboard_gate.status()['search']), ('q', 'typing'))
        w.type('F', 0x1B)
        self.assertEqual((w._nav_search, w.dashboard_gate.status()['search'], w._nav_muted), (None, None, False))

    def test_a_lost_command_gives_the_keyboard_back(self):
        w = self.w
        w.dashboard_gate.handle_key(ord('F'), True, live_modifiers=(False, True, False))
        w.dashboard_gate.commands.get()
        w.tick()
        self.assertIsNone(w.dashboard_gate.status()['search'])

    def test_not_on_other_tabs(self):
        w = self.w
        w.provider.focus = SimpleNamespace(control_class='components.itemRenderers::TargetListRow')
        w.tick(0.15)
        w.type('F')
        self.assertEqual(w.spoken, [])


if __name__ == '__main__':
    unittest.main()
