"""The start and end of a glide, as the fork's owner heard them on their first planet landing (2026-12-23)."""
from __future__ import annotations

import queue
import time
from types import SimpleNamespace
import unittest
import unittest.mock

from elite_access.i18n import use_language
from elite_access.planetary_monitor import PlanetaryFlightMonitor, glide_complete_text, says_glide, steep_limit_deg
from elite_access.runtime import ProductWorker
from native.scaleform.hud.orbital import OrbitalHudSnapshot, format_orbital_hud
from test_planet_guidance_runtime import _worker


def _msg(key, text='x'):
    return SimpleNamespace(key=key, text=text, priority=10)


def _scale(*, glide, pitch=-35.0, roll=-172.0):
    low, high = (-60, -5) if glide else (-6, 6)
    return OrbitalHudSnapshot(active=True, pitch_deg=pitch, roll_deg=roll, pitch_sweet_min=low, pitch_sweet_max=high,
                              pitch_danger_min=-60, pitch_danger_max=180)


class GlideStartTests(unittest.TestCase):
    def setUp(self):
        lang = use_language('en')
        lang.__enter__()
        self.addCleanup(lang.__exit__, None, None, None)
        self.now = 1000.0
        clock = unittest.mock.patch('elite_access.runtime.glide_start.time.monotonic', lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.rt, _ = _worker()
        self.rt._forget_supercruise_left()
        self.rt.vals.update({'position.altitude': 21_964.0, 'flight.supercruise': True, 'flight.glide_mode': False})
        self.snap = _scale(glide=False)
        self.rt._latest_orbital_snapshot = lambda: self.snap

    def _leave(self, body='Planet'):
        self.rt._note_supercruise_left(body)
        return self.rt._sort_exit_words('SupercruiseExit', [
            _msg('journal:SupercruiseExit', 'Exited supercruise'), _msg('ship:supercruise_exit_detail', 'Dropped'), _msg('other', 'other')])

    def test_the_flags_are_three_seconds_late_but_the_glide_is_said_at_once_and_only_once(self):
        self.assertEqual([m.text for m in self._leave()], ['other'])
        self.assertEqual(self.rt._flight_mode(), (False, False, True))
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, [])
        self.now += 0.5
        self.snap = _scale(glide=True)
        self.assertEqual(self.rt._flight_mode(), (False, True, True))
        self.rt._poll_glide_start()
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, ['Glide engaged'])
        self.now += 2.9
        self.rt.vals.update({'flight.supercruise': False, 'flight.glide_mode': True})
        self.assertEqual(self.rt._sort_exit_words('Status', [_msg('ship:glide_mode', 'Glide engaged')]), [])
        self.now += 10
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, ['Glide engaged'])

    def test_a_drop_without_a_glide_still_says_that_supercruise_is_over(self):
        self._leave()
        self.now += 2.0
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, [])
        self.rt.vals['flight.supercruise'] = False
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, ['Exited supercruise', 'Dropped'])

    def test_the_words_come_even_if_the_flags_never_change(self):
        self._leave()
        self.now += 6.5
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, ['Exited supercruise', 'Dropped'])
        self.assertEqual(self.rt._flight_mode(), (True, False, False))

    def test_held_words_are_still_fresh_for_the_real_engine(self):
        from datetime import datetime, timedelta, timezone
        from elite_access.accessibility import AccessibilityEngine
        clock = [datetime.now(timezone.utc)]
        engine = AccessibilityEngine()
        engine._clock = lambda: clock[0]
        engine.build_id, engine.session_id, engine.live = 'b', 's', True
        self.rt.engine, sent = engine, []
        self.rt.deliver = sent.extend
        self.rt._note_supercruise_left('Planet')
        self.rt._sort_exit_words('SupercruiseExit', [engine.make_message('Exited supercruise', 10, 'journal:SupercruiseExit', scope='journal_event')])
        self.now += 6.5
        clock[0] += timedelta(seconds=6.5)
        self.rt._poll_glide_start()
        self.assertEqual([(m.text, engine.message_is_current(m)) for m in sent], [('Exited supercruise', True)])

    def test_a_glide_that_fails_at_once_is_not_called_complete(self):
        self._leave()
        self.snap = _scale(glide=True)
        self.rt._poll_glide_start()
        self.rt._orbital_samples.put(self.snap)
        self.rt._poll_attitude_monitor()
        self.rt._orbital_samples.put(self.snap)
        self.rt._poll_attitude_monitor()
        self.rt.vals['flight.supercruise'] = False
        self.snap = _scale(glide=False)
        self.rt.hud.cruise_distance = '25km'
        self.rt._poll_glide_start()
        self.rt._orbital_samples.put(self.snap)
        self.rt._poll_attitude_monitor()
        self.assertIn('Exited supercruise', self.rt.said)
        self.assertFalse([s for s in self.rt.said if 'Glide complete' in s or 'ended early' in s], self.rt.said)

    def test_no_orbital_cruise_advice_before_the_glide_is_known(self):
        self.rt.hud.cruise_distance = '31km'
        self.rt._orbital_samples.put(self.snap)
        self.rt._poll_attitude_monitor()
        self.rt.said.clear()
        self._leave()
        for pitch in (-35.0, 4.0):
            self.now += 0.5
            self.snap = _scale(glide=False, pitch=pitch)
            self.rt._orbital_samples.put(self.snap)
            self.rt._poll_attitude_monitor()
        self.assertEqual([s for s in self.rt.said if 'inverted' not in s], [])

    def test_glide_ended_is_said_while_a_panel_is_open(self):
        ended = [_msg('ship:glide_mode', 'Glide ended')]
        self.assertEqual(self.rt._sort_exit_words('Status', ended), [])
        self.rt.vals['navigation.gui_focus'] = 1
        self.assertEqual(self.rt._sort_exit_words('Status', ended), ended)

    def test_a_station_drop_is_said_at_once(self):
        self.assertEqual(len(self._leave('Station')), 3)

    def test_a_glide_known_only_from_the_flags_is_still_said(self):
        self.snap = None
        self._leave()
        self.rt.vals.update({'flight.supercruise': False, 'flight.glide_mode': True})
        self.assertEqual(len(self.rt._sort_exit_words('Status', [_msg('ship:glide_mode', 'Glide engaged')])), 1)
        self.rt._poll_glide_start()
        self.assertEqual(self.rt.said, [])

    def test_the_beacon_leaves_supercruise_with_the_ship(self):
        self.rt._note_supercruise_left('Planet')
        self.snap = _scale(glide=True)
        ctx = self.rt._snapshot_enhanced_context()
        self.assertEqual((ctx['supercruise'], ctx['glide'], ctx['planet']), (False, True, None))

    def test_dropping_from_orbital_cruise_is_normal_only_on_the_way_down(self):
        self.assertTrue(self.rt._descending_to_glide())
        self.snap = _scale(glide=False, pitch=4.0)
        self.assertFalse(self.rt._descending_to_glide())
        self.snap = None
        self.assertFalse(self.rt._descending_to_glide())


class GlideWordsTests(unittest.TestCase):
    def test_the_games_own_scale(self):
        self.assertTrue(says_glide(_scale(glide=True)))
        self.assertFalse(says_glide(_scale(glide=False)))
        self.assertFalse(says_glide(None))
        self.assertFalse(says_glide(OrbitalHudSnapshot(active=True)))
        self.assertEqual(steep_limit_deg(_scale(glide=True), guided=False), -57.0)
        self.assertEqual(steep_limit_deg(None, guided=False), -52.0)

    def test_a_height_passed_long_ago_is_not_said(self):
        mon = PlanetaryFlightMonitor()
        with use_language('en'):
            mon.update(_scale(glide=True), altitude_m=21_964.0, glide_mode=True, now_mono=0.0)
            late = mon.update(_scale(glide=True), altitude_m=16_579.0, glide_mode=True, now_mono=3.0).alerts
            self.assertEqual([x for x, _p, k in late if k == 'planet:glide_alt'], [])
            mon.update(_scale(glide=True), altitude_m=11_264.0, glide_mode=True, now_mono=6.0)
            due = mon.update(_scale(glide=True), altitude_m=9_781.0, glide_mode=True, now_mono=7.0).alerts
            self.assertIn('Glide altitude 10 kilometers', [x for x, _p, _k in due])

    def test_glide_complete(self):
        with use_language('en'):
            self.assertEqual(
                glide_complete_text('3.6 kilometers', 3.6, port='Aitkins Hub', pitch_deg=-72.4, inverted=True, throttle=0.0),
                'Glide complete, Aitkins Hub 3.6 kilometers, nose 72 degrees below the horizon, upside down, you can request docking')
            self.assertIn('press X to stop', glide_complete_text('3.6 kilometers', 3.6, port=None, pitch_deg=0, inverted=False, throttle=0.5))
            far = glide_complete_text('20 kilometers', 20.0, port=None, pitch_deg=5, inverted=False, throttle=0.5)
            self.assertNotIn('press X', far)
            self.assertIn('docking request within 7.5 kilometers', far)

    def test_upside_down_only_says_to_roll(self):
        with use_language('en'):
            mon = PlanetaryFlightMonitor()
            mon.update(_scale(glide=True), altitude_m=12_000.0, glide_mode=True, now_mono=0.0)
            said = mon.update(_scale(glide=True, pitch=-58.0), altitude_m=9_900.0, glide_mode=True, now_mono=2.0).alerts
            self.assertIn('Descent angle too steep, upside down, roll right', [text for text, _p, _k in said])

    def test_left_alt_p_above_orbital_cruise(self):
        high = OrbitalHudSnapshot(active=True, altitude_text='993km', heading_deg=93.0, gravity_g=0.23)
        with use_language('en'):
            self.assertEqual(format_orbital_hud(high, supercruise=True),
                             'Altitude 993 kilometers, nose and tilt not shown yet, supercruise, heading 93 degrees, gravity 0.23 G')
            low = format_orbital_hud(_scale(glide=False, pitch=-29.0, roll=-159.0), supercruise=True)
            self.assertEqual(low, 'Nose 29 degrees below the horizon, upside down, tilted left 159 degrees, orbital cruise')


class DockingComputerTests(unittest.TestCase):
    def test_the_beacon_is_quiet_while_the_docking_computer_flies(self):
        from native.scaleform.models import CompassSnapshot
        rt, beacon = _worker()
        rt.vals.update({'flight.supercruise': False, 'flight.glide_mode': False})
        compass = CompassSnapshot(active=True, in_front=True, prev_dir=1, vector=(0.0, 0.5, -0.866), azimuth_deg=0.0,
                                  elevation_deg=-60.0, off_axis_deg=60.0, aligned=False, validated=True)
        for by_computer in (False, True):
            rt._docking_computer_active = by_computer
            beacon.clear()
            rt._evaluate_enhanced_beacon(compass_snap=compass)
            self.assertTrue(beacon)
            self.assertEqual(beacon[-1] is None or beacon[-1][0] is None if isinstance(beacon[-1], tuple) else beacon[-1] is None, by_computer)

    def test_pad_guidance_is_quiet_while_the_docking_computer_flies(self):
        for by_computer, count in ((False, 1), (True, 0)):
            rt, _ = _worker()
            rt.vals['flight.supercruise'] = False
            rt._docking_computer_active, rt._docking_granted_active = by_computer, True
            rt._docking_samples = queue.Queue()
            rt._docking_samples.put(object())
            rt._docking_pad_live, rt._docking_pad_number = True, 1
            rt.docking_monitor = SimpleNamespace(update=lambda *_a, **_k: SimpleNamespace(
                pad_active=True, alerts=(('Yaw left', 40, 'docking:guidance'),)))
            rt._poll_docking_monitor()
            self.assertEqual(len(rt.said), count)


class LeavingPlanetTests(unittest.TestCase):
    """Low over a planet the compass can point through the ground, and the steering would follow it."""

    def _beacon_and_steering(self, distance, **vals):
        from native.scaleform.models import CompassSnapshot
        rt, beacon = _worker()
        steered = []
        rt.compass_align = SimpleNamespace(update_compass=steered.append, update_context=lambda **_k: None)
        rt.vals.update({'flight.supercruise': False, 'flight.glide_mode': False, 'position.altitude': 900.0, **vals})
        rt.hud.cruise_distance = distance
        rt._evaluate_enhanced_beacon(compass_snap=CompassSnapshot(
            active=True, in_front=True, prev_dir=1, vector=(0.0, 0.5, -0.866), azimuth_deg=0.0, elevation_deg=-60.0,
            off_axis_deg=60.0, aligned=False, validated=True))
        last = beacon[-1]
        return (last[0] if isinstance(last, tuple) else last) is not None, steered[-1] is not None

    def test_only_the_steering_rests_when_the_destination_is_elsewhere(self):
        self.assertEqual(self._beacon_and_steering('330Ls'), (True, False))

    def test_both_work_on_the_way_to_the_port(self):
        self.assertEqual(self._beacon_and_steering('3.6km'), (True, True))

    def test_only_the_steering_rests_when_the_distance_is_unknown(self):
        self.assertEqual(self._beacon_and_steering(None), (True, False))

    def test_away_from_planets_nothing_changes(self):
        self.assertEqual(self._beacon_and_steering('330Ls', **{'position.altitude': None}), (True, True))


class BeaconOnByDefaultTests(unittest.TestCase):
    def test_on_once_in_flight_and_off_stays_off(self):
        class Beacon:
            enabled, error = False, None

            def set_enabled(self, value):
                self.enabled = value and self.error is None

            def status(self):
                return {'backend_error': self.error}
        for error, on in ((None, True), ('no audio', False)):
            rt, _ = _worker(beacon=False)
            rt._beacon_default_done = rt._manual_beacon_enabled = False
            rt.spatial_beacon, streams = Beacon(), []
            rt.spatial_beacon.error = error
            rt._ensure_beacon_and_align = lambda: None
            rt.combat_audio = SimpleNamespace(set_enabled=lambda _v: None)
            rt.compass_align = SimpleNamespace(set_enabled=lambda _v: None)
            rt.provider.set_compass_streaming = lambda value, callback=None: streams.append(value)
            rt.vals['vehicle.docked'] = True
            rt._switch_beacon_on_by_default()
            self.assertFalse(rt.spatial_beacon.enabled)
            rt.vals['vehicle.docked'] = False
            rt._switch_beacon_on_by_default()
            self.assertEqual((rt.spatial_beacon.enabled, rt._manual_beacon_enabled, streams), (on, on, [True] if on else []))
            rt.spatial_beacon.enabled = rt._manual_beacon_enabled = False  # Left Alt+C
            rt._switch_beacon_on_by_default()
            self.assertFalse(rt.spatial_beacon.enabled)


if __name__ == '__main__':
    unittest.main()
