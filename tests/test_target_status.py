"""The status of a scanned ship comes from the target panel, because the journal uses other words for it (heard 2026-12-29)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.i18n import use_language
from elite_access.protocol import Observation
from elite_access.runtime.monitors_tactical import TacticalMonitorsMixin
from elite_access.ship_feedback import ShipOperationFeedback, target_panel_status
from native.as3_catalog import BUILD_ID

NATIONALISTS = 'Yimanbin Nationalists'
KRAIT_SCANNING = ('Krait Mk II', 'Master', 'Unknown', NATIONALISTS, 'Scanning...')
KRAIT_WANTED = ('Krait Mk II', 'Master', 'Wanted', NATIONALISTS, 'Scanning...')
OLIVER = ('Oliver McDonald', 'Master', 'Warrant', NATIONALISTS)


class _Worker(TacticalMonitorsMixin):
    def __init__(self, build_id=BUILD_ID):
        self.now, self.seq, self.spoken, self.panel = datetime(2026, 12, 30, 3, 26, tzinfo=timezone.utc), 0, [], None
        self.engine = AccessibilityEngine(now=lambda: self.now)
        self.feedback = ShipOperationFeedback(self.engine)
        self.controller = SimpleNamespace(_ship_feedback=self.feedback, verbosity='normal')
        self.context = SimpleNamespace(build_id=build_id)
        self.provider = SimpleNamespace(latest_hud_snapshot=lambda **_: self.panel)
        self._poll_target_status()

    def deliver(self, messages):
        self.spoken += [m.text for m in messages]

    def journal(self, stage, *, locked=True, **more):
        self.now += timedelta(seconds=1)
        self.seq += 1
        payload = {'event': 'ShipTargeted', 'timestamp': self.now.isoformat(), 'TargetLocked': locked}
        if locked:
            payload |= {'Ship': 'krait_mkii', 'Ship_Localised': 'Krait Mk II', 'ScanStage': stage, 'Faction': NATIONALISTS,
                        'LegalStatus': 'Hunter', 'ShieldHealth': 100.0, 'HullHealth': 100.0, **more}
        self.deliver(self.feedback.on_observation(
            Observation('build', 'sess', self.seq, self.now.isoformat(), 'journal', 'ShipTargeted', payload)))
        self._poll_target_status()

    def scanned(self, name='Oliver McDonald', **more):
        self.journal(3, PilotName_Localised=name, PilotRank='Master', **more)

    def shows(self, lines):
        self.panel = SimpleNamespace(target_info_lines=lines)
        self._poll_target_status()
        self._poll_target_status()

    def said(self):
        said, self.spoken = self.spoken, []
        return said


class TargetStatusTests(unittest.TestCase):
    def setUp(self):
        ctx = use_language('en')
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.worker = _Worker()

    def test_a_finished_scan_says_the_word_of_the_panel_once(self):
        w = self.worker
        w.journal(2)
        w.shows(KRAIT_SCANNING)
        self.assertEqual(w.said(), ['Target Krait Mk II, Shields 100%, Hull 100%'])
        w.scanned()
        w.shows(OLIVER)
        self.assertEqual(w.said(), ['Oliver McDonald, Master', 'Warrant'])
        w.scanned(HullHealth=97.0)
        w.shows(OLIVER)
        self.assertEqual(w.said(), [])
        self.assertEqual(w._target_status_text(), 'Warrant')

    def test_a_clean_ship_is_called_clean(self):
        w = self.worker
        w.scanned('Trevor Baxter', LegalStatus='Unknown')
        w.shows(('Trevor Baxter', 'Master', 'Clean', NATIONALISTS))
        self.assertEqual(w.said(), ['Target Trevor Baxter, Master, Shields 100%, Hull 100%', 'Clean'])

    def test_the_bounty_is_said_under_the_new_name_of_the_field(self):
        w = self.worker
        w.journal(2)
        w.said()
        w.scanned('Peter Augustin', GlobalBounty=809550)  # paid out in full on 2026-12-29
        w.shows(('Peter Augustin', 'Master', 'Warrant', NATIONALISTS))
        self.assertEqual(w.said(), ['Peter Augustin, Master, Bounty 809,550 credits', 'Warrant'])

    def test_wanted_during_the_scan_and_warrant_after_it(self):
        w = self.worker
        w.journal(2)
        w.shows(KRAIT_WANTED)
        w.shows(KRAIT_SCANNING)
        w.scanned()
        w.shows(OLIVER)
        self.assertEqual(w.said()[1:], ['Wanted', 'Oliver McDonald, Master', 'Warrant'])

    def test_the_panel_of_another_ship_is_not_used(self):
        w = self.worker
        w.scanned()
        w.shows(('Draconiac', 'Master', 'Wanted', NATIONALISTS))
        w.shows(('Oliver McDonald', 'Master', 'Wanted', 'Zemina Torval'))
        self.assertEqual(w.said()[1:], [])

    def test_police_ships_with_one_name_are_told_apart_by_rank(self):
        w = self.worker
        w.journal(2, PilotName_Localised='System Authority Vessel', PilotRank='Dangerous')
        w.shows(('System Authority Vessel', 'Deadly', 'Clean', NATIONALISTS))
        self.assertEqual(w.said()[1:], [])

    def test_the_next_police_ship_of_the_same_type_is_a_new_target(self):
        w = self.worker
        w.scanned('Federal Security Service')
        w.shows(('Federal Security Service', 'Master', 'Clean', NATIONALISTS))
        w.said()
        w.journal(3, PilotName_Localised='Federal Security Service', PilotRank='Competent')
        w.shows(('Federal Security Service', 'Competent', 'Clean', NATIONALISTS))
        self.assertEqual(w.said(), ['Target Federal Security Service, Competent, Shields 100%, Hull 100%', 'Clean'])

    def test_a_reading_from_before_the_switch_is_not_used(self):
        w = self.worker
        w.journal(2)
        w.shows(KRAIT_WANTED)
        w.said()
        w.journal(2, locked=False)
        w.journal(2)  # another ship of the same type and faction, and the last reading still shows the old one
        self.assertEqual(w.said()[1:], ['Target Krait Mk II, Shields 100%, Hull 100%'])
        w.shows(KRAIT_SCANNING)
        self.assertEqual(w.said(), [])
        self.assertEqual(w._target_status_text(), 'Unknown')

    def test_the_same_ship_says_its_status_again_when_it_is_targeted_again(self):
        w = self.worker
        w.scanned()
        w.shows(OLIVER)
        w.journal(3, locked=False)
        w.said()
        w.scanned()
        w.shows(OLIVER)
        self.assertEqual(w.said(), ['Target Oliver McDonald, Master, Shields 100%, Hull 100%', 'Warrant'])

    def test_a_version_without_a_readable_panel_keeps_the_journal(self):
        w = _Worker(build_id='other')
        w.scanned(LegalStatus='Wanted')
        self.assertEqual(w.said(), ['Target Oliver McDonald, Master, Wanted, Shields 100%, Hull 100%'])

    def test_other_panels_have_no_status(self):
        self.assertIsNone(target_panel_status(('Stephan Depot', 'EG Union')))
        self.assertIsNone(target_panel_status(('PILOT NAMEeeee', 'PILOT NAME', 'tacos infos')))
        self.assertIsNone(target_panel_status(KRAIT_SCANNING))
        self.assertEqual(target_panel_status(OLIVER), 'Warrant')


if __name__ == '__main__':
    unittest.main()
