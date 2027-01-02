"""The Contacts tab of the External Panel, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform import cuts
from native.scaleform.focus_format import format_ui_focus
from native.scaleform.models import UIFocusSnapshot
from native.scaleform.screens.navigation import contact
from reader_calls import read
from scaleform_tree import Tree


class ContactRowTests(unittest.TestCase):
    BESIDE = ('Unidentified Vessel', 'Ship name: Bloom', 'ID: JA-29O', 'Faction: No Chianga Fortune Corp.', 'Rank: Expert',
              'Bounty: No record', 'Hull: 100%', 'Shield: 90%', 'Ship Notoriety: Level 1')

    def setUp(self):
        self.enterContext(use_language('en'))
        cuts._noted.clear()
        cuts.take_limit_notes()
        t = self.t = Tree()

        def alone(name, text):
            return t.part(name, [t.text('info', text)])

        def row(name, label, text):
            return t.part(name, [t.text('info', text), t.text('label', label)], 'x::TargetDetailsSubPanelInfoRow')

        details = t.part('detailsContainer', [
            row('rank', 'Rank', 'Expert'), row('faction', 'Faction', 'No Chianga Fortune Corp.'), row('status', 'Bounty', 'No record'),
            row('hull', 'Hull', '100%'), row('shields', 'Shield', '90%'), alone('shipID', 'JA-29O'), alone('shipType', 'Orca'),
            alone('shipName', 'Bloom'), alone('notorietyField', 'Ship Notoriety | Level 1'), alone('target', 'Unidentified Vessel')],
            'x::CommanderTargetDetailsSubPanel')
        panel = t.part('targetListPanel', [t.part('_list'), t.part('targetDetails', [details], 'x::TargetDetailsPanelContainer')])
        self.around = ((panel, 'x::TargetListPanel'),)

    def row(self, name='Orca', cache=None, focused_index=None, **data):
        data = {'shipName': 'Bloom', 'shipID': '&JA-29O', 'relationship': 1, 'targetLock': False,
                'listData': {'bounty': 0, 'faction': 'No Chianga Fortune Corp.', 'rank': '$Rank_Type1_4;'}, **data}
        return read(contact, self.t, {'address': 1}, 'TargetListRow', self.around, (name,), obj={'values': {'_data': data}, 'class': 'x'}, cache=cache, focused_index=focused_index)

    def test_the_arrows_read_the_details_beside_the_list(self):
        reading = self.row()
        self.assertEqual((reading.texts, reading.lines), (('Orca',), self.BESIDE))

    def test_details_of_another_ship_are_not_used(self):
        reading = self.row(shipID='&UN-10E', shipName='Havoc')
        self.assertEqual(reading.lines, ('Ship name: Havoc', 'ID: UN-10E', 'Faction: No Chianga Fortune Corp.', 'Rank: Expert', 'Bounty: No record'))

    def test_the_row_says_what_matters_about_a_contact(self):
        self.assertEqual(self.row(relationship=0, targetLock=True).texts, ('Orca', 'targeted', 'friendly'))
        reading = self.row(listData={'bounty': 12500, 'faction': 'A', 'rank': ''}, shipID='&X')
        self.assertEqual((reading.texts, reading.lines[-1]), (('Orca', 'bounty 12,500 credits'), 'Bounty: 12,500 Cr'))

    def test_a_ship_that_another_player_flies(self):
        cache = SimpleNamespace(human_ships=frozenset({(2770 << 32) + 0xCDA6B55D}), kept_panel=None)
        number = {'high': 2770, 'low': 0xCDA6B55D}
        self.assertEqual(self.row(cache=cache, id=number, targetLock=True).texts, ('Orca', 'player', 'targeted'))
        self.assertEqual(self.row(cache=cache, id={**number, 'low': 0xCDA6B55D - (1 << 32)}).texts, ('Orca', 'player'))
        self.assertEqual(self.row(cache=cache, id={**number, 'low': 5}).texts, ('Orca',))
        self.assertEqual(self.row(cache=cache).texts, ('Orca',))

    def test_the_ship_counts_and_not_its_place_in_the_list(self):
        first, second = {'high': 2770, 'low': 1}, {'high': 2770, 'low': 2}

        def seen(number, place):
            reading = self.row(focused_index=place, id=number)
            return UIFocusSnapshot('cockpit_panel', 'CockpitExternalPanelApp', 'External Panel', 'targetListPanel', 'Contacts', None, None,
                                   'x::TargetListRow', reading.texts, focused_index=reading.focused_index, slot_id=reading.slot_id)
        before = seen(first, 8)
        self.assertEqual(format_ui_focus(before), 'External Panel, Contacts, Orca')
        self.assertEqual(seen(first, 9).signature, before.signature)  # the list was sorted again, so nothing is said
        self.assertNotEqual(seen(second, 8).signature, before.signature)
        self.assertEqual(format_ui_focus(seen(second, 8), prev_obs=before), 'Orca')
        self.assertEqual(self.row(focused_index=3).focused_index, 3)  # without a number the place has to do

    def test_an_unknown_relation_is_noted_and_not_guessed(self):
        self.assertEqual(self.row(relationship=2).texts, ('Orca',))
        self.assertEqual(cuts.take_limit_notes(), [{'reader': 'contact_relation', 'part': '2', 'limit': 0}])

    def test_a_button_beside_the_list_reads_the_ship_too(self):
        reading = read(contact, self.t, {'address': 1}, 'TargetDemandButton', self.around, ('Demand Cargo',))
        self.assertEqual(reading.lines, (self.BESIDE[0], 'Orca', *self.BESIDE[1:]))


if __name__ == '__main__':
    unittest.main()
