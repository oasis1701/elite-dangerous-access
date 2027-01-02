"""Left Alt + arrows read the Details pop-up line by line."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

from elite_access.dashboard import VK_DOWN, VK_UP
from elite_access.dashboard_input import DashboardKeyGate
from elite_access.line_reader import LineReader, split_lines
from elite_access.runtime.hotkeys import HotkeysMixin
from elite_access.ui import UIProvider
from native.scaleform.models import UIFocusSnapshot

DETAILS = ('Has Rings: Yes. Mapped: No. A planetary body with rings. '
           "To learn more check the Pilot's Handbook links below.")
LINES = ('Has Rings: Yes.', 'Mapped: No.', 'A planetary body with rings.',
         "To learn more check the Pilot's Handbook links below.")
ALT = {'live_modifiers': (True, False, False), 'alt_sides': (True, False)}


def _snap(button='Lock destination', description=DETAILS, popup='Details', root='CockpitExternalPanelApp'):
    return UIFocusSnapshot(
        screen_kind='cockpit_panel', root_class=root, screen_label='External Panel', section_name=None,
        section_label=None, popup_label=popup, control_name=None, control_class='components::IconOnlyButton',
        texts=(button,), description=description,
    )


class LineReaderTests(unittest.TestCase):
    def test_split_keeps_facts_sentences_numbers_and_abbreviations_whole(self):
        self.assertEqual(split_lines(DETAILS), LINES)
        self.assertEqual(split_lines('Distance: 4.5 Ly. Allegiance: Dr. A. Smith. Done'),
                         ('Distance: 4.5 Ly.', 'Allegiance: Dr. A. Smith.', 'Done'))
        self.assertEqual(split_lines('Star Class: K. Mapped: No.'), ('Star Class: K.', 'Mapped: No.'))
        self.assertEqual(split_lines('첫 문장입니다. 둘째 문장입니다.\n셋째'), ('첫 문장입니다.', '둘째 문장입니다.', '셋째'))
        self.assertEqual(split_lines('Really? Yes! "Quoted." End'), ('Really?', 'Yes!', '"Quoted."', 'End'))
        self.assertEqual((split_lines(None), split_lines('  ')), ((), ()))

    def test_ends_repeat_the_line_and_keep_the_place(self):
        reader = LineReader()
        self.assertIsNone(reader.move(1))
        self.assertTrue(reader.set_text(DETAILS))
        self.assertEqual((reader.move(-1), reader.move(-1)), (LINES[0], LINES[0]))
        self.assertEqual(tuple(reader.move(1) for _ in LINES[1:]), LINES[1:])
        self.assertEqual((reader.move(1), reader.move(1)), (LINES[-1], LINES[-1]))
        reader.set_text(DETAILS)
        self.assertEqual(reader.move(-1), LINES[-2])
        reader.set_text(None)
        reader.set_text(DETAILS)
        self.assertEqual(reader.move(1), LINES[0])

    def test_gate_claims_arrows_only_with_text_and_plain_left_alt(self):
        gate = DashboardKeyGate()
        self.assertFalse(gate.handle_key(VK_DOWN, True, **ALT))
        gate.configure(line_reader_active=True)
        for vk, command in ((VK_DOWN, 'hud:line_next'), (VK_UP, 'hud:line_previous')):
            self.assertTrue(gate.handle_key(vk, True, **ALT))
            self.assertTrue(gate.handle_key(vk, True, **ALT))  # auto-repeat
            self.assertTrue(gate.handle_key(vk, False, **ALT))
            self.assertEqual(gate.commands.get_nowait(), command)
        for mods, sides in (((False,) * 3, (False, False)), ((True, False, False), (False, True)),
                            ((True, True, False), (True, False)), ((True, False, True), (True, False))):
            self.assertFalse(gate.handle_key(VK_DOWN, True, live_modifiers=mods, alt_sides=sides))
        self.assertFalse(gate.handle_key(0x25, True, **ALT))  # Left arrow stays with the game.
        # Losing the game window releases the keys until the worker finds text again.
        gate.force_close()
        self.assertFalse(gate.handle_key(VK_DOWN, True, **ALT))
        self.assertTrue(gate.commands.empty())

    def test_the_galaxy_map_leaves_letters_alone_but_not_the_arrows(self):
        gate = DashboardKeyGate()
        gate.configure(text_input_blocked=True)
        self.assertFalse(gate.handle_key(VK_DOWN, True, **ALT))
        gate.configure(line_reader_active=True)
        self.assertTrue(gate.handle_key(VK_DOWN, True, **ALT))
        self.assertEqual(gate.commands.get_nowait(), 'hud:line_next')
        gate.handle_key(VK_DOWN, False, **ALT)
        self.assertFalse(gate.handle_key(ord('T'), True, **ALT))
        self.assertFalse(gate.handle_key(VK_DOWN, True, live_modifiers=(False,) * 3, alt_sides=(False, False)))

    def test_a_text_field_has_nothing_to_read_line_by_line(self):
        provider = UIProvider('.', host_check=lambda *a, **k: True)
        snap = UIFocusSnapshot(
            screen_kind='map_ui', root_class='MapUIApp', screen_label='Galaxy Map', section_name=None, section_label=None,
            popup_label=None, control_name='searchField', control_class='InputField', texts=('mad',), reader_lines=('mad',))
        provider._current_snapshot = snap
        self.assertEqual(provider.current_reader_lines(), ('mad',))
        provider._current_snapshot = replace(snap, is_text_input=True)
        self.assertIsNone(provider.current_reader_lines())

    def test_worker_reads_the_open_popup_and_survives_the_alt_press(self):
        provider = UIProvider('.', host_check=lambda *a, **k: True)
        delivered, records = [], []

        class Worker(HotkeysMixin):
            pass

        worker = Worker()
        worker.provider = provider
        worker.dashboard_gate = DashboardKeyGate()
        worker.engine = SimpleNamespace(make_message=lambda text, prio, key, scope: SimpleNamespace(text=text, scope=scope))
        worker.deliver = delivered.extend
        worker.record = lambda *args: records.append(args)

        def active():
            worker._sync_line_reader()
            return worker.dashboard_gate.status()['line_reader_active']

        self.assertFalse(active())
        provider._current_snapshot = provider._prev_announced = _snap()
        self.assertTrue(active())
        worker._handle_hud_hotkey('line_next')
        # A key press drops the live snapshot and keeps the announced one.
        provider._clear_live_locked(keep_history=True)
        self.assertTrue(active())
        worker._handle_hud_hotkey('line_next')
        # Moving to another button keeps the place.
        provider._current_snapshot = _snap('System map')
        worker._handle_hud_hotkey('line_previous')
        self.assertEqual([m.text for m in delivered], [LINES[0], LINES[1], LINES[0]])
        self.assertEqual({m.scope for m in delivered}, {'hud_query'})
        self.assertEqual(len(records), 3)

        for other in (_snap(popup=None), _snap(description=None), _snap(root='MapUIApp')):
            provider._current_snapshot = other
            self.assertFalse(active())
        provider._current_snapshot = _snap()
        self.assertTrue(active())
        provider._clear_live_locked(keep_history=False)
        self.assertFalse(active())
        worker._handle_hud_hotkey('line_next')
        self.assertEqual(len(delivered), 3)


if __name__ == '__main__':
    unittest.main()
