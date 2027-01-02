"""Codex, Discoveries: counts, regions and the window about one kind, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.reading import Reading
from native.scaleform.screens.codex_discoveries import discoveries
from reader_calls import read
from scaleform_tree import Tree


class _Codex(Tree):
    def label(self, name, text, visible=True):
        return self.part(name, [self.part(None, [self.part(None, [self.text(None, text)])])], 'x::Label', visible)

    def kind(self, name, confirmed, reported, rumoured=None):
        def count(field, value, shown=True):
            return self.part(None, [self.text(field, value)], visible=shown)
        return self.part(None, [self.part(None, [
            count('confirmedLabel', confirmed), count('rumouredLabel', rumoured or '-1', rumoured is not None),
            count('reportedLabel', reported), self.part('labelFieldContainer', [self.text('labelField', name)])])])

    def region(self, name, here=False, faded_in=False):
        return self.part(None, [
            self.part('highLightLocation', [self.text('locationField', name)], visible=faded_in),
            self.part('locationMarker', visible=here)])

    def regions_screen(self, *regions):
        stat = self.part('regionStat', [self.text(None, 'Your total discoveries'), self.text(None, '2')], 'x::Statistic')
        side = self.part(None, [self.part(None, [self.label('regionLabel', 'Inner Orion Spur'), stat])], 'x::VBox')
        self.map = self.part('regionMap', [self.part(None, regions)], 'x::GalacticRegionsContainer')
        self.screen = self.part(None, [self.part(None, [side, self.map])], 'screens::GalacticRegionsScreen')

    def row(self, name, level, place):
        facts = [
            self.part(None, [self.part(None, [self.part('paragraph', [self.text(None, f'A star in luminosity class {level}.')])])],
                      'x::TextSectionItemRenderer'),
            self.part(None, [self.part(None, [self.text('valueField', place)]), self.part(None, [self.text('labelField', 'Reported location')])],
                      'x::InfoValueButton')]
        button = self.part('toggleButton', [self.text('labelField', name)], 'x::DropDownButton')
        return self.part(None, [self.part(None, [button, self.part('list', [self.part(None, facts)], 'x::VDataPane', False)])],
                         'x::InfoDropDownItem')

    def read(self, node, short_cls, *ancestors, texts=(), toggled=False):
        obj = {'values': {'_toggled': toggled}, 'class': 'x'}
        return read(discoveries, self, node, short_cls, ancestors, texts, obj=obj)


class CodexDiscoveriesTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        self.codex = _Codex()

    def test_the_counts_say_what_they_are(self):
        self.codex.regions_screen()
        screen = (self.codex.screen, 'screens::GalacticRegionsScreen')
        for args, spoken in (
            (('Astronomical Bodies', '2', '87'), ('Astronomical Bodies', '2 confirmed', '87 reported')),
            (('Xenological', '0', '39', '0'), ('Xenological', '0 confirmed', '39 reported')),
            (('Xenological', '0', '39', '4'), ('Xenological', '0 confirmed', '4 rumoured', '39 reported')),
        ):
            reading = self.codex.read(self.codex.kind(*args), 'GalacticRegionsCategoryButton', screen)
            self.assertEqual(reading.texts, spoken)
            self.assertEqual(reading.lines, ('Selected region: Inner Orion Spur', 'Your total discoveries: 2'))
            # Space on the map moves the focus here, and only this says whose counts they are.
            self.assertEqual((reading.section_name, reading.section_label), ('codex_region:Inner Orion Spur', 'Inner Orion Spur'))

    def test_the_sums_beside_a_list_of_kinds(self):
        head = self.codex.part(None, [self.codex.label('regionLabel', 'Inner Orion Spur'), self.codex.label('rumouredValue', '-1', False),
                                      self.codex.label('reportedValue', '51'), self.codex.label('discoveriesValue', '2')])
        for name in (None, None, None, 'collectionContent'):
            head = self.codex.part(None, [self.codex.part(name, [head], 'x::VBox')])  # as deep as in the game
        screen = self.codex.part(None, [head], 'screens::CollectionScreen')
        reading = self.codex.read(self.codex.kind('G Type Star', '0', '3'), 'CollectionButton', (screen, 'screens::CollectionScreen'))
        self.assertEqual(reading.texts, ('G Type Star', '0 confirmed', '3 reported'))
        self.assertEqual(reading.lines, ('Selected region: Inner Orion Spur', 'Confirmed: 2', 'Reported: 51'))

    def test_a_region_says_its_own_name_at_once(self):
        here, other = self.codex.region('Inner Orion Spur', here=True), self.codex.region("Hawking's Gap")
        self.codex.regions_screen(here, other)
        ancestors = ((self.codex.screen, 'screens::GalacticRegionsScreen'), (self.codex.map, 'x::GalacticRegionsContainer'))
        self.assertEqual(self.codex.read(here, 'region18', *ancestors, texts=('Inner Orion Spur',)).texts,
                         ('Inner Orion Spur', 'your location', 'selected'))
        self.assertEqual(self.codex.read(other, 'region19', *ancestors, texts=('Inner Orion Spur',)).texts, ("Hawking's Gap",))
        reading = self.codex.read(other, 'region19', *ancestors)
        self.assertEqual((reading.section_name, reading.section_label), ('codex_map', 'Map of regions'))

    def test_the_window_about_one_kind(self):
        first, second = self.codex.row('G Type Star (Reported)', 'I', 'Qawar'), self.codex.row('G Type Giant (Reported)', 'II', 'Orna')
        about = self.codex.part(None, [self.codex.text(None, 'G type stars are white-yellow.')], 'x::TextSectionItemRenderer')
        pane = self.codex.part(None, [about, first, second])
        for name, cls in ((None, 'x::Box'), ('datapane', 'x::VDataPane'), (None, 'x::HBox'), ('paneContainer', 'x::VBox')):
            pane = self.codex.part(None, [self.codex.part(name, [pane], cls)])  # as deep as in the game
        popup = self.codex.part('collectionPopup', [self.codex.part(None, [
            self.codex.label('title', 'G Type Star'), self.codex.label('varietiesValue', '2'), pane])], 'x::CollectionPopup')
        ancestors = ((popup, 'x::CollectionPopup'), (second, 'x::InfoDropDownItem'))
        for toggled, state in ((False, 'closed'), (True, 'open')):
            reading = self.codex.read(second, 'DropDownButton', *ancestors, texts=('G Type Giant (Reported)',), toggled=toggled)
            self.assertEqual(reading.texts, ('G Type Giant (Reported)', state))
            self.assertEqual(reading.popup_label, 'G Type Star, Varieties: 2')
            self.assertEqual(reading.lines, (
                'A star in luminosity class II.', 'Reported location: Orna', 'G type stars are white-yellow.'))

    def test_other_screens_are_left_alone(self):
        self.assertEqual(self.codex.read(self.codex.part(None), 'Button', texts=('Back',)), Reading(texts=('Back',)))


if __name__ == '__main__':
    unittest.main()
