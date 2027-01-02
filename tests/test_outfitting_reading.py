"""Outfitting: open groups, slots, the shop's tiles, module stats and Ship Specs, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from elite_access.ui import UIProvider
from elite_access.ui.transitions import TransitionsMixin
from native.scaleform.blocks import changed_lines, page_lines
from native.scaleform.focus_extract import _extract_focused_node_hit
from native.scaleform.focus_format import format_ui_focus
from native.scaleform.models import UIFocusSnapshot, UISessionCache
from native.scaleform.screens import outfitting_reading as reading
from scaleform_tree import Tree

GENERAL = ('General', '1/4', (('221 | 322m/s', 'Speed (top | boost)'), ('43.21 | 110.54 | 17.08°/s', 'Pitch/Roll/Yaw'),
                              ('7.25 | 8.01 | 8.15Ly', 'Jump Min/Current/Max')))
CAPACITY = ('Capacity', '2/4', (('44.3 | 72.0t', 'Total Mass'), ('4.0t', 'Cargo capacity')))


class _Outfitting(Tree):
    def __init__(self, open_group='Hardpoints'):
        super().__init__()
        self.open_group = self.label(open_group)
        size = self.label('1')
        slot = self.part(None, [size], 'components::SelectedSlotInfo', slotSizeLabel=size)
        self.slots = self.part('slotsScreen', [self.open_group], 'screens::SlotsScreen', groupName=self.open_group)
        self.shop = self.part('shopCategoriesScreen', [self.open_group, slot], 'screens::ShopCategoriesScreen',
                              groupName=self.open_group, selectedSlotInfo=slot)
        self.grid = self.part(None, [], 'elite.skins::GridMenuSkin')
        self.left, self.right = self.part('statsLeft', [], 'x::VDataPane'), self.part('statsRight', [], 'x::VDataPane')
        self.title, self.indicator = self.label(''), self.part('pageIndicator', [self.text('textField', '')], 'x::Pages')
        self.specs = self.part('loadoutStats', [], 'components::LoadoutStats', pageTitle=self.title, statsLeft=self.left,
                               pageIndicator=self.indicator, statsRight=self.right, _currentPage=0)
        self.content = self.part(None, [], 'components::Content', loadoutStats=self.specs)
        self.turn(0, GENERAL, power=True)

    def reference(self, obj, name, **_kwargs):
        node = obj['values'].get(name)
        if not isinstance(node, dict) or 'address' not in node:
            raise ValueError('missing_ref')
        found = self.objects.get(node['address'])
        return {**found, 'own_visible': node['own_visible']} if found else super().reference(obj, name)

    def label(self, text):
        return self.part(None, [self.text('textField', text)], 'core.components::Label')

    def column(self, node, stats):
        inner = self.part(None, stats)
        self.kids[node['address']] = [self.part(None), self.part(None, [self.part(None, [inner])])]

    def turn(self, number, page, power=False):
        """Show a page of Ship Specs, with the power on the right or one plain stat."""
        title, indicator, stats = page
        self.texts[self.kids[self.title['address']][0]['address']] = title
        self.texts[self.kids[self.indicator['address']][0]['address']] = indicator
        lines = [self.part(None, [self.part(None, [self.text('valueField', v), self.text('labelField', n)])])
                 for v, n in stats]
        self.column(self.left, lines)
        if power:
            names = {'retractedLabel': 'Retracted', 'deployedLabel': 'Deployed', 'deployedValueField': '5.99MW',
                     'retractedValueField': '5.21MW'}
            hidden = self.text('deployedOverdrawnValueField', '9.4')
            hidden['own_visible'] = False
            readout = self.part('readout', [*(self.text(k, v) for k, v in names.items()), hidden])
            box = self.part('statsBox', [readout, self.part(None, [self.label('Total Power'), self.label('6.40MW')])])
            self.column(self.right, [self.part(None, [box])])
        else:
            self.column(self.right, [self.part(None, [self.part(None, [
                self.text('valueField', '0'), self.text('labelField', 'Cabin capacity')])])])
        self.objects[self.specs['address']]['values']['_currentPage'] = number

    def hit(self, node, *chain, cache=None, index=None):
        obj = self.objects[node['address']]
        found = _extract_focused_node_hit(
            self, node, obj, obj['class'], cache=cache, root_class='Outfitting3App', focused_index=index,
            ancestors=tuple((n, self.objects[n['address']]['class']) for n in (self.content, *chain)))
        fields = {k: v for k, v in found.items() if k in UIFocusSnapshot.__dataclass_fields__}
        return UIFocusSnapshot(screen_kind='station_service', root_class='Outfitting3App', screen_label='Outfitting', **fields)

    def group(self, name, cls='ItemSlotGroupButton'):
        return self.part(None, [self.text('labelField', name)], f'itemRenderers::{cls}', _isFocused=True)

    def slot(self, *texts, **fields):
        return self.part(None, [self.text('textField', text) for text in texts], 'itemRenderers::ItemSlot',
                         _isFocused=True, _slotSize=1, **fields)

    def tile(self, name):
        return self.part(None, [self.text('textField', name)], 'itemRenderers::ShopCategoryItem',
                         _isFocused=True, _itemName=name, _balanceCountValue='3')


class GroupTests(unittest.TestCase):
    def test_the_open_group_is_named_and_the_others_are_closed(self):
        screen = _Outfitting()
        with use_language('en'):
            guns = screen.hit(screen.group('Hardpoints'), screen.slots, index=0)
            core = screen.hit(screen.group('Core Internal'), screen.slots, index=2)
            self.assertEqual(format_ui_focus(core, prev_obs=guns), 'Core Internal, closed')
            self.assertEqual(guns.texts, ('Hardpoints', 'open'))

    def test_opening_the_focused_group_says_only_that(self):
        screen, opened = _Outfitting(), _Outfitting('Vehicle bays')
        with use_language('en'):
            before, after = (s.hit(s.group('Vehicle bays'), s.slots, index=4) for s in (screen, opened))
            self.assertEqual(format_ui_focus(after, prev_obs=before), 'open')


class SlotTests(unittest.TestCase):
    def test_the_module_comes_before_the_size_of_its_slot(self):
        self.assertEqual(self._texts('Class 2', 'Power Plant (Loaned)', '2E'),
                         ('Power Plant (Loaned)', '2E', 'class 2 slot'))
        self.assertEqual(self._texts('Class 1', 'empty Internal compartment'), ('Empty', 'class 1 slot'))
        # Other compartments take only some modules, so their name stays.
        self.assertEqual(self._texts('Class 4', 'empty Military compartment'), ('empty Military compartment', 'class 4 slot'))

    def _texts(self, *texts):
        with use_language('en'):
            return reading.slot_texts(texts)

    def test_a_slot_that_is_offered_for_a_swap(self):
        with use_language('en'):
            self.assertEqual(reading.swap_texts(('Class 1', 'Current 1G Pulse Laser (Loaned)', 'Replace')),
                             ('Pulse Laser (Loaned)', '1G', 'class 1 slot', 'Replace'))
            self.assertEqual(reading.swap_texts(('Class 2', 'Empty', 'Install here')), ('Empty', 'class 2 slot', 'Install here'))

    def test_an_empty_slot_on_the_screen(self):
        screen = _Outfitting('Optional Internal')
        with use_language('en'):
            slot = screen.hit(screen.slot('empty Internal compartment', 'Browse', _itemID=-1), screen.slots, index=2)
            self.assertEqual(format_ui_focus(slot, full=True),
                             'Outfitting, Optional Internal slots, Empty, class 1 slot')


class ShopTests(unittest.TestCase):
    def test_the_shop_says_where_it_is_and_tiles_have_no_number(self):
        screen = _Outfitting('Optional Internal')
        with use_language('en'):
            slot = screen.hit(screen.slot('empty Internal compartment', _itemID=-1), screen.slots, index=2)
            racks = screen.hit(screen.tile('Cargo Racks'), screen.shop, screen.grid, index=0)
            hangars = screen.hit(screen.tile('Planetary Vehicle Hangars'), screen.shop, screen.grid, index=4)
            group = screen.hit(screen.group('Optional Internal', 'ShopGroupButton'), screen.shop, index=4)
        with use_language('en'):
            self.assertEqual(format_ui_focus(racks, prev_obs=slot),
                             'Shop, Optional Internal, for class 1 slot, Cargo Racks, 3 available for credits')
            self.assertEqual(format_ui_focus(hangars, prev_obs=racks),
                             'Planetary Vehicle Hangars, 3 available for credits')
            # Leaving the tiles on the left must not sound like the list of slots.
            self.assertEqual(format_ui_focus(group, prev_obs=hangars), 'Shop groups, Optional Internal, open')


class IconTests(unittest.TestCase):
    def _mounted(self, screen, icon, *texts, **values):
        asset = screen.part('_child', [], f'assets::{icon}')
        icons = screen.part('moduleIcons', [screen.part('_container', [screen.part('_content', [screen.part(None, [asset])])])])
        skin = screen.part(None, [*(screen.text('textField', text) for text in texts), icons])
        return screen.part(None, [skin], _isFocused=True, **values)

    def test_a_weapon_says_its_mount_behind_its_name(self):
        screen = _Outfitting()
        with use_language('en'):
            tile = self._mounted(screen, 'WeaponModeFixedIcon', 'Beam Laser', '1E', cls='itemRenderers::ShopItem')
            self.assertEqual(screen.hit(tile, screen.grid).texts[:3], ('1E', 'Beam Laser', 'Fixed'))
            slot = self._mounted(screen, 'WeaponModeGimbalIconOwned', 'Pulse Laser (Loaned)', '1G',
                                 cls='itemRenderers::ItemSlot', _slotSize=1, _itemID=5)
            self.assertEqual(screen.hit(slot, screen.slots).texts,
                             ('Pulse Laser (Loaned)', 'Gimballed', '1G', 'class 1 slot'))
            other = self._mounted(screen, 'MercCoinsAsset', 'Cargo Rack', '1E', cls='itemRenderers::ShopItem')
            self.assertEqual(screen.hit(other, screen.grid).texts, ('1E', 'Cargo Rack'))

    def test_the_icon_for_engineering_is_a_word_and_not_said_twice(self):
        with use_language('en'):
            for drawn, spoken in (('Beam Laser(Pre-Engineered) [mod]', 'Beam Laser (Pre-Engineered)'),
                                  ('Mass [mod]: 24.00 t', 'Mass, modified: 24.00 t'),
                                  ('Pulse Laser [mod]', 'Pulse Laser, modified'),
                                  ('[mod] modifications', 'modifications'), ('Integrity: 80', 'Integrity: 80'), (None, None)):
                self.assertEqual(reading.without_icons(drawn), spoken)


class WindowTests(unittest.TestCase):
    """The window of a fitted laser, as recorded on 2026-12-26."""

    def _window(self, cls='EquippedItemPopup', **more):
        screen = _Outfitting()
        fields = {'moduleClass': '1G', 'itemName': 'Pulse Laser (Loaned)', 'itemDescription': 'Single-pulse laser weapon.',
                  'moduleIconDetails': 'Gimballed', **more}
        labels = {name: screen.label(text) for name, text in fields.items()}
        credits = screen.label('923,153 Cr')
        labels['balance'] = screen.part(None, [credits], 'components::Balance', creditsLabel=credits)
        window = screen.part(None, list(labels.values()), f'popups::{cls}', **labels)
        return screen, window

    def test_the_module_is_named_once_and_the_buttons_stay_short(self):
        screen, window = self._window()
        replace = screen.part('shopButton', [screen.text('labelField', 'Browse through available and stored modules'),
                                             screen.text('labelField', 'Replace module')],
                              'components::ButtonWithDescription', _isFocused=True)
        back = screen.part('backButton', [screen.text('labelField', 'Back')], 'core.components::Button', _isFocused=True)
        with use_language('en'):
            slot = screen.hit(screen.slot('Pulse Laser (Loaned)', '1G', _itemID=1), screen.slots, index=0)
            first, second = screen.hit(replace, window), screen.hit(back, window)
            self.assertEqual(format_ui_focus(first, prev_obs=slot),
                             'Equipped Module, 1G Pulse Laser (Loaned), Replace module, '
                             'Description: Browse through available and stored modules')
            self.assertEqual(format_ui_focus(second, prev_obs=first), 'Back')
            self.assertEqual(format_ui_focus(first, prev_obs=second), 'Replace module')
        self.assertEqual(second.reader_lines, ('1G Pulse Laser (Loaned)', 'Gimballed', 'Single-pulse laser weapon.',
                                               'Balance: 923,153 Cr'))

    def test_a_warning_is_still_spoken_when_it_appears(self):
        screen, window = self._window(warning1='Engineered modifications will be lost')
        sell = screen.part('sellButton', [screen.text('labelField', 'Sell module - 0 Cr')], 'core.components::Button', _isFocused=True)
        with use_language('en'):
            self.assertIn('Engineered modifications will be lost', format_ui_focus(screen.hit(sell, window), prev_obs=None))

    def test_the_window_for_buying_uses_the_title_of_the_game(self):
        screen, window = self._window('ShopItemPopup', title='Buy module')
        buy = screen.part('buyButton', [screen.text('labelField', '6,600 Cr'), screen.text('labelField', 'Buy and equip')],
                          'components::ButtonWithDescription', _isFocused=True)
        with use_language('en'):
            self.assertEqual(screen.hit(buy, window).popup_label, 'Buy module, 1G Pulse Laser (Loaned)')

    def test_the_switch_and_the_fate_of_the_old_module(self):
        """The mod said 'Store current module, off', although the name of the switch is the choice that is set."""
        with use_language('en'):
            for stored, name in ((True, 'Store current module'), (False, 'Sell current module')):
                screen, window = self._window('ShopItemPopup', title='Buy module')
                kept = screen.part(None, [screen.text('textField', 'Replaced module will be stored')], 'c::Label', visible=stored)
                price = screen.label('1,200 Cr')
                sold = screen.part('sellEquippedBox', [screen.label('Replaced module will be sold for'), price], 'c::VBox',
                                   visible=not stored)
                info = screen.part('selectedSlotInfo', [kept, sold], 'c::PopupSelectedSlotInfo', storeEquippedLabel=kept,
                                   sellEquippedBox=sold, sellPriceLabel=price)
                self_values = screen.objects[window['address']]['values']
                self_values['selectedSlotInfo'] = info
                switch = screen.part('storeReplacedModulesSwitch', [screen.text('labelField', name)],
                                     'core.components::SwitchButton', _isFocused=True, _switchedOn=not stored)
                hit = screen.hit(switch, window)
                self.assertEqual(hit.texts, (name, 'toggle'))
                self.assertEqual(hit.description, 'Replaced module will be stored' if stored
                                 else 'Replaced module will be sold for 1,200 Cr')

    def test_the_box_about_the_old_module_says_the_price_last(self):
        """The mod said '1,610,080 Cr: Replaced module will be sold for'."""
        screen, window = self._window('ShopItemPopup', title='Buy module')
        parts = {'replacingLabel': screen.label('Replacing FSD housing'), 'moduleClassLabel': screen.label('4A'),
                 'moduleNameLabel': screen.label('Frame Shift Drive')}
        sold = screen.part('sellEquippedBox', [screen.label('Replaced module will be sold for'), screen.part(
            'sellPriceLabel', [screen.text('textField', '1,610,080 Cr')], 'c::Label')], 'c::HBox')
        info = screen.part('selectedSlotInfo', [*parts.values(), sold], 'c::PopupSelectedSlotInfo', sellEquippedBox=sold, **parts)
        screen.objects[window['address']]['values']['selectedSlotInfo'] = info
        box = screen.part('selectedSlotInfoBox', [info], 'core.components::VBox', _isFocused=True)
        with use_language('en'):
            hit = screen.hit(box, window)
        self.assertEqual(hit.texts, ('Replacing FSD housing', '4A', 'Frame Shift Drive', 'Replaced module will be sold for 1,610,080 Cr'))
        self.assertIsNone(hit.description)

    def test_an_icon_waits_until_the_shared_label_names_it(self):
        settle = TransitionsMixin._needs_outfitting_group_settle
        icon = lambda name, text: UIFocusSnapshot('station_service', 'Outfitting3App', 'Outfitting', None, None, 'Window',
                                                  name, 'core.components::Button', (text,))
        sell = icon('sellButton', 'Sell module - 0 Cr')
        self.assertTrue(settle(sell, icon('storeButton', 'Sell module - 0 Cr')))
        self.assertFalse(settle(sell, icon('storeButton', 'Store module')))
        self.assertFalse(settle(sell, sell))


class StoredTests(unittest.TestCase):
    def test_the_list_of_stored_modules_is_not_called_a_shop(self):
        screen = _Outfitting('All modules')
        screen.objects[screen.shop['address']]['values']['_showStoredItemsOnly'] = True
        with use_language('en'):
            group = screen.hit(screen.group('All modules', 'ShopGroupButton'), screen.shop, index=0)
            tile = screen.hit(screen.tile('Power plants'), screen.shop, screen.grid, index=0)
        self.assertEqual((group.section_label, group.texts), ('Stored module groups', ('All modules', 'open')))
        self.assertEqual(tile.texts, ('Power plants',))  # the 3 for sale are left out
        self.assertTrue(tile.section_label.startswith('Stored modules, All modules'))


class StoreMultipleTests(unittest.TestCase):
    """The window with a tick box for every module, as recorded on 2026-12-26."""

    def _said(self, name, cls='StorageTreeItemRenderer', **fields):
        screen = _Outfitting()
        window = screen.part(None, [], 'popups::StoreMultiplePopup')
        names = name if isinstance(name, tuple) else (name,)
        row = screen.part(None, [screen.text('labelField', text) for text in names], f'c::{cls}', _isFocused=True, **fields)
        with use_language('en'):
            return format_ui_focus(screen.hit(row, window), prev_obs=screen.hit(row, window))

    def test_a_group_can_be_opened_and_a_module_can_not(self):
        group = {'_hasChildren': True, '_numChildNodes': 2, '_toggled': False}
        self.assertEqual(self._said('Hardpoints', _expanded=False, **group), 'Hardpoints, 2 modules, not selected, collapsed')
        laser = {'_hasChildren': False, '_numChildNodes': 0, '_expanded': False}
        self.assertEqual(self._said('1G Pulse Laser', _toggled=False, **laser), '1G Pulse Laser, not selected')
        self.assertEqual(self._said('1G Pulse Laser', _toggled=True, **laser), '1G Pulse Laser, selected')

    def test_the_button_says_its_name_first(self):
        self.assertEqual(reading.store_button(('0 modules selected', 'Store', '2/600'))[:2], ('Store', '0 modules selected'))
        with use_language('en'):
            self.assertEqual(reading.store_button(('1 module selected', 'Store', '2/600'))[2], 'storage 2 of 600')


class StatTests(unittest.TestCase):
    PLANT, THRUSTERS = ('Mass: 2.50 t', 'Power capacity: 6.40MW'), ('Mass: 2.50 t', 'Power draw: 2.00MW')

    def _read(self, name, stats, at, cache, **more):
        with mock.patch.object(reading.time, 'monotonic', return_value=at):
            return reading.stat_lines((name,), {'stats': stats, **more}, cache)

    def test_stats_of_the_module_before_are_never_given_to_the_next(self):
        cache = UISessionCache()
        self._read('Power Plant', self.PLANT, 10.0, cache)
        self.assertEqual(self._read('Thrusters', self.PLANT, 12.0, cache), ())
        self.assertEqual(self._read('Thrusters', self.PLANT, 12.2, cache), ())
        self.assertEqual(self._read('Thrusters', self.THRUSTERS, 12.4, cache, item_desc='Moves the ship.'),
                         (*self.THRUSTERS, 'Moves the ship.'))

    def test_a_module_with_the_same_stats_gets_them_after_a_moment(self):
        cache = UISessionCache()
        self._read('Docking Computer', self.PLANT, 10.0, cache)
        self.assertEqual(self._read('Docking Computer', self.PLANT, 11.5, cache), self.PLANT)


class PanelTests(unittest.TestCase):
    """The shop's panel for a burst laser, which has more than 12 stats and a hidden box for an effect."""

    def _shop(self, stats=45):
        screen = _Outfitting()
        rows = [screen.part(None, [screen.text('valueField', f'{n} t'), screen.text('labelField', f'Stat {n}')], 'itemRenderers::StatLine')
                for n in range(stats)]
        pane = screen.part('itemStatsScrollPane', [screen.part(None, rows)], 'core.components::ScrollPane')
        effect = screen.label('Regeneration Sequence')
        box = screen.part('effectDetails', [effect], 'core.components::VBox', visible=False)
        name, about = screen.label('Burst Laser'), screen.label('Multiple-pulse laser weapon on a fixed mount.')
        info = screen.part('infoBox', [name, about, pane, box], 'components::ShopItemDetailsPanel', itemName=name,
                           itemDescription=about, itemStatsScrollPane=pane, effectDetails=box, effectName=effect)
        size, credits = screen.label('1'), screen.label('923,153 Cr')
        slot = screen.part('selectedSlotInfo', [size, credits], 'x::SelectedSlotInfo', slotSizeLabel=size, creditsValue=credits)
        browser = screen.part('shopBrowserScreen', [info, slot], 'screens::ShopBrowserScreen', infoBox=info, selectedSlotInfo=slot)
        tile = screen.part(None, [screen.text('textField', 'Burst Laser'), screen.text('textField', '1F')],
                           'itemRenderers::ShopItem', _isFocused=True, _cost=4400, _isStored=False, _isMercCoinsActive=False)
        return screen, browser, tile

    def test_the_line_comes_from_the_tile_and_the_stats_follow(self):
        (screen, browser, tile), cache = self._shop(), UISessionCache()
        with use_language('en'), mock.patch.object(reading.time, 'monotonic', side_effect=lambda: self.now):
            self.now = 10.0
            first = screen.hit(tile, browser, cache=cache, index=0)
            self.assertEqual(first.texts, ('1F', 'Burst Laser', '4,400 Cr', 'Fits (slot 1)'))
            self.assertIsNone(first.description)
            # Left Alt and the arrows stay with the mod although nothing is known yet.
            self.assertEqual(first.reader_lines, ('No stats shown yet',))
            for self.now in (10.3, 11.5):
                later = screen.hit(tile, browser, cache=cache, index=0)
            self.assertEqual(later.texts, first.texts)
            self.assertEqual(len(later.reader_lines), 46)
            self.assertEqual(later.reader_lines[-1], 'Multiple-pulse laser weapon on a fixed mount.')

    def test_a_module_that_fits_nowhere_says_so_in_its_first_line(self):
        for slots, equipped, last in ((0, False, 'Incompatible slot'), (1, False, 'Smaller than slot 1'), (0, True, 'Smaller than slot 1')):
            (screen, browser, tile), cache = self._shop(), UISessionCache()
            self.assertEqual(screen.texts[screen.kids[tile['address']][1]['address']], '1F')
            screen.texts[screen.kids[tile['address']][1]['address']] = '0F'
            screen.objects[tile['address']]['values'].update(_availableItemSlots=slots, _isEquipped=equipped)
            with self.subTest(slots=slots, equipped=equipped), use_language('en'), \
                    mock.patch.object(reading.time, 'monotonic', side_effect=lambda: self.now):
                self.now = 10.0
                first = screen.hit(tile, browser, cache=cache, index=0)
                self.assertEqual(first.texts[-1], last)
                for self.now in (10.3, 11.5):
                    later = screen.hit(tile, browser, cache=cache, index=0)
                self.assertEqual(later.texts, first.texts)  # the same line, so it is not spoken again

    def test_a_module_stored_elsewhere_is_not_refused(self):
        """The game counts no slots for it until it is here, and shows no refusal either."""
        for status, last in ((0, 'Incompatible slot'), (1, 'Fits (slot 1)')):
            screen, browser, tile = self._shop()
            screen.objects[tile['address']]['values'].update(
                _availableItemSlots=0, _isEquipped=False, _isStored=True, _storageStatus=status)
            with self.subTest(status=status), use_language('en'):
                self.assertEqual(screen.hit(tile, browser, index=0).texts[-1], last)

    def test_what_the_panel_adds_later_is_spoken_alone_and_cuts_nothing(self):
        def tile(*more, index=0):
            return UIFocusSnapshot('station_service', 'Outfitting3App', 'Outfitting', None, None, None, None,
                                   'itemRenderers::ShopItem', ('1E', 'Cargo Rack', '750 Merc Coins', *more), focused_index=index)
        with use_language('en'):
            self.assertEqual(format_ui_focus(tile('Insufficient Merc Coin.'), prev_obs=tile()), 'Insufficient Merc Coin.')
            self.assertIn('Cargo Rack', format_ui_focus(tile('Insufficient Merc Coin.'), prev_obs=tile(index=1)))
            self.assertIn('Cargo Rack', format_ui_focus(tile('Insufficient Merc Coin.'), prev_obs=tile(), full=True))

    def test_an_effect_the_module_does_not_have_is_not_read(self):
        screen, browser, tile = self._shop()
        with use_language('en'):
            hit = screen.hit(tile, browser, index=0)
        self.assertNotIn('Regeneration', ' '.join((*hit.reader_lines, hit.description)))

    def test_a_key_press_does_not_lose_the_lines(self):
        """Any key drops the live reading for a moment. The arrow then went to the game and moved the focus."""
        def tile(*lines):
            return UIFocusSnapshot('station_service', 'Outfitting3App', 'Outfitting', None, None, None, None,
                                   'itemRenderers::ShopItem', ('1F', 'Burst Laser'), focused_index=0, reader_lines=lines)
        provider = UIProvider('.', host_check=lambda *a, **k: True)
        provider._gui_focus = 5
        provider._current_snapshot = provider._prev_announced = tile('No stats shown yet')
        provider._announced_sig = provider._prev_announced.signature
        self.assertFalse(provider._publish(tile('Mass: 2.00 t', 'Integrity: 40'), time.monotonic_ns(), None))
        provider._clear_live_locked(keep_history=True)
        self.assertEqual(provider.current_reader_lines(), ('Mass: 2.00 t', 'Integrity: 40'))

    def test_the_arrows_never_reach_the_game_in_outfitting(self):
        screen = _Outfitting()
        with use_language('en'):
            self.assertEqual(screen.hit(screen.tile('Cargo Racks'), screen.shop, screen.grid, index=0).reader_lines,
                             ('Nothing more to read here',))


class ChangeTests(unittest.TestCase):
    """The arrows beside the stats, which say what a module changes. Recorded in the shop on 2026-12-30."""

    def _stat(self, screen, label, value, benefit):
        return screen.part(None, [screen.text('valueField', value), screen.text('labelField', label)],
                           'itemRenderers::StatLine', _benefit=benefit)

    def test_each_arrow_says_its_direction_and_whether_that_is_good(self):
        screen = _Outfitting()
        rows = (('Optimised mass', '585.0 t', 1), ('Integrity', '46', -1), ('Power draw', '0.14MW', 2), ('Boot time', '10s', -2),
                ('Mass', '10.00 t', 0), ('Supercruise Overcharge', 'Unavailable', -1), ('Thermal load', '18.0/s', None))
        page = screen.part(None, [self._stat(screen, *row) for row in rows])
        with use_language('en'):
            lines = page_lines(screen, page)
            self.assertEqual(lines, (
                'Optimised mass: 585.0 t, higher, better', 'Integrity: 46, lower, worse', 'Power draw: 0.14MW, lower, better',
                'Boot time: 10s, higher, worse', 'Mass: 10.00 t', 'Supercruise Overcharge: Unavailable, worse', 'Thermal load: 18.0/s'))
            self.assertEqual(changed_lines(lines), (*lines[:4], lines[5]))

    def test_the_window_for_buying_says_what_changes_on_the_ship_and_on_the_module(self):
        screen = _Outfitting()
        general = [self._stat(screen, 'Speed (top | boost)', '329 | 465m/s', 0),
                   self._stat(screen, 'Jump Min/Current/Max', '19.84 | 27.24 | 28.84Ly', 1)]
        screen.column(screen.left, general)
        readout = screen.part('readout', [screen.text(name, text) for name, text in (
            ('retractedLabel', 'Retracted'), ('deployedLabel', 'Deployed'), ('deployedValueField', '14.16MW'),
            ('retractedValueField', '11.54MW'))], 'components::PowerConsumption', _powerDrawRetractedBenefit=-2, _powerDrawDeployedBenefit=0)
        total = screen.part(None, [screen.label('Total Power'), screen.label('15.60MW')])
        box = screen.part(None, [screen.part('statsBox', [readout, total])], 'components::PowerConsumptionStats', _powerAvailableBenefit=1)
        screen.column(screen.right, [box])
        pane = screen.part('itemStatsScrollPane', [screen.part(None, [
            self._stat(screen, 'Mass', '10.00 t', 0), self._stat(screen, 'Optimised mass', '585.0 t', 1)])], 'c::ScrollPane')
        name = screen.label('Frame Shift Drive (SCO)')
        info = screen.part('infoBox', [name, pane], 'components::ShopItemDetailsPanel', itemName=name, itemStatsScrollPane=pane)
        shop = screen.part('shopBrowserScreen', [info], 'screens::ShopBrowserScreen', infoBox=info)
        screen.objects[screen.content['address']]['values']['shopBrowserScreen'] = shop
        labels = {field: screen.label(text) for field, text in (
            ('title', 'Buy module'), ('moduleClass', '4A'), ('itemName', 'Frame Shift Drive (SCO)'), ('itemDescription', 'A ship drive.'))}
        window = screen.part(None, list(labels.values()), 'popups::ShopItemPopup', **labels)
        buy = screen.part('buyButton', [screen.text('labelField', 'Buy and equip')], 'c::ButtonWithDescription', _isFocused=True)
        with use_language('en'):
            self.assertEqual(screen.hit(buy, window).reader_lines, (
                '4A Frame Shift Drive (SCO)', 'Jump: Min 19.84, Current 27.24, Max 28.84Ly, higher, better',
                'Total Power 15.60MW, higher, better', 'Retracted 11.54MW, higher, worse', 'Optimised mass: 585.0 t, higher, better',
                'A ship drive.'))
            # The stats of another module behind the window are never given to this one.
            screen.texts[screen.kids[name['address']][0]['address']] = 'Thrusters'
            self.assertNotIn('Optimised', ' '.join(screen.hit(buy, window).reader_lines))


class SpecsTests(unittest.TestCase):
    def test_a_page_that_the_game_reset_while_outfitting_was_closed_is_not_read(self):
        screen, cache = _Outfitting(), UISessionCache()
        group = screen.group('Hardpoints')
        with use_language('en'), mock.patch.object(reading.time, 'monotonic', side_effect=lambda: self.now):
            self.now = 10.0
            screen.turn(1, CAPACITY)
            screen.hit(group, screen.slots, cache=cache, index=0)
            screen.turn(0, GENERAL, power=True)
            for self.now in (14.0, 14.2, 14.4):
                self.assertIsNone(screen.hit(group, screen.slots, cache=cache, index=0).aside)

    def test_a_turned_page_is_read_once_and_the_focus_is_not_repeated(self):
        screen, cache = _Outfitting(), UISessionCache()
        group = screen.group('Hardpoints')
        with use_language('en'):
            first = screen.hit(group, screen.slots, cache=cache, index=0)
            self.assertIsNone(first.aside)
            screen.turn(1, CAPACITY)
            # One reading can mix two pages, so the first is not spoken.
            self.assertIsNone(screen.hit(group, screen.slots, cache=cache, index=0).aside)
            second = screen.hit(group, screen.slots, cache=cache, index=0)
            self.assertEqual(format_ui_focus(second, prev_obs=first),
                             'Capacity, page 2 of 4. Total Mass: 44.3 of 72.0t. Cargo capacity: 4.0t. Cabin capacity: 0')
            self.assertNotEqual(first.signature, second.signature)
            again = screen.hit(group, screen.slots, cache=cache, index=0)
            self.assertEqual(again.signature, second.signature)
            other = screen.hit(screen.group('Core Internal'), screen.slots, cache=cache, index=2)
            self.assertEqual(format_ui_focus(other, prev_obs=second), 'Core Internal, closed')
            screen.turn(0, GENERAL, power=True)
            for _reading in range(2):
                back = screen.hit(group, screen.slots, cache=cache, index=0)
            self.assertEqual(back.aside, (
                'General, page 1 of 4. Speed: top 221, boost 322m/s. Pitch 43.21, Roll 110.54, Yaw 17.08°/s. '
                'Jump: Min 7.25, Current 8.01, Max 8.15Ly. Total Power 6.40MW. Retracted 5.21MW. Deployed 5.99MW'))

    def lines(self, screen, cache, node, *, at, readings=6):
        """What the arrows read after the player rested on something for about a second."""
        for step in range(readings):
            self.now = at + step * 0.2
            shot = screen.hit(node, screen.slots, cache=cache, index=0)
        return shot.reader_lines

    def test_the_arrows_read_the_open_page_where_nothing_else_is_to_read(self):
        screen, cache = _Outfitting(), UISessionCache()
        capacity = ('Capacity, page 2 of 4', 'Total Mass: 44.3 of 72.0t', 'Cargo capacity: 4.0t', 'Cabin capacity: 0')
        with use_language('en'), mock.patch.object(reading.time, 'monotonic', side_effect=lambda: self.now):
            group, empty = screen.group('Hardpoints'), screen.slot('Class 1', 'Empty', _itemID=-1)
            for at, node in ((10.0, group), (11.2, empty)):
                self.assertEqual(self.lines(screen, cache, node, at=at)[:2], ('General, page 1 of 4', 'Speed: top 221, boost 322m/s'))
            screen.turn(1, CAPACITY)
            self.assertEqual(self.lines(screen, cache, group, at=12.4), capacity)

    def test_on_a_module_the_arrows_read_the_page_only_after_the_player_turned_it_there(self):
        screen, cache = _Outfitting(), UISessionCache()
        guns, plant = (screen.slot(name, '1E', _itemID=7) for name in ('Pulse Laser', 'Power Plant'))
        details = {'stats': ('Mass: 2.00 t', 'Integrity: 40')}
        with use_language('en'), mock.patch.object(reading.time, 'monotonic', side_effect=lambda: self.now), \
                mock.patch('native.scaleform.screens.outfitting_rows._peek_shop_item_details', return_value=details):
            self.assertEqual(self.lines(screen, cache, guns, at=10.0, readings=12), details['stats'])
            screen.turn(1, CAPACITY)
            self.assertEqual(self.lines(screen, cache, guns, at=12.4)[0], 'Capacity, page 2 of 4')
            self.assertEqual(self.lines(screen, cache, plant, at=13.6, readings=12), details['stats'])
            self.assertEqual(self.lines(screen, cache, guns, at=16.0, readings=12), details['stats'])

    def test_a_module_whose_stats_are_not_drawn_yet_does_not_read_the_page(self):
        screen, cache = _Outfitting(), UISessionCache()
        with use_language('en'), mock.patch.object(reading.time, 'monotonic', side_effect=lambda: self.now), \
                mock.patch('native.scaleform.screens.outfitting_rows._peek_shop_item_details', return_value={}):
            self.assertEqual(self.lines(screen, cache, screen.slot('Pulse Laser', '1E', _itemID=7), at=10.0), ('No stats shown yet',))


if __name__ == '__main__':
    unittest.main()
