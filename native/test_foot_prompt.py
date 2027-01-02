"""What the display on foot offers, such as "Press [E] to Board Ship"."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest import mock

from native.scaleform.hud.ship_computer import _OVERLAY_CLASSES, _SHIP_COMPUTER_APP_CLASSES, _read_foot_label, _read_foot_prompt

HERE = 'native.scaleform.hud.ship_computer.'


def prompt(texts, *, shown=True):
    root = {'own_visible': shown}
    with mock.patch(HERE + '_display_node_with_name', return_value=root), \
            mock.patch(HERE + 'parts_by_name', return_value={'notificationsStack': {'stack': 1}}), \
            mock.patch(HERE + 'texts_by_name', side_effect=lambda _g, node: texts if node == {'stack': 1} else {}):
        return _read_foot_prompt(SimpleNamespace(), root, 1)


class FootPromptTests(unittest.TestCase):
    def test_title_and_message(self):
        self.assertEqual(prompt({'messageField': 'Press [E] to Board Ship', 'titleField': 'Sidewinder'}), 'Sidewinder, Press [E] to Board Ship')

    def test_one_of_them_is_enough(self):
        self.assertEqual(prompt({'messageField': 'Press [E] to open'}), 'Press [E] to open')

    def test_nothing_without_texts_or_while_hidden(self):
        self.assertIsNone(prompt({}))
        self.assertIsNone(prompt({'titleField': 'Sidewinder'}, shown=False))

    def test_the_label_beside_a_thing(self):
        def label(**parts):
            with mock.patch(HERE + '_display_node_with_name', return_value={}), mock.patch(HERE + 'parts_by_name', return_value=parts), \
                    mock.patch(HERE + 'text_below', side_effect=lambda _g, part: part or ''):
                return _read_foot_label(SimpleNamespace(), {}, 1)
        self.assertEqual(label(binding='[E]', action='Interact', objectName='Express Lift', state='', objectState=''), 'Express Lift, Interact, [E]')
        self.assertEqual(label(binding='[E]', action='Open', objectName='Door', objectState='Locked'), 'Door, Locked, Open, [E]')
        self.assertIsNone(label())
        self.assertIsNone(label(state='something else'))

    def test_it_is_looked_for_beside_the_other_overlays(self):
        self.assertIn('HumanoidHUDApp', _OVERLAY_CLASSES)
        self.assertLess(_OVERLAY_CLASSES, _SHIP_COMPUTER_APP_CLASSES)


if __name__ == '__main__':
    unittest.main()
