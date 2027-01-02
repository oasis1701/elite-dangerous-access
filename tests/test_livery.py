"""Livery: owned items, prices and slots, as recorded on 2026-12-26. And the price check of the rebuy screen, which was never recorded."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform import cuts, focus_extract
from native.scaleform.reading import Reading
from native.scaleform.screens.death_rebuy import death_insurance
from native.scaleform.screens.missions_and_codex import livery
from reader_calls import read
from scaleform_tree import Tree


class LiveryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        self.t = Tree()

    def item(self, label, price=None, pack=None, panel=None, image='', texts=(), **data):
        t = self.t

        def box(name, text):
            return t.part(name, [t.text('_textField', text)])

        info = t.part('itemInfoPanel', [
            box('nameLabel', panel or label), box('priceLabel', 'Cost'),
            *([t.part('price', [t.text('priceLabelField', price)])] if price else []),
            *([t.part('itemsPackLabelContainer', [box('packLabel', pack)]), box('miscInfoLabel', 'Item is part of a pack')] if pack else [])])
        wallet = t.part(None, [t.part('label', [t.text('labelField', 'My Arx')]), t.text('arcsLabel', '97')], 'x::ArcsDisplay')
        content = t.part('content', [info, t.part('contentContainer', [wallet])], 'components::Content')
        obj = {'values': {'_data': {'label': label, 'itemImage': image, **data}}, 'class': 'x'}
        return read(livery, t, {'address': 1}, 'ItemButton', ((content, 'components::Content'),), texts, obj=obj)

    def test_an_owned_item_says_so_instead_of_cost(self):
        self.assertEqual(self.item('COVAS Am', owned=True, isEquipped=False).texts, ('COVAS Am', 'owned'))
        self.assertEqual(self.item('COVAS Verity', owned=True, isEquipped=True).texts, ('COVAS Verity', 'in use'))

    def test_a_price_has_its_currency(self):
        reading = self.item('Vibrant Yellow', '7000', '6 Items Pack', owned=False)
        self.assertEqual(reading.texts, ('Vibrant Yellow', '7,000 Arx', '6 Items Pack'))
        self.assertEqual(reading.lines, (*reading.texts, 'Item is part of a pack', 'My Arx: 97'))
        self.assertEqual(self.item('A kit', '20', isMercCoinsActive=True).texts, ('A kit', '20 Merc Coins'))

    def test_the_price_of_the_item_before_is_not_said(self):
        self.assertEqual(self.item('COVAS Leo', '3000', panel='COVAS Alix').texts, ('COVAS Leo',))

    def test_letters_and_symbols_can_be_told_apart(self):
        for label, spoken in (('?', 'question mark, bobblehead'), ('_', 'underscore, bobblehead'), ('a', 'a, bobblehead')):
            self.assertEqual(self.item(label, '4613', image='Bobble_Text_Bobblehead_icon').texts, (spoken, '4,613 Arx'))

    def test_a_slot_says_its_name_first(self):
        t = self.t
        slot = t.part(None, [t.part('subLabelContainer', [t.text('labelField', 'empty')]), t.part('mainLabelContainer', [t.text('labelField', 'Paint job')]),
                             t.part('browseLabelContainer', [t.text('labelField', 'Browse')])])
        self.assertEqual(read(livery, t, slot, 'SlotButton', (), ('empty', 'Paint job', 'Browse')).texts, ('Paint job', 'empty'))


class RebuyPriceTests(unittest.TestCase):
    WARNING = 'Warning: permanent loss of current ship'

    def setUp(self):
        self.enterContext(use_language('en'))

    def redeploy(self, price, balance='914,195 Cr'):
        t = Tree()

        def row(name, label, value):
            return t.part(name, [t.text('labelField', label), t.text('valueField', value)])

        vessel = t.part('vesselInformation', [t.part('titleContainer', [t.text('tf', 'Sidewinder')])])
        table = t.part('chargesTable', [row('totalToPay', 'Total', price), row('remainingBalance', 'Loan', '0 Cr'), row('projectedBalance', 'Balance', balance)])
        popup = t.part('redeployPopup', [t.part('popUpTitleContainer', [t.text('tf', 'Confirm')]), vessel, table], 'x::RedeployPopup')
        content = t.part('content', [popup], 'x::Content')
        return read(death_insurance, t, t.part('confirm'), 'Button', ((content, 'x::Content'), (popup, 'x::RedeployPopup')), ('Redeploy',))

    def test_paying_for_your_own_sidewinder_is_no_loss(self):
        reading = self.redeploy('377 Cr')
        self.assertEqual(reading.texts, ('Redeploy',))
        self.assertIn('Total: 377 Cr', reading.lines)
        self.assertIn('Loan: 0 Cr', reading.lines)

    def test_the_free_sidewinder_still_warns(self):
        self.assertEqual(self.redeploy('0 Cr').texts, (self.WARNING, 'Redeploy'))


class FaultTests(unittest.TestCase):
    def test_a_fault_in_a_reader_leaves_what_was_found_before(self):
        def broken(_focus, reading):
            reading.texts = ('half',)
            raise TypeError('wrong arguments')

        cuts._noted.clear()
        cuts.take_limit_notes()
        reading = Reading(texts=('Redeploy',))
        focus_extract._run(broken, None, reading)
        self.assertEqual(reading, Reading(texts=('Redeploy',)))
        self.assertEqual(cuts.take_limit_notes(), [{'reader': 'reader_failed', 'part': 'broken: TypeError', 'limit': 0}])

    def test_a_fault_of_the_memory_goes_on_to_the_caller(self):
        def lost(_focus, _reading):
            raise ValueError('packet_value_changed')

        with self.assertRaises(ValueError):
            focus_extract._run(lost, None, Reading())


if __name__ == '__main__':
    unittest.main()
