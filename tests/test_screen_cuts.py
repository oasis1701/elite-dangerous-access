"""Screens that speak only part of a list say how much is left, and the arrows read all of it."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from elite_access.i18n import use_language
from elite_access.protocol import SpeechMessage
from native.scaleform import cuts
from native.scaleform.dom import _collect_named_texts, _collect_structured_texts
from native.scaleform.focus_format import format_ui_focus
from native.scaleform.models import UIFocusSnapshot


class _Menu:
    def __init__(self, children):
        self._children = children

    def children(self, _node):
        return self._children

    def text(self, node):
        return node['text']


def _graph(texts, hidden=0):
    kids = [{'address': 0x100 + i, 'kind': 'text', 'name': '', 'text': '', 'own_visible': False} for i in range(hidden)]
    kids += [{'address': 0x9000 + i, 'kind': 'text', 'name': f't{i}', 'text': text, 'own_visible': True}
             for i, text in enumerate(texts)]
    return SimpleNamespace(menu=_Menu(kids)), {'address': 1, 'kind': 'container', 'name': 'list'}


def _snap(texts, description=None, more=0, lines=()):
    return UIFocusSnapshot(
        screen_kind='map_ui', root_class='MapUIApp', screen_label='Galaxy Map', section_name=None,
        section_label=None, popup_label=None, control_name=None, control_class='VBox',
        texts=texts, description=description, more=more, reader_lines=lines,
    )


class ScreenCutTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        cuts._noted.clear()
        cuts.take_limit_notes()

    def test_texts(self):
        graph = SimpleNamespace()
        full = tuple(f'Row {i}' for i in range(13))
        texts = cuts.spoken_part(graph, full, 10)
        more, lines = cuts.more_and_lines(graph, texts, 'A blue star.')
        self.assertEqual((more, lines), (3, (*full, 'A blue star.')))
        spoken = format_ui_focus(_snap(texts, 'A blue star.', more, lines))
        self.assertIn('Row 9, and 3 more, Description: A blue star.', spoken)
        # A list that is still loading must not be spoken again each time it grows.
        self.assertEqual(_snap(texts, more=3).signature, _snap(texts, more=4).signature)

    def test_a_text_that_was_replaced_later_leaves_no_trace(self):
        graph = SimpleNamespace()
        cuts.spoken_part(graph, ('A', 'B', 'C'), 1)
        self.assertEqual(cuts.more_and_lines(graph, ('Close',), None), (0, ()))
        self.assertEqual(cuts.more_and_lines(SimpleNamespace(), ('A',), 'B'), (0, ()))

    def test_descriptions(self):
        graph = SimpleNamespace()
        parts = cuts.spoken_desc(graph, ['Speed: 200', 'Boost: 300', 'Mass: 25', 'Seats: 1'], 2)
        self.assertEqual(parts, ['Speed: 200', 'Boost: 300', 'and 2 more'])
        more, lines = cuts.more_and_lines(graph, ('Sidewinder',), ', '.join(parts))
        self.assertEqual((more, lines), (0, ('Sidewinder', 'Speed: 200', 'Boost: 300', 'Mass: 25', 'Seats: 1')))

    def test_a_line_that_is_too_long_can_still_be_spoken(self):
        article = 'This is one sentence of the article. ' * 200
        spoken = format_ui_focus(_snap(('Article',), article))
        SpeechMessage(spoken, 50, 'test')
        self.assertTrue(spoken.endswith(', and more'))
        _more, lines = cuts.more_and_lines(SimpleNamespace(), ('Article',), article)
        self.assertEqual(len(lines), 201)

    def test_a_memory_read_that_stops_early_is_noted_once(self):
        for collect, name in ((_collect_named_texts, 'named_texts'), (_collect_structured_texts, 'structured_texts')):
            graph, node = _graph([f'Row {i}' for i in range(30)], hidden=60)
            collect(graph, node, max_nodes=31)
            self.assertEqual(cuts.take_limit_notes(), [])
            collect(graph, node, max_nodes=20)
            collect(graph, node, max_nodes=20)
            self.assertEqual(cuts.take_limit_notes(), [{'reader': name, 'part': 'list', 'limit': 20}])


if __name__ == '__main__':
    unittest.main()
