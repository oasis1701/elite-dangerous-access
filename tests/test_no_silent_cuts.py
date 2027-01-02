"""A line that leaves something out says how much, and Enter in the dashboard leaves nothing out."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.dashboard import ShipDashboard
from elite_access.i18n import join_names, use_language
from elite_access.protocol import Observation, SpeechMessage


class JoinNamesTests(unittest.TestCase):
    def test_says_how_many_are_missing(self):
        names = ['A', 'B', 'C', 'D', 'E']
        self.assertEqual(join_names(names, 2, lang='en'), 'A, B, and 3 more')
        self.assertEqual(join_names(names, 2, lang='ko'), 'A, B 외 3개')
        self.assertEqual(join_names(names, 5, lang='en'), 'A, B, C, D, E')
        self.assertEqual(join_names(names, lang='en'), 'A, B, C, D, E')
        self.assertEqual(join_names(names[:2], 6, total=9, lang='en'), 'A, B, and 7 more')
        self.assertEqual(join_names([], 3, lang='en'), '')

    def test_a_line_never_gets_too_long_to_speak(self):
        text = join_names(['x' * 100] * 60, sep=' / ', lang='en')
        SpeechMessage(text, 50, 'test')
        self.assertEqual(text.count('x' * 100) + int(text.rsplit('and ', 1)[1].split()[0]), 60)


class DashboardListTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        self.now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        self.seq = 0
        self.engine = AccessibilityEngine(now=lambda: self.now)
        self.dash = ShipDashboard(self.engine, bindings={})

    def _emit(self, payload):
        self.seq += 1
        return self.engine.consume(Observation(
            'build', 'sess', self.seq, self.now.isoformat(), 'journal', payload['event'],
            {'timestamp': self.now.isoformat(), **payload},
        ))

    def _item(self, category, item_id):
        return next(i for i in self.dash._build_category_items(category) if i.id == item_id)

    def test_missions(self):
        for n in range(1, 21):
            self._emit({
                'event': 'MissionAccepted', 'MissionID': n, 'LocalisedName': f'Deliver goods number {n}',
                'DestinationSystem': 'Orna', 'DestinationStation': 'Coelho Station',
                'Expiry': (self.now + timedelta(hours=5)).isoformat(),
            })
        item = self._item('cargo_missions', 'cm.missions')
        self.assertTrue(item.value_text.startswith('20 missions: Deliver goods number 1, '))
        self.assertTrue(item.value_text.endswith('number 6, and 14 more'))
        for n in range(1, 21):
            self.assertIn(f'number {n}, destination Orna', item.detail_text)
        self.assertNotIn('more', item.detail_text)

    def test_missions_from_the_panel(self):
        titles = tuple(f'Mission {n}' for n in range(8))
        self.dash._ui_root_snapshot = lambda: SimpleNamespace(
            external_panel=SimpleNamespace(active_mission_count=8, mission_titles=titles), mission_board=None)
        item = self._item('cargo_missions', 'cm.missions')
        self.assertTrue(item.value_text.endswith('Mission 5, and 2 more'))
        self.assertTrue(item.detail_text.endswith('Mission 6, Mission 7'))

    def test_cargo(self):
        self.engine.update_companion_snapshot('Cargo', {
            'event': 'Cargo', 'timestamp': self.now.isoformat(), 'Count': 12,
            'Inventory': [{'Name': f'good{n}', 'Name_Localised': f'Good {n}', 'Count': 1} for n in range(12)],
        })
        item = self._item('cargo_missions', 'cm.cargo')
        self.assertIn('12 items', item.value_text)
        self.assertTrue(item.value_text.endswith(', and 2 more'))
        self.assertIn('Good 11', item.detail_text)
        self.assertNotIn('more', item.detail_text)

    def test_modules(self):
        modules = [
            {'Slot': f'Slot{n:02}_Size1', 'Item': 'int_cargorack_size1_class1', 'On': True,
             'Health': 0.5 if n < 6 else 1.0}
            for n in range(1, 21)
        ]
        self._emit({'event': 'Loadout', 'Modules': modules})
        item = self._item('ship', 'ship.modules')
        self.assertIn('5 damaged (', item.value_text)
        self.assertIn(', and 2 more)', item.value_text)
        self.assertEqual(len(item.detail_text.split(', ')), 20)
        self.assertIn(', and 2 more', self._item('summary', 'sum.warnings').value_text)


if __name__ == '__main__':
    unittest.main()
