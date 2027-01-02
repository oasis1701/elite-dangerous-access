"""The prompt in the middle of the cockpit display is spoken in the game's own words."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access.runtime.drive_prompt import DrivePromptMixin


class _Ship(DrivePromptMixin):
    def __init__(self):
        self.now, self.spoken, self.shown, self.readable, self.waiting = 100.0, [], None, True, False
        self.on_foot = self.label = None
        self.engine = SimpleNamespace(make_message=lambda text, *_a, **_k: text)
        self.controller = SimpleNamespace(verbosity='normal')
        self.provider = SimpleNamespace(latest_ship_computer_snapshot=lambda max_age_s: (
            SimpleNamespace(drive_prompt=self.shown, foot_prompt=self.on_foot, foot_label=self.label) if self.readable else None))

    def _is_in_game_cockpit(self):
        return True

    def _read_valid_state(self, state_id):
        return {'flight.supercruise': True, 'flight.supercruise_assist': False}.get(state_id)

    def _latest_ship_state_snapshot(self):
        return SimpleNamespace(assist=SimpleNamespace(supercruise_assist_target=7 if self.waiting else -1))

    def deliver(self, messages):
        self.spoken += messages

    def see(self, prompt, seconds):
        self.shown, self.spoken = prompt, []
        for _ in range(round(seconds * 10)):
            self.now += 0.1
            self._poll_drive_prompt(self.now)
        return self.spoken


class DrivePromptTests(unittest.TestCase):
    def test_the_words_of_the_game_once(self):
        ship = _Ship()
        for prompt in ('Throttle up to engage', 'Waiting in queue', 'Slow down for auto dock', 'A prompt nobody has seen yet'):
            self.assertEqual(ship.see(prompt, 20), [prompt])

    def test_what_is_gone_at_once_is_not_said(self):
        ship = _Ship()
        self.assertEqual(ship.see('Waiting in queue', 0.8) + ship.see('Auto launch in progress', 5), [])

    def test_a_short_gap_does_not_repeat_it_but_a_long_one_does(self):
        ship = _Ship()
        ship.see('Waiting in queue', 5)
        ship.see('Auto launch in progress', 1)
        self.assertEqual(ship.see('Waiting in queue', 5), [])
        ship.see(None, 5)
        self.assertEqual(ship.see('Waiting in queue', 5), ['Waiting in queue'])

    def test_on_foot_the_key_is_said_without_brackets(self):
        ship = _Ship()
        ship.on_foot = 'Sidewinder, Press [E] to Board Ship'
        self.assertEqual(ship.see(None, 10), ['Sidewinder, Press E to Board Ship'])
        ship.on_foot = None
        self.assertEqual(ship.see(None, 5), [])
        ship.on_foot = 'Sidewinder, Press [E] to Board Ship'
        self.assertEqual(ship.see(None, 5), ['Sidewinder, Press E to Board Ship'])

    def test_the_label_beside_a_thing_is_said_too(self):
        ship = _Ship()
        ship.label = 'Express Lift, Interact, [E]'
        self.assertEqual(ship.see(None, 10), ['Express Lift, Interact, E'])
        ship.on_foot = 'Sidewinder, Press [E] to Board Ship'
        self.assertEqual(ship.see(None, 10), ['Sidewinder, Press E to Board Ship'])

    def test_a_label_is_said_at_once_and_whenever_the_look_comes_back_to_it(self):
        ship = _Ship()
        said = []
        for label, seconds in (('Express Lift, Interact, [E]', 0.5), (None, 1.3), ('Express Lift, Interact, [E]', 0.5), (None, 0.5), ('Express Lift, Interact, [E]', 0.5),
                               ('Terminal, Interact, [E]', 0.5)):
            ship.label = label
            said.append(ship.see(None, seconds))
        lift = ['Express Lift, Interact, E']
        self.assertEqual(said, [lift, [], lift, [], [], ['Terminal, Interact, E']])

    def test_what_the_mod_already_says_is_left_out(self):
        ship = _Ship()
        for prompt in ('Charging', 'Supercruise assist active', 'Auto dock in progress', 'Auto launch in progress', 'Align with escape vector'):
            self.assertEqual(ship.see(prompt, 5), [])
        ship.waiting = True
        self.assertEqual(ship.see('Align with target destination', 5), [])
        ship.waiting = False  # lining up for a jump has no other line
        self.assertEqual(ship.see('Align with target destination', 5), ['Align with target destination'])

    def test_another_window_in_front_is_no_news(self):
        ship = _Ship()
        ship.see('Waiting in queue', 5)
        ship.readable = False
        ship.see(None, 30)
        ship.readable = True
        self.assertEqual(ship.see('Waiting in queue', 5), [])

    def test_quiet_mode(self):
        ship = _Ship()
        ship.controller.verbosity = 'quiet'
        self.assertEqual(ship.see('Waiting in queue', 5), [])


if __name__ == '__main__':
    unittest.main()
