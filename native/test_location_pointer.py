"""The training's waypoint arrow, in the SRV and in the ship."""
from __future__ import annotations

import math
from types import SimpleNamespace
import unittest
from unittest import mock

from native.scaleform.hud import compass
from native.scaleform.hud.compass_math import PointerWatch, driver_pointer_direction
from native.scaleform.models import UISessionCache

NORTH, EAST, SOUTH = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)


class DirectionTests(unittest.TestCase):
    def test_in_view_it_is_ahead(self):
        self.assertEqual(driver_pointer_direction(90.0, show_pointer=False), ((0.0, 1.0, 0.0), 0.0, False))

    def test_out_of_view_only_the_side_is_known(self):
        for rotation, azimuth in ((90.0, 55.0), (45.0, 55.0), (140.0, 55.0), (270.0, -55.0), (300.0, -55.0), (180.0, 180.0), (200.0, 180.0), (155.0, 180.0)):
            with self.subTest(rotation=rotation):
                vector, found, side_only = driver_pointer_direction(rotation, show_pointer=True)
                self.assertEqual((found, side_only), (azimuth, True))
                self.assertEqual(vector[2], 0.0)
                self.assertAlmostEqual(math.degrees(math.atan2(vector[0], vector[1])), azimuth, places=1)

    def test_an_arrow_straight_up_is_ahead(self):
        self.assertEqual(driver_pointer_direction(5.0, show_pointer=True)[1:], (0.0, False))
        self.assertEqual(driver_pointer_direction(355.0, show_pointer=True)[1:], (0.0, False))

    def test_an_arrow_without_a_turn_is_nothing(self):
        self.assertIsNone(driver_pointer_direction(None, show_pointer=True))


class WatchTests(unittest.TestCase):
    """The game stops moving the arrow while a target is locked. A comment in the code says so, and nobody has seen it in the SRV."""

    def test_an_arrow_that_moves_with_the_srv_is_alive(self):
        watch = PointerWatch()
        self.assertTrue(watch.alive(90.0, True, NORTH))
        self.assertTrue(watch.alive(120.0, True, EAST))
        self.assertTrue(watch.alive(180.0, True, SOUTH))

    def test_driving_straight_on_with_the_waypoint_in_view_is_no_reason_for_doubt(self):
        watch = PointerWatch()
        self.assertTrue(all(watch.alive(90.0, False, NORTH) for _ in range(500)))

    def test_an_arrow_that_stays_while_the_srv_turns_round_is_frozen(self):
        watch = PointerWatch()
        watch.alive(90.0, False, NORTH)
        self.assertFalse(watch.alive(90.0, False, SOUTH))
        self.assertFalse(watch.alive(90.0, False, NORTH))  # turning back proves nothing
        self.assertTrue(watch.alive(100.0, False, NORTH))


class ReadTests(unittest.TestCase):
    def read(self, nose=None, *, box=True, cache=None, rotation=90.0):
        kinds = {0x301: 'components::LocationPointer', 0x302: 'components::TargetData', 0x303: 'tint'}
        node = lambda at, children=(), **more: {
            'address': at, 'owner_slot': 1, 'kind': 'container', 'own_visible': True, '_children': list(children), **more}
        nodes = {0x300: node(0x300, [node(0x301), *([node(0x302)] if box else [])]), 0x303: node(0x303, [node(0x304, name='pointer')])}
        graph = SimpleNamespace(
            nodes={0x100: {'own_visible': True}}, from_display=lambda at, slot: {'as3': at, 'display': at, 'owner_slot': slot},
            menu=SimpleNamespace(children=lambda n: n.get('_children', [])))
        io = SimpleNamespace(read=lambda at, size, *_: __import__('struct').pack('<Q', 0x5000) if at < 0x5000 else __import__('struct').pack('<d', rotation))
        with mock.patch.object(compass, '_read_reference_fast', side_effect=lambda _g, _o, name, _c: {'as3': 0x303 if name == 'tint' else 0x300, 'own_visible': True}), \
                mock.patch.object(compass, '_display_node_for_ref', side_effect=lambda _g, ref: nodes[ref['as3']]), \
                mock.patch.object(compass, '_cached_class_name', side_effect=lambda _g, o, _c: kinds[o['as3']]):
            return compass._read_location_pointer(graph, io, {'as3': 0x100}, 0x100, cache, nose)

    def test_arrow_stays_with_a_target_box_while_it_moves(self):
        cache = UISessionCache(0x140000000)
        self.assertEqual(self.read(NORTH, cache=cache), (None, 90.0, True))
        self.assertEqual(self.read(SOUTH, cache=cache, rotation=270.0), (None, 270.0, True))

    def test_frozen_arrow_is_dropped(self):
        cache = UISessionCache(0x140000000)
        self.read(NORTH, cache=cache)
        self.assertIsNone(self.read(SOUTH, cache=cache))

    def test_without_a_box_it_is_never_doubted(self):
        cache = UISessionCache(0x140000000)
        self.read(NORTH, box=False, cache=cache)
        self.assertIsNotNone(self.read(SOUTH, box=False, cache=cache))

    def test_the_ship_drops_it_for_any_box_as_before(self):
        self.assertIsNone(self.read(None, cache=UISessionCache(0x140000000)))
        self.assertEqual(self.read(None, box=False), (None, 90.0, True))


if __name__ == '__main__':
    unittest.main()
