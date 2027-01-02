"""The names of the buttons on the Galaxy Map and the System Map, which each button carries as a key."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access.ui.reader import resolve_wanted_words
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens.map_card import open_card
from native.scaleform.screens.map_ui import map_drawer, map_screen


def button(label: str, *, icon: str = '', selectable: bool | None = None, toggled: bool = False, side: str = 'LHS') -> tuple[dict, dict]:
    data = {'label': label, 'subLabel': '', 'iconString': icon, **({} if selectable is None else {'selectable': selectable})}
    node = {'address': 1, 'owner_slot': 1, 'name': None, 'kind': 'container', 'own_visible': True}
    return node, {'as3': 2, 'traits': 1, 'owner_slot': 1, 'display': 1, 'class': f'{side}MenuButton', 'own_visible': True, 'values': {'_data': data, '_toggled': toggled}}


def read(node: dict, obj: dict, cache: UISessionCache, texts: tuple[str, ...] = ()) -> Reading:
    focus = Focus(graph=SimpleNamespace(nodes={1: node}), node=node, obj=obj, cls=obj['class'], root_class='MapUIApp', cache=cache)
    reading = Reading(texts=texts)
    map_screen(focus, reading)
    map_drawer(focus, reading)
    return reading


class MapButtonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cache = UISessionCache(0x140000000)
        self.cache.words.update({'$GALAXY_MAP_INFO_Factions;': 'Factions', '$SQUADRON; $Bodies;': 'Squadron Bodies', '$Fleet;': 'Local Fleet', '$Gone;': ''})

    def test_an_open_panel_does_not_change_the_name_of_its_button(self) -> None:
        self.assertEqual(read(*button('$GALAXY_MAP_INFO_Factions;', icon='GM_Government', toggled=True), self.cache).texts, ('Factions',))
        self.assertEqual(read(*button('$SQUADRON; $Bodies;', icon='BM_BodiesSquadron'), self.cache).texts, ('Squadron Bodies',))

    def test_a_number_on_the_button_stays(self) -> None:
        self.assertEqual(read(*button('$Fleet;', icon='GM_StoredShips'), self.cache, ('3',)).texts, ('Local Fleet', '3'))

    def test_a_key_without_a_word_is_asked_for_once_and_the_icon_names_the_button(self) -> None:
        found = read(*button('$New;', icon='GM_Government'), self.cache)
        self.assertEqual((found.texts, self.cache.words_wanted), (('Government',), {'$New;'}))
        self.cache.words_wanted.clear()
        self.assertEqual(read(*button('$Gone;', icon='GM_Government'), self.cache).texts, ('Government',))
        self.assertEqual(self.cache.words_wanted, set())

    def test_a_button_that_can_not_be_opened_is_unavailable(self) -> None:
        self.assertIs(read(*button('$Fleet;', selectable=False), self.cache).enabled, False)
        self.assertIsNone(read(*button('$Fleet;', selectable=True), self.cache).enabled)
        self.assertIsNone(read(*button('$Fleet;'), self.cache).enabled)
        # A button that says why it can not be used needs no more than that.
        self.assertIsNone(read(*button('$Fleet;', selectable=False), self.cache, ('Current location', 'Local Fleet')).enabled)
        self.assertIs(read(*button('$Fleet;', selectable=False), self.cache, ('Local Fleet', '0')).enabled, False)

    def test_the_words_are_looked_up_after_the_reading(self) -> None:
        self.cache.words_wanted |= {'$A;', '$Nothing;'}
        self.assertTrue(resolve_wanted_words(self.cache, lambda keys: {'$A;': 'Alpha\x00'}, 0.0))
        self.assertEqual((self.cache.words['$A;'], self.cache.words['$Nothing;'], self.cache.words_wanted), ('Alpha', '', set()))
        self.assertFalse(resolve_wanted_words(self.cache, lambda keys: {}, 0.0))

    def test_a_failed_look_up_is_tried_again_later_and_never_kept(self) -> None:
        tries = []

        def fail(keys):
            tries.append(keys)
        for turn in range(200):  # one reading every 30 ms
            self.cache.words_wanted.add('$A;')
            self.assertFalse(resolve_wanted_words(self.cache, fail, turn * 0.03))
        self.assertTrue(3 <= len(tries) <= 12, len(tries))
        self.assertNotIn('$A;', self.cache.words)
        self.cache.words_wanted.add('$A;')
        self.assertTrue(resolve_wanted_words(self.cache, lambda keys: {'$A;': 'Alpha'}, 100.0))
        self.assertEqual(self.cache.words['$A;'], 'Alpha')


class OpenCardTests(unittest.TestCase):
    """The card on the right while the pointer is on the map."""

    def test_it_is_read_again_soon_and_at_once_for_another_page(self) -> None:
        cache, read = UISessionCache(0x140000000), []

        def lines(name):
            return lambda: read.append(name) or (name,)
        self.assertEqual(open_card(cache, 1, lines('A'), 0.0), ('A',))
        self.assertEqual(open_card(cache, 1, lines('A2'), 0.1), ('A',))
        self.assertEqual(open_card(cache, 2, lines('B'), 0.15), ('B',))
        self.assertEqual(open_card(cache, 2, lines('B2'), 0.6), ('B2',))
        self.assertEqual(open_card(cache, None, lines('x'), 0.7), ())
        self.assertEqual(read, ['A', 'B', 'B2'])

    def test_a_card_that_can_not_be_read_leaves_the_pointer_alone(self) -> None:
        def broken():
            raise ValueError
        self.assertEqual(open_card(UISessionCache(0x140000000), 1, broken, 0.0), ())

        def moved():
            raise PacketAnchorChanged(1, 'x')
        with self.assertRaises(PacketAnchorChanged):  # the whole reading is worth nothing then
            open_card(UISessionCache(0x140000000), 1, moved, 0.0)


if __name__ == '__main__':
    unittest.main()
