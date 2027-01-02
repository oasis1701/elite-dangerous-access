"""The card about a system on the Galaxy Map, as recorded on 2026-12-26 with its real depth."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.cuts import more_and_lines
from native.scaleform.models import UISessionCache
from native.scaleform.screens.map_card import card_lines, spoken_card, map_card
from reader_calls import read
from scaleform_tree import Tree


class _Card(Tree):
    def deep(self, part, levels):
        for _level in range(levels):
            part = self.part(None, [part])
        return part

    def fact(self, label, value):
        return self.part(None, [self.part(None, [
            self.part('headerLabel', [self.deep(self.text('textField', label), 2)]),
            self.part('valueContainer', [self.part('valueLabel', [self.deep(self.text('textField', value), 2)])])])])

    def heading(self, text):
        return self.deep(self.text('textField', text), 3)

    def system(self):
        header = self.part('rhsHeader', [self.part(None, [
            self.part('containerLabel', [self.text('textField', 'System Information')]),
            self.part('systemLabel', [self.text('textField', 'Madngela')]),
            self.text('textField', 'Distance: '), self.part('distanceLabel', [self.text('textField', '169.98Ly')])])])
        facts = [self.heading('System Information'), self.fact('Allegiance: ', 'Empire'), self.fact('Population: ', '4.7 billion'),
                 self.fact('Government: ', 'Patronage'), self.fact('State: ', 'None'), self.fact('Economies: ', 'Agriculture'),
                 self.fact('Security Level: ', 'High Security'), self.heading('Astronomical Information'),
                 self.fact('Distance: ', '169.98Ly'), self.fact('Star type: ', 'K0 Vab')]
        pane = self.part('contentScrollPane', [self.deep(self.part(None, facts), 14)])
        return self.part(None, [self.part(None, [header, pane])], 'x::GMSystemSummaryComponentRHS')


class MapCardTests(unittest.TestCase):
    LINES = ('Madngela', 'Distance: 169.98Ly', 'Allegiance: Empire', 'Population: 4.7 billion', 'Government: Patronage',
             'State: None', 'Economies: Agriculture', 'Security Level: High Security', 'Astronomical Information', 'Star type: K0 Vab')

    def setUp(self):
        self.enterContext(use_language('en'))
        self.tree = _Card()
        self.card = self.tree.system()

    def test_every_fact_with_its_label(self):
        self.assertEqual(card_lines(self.tree, self.card), self.LINES)

    def test_the_whole_card_is_said(self):  # asked for on 2026-12-30
        texts = spoken_card(self.tree, self.card)
        self.assertEqual(texts, self.LINES)
        self.assertEqual(more_and_lines(self.tree, texts, None), (0, self.LINES))

    def test_the_buttons_beside_the_card_read_it_too(self):
        side = self.tree.part('rightHandPanel', [self.tree.part(None, [self.tree.part('panelsContainer', [self.card])])])
        self.assertEqual(read(map_card, self.tree, {}, 'RHSMenuButton', ((side, None),), ('Add to bookmarks',)).lines, ('Open page: System Information', *self.LINES))
        self.assertEqual(read(map_card, self.tree, {}, 'RHSMenuButton', (), ('Bookmarks',)).lines, ())

    def test_two_values_below_each_other(self):
        self.assertEqual(card_lines(self.tree, self.tree.part(None, [self.tree.fact('Economies: ', 'Agriculture\rIndustrial\r')])),
                         ('Economies: Agriculture, Industrial',))

    def test_a_button_of_another_page_says_which_page_is_read(self):
        side = self.tree.part('rightHandPanel', [self.tree.part(None, [self.tree.part('panelsContainer', [self.card])])])
        self.assertEqual(read(map_card, self.tree, {}, 'RHSMenuButton', ((side, None),), ('Stored Ships', '0')).lines,
                         ('Open page: System Information', *self.LINES))
        self.assertEqual(read(map_card, self.tree, {}, 'RHSMenuButton', ((side, None),), ('System Information', 'Madngela')).lines, self.LINES)

    def test_another_page_is_read_at_once(self):
        cache = UISessionCache(0x140000000)
        clock = [100.0]
        with mock.patch('time.monotonic', lambda: clock[0]):
            for page, wanted in ((self.card, self.LINES), (self.tree.part(None, [self.tree.heading('Other')]), ('Other',))):
                side = self.tree.part('rightHandPanel', [self.tree.part(None, [self.tree.part('panelsContainer', [page])])])
                for _look in range(3):
                    clock[0] += 0.5
                    found = read(map_card, self.tree, {}, 'RHSMenuButton', ((side, None),), ('System Information',), cache=cache)
                self.assertEqual(found.lines, wanted)

    def test_a_page_that_can_not_be_read_keeps_the_button(self):
        side = self.tree.part('rightHandPanel', [self.tree.part(None, [self.tree.part('panelsContainer', [self.card])])])
        with mock.patch('native.scaleform.screens.map_card.card_lines', side_effect=ValueError):
            self.assertEqual(read(map_card, self.tree, {}, 'RHSMenuButton', ((side, None),), ('Description',)).lines, ('No details shown yet',))

    def test_the_market_page(self):
        tree = self.tree
        page = tree.part(None, [
            tree.heading('Trade data'), tree.part(None, [tree.text('textField', 'Economies:'), tree.part('economies', [tree.text('textField', 'Extraction\nRefinery')])]),
            tree.heading('Select a commodity'), tree.part('nestedComboBoxLvl0', [tree.text('currentSelectionTF', 'Chemicals')]),
            tree.part('nestedComboBoxLvl1', [tree.text('currentSelectionTF', 'Agronomic Treatment')]),
            tree.part('importExportLabel', [tree.text('textField', 'Import')]), tree.part('priceLabel', [tree.text('textField', '3,540 Cr')]),
            tree.fact('Imports: ', 'Uraninite\nLepidolite')])
        self.assertEqual(card_lines(tree, page), ('Trade data', 'Economies: Extraction, Refinery', 'Select a commodity',
                                                  'Agronomic Treatment, Chemicals, Import, 3,540 Cr', 'Imports: Uraninite, Lepidolite'))

    def left(self, *parts, name='SMFactionDisplayComponent'):
        tree = self.tree
        header = tree.part('lhsHeader', [tree.part('headingLabel', [tree.text('textField', 'System Information')]),
                                         tree.part('mainHeadingLabel', [tree.text('textField', 'Factions')])])
        return tree.part(None, [header, *parts], f'x::{name}')

    def test_the_factions_are_one_line_each(self):
        tree = self.tree

        def row(share, who, what):
            return tree.part(None, [tree.text('influenceLabel', share), tree.text('factionNameLabel', who),
                                    tree.part('allegianceLabelContainer', [tree.text('labelField', what)])])
        panel = self.left(tree.part('descriptionLabel', [tree.text('textField', 'All the factions.')]),
                          row('23.7%', 'Progressive Party', 'Federation | Democracy'), row('20.9%', 'Hollatja Shared', 'Independent | Cooperative'))
        self.assertEqual(card_lines(tree, panel), ('Factions', 'All the factions.', 'Progressive Party, 23.7%, Federation, Democracy',
                                                   'Hollatja Shared, 20.9%, Independent, Cooperative'))

    def test_points_of_interest_are_one_line_each(self):
        tree = self.tree

        def row(who, far, name, kind):
            return tree.part(None, [tree.text('interestFaction', who), tree.text('interestDistance', far), tree.text('interestName', name), tree.text('interestType', kind)])
        panel = self.left(row('Local Branch', '19.63Ls', 'Farkas Dock', 'Coriolis Starport'), row('Local Branch', '20Ls', 'Other Dock', 'Outpost'))
        self.assertEqual(card_lines(tree, panel)[1:], ('Farkas Dock, Coriolis Starport, 19.63Ls, Local Branch', 'Other Dock, Outpost, 20Ls, Local Branch'))

    def test_a_label_without_a_value_is_left_out(self):
        tree = self.tree
        self.assertEqual(card_lines(tree, tree.part(None, [tree.text('textField', 'Distance:'), tree.text('textField', 'Last Updated:'), tree.text('textField', '61 minutes ago')])),
                         ('Last Updated: 61 minutes ago',))

    def test_the_buttons_of_the_left_panel_read_the_open_panel(self):
        panel = self.left(self.tree.part('descriptionLabel', [self.tree.text('textField', 'All the factions.')]))
        side = self.tree.part('leftHandPanel', [panel])
        with mock.patch('native.scaleform.screens.map_card.open_left_panel', lambda graph, node, cache: panel if node is side else None):
            for texts, first in ((('Factions',), ()), (('System Information', 'Factions'), ()), (('Powerplay Information',), ('Open page: Factions',))):
                self.assertEqual(read(map_card, self.tree, {}, 'LHSMenuButton', ((side, None),), texts).lines, (*first, 'Factions', 'All the factions.'))
        with mock.patch('native.scaleform.screens.map_card.open_left_panel', lambda *_: None):
            self.assertEqual(read(map_card, self.tree, {}, 'LHSMenuButton', ((side, None),), ('Factions',)).lines, ())

    def powerplay(self, place):
        tree = self.tree

        def label(name, text):
            return tree.part(name, [tree.deep(tree.text('textField', text), 2)])

        def side(name, header, act, power=None):
            return tree.part(name, [tree.part(None, [label('header', header), *([label('powerlabel', power)] if power else []),
                                                     label('underminingLabel', act)])])
        bar = tree.part('occupancyBar', [tree.part(None, [tree.text('labelField', stage)]) for stage in (
            'Unoccupied', 'Exploited', 'Fortified', 'Stronghold')], 'x::OccupancyBar', _currentPos=place)
        own = tree.part('yourPowerContainer', [tree.part(None, [
            tree.text('textField', 'Your Power'), label('pledgedDesc', 'You are not pledged to a Power yet.'),
            label('discoveryButton', 'Discover Powerplay')])])
        parts = [label('stateLabel', 'Exploited'), label('longSystemDescriptionLbl', 'They have a low control score.'),
                 side('underminingPower', 'Opposing Powers', 'undermining'), tree.text('textField', 'VS'),
                 side('fortifyingPower', 'Controlling Power', 'Reinforcing', 'Aisling\nDuval'), label('undermineScore', '158'),
                 label('controlLabel', 'Control Points'), label('fortifyScore', '0'),
                 label('territoryDefenceLabel', 'System Strength Penalty: High'), bar, own]
        return tree.part(None, [label('containerLabel', 'Powerplay Information'), label('systemLabel', 'Madngela'),
                                tree.deep(tree.part(None, parts), 14)])

    def test_the_powerplay_drawing_becomes_sentences(self):
        self.assertEqual(card_lines(self.tree, self.powerplay(0.313744)), (
            'Madngela', 'State: Exploited, 25% of the way to Fortified', 'They have a low control score.',
            'Controlling Power: Aisling Duval, Reinforcing: 0 Control Points', 'Opposing Powers, undermining: 158 Control Points',
            'System Strength Penalty: High', 'Your Power: You are not pledged to a Power yet.'))
        self.assertIn('State: Exploited', card_lines(self.tree, self.powerplay(None)))


if __name__ == '__main__':
    unittest.main()
