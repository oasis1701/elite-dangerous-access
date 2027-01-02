"""Engineers, the Modules tab and the pages of the Inventory, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.blocks import module_row, page_lines
from native.scaleform.cuts import more_and_lines
from native.scaleform.screens.engineers import engineers
from reader_calls import read
from scaleform_tree import Tree


class _Engineers(Tree):
    def label(self, name, text):
        return self.part(name, [self.part(None, [self.text(None, text)])], 'x::Label')

    def box(self, *kids, cls='x::VBox', name=None, **values):
        return self.part(name, [self.part(None, kids)], cls, **values)

    def page(self, name='Felicity Farseer', level=0):
        bar = self.box(self.part('progressBar', (), 'x::ProgressBar', _progress=0.04))
        steps = (
            self.box(self.label('heading', 'Locked'), cls='x::DetailsHeading', _data={'accessLevel': level, 'isNew': False}),
            self.box(self.label('label', '[quoteLeft]Space calls. Does it call to you?[quoteRight]'), cls='x::DetailsText'),
            self.box(self.box(self.label('topLeft', 'Unlock'), self.label('topRight', 'Scout')), bar,
                     self.box(self.label('bottomLeft', 'Explorer'), self.label('bottomRight', 'Current Aimless')), cls='x::DetailsProgress'),
            self.box(self.label('label', 'You learned about her.'), cls='x::DetailsCheck', _data={'ticked': True}),
            self.box(self.label('label', 'You gained access to her.'), cls='x::DetailsCheck', _data={'ticked': False}))
        self.content = self.box(
            self.label('engineerName', name), self.label('specialisations', 'Specialisations Engines'),
            self.box(self.box(self.label(None, 'Allegiance'), self.label('allegianceName', 'Alliance')),
                     self.box(self.label(None, 'Home System'), self.label('homeworldName', 'Deciat'))), self.box(*steps, name='detailsList'))
        self.details = self.part('engineerDetails', [self.part(None, [self.content])], 'x::EngineerDetails')
        self.screen = self.box(self.box(self.part('knownEngineersList', (), 'x::KnownEngineersList'), self.details), cls='x::Engineers')
        return ((self.screen, 'x::Engineers'), (self.details, 'x::EngineerDetails'))

    def row(self, name='Felicity Farseer', icon='locked', level=0):
        node = self.box(self.box(self.label('engineerName', name)), self.label('specialisations', 'Frame Shift Drives\nEngines'))
        return node, {'values': {'_data': {'accessIcon': icon, 'accessLevel': level}}, 'class': 'x'}


class EngineerTests(unittest.TestCase):
    LINES = ('Felicity Farseer', 'Specialisations Engines', 'Allegiance: Alliance', 'Home System: Deciat', 'Locked', 'Space calls.',
             'Does it call to you?', 'Unlock: Explorer, Scout, Current Aimless, 4%', 'You learned about her.', 'Not yet: You gained access to her.')

    def setUp(self):
        self.enterContext(use_language('en'))
        self.tree = _Engineers()

    def test_the_page_has_its_labels_with_their_values_and_says_how_much_is_left(self):
        around = self.tree.page()
        reading = read(engineers, self.tree, self.tree.content, 'VBox', around, ('Felicity Farseer', 'Deciat: Home System'))
        self.assertEqual((reading.texts, reading.lines), (self.LINES[:4], self.LINES))
        self.assertEqual(more_and_lines(self.tree, reading.texts, None)[0], 6)

    def test_a_row_says_who_it_is_and_the_arrows_read_the_page(self):
        around = self.tree.page()[:1]
        node, obj = self.tree.row()
        reading = read(engineers, self.tree, node, 'KnownEngineersListItem', around, ('Engineer',), obj=obj)
        self.assertEqual((reading.texts, reading.lines), (('Felicity Farseer', 'locked', 'Frame Shift Drives, Engines'), self.LINES))
        node, obj = self.tree.row('Liz Ryder', 'unlock', 3)
        reading = read(engineers, self.tree, node, 'KnownEngineersListItem', around, ('Engineer',), obj=obj)
        self.assertEqual(reading.texts, ('Liz Ryder', 'unlocked', 'access level 3', 'Frame Shift Drives, Engines'))
        self.assertEqual(reading.lines, ('No details shown yet',))  # the page still belongs to the row before

    def test_a_module_names_its_numbers(self):
        t = self.tree
        row = t.part(None, [t.part('priority', [t.text('priorityField', '1')], 'x::PowerListPriority'), t.text('typeField', 'Eng'),
                            t.text('healthField', '100%'), t.text('label', 'Thrusters'), t.text('powerField', '28%'),
                            t.part('classRatingIcon', [t.text('label', '2E')], 'x::ClassRatingIcon')], 'x::PowerListRow')
        use = t.part('powerUsageIndicator', [t.text(name, text) for name, text in (
            ('outputValueField', '100%'), ('usageValueField', '85%'), ('outputField', 'Output'), ('usageField', 'Usage'))], 'x::PowerUsageIndicator')
        around = ((t.part('moduleManagementPanel', [row, use]), 'x::ModuleManagementPanel'), (row, 'x::PowerListRow'))
        reading = read(module_row, t, t.kids[row['address']][0], 'PowerListPriority', around, ('Thrusters', '100%', '28%'))
        self.assertEqual(reading.texts, ('Thrusters', '2E', 'Eng', 'Health: 100%', 'Power: 28%', 'Priority 1'))
        self.assertEqual(reading.lines, ('Usage: 85%', 'Output: 100%'))

    def test_the_cargo_page_leaves_out_its_title_and_the_heads_of_its_columns(self):
        t = self.tree
        row = t.part(None, [t.part(None, [t.text('label', 'Coffee')], 'x::CargoListRow')], 'x::VerticleScrollingList')
        footer = t.part('footer', [t.text('totalsLabel', 'Cargo capacity'), t.text('totalsText', '0/4'),
                                   t.text('activeFiltersLabel', 'No Active Filters')], 'x::CargoListFooter')
        page = t.box(t.part(None, [row, footer, t.text('noTargets', 'Inventory Empty'),
                                   t.part('columnHeaders', [t.text('nameColumnLabel', 'Name')]), t.text(None, 'Ship Cargo')], 'x::CargoDefaultSubPanel'))
        self.assertEqual(page_lines(t, page), ('Inventory Empty', 'Cargo capacity: 0/4', 'No Active Filters'))


if __name__ == '__main__':
    unittest.main()
