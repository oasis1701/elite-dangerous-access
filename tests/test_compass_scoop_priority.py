"""With a destination set, the cockpit draws the compass and the cargo scoop panel at the same time (2026-12-27)."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from elite_access.i18n import use_language
from native.scaleform.hud.compass import read_compass_state
from native.scaleform.hud.compass_math import _DISPLAY_GEOM_PTR_OFFSET, format_compass_direction
from native.scaleform.models import UISessionCache
from test_scaleform_root_hud_perf import _SchedulerHudMemory

_CONTENT, _COMPASS, _POINTER, _SCOOP, _BOX, _TARGET, _MATERIAL = range(0xA0001, 0xA0008)
_ICON = 0xB0100


class CompassScoopPriorityTests(unittest.TestCase):
    def read(self, *, scoop=True, canister=True, material=True, compass=True, driver_nose=None):
        mem = _SchedulerHudMemory(app_cls='CockpitGaugePanelApp')
        cache = UISessionCache(mem.module_base)
        shown = {_COMPASS: compass, _SCOOP: scoop, _BOX: canister, _MATERIAL: material}
        fields = {(_CONTENT, 'compass'): _COMPASS, (_COMPASS, 'pointer'): _POINTER, (_CONTENT, 'cargoScoop'): _SCOOP,
                  (_SCOOP, 'canisterBox'): _BOX, (_CONTENT, 'targetPanel'): _TARGET, (_TARGET, 'infoContainerMaterial'): _MATERIAL}

        def ref(graph, obj, field, *_a, **_kw):
            if obj['as3'] == mem.rom.root + 0x100 and field == '_content':
                target = _CONTENT
            else:
                target = fields.get((obj['as3'], field))
            if target is None:
                return None
            if target == _BOX:
                graph.nodes[_BOX + 0x10000] = {'address': _BOX + 0x10000, 'owner_slot': 1, 'kind': 'container', 'own_visible': canister}
            return {'as3': target, 'display': target + 0x10000, 'traits': target, 'own_visible': shown.get(target, True)}

        def from_display(graph, addr, slot):
            graph.nodes[addr] = {'address': addr, 'owner_slot': slot, 'own_visible': True, 'kind': 'container'}
            graph.menu = SimpleNamespace(children=lambda _node: [icon])
            return {'as3': addr + 0x100, 'traits': addr, 'display': addr, 'owner_slot': slot, 'own_visible': True}

        icon = {'address': _ICON, 'owner_slot': 0xB0108, 'name': 'canisterIcon', 'kind': 'container', 'own_visible': True}
        for part, geometry, xy in ((_POINTER + 0x10000, 0xD0000, (0, 0)), (_ICON, 0xD0100, (100, 200))):
            mem.heap_mem[(part + _DISPLAY_GEOM_PTR_OFFSET, 8)] = struct.pack('<Q', geometry)
            mem.heap_mem[(geometry, 8)] = struct.pack('<2i', *xy)
        here = 'native.scaleform.hud.compass.'
        with patch(here + 'read_ui_scheduler_components', side_effect=lambda *_a, **_k: mem.registry_dict()), \
             patch('native.menu_discovery.DiscoveryPacket.from_display', from_display), \
             patch(here + '_cached_class_name', return_value='CockpitGaugePanelApp'), \
             patch(here + '_read_field_fast', side_effect=lambda _g, obj, field, *_a: 1 if (obj['as3'], field) == (_COMPASS, '_prevDir') else None), \
             patch(here + '_read_reference_fast', side_effect=ref), \
             patch('native.scaleform.hud.telemetry._read_reference_fast', side_effect=ref), \
             patch(here + '_display_node_with_name', side_effect=lambda graph, addr, **_k: graph.nodes[addr]), \
             patch(here + '_read_target_panel_summary', return_value=('Rutile', 'Chunk', '42m') if material else ('Coriolis', 'Station', '9km')):
            return read_compass_state(mem.make_session(supports_read_batch=True), game=mem.game, cache=cache, driver_nose=driver_nose)

    def test_a_canister_on_the_scoop_panel_comes_before_the_destination(self):
        snapshot = self.read()
        self.assertEqual((snapshot.source, snapshot.target_name, snapshot.target_distance), ('cargo_scoop', 'Rutile', '42m'))
        self.assertTrue(snapshot.in_front)
        for language, spoken in (('ko', 'Rutile, 거리 42m'), ('en', 'Rutile, distance 42m')):
            with use_language(language):
                self.assertIn(spoken, format_compass_direction(snapshot))

    def test_a_canister_out_of_view_does_not_hand_over_to_the_destination(self):
        snapshot = self.read(canister=False)
        self.assertEqual((snapshot.source, snapshot.scoop_out_of_cone), ('cargo_scoop', True))

    def test_the_scoop_reading_still_tells_where_the_destination_is(self):
        for canister in (True, False):
            destination = self.read(canister=canister).destination
            self.assertEqual((destination.source, destination.active), ('compass', True))
        self.assertIsNone(self.read(compass=False).destination)

    def test_an_srv_keeps_the_compass_because_its_routes_need_it(self):
        for canister in (True, False):
            self.assertEqual(self.read(canister=canister, driver_nose=(0.0, 0.0, 1.0)).source, 'compass')

    def test_the_destination_stays_while_nothing_is_there_to_scoop(self):
        for case in ({'scoop': False}, {'canister': False, 'material': False}):
            snapshot = self.read(**case)
            self.assertEqual((snapshot.source, snapshot.active), ('compass', True))

    def test_without_a_destination_the_scoop_panel_reads_as_before(self):
        self.assertEqual(self.read(compass=False).source, 'cargo_scoop')
        self.assertEqual(self.read(compass=False, canister=False, material=False).source, 'cargo_scoop')


if __name__ == '__main__':
    unittest.main()
