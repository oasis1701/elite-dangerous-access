"""Accepted missions against offers, and the line that says a new offer. The offer is the one of 2027-01-01 on build b1e9c86c."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from elite_access.accessibility import AccessibilityEngine, Observation
from elite_access.dashboard import ShipDashboard
from elite_access.i18n import use_language
from elite_access.missions import MissionBook
from elite_access.runtime.mission_offers import SETTLE_S, MissionOffersMixin

OFFER = {'MissionID': 1075318434, 'Name': 'Grain x48', 'DestinationSystem': 'Tascheter Sector PY-R a4-0', 'DestinationStation': 'Chios Works', 'Reward': 233883}
REAL = {'MissionID': 7, 'Name': 'Tea x6', 'DestinationSystem': 'Matet', 'DestinationStation': 'Coelho Station', 'Reward': 28789}
NONE_ACCEPTED = {'event': 'Missions', 'Active': [], 'Failed': [], 'Complete': []}
ACCEPTED = {'event': 'MissionAccepted', 'MissionID': 7, 'Name': 'Mission_Delivery', 'LocalisedName': 'Deliver 6 units of Tea'}


def memory(*entries):
    return {'event': 'Missions', 'FromMemory': True, 'Active': list(entries)}


def book(*events):
    made = MissionBook()
    for event in events:
        made.see(event)
    return made


def ids(missions):
    return [m['MissionID'] for m in missions]


class AcceptedOrOffered(unittest.TestCase):
    def check(self, events, active, offers):
        made = book(*events)
        self.assertEqual((ids(made.active()), ids(made.offers())), (active, offers))
        return made

    def test_what_the_journal_does_not_have_is_an_offer_in_either_order(self):
        self.check([NONE_ACCEPTED, memory(OFFER)], [], [OFFER['MissionID']])
        self.check([memory(OFFER), NONE_ACCEPTED], [], [OFFER['MissionID']])

    def test_an_accepted_mission_is_none(self):
        made = self.check([NONE_ACCEPTED, memory(REAL, OFFER), ACCEPTED], [7], [OFFER['MissionID']])
        self.assertEqual(made.active()[0]['LocalisedName'], 'Deliver 6 units of Tea')
        self.assertEqual(made.active()[0]['DestinationStation'], 'Coelho Station')
        self.check([memory(OFFER), NONE_ACCEPTED, {**ACCEPTED, 'MissionID': OFFER['MissionID']}], [OFFER['MissionID']], [])

    def test_a_finished_mission_that_memory_still_holds_is_no_offer(self):
        for event in ('MissionCompleted', 'MissionFailed', 'MissionAbandoned'):
            with self.subTest(event=event):
                self.check([NONE_ACCEPTED, ACCEPTED, memory(REAL), {'event': event, 'MissionID': 7}, memory(REAL)], [], [])
        self.check([{**NONE_ACCEPTED, 'Complete': [{'MissionID': 7}]}, memory(REAL)], [], [])

    def test_without_the_journal_nothing_is_called_an_offer(self):
        self.check([memory(OFFER)], [OFFER['MissionID']], [])
        self.check([NONE_ACCEPTED, {'event': 'LoadGame'}, memory(OFFER)], [OFFER['MissionID']], [])  # the list follows a moment later

    def test_an_offer_that_memory_no_longer_holds_is_gone(self):
        self.check([NONE_ACCEPTED, memory(OFFER), memory()], [], [])


class AfterARestart(unittest.TestCase):
    def catch_up(self, *files):
        with tempfile.TemporaryDirectory() as folder:
            for i, events in enumerate(files):
                text = ''.join(json.dumps({'timestamp': 'x', **e}) + '\n' for e in events)
                (Path(folder) / f'Journal.2027-01-0{i + 1}T000000.01.log').write_text(text + '{"event":"Miss', encoding='utf-8')
            made = MissionBook()
            made.catch_up(Path(folder))
            return made

    def test_reads_what_was_accepted_before_the_mod_started(self):
        made = self.catch_up([NONE_ACCEPTED, {**ACCEPTED, 'MissionID': 5}], [NONE_ACCEPTED, ACCEPTED])
        made.see(memory(REAL, OFFER))
        self.assertEqual((ids(made.active()), ids(made.offers())), ([7], [OFFER['MissionID']]))

    def test_goes_back_to_the_file_with_the_list(self):
        made = self.catch_up([NONE_ACCEPTED, ACCEPTED], [{'event': 'Music'}])
        self.assertEqual(ids(made.active()), [7])

    def test_no_folder_or_no_list(self):
        made = self.catch_up([{'event': 'Music'}])
        made.catch_up(None)
        made.see(memory(OFFER))
        self.assertEqual(ids(made.offers()), [])


class InTheDashboard(unittest.TestCase):
    def line(self, *events):
        now = datetime(2027, 1, 1, 17, 41, tzinfo=timezone.utc)
        engine = AccessibilityEngine(now=lambda: now)
        for i, event in enumerate(events):
            engine.consume(Observation('b', 's', i + 1, now.isoformat(), 'journal', event['event'], {'timestamp': now.isoformat(), **event}))
        return {item.id: item for item in ShipDashboard(engine)._build_category_items('cargo_missions')}['cm.missions']

    def test_an_offer_stands_apart(self):
        with use_language('en'):
            item = self.line(NONE_ACCEPTED, memory(OFFER))
            self.assertEqual(item.value_text, 'No active missions. 1 mission offer: Grain x48')
            self.assertEqual(item.detail_text, 'No active missions. 1 mission offer: Grain x48, 233,883 credits, once accepted, '
                                               'destination Tascheter Sector PY-R a4-0, Chios Works')
            item = self.line(NONE_ACCEPTED, ACCEPTED, memory(REAL, OFFER))
            self.assertEqual(item.value_text, '1 mission: Deliver 6 units of Tea. 1 mission offer: Grain x48')
            self.assertEqual(self.line(NONE_ACCEPTED).value_text, 'No active missions recorded')


class Worker(MissionOffersMixin):
    def __init__(self):
        now = datetime.now(timezone.utc)
        self.engine = AccessibilityEngine(now=lambda: now)
        self.front, self.said = True, []
        self.controller = SimpleNamespace(verbosity='normal')

    def _is_game_foreground(self):
        return self.front

    def deliver(self, messages):
        self.said += [m.text for m in messages]


class TheLine(unittest.TestCase):
    def setUp(self):
        self.worker = Worker()
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)

    def test_says_an_offer_once(self):
        w = self.worker
        w.engine.missions.see(NONE_ACCEPTED)
        w.engine.missions.see(memory(OFFER))
        for now in (100.0, 100.0 + SETTLE_S / 2):
            w._poll_mission_offers(now)
        self.assertEqual(w.said, [])
        for now in (101.0 + SETTLE_S, 200.0, 300.0):
            w._poll_mission_offers(now)
        self.assertEqual(w.said, ['Mission offer: Grain x48, 233,883 credits'])

    def test_a_mission_that_was_just_accepted_is_no_offer(self):
        w = self.worker
        w.engine.missions.see(NONE_ACCEPTED)
        w.engine.missions.see(memory(REAL))
        w._poll_mission_offers(100.0)
        w.engine.missions.see(ACCEPTED)
        w._poll_mission_offers(200.0)
        self.assertEqual(w.said, [])

    def test_waits_until_the_game_is_in_front(self):
        w = self.worker
        w.engine.missions.see(NONE_ACCEPTED)
        w.engine.missions.see(memory(OFFER))
        w.front = False
        w._poll_mission_offers(100.0)
        w._poll_mission_offers(200.0)
        self.assertEqual(w.said, [])
        w.front = True
        w._poll_mission_offers(201.0)
        self.assertEqual(len(w.said), 1)


if __name__ == '__main__':
    unittest.main()
