"""Starport Services: the header for the arrows, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.screens.station_header import station_header
from reader_calls import read
from scaleform_tree import Tree


class StationHeaderTests(unittest.TestCase):
    LINES = ('Brendon Cox: Welcome, Commander.', 'Operational Status: Normal', 'Coelho Station, Matet system, Inner Orion Spur',
             "Faction: Pilots' Federation Administration", 'Faction State: None', 'Influence: 100%', 'Local reputation: Friendly',
             'Landing pad 21', 'Ship: Sidewinder, AL-16S', 'Repair: 95%', 'Fuel: 100%', 'Balance: 915,572 Cr, 97 Arx, 0 Merc Coins')

    def setUp(self):
        self.enterContext(use_language('en'))
        self.t = Tree()

    def screen(self, status='Normal'):
        t = self.t

        def box(name, text):
            return t.part(name, [t.text('_textField', text)])

        def gauge(name, text):
            return t.part(name, [t.part('valueContainer', [t.text('backgroundLabel', '0' + text), t.text('valueLabel', text)])])

        info = t.part('stationInfo', [
            t.part('factionDetails', [box('factionStateLocLabel', 'Faction State'), t.text('factionStateValueLabel', 'None'),
                                      box('systemInfluenceLocLabel', 'Influence'), t.text('influenceValueLabel', '100%')]),
            t.text('infoLabel', "Pilots' Federation Administration"), t.text('repQuoteLabel', 'Welcome, Commander.'), t.text('repLabel', 'Brendon Cox')])
        header = [info, box('statusValueField', status), t.text('operationalStatusHeading', 'Operational Status'),
                  box('locationNameLabel', 'Coelho Station'), box('locationAdditionalInfoLabel', 'Inner Orion Spur'), box('locationSubLabel', 'Matet system')]
        you = [t.text('localRepHeadingLabel', 'Local reputation'), t.text('localRepValueLabel', 'Friendly'), t.text('creditsLabel', '915,572 Cr'),
               t.text('arxLabel', '97'), t.text('mercCoinsLabel', '0')]
        ship = [t.text('landingPadLabel', 'LANDING PAD 21'), t.text('shipIDLabel', 'AL-16S'), t.text('shipNameLabel', 'Sidewinder'),
                gauge('repairStatusComp', '95%'), gauge('fuelStatusComp', '100%')]
        buttons = t.part('navigation', [t.text('infoLabel', 'Agriculture')])
        deep = t.part(None, [t.part(None, [buttons, *header]), t.part('statusPanel', [t.part(None, you), t.part(None, ship)])])
        for _level in range(12):
            deep = t.part(None, [deep])
        return ((t.part('root', [deep], 'x::StationMenu2App'), 'x::StationMenu2App'),)

    def on(self, around, **given):
        return read(station_header, self.t, {'address': 1}, 'NavigationStationButton', around, ('Mission Board',), **given)

    def test_the_arrows_read_everything_around_the_buttons(self):
        reading = self.on(self.screen())
        self.assertEqual((reading.texts, reading.section_label, reading.lines), (('Mission Board',), None, self.LINES))

    def test_a_station_in_trouble_says_so_at_once(self):
        reading = self.on(self.screen('Under Attack'))
        self.assertEqual(reading.section_label, 'Operational Status: Under Attack')

    def test_windows_and_other_pages_keep_their_own_lines(self):
        self.assertEqual(self.on(self.screen(), popup_label='Coelho Station').lines, ())
        self.assertEqual(self.on(self.screen(), lines=('One',)).lines, ('One',))
        self.assertEqual(self.on(((self.t.part('root'), 'x::StationMenu2App'),)).lines, ())


if __name__ == '__main__':
    unittest.main()
