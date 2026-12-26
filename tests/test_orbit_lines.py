"""The lines around a planet, and nose and tilt above orbital cruise. The numbers come from the flights of 2026-12-23."""
from __future__ import annotations

import time
from types import SimpleNamespace
import unittest

from elite_access.i18n import use_language
from elite_access.planetary_monitor import PlanetaryFlightMonitor, game_lines_m, line_height_text, planet_here
from elite_access.scanner_attitude import attitude_from_scanner
from native.scaleform.hud.orbital import OrbitalHudSnapshot, format_orbital_hud
from test_planet_guidance_runtime import _worker

LOW, HIGH = 0.388572, 0.014071


def _altimeter(text, ratio, *, pitch=10.0, roll=0.0, low='OC', high='DRP'):
    return OrbitalHudSnapshot(active=True, pitch_deg=pitch, roll_deg=roll, altitude_text=text, altitude_ratio=ratio, heading_deg=312.0,
                              marker_low_text=low, marker_high_text=high, marker_low_ratio=LOW, marker_high_ratio=HIGH)


def _scanner(*spheres):
    return SimpleNamespace(visible=True, spheres=tuple(
        SimpleNamespace(x=x, y=y, z=z, radius=r, is_hazard=hot) for x, y, z, r, hot in spheres))


class LineTests(unittest.TestCase):
    def test_heights_from_the_games_own_marks(self):
        for text, ratio in (('1.79Mm', 0.994663), ('485km', 0.27119), ('24.1km', 0.01346)):
            lines = game_lines_m(_altimeter(text, ratio))
            with use_language('en'):
                self.assertEqual([line_height_text(lines[k]) for k in ('OC', 'DRP')], ['700 kilometers', '25 kilometers'], text)
        self.assertEqual(game_lines_m(_altimeter('950m', 0.37988, low='SURF', high='2km')), {})
        self.assertEqual(game_lines_m(_altimeter('2.58km', 0.00145)), {})  # too close to zero to be exact
        self.assertEqual(game_lines_m(_altimeter(None, 0.4)), {})
        self.assertEqual(game_lines_m(None), {})
        with use_language('en'):
            self.assertEqual(line_height_text(1_240_000.0), '1.25 megameters')
            self.assertEqual(line_height_text(124_000.0), '125 kilometers')
        # The names have changed already and the places have not
        self.assertEqual(game_lines_m(OrbitalHudSnapshot(
            active=True, altitude_text='2.00km', altitude_ratio=0.8, marker_low_text='OC', marker_high_text='DRP',
            marker_low_ratio=0.9, marker_high_ratio=0.8)), {})

    def _fly(self, heights, **more):
        mon, said = PlanetaryFlightMonitor(), []
        with use_language('en'):
            for i, km in enumerate(heights):
                snap = _altimeter(f'{km:.1f}km', km / 1800.0, pitch=more.get('pitch', 30.0))
                said += [text for text, _p, _k in mon.update(
                    snap, altitude_m=km * 1000.0, supercruise=True, now_mono=float(i),
                    **{k: v for k, v in more.items() if k != 'pitch'}).alerts]
        return said

    def test_climbing_out_names_the_line_and_gives_no_advice(self):
        for stage in (None, 'direct', 'around'):
            self.assertEqual(self._fly((10, 20, 24, 27, 60, 95, 120), guided_stage=stage), ['Passed the drop line, 25 kilometers'])

    def test_level_advice_only_on_the_way_to_a_port_on_the_same_planet(self):
        said = self._fly((60, 95, 120), destination_here=True)
        self.assertTrue(any('100 kilometer orbital altitude' in s for s in said), said)

    def test_sinking_towards_the_line_warns_once_unless_the_guide_leads_down(self):
        self.assertEqual(self._fly((120, 60, 38, 34, 30), pitch=-2.0).count('Close to the drop line, 25 kilometers'), 1)
        self.assertEqual(self._fly((120, 60, 38, 34, 30), pitch=-70.0).count('Close to the drop line, 25 kilometers'), 1)
        self.assertEqual([s for s in self._fly((120, 60, 38, 34, 30), pitch=-30.0) if 'drop line' in s], [])  # a glide begins
        self.assertEqual([s for s in self._fly((120, 60, 38, 34, 30), pitch=-30.0, guided_stage='descend') if 'drop line' in s], [])
        self.assertEqual(self._fly((120, 38, 34, 60, 38), pitch=20.0).count('Close to the drop line, 25 kilometers'), 2)

    def test_nose_down_below_the_line_is_never_a_glide(self):
        self.assertTrue(any('Keep pitching up' in s for s in self._fly((12, 10), pitch=-20.0)))

    def test_too_flat_while_low_still_says_to_pitch_up(self):
        self.assertIn('Altitude still 12 kilometers, drop line at 25 kilometers. Keep pitching up', self._fly((10, 12), pitch=5.0))


class JournalLineTests(unittest.TestCase):
    def test_entering_and_leaving_orbital_cruise(self):
        from elite_access.accessibility import AccessibilityEngine
        from elite_access.ship_feedback import ShipOperationFeedback
        with use_language('en'):
            feedback = ShipOperationFeedback(AccessibilityEngine())
            self.assertEqual(feedback._orbital_line_text('Dromi 3 a'), '')
            feedback.orbital_line = ('Dromi 3 a', 699_400.0)
            self.assertEqual(feedback._orbital_line_text('Dromi 3 a'), ', 700 kilometers')
            self.assertEqual(feedback._orbital_line_text('Dromi 3 b'), '')  # never the height of another planet

    def test_what_the_journal_says_twice_is_not_orbital_cruise(self):
        from elite_access.accessibility import AccessibilityEngine
        from elite_access.ship_feedback import ShipOperationFeedback
        feedback = ShipOperationFeedback(AccessibilityEngine())
        feedback.orbital_line = ('Matet 3', 700_000.0)
        said = []

        def event(kind, second, **data):
            said.extend(m.text for m in feedback._on_journal(kind, {'timestamp': f'2026-12-20T22:57:{second}Z', 'event': kind, **data}, verbosity='normal')
                        if 'orbital' in m.text)
        with use_language('en'):
            event('SupercruiseEntry', 10)
            event('ApproachBody', 10, Body='Matet 3')
            event('ApproachBody', 48, Body='Matet 3')
            event('SupercruiseExit', 49, Body='Matet 3', BodyType='Planet')
            event('ApproachBody', 49, Body='Matet 3')
        self.assertEqual(said, ['Entering orbital cruise, Matet 3', 'Entering orbital cruise, Matet 3, 700 kilometers'])

    def test_which_planet_the_ship_is_at(self):
        here = None
        for kind, data, expected in (
            ('ApproachBody', {'BodyID': 8}, 8), ('ApproachSettlement', {'BodyID': 8}, 8),
            ('SupercruiseExit', {'BodyID': 8, 'BodyType': 'Planet'}, 8), ('Docked', {}, 8), ('Undocked', {}, 8), ('SupercruiseEntry', {}, 8),
            ('LeaveBody', {'BodyID': 8}, None), ('SupercruiseExit', {'BodyID': 12, 'BodyType': 'Station'}, None),
            ('LoadGame', {}, None), ('Location', {'BodyID': 8, 'BodyType': 'Planet'}, 8), ('FSDJump', {'BodyID': 2, 'BodyType': 'Star'}, None),
        ):
            here = planet_here(here, kind, data)
            self.assertEqual(here, expected, kind)

    def test_lines_of_the_last_planet_are_forgotten(self):
        mon = PlanetaryFlightMonitor()
        mon.update(_altimeter('1.79Mm', 0.994663), body_name='Dromi 3 a', altitude_m=1_790_000.0, supercruise=True, now_mono=0.0)
        self.assertIn('OC', mon.lines_m)
        mon.leave_orbit()
        self.assertIn('OC', mon.lines_m)
        mon.update(OrbitalHudSnapshot(active=True), body_name='Dromi 3 b', altitude_m=1_000_000.0, supercruise=True, now_mono=1.0)
        self.assertEqual(mon.lines_m, {})

    def test_the_worker_hands_the_line_over(self):
        rt, _ = _worker()
        feedback = SimpleNamespace()
        rt.controller = SimpleNamespace(verbosity='normal', _ship_feedback=feedback)
        rt.vals.update({'position.altitude': 1_790_000.0, 'location.body': 'Dromi 3 a'})
        rt._orbital_samples.put(_altimeter('1.79Mm', 0.994663))
        rt._poll_attitude_monitor()
        self.assertEqual(feedback.orbital_line[0], 'Dromi 3 a')
        self.assertAlmostEqual(feedback.orbital_line[1] / 1000.0, 699.3, delta=0.5)


class ScannerAttitudeTests(unittest.TestCase):
    def test_same_as_the_games_scale_on_the_take_off(self):
        for body, pitch, roll in (
            ((3e-05, -1.52679, -2.44982, 4.39475), 58.09, 0.0),
            ((-1.95e-05, -1.95748, -2.08612, 4.79468), 46.82, 0.0),
        ):
            nose, tilt = attitude_from_scanner(_scanner((*body, False)))
            self.assertAlmostEqual(nose, pitch, delta=0.5)
            self.assertAlmostEqual(tilt, roll, delta=0.5)

    def test_sides(self):
        self.assertEqual(attitude_from_scanner(_scanner((3.0, 0.0, 0.0, 1.0, False))), (0.0, 90.0))   # planet to the right
        self.assertEqual(attitude_from_scanner(_scanner((-3.0, 0.0, 0.0, 1.0, False))), (0.0, -90.0))
        self.assertEqual(abs(attitude_from_scanner(_scanner((0.0, 3.0, 0.0, 1.0, False)))[1]), 180.0)  # above the head

    def test_no_tilt_with_the_nose_almost_straight_down(self):
        nose, tilt = attitude_from_scanner(_scanner((0.1, -0.3, 3.0, 1.0, False)))
        self.assertLess(nose, -80.0)
        self.assertIsNone(tilt)

    def test_the_largest_planet_counts_and_stars_do_not(self):
        nose, tilt = attitude_from_scanner(_scanner((0.0, 3.0, 0.0, 9.0, True), (3.0, 0.0, 0.0, 0.1, False), (0.0, -3.0, 0.0, 1.0, False)))
        self.assertEqual((nose, tilt), (0.0, 0.0))
        self.assertIsNone(attitude_from_scanner(_scanner()))
        self.assertIsNone(attitude_from_scanner(None))

    def _high(self, **more):
        return OrbitalHudSnapshot(active=True, altitude_text='993km', heading_deg=93.0, **more)

    def test_left_alt_p_and_the_warning_above_orbital_cruise(self):
        rt, _ = _worker()
        rt._latest_radar_snap, rt._latest_radar_snap_mono = _scanner((-1.0, 2.6, 1.6, 0.7, False)), time.monotonic()
        with use_language('en'):
            seen = rt._with_scanner_attitude(self._high(), True)
            self.assertEqual(format_orbital_hud(seen, supercruise=True, above_orbital_cruise=True),
                             'Altitude 993 kilometers, nose 30 degrees below the horizon, upside down, tilted left 159 degrees, supercruise, heading 93 degrees')
            rt.vals.update({'flight.supercruise': True, 'position.altitude': 993_000.0})
            rt._orbital_samples.put(self._high())
            rt._poll_attitude_monitor()
            self.assertTrue(any(s.startswith('Ship inverted, roll right 159 degrees') for s in rt.said), rt.said)
            self.assertFalse(any('steep' in s for s in rt.said), rt.said)

    def test_old_scanner_readings_and_the_games_own_scale(self):
        rt, _ = _worker()
        rt._latest_radar_snap, rt._latest_radar_snap_mono = _scanner((0.0, 3.0, 0.0, 1.0, False)), time.monotonic() - 5.0
        self.assertIsNone(rt._with_scanner_attitude(self._high(), True).roll_deg)
        rt._latest_radar_snap_mono = time.monotonic()
        self.assertEqual(rt._with_scanner_attitude(self._high(pitch_deg=1.0, roll_deg=2.0), True).roll_deg, 2.0)
        self.assertIsNone(rt._with_scanner_attitude(self._high(), False).roll_deg)
        self.assertEqual(abs(rt._with_scanner_attitude(self._high(), True).roll_deg), 180.0)


if __name__ == '__main__':
    unittest.main()
