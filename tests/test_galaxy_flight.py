"""Moving the Galaxy Map to a star, against a stand-in for the map."""
from __future__ import annotations

import math
import unittest
from types import SimpleNamespace

from elite_access.galaxy_flight import ACTIONS, GalaxyFlight, map_keys, way_to

KEYS = {way: (way, ()) for way in ACTIONS}
STAR = SimpleNamespace(star_system='Sin', system_address=7, star_pos=(12.0, -9.0, 15.0))


class Map:
    """Holds a place that the keys move, turned by ``yaw``. The nearest star within ``catch`` is under the centre."""

    def __init__(self, yaw=30.0, speed=12.0, catch=5.0, stars=((7, STAR.star_pos),), glide=0.0):
        self.at, self.yaw, self.speed, self.catch, self.stars, self.glide = [0.0, 0.0, 0.0], yaw, speed, catch, stars, glide
        self.now, self.human, self.menu, self.typing, self.presses, self.left, self.meddle = 0.0, (False, 5), False, False, [], None, 0

        self.open, self.event = True, None  # ``event`` happens 0.02 seconds into a press

    def camera(self):
        self.now += 0.02
        if self.left:
            self.move(self.left[0], self.left[1] / 2)
            self.left = (self.left[0], self.left[1] / 2) if self.left[1] > 0.02 else None
        near = min(((math.dist(p, self.at), a) for a, p in self.stars), default=(9e9, 0))
        return SimpleNamespace(pivot_pos=tuple(self.at), yaw_deg=self.yaw, zoom=30.0, hovered_system_address=near[1] if near[0] <= self.catch else None)

    def move(self, way, far):
        s, c = math.sin(math.radians(self.yaw)), math.cos(math.radians(self.yaw))
        x, y, z = {'forward': (s, 0, c), 'backward': (-s, 0, -c), 'right': (c, 0, -s), 'left': (-c, 0, s), 'up': (0, 1, 0), 'down': (0, -1, 0)}[way]
        self.at = [self.at[0] + x * far, self.at[1] + y * far, self.at[2] + z * far]

    def press(self, key, _modifiers, seconds, until):
        assert not self.typing and not until()
        self.presses.append(key)
        if self.event:
            self.event()
            seconds = 0.02 if until() else seconds
        self.held = seconds
        self.now += seconds
        self.move(key, self.speed * seconds)
        self.left = (key, self.glide) if self.glide else None
        if self.meddle == len(self.presses):
            self.human = (False, 99)
        return True

    def sleep(self, seconds):
        self.now += seconds

    def go(self, star=STAR, keys=KEYS):
        self.flight = GalaxyFlight(camera=self.camera, may_press=lambda: not self.typing, menu=lambda: self.menu, on_map=lambda: self.open,
                                   press=self.press, human=lambda: self.human, clock=lambda: self.now, sleep=self.sleep)
        return self.flight.run(star, keys)


class Flight(unittest.TestCase):
    def test_gets_there_however_the_map_is_turned(self):
        for yaw in (0.0, 30.0, 137.0, -90.0):
            for speed in (2.0, 12.0, 60.0):
                with self.subTest(yaw=yaw, speed=speed):
                    self.assertEqual(Map(yaw, speed).go(), 'Sin, press Space to open it')

    def test_gets_past_a_neighbour_that_the_game_catches_first(self):
        game = Map(stars=((7, STAR.star_pos), (8, (11.0, -8.5, 14.5)), (9, (12.5, -9.0, 15.5))))
        self.assertEqual(game.go(), 'Sin, press Space to open it')

    def test_gets_there_when_the_map_glides_on(self):
        self.assertEqual(Map(glide=0.6, catch=1.0).go(), 'Sin, press Space to open it')

    def test_presses_nothing_when_the_star_is_there_already(self):
        game = Map()
        game.at = list(STAR.star_pos)
        self.assertEqual((game.go(), game.presses), ('Sin, press Space to open it', []))

    def test_never_presses_a_key_while_somebody_types(self):
        game = Map()
        game.typing = True
        self.assertEqual((game.go(), game.presses), ('Not going to Sin, you are typing or another window is open', []))

    def test_does_not_offer_space_while_a_menu_has_the_focus(self):
        game = Map()
        game.menu = True
        self.assertEqual(game.go(), 'Sin is under the centre, but a menu has the focus')

    def test_a_key_from_the_player_ends_it(self):
        game = Map()
        game.meddle = 2
        self.assertTrue(game.go().startswith('Did not reach Sin, cancelled, '))
        self.assertEqual(len(game.presses), 2)

    def test_lets_go_of_the_key_at_once_when_the_player_acts_or_the_map_closes(self):
        for happens in ({'human': (True, 6)}, {'human': (False, 99)}, {'open': False, 'typing': True}):
            with self.subTest(happens):
                game = Map()
                game.event = lambda: vars(game).update(happens)
                self.assertTrue(game.go().startswith('Did not reach Sin, '))
                self.assertEqual((len(game.presses), game.held), (1, 0.02))

    def test_a_star_far_away_takes_its_time_and_says_how_far_it_still_is(self):
        far = SimpleNamespace(star_system='Far', system_address=7, star_pos=(-90.0, -90.0, -260.0))
        game = Map(stars=((7, far.star_pos), (8, (0.0, 0.0, -100.0))))
        self.assertEqual(game.go(far), 'Far, press Space to open it')
        self.assertGreater(game.now, 30.0)
        self.assertRegex(game.flight.take_result(), r'^\d+ light years left$')

    def test_gives_up_when_it_comes_no_nearer(self):
        game = Map()
        game.camera = lambda real=game.camera: (setattr(game, 'at', [0.0, 0.0, 0.0]) if len(game.presses) % 2 == 0 else None, real())[1]
        self.assertTrue(game.go().startswith('Did not reach Sin, '))

    def test_says_what_went_wrong(self):
        self.assertTrue(Map(speed=0.0).go().startswith('Did not reach Sin, the map does not move, '))
        self.assertTrue(Map(stars=()).go().startswith('Did not reach Sin, the game does not catch the star, '))
        self.assertTrue(Map().go(keys=dict.fromkeys(ACTIONS)).startswith('Did not reach Sin, a key that moves the map has no keyboard binding'))
        game = Map()
        game.camera = lambda: None
        self.assertEqual(game.go(), 'Not going to Sin, the map can not be read')

    def test_forward_is_where_the_picture_faces(self):
        # From the owner's flight: W at a yaw of 30 degrees moved the centre by 2.4 to the right and 4.2 toward the centre of the galaxy.
        away = way_to(SimpleNamespace(pivot_pos=(56.1, -26.0, 30.9), yaw_deg=30.0), (58.5, -26.0, 35.1))
        self.assertAlmostEqual(away['forward'], 4.84, places=1)
        self.assertAlmostEqual(away['right'], 0.0, places=1)

    def test_takes_the_keys_from_the_bindings_and_guesses_none(self):
        one = {'CamTranslateForward': [{'device': 'Keyboard', 'key': 'Key_W', 'modifiers': []}]}
        for bindings in ({'actions_by_context': {'general': one}}, {'actions': one}):
            keys = map_keys(bindings)
            self.assertEqual((keys['forward'], keys['left']), (('Key_W', ()), None))
        self.assertIsNone(map_keys(None)['forward'])


if __name__ == '__main__':
    unittest.main()
