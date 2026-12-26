"""Flies through the real worker parts with made-up readings and listens to everything that is said near a planet."""
from __future__ import annotations

import math
import queue
import time
from types import SimpleNamespace
import unittest
import unittest.mock

from elite_access.attitude_monitor import AttitudeSpeechMonitor
from elite_access.enhanced_beacon import PlanetGuide
from elite_access.i18n import use_language
from elite_access.planetary_monitor import PlanetaryFlightMonitor
from elite_access.ui import UIProvider
from native.radar_bridge import RadarSnapshot
from native.scaleform.models import CompassSnapshot
from native.ship_state import NearBodyView
from test_planet_guide import DROMI, Flight, _sub, _unit
from test_star_detour_and_audio_regressions import _make_worker, _sphere


def _worker(*, beacon=True):
    rt, soundscape, beacon_calls, _align = _make_worker(beacon_enabled=beacon, rad_snap=None)
    rt.planet_guide = PlanetGuide()
    rt._planet_stage, rt._planet_guiding, rt._planet_texts = None, False, []
    rt._last_fsd_jump_arrival_mono = -1e9
    rt._status_planet_radius_m = DROMI
    rt._current_approach_body_id = rt._status_dest_body_id = None
    rt._docking_granted_active = rt._docking_computer_active = False
    rt.attitude_monitor, rt.planetary_monitor = AttitudeSpeechMonitor(), PlanetaryFlightMonitor()
    rt._orbital_samples, rt._radar_samples = queue.Queue(), queue.Queue()
    rt._orbital_monitor_active, rt._orbital_hold_level, rt._horizon_error_announced = True, False, False
    rt._last_orbital_body_name = rt.horizon_beacon = rt.proximity_beacon = None
    rt._cached_compass = None
    rt.said = []
    rt.deliver = lambda msgs: rt.said.extend(m.text for m in msgs)
    rt.record = lambda *_a, **_k: None
    rt._sync_dashboard_context = lambda: None
    rt._recent_destination_name = lambda: 'Aitkins Hub'
    rt.vals = {'context.vehicle': 'ship', 'vehicle.docked': False, 'flight.supercruise': True, 'navigation.gui_focus': 0}
    rt._read_valid_state = rt.vals.get
    rt.hud = SimpleNamespace(cruise_distance=None, cruise_name='Aitkins Hub', target_distance=None, speed_text=None)
    rt.provider = UIProvider.__new__(UIProvider)
    rt.provider.latest_hud_snapshot = lambda max_age_s=2.5, topic=None: rt.hud
    rt.provider.latest_compass_snapshot = lambda max_age_s=1.5: None
    return rt, beacon_calls


class PlanetGuidanceRuntimeTests(unittest.TestCase):
    def _look(self, rt, flight, clock):
        """Hand one moment of the flight to every part that has a say near a planet."""
        port, down = flight.seen(_unit(_sub(flight.port, flight.pos))), flight.seen(_unit(tuple(-x for x in flight.pos)))
        off = math.degrees(math.acos(max(-1.0, min(1.0, port[1]))))
        compass = CompassSnapshot(
            active=True, in_front=port[1] >= 0, prev_dir=1, vector=port, azimuth_deg=math.degrees(math.atan2(port[0], port[1])),
            elevation_deg=math.degrees(math.asin(port[2])), off_axis_deg=off, aligned=off < 5.5, validated=True)
        # The scanner's planet has the right direction and a size that is far too small
        radar = RadarSnapshot(visible=True, spheres=(_sphere(2.9 * down[0], 2.9 * down[2], 2.9 * down[1], 0.66),))
        rt.vals['position.altitude'] = flight.height
        km = flight.distance / 1e3
        rt.hud.cruise_distance = f'{km / 1e3:.2f}Mm' if km >= 1000 else f'{km:.0f}km'
        radar = RadarSnapshot(visible=True, spheres=radar.spheres + tuple(getattr(rt, 'moons', ())))
        rt._latest_raw_compass_snap, rt._latest_radar_snap, rt._latest_radar_snap_mono = compass, radar, time.monotonic()
        rt._radar_samples.put(radar)
        rt._orbital_samples.put(SimpleNamespace(active=True, pitch_deg=-flight.nose_down_deg, roll_deg=0.0, heading_deg=0.0, gravity_g=0.26))
        rt._poll_radar_monitor()
        rt._poll_attitude_monitor()
        rt._drain_enhanced_speech()

    def _fly(self, flight, *, beacon=True, seconds=900.0, each=None):
        rt, calls = _worker(beacon=beacon)
        real = time.monotonic
        base = real()
        with use_language('en'), unittest.mock.patch('time.monotonic', lambda: base + flight.time):
            while flight.height > 26_000.0 and flight.time < seconds:
                flight.step(0.25)
                if round(flight.time * 4) % 2 == 0:
                    if each is not None:
                        each(rt, flight)
                    self._look(rt, flight, base)
        return rt, calls

    def test_beacon_and_speech_agree_all_the_way_down(self):
        for around, first in ((34, 'Aitkins Hub is on this side of the planet'), (150, 'Aitkins Hub is on the far side of the planet, beacon guiding you around')):
            with self.subTest(around=around):
                rt, calls = self._fly(Flight(DROMI, 1_731_000.0, around, nose_down_deg=50.0))
                turns = ('Turn', 'Pitch', 'Left', 'Right', 'Up', 'Down', 'Behind', 'Planetary flight')
                rest = [s for s in rt.said if not s.startswith(turns) and not s.endswith(' kilometers')]
                self.assertEqual(rest[0], first)
                self.assertEqual(rest[-1], 'Descend now, beacon on Aitkins Hub')
                self.assertEqual(len(rest), 2 if around == 34 else 3, rest)
                for text in rt.said:
                    for gone in ('blocking', 'detour', 'Path clear', 'behind the planet', 'too steep', 'hold level', 'receding'):
                        self.assertNotIn(gone, text)
                self.assertGreater(len(calls), 50)

    def test_nothing_warns_of_the_planet_while_the_flags_still_say_supercruise(self):
        """The ship has begun to glide, but the status flags follow seconds later (the owner's first landing)."""
        for nose_down in (35.0, 55.0, 70.0):
            flight = Flight(DROMI, 22_000.0, 0.45, nose_down_deg=nose_down)  # about 32 kilometres from the port
            rt, _calls = _worker()
            glides = [False]
            rt._latest_orbital_snapshot = lambda: SimpleNamespace(
                active=True, pitch_deg=-nose_down, pitch_sweet_min=-60 if glides[0] else -6, pitch_sweet_max=-5 if glides[0] else 6)
            base = time.monotonic()
            with use_language('en'), unittest.mock.patch('time.monotonic', lambda: base + flight.time):
                for moment in range(16):
                    flight.time += 0.4
                    if moment == 4:  # still descending in orbital cruise until here
                        rt.said.clear()
                        rt._note_supercruise_left('Planet')
                        rt._status_planet_radius_m = None  # the guide lost its readings here and gave up after 3 seconds
                    glides[0] = moment >= 5
                    rt._poll_glide_start()
                    self._look(rt, flight, base)
            self.assertEqual(rt.said.count('Glide engaged'), 1, rt.said)
            for text in rt.said:
                for gone in ('blocking', 'detour', 'Path clear', 'behind the planet', 'Keep pitching', 'Start descent'):
                    self.assertNotIn(gone, text)

    def test_beacon_off_keeps_the_spoken_planet_warning_only_when_the_planet_is_in_between(self):
        for around, warned in ((34, False), (150, True)):
            with self.subTest(around=around):
                rt, _calls = _worker(beacon=False)
                f = Flight(DROMI, 1_731_000.0, around, nose_down_deg=70.0)
                with use_language('en'):
                    self._look(rt, f, 0.0)
                self.assertEqual(any('Planet blocking path ahead' in s for s in rt.said), warned, rt.said)

    def test_keys_that_read_something_else_do_not_restart_the_guidance(self):
        def press_keys(rt, flight):
            whole = rt.hud
            other = SimpleNamespace(cruise_distance=None, cruise_name=None, speed_text='100km/s')
            pressed = int(flight.time) % 7 == 0
            rt.provider.latest_hud_snapshot = lambda max_age_s=2.5, topic=None: (
                whole if topic == 'summary' and not pressed else None if topic else other)
        rt, _calls = self._fly(Flight(DROMI, 1_731_000.0, 150, nose_down_deg=50.0), each=press_keys)
        self.assertEqual(sum('far side' in s for s in rt.said), 1, rt.said)
        self.assertFalse(any('this side' in s or 'Keep pitching' in s for s in rt.said), rt.said)
        self.assertEqual(rt.said.count('Descend now, beacon on Aitkins Hub'), 1)

    def test_a_moon_close_by_does_not_repeat_its_turn(self):
        rt, _calls = _worker()
        f = Flight(DROMI, 1_731_000.0, 34, nose_down_deg=50.0)
        rt.moons = (_sphere(0.3, 0.1, 3.3, 1.2),)
        base = time.monotonic()
        with use_language('en'), unittest.mock.patch('time.monotonic', lambda: base + f.time):
            for _ in range(80):
                f.time += 0.5
                self._look(rt, f, base)
        self.assertLessEqual(sum(s.startswith(('Beacon guiding', 'Turn', 'Pitch')) for s in rt.said), 3, rt.said)
        self.assertFalse(any('behind the planet' in s for s in rt.said), rt.said)

    def test_the_planet_warning_comes_when_the_beacon_points_elsewhere(self):
        for how in ('interdicted', 'jump'):
            with self.subTest(how=how):
                rt, _calls = _worker()
                rt.vals['warning.interdicted'] = how == 'interdicted'
                rt._escape_align_active = rt._escape_align_is_jump = how == 'jump'
                with use_language('en'):
                    self._look(rt, Flight(DROMI, 1_731_000.0, 34, nose_down_deg=70.0), 0.0)
                self.assertTrue(any('Planet blocking path ahead' in s for s in rt.said), rt.said)

    def test_beacon_switched_on_late_still_says_the_side(self):
        def switch(rt, flight):
            rt.spatial_beacon.enabled = flight.time > 20.0
            if not rt.spatial_beacon.enabled:
                self.assertFalse(any('far side' in s for s in rt.said))
        rt, _calls = self._fly(Flight(DROMI, 1_731_000.0, 150, nose_down_deg=50.0), each=switch)
        self.assertEqual(sum('far side' in s for s in rt.said), 1, rt.said)

    def test_beacon_off_never_says_behind_the_planet_while_the_port_is_in_view(self):
        rt, _calls = self._fly(Flight(DROMI, 1_731_000.0, 34, nose_down_deg=50.0), beacon=False)
        self.assertFalse(any('behind the planet' in s for s in rt.said), rt.said)

    def _beside_sharur(self, *, body=None, scanner=True):
        """The ship has just left the emergency stop beside Sharur A 3. The planet is behind it and the station too."""
        rt, calls = _worker()
        rt._status_planet_radius_m, rt._orbital_monitor_active = None, False
        rt.vals['position.altitude'] = 0  # all that the game says beside such a planet
        rt._recent_destination_name = lambda: 'Battuta Station'
        rt.hud.cruise_name, rt.hud.cruise_distance = 'Battuta Station', '633Ls'
        a = math.radians(132.0)
        rt._latest_raw_compass_snap = CompassSnapshot(
            active=True, in_front=False, prev_dir=1, vector=(math.sin(a), math.cos(a), 0.0), azimuth_deg=132.0, elevation_deg=0.0,
            off_axis_deg=132.0, aligned=False, validated=True)
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, -4.19, 3.4),)) if scanner else None
        rt._latest_ship_state_snapshot = lambda: SimpleNamespace(near_body=body(time.monotonic()) if body else None)
        return rt, calls

    @staticmethod
    def _planet(now, **changes):
        return NearBodyView(**{'captured_mono': now, 'name': 'Sharur A 3', 'distance_m': 77_739_000.0, 'radius_m': 70_656_322.0,
                               'is_planet': True, 'same_place': True, 'direction': (0.0, -1.0, 0.0), **changes})

    def _moments(self, rt, count, clock):
        with use_language('en'), unittest.mock.patch('time.monotonic', lambda: clock[0]):
            for _ in range(count):
                clock[0] += 0.5
                if rt.scanner is not None:
                    rt._latest_radar_snap, rt._latest_radar_snap_mono = rt.scanner, clock[0]
                    rt._radar_samples.put(rt.scanner)
                rt._poll_radar_monitor()
                rt._evaluate_enhanced_beacon()
                rt._drain_enhanced_speech()

    def test_the_beacon_leads_away_from_a_planet_in_the_way(self):
        rt, _calls = self._beside_sharur(body=self._planet)
        self._moments(rt, 8, [time.monotonic()])
        solution = rt._latest_enhanced_solution
        self.assertEqual(solution.detour_kind, 'planet_away')
        self.assertLess(solution.guided_off_axis_deg, 1.0)
        self.assertEqual(rt.said, ['Sharur A 3 is in the way, beacon guiding you away first'])

    def test_neither_heat_nor_a_moon_turns_the_ship_back_to_the_planet(self):
        for hot, moon in ((True, False), (False, True)):
            with self.subTest(hot=hot):
                rt, _calls = self._beside_sharur(body=self._planet)
                if hot:
                    rt.vals['warning.overheating'] = True
                    rt._fresh_heat_pct = lambda: 70.0
                if moon:
                    rt.scanner = RadarSnapshot(visible=True, spheres=(*rt.scanner.spheres, _sphere(0.6, 0.0, 2.5, 0.9)))
                self._moments(rt, 8, [time.monotonic()])
                self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_away')
                self.assertLess(rt._latest_enhanced_solution.guided_off_axis_deg, 1.0)
                self.assertFalse(any('detour' in s or 'around' in s for s in rt.said), rt.said)

    def test_a_destination_in_another_system_counts_as_far(self):
        rt, _calls = self._beside_sharur(body=self._planet)
        rt.hud.cruise_name, rt.hud.cruise_distance = 'Dromi', '4.11Ly'
        self._moments(rt, 6, [time.monotonic()])
        self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_away')

    def test_the_beacon_waits_when_the_reading_of_the_planet_is_lost(self):
        rt, _calls = self._beside_sharur(body=self._planet)
        clock = [time.monotonic()]
        self._moments(rt, 6, clock)
        rt.said.clear()
        rt._latest_ship_state_snapshot = lambda: None
        self._moments(rt, 14, clock)  # the guide bridges the first seconds with its last reading, then the beacon is quiet
        self.assertTrue(rt._beacon_blind)
        self.assertFalse(any('detour' in s or 'around' in s for s in rt.said), rt.said)
        self._moments(rt, 20, clock)
        self.assertFalse(rt._beacon_blind)

    def test_a_star_on_the_scanner_stays_a_star_while_a_planet_is_the_nearest_body(self):
        rt, _calls = self._beside_sharur(body=lambda now: self._planet(now, same_place=False))
        rt.vals.pop('position.altitude')
        rt.vals['warning.overheating'] = True
        rt._fresh_heat_pct = lambda: 80.0
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 3.0, 1.2),))
        self._moments(rt, 4, [time.monotonic()])
        self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'hazard_star')

    def _beside_orna(self, distance_m, **changes):
        rt, calls = self._beside_sharur(body=lambda now: self._planet(now, **{
            'name': 'Orna', 'is_planet': False, 'is_star': True, 'radius_m': 118_456_600.0, 'distance_m': distance_m, **changes}))
        rt.vals.pop('position.altitude')
        rt.hud.cruise_name = rt._recent_destination_name = 'Mukherjee Orbital'
        rt._recent_destination_name = lambda: 'Mukherjee Orbital'
        return rt, calls

    def test_the_beacon_leads_away_from_a_star_also_when_the_ship_is_hot(self):
        for heat in (50.0, 130.0):
            with self.subTest(heat=heat):
                rt, _calls = self._beside_orna(172_014_000.0)
                rt.vals['warning.overheating'] = heat > 100.0
                rt._fresh_heat_pct = lambda heat=heat: heat
                self._moments(rt, 8, [time.monotonic()])
                self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_away')
                self.assertLess(rt._latest_enhanced_solution.guided_off_axis_deg, 1.0)
                self.assertEqual(rt.said, ['Orna is in the way, beacon guiding you away first'])

    def test_a_star_beside_the_ship_is_left_to_the_older_detour_when_that_is_better(self):
        far = 2.2 * 118_456_600.0
        for what in ('jump', 'scooping', 'white dwarf', 'another body on the scanner'):
            with self.subTest(what=what):
                rt, _calls = self._beside_orna(1e7 if what == 'white dwarf' else far, **({'radius_m': 7e6} if what == 'white dwarf' else
                                                       {'same_place': False} if what.startswith('another') else {}))
                if what == 'jump':
                    rt._last_fsd_jump_arrival_mono = time.monotonic()
                self.assertIsNone(rt._read_star_facts(what == 'scooping'))
        rt, _calls = self._beside_orna(far)
        self.assertTrue(rt._read_star_facts(False).star)

    def _goal_at(self, rt, degrees):
        a = math.radians(degrees)
        rt._latest_raw_compass_snap = CompassSnapshot(
            active=True, in_front=degrees < 90.0, prev_dir=1, vector=(math.sin(a), math.cos(a), 0.0), azimuth_deg=degrees, elevation_deg=0.0,
            off_axis_deg=degrees, aligned=degrees < 5.0, validated=True)

    def test_scooping_beside_a_star_does_not_end_the_way_out(self):
        rt, _calls = self._beside_orna(1.55 * 118_456_600.0)
        clock = [time.monotonic()]
        self._moments(rt, 6, clock)
        for heat in (55.0, 75.0):
            rt.vals['flight.scooping_fuel'] = True
            rt._fresh_heat_pct = lambda heat=heat: heat
            self._moments(rt, 12, clock)
            self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_away')
            self.assertLess(rt._latest_enhanced_solution.guided_off_axis_deg, 1.0)
        self.assertEqual(rt.said, ['Orna is in the way, beacon guiding you away first'])

    def test_heat_does_not_change_who_leads_around_a_star(self):
        rt, _calls = self._beside_orna(3.0 * 118_456_600.0)
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 3.0, 0.8),))
        self._goal_at(rt, 10.0)
        clock = [time.monotonic()]
        for heat in (50.0, 70.0, 60.0, 80.0):
            rt._fresh_heat_pct = lambda heat=heat: heat
            self._moments(rt, 6, clock)
            self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_around')
        self.assertEqual([s for s in rt.said if 'guiding' in s], ['Orna is in the way, beacon guiding you around it'])
        self.assertNotIn('Path clear', ' '.join(rt.said))

    def test_the_path_is_called_clear_only_when_the_beacon_is_on_the_destination(self):
        rt, _calls = self._beside_orna(3.0 * 118_456_600.0)
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 3.0, 0.8),))
        self._goal_at(rt, 10.0)
        clock = [time.monotonic()]
        self._moments(rt, 6, clock)
        rt._fresh_heat_pct = lambda: 80.0
        self._goal_at(rt, 60.0)  # in view, but the older detour still leads a hot ship away from the star
        self._moments(rt, 6, clock)
        solution = rt._latest_enhanced_solution
        self.assertEqual(any('Path clear' in s for s in rt.said), not solution.detour_active, rt.said)

    def test_a_star_out_of_the_way_does_not_repeat_the_way_around_another_body(self):
        rt, _calls = self._beside_orna(4.0 * 118_456_600.0, direction=(0.0, -1.0, 0.0))
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, -4.0, 0.9), _sphere(0.3, 0.0, 2.5, 0.9)))
        self._goal_at(rt, 0.0)
        self._moments(rt, 30, [time.monotonic()])
        self.assertLessEqual(sum('guiding' in s for s in rt.said), 1, rt.said)

    def test_after_a_jump_the_older_detour_keeps_leading(self):
        rt, _calls = self._beside_orna(2.2 * 118_456_600.0)
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 3.0, 0.8),))
        self._goal_at(rt, 10.0)
        clock = [time.monotonic()]
        rt._last_fsd_jump_arrival_mono = clock[0]
        self._moments(rt, 90, clock)  # past the 35 seconds that count as an arrival
        self.assertEqual(sum('guiding' in s for s in rt.said), 1, rt.said)

    def test_a_star_that_is_not_in_the_way_keeps_its_warnings(self):
        rt, _calls = self._beside_orna(3.0 * 118_456_600.0)
        rt._latest_raw_compass_snap = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, vector=(0.0, 1.0, 0.0), azimuth_deg=0.0, elevation_deg=0.0, off_axis_deg=0.0,
            aligned=True, validated=True)
        self._moments(rt, 6, [time.monotonic()])
        self.assertIsNone(rt._planet_stage)
        self.assertFalse(rt._beacon_leads_around)

    def test_an_emergency_stop_does_not_clear_the_path(self):
        for hot in (False, True):
            with self.subTest(hot=hot):
                rt, _calls = self._beside_sharur()  # without the game's numbers, so the old way around leads
                rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 4.19, 3.4),))
                clock = [time.monotonic()]
                self._moments(rt, 4, clock)
                self.assertTrue(rt.enhanced_router.leading_around)
                rt.said.clear()
                rt.vals.update({'flight.supercruise': False, 'warning.overheating': hot})
                self._moments(rt, 8, clock)
                for text in rt.said:
                    self.assertNotIn('Path clear', text)
                    self.assertNotIn('Star', text)

    def test_the_beacon_waits_for_the_first_reading_after_leaving_a_planet(self):
        rt, _calls = self._beside_sharur(body=lambda now: NearBodyView(captured_mono=now))
        rt.scanner = None
        rt._latest_radar_snap = None
        clock = [time.monotonic()]
        self._moments(rt, 5, clock)
        self.assertTrue(rt._beacon_blind)
        self.assertEqual(rt.said, [])
        self._moments(rt, 4, clock)
        self.assertFalse(rt._beacon_blind)

    def test_a_planet_far_away_or_not_the_one_on_the_scanner_is_not_used(self):
        now = time.monotonic()
        for change in ({'distance_m': 3e9}, {'same_place': False}, {'is_planet': False, 'radius_m': None}, {'captured_mono': now - 9.0}):
            with self.subTest(change=change):
                rt, _calls = self._beside_sharur(body=lambda t, change=change: self._planet(t, **change))
                self.assertIsNone(rt._read_planet_facts('Sharur A 3'))

    def test_no_planet_talk_once_docking_is_granted_except_hitting_the_ground(self):
        for granted, computer, expected in ((False, False, ['pull', 'upside']), (True, False, ['pull']), (True, True, [])):
            with self.subTest(granted=granted, computer=computer):
                rt, _calls = _worker()
                rt.vals['flight.supercruise'] = False
                rt._docking_granted_active, rt._docking_computer_active = granted, computer
                rt.hud.speed_text = '90'
                with use_language('en'):
                    for height, pitch, roll in ((400.0, 0.0, 0.0), (340.0, -30.0, 0.0), (330.0, -30.0, 120.0)):
                        rt.vals['position.altitude'] = height
                        rt._orbital_samples.put(SimpleNamespace(active=True, pitch_deg=pitch, roll_deg=roll, heading_deg=0.0))
                        rt._poll_attitude_monitor()
                heard = [w for w, sign in (('pull', 'pull up'), ('upside', 'Ship inverted')) if any(sign in s for s in rt.said)]
                self.assertEqual(heard, expected, rt.said)
                if computer:
                    self.assertEqual(rt.said, [])

    def test_horizon_sounds_rest_while_docking(self):
        rt, _calls = _worker()
        seen = []
        rt.horizon_beacon = SimpleNamespace(update_orbital=seen.append, set_beacon_guiding=lambda _g: None)
        snap = SimpleNamespace(active=True, pitch_deg=0.0, roll_deg=170.0)
        for granted, computer in ((False, False), (True, False), (False, True)):
            rt._docking_granted_active, rt._docking_computer_active = granted, computer
            rt._on_orbital_sample(snap)
        self.assertEqual(seen, [snap, None, None])


if __name__ == '__main__':
    unittest.main()
