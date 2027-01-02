"""Walking on foot with the object list, the beacon and speech, in the hangar of ``test_foot_walk``."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.runtime.assists import AssistsMixin
from elite_access.runtime.on_foot import OnFootMixin
from elite_access.runtime.beacon_line import BeaconLineMixin
from elite_access.runtime.object_tracking import ObjectTrackingMixin
from elite_access.runtime.srv_drive import SrvDriveMixin
from elite_access.ui import UIProvider
from native.foot_reader import FootReading
from test_foot_walk import HANGAR, at


class _Player(OnFootMixin, BeaconLineMixin, ObjectTrackingMixin):
    _cue_driver = SrvDriveMixin._cue_driver

    def __init__(self):
        self.now, self.spoken, self.cue, self.prompt, self.label, self.aim = 100.0, [], None, None, None, None
        self.states = {'context.vehicle': 'on_foot', 'vehicle.docked': True}
        self.engine = SimpleNamespace(make_message=lambda text, *_a, **_k: text)
        self.provider = mock.Mock(spec=UIProvider)
        self.provider.latest_ship_computer_snapshot.side_effect = lambda max_age_s: SimpleNamespace(foot_prompt=self.prompt, foot_label=self.label)
        self.spatial_beacon = SimpleNamespace(enabled=True, set_drive_cue=lambda cue: setattr(self, 'cue', cue),
                                              update_compass=lambda aim: setattr(self, 'aim', aim))
        self.keys = {}
        self.dashboard_gate = SimpleNamespace(is_open=False, configure=self.keys.update)
        self._cached_flight_flags = {'docked': True}
        patch = mock.patch('time.monotonic', side_effect=lambda: self.now)
        patch.start()
        self.stop = patch.stop
        self._sync_foot_monitoring(vehicle_ctx='on_foot', open_screen=False)

    def _read_valid_state(self, name):
        return self.states.get(name)

    def _is_in_game_cockpit(self):
        return True

    def _is_game_foreground(self):
        return True

    def _resolve_live_compass_snapshot(self, snapshot):
        return snapshot

    def record(self, *_a):
        pass

    def deliver(self, messages):
        self.spoken += messages

    def stand(self, *place, things=HANGAR, seconds=0.1, **turned):
        """Move there, and return what is said."""
        self.now, self.spoken = self.now + seconds, []
        self._on_foot_sample(FootReading(at(*place, **turned), things) if things is not None else None, ())
        self._poll_on_foot()
        self._poll_tracking()
        return self.spoken

    def press(self, topic):
        self.spoken = []
        self._handle_object_hotkey(topic)
        return self.spoken[0]


class OnFootTests(unittest.TestCase):
    def setUp(self):
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)
        self.player = _Player()
        self.addCleanup(self.player.stop)

    def pick(self, name):
        for _ in range(4):
            if name in self.player.press('object_next'):
                return self.player.press('object_track')
        self.fail(f'{name} is not in the list')

    def test_it_says_that_the_player_is_on_foot_once(self):
        self.assertEqual(self.player.stand(0), ['On foot'])
        self.assertEqual(self.player.stand(0), [])

    def test_the_ship_is_first_also_when_it_is_far_away(self):
        self.player.stand(28)
        self.assertEqual([self.player.press('object_next') for _ in range(3)],
                         ['Your ship, 28 m, behind, 1 of 3', 'Hangar gate, 2 m, ahead, 2 of 3', 'Lift, 34 m, ahead, 3 of 3'])

    def test_right_at_the_ship_there_is_no_direction(self):
        self.player.stand(0)
        self.assertEqual(self.player.press('object_next'), 'Your ship, 0 m, 1 of 3')

    def test_home_puts_the_beacon_on_it(self):
        self.player.stand(0, turned=30)
        self.assertEqual(self.pick('Lift'), 'Beacon on tracked lift')
        self.player.stand(0, turned=30)
        self.assertAlmostEqual(self.player.cue.azimuth_deg, -30, 1)
        self.assertFalse(self.player.cue.moving)
        self.player.stand(0.4, turned=30)
        self.assertTrue(self.player.cue.moving)
        self.assertEqual(self.player.press('object_track'), 'Tracking stopped')
        self.player.stand(0.4)
        self.assertIsNone(self.player.cue)

    def test_the_distance_on_the_way_and_the_arrival(self):
        self.player.stand(0)
        self.pick('Lift')
        said = [line for i in range(118) for line in self.player.stand(0.4 * i)]
        said += [line for i in range(32) for line in self.player.stand(47 + 0.4 * i, side=-4.1 + 0.065 * i)]
        self.assertEqual(said, ['50 meters', '40 meters', '30 meters', '20 meters', '10 meters', '5 meters', 'Reached lift'])
        self.assertIsNone(self.player.cue)
        self.player.stand(56, side=-3)
        self.assertIsNotNone(self.player.cue)

    def test_at_the_lift_the_beacon_of_the_ship_leads_to_the_button_until_the_game_offers_it(self):
        self.player.stand(56, side=-3)
        self.pick('Lift')
        self.player.stand(56, side=-3)
        self.assertIsNone(self.player.aim)
        self.assertIn('Reached lift', self.player.stand(59, side=-2))
        self.player.stand(59, side=-2)
        self.assertIsNone(self.player.cue)
        self.assertGreater(self.player.aim.vector[0], 0.3)  # the button is to the right of the door
        self.player.label = 'Express Lift, Interact, [E]'
        self.player.stand(59, side=-2)
        self.assertIsNone(self.player.aim)
        self.player.label = None
        self.player.stand(59, side=-2)
        self.assertIsNone(self.player.aim)  # the look only passes the edge of the button
        self.player.stand(59, side=-2, seconds=1.6)
        self.assertIsNotNone(self.player.aim)
        self.player.stand(55, side=-3)
        self.player.stand(55, side=-3)
        self.assertIsNone(self.player.aim)
        self.assertIsNotNone(self.player.cue)

    def test_going_aboard_ends_the_aiming(self):
        self.player.stand(59, side=-2)
        self.pick('Lift')
        self.player.stand(59, side=-2)
        self.player.stand(59, side=-2)
        self.assertIsNotNone(self.player.aim)
        self.player._sync_foot_monitoring(vehicle_ctx='ship', open_screen=False)
        self.assertIsNone(self.player.aim)

    def test_the_beacon_knows_that_the_player_looks_down(self):
        self.player.stand(0)
        self.pick('Lift')
        pose = at(1)
        pose = replace(pose, look=tuple(0.5 * a - 0.75 ** 0.5 * u for a, u in zip(pose.ahead, pose.up)))
        self.player._on_foot_sample(FootReading(pose, HANGAR), ())
        self.assertAlmostEqual(self.player.cue.above_deg, 60.0, 3)

    def test_the_gate_is_reached_and_gone_through(self):
        self.player.stand(10)
        self.pick('Hangar gate')
        said = [line for i in range(50) for line in self.player.stand(10 + 0.4 * i)]
        self.assertEqual(said, ['10 meters', '5 meters', 'Reached hangar gate'])

    def test_the_ship_is_reached_when_the_game_offers_to_board(self):
        self.player.stand(20)
        self.pick('Your ship')
        self.player.stand(20)
        self.assertEqual(self.player.stand(6), ['10 meters'])
        self.player.prompt = 'Sidewinder, Press [E] to Board Ship'
        self.assertEqual(self.player.stand(5.5), ['Reached your ship'])
        self.assertEqual(self.player.stand(5.4), [])

    def test_a_prompt_far_from_the_ship_is_another_one(self):
        self.player.stand(28)
        self.pick('Your ship')
        self.player.prompt = 'Press [E] to open'
        self.assertEqual(self.player.stand(27), [])

    def test_boarding_ends_it(self):
        self.player.stand(5)
        self.pick('Your ship')
        self.player.states['context.vehicle'] = 'ship'
        self.player.spoken = []
        self.player._sync_foot_monitoring(vehicle_ctx='ship', open_screen=False)
        with mock.patch.object(self.player, '_path_clear_with_beacon', side_effect=lambda text: text):
            self.player._poll_tracking()
        self.assertEqual(self.player.spoken, ['Tracking stopped'])
        self.assertIsNone(self.player._tracked_object)
        self.assertIsNone(self.player.cue)
        self.player._on_foot_sample(FootReading(at(5), HANGAR), ())  # one that was still under way
        self.assertIsNone(self.player.cue)
        self.assertIsNone(self.player._foot_seen)

    def test_what_was_tracked_in_the_ship_does_not_come_along(self):
        from elite_access.runtime.object_tracking import Tracked
        self.player._tracked_object = Tracked(('contact', 5), 'Eagle', None)
        self.assertEqual(self.player.stand(0), ['On foot', 'Tracking stopped'])

    def test_without_a_reading_nothing_is_called_gone(self):
        self.player.stand(0)
        self.pick('Lift')
        self.player.stand(0, things=None, seconds=3)
        self.assertEqual(self.player.press('object_next'), 'No reading')
        said = [line for _ in range(12) for line in self.player.stand(0, things=None, seconds=1)]
        self.assertEqual(said, ['Your position is not known, beacon for the tracked lift paused'])
        self.assertIsNotNone(self.player._tracked_object)

    def test_the_keys_are_ours_on_foot_although_docked(self):
        self.player._sync_object_keys()
        self.assertFalse(self.player.keys['object_keys_active'])
        self.player.stand(0)
        self.player._sync_object_keys()
        self.assertTrue(self.player.keys['object_keys_active'])
        self.player.states['context.vehicle'] = 'ship'
        self.player._sync_object_keys()
        self.assertFalse(self.player.keys['object_keys_active'])


class BeaconTests(unittest.TestCase):
    def switched_on(self, **states):
        worker = AssistsMixin.__new__(AssistsMixin)
        worker.provider, worker.combat_audio, worker._manual_beacon_enabled = mock.Mock(spec=UIProvider), None, False
        worker.spatial_beacon = mock.Mock(enabled=True, status=lambda: {})
        worker.compass_align, worker._on_compass_sample = mock.Mock(), None
        with mock.patch.multiple(AssistsMixin, create=True, _is_in_game_cockpit=lambda _s: True, _read_valid_state=lambda _s, name: states.get(name.split('.')[1]),
                                 _ensure_beacon_and_align=lambda _s: None, _sync_dashboard_context=lambda _s: None, record=lambda *_a: None):
            worker._switch_beacon_on_by_default()
        return worker._manual_beacon_enabled

    def test_it_is_on_by_itself_on_foot_although_docked(self):
        self.assertTrue(self.switched_on(vehicle='on_foot', docked=True))
        self.assertTrue(self.switched_on(vehicle='ship', docked=False))
        self.assertFalse(self.switched_on(vehicle='ship', docked=True))

    def test_who_is_on_foot_is_not_docked_for_the_beacon(self):
        from elite_access.runtime.dashboard_tactical_sync import beacon_context
        self.assertEqual(beacon_context('on_foot', docked=True, in_front=True, in_game=True), {'docked': False, 'foreground': True})
        self.assertEqual(beacon_context('ship', docked=True, in_front=True, in_game=True), {'docked': True, 'foreground': True})
        self.assertEqual(beacon_context('on_foot', docked=True, in_front=False, in_game=True), {'docked': False, 'foreground': False})
        self.assertEqual(beacon_context('ship', docked=False, in_front=True, in_game=False), {'docked': False, 'foreground': False})


if __name__ == '__main__':
    unittest.main()
