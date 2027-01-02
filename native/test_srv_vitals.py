"""The gauges of the SRV: which of two gauge screens is read, and what is read for driving."""
from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from elite_access.i18n import use_language
from native.current_menu_probe import BUILD_ID
from native.scaleform.hud.telemetry import read_hud_telemetry
from native.scaleform.hud.telemetry_format import format_hud_telemetry
from native.scaleform.models import HudTelemetrySnapshot

HUD = 'native.scaleform.hud.telemetry.'
SHIP, SRV = 0x300, 0x310


class _Session:
    game = {'pid': 1234, 'creation': 133000000000000000, 'path': r'C:\Games\EliteDangerous64.exe'}
    build_id, module_base = BUILD_ID, 0x1000

    def begin(self, *_a, **_k):
        pass


def read(topic, *, in_srv=False, ship_shows=False, srv_shows=True, main=0.0, lights=('neutral', 'blue')):
    """A reading with the gauges of the ship first and those of the SRV second."""
    refs, texts, numbers = {}, {}, {}
    for root, hull, desired, capacity in ((SHIP, '99%', 0.9, 4.0), (SRV, '067%', 0.3, main)):
        refs[root, '_content'] = root + 1
        for i, name in enumerate(('speed', 'playerHullIndicator', 'fuelBar', 'deployablesPlate', 'shields')):
            refs[root + 1, name] = root * 16 + i
        speed, hull_at, fuel, _plate, shields = (root * 16 + i for i in range(5))
        texts.update({(hull_at, '_valueField'): hull, (speed, 'speedText'): '12', (shields, 'percentageLabelField'): '100%'})
        numbers.update({(speed, '_desired'): desired, (speed, '_maxSpeed'): 1.0, (fuel, 'currReserveTankLevel'): 0.05,
                        (fuel, 'currentMainTankCapacity'): capacity})
    shown = {SHIP: ship_shows, SRV: srv_shows}

    def ref(_g, at, name, _c, **_k):
        found = refs.get((at['as3'], name))
        return None if found is None else {'as3': found, 'own_visible': True}
    graph = Mock(nodes={})
    graph.from_display.side_effect = lambda root, _slot: {'as3': root, 'own_visible': shown[root]}
    with patch(HUD + 'read_ui_scheduler_components', return_value={'components': [0]}), \
            patch(HUD + '_read_registered_resources_fast', return_value={
                'settled': True, 'manager': '0x10', 'resources': [{'resource': hex(r), 'node': '0x200'} for r in (SHIP, SRV)]}), \
            patch(HUD + '_read_resource_chain_fast', side_effect=lambda _io, _b, res, *_a: {'root': hex(res), 'root_owner_slot': '0x301'}), \
            patch(HUD + 'DiscoveryPacket', return_value=graph), \
            patch(HUD + '_cached_class_name', return_value='CockpitGaugePanelApp'), \
            patch(HUD + '_read_reference_fast', side_effect=ref), \
            patch(HUD + '_display_node_for_ref', side_effect=lambda _g, part: part), \
            patch(HUD + 'parts_by_name', side_effect=lambda _g, node, names, **_k: {n: {'of': (*node.get('of', ()), n)} for n in names}), \
            patch(HUD + 'frame_label', side_effect=lambda _g, light: {'first': lights[0], 'second': lights[1]}[light['of'][0]]), \
            patch(HUD + '_read_text_ref', side_effect=lambda _g, at, name, _c: texts.get((at['as3'], name))), \
            patch(HUD + '_read_number_field', side_effect=lambda _g, at, name, _c: numbers.get((at['as3'], name))), \
            patch(HUD + '_finish_packet', return_value={'validated': True, 'identity_and_file_verified_at_end': True}):
        return read_hud_telemetry(_Session(), game=_Session.game, topic=topic, in_srv=in_srv)


class GaugeTests(unittest.TestCase):
    def test_driving(self):
        found = read('srv')
        self.assertEqual((found.throttle_desired, found.hull_text, found.speed_text), (0.3, '67%', '12'))
        self.assertEqual((found.board_light, found.brake_light), ('neutral', 'blue'))

    def test_the_gauges_that_show_are_read(self):
        self.assertEqual(read('vitals', in_srv=True).hull_text, '67%')
        self.assertEqual(read('vitals', ship_shows=True, srv_shows=False).hull_text, '99%')

    def test_hidden_gauges_are_never_those_of_the_srv(self):
        self.assertIsNone(read('vitals', srv_shows=False, in_srv=True))
        self.assertIsNone(read('srv', srv_shows=False))

    def test_the_ship_reads_the_first_as_before(self):
        self.assertEqual(read('vitals').hull_text, '99%')

    def test_fuel_only_where_there_is_no_main_tank(self):
        self.assertEqual(read('vitals', in_srv=True).fuel_pct, 5)
        self.assertIsNone(read('vitals', main=4.0, in_srv=True).fuel_pct)
        self.assertIsNone(read('vitals', ship_shows=True).fuel_pct)


class CompassTests(unittest.TestCase):
    """The compass sits on the gauges too, and the ship's keeps its last direction while the SRV is out."""

    def looked_at(self, *, driving, srv_shows=True, fast=False):
        from native.scaleform.hud import compass
        seen = []

        def ref(_g, at, name, _c, **_k):
            if name == '_content':
                seen.append(at['as3'])
                return {'as3': at['as3'] + 1, 'own_visible': True}
            return None
        shown = {SHIP: not driving, SRV: srv_shows}
        graph = Mock(nodes={})
        graph.from_display.side_effect = lambda root, _slot: {'as3': root, 'own_visible': shown[root]}
        at = 'native.scaleform.hud.compass.'
        kept = {'targets': [{'cls': 'CockpitGaugePanelApp', 'graph': graph, 'root': {'as3': SHIP, 'own_visible': shown[SHIP]}}]} if fast else None
        with patch(at + 'validate_hud_roots_fast', return_value=kept), \
                patch(at + 'read_ui_scheduler_components', return_value={'components': [0]}), \
                patch(at + '_read_registered_resources_fast', return_value={
                    'settled': True, 'manager': '0x10', 'resources': [{'resource': hex(r), 'node': '0x200'} for r in (SHIP, SRV)]}), \
                patch(at + '_read_resource_chain_fast', side_effect=lambda _io, _b, res, *_a: {'root': hex(res), 'root_owner_slot': '0x301'}), \
                patch(at + 'DiscoveryPacket', return_value=graph), \
                patch(at + '_cached_class_name', return_value='CockpitGaugePanelApp'), \
                patch(at + '_read_reference_fast', side_effect=ref), \
                patch(at + '_read_target_panel_summary', return_value=(None, None, None)), \
                patch(at + '_finish_packet', return_value={'validated': True, 'identity_and_file_verified_at_end': True}):
            found = compass.read_compass_state(_Session(), game=_Session.game, driver_nose=(0.0, 0.0, 1.0) if driving else None)
        return set(seen), found is not None

    def test_a_driver_gets_the_compass_of_the_srv(self):
        self.assertEqual(self.looked_at(driving=True), ({SRV}, True))
        self.assertEqual(self.looked_at(driving=True, fast=True), ({SRV}, True))

    def test_no_compass_is_better_than_that_of_the_ship(self):
        self.assertEqual(self.looked_at(driving=True, srv_shows=False), (set(), False))

    def test_the_ship_reads_its_own(self):
        self.assertIn(SHIP, self.looked_at(driving=False)[0])
        self.assertEqual(self.looked_at(driving=False, fast=True), ({SHIP}, True))


class LineTests(unittest.TestCase):
    def say(self, shields_up=True, **more):
        with use_language('en'):
            return format_hud_telemetry(HudTelemetrySnapshot(shield_text='100%', hull_text='60%', heat_text='20%', **more), 'vitals', shields_up=shields_up)

    def test_vitals_with_fuel_in_the_srv_only(self):
        self.assertEqual(self.say(fuel_pct=5), 'Hull 60%, shields 100%, fuel 5%')
        self.assertEqual(self.say(), 'Shields 100%, Hull 60%, Heat 20%')

    def test_shields_down_in_the_srv(self):
        self.assertEqual(self.say(fuel_pct=5, shields_up=False), 'Hull 60%, shields down, restarting, 100%, fuel 5%')


if __name__ == '__main__':
    unittest.main()
