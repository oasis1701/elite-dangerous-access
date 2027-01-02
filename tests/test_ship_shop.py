"""Shipyard: the facts about the focused ship for Left Alt and the arrows, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.screens.ship_shop import ship_shop
from reader_calls import read
from scaleform_tree import Tree


class _Shipyard(Tree):
    def __init__(self, ship='Cobra Mk III', status_visible=False):
        super().__init__()
        about = self.part('shipText', [self.part(None, [
            self.label(ship, 'shipModelName'),
            self.label('A true multipurpose ship.\r\rIt has been designed for small-size landing pads.\r', 'shipDescription'),
        ])], 'components::ShipText')
        details = self.part('shipDetails', [self.part(None, [self.rows(
            self.row('Vessel bay\r', 'Incompatible\r', cls='x::ShipDetail'),
            self.row('Landing Pad Requirement', 'Small\r', cls='x::LandingPadSizeDetail'))])], 'components::ShipDetails')
        bar = self.part('valueBar', [], 'x::PipProgressBar', _current=5, _max=10)
        # The page of stats is hidden until the player asks for it, and holds the focused ship all the same.
        stats = self.part('shipStats', [self.part(None, [self.rows(
            self.row('Movement\r', cls='x::ShipHeaderStat'),
            self.row('Top speed\r', '[ArrowUpPos]282m/s'),
            self.row('Boost speed\r', '[ArrowDownNeg]190m/s'),
            self.part(None, [self.part(None, [self.label('Manoeuvrability\r'), bar])], 'x::ShipSliderStat', valueBar=bar),
            self.row('Hull mass\r', '180.0 t'))])], 'components::ShipStats', visible=False)
        status = self.part('shipStatus', [self.part(None, [
            self.part(None, [self.text(None, 'Unavailable')], visible=status_visible)])], 'components::ShipStatus')
        side = self.part(None, [self.part(None, [self.part(None, [details])])], 'x::HBox')
        self.area = self.part('screenArea', [self.part(None, [side, about, status, stats])], 'core.components::Canvas')

    def reference(self, obj, name, **_kwargs):
        node = obj['values'].get(name)
        found = self.objects.get(node['address']) if isinstance(node, dict) else None
        return {**found, 'own_visible': node['own_visible']} if found else super().reference(obj, name)

    def label(self, text, name=None):
        return self.part(name, [self.text(None, text)], 'core.components::Label')

    def row(self, *texts, cls='x::ShipStat'):
        return self.part(None, [self.part(None, [self.label(text) for text in texts])], cls)

    def rows(self, *rows):
        return self.part(None, [self.part(None, [self.part(None, [self.part(None, rows)], 'x::Box')])], 'x::VDataPane')

    def lines(self, texts=('Cobra Mk III', '349,718 Cr'), short_cls='ShipMenuItem', description=None):
        return read(ship_shop, self, {}, short_cls, ((self.area, 'core.components::Canvas'),), texts, description=description).lines


class ShipShopTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))

    def test_every_fact_is_a_line(self):
        self.assertEqual(_Shipyard().lines(), (
            'Vessel bay: Incompatible', 'Landing Pad Requirement: Small', 'Top speed: 282m/s, more than your ship',
            'Boost speed: 190m/s, less than your ship', 'Manoeuvrability: 5 of 10', 'Hull mass: 180.0 t',
            'A true multipurpose ship.', 'It has been designed for small-size landing pads.',
        ))

    def test_a_ship_that_can_not_be_bought_says_so_first(self):
        self.assertEqual(_Shipyard(status_visible=True).lines()[0], 'Unavailable')

    def test_the_row_says_that_a_ship_can_not_be_bought(self):
        shop, row = _Shipyard(), ('Imperial Eagle', '110,825 Cr')
        for data, spoken in (({'shipAvailable': False}, (*row, 'unavailable')), ({'shipAvailable': True}, row), (None, row)):
            self.assertEqual(read(ship_shop, shop, {}, 'ShipMenuItem', (), row, obj={'values': {'_data': data}}).texts, spoken)

    def test_the_panels_of_the_ship_before_are_not_read(self):
        self.assertEqual(_Shipyard(ship='Eagle').lines(), ('No details shown yet',))

    def test_the_arrows_never_reach_the_game(self):
        shop = _Shipyard()
        self.assertEqual(shop.lines(('Back',), 'Button'), ('Nothing more to read here',))
        self.assertEqual(shop.lines(('Purchase ship',), 'Button', 'Total: 44,800 Cr'), ('Total: 44,800 Cr',))

    def test_the_costs_of_a_purchase_are_said_on_the_purchase_button_only(self):
        # The name of the switch is the choice that is set, so 'off' behind 'Store current ship' would say the opposite.
        costs = 'Cobra Mk III, Total: 342,939 Cr'
        for name, cls, text, spoken, description in (
                ('toggleButton', 'elite.components::SwitchButton', 'Exchange current ship', ('Exchange current ship', 'toggle'), None),
                ('exitOptionsButton', 'core.components::Button', 'Back', ('Back',), None),
                ('button', 'core.components::Button', 'Exchange ship Cost: 342,939 Cr', ('Exchange ship Cost: 342,939 Cr',), costs)):
            with self.subTest(name):
                reading = read(ship_shop, _Shipyard(), {'name': name}, cls, (), (text,), description=costs)
                self.assertEqual((reading.texts, reading.description, reading.lines), (spoken, description, (costs,)))


if __name__ == '__main__':
    unittest.main()
