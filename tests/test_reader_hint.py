"""The hint that Left Alt and the arrows have more to read, and what the help command says about it."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.accessibility import AccessibilityEngine
from elite_access.assistive_controls import AssistiveController
from elite_access.i18n import use_language
from elite_access.reader_hint import ReaderHint
from elite_access.runtime import hotkeys
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.runtime.speech_delivery import SpeechDeliveryMixin
from elite_access.ui import UIProvider
from native.scaleform.models import UIFocusSnapshot

HINT = 'Left Alt and Down Arrow for details'
A, B = ('Station', ('a',)), ('Station', ('b',))


class HintTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'runtime' / 'hints.json'
        self.hint = ReaderHint(self.path)

    def visit(self, hint, place, start, lines=5):
        """Rest on one thing for three seconds, then leave the screen."""
        said = [hint.offer(place, lines, 0, start + tenth / 10) for tenth in range(30)]
        hint.offer(None, 0, 0, start + 3)
        return [text for text in said if text]

    def test_it_comes_after_a_rest_and_twice_at_most_for_a_screen(self):
        self.assertIsNone(self.hint.offer(A, 5, 0, 10.0))
        self.assertIsNone(self.hint.offer(A, 5, 0, 11.9))
        self.assertEqual(self.hint.offer(A, 5, 0, 12.0), HINT)
        self.assertIsNone(self.hint.offer(A, 5, 0, 20.0))  # once for each visit
        self.hint.offer(None, 0, 0, 21.0)
        self.assertEqual([self.visit(self.hint, A, start) for start in (30, 40)], [[HINT], []])
        self.assertEqual(self.visit(self.hint, ('Shipyard', ()), 50), [HINT])

    def test_a_restart_does_not_start_the_count_over(self):
        self.visit(self.hint, A, 0)
        self.visit(self.hint, A, 10)
        self.assertEqual(self.visit(ReaderHint(self.path), A, 20), [])

    def test_moving_on_or_pressing_a_key_starts_the_rest_again(self):
        self.assertIsNone(self.hint.offer(A, 5, 0, 0.0))
        self.assertIsNone(self.hint.offer(B, 5, 0, 1.5))
        self.assertIsNone(self.hint.offer(B, 5, 0, 3.0))
        self.assertIsNone(self.hint.offer(B, 5, 1, 3.4))
        self.assertIsNone(self.hint.offer(B, 5, 1, 5.0))
        self.assertEqual(self.hint.offer(B, 5, 1, 5.5), HINT)

    def test_using_the_keys_ends_it_for_that_screen(self):
        self.hint.used('Station')
        self.assertEqual(self.visit(self.hint, A, 0), [])
        self.assertEqual(self.visit(self.hint, ('Shipyard', ()), 10), [HINT])

    def test_a_screen_with_nothing_or_one_note_gets_none(self):
        self.assertEqual([self.visit(self.hint, A, 0, lines=n) for n in (0, 1)], [[], []])

    def test_a_broken_file_does_no_harm(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"Station": ', encoding='utf-8')
        self.assertEqual(self.visit(self.hint, A, 0), [HINT])


class Worker(HotkeysMixin, SpeechDeliveryMixin):
    foreground, blocked = True, False

    def _is_game_foreground(self):
        return self.foreground

    def _hotkey_out_of_game_blocked(self):
        return self.blocked


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        worker = self.worker = Worker()
        worker.project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        worker.provider = UIProvider('.', host_check=lambda *a, **k: True)
        worker.provider._current_snapshot = UIFocusSnapshot(
            screen_kind='station_service', root_class='StationMenu2App', screen_label='Starport Services', section_name=None, section_label=None,
            popup_label=None, control_name=None, control_class='x::Button', texts=('Mission Board',), reader_lines=('One', 'Two', 'Three'))
        worker.engine = AccessibilityEngine(live=False)
        worker.controller = AssistiveController(worker.engine, mode='product')
        worker.dashboard_gate = None
        worker.input_observer = SimpleNamespace(gate=SimpleNamespace(keydown_press_seq=lambda: 0))
        self.said = []
        worker.deliver = lambda messages: self.said.extend(m.text for m in messages)
        worker.record = lambda *_args: None

    def rest(self):
        with mock.patch.object(hotkeys.time, 'monotonic') as clock:
            for clock.return_value in (0.0, 1.0, 2.5):
                self.worker._offer_reader_hint(self.worker._sync_line_reader())
        return self.said

    def test_the_hint_is_spoken_on_a_screen_with_lines(self):
        self.assertEqual(self.rest(), [HINT])

    def test_never_in_quiet_mode_the_main_menu_or_another_window(self):
        for set_up in (lambda w: setattr(w.controller, 'verbosity', 'quiet'), lambda w: setattr(w, 'blocked', True), lambda w: setattr(w, 'foreground', False)):
            self.setUp()
            set_up(self.worker)
            self.assertEqual(self.rest(), [])

    def test_reading_a_line_ends_the_hints_there(self):
        self.worker._handle_line_reader_hotkey(1)
        self.assertEqual(self.rest(), ['One'])

    def test_help_says_first_what_the_keys_do_here(self):
        text = self.worker.command_messages('help')[0].text
        self.assertTrue(text.startswith('Left Alt and Down Arrow read 3 lines here, one at a time. Accessibility help.'))
        self.worker.provider._current_snapshot = None
        self.assertTrue(self.worker.command_messages('help')[0].text.startswith('Accessibility help.'))


if __name__ == '__main__':
    unittest.main()
