"""Flies through the real worker parts with made-up readings and listens to everything that is said near a planet."""
from __future__ import annotations

from dataclasses import replace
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
from native.surroundings import RingAround, SpaceObject, StationAround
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


class Descent(Flight):
    """A ship that holds one angle on the way down to a planet. Its destination is the planet, so the compass points to the centre."""

    def __init__(self, radius, height, nose_down_deg):
        super().__init__(radius, height, 0.0, nose_down_deg=nose_down_deg)
        self.port, self.angle = (0.0, 0.0, 0.0), math.radians(nose_down_deg)

    def step(self, dt=0.25):
        height = self.height - max(2_500.0, self.height / 12.0) * math.sin(self.angle) * dt
        self.pos, self.time = (0.0, 0.0, self.radius + height), self.time + dt


MATET_3 = 5_404_913.0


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

    def _down_to_matet_3(self, *, known=True, nose_down=25.0):
        """The descent of 2026-12-26 from 2.5 megameters. ``known`` is whether the status names the planet and the destination."""
        rt, _calls = _worker()
        rt._status_planet_radius_m, rt._recent_destination_name = MATET_3, lambda: 'Matet 3'
        rt.hud.cruise_name = 'Matet 3'
        if known:
            rt.vals['location.body'] = rt.vals['navigation.destination'] = 'Matet 3'
            rt._status_dest_body_id = 11
        flight, base = Descent(MATET_3, 2_500_000.0, nose_down), time.monotonic()
        with use_language('en'), unittest.mock.patch('time.monotonic', lambda: base + flight.time):
            while flight.height > 26_000.0 and flight.time < 400.0:
                flight.step(0.25)
                if round(flight.time * 4) % 2 == 0:
                    self._look(rt, flight, base)
        return rt

    def test_a_planet_that_is_the_destination_is_never_in_the_way(self):
        wrong = ('blocking', 'around the planet', 'Path clear', 'behind the planet', 'Keep pitching up', 'hold level')
        for nose_down in (15.0, 25.0, 45.0):
            with self.subTest(nose_down=nose_down):
                said = self._down_to_matet_3(nose_down=nose_down).said
                self.assertEqual([s for s in said if any(w in s for w in wrong)], [], said)
        self.assertTrue(any(w in s for s in self._down_to_matet_3(known=False).said for w in wrong))  # what the owner heard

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

    def _near_otegine(self, *, dest_body=27, near='moon'):
        """The approach on 2026-12-26. A moon is the nearest body, and the planet behind it hides Aldrich Station."""
        rt, calls = self._beside_sharur(body=lambda now: self._planet(
            now, name='Otegine AB 2 b', distance_m=20_000_000.0, radius_m=1_480_001.0, same_place=False) if near == 'moon' else NearBodyView(captured_mono=now))
        rt.hud.cruise_name, rt.hud.cruise_distance = 'Aldrich Station', '0.80Ls'
        rt._recent_destination_name = lambda: 'Aldrich Station'
        rt._latest_raw_compass_snap = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, vector=(0.0, 1.0, 0.0), azimuth_deg=0.0, elevation_deg=0.0,
            off_axis_deg=0.0, aligned=True, validated=True)
        planet, moon = _unit((0.05, 0.0, 1.0)), (1.0, 0.0, 0.0)  # right, up, forward
        rt.scanner = RadarSnapshot(
            visible=True, spheres=(_sphere(2.0, 0.0, 0.2, 0.9), _sphere(3.0 * planet[0], 0.0, 3.0 * planet[2], 0.6)),
            surroundings=(
                SpaceObject(('body', 22 << 55 | 7), 'moon', 20_000_000.0, moon, name='Otegine AB 2 b', radius_m=1_480_001.0),
                SpaceObject(('body', 19 << 55 | 7), 'planet', 200_000_000.0, planet, name='Otegine AB 2', radius_m=15_223_745.0)))
        rt._status_dest_body_id = dest_body
        rt._objects_around = lambda: rt.scanner.surroundings
        rt._name_is_known = lambda _name: True
        return rt, calls

    def test_a_planet_in_the_way_counts_while_a_moon_is_nearer(self):
        for near in ('moon', 'nothing'):
            with self.subTest(near=near):
                rt, _calls = self._near_otegine(near=near)
                self._moments(rt, 8, [time.monotonic()])
                self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_around')
                self.assertLess(rt._latest_enhanced_solution.guided_vector[0], 0.0)  # past the side that is nearer to the station
                self.assertEqual(rt.said, ['Aldrich Station is on the far side of the planet, beacon guiding you around'])

    def _ringed(self, *, height, distance='900Ls', known=True):
        """Dromi 1 is ahead and below, and the straight way to a far station goes down through its ring."""
        rt, calls = self._near_otegine(near='nothing')
        rt.hud.cruise_name, rt.hud.cruise_distance = 'Dimery Prospect', distance
        rt._recent_destination_name = lambda: 'Dimery Prospect'
        rt._name_is_known = lambda _name: known
        up, forward = height, 3.0e6  # the nose is level with the ring, and the station lies 26 degrees below it
        a = math.radians(-26.0)
        rt._latest_raw_compass_snap = CompassSnapshot(
            active=True, in_front=True, prev_dir=1, vector=(0.0, math.cos(a), math.sin(a)), azimuth_deg=0.0, elevation_deg=-26.0,
            off_axis_deg=26.0, aligned=False, validated=True)
        far, down = math.hypot(up, forward), _unit((0.0, -up, forward))  # right, up, forward
        ring = RingAround(20 << 55 | 7, 'Dromi 1 A Ring', 1_937_400.0, 4_290_200.0, (0.0, 1.0, 0.0), (1.0, 0.0, 0.0))
        rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(3.0 * down[0], 3.0 * down[1], 3.0 * down[2], 0.5),), surroundings=(
            SpaceObject(('body', 19 << 55 | 7), 'planet', far, down, name='Dromi 1', radius_m=693_870.7, rings=(ring,)),))
        rt._objects_around = lambda: rt.scanner.surroundings
        return rt, calls

    def test_a_ring_in_the_way_is_said_and_led_around(self):
        rt, _calls = self._ringed(height=400_000.0)
        self._moments(rt, 6, [time.monotonic()])
        solution = rt._latest_enhanced_solution
        self.assertEqual(solution.detour_kind, 'planet_around')
        self.assertGreater(solution.guided_vector[2], -0.1)  # no longer down into the ring
        self.assertEqual(rt.said, ['Dromi 1 A Ring is in the way, beacon guiding you around it'])

    def test_a_ring_whose_name_the_pilot_cannot_know(self):
        rt, _calls = self._ringed(height=400_000.0, known=False)
        self._moments(rt, 6, [time.monotonic()])
        self.assertEqual(rt.said, ['A ring is in the way, beacon guiding you around it'])

    def test_a_ring_beside_the_way_changes_nothing(self):
        rt, _calls = self._ringed(height=-400_000.0)
        self._moments(rt, 6, [time.monotonic()])
        self.assertFalse(rt._latest_enhanced_solution.detour_active)
        self.assertEqual(rt.said, [])

    def test_a_destination_that_is_the_ring_itself(self):
        rt, _calls = self._ringed(height=400_000.0, distance='1.00Mm')
        rt.hud.cruise_name = 'Dromi 1 A Ring'
        rt._recent_destination_name = lambda: 'Dromi 1 A Ring'
        self._moments(rt, 6, [time.monotonic()])
        self.assertEqual(rt.said, [])

    def test_a_planet_with_rings_as_the_destination_also_when_the_game_gives_a_height(self):
        rt, _calls = self._ringed(height=60_000.0)
        rt.hud.cruise_name, rt._recent_destination_name = 'Dromi 1', lambda: 'Dromi 1'
        planet, = rt.scanner.surroundings
        down = _unit((0.0, -60_000.0, 5_000_000.0))
        rt.scanner = replace(rt.scanner, surroundings=(replace(planet, distance_m=5e6, unit_ruf=down),))
        rt.hud.cruise_distance, rt._status_dest_body_id = '5.00Mm', 19
        rt._latest_raw_compass_snap = replace(rt._latest_raw_compass_snap, vector=(down[0], down[2], down[1]))
        clock = [time.monotonic()]
        self._moments(rt, 6, clock)
        rt._status_planet_radius_m, rt.vals['position.altitude'], rt.vals['location.body'] = 693_870.7, 4_306_000.0, 'Dromi 1'
        self._moments(rt, 30, clock)
        self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_around')
        self.assertEqual(rt.said, ['Dromi 1 A Ring is in the way, beacon guiding you around it'])

    def _to_aldrich(self, *, station: bool, late: float = 0.6, slant: float = 3.1, start: float = 900e6):
        """The approach of 2026-12-28 to Aldrich Station, which lies inside a ring. The way was free, but the distance was read up to
        0.8 seconds before or after the planet, while the ship came closer by a seventh of the way each second. ``late`` is that gap."""
        rt, calls = self._near_otegine(near='nothing')
        pass_by, down_to = math.asin(1.53 * 15_223_745.0 / 39_740_000.0), math.radians(slant)
        out = (-math.cos(pass_by) * math.cos(down_to), math.sin(down_to), math.sin(pass_by) * math.cos(down_to))  # from the station to the ship
        ahead = tuple(-x for x in out)
        right = _unit((ahead[2], 0.0, -ahead[0]))
        up = tuple(ahead[(i + 1) % 3] * right[(i + 2) % 3] - ahead[(i + 2) % 3] * right[(i + 1) % 3] for i in range(3))
        seen = lambda v: tuple(sum(a * b for a, b in zip(v, axis)) for axis in (right, up, ahead))
        away = lambda t: start * math.exp(-t / 7.0)
        base = time.monotonic()
        with use_language('en'):
            for k in range(1, 40):
                t = 0.5 * k
                ship = tuple(s + away(t) * o for s, o in zip((39_740_000.0, 0.0, 0.0), out))
                centre, late_m = math.hypot(*ship), away(t - late)
                ring = RingAround(20 << 55 | 7, 'Otegine AB 2 A Ring', 19_936_997.0, 47_103_993.0, seen((0.0, 1.0, 0.0)), seen((1.0, 0.0, 0.0)))
                rt.scanner = RadarSnapshot(visible=True, spheres=(), surroundings=(SpaceObject(
                    ('body', 19 << 55 | 7), 'planet', centre, seen(tuple(-x / centre for x in ship)), name='Otegine AB 2', radius_m=15_223_745.0, rings=(ring,),
                    stations=(StationAround(27 << 55 | 7, 'Aldrich Station', away(t), (0.0, 0.0, 1.0)),) if station else ()),))
                rt.hud.cruise_distance = f'{late_m / 299_792_458.0:.2f}Ls' if late_m > 29.9e6 else f'{late_m / 1e6:.2f}Mm'
                ship_now = SimpleNamespace(near_body=None, captured_mono=base + t - late, nav_target=SimpleNamespace(
                    best_distance_m=late_m, target_name='Aldrich Station'))
                rt._latest_ship_state_snapshot = lambda ship_now=ship_now: ship_now
                with unittest.mock.patch('time.monotonic', lambda t=t: base + t):
                    rt._latest_radar_snap, rt._latest_radar_snap_mono = rt.scanner, base + t
                    rt._evaluate_enhanced_beacon()
                    rt._drain_enhanced_speech()
        return rt

    def test_a_free_way_to_a_station_in_a_ring_stays_silent_at_high_speed(self):
        for station in (True, False):  # the game's own place of the station, or only the distance on the display, as for a signal source
            for late in (-0.8, -0.4, 0.4, 0.8):
                with self.subTest(station=station, late=late):
                    self.assertEqual(self._to_aldrich(station=station, late=late).said, [])

    def test_the_flat_way_that_supercruise_assist_flew_stays_silent(self):
        """On the second approach of 2026-12-28 the assist came in at 1.3 to 1.0 degrees and arrived."""
        for station in (True, False):
            with self.subTest(station=station):
                self.assertEqual(self._to_aldrich(station=station, slant=1.15).said, [])

    def test_too_flat_a_way_to_a_station_in_a_ring_is_said(self):
        for station in (True, False):
            with self.subTest(station=station):
                self.assertIn('Otegine AB 2 A Ring is in the way, beacon guiding you around it', self._to_aldrich(station=station, slant=0.6).said)

    def test_a_planet_that_hides_a_station_with_a_known_place_is_led_around(self):
        rt, _calls = self._near_otegine(near='nothing')
        planet = rt.scanner.surroundings[1]
        for number, name in ((27, 'Aldrich Station'), (27, None), (3, 'Aldrich Station')):  # known by its number or by its name
            with self.subTest(number=number, name=name):
                rt, _calls = self._near_otegine(near='nothing')
                rt.scanner = replace(rt.scanner, surroundings=(replace(planet, stations=(
                    StationAround(number << 55 | 7, name, 239_900_000.0, (0.0, 0.0, 1.0)),)),))
                self._moments(rt, 8, [time.monotonic()])
                self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_around')
                self.assertEqual(rt.said, ['Aldrich Station is on the far side of the planet, beacon guiding you around'])

    def test_a_station_that_does_not_fit_the_display_or_the_compass_is_not_used(self):
        """It may have the same name in another system. The compass points ahead, through the planet."""
        for shown, distance, direction in (('900Ls', 150_000_000.0, (0.0, 0.0, 1.0)), ('0.80Ls', 239_900_000.0, _unit((0.5, 0.0, 1.0)))):
            with self.subTest(shown=shown):
                rt, _calls = self._near_otegine(near='nothing')
                planet = rt.scanner.surroundings[1]
                rt.scanner = replace(rt.scanner, surroundings=(replace(planet, stations=(
                    StationAround(27 << 55 | 7, 'Aldrich Station', distance, direction),)),))
                rt.hud.cruise_distance = shown
                self._moments(rt, 8, [time.monotonic()])
                self.assertEqual(rt._latest_enhanced_solution.detour_kind, 'planet_around')

    def test_planets_beside_the_way_do_not_turn_the_ship(self):
        rt, _calls = self._near_otegine()
        rt.scanner = replace(rt.scanner, surroundings=(rt.scanner.surroundings[0], replace(
            rt.scanner.surroundings[1], unit_ruf=_unit((0.35, 0.0, 1.0)))), spheres=(rt.scanner.spheres[0], _sphere(1.0, 0.0, 2.9, 1.4)))
        self._moments(rt, 8, [time.monotonic()])
        self.assertFalse(rt._latest_enhanced_solution.detour_active)
        self.assertEqual(rt.said, [])

    def test_a_body_whose_name_the_pilot_cannot_know_stays_unnamed(self):
        rt, _calls = self._near_otegine()
        rt.hud.cruise_distance = '633Ls'
        rt._name_is_known = lambda _name: False
        self._moments(rt, 8, [time.monotonic()])
        self.assertEqual(rt.said, ['The planet is in the way, beacon guiding you around it'])

    def test_a_planet_that_is_the_destination_is_not_in_the_way(self):
        rt, _calls = self._near_otegine(dest_body=19)
        rt.hud.cruise_name = 'Otegine AB 2'
        rt._recent_destination_name = lambda: 'Otegine AB 2'
        self._moments(rt, 8, [time.monotonic()])
        self.assertFalse(rt._latest_enhanced_solution.detour_active)
        self.assertEqual(rt.said, [])

    def test_a_missed_reading_of_the_bodies_does_not_hand_the_way_to_the_moon(self):
        rt, _calls = self._near_otegine()
        moon = self._planet(0.0, name='Otegine AB 2 b', distance_m=20_000_000.0, radius_m=1_480_001.0, direction=(1.0, 0.0, 0.0))
        rt._latest_ship_state_snapshot = lambda: SimpleNamespace(near_body=replace(moon, captured_mono=time.monotonic()))
        clock = [time.monotonic()]
        self._moments(rt, 8, clock)
        whole, way = rt.scanner, rt._latest_enhanced_solution.guided_vector
        for missed in (1, 3):
            rt.scanner = replace(whole, surroundings=())
            for _ in range(missed):
                self._moments(rt, 1, clock)
                for a, b in zip(rt._latest_enhanced_solution.guided_vector, way):
                    self.assertAlmostEqual(a, b, delta=0.02)
            rt.scanner = whole
            self._moments(rt, 4, clock)
        self.assertEqual(rt.said, ['Aldrich Station is on the far side of the planet, beacon guiding you around'])

    def test_a_planet_far_behind_a_star_does_not_switch_off_the_way_around_the_star(self):
        for jumped in (True, False):
            for behind in (True, False):
                with self.subTest(jumped=jumped, behind=behind):
                    rt, _calls = self._near_otegine(near='nothing')
                    rt.vals['position.altitude'] = None  # there is no height beside a star
                    rt.hud.cruise_distance = '900Ls'
                    clock = [time.monotonic()]
                    if jumped:
                        rt._last_fsd_jump_arrival_mono = clock[0]
                    else:
                        rt.vals['warning.overheating'], rt._fresh_heat_pct = True, lambda: 75.0
                        rt._star_is_ours = lambda _star, _scooping: False  # left to the older detour, as while scooping
                    objects = (SpaceObject(('body', 3 << 55 | 7), 'star', 437e6, (0.0, 0.0, 1.0), name='Otegine A', radius_m=198_771_888.0),)
                    if behind:
                        objects += (SpaceObject(('body', 19 << 55 | 7), 'planet', 2e11, _unit((0.03, 0.0, 1.0)), name='Otegine AB 2', radius_m=15_223_745.0),)
                    rt.scanner = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 2.4, 1.6),), surroundings=objects)
                    self._moments(rt, 10, clock)
                    self.assertTrue(rt._latest_enhanced_solution.detour_active)
                    self.assertGreater(rt._latest_enhanced_solution.guided_off_axis_deg, 10.0)
                    self.assertFalse(any('Path clear' in text for text in rt.said), rt.said)

    def test_an_unscanned_planet_keeps_its_name_to_itself_when_a_reading_is_missing(self):
        rt, _calls = self._near_otegine()
        rt.hud.cruise_distance = '633Ls'
        rt._name_is_known = lambda _name: False
        near = self._planet(0.0, name='Otegine AB 2', distance_m=200_000_000.0, radius_m=15_223_745.0, direction=_unit((0.05, 1.0, 0.0)))
        rt._latest_ship_state_snapshot = lambda: SimpleNamespace(near_body=replace(near, captured_mono=time.monotonic()))
        clock = [time.monotonic()]
        self._moments(rt, 6, clock)
        whole = rt.scanner
        rt.scanner = replace(whole, surroundings=())
        self._moments(rt, 3, clock)
        rt.scanner = whole
        self._moments(rt, 6, clock)
        self.assertEqual(rt.said, ['The planet is in the way, beacon guiding you around it'])

    def test_an_unexplored_planet_is_not_in_its_own_way(self):
        rt, _calls = self._near_otegine(dest_body=19, near='nothing')
        rt.hud.cruise_name, rt.hud.cruise_distance = 'Unexplored', '0.67Ls'
        rt._recent_destination_name = lambda: 'Unexplored'
        self._moments(rt, 8, [time.monotonic()])
        self.assertFalse(rt._latest_enhanced_solution.detour_active)
        self.assertEqual(rt.said, [])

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
        noted = []
        rt.record = lambda source, kind, payload, **_more: noted.append((kind, payload))
        self._moments(rt, 14, clock)  # the guide bridges the first seconds with its last reading, then the beacon is quiet
        self.assertTrue(rt._beacon_blind)
        self._moments(rt, 6, clock)
        self.assertEqual(rt.said, ['No scanner reading, beacon paused'])
        (kind, why), = noted  # the log says which reading was missing
        self.assertEqual((kind, why['planet_facts'], why['compass'], why['distance']), ('beacon_paused', False, 'compass', True))
        self.assertLess(why['picture_age_s'], 1.0)
        self.assertFalse(any('detour' in s or 'around' in s for s in rt.said), rt.said)
        self._moments(rt, 14, clock)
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
