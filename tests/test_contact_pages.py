"""Station contacts: icons without a text, Back, the fine and the greeting, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.screens.contact_pages import contact_page
from reader_calls import read
from scaleform_tree import Tree


class _Contact(Tree):
    def label(self, name, text):
        return self.part(name, [self.part(None, [self.text(None, text)])], 'x::Label')

    def box(self, *kids, cls='x::VBox', name=None, **values):
        return self.part(name, [self.part(None, kids)], cls, **values)

    def show(self, cls, greeting, *page, beside=None, more=None):
        tip = self.part('tabToolTip', [self.part('titleContainer', [self.text('label', beside or 'label')]),
                                        *([self.part('subtitleContainer', [self.text('label', more)])] if more else [])], 'x::ButtonToolTip', beside is not None)
        layout = self.box(self.box(self.box(name='categories', cls='x::VDataPane')), self.box(*page, name='content', cls='x::Canvas'), tip, cls=f'x::{cls}')
        header = self.part('header', [self.part('quoteFieldContainer', [self.text('quoteField', greeting)]), self.text('titleField', 'Contact'),
                                       self.text('balanceField', '915,572 Cr'), self.text('balanceTitleField', 'Balance')])
        panel = self.part('content', [self.part('content', [layout], 'x::StationContentContainer'), header], 'x::BasicPanel')
        self.around = ((panel, 'x::BasicPanel'), (layout, f'x::{cls}'))

    def on(self, short_cls, texts=(), node=None, name=None, **values):
        node = node or self.part(name)
        return read(contact_page, self, node, short_cls, self.around, texts, obj={'values': values, 'class': 'x'}, section_label='Contact, Neal Taylor')


class ContactPageTests(unittest.TestCase):
    FINE = 'Always a pleasure, Commander. It appears you have a fine that needs settling.'

    def setUp(self):
        self.enterContext(use_language('en'))
        self.t = _Contact()

    def fines(self, **more):
        t = self.t
        row = t.box(t.text('labelField', 'Raven Corsairs'), t.text('valueField', '1,000 Cr'), cls='x::JurisdictionButton')
        t.show('AuthorityLayout', self.FINE, t.part(None, [t.text('title', 'Tier 1 criminal records')], 'x::HeadingItem'), row,
               t.box(t.text('labelField', 'Clear all'), cls='x::LabelValueDSButton'), **more)

    def test_the_greeting_tells_of_the_fine_before_its_page_is_open(self):
        self.fines()
        reading = self.t.on('Button', name='_back')
        self.assertEqual(reading.texts, ('Back',))
        self.assertEqual(reading.section_label, f'Contact, Neal Taylor. {self.FINE[:-1]}')
        self.assertEqual(self.t.on('CategoryTabButton', _iconFrame='fines').section_name, reading.section_name)  # so it is said once

    def test_an_open_icon_says_who_wants_how_much(self):
        self.fines()
        reading = self.t.on('CategoryTabButton', ('No trade dividends detected',), _iconFrame='fines', _toggled=True, _selectable=True)
        self.assertEqual(reading.texts, ('Tier 1 criminal records', 'Raven Corsairs: 1,000 Cr'))
        self.assertEqual(reading.lines, ('Always a pleasure, Commander.', 'It appears you have a fine that needs settling.',
                                         'Tier 1 criminal records', 'Raven Corsairs: 1,000 Cr', 'Balance: 915,572 Cr'))

    def test_the_text_beside_an_icon_comes_first(self):
        self.fines(beside='Hand yourself in')
        self.assertEqual(self.t.on('CategoryTabButton', _iconFrame='surrender', _selectable=True).texts, ('Hand yourself in',))

    def test_each_icon_of_search_and_rescue_has_its_own_name(self):
        t = self.t
        button = t.part('offloadButton', [t.text('labelField', 'No Black Box'), t.text('valueField', 'Offload'),
                                          t.part('rewardPerUnitLoc', [t.text(None, 'Reward Per Unit')])], 'x::SubLabelButton')
        t.show('SearchAndRescuePanel', 'Welcome.', t.label('title', 'Black Box'), t.label('description', 'A flight computer. It was lost.'), button)
        for frame, name in (('blackBox', 'Black Box'), ('thargoidPod', 'Thargoid Pod'), ('wreckage', 'Wreckage')):
            reading = t.on('TogglableDisabledCategoryTab', ('Black Box', 'A flight computer.'), _iconFrame=frame, _toggled=frame == 'blackBox', _selectable=False)
            self.assertEqual((reading.texts, reading.enabled, reading.description), ((name,), False, None))
        self.assertEqual(reading.lines, ('Welcome.', 'Black Box', 'A flight computer.', 'It was lost.', 'Balance: 915,572 Cr'))
        reading = t.on('SubLabelButton', ('No Black Box', 'Offload', 'Reward Per Unit'), button, _selectable=False)
        self.assertEqual((reading.texts, reading.enabled), (('No Black Box', 'Offload'), False))

    def test_data_that_can_not_be_sold_here_says_so_everywhere(self):
        t = self.t
        t.show('CartographicsHomeLayout', 'Check out Universal Cartographics.')
        for close, spoken in ((True, ('Tarnkappe', '2,003 Cr', 'too close to sell')), (False, ('Tarnkappe', '2,003 Cr'))):
            self.assertEqual(t.on('SystemButton', ('Tarnkappe', '2,003 Cr'), _tooClose=close, _selectable=True).texts, spoken)
        self.assertFalse(t.on('LabelValueDSButton', ('Sell page', '0 Cr'), _selectable=False).enabled)
        body = t.part(None, [t.text('labelField', 'Tarnkappe A'), t.text('classificationField', 'L (brown dwarf) star'),
                             t.text('valueField', '2,003 Cr')], 'x::BodyDataItem')
        warning = t.part('warning', [t.part('labelField', [t.text('_textField', 'Travel 20+ lightyears away.')], 'x::WarningField')], 'x::WarningItem')
        t.show('CartographicsSystemLayout', 'Check out Universal Cartographics.', t.box(t.label(None, 'Body'), t.label(None, 'Value')), t.box(body), warning)
        reading = t.on('LabelValueDSButton', ('Sell data', '2,003 Cr'), _selectable=False)
        self.assertEqual((reading.texts, reading.enabled), (('Sell data', '2,003 Cr'), False))
        self.assertEqual(reading.section_label, 'Contact, Neal Taylor. Travel 20+ lightyears away')
        self.assertEqual(reading.lines, ('Check out Universal Cartographics.', 'Tarnkappe A: L (brown dwarf) star, 2,003 Cr',
                                         'Travel 20+ lightyears away.', 'Balance: 915,572 Cr'))

    def test_repairs_say_the_category_and_read_the_parts_with_the_arrows(self):
        t = self.t
        parts = [t.part(None, [t.text('valueBackground', f'0{value}'), t.text('valueLabel', value), t.part('labelField', [t.text('label', name)])], 'x::ShipRepair')
                 for name, value in (('Ship Integrity', '95%'), ('Paintwork', '96%'))]
        button = t.box(t.text('labelField', 'Repair All'), t.text('valueField', '23 Cr'), cls='x::LabelValueDSButton', name='repairAllBtn')
        t.show('AdvancedMaintenanceLayout', '', t.part(None, [t.part('schematic', parts, 'x::ShipRepairSchematic'),
                                                              t.label('repairLabel', 'Paintwork'), t.label('costLabel', '5 Cr'), button], 'x::ShipRepairPanel'))
        reading = t.on('CategoryTabButton', ('095%', 'Paintwork'), _iconFrame='ship', _toggled=True, _selectable=True)
        self.assertEqual(reading.texts, ('Ship Repairs', 'Repair All: 23 Cr'))
        self.assertEqual(reading.lines, ('Ship Integrity: 95%', 'Paintwork: 96%', 'Balance: 915,572 Cr'))
        self.assertIsNone(t.on('LabelValueDSButton', ('Repair All', 'Complete'), _selectable=False).enabled)

    def test_fuel(self):
        t = self.t
        bar = t.part('progressBar', [t.text('label', 'Current fuel'), t.part('value', [t.text('valueLabel', '100%')])], 'x::LabelProgressBar')
        stats = t.part('stats', [t.text('canisterCapacityLabel', 'Fuel Capacity'), t.text('jumpValuesLabel', 'Jump Range'),
                                 t.text('canisterCapacity', '2/2'), t.text('jumpValues', '8Ly')], 'x::FuelManagementStats')
        t.show('AdvancedMaintenanceLayout', '', bar, stats)
        reading = t.on('CategoryTabButton', _iconFrame='refuel', _toggled=True, _selectable=True)
        self.assertEqual(reading.texts, ('Refuel', 'Current fuel: 100%'))
        self.assertEqual(reading.lines, ('Current fuel: 100%', 'Fuel Capacity: 2/2', 'Jump Range: 8Ly', 'Balance: 915,572 Cr'))

    def test_restocking_limpets_says_the_amount_and_the_price_on_confirm(self):
        """Recorded on 2026-12-27. The focus stays on Confirm while left and right change the amount."""
        t = self.t

        def window(amount, price):
            field = lambda name, text: t.part(name, [t.text('labelField', text)])
            skin = t.part(None, [field('maxvalueFieldContainer', '/18'), field('labelFieldContainer', price),
                                 field('currentValueFieldContainer', amount)], 'x::LimpetStepperSkin')
            display = t.part('confirmationDisplay', [t.text('titleField', 'Limpet'), t.part('stepper', [skin], 'x::LimpetStepper')],
                             'x::ConfirmationDataDisplay')
            t.show('AdvancedMaintenanceLayout', '', t.part(None, [display], 'x::LimpetRestockPanel'))
            t.around = (*t.around, (display, 'x::ConfirmationDataDisplay'))

        for lang, spoken in (('en', ('8 of 18', '808 Cr')), ('ko', ('18 중 8', '808 Cr'))):
            with use_language(lang):
                window('8', '808 Cr')
                self.assertEqual(t.on('DataStoreButton', ('Confirm',)).texts, ('Confirm', *spoken))
                self.assertEqual(t.on('DataStoreButton', ('Cancel',), name='cancelButton').texts, ('Cancel',))
        window('9', '909 Cr')
        self.assertEqual(t.on('DataStoreButton', ('Confirm',)).texts, ('Confirm', '9 of 18', '909 Cr'))

    def test_an_explanation_beside_the_icon_is_said_unless_it_repeats_the_name(self):
        for name, more, spoken in (('Refuel', 'Refuel your ship.', ('Refuel', 'Refuel your ship.')), ('Restock Modules', 'Restock Modules.', ('Restock Modules',))):
            self.t.show('AdvancedMaintenanceLayout', '', beside=name, more=more)
            self.assertEqual(self.t.on('CategoryTabButton', _iconFrame='x', _selectable=True).texts, spoken)

    def test_other_pages_are_left_alone(self):
        reading = read(contact_page, self.t, {}, 'Button', (), ('Repair all',))
        self.assertEqual((reading.texts, reading.lines, reading.section_name), (('Repair all',), (), None))


if __name__ == '__main__':
    unittest.main()
