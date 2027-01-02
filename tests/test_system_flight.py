"""Moving the pointer of the System Map, on a made-up map that pulls the pointer back like the game's."""
from __future__ import annotations

import math
import random
from types import SimpleNamespace
import unittest

from elite_access.i18n import use_language
from elite_access.system_flight import Goal, LATE_S, SystemFlight

# AY Indi on 2026-12-30: key, across, down, and how near the pointer has to be.
PLACES = {1: (0, .93, .35), 2: (1.34, .93, .15), 3: (1.91, .93, .12), 4: (2.26, .93, .15), 5: (2.26, .59, .12), 6: (2.61, .93, .12), 7: (2.96, .93, .15),
          8: (2.96, .58, .12), 9: (2.96, .23, .12), 10: (3.54, .93, .12), 11: (0, -1.11, .3), 12: (1.13, 0, .15), 13: (1.13, -.37, .12)}
KEYS = {'left': ('Key_A', ()), 'right': ('Key_D', ()), 'forward': ('Key_W', ()), 'backward': ('Key_S', ()), 'up': ('Key_R', ()), 'down': ('Key_F', ()),
        'in': ('Key_Z', ()), 'out': ('Key_X', ()), 'back': ('Key_Backspace', ())}
MOVES = {'Key_D': (1, 0), 'Key_A': (-1, 0), 'Key_W': (0, 1), 'Key_S': (0, -1)}


class Map:
    """The clock runs only while somebody waits or a key is down."""

    def __init__(self, x: float = 0.0, y: float = .93, speed: float = 4.0, late: float = 0.06) -> None:
        self.x, self.y, self.speed, self.late, self.now, self.v = x, y, speed, late, 0.0, [0.0, 0.0]
        self.key: str | None = None
        self.seen = [(0.0, x, y, next((k for k, (px, py, r) in PLACES.items() if math.dist((x, y), (px, py)) < r), 0))]
        self.pressed: list[str] = []
        self.open, self.human, self.menu, self.stuck = True, (False, 0), False, False
        self.at_time: list[tuple[float, object]] = []
        self.let_go: float | None = None
        self.layers, self.panel, self.slow = 0, True, 0.05

    def step(self) -> None:
        dt = 0.01
        want = [w * self.speed for w in MOVES[self.key]] if self.key in MOVES else [0.0, 0.0]
        if self.key in ('Key_Z', 'Key_X'):
            self.zoom = min(22.0, max(1.3, self.zoom * (0.97 if self.key == 'Key_Z' else 1.03)))
        self.v = [v + (w - v) * min(1.0, dt * 8) for v, w in zip(self.v, want)]
        if not self.stuck:
            self.x, self.y = self.x + self.v[0] * dt, self.y + self.v[1] * dt
        near = next((k for k, (px, py, r) in PLACES.items() if math.dist((self.x, self.y), (px, py)) < r), 0)
        if near and not self.key:
            self.x += (PLACES[near][0] - self.x) * dt * 3
            self.y += (PLACES[near][1] - self.y) * dt * 3
        self.now += dt
        self.seen.append((self.now, self.x, self.y, near))
        for due, act in list(self.at_time):
            if self.now >= due:
                self.at_time.remove((due, act))
                act()

    def look(self):
        if not self.open:
            return None
        t, x, y, near = next((s for s in reversed(self.seen) if s[0] <= self.now - self.late), self.seen[0])
        return SimpleNamespace(pointer=(x, y), under=near, captured_mono=t, system=1, around=0, face=(0.0, 0.0))

    def sleep(self, seconds: float) -> None:
        for _ in range(max(1, round(seconds / 0.01))):
            self.step()

    def press(self, key, modifiers, seconds, until) -> bool:
        self.pressed.append(key)
        if key == 'Key_Backspace':
            self.layers -= 1
            self.at_time.append((self.now + self.slow, lambda left=self.layers: setattr(self, 'menu', left > 0)))
            return True
        self.key, end = key, self.now + seconds
        while self.now < end and not until():
            self.step()
        self.key, self.let_go = None, self.now
        return True

    def flight(self) -> SystemFlight:
        return SystemFlight(look=self.look, may_press=lambda: self.open, menu=lambda: self.menu, in_panel=lambda: self.menu and self.panel, on_map=lambda: self.open, press=self.press,
                            human=lambda: self.human, clock=lambda: self.now, sleep=self.sleep)

    def go(self, key: int) -> str:
        return self.flight().run(Goal(key, f'Place {key}', PLACES[key][0], PLACES[key][1]), KEYS)


class Globe(Map):
    """The same map with the view around planet 7. There the keys turn the camera, and the game picks what is within 8 degrees."""

    SITES = {101: (-1.89, -.23), 102: (2.51, .09), 103: (2.6, -.59), 104: (-2.83, .92), 105: (-1.33, 1.27), 106: (-2.62, .5), 107: (-.89, -.05), 108: (1.68, 1.15)}
    PLANET = SimpleNamespace(key=7, name='Place 7', x=2.96, y=.93)

    def __init__(self, *args, **more) -> None:
        super().__init__(*args, **more)
        self.zoom, self.around, self.face, self.turning, self.faces = 22.0, 0, [0.0, .08], [0.0, 0.0], []
        self.no_zoom = False

    def step(self) -> None:
        if self.no_zoom:
            self.zoom = 22.0
        if self.around:
            want = [w * 1.15 for w in MOVES[self.key]] if self.key in MOVES else [0.0, 0.0]
            self.turning = [v + (w - v) * .06 for v, w in zip(self.turning, want)]
            self.face = [(self.face[0] + self.turning[0] * .01 + math.pi) % (2 * math.pi) - math.pi, max(-1.48, min(1.48, self.face[1] + self.turning[1] * .01))]
            stuck, self.stuck = self.stuck, True
            super().step()
            self.stuck = stuck
            if self.zoom > 5:
                self.around = 0
        else:
            super().step()
            if self.zoom < 5 and self.seen[-1][3]:
                self.around, self.face = self.seen[-1][3], [0.0, .08]
        self.faces.append((self.now, self.around, tuple(self.face)))

    def picked(self, face) -> int:
        def way(f): return math.sin(f[0]) * math.cos(f[1]), math.cos(f[0]) * math.cos(f[1]), math.sin(f[1])
        best = max((sum(a * b for a, b in zip(way(face), way(f))), k) for k, f in self.SITES.items())
        return best[1] if best[0] > .99 else 0

    def look(self):
        seen = super().look()
        if seen is None:
            return None
        _t, around, face = next((f for f in reversed(self.faces) if f[0] <= self.now - self.late), (0, 0, (0.0, 0.0)))
        return SimpleNamespace(**{**seen.__dict__, 'around': around, 'face': face, 'under': self.picked(face) if around else seen.under})

    def go(self, key: int) -> str:
        if key in self.SITES:
            return self.flight().run(Goal(key, f'Site {key}', face=self.SITES[key], planet=self.PLANET), KEYS)
        return super().go(key)


class SystemFlightTests(unittest.TestCase):
    def setUp(self) -> None:
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)

    def test_it_reaches_every_place_from_anywhere_at_any_speed(self) -> None:
        dice = random.Random(3)
        for run in range(260):
            game = Map(dice.uniform(-.8, 3.6), dice.uniform(-1.7, 1.7), dice.choice((1.0, 2.0, 4.0, 6.0)), dice.choice((0.03, 0.06, 0.12)))
            key = 1 + run % 13
            self.assertEqual(game.go(key), f'Place {key}, tap Space to open it, hold Space to plot', (run, key, game.speed, game.late))
            self.assertLess(game.now, 12.0)
            self.assertLessEqual(set(game.pressed), set(MOVES))

    def test_a_place_that_is_under_the_pointer_needs_no_key(self) -> None:
        game = Map()
        self.assertTrue(game.go(1).startswith('Place 1'))
        self.assertEqual(game.pressed, [])

    def test_the_key_goes_up_when_the_map_closes(self) -> None:
        game = Map()
        game.at_time.append((0.6, lambda: setattr(game, 'open', False)))
        self.assertIn('Did not reach Place 10', game.go(10))
        self.assertLess(game.let_go, 0.63)
        self.assertEqual(len(game.pressed), 1)

    def test_the_key_goes_up_when_the_readings_stop(self) -> None:
        game = Map()
        game.at_time.append((0.6, lambda: setattr(game, 'late', 1e6)))
        self.assertIn('the map can not be read', game.go(10))
        self.assertLess(game.let_go, 0.6 + LATE_S + 0.1)

    def test_any_key_from_the_player_ends_it(self) -> None:
        game = Map()
        game.at_time.append((0.6, lambda: setattr(game, 'human', (False, 5))))
        self.assertEqual(game.go(10), 'Did not reach Place 10, cancelled')
        self.assertLess(game.let_go, 0.63)

    def test_it_leaves_the_buttons_of_a_panel_first(self) -> None:
        for layers in (1, 2):
            game = Map()
            game.menu, game.layers = True, layers
            self.assertTrue(game.go(10).startswith('Place 10, tap Space'))
            self.assertEqual(game.pressed[:layers + 1], ['Key_Backspace'] * layers + ['Key_D'])

    def test_a_slow_game_gets_no_second_key_that_would_close_the_map(self) -> None:
        game = Map()
        game.menu, game.layers, game.slow = True, 1, 0.8
        self.assertTrue(game.go(10).startswith('Place 10, tap Space'))
        self.assertEqual(game.pressed.count('Key_Backspace'), 1)

    def test_a_panel_that_stays_is_said_with_the_way_out(self) -> None:
        game = Map()
        game.menu, game.layers = True, 9
        self.assertEqual(game.go(10), 'Did not reach Place 10, a menu has the focus. Backspace leads back to the map')
        self.assertEqual(game.pressed, ['Key_Backspace'] * 3)

    def test_in_another_menu_nothing_is_pressed(self) -> None:
        game = Map()
        game.menu, game.panel = True, False
        self.assertEqual(game.go(10), 'Not going to Place 10, a menu has the focus. Backspace leads back to the map')
        self.assertEqual(game.pressed, [])

    def test_a_pointer_that_does_not_move_ends_it(self) -> None:
        game = Map()
        game.stuck = True
        self.assertEqual(game.go(10), 'Did not reach Place 10, the pointer does not move')
        self.assertLessEqual(len(game.pressed), 4)

    def test_it_reaches_every_settlement_and_leaves_the_planet_again(self) -> None:
        dice = random.Random(5)
        for run in range(40):
            game = Globe(dice.uniform(-.8, 3.6), dice.uniform(-1.7, 1.7), dice.choice((2.0, 4.0)), dice.choice((0.03, 0.06, 0.12)))
            for key in (101 + run % 8, 101 + (run + 3) % 8, 9):  # one after the other on the same planet, then a station
                began, kind = game.now, 'Site' if key > 100 else 'Place'
                self.assertEqual(game.go(key), f'{kind} {key}, tap Space to open it, hold Space to plot', (run, key, game.speed, game.late))
                self.assertLess(game.now - began, 20.0)
            self.assertEqual(game.around, 0)
            self.assertLessEqual(set(game.pressed), {*MOVES, 'Key_Z', 'Key_X'})

    def test_two_places_that_are_too_close_together(self) -> None:
        game = Globe(2.96, .93)
        game.SITES = {**Globe.SITES, 109: (2.51, .09)}
        self.assertEqual(sorted(('too close' in game.go(102), 'too close' in game.go(109))), [False, True])
        self.assertLess(game.now, 30.0)

    def test_a_map_that_does_not_zoom_ends_it(self) -> None:
        game = Globe(2.96, .93)
        game.no_zoom = True
        self.assertEqual(game.go(102), 'Did not reach Site 102, the map does not zoom')

    def test_a_view_that_leaves_the_planet_ends_it(self) -> None:
        game = Globe(2.96, .93)

        def leave():
            game.zoom, game.around = 22.0, 0
        game.at_time.append((4.0, leave))
        self.assertEqual(game.go(101), 'Did not reach Site 101, the view left the planet')
        self.assertLess(game.now, 5.0)

    def test_zooming_in_on_something_else_is_said(self) -> None:
        game = Globe(2.96, .93)
        game.at_time.append((0.5, lambda: setattr(game, 'around', 9)))
        game.zoom = 4.9
        self.assertEqual(game.go(101), 'Not going to Site 101, the map zoomed in on something else')
        self.assertLess(game.now, 5.0)

    def test_a_key_that_can_not_be_pressed_is_said_before_the_trip(self) -> None:
        game = Globe(0.0, .93)
        text = game.flight().run(Goal(101, 'Site 101', face=(-1.89, -.23), planet=game.PLANET), {**KEYS, 'in': None})
        self.assertEqual((text, game.pressed), ('Not going to Site 101, a key that moves the map has no keyboard binding', []))

        def refuse(*_args):
            raise ValueError
        game.press = refuse
        self.assertIn('the mod can not press the key', game.go(101))

    def test_the_player_ends_the_turning(self) -> None:
        game = Globe(2.96, .93)
        game.at_time.append((4.0, lambda: setattr(game, 'human', (False, 5))))
        self.assertEqual(game.go(101), 'Did not reach Site 101, cancelled')
        self.assertLess(game.let_go, 4.03)

    def test_a_missing_key_is_said(self) -> None:
        game = Map()
        text = game.flight().run(Goal(10, 'Place 10', 3.54, .93), {**KEYS, 'right': None})
        self.assertIn('no keyboard binding', text)


if __name__ == '__main__':
    unittest.main()
