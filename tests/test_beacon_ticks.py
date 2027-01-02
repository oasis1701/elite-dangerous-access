"""Unit tests for the compass beacon's tick guidance."""
from __future__ import annotations

from dataclasses import replace
import io
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from native.scaleform.models import CompassSnapshot
from elite_access import beacon_ticks
from elite_access.beacon_ticks import FADE_GAPS_S, TICK_NAMES, Tick, TickPlanner, synth_tick_wavs, tick_rate_hz
from elite_access.spatial_beacon import SpatialCompassBeacon


def _run(planner: TickPlanner, seconds: float, *, start: float = 100.0, **target) -> list[tuple[float, str]]:
    """Step the planner every 2 ms and return (time since start, tick name) for each tick."""
    played = []
    for step in range(int(seconds * 500)):
        tick = planner.plan(start + step / 500, **target)
        if tick is not None:
            played.append((round(step / 500, 3), tick.name))
    return played


def _snap(elevation: float, off_axis: float, *, in_front: bool = True) -> CompassSnapshot:
    return CompassSnapshot(
        active=True, in_front=in_front, prev_dir=1 if in_front else 3,
        vector=(0.6, 0.8 if in_front else -0.8, 0.0), azimuth_deg=36.9, elevation_deg=elevation,
        off_axis_deg=off_axis, aligned=False, validated=True,
    )


class _TickBackend:
    def __init__(self, *, solid_wav: bytes, chime_wav: bytes) -> None:
        self.ticks: list[tuple[str, float]] = []
        self.solid_gain = 0.0
        self.chimes = 0
        self.wavs = None

    def load_ticks(self, wavs) -> None:
        self.wavs = wavs

    def set_solid(self, position, gain, pitch_bend) -> None:
        self.solid_gain = gain

    def play_tick(self, tick: Tick, duck_scale: float = 1.0) -> None:
        self.ticks.append((tick.name, duck_scale))

    def play_lock_chime(self) -> None:
        self.chimes += 1

    def close(self) -> None:
        pass


class TickPlannerTests(unittest.TestCase):
    def test_rate_climbs_steeply_from_slow_to_fast(self):
        rates = [tick_rate_hz(angle) for angle in (90, 60, 40, 20, 10, 5)]
        self.assertEqual(rates, sorted(rates))
        self.assertAlmostEqual(rates[0], beacon_ticks.SLOWEST_HZ)
        self.assertAlmostEqual(rates[1], beacon_ticks.SLOWEST_HZ)
        self.assertAlmostEqual(rates[-1], beacon_ticks.FASTEST_HZ)
        self.assertGreater(rates[4] - rates[3], rates[3] - rates[2])
        self.assertEqual(tick_rate_hz(-20), tick_rate_hz(20))

    def test_height_picks_the_tick(self):
        for elevation, name in ((25.0, 'above'), (-25.0, 'below'), (4.0, 'level'), (-4.0, 'level')):
            with self.subTest(elevation=elevation):
                played = _run(TickPlanner(), 1.0, elevation_deg=elevation, in_front=True)
                self.assertEqual({tick for _at, tick in played}, {name})

    def test_level_is_a_fixed_double_beep(self):
        played = _run(TickPlanner(), 1.7, elevation_deg=0.0, in_front=True)
        self.assertEqual({tick for _at, tick in played}, {'level'})
        gaps = [b[0] - a[0] for a, b in zip(played, played[1:])]
        pair = beacon_ticks.LEVEL_PAIR_DELAY_S
        pause = beacon_ticks.LEVEL_PERIOD_S - pair
        self.assertEqual(len(gaps), 4)
        for gap, expected in zip(gaps, (pair, pause, pair, pause)):
            self.assertAlmostEqual(gap, expected, delta=0.005)

    def test_level_zone_does_not_flicker_at_its_edge(self):
        planner = TickPlanner()
        zones = [planner._update_zone(el) for el in (6.0, 4.5, 3.6, 3.4, 4.5, 5.0, 5.1)]
        self.assertEqual(zones, ['above', 'above', 'above', 'level', 'level', 'level', 'above'])

    def test_fast_ticks_are_evenly_spaced(self):
        played = _run(TickPlanner(), 1.0, elevation_deg=5.01, in_front=True)
        gaps = [b[0] - a[0] for a, b in zip(played, played[1:])]
        self.assertGreaterEqual(len(played), 19)
        self.assertLess(max(gaps) - min(gaps), 0.005)

    def test_moving_closer_does_not_wait_for_an_old_slow_gap(self):
        planner = TickPlanner()
        self.assertIsNotNone(planner.plan(10.0, elevation_deg=60.0, in_front=True))
        self.assertIsNone(planner.plan(10.1, elevation_deg=60.0, in_front=True))
        self.assertIsNotNone(planner.plan(10.12, elevation_deg=8.0, in_front=True))

    def test_behind_plays_its_own_sound_then_the_height_tick(self):
        for elevation, name in ((35.0, 'above'), (-35.0, 'below')):
            with self.subTest(elevation=elevation):
                played = _run(TickPlanner(), 1.3, elevation_deg=elevation, in_front=False)
                self.assertEqual([tick for _at, tick in played], ['behind', name, 'behind', name])
                self.assertAlmostEqual(played[1][0], beacon_ticks.BEHIND_TICK_DELAY_S, delta=0.004)
                self.assertAlmostEqual(played[2][0], beacon_ticks.BEHIND_PERIOD_S, delta=0.004)
        level = _run(TickPlanner(), 1.2, elevation_deg=0.0, in_front=False)
        self.assertEqual([tick for _at, tick in level], ['behind', 'behind'])

    def test_coming_round_to_the_front_drops_the_waiting_tick(self):
        planner = TickPlanner()
        planner.plan(10.0, elevation_deg=35.0, in_front=False)
        self.assertEqual(planner.plan(10.05, elevation_deg=-35.0, in_front=True).name, 'below')
        self.assertIsNone(planner.plan(10.2, elevation_deg=-35.0, in_front=True))


class TickSoundTests(unittest.TestCase):
    def test_every_tick_has_a_full_copy_and_shorter_ones(self):
        bank = synth_tick_wavs()
        self.assertEqual(set(bank), {*TICK_NAMES, 'level_high'})
        for name, copies in bank.items():
            self.assertEqual(len(copies), len(FADE_GAPS_S) + 1)
            lengths = []
            for data in copies:
                with wave.open(io.BytesIO(data), 'rb') as wf:
                    rate = 88200 if name == 'level_high' else 44100
                    self.assertEqual((wf.getnchannels(), wf.getsampwidth(), wf.getframerate()), (1, 2, rate))
                    lengths.append(wf.getnframes())
                    raw = wf.readframes(wf.getnframes())
                first, last = (int.from_bytes(raw[i:i + 2], 'little', signed=True) for i in (0, len(raw) - 2))
                self.assertLess(abs(first), 400, name)
                self.assertLess(abs(last), 400, name)
            self.assertEqual(lengths, sorted(lengths))

    def test_fast_ticks_use_a_short_copy_and_play_softer(self):
        fast, slow = Tick('above', 0.05), Tick('above', 0.8)
        self.assertEqual(fast.fade_index, 0)
        self.assertEqual(slow.fade_index, len(FADE_GAPS_S))
        self.assertLess(fast.gain, slow.gain)
        for name in TICK_NAMES:
            self.assertLess(Tick(name, 1.0).gain, 1.2)


class TickBeaconTests(unittest.TestCase):
    def setUp(self):
        self.backend = None

        def factory(**wavs):
            self.backend = _TickBackend(**wavs)
            return self.backend

        self.beacon = SpatialCompassBeacon(backend_factory=factory)
        self.addCleanup(self.beacon.close)
        self.beacon.set_enabled(True)
        # Stop the audio thread so each test controls every step.
        self.beacon._stop.set()
        with self.beacon._cond:
            self.beacon._cond.notify_all()
        self.beacon._thread.join(1.0)
        self.backend.ticks.clear()

    def _steps(self, seconds: float = 0.4) -> set[str]:
        self.backend.ticks.clear()
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            self.beacon.step_once()
            time.sleep(0.002)
        return {name for name, _duck in self.backend.ticks}

    def test_ticks_replace_the_tone_and_follow_the_target(self):
        self.assertEqual(set(self.backend.wavs), {*TICK_NAMES, 'level_high'})
        for snap, expected in (
            (_snap(25.0, 40.0), {'above'}),
            (_snap(-25.0, 40.0), {'below'}),
            (_snap(0.0, 40.0), {'level'}),
            (_snap(30.0, 150.0, in_front=False), {'behind', 'above'}),
        ):
            with self.subTest(expected=expected):
                self.beacon.update_compass(snap)
                self.assertEqual(self._steps(), expected)
                self.assertEqual(self.backend.solid_gain, 0.0)

    def test_lined_up_is_one_chime_then_silence(self):
        self.beacon.update_compass(_snap(1.0, 3.0))
        self.assertEqual(self._steps(), set())
        self.assertEqual(self.backend.chimes, 1)

    def test_supercruise_wants_a_closer_aim_and_the_ticks_follow(self):
        # Reported 2026-12-25: the chime came at 5.4 degrees while Supercruise Assist still waited.
        self.beacon.set_precise(True)
        self.beacon.update_compass(_snap(1.6, 5.4))
        self.assertEqual(self._steps(), {'level'})
        self.assertEqual(self.backend.chimes, 0)
        # 4 degrees up is level with the wide limits, but here it still has to tick for height.
        self.beacon.update_compass(_snap(4.0, 4.6))
        self.assertEqual(self._steps(0.2), {'above'})
        self.beacon.update_compass(_snap(1.0, 3.9))
        self.assertEqual(self._steps(0.2), set())
        self.assertEqual(self.backend.chimes, 1)
        self.beacon.update_compass(_snap(1.0, 4.9))
        self.assertEqual(self._steps(0.2), set())
        self.beacon.update_compass(_snap(1.0, 5.1))
        self.assertEqual(self._steps(0.2), {'level'})
        self.beacon.set_precise(False)
        self.beacon.update_compass(_snap(1.0, 6.4))
        self.assertEqual(self._steps(0.2), set())

    def test_obstacle_detour_on_course_beeps_without_a_chime(self):
        # 6 degrees up is outside the level zone, but on course it must not tick for height.
        self.beacon.update_compass(_snap(6.0, 6.2), suppress_lock_chime=True)
        self.assertEqual(self._steps(0.5), {'level'})
        self.assertEqual(len(self.backend.ticks), 2)
        self.assertEqual(self.backend.chimes, 0)

    def test_a_chase_sounds_like_navigation(self):
        for snap, expected in (
            (_snap(25.0, 40.0), {'above'}),
            (_snap(-30.0, 150.0, in_front=False), {'behind', 'below'}),
        ):
            with self.subTest(expected=expected):
                self.beacon.set_combat_state(pursuit=True)
                self.beacon.update_compass(snap)
                self.assertEqual(self._steps(), expected)
                self.assertEqual(self.backend.solid_gain, 0.0)
        # The runtime repeats the combat state with every radar sample. That must not repeat the chime.
        for _ in range(5):
            self.beacon.set_combat_state(pursuit=True)
            self.beacon.update_compass(_snap(1.0, 3.0))
            self.beacon.step_once()
        self.assertEqual(self._steps(0.2), set())
        self.assertEqual(self.backend.chimes, 1)

    def test_in_weapon_range_ticks_run_until_the_lock_tone(self):
        # 4.5 degrees up is outside a fixed weapon's 3.5 degree cone: still "above", never silent.
        self.beacon.set_combat_state(pursuit=True, aim_cone_deg=3.5)
        self.beacon.update_compass(_snap(4.5, 4.5))
        self.assertEqual(self._steps(0.2), {'above'})
        self.beacon.set_combat_state(pursuit=True, aim_cone_deg=10.0)
        self.beacon.update_compass(_snap(3.0, 12.0))
        self.assertEqual(self._steps(0.2), {'level'})
        self.beacon.set_combat_state(yield_to_crosshair=True)
        self.beacon.update_compass(_snap(1.0, 2.0))
        self.assertEqual(self._steps(0.2), set())
        # The lock tone gives the side. Only the height still ticks under it, softly.
        self.beacon.update_compass(_snap(0.0, 25.0))
        self.assertEqual(self._steps(0.9), set())
        self.beacon.update_compass(_snap(12.0, 20.0))
        self.assertEqual(self._steps(0.3), {'above'})
        self.assertAlmostEqual(self.backend.ticks[-1][1], 0.5, delta=0.01)
        self.beacon.update_compass(_snap(-12.0, 20.0))
        self.assertEqual(self._steps(0.3), {'below'})
        self.assertEqual(self.backend.chimes, 0)

    def test_silent_when_docked_in_a_panel_or_without_a_target(self):
        self.beacon.update_compass(_snap(25.0, 40.0))
        self.beacon.update_context(gui_focus=2)
        self.assertEqual(self._steps(), set())
        self.beacon.update_context(gui_focus=0, docked=True)
        self.assertEqual(self._steps(), set())
        self.beacon.update_context(gui_focus=0, docked=False)
        self.assertEqual(self._steps(), {'above'})
        self.beacon.update_compass(None)
        self.assertEqual(self._steps(), set())

    def test_ducking_reaches_the_ticks(self):
        self.beacon.update_compass(_snap(6.0, 40.0))
        self.beacon.set_duck_scale(0.5)
        self._steps(0.6)
        self.assertAlmostEqual(self.backend.ticks[-1][1], 0.5, delta=0.05)


class PreciseLimitsTests(unittest.TestCase):
    def test_only_supercruise_without_a_fight_or_an_interdiction_is_precise(self):
        from elite_access.runtime.radar_compass import RadarCompassMixin

        precise = []
        runtime = RadarCompassMixin()
        runtime.spatial_beacon = SimpleNamespace(set_precise=precise.append, update_compass=lambda _snap: None)
        runtime.compass_align = runtime.combat_audio = runtime._latest_radar_snap = None
        for flags, expected in (
            ({'supercruise': True}, True), ({}, False), ({'supercruise': True, 'interdicted': True}, False),
        ):
            with self.subTest(flags=flags):
                runtime._cached_flight_flags = flags
                runtime._push_effective_compass_to_assists(_snap(1.0, 20.0))
                self.assertIs(precise[-1], expected)

    def test_the_spoken_direction_agrees_with_the_beacon(self):
        from elite_access.enhanced_beacon.speech import format_turn_directive

        for az, el, off, wide, narrow in (
            (1.6, 5.2, 5.4, True, 'Pitch up 5 degrees'), (3.0, 3.0, 4.2, True, 'Turn right 3 degrees, up 3 degrees'),
            (1.0, 3.0, 3.2, True, 'Aligned ahead'),
        ):
            snap = replace(_snap(el, off), azimuth_deg=az, aligned=wide)
            with self.subTest(off=off), patch.dict('os.environ', {'ELITE_ACCESS_LANG': 'en'}):
                self.assertEqual(format_turn_directive(snap), 'Aligned ahead')
                self.assertEqual(format_turn_directive(snap, precise=True), narrow)


class CombatHandoverTests(unittest.TestCase):
    """In weapon range the ticks guide until the firing cone, then the lock tone takes over."""

    def test_ticks_hand_over_to_the_lock_tone_and_back(self):
        from elite_access.runtime.radar_compass import RadarCompassMixin

        states, tones = [], []

        class Runtime(RadarCompassMixin):
            def __init__(self):
                self.spatial_beacon = SimpleNamespace(
                    set_combat_state=lambda **kw: states.append(kw), update_compass=lambda _snap: None)
                self.combat_audio = SimpleNamespace(
                    enabled=True, update_crosshair=tones.append, update_hostiles=lambda _h: None)
                self.compass_align = None
                self._cached_flight_flags = {
                    'hardpoints': True, 'combat_in_range': True,
                    'firing_cone_enter_deg': 10.0, 'firing_cone_exit_deg': 13.0,
                }
                blip = SimpleNamespace(targeted=True, affiliation='neutral_orange', hardpoints=False,
                                       x=0.1, y=0.0, z=0.9, distance_norm=0.2)
                self._latest_radar_snap = SimpleNamespace(visible=True, blips=(blip,))
                self._latest_radar_snap_mono = 1e12

        runtime = Runtime()

        def look(off_deg, in_front=True):
            runtime._push_effective_compass_to_assists(SimpleNamespace(
                active=True, source='radar_target', in_front=in_front,
                azimuth_deg=off_deg, elevation_deg=0.0, off_axis_deg=off_deg))
            return states[-1], tones[-1]

        ticking = {'pursuit': True, 'yield_to_crosshair': False, 'aim_cone_deg': 10.0}
        state, tone = look(25.0)
        self.assertEqual((state, tone), (ticking, None))
        state, tone = look(8.0)
        self.assertEqual(state, {'pursuit': False, 'yield_to_crosshair': True, 'aim_cone_deg': None})
        self.assertTrue(tone.locked)
        self.assertTrue(look(12.0)[1].locked)  # hysteresis: leaves at 13 degrees
        self.assertEqual(look(14.0), (ticking, None))
        self.assertEqual(look(150.0, in_front=False), ({**ticking, 'aim_cone_deg': None}, None))
        # The game says where a gimballed gun really points, which beats the angle both ways.
        gun = runtime._latest_radar_snap
        gun.gimbal_seen, gun.gimbal_tracking = True, True
        self.assertTrue(look(25.0)[1].locked)
        runtime._cached_flight_flags['combat_in_range'] = False
        self.assertIsNone(look(1.0)[1])  # a resting gun that happens to point at a distant ship
        gun.gimbal_locked = True
        self.assertTrue(look(25.0)[1].locked)  # the game locked on at 2.9 km, so the tone says so
        runtime._cached_flight_flags['weapons_out_of_range'] = True
        self.assertIsNone(look(1.0)[1])  # heard on 2026-12-25 at 5.6 km, while the display said "Out of Range"
        runtime._cached_flight_flags['weapons_out_of_range'] = False
        # The guns' own numbers beat both. The tone is as loud as the hits are strong.
        full = look(1.0)[1].gain
        gun.gun_ranges = ((3000.0, 500.0),)
        for metres, share in ((5600.0, None), (3000.0, None), (2999.0, 0.03), (1750.0, 0.173), (500.0, 1.0), (90.0, 1.0)):
            gun.targeted_distance_m = metres
            state, tone = look(1.0)
            self.assertEqual(state['yield_to_crosshair'], share is not None, metres)
            if share is None:
                self.assertIsNone(tone, metres)
            else:
                self.assertAlmostEqual(tone.gain, full * share, places=3, msg=metres)
        gun.gun_ranges = ((3000.0, 500.0), (4000.0, 2000.0))  # a laser and a multi-cannon: the better one counts
        gun.targeted_distance_m = 1900.0
        self.assertAlmostEqual(look(1.0)[1].gain, full)
        # In range by the numbers, but nobody knows where the gun points. The angle alone is no lock that far out.
        gun.gimbal_seen = gun.gimbal_tracking = gun.gimbal_locked = False
        self.assertIsNone(look(1.0)[1])
        gun.gimbal_seen = gun.gimbal_tracking = True
        # The game's own lock of each gun beats the marks on the display, which turrets have too.
        gun.guns_locked = False
        self.assertIsNone(look(25.0)[1])
        self.assertIsNone(look(1.0)[1])
        gun.gun_ranges = ()  # only turrets in the fire group
        self.assertIsNone(look(1.0)[1])
        gun.guns_locked, gun.gimbal_seen, gun.gun_ranges = True, False, ((4000.0, 2000.0),)
        self.assertTrue(look(25.0)[1].locked)
        gun.guns_locked, gun.gimbal_seen = None, True
        gun.gun_ranges = None
        runtime._cached_flight_flags['combat_in_range'] = True
        self.assertAlmostEqual(look(25.0)[1].pan, 1.0)  # 25 degrees to the right
        for aspect, on_tail in ((150.0, False), (30.0, True), (55.0, True), (70.0, False), (55.0, False), (None, False)):
            gun.targeted_aspect_deg = aspect
            self.assertEqual(look(5.0)[1].on_tail, on_tail, aspect)
        gun.gimbal_tracking = False
        self.assertEqual(look(5.0), (ticking, None))
        gun.gimbal_seen = False
        # Out of weapon range there is never a lock tone, however well lined up.
        runtime._cached_flight_flags['combat_in_range'] = False
        self.assertEqual(look(1.0), ({**ticking, 'aim_cone_deg': None}, None))


if __name__ == '__main__':
    unittest.main()
