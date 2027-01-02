"""The beacon and the spoken directions rest in hyperspace, and only there."""
from __future__ import annotations

from itertools import product
import unittest
from unittest.mock import Mock

from elite_access.runtime.worker import ProductWorker
from test_beacon_follows_target import DESTINATION, _Ship

STATES = (
    'flight.supercruise', 'flight.fsd_charging', 'flight.glide_mode', 'warning.interdicted', 'warning.danger',
    'controls.hardpoints', 'controls.cargo_scoop', 'controls.hud_analysis_mode',
)


class _Jumper(_Ship):
    flying = True

    def _is_in_game_cockpit(self):
        return self.flying

    def heard(self, target=None, colour='neutral_orange', *, ship=True):
        """What the beacon was last given after a reading of the compass, with or without a target."""
        self.states['target.locked'] = ship and target is not None
        self._aim(target, colour)
        self._on_compass_sample(DESTINATION)
        return self.spatial_beacon.update_compass.call_args[0][0]


class HyperspaceQuietTests(unittest.TestCase):
    def test_quiet_from_the_countdown_to_the_arrival(self):
        ship = _Jumper(**{'flight.supercruise': True})
        self.assertIsNotNone(ship.heard())
        ship._hyperspace_jump_in_progress = True
        ship.states['flight.fsd_jump'] = True  # the countdown
        self.assertIsNone(ship.heard())
        self.assertIsNone(ship.compass_align.update_compass.call_args[0][0])
        ship.states.update({'flight.fsd_jump': False, 'flight.supercruise': False})  # the game reports nothing at all
        ship.flying = False
        self.assertIsNone(ship.heard())
        ship._hyperspace_jump_in_progress = False  # the journal reports the arrival, before anything is read afresh
        ship._on_compass_sample(DESTINATION)
        self.assertIsNotNone(ship.spatial_beacon.update_compass.call_args[0][0])

    def test_a_jump_that_never_ended_cannot_keep_a_flying_ship_quiet(self):
        ship = _Jumper()
        ship._hyperspace_jump_in_progress = True
        self.assertIsNotNone(ship.heard())

    def test_the_beacon_speaks_up_in_every_other_state(self):
        for values in product((False, True), repeat=len(STATES)):
            states = dict(zip(STATES, values))
            for stuck, target, colour in product(
                (False, True), (None, 'Pirate', 'Mawson Dock'), ('neutral_orange', 'hostile_red')):
                ship = _Jumper(**states)
                ship._hyperspace_jump_in_progress = stuck
                given = ship.heard(target, colour, ship=target == 'Pirate')
                if given is None or not given.active:
                    self.fail(f'silent with {states}, stuck jump {stuck}, target {target} {colour}')

    def test_the_old_spoken_directions_rest_too(self):
        for in_hyperspace, spoken in ((True, 0), (False, 1)):
            with self.subTest(in_hyperspace=in_hyperspace):
                worker = _whisperer()
                worker._hyperspace_jump_in_progress = True
                worker._cached_flight_flags = {'hyperspace': in_hyperspace}
                worker._poll_compass_angle_whisper()
                self.assertEqual(worker.deliver.call_count, spoken)


def _whisperer():
    """A worker whose old fallback for the directions has something to say."""
    from elite_access.ui import UIProvider

    class _Provider(UIProvider):
        def __init__(self):
            pass

        def latest_compass_snapshot(self, *, max_age_s=1.0):
            return DESTINATION

    worker = ProductWorker.__new__(ProductWorker)
    worker.provider, worker.engine, worker.deliver = _Provider(), Mock(), Mock()
    worker.spatial_beacon, worker.dashboard_gate = Mock(enabled=True), None
    worker._latest_enhanced_solution = worker._last_beacon_mode_decision = worker._whisper_gate = None
    worker._drain_enhanced_speech = lambda: None
    worker._read_valid_state = lambda _state: 0
    worker.input_observer = Mock()
    worker.input_observer.gate.clock_ns = lambda: 10_000_000_000
    worker._human_input_probe = lambda: (False, 9_000_000_000)
    worker._last_whispered_input_ns, worker._last_whisper_mono = 0, 0.0
    return worker


if __name__ == '__main__':
    unittest.main()
