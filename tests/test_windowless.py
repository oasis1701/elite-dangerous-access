"""Running the mod without a window: when it speaks, when it ends, and how one copy takes over from another."""
from __future__ import annotations

from types import SimpleNamespace
import os
import threading
import unittest
from unittest.mock import Mock
import uuid

from elite_access import i18n, windowless
from elite_access.single_copy import SingleInstanceMutex, StopSignal, ask_windowless_to_stop, take_over


def _snap(phase, *, game=True, error=None):
    return SimpleNamespace(phase=phase, game_detected=game, last_error=error)


class RunTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.get_language_setting())
        i18n.set_language('en')

    def _run(self, snaps, *, launcher_open=lambda: False, limit=100):
        """Give the snapshots one per half second, the last one for ever. Returns what was spoken and the time it ended."""
        clock = [0.0]
        left = list(snaps)
        controller = Mock()
        controller.snapshot.side_effect = lambda: left.pop(0) if len(left) > 1 else left[0]

        def wait(seconds):
            clock[0] += seconds
            return clock[0] > limit

        windowless.run(controller, wait, find=lambda _name: [{'pid': 1}] if launcher_open() else [], clock=lambda: clock[0])
        controller.start.assert_called_once_with()
        controller.start_or_resume.assert_called_once_with()
        return [call.args[0] for call in controller._speak_notice.call_args_list], clock[0]

    def test_waits_for_a_game_that_is_not_open_yet_and_says_so_once(self):
        spoken, ended = self._run([_snap('idle', game=False), _snap('waiting_for_game', game=False)])
        self.assertEqual(spoken, ['Elite Dangerous Access is waiting for the game.'])
        self.assertGreater(ended, 100)

    def test_ends_ten_seconds_after_the_game_and_the_launcher_are_closed(self):
        spoken, ended = self._run([_snap('idle'), _snap('connected'), _snap('waiting_for_game')])
        self.assertEqual(spoken, [])
        self.assertEqual(ended, 11.0)

    def test_stays_while_the_launcher_of_the_game_is_open(self):
        _, ended = self._run([_snap('idle'), _snap('connected'), _snap('waiting_for_game')], launcher_open=lambda: True)
        self.assertGreater(ended, 100)

    def test_ends_after_the_emergency_stop(self):
        spoken, ended = self._run([_snap('idle'), _snap('connected'), _snap('paused')])
        self.assertEqual((spoken, ended), ([], 1.0))

    def test_speaks_an_error_once_also_when_the_mod_ends_with_it(self):
        spoken, ended = self._run([_snap('idle'), _snap('error', error='F12 is taken'), _snap('paused', error='F12 is taken')])
        self.assertEqual(spoken, ['Elite Dangerous Access error: F12 is taken'])
        self.assertEqual(ended, 1.0)


@unittest.skipUnless(os.name == 'nt', 'needs Windows')
class SingleCopyTests(unittest.TestCase):
    def setUp(self):
        self.mutex_name, self.event_name = (f'Local\\EliteAccessTest{uuid.uuid4().hex}' for _ in range(2))

    def test_nobody_listens(self):
        self.assertFalse(ask_windowless_to_stop(self.event_name))

    def test_a_new_copy_waits_until_the_old_one_has_ended(self):
        old = SingleInstanceMutex(self.mutex_name)
        self.assertTrue(old.acquire())
        signal = StopSignal(self.event_name)
        self.assertFalse(signal.wait(0))
        thread = threading.Thread(target=lambda: signal.wait(5) and old.release())
        thread.start()
        new = SingleInstanceMutex(self.mutex_name)
        self.addCleanup(new.release)
        self.assertTrue(take_over(new, lambda: ask_windowless_to_stop(self.event_name), timeout=5))
        thread.join()

    def test_gives_up_when_the_old_copy_does_not_end(self):
        old = SingleInstanceMutex(self.mutex_name)
        self.assertTrue(old.acquire())
        self.addCleanup(old.release)
        self.assertFalse(take_over(SingleInstanceMutex(self.mutex_name), timeout=0.3))


if __name__ == '__main__':
    unittest.main()
