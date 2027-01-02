"""Reading where the player is on foot, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import math
import unittest
from unittest import mock

from elite_access.foot.walk import GATE, LIFT, LOBBY, SHIP
from native.foot_reader import BUILD, KNOWN_FOOT_PLACES_BY_BUILD, FootReader
from test_surroundings import BASE, Memory

KNOWN = KNOWN_FOOT_PLACES_BY_BUILD[BUILD]
ME, VISITOR, OTHER = 0x910000, 0x920000, 0x930000
VOLUME, HATCH = 0x940000, 0x948000
GATE_AT, LOBBY_AT, DOOR, FAR_DOOR, UPSTAIRS = 0x950000, 0x958000, 0x960000, 0x968000, 0x970000
OWN, EYES, BODIES, FIXED, BUTTONS, NAMES, TEXTS = 0x300000, 0x310000, 0x330000, 0x350000, 0x370000, 0x380000, 0x3A0000
RIGHT, UP, AHEAD = (-0.5, -math.sqrt(3) / 2, 0.0), (math.sqrt(3) / 2, -0.5, 0.0), (0.0, 0.0, 1.0)


class Hangar(Memory):
    def __init__(self, own=(ME,)):
        super().__init__()
        self.components(KNOWN['own'], OWN, own)
        self.components(KNOWN['eyes'], EYES, [VISITOR, ME, OTHER])
        self.moving = [VOLUME, VISITOR, ME]
        self.components(KNOWN['axes'], BODIES, self.moving)
        self.fixed = [GATE_AT, LOBBY_AT, DOOR, FAR_DOOR, UPSTAIRS]
        self.components(KNOWN['places'], FIXED, self.fixed)
        self.components(KNOWN['lifts'], BUTTONS, [DOOR, FAR_DOOR, UPSTAIRS])
        named = {VOLUME: 'shipboardingvolume_small', GATE_AT: 'HangarLobbyGate', LOBBY_AT: 'hangarlobby', DOOR: 'turboliftdoor', ME: 'flightsuit'}
        self.components(KNOWN['symbols'], NAMES, list(named))
        self.add(TEXTS, 0x4000)
        for i, text in enumerate(named.values()):
            thing, letters = TEXTS + i * 0x200, TEXTS + i * 0x200 + 0x100
            self.put(NAMES + 0x80 + i * KNOWN['symbols'][1] + 0x70, '<Q', thing)
            self.put(thing + 8, '<Q', letters)
            self.put(letters, '<Q', len(text) + 1)
            self.put(letters + 0x14, f'<{len(text)}s', text.encode())
        self.stand((0.0, 0.0, 5.0))
        self.look(RIGHT)
        self.tilt(0.0)
        for owner, place in ((GATE_AT, (0.0, 0.0, 29.5)), (LOBBY_AT, (0.0, 0.0, 35.5)), (DOOR, (0.7, -2.7, 61.0)), (FAR_DOOR, (0.0, 0.0, 444.0)),
                             (UPSTAIRS, tuple(12.0 * u for u in UP))):
            self.put(FIXED + 0x80 + self.fixed.index(owner) * KNOWN['places'][1] + KNOWN['place_at'], '<3f', *place)

    def body(self, owner):
        return BODIES + 0x80 + self.moving.index(owner) * KNOWN['axes'][1]

    def stand(self, place, up=UP):
        self.put(self.body(ME) + KNOWN['roof'], '<3f', *up)
        self.put(self.body(ME) + KNOWN['feet'], '<3f', *place)

    def tilt(self, degrees):
        a = math.radians(degrees)
        self.put(EYES + 0x80 + KNOWN['eyes'][1] + KNOWN['look'], '<3f', *(math.sin(a) * u + math.cos(a) * z for u, z in zip(UP, AHEAD)))

    def look(self, side):
        self.put(EYES + 0x80 + KNOWN['eyes'][1] + KNOWN['side'], '<3f', *side)


class PoseTests(unittest.TestCase):
    def test_the_player_and_not_a_visitor(self):
        pose = FootReader().read(Hangar(), BUILD).pose
        self.assertEqual((pose.entity, pose.position), (ME, (0.0, 0.0, 5.0)))
        for found, wanted in ((pose.up, UP), (pose.ahead, AHEAD)):
            self.assertLess(math.dist(found, wanted), 1e-5)

    def test_how_far_up_the_player_looks(self):
        for degrees in (-62.0, 0.0, 35.0):
            hangar = Hangar()
            hangar.tilt(degrees)
            pose = FootReader().read(hangar, BUILD).pose
            self.assertAlmostEqual(pose.looks_up_deg, degrees, 2)
            self.assertLess(math.dist(pose.ahead, AHEAD), 1e-5)

    def test_nothing_when_nobody_or_two_could_be_the_player(self):
        for own in ((), (ME, OTHER), (0x990000,)):
            self.assertIsNone(FootReader().read(Hangar(own), BUILD), own)

    def test_nothing_on_another_version(self):
        self.assertIsNone(FootReader().read(Hangar(), 'f' * 64))
        self.assertIsNone(FootReader().read(Hangar(), None))

    def test_nonsense_is_no_reading(self):
        for spoil in (lambda h: h.look((0.0, 0.0, 0.0)), lambda h: h.look(UP), lambda h: h.stand((0.0, 0.0, 5.0), up=(3.0, 0.0, 0.0)),
                      lambda h: h.stand((math.nan, 0.0, 0.0))):
            hangar = Hangar()
            spoil(hangar)
            self.assertIsNone(FootReader().read(hangar, BUILD))


class ThingTests(unittest.TestCase):
    def test_what_stands_around(self):
        found = {(t.kind, t.entity) for t in FootReader().read(Hangar(), BUILD).things}
        self.assertEqual(found, {(SHIP, VOLUME), (GATE, GATE_AT), (LOBBY, LOBBY_AT), (LIFT, DOOR)})

    def test_they_are_read_again_after_a_while_and_kept_until_then(self):
        hangar, reader = Hangar(), FootReader()
        with mock.patch('native.foot_reader.time.monotonic', side_effect=lambda: clock[0]):
            clock = [100.0]
            self.assertEqual(len(reader.read(hangar, BUILD).things), 4)
            self.moved(hangar)
            clock[0] = 101.0
            self.assertEqual(self.gate(reader.read(hangar, BUILD)), 29.5)
            clock[0] = 102.5
            self.assertEqual(self.gate(reader.read(hangar, BUILD)), 28.0)

    def test_the_old_ones_stay_when_they_can_not_be_read(self):
        hangar, reader = Hangar(), FootReader()
        reader.read(hangar, BUILD)
        reader._things_at = -math.inf
        with mock.patch('native.foot_reader.symbols_of', side_effect=ValueError):
            self.assertEqual(len(reader.read(hangar, BUILD).things), 4)

    def test_another_player_starts_afresh(self):
        hangar, reader = Hangar(), FootReader()
        reader.read(hangar, BUILD)
        self.moved(hangar)
        reader._last = (OTHER, reader._last[1])
        self.assertEqual(self.gate(reader.read(hangar, BUILD)), 28.0)

    @staticmethod
    def moved(hangar):
        hangar.put(FIXED + 0x80 + KNOWN['place_at'], '<3f', 0.0, 0.0, 28.0)

    @staticmethod
    def gate(reading):
        return next(t.place[2] for t in reading.things if t.kind == GATE)


if __name__ == '__main__':
    unittest.main()
