"""Offline unit tests for 1 kHz combat crosshair, swappable sound bank, and CombatAudioEngine."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
from dataclasses import replace
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))

from elite_access.combat_audio import (
    CrosshairState,
    compute_lock_pan,
    CROSSHAIR_LOCK_GAIN,
    PURSUIT_ELEV_PULSE_HZ,
    SOUND_KEYS,
    CombatAudioEngine,
    CombatSoundBank,
    HostileEmitterSpec,
    compute_crosshair_pan,
    compute_crosshair_pitch_bend,
    compute_crosshair_pulse_hz,
    compute_crosshair_state,
    compute_pursuit_elevation_state,
    export_audition_wavs,
)
from elite_access.spatial_beacon import SpatialCompassBeacon


class _FakeCombatBackend:
    def __init__(self, *, wavs):
        self.wavs = dict(wavs)
        self.crosshair_calls: list[tuple[float, float, float]] = []
        self.pulse_calls: list[tuple[str, float, float, float]] = []
        self.tail_calls: list[tuple[float, float]] = []
        self.hostile_calls: list[list] = []
        self.oneshots: list[tuple[str, float]] = []
        self.closed = False

    def set_crosshair(self, *, pan: float, gain: float, pitch_bend: float) -> None:
        self.crosshair_calls.append((pan, gain, pitch_bend))

    def set_tail_note(self, *, pan: float, gain: float) -> None:
        self.tail_calls.append((pan, gain))

    def play_crosshair_pulse(self, key: str, *, pan: float, gain: float, pitch_bend: float = 1.0) -> None:
        self.pulse_calls.append((key, pan, gain, pitch_bend))

    def set_hostile_emitters(self, emitters) -> None:
        self.hostile_calls.append(list(emitters))

    def play_oneshot(self, key: str, *, gain: float = 0.5) -> None:
        self.oneshots.append((key, gain))

    def close(self) -> None:
        self.closed = True


class _FakeSpatialBackend:
    def __init__(self, *, solid_wav, chime_wav):
        self.solid_calls: list[tuple[tuple[float, float, float], float, float]] = []
        self.chimes = 0
        self.closed = False

    def set_solid(self, pos, gain, pitch):
        self.solid_calls.append((pos, gain, pitch))

    def play_lock_chime(self):
        self.chimes += 1

    def close(self):
        self.closed = True


class CombatAudioCrosshairTests(unittest.TestCase):
    def test_never_locks_out_of_range_or_behind(self):
        st_oor = compute_crosshair_state(
            azimuth_deg=0.0, elevation_deg=0.0, off_axis_deg=0.5,
            in_front=True, in_range=False, native_locked=True,
        )
        self.assertEqual(st_oor.phase, 'pursuit')
        self.assertFalse(st_oor.locked)
        self.assertEqual(st_oor.gain, 0.0)

        st_rear = compute_crosshair_state(
            azimuth_deg=175.0, elevation_deg=0.0, off_axis_deg=175.0,
            in_front=False, in_range=True,
        )
        self.assertEqual(st_rear.phase, 'pursuit')
        self.assertFalse(st_rear.locked)

    def test_out_of_range_pursuit_elevation_assist(self):
        # Front out-of-range with |el| > 6 deg emits gentle 1.8 Hz Candidate B up/down cue (never lock)
        st_up = compute_pursuit_elevation_state(azimuth_deg=-25.0, elevation_deg=18.0, in_front=True)
        self.assertEqual(st_up.phase, 'crosshair')
        self.assertFalse(st_up.locked)
        self.assertEqual(st_up.elevation_zone, 'up')
        self.assertEqual(st_up.pulse_hz, PURSUIT_ELEV_PULSE_HZ)
        self.assertLess(st_up.pan, -0.3)

        st_dn = compute_pursuit_elevation_state(azimuth_deg=20.0, elevation_deg=-15.0, in_front=True)
        self.assertEqual(st_dn.phase, 'crosshair')
        self.assertFalse(st_dn.locked)
        self.assertEqual(st_dn.elevation_zone, 'down')
        self.assertGreater(st_dn.pan, 0.2)

        # Level or behind stays silent pursuit (no crosshair pulse, never solid lock)
        st_lvl = compute_pursuit_elevation_state(azimuth_deg=0.0, elevation_deg=2.0, in_front=True)
        self.assertEqual(st_lvl.phase, 'pursuit')
        self.assertEqual(st_lvl.gain, 0.0)

        st_back = compute_pursuit_elevation_state(azimuth_deg=160.0, elevation_deg=35.0, in_front=False)
        self.assertEqual(st_back.phase, 'pursuit')
        self.assertEqual(st_back.gain, 0.0)

    def test_front_hemisphere_pan_pitch_and_pulse_speed(self):
        # Entire front hemisphere (up to 90 deg) uses 1 kHz crosshair
        st_wide = compute_crosshair_state(
            azimuth_deg=-75.0, elevation_deg=35.0, off_axis_deg=80.0,
            in_front=True, in_range=True,
        )
        st_near = compute_crosshair_state(
            azimuth_deg=12.0, elevation_deg=-25.0, off_axis_deg=14.0,
            in_front=True, in_range=True,
        )
        self.assertEqual(st_wide.phase, 'crosshair')
        self.assertEqual(st_near.phase, 'crosshair')
        self.assertLess(st_wide.pan, -0.8)
        self.assertGreater(st_near.pan, 0.2)
        self.assertGreater(st_wide.pitch_bend, 1.05)  # above -> brighter up-chirp
        self.assertLess(st_near.pitch_bend, 0.96)     # below -> deeper down-chirp
        self.assertEqual(st_wide.elevation_zone, 'up')
        self.assertEqual(st_near.elevation_zone, 'down')
        self.assertEqual(
            compute_crosshair_state(
                azimuth_deg=20.0, elevation_deg=2.0, off_axis_deg=20.1,
                in_front=True, in_range=True,
            ).elevation_zone,
            'level',
        )
        self.assertGreater(st_near.pulse_hz, st_wide.pulse_hz)
        # Level elevation stays exact 1.0 (1 kHz)
        self.assertEqual(compute_crosshair_pitch_bend(2.0), 1.0)
        self.assertEqual(compute_crosshair_pitch_bend(-5.5), 1.0)
        self.assertEqual(compute_crosshair_pan(0.2), 0.0)
        self.assertGreater(compute_crosshair_pulse_hz(12.0, 10.0), compute_crosshair_pulse_hz(70.0, 10.0))

    def test_continuous_1khz_lock_and_hysteresis(self):
        st_lock = compute_crosshair_state(
            azimuth_deg=3.0, elevation_deg=2.0, off_axis_deg=4.0,
            in_front=True, in_range=True, cone_enter_deg=6.0, cone_exit_deg=8.0,
        )
        self.assertEqual(st_lock.phase, 'lock')
        self.assertTrue(st_lock.locked)
        self.assertEqual(st_lock.pan, 0.0)
        self.assertEqual(st_lock.pitch_bend, 1.0)
        self.assertEqual(st_lock.pulse_hz, 0.0)
        self.assertEqual(st_lock.gain, CROSSHAIR_LOCK_GAIN)

        # Hysteresis holds inside 8.0 deg once locked
        st_hold = compute_crosshair_state(
            azimuth_deg=7.0, elevation_deg=0.0, off_axis_deg=7.2,
            in_front=True, in_range=True, cone_enter_deg=6.0, cone_exit_deg=8.0,
            was_locked=True,
        )
        self.assertEqual(st_hold.phase, 'lock')

        # Exits above 8.0 deg
        st_exit = compute_crosshair_state(
            azimuth_deg=9.0, elevation_deg=0.0, off_axis_deg=9.0,
            in_front=True, in_range=True, cone_enter_deg=6.0, cone_exit_deg=8.0,
            was_locked=True,
        )
        self.assertEqual(st_exit.phase, 'crosshair')

        # Fixed weapon cone (3.5 deg) does NOT lock at 4.5 deg
        st_fixed_miss = compute_crosshair_state(
            azimuth_deg=4.5, elevation_deg=0.0, off_axis_deg=4.5,
            in_front=True, in_range=True, cone_enter_deg=3.5, cone_exit_deg=5.0,
            was_locked=False,
        )
        self.assertEqual(st_fixed_miss.phase, 'crosshair')

        # Gimballed 10 deg firing cone locks cleanly at 7.5 deg and boosts gain inside 4 deg
        st_gimbal_outer = compute_crosshair_state(
            azimuth_deg=7.5, elevation_deg=0.0, off_axis_deg=7.5,
            in_front=True, in_range=True, cone_enter_deg=10.0, cone_exit_deg=13.0,
        )
        st_gimbal_center = compute_crosshair_state(
            azimuth_deg=1.5, elevation_deg=0.0, off_axis_deg=1.5,
            in_front=True, in_range=True, cone_enter_deg=10.0, cone_exit_deg=13.0,
        )
        self.assertEqual(st_gimbal_outer.phase, 'lock')
        self.assertEqual(st_gimbal_center.phase, 'lock')
        self.assertGreater(st_gimbal_center.gain, st_gimbal_outer.gain)

    def test_sound_bank_synthesis_override_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bank = CombatSoundBank(sound_dir=tmp_path)
            all_wavs = bank.all_wavs()
            self.assertEqual(set(all_wavs.keys()), set(SOUND_KEYS))
            for key, raw in all_wavs.items():
                self.assertTrue(raw.startswith(b'RIFF'), msg=f'{key} missing RIFF header')
                self.assertIn(b'WAVE', raw[:16])

            # Custom WAV drop-in seamlessly replaces synthesized asset
            custom_wav = b'RIFF\x24\x00\x00\x00WAVEcustom-override-data'
            (tmp_path / 'hit_confirm.wav').write_bytes(custom_wav)
            bank2 = CombatSoundBank(sound_dir=tmp_path)
            self.assertEqual(bank2.get_wav('hit_confirm'), custom_wav)

            exported = export_audition_wavs(tmp_path / 'audition', bank=CombatSoundBank())
            self.assertEqual(len(exported), len(SOUND_KEYS))
            for p in exported:
                self.assertTrue(p.is_file() and p.stat().st_size > 100)

    def test_combat_audio_engine_crosshair_hostiles_sfx_and_suppression(self):
        backends: list[_FakeCombatBackend] = []

        def _factory(*, wavs):
            b = _FakeCombatBackend(wavs=wavs)
            backends.append(b)
            return b

        eng = CombatAudioEngine(backend_factory=_factory, lazy_init=False)
        try:
            self.assertTrue(eng.set_enabled(True))
            self.assertEqual(len(backends), 1)
            bk = backends[0]

            # Outside the firing cone this layer is silent. The beacon's ticks guide there.
            up_st = compute_crosshair_state(
                azimuth_deg=-30.0, elevation_deg=25.0, off_axis_deg=39.0,
                in_front=True, in_range=True,
            )
            eng.update_crosshair(up_st)
            for _ in range(15):
                eng.step_once(dt_s=0.05)
            self.assertFalse(any(gain > 0.0 for _pan, gain, _pitch in bk.crosshair_calls))

            down_st = compute_crosshair_state(
                azimuth_deg=30.0, elevation_deg=-25.0, off_axis_deg=39.0,
                in_front=True, in_range=True,
            )
            eng.update_crosshair(down_st)
            for _ in range(15):
                eng.step_once(dt_s=0.05)
            self.assertFalse(any(gain > 0.0 for _pan, gain, _pitch in bk.crosshair_calls))
            self.assertEqual(bk.pulse_calls, [])

            lock_st = compute_crosshair_state(
                azimuth_deg=0.0, elevation_deg=0.0, off_axis_deg=1.0,
                in_front=True, in_range=True,
            )
            eng.update_crosshair(lock_st)
            eng.update_hostiles([HostileEmitterSpec(vector=(-1.0, 0.0, 0.0), gain=0.25, pitch_bend=1.05)])
            self.assertTrue(eng.play_sfx('hit_confirm'))
            eng.step_once(dt_s=0.016)

            self.assertGreater(bk.crosshair_calls[-1][1], 0.1)
            self.assertEqual(len(bk.hostile_calls[-1]), 1)
            self.assertEqual(bk.oneshots[-1][0], 'hit_confirm')

            # Suppress on dashboard open / docked -> silences immediately
            eng.update_context(dashboard_open=True)
            self.assertFalse(eng.play_sfx('lock_lost'))
            for _ in range(12):
                eng.step_once(dt_s=0.016)
            self.assertEqual(bk.crosshair_calls[-1][1], 0.0)
            self.assertEqual(bk.hostile_calls[-1], [])
        finally:
            eng.close()
        self.assertTrue(backends[0].closed)

    def test_lock_tone_moves_to_the_target_and_gains_a_note_on_its_tail(self):
        self.assertEqual([round(compute_lock_pan(a), 2) for a in (0.0, 8.0, -8.0, 22.0, -40.0)], [0.0, 0.49, -0.49, 1.0, -1.0])
        backends: list[_FakeCombatBackend] = []

        def _factory(*, wavs):
            backends.append(_FakeCombatBackend(wavs=wavs))
            return backends[-1]

        eng = CombatAudioEngine(backend_factory=_factory, lazy_init=False)
        try:
            eng.set_enabled(True)
            eng._stop.set()  # step by hand
            with eng._cond:
                eng._cond.notify_all()
            eng._thread.join(1.0)
            bk = backends[0]

            def play(state, steps=12):
                eng.update_crosshair(state)
                for _ in range(steps):
                    eng.step_once(dt_s=0.016)
                return bk.crosshair_calls[-1], bk.tail_calls[-1]

            head_on = CrosshairState(phase='lock', locked=True, pan=-0.8, gain=0.38)
            (pan, gain, _pitch), (_tp, tail) = play(head_on)
            self.assertAlmostEqual(pan, -0.8, places=2)
            self.assertAlmostEqual(gain, 0.38, places=2)
            self.assertEqual(tail, 0.0)
            (_pan, _gain, _pitch), (tail_pan, tail) = play(replace(head_on, pan=0.5, on_tail=True))
            self.assertAlmostEqual(tail_pan, 0.5, places=2)
            self.assertGreater(tail, 0.4)
            self.assertEqual(play(None)[1][1], 0.0)
        finally:
            eng.close()

    def test_spatial_beacon_combat_pursuit_and_crosshair_yield(self):
        backends: list[_FakeSpatialBackend] = []

        def _factory(*, solid_wav, chime_wav):
            b = _FakeSpatialBackend(solid_wav=solid_wav, chime_wav=chime_wav)
            backends.append(b)
            return b

        beacon = SpatialCompassBeacon(backend_factory=_factory, lazy_init=False)
        try:
            beacon.set_enabled(True)
            bk = backends[0]
            aligned_snap = SimpleNamespace(
                active=True, in_front=True, vector=(0.0, 1.0, 0.0),
                elevation_deg=0.0, off_axis_deg=2.0,
            )

            # Aiming in weapon range: stays audible even at 2 deg off-axis, zero nav chime!
            beacon.set_combat_state(pursuit=True, aim_cone_deg=3.5)
            beacon.update_compass(aligned_snap)
            for _ in range(5):
                beacon.step_once()
            self.assertGreater(bk.solid_calls[-1][1], 0.2)
            self.assertEqual(bk.chimes, 0)

            # In combat_crosshair: yields cleanly to 1 kHz crosshair!
            beacon.set_combat_state(pursuit=False, yield_to_crosshair=True)
            for _ in range(15):
                beacon.step_once()
            self.assertEqual(bk.solid_calls[-1][1], 0.0)
            self.assertEqual(bk.chimes, 0)

            # Back in navigation: normal align chime + silence-on-align intact!
            beacon.set_combat_state(pursuit=False, yield_to_crosshair=False)
            beacon.update_compass(aligned_snap)
            beacon.step_once()
            self.assertEqual(bk.chimes, 1)
        finally:
            beacon.close()


if __name__ == '__main__':
    unittest.main()
