"""Swappable provisional procedural WAV sound bank for Phase 2A combat audio.

Clean-room original synthesis for every combat audio slot:
- ``crosshair_sine_1khz``: exact-period 1 kHz sine loop for continuous firing-cone lock
- ``lock_tail_note``: lower note that joins the lock tone while the player is on the target's tail
- ``hostile_radar_loop``: low-register ~240 Hz pulse loop for Layer 3 3D hostiles
- ``lock_acquired`` / ``lock_lost``: target lock state transitions
- ``hit_confirm``: short 38 ms hit-marker tick
- ``target_shield_down``: 220 ms descending shield-collapse sweep
- ``target_destroyed``: crisp triad confirmation chime

Any sound can be swapped at runtime without code edits by placing ``<key>.wav``
into a directory pointed to by ``sound_dir`` or ``ELITE_ACCESS_COMBAT_SFX_DIR``.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Callable, Mapping

from .spatial_beacon import SAMPLE_RATE, _encode_wav_mono


CROSSHAIR_BASE_HZ = 1000
LOCK_TAIL_HZ = 667

SOUND_KEYS: tuple[str, ...] = (
    'crosshair_sine_1khz',
    'lock_tail_note',
    'hostile_radar_loop',
    'lock_acquired',
    'lock_lost',
    'hit_confirm',
    'target_shield_down',
    'target_destroyed',
)


def synth_crosshair_sine_1khz(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a seamless 1.0s exact-period 1 kHz pure sine wave (zero loop seam)."""
    n = sample_rate  # 1000 exact cycles in 1.0s
    two_pi_f = 2.0 * math.pi * CROSSHAIR_BASE_HZ / sample_rate
    samples = [math.sin(two_pi_f * i) for i in range(n)]
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.68)


def synth_lock_tail_note(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a seamless 1.0s sine at 667 Hz, a fifth below the lock tone."""
    step = 2.0 * math.pi * LOCK_TAIL_HZ / sample_rate  # a whole number of cycles, so the loop has no seam
    return _encode_wav_mono([math.sin(step * i) for i in range(sample_rate)], sample_rate=sample_rate, peak_target=0.68)


def synth_hostile_radar_loop(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a 0.60s low-register radar pulse loop (~240 Hz) for non-targeted hostiles."""
    dur = 0.60
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    pulse_starts = (0.0, 0.30)
    pulse_dur = 0.085
    for start_t in pulse_starts:
        s0 = int(start_t * sample_rate)
        sn = int(pulse_dur * sample_rate)
        att = max(1, int(0.010 * sample_rate))
        rel = max(1, int(0.032 * sample_rate))
        for j in range(sn):
            idx = s0 + j
            if idx >= n:
                break
            t = j / sample_rate
            env = 1.0
            if j < att:
                env = 0.5 * (1.0 - math.cos(math.pi * j / att))
            elif j > sn - rel:
                env = 0.5 * (1.0 - math.cos(math.pi * (sn - j) / rel))
            v = (
                0.76 * math.sin(two_pi * 240.0 * t)
                + 0.20 * math.sin(two_pi * 480.0 * t)
                + 0.06 * math.sin(two_pi * 720.0 * t)
            )
            samples[idx] += v * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.62)


def synth_lock_acquired(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a crisp 110 ms rising two-tone lock acquired chirp."""
    dur = 0.11
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    notes = ((0.0, 740.0, 0.048), (0.045, 1110.0, 0.062))
    for start_t, freq, ndur in notes:
        s0 = int(start_t * sample_rate)
        sn = int(ndur * sample_rate)
        att = max(1, int(0.005 * sample_rate))
        rel = max(1, int(0.020 * sample_rate))
        for j in range(sn):
            idx = s0 + j
            if idx >= n:
                break
            t = j / sample_rate
            env = 1.0
            if j < att:
                env = j / att
            elif j > sn - rel:
                env = (sn - j) / rel
            samples[idx] += (0.85 * math.sin(two_pi * freq * t) + 0.15 * math.sin(two_pi * freq * 2.0 * t)) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.64)


def synth_lock_lost(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a distinct 150 ms descending two-tone lock lost drop."""
    dur = 0.15
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    notes = ((0.0, 820.0, 0.062), (0.058, 430.0, 0.088))
    for start_t, freq, ndur in notes:
        s0 = int(start_t * sample_rate)
        sn = int(ndur * sample_rate)
        att = max(1, int(0.006 * sample_rate))
        rel = max(1, int(0.028 * sample_rate))
        for j in range(sn):
            idx = s0 + j
            if idx >= n:
                break
            t = j / sample_rate
            env = 1.0
            if j < att:
                env = j / att
            elif j > sn - rel:
                env = (sn - j) / rel
            samples[idx] += (0.82 * math.sin(two_pi * freq * t) + 0.18 * math.sin(two_pi * freq * 1.5 * t)) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.64)


def synth_hit_confirm(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a crisp, short 38 ms hit-confirmation tick."""
    dur = 0.038
    n = int(sample_rate * dur)
    two_pi = 2.0 * math.pi
    att = max(1, int(0.002 * sample_rate))
    samples = [0.0] * n
    for i in range(n):
        t = i / sample_rate
        env = math.exp(-75.0 * t)
        if i < att:
            env *= i / att
        samples[i] = (
            0.70 * math.sin(two_pi * 2250.0 * t)
            + 0.30 * math.sin(two_pi * 3375.0 * t)
        ) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.60)


def synth_target_shield_down(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a 220 ms descending sweep signaling target shield collapse."""
    dur = 0.22
    n = int(sample_rate * dur)
    samples = [0.0] * n
    phase = 0.0
    phase2 = 0.0
    two_pi = 2.0 * math.pi
    att = max(1, int(0.008 * sample_rate))
    rel = max(1, int(0.055 * sample_rate))
    for i in range(n):
        frac = i / max(1, n - 1)
        freq = 1420.0 * ((320.0 / 1420.0) ** frac)
        phase += two_pi * freq / sample_rate
        phase2 += two_pi * (freq * 1.5) / sample_rate
        env = 1.0
        if i < att:
            env = i / att
        elif i > n - rel:
            env = (n - i) / rel
        samples[i] = (0.78 * math.sin(phase) + 0.22 * math.sin(phase2)) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.64)


def synth_target_destroyed(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a 340 ms crisp triad confirmation chime for target destruction."""
    dur = 0.34
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    notes = ((0.0, 523.25, 0.11), (0.075, 659.25, 0.12), (0.150, 1046.50, 0.18))
    for start_t, freq, ndur in notes:
        s0 = int(start_t * sample_rate)
        sn = int(ndur * sample_rate)
        att = max(1, int(0.008 * sample_rate))
        rel = max(1, int(0.045 * sample_rate))
        for j in range(sn):
            idx = s0 + j
            if idx >= n:
                break
            t = j / sample_rate
            env = math.exp(-5.0 * t)
            if j < att:
                env *= j / att
            elif j > sn - rel:
                env *= (sn - j) / rel
            samples[idx] += (0.86 * math.sin(two_pi * freq * t) + 0.14 * math.sin(two_pi * freq * 2.0 * t)) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.64)


SYNTH_TABLE: Mapping[str, Callable[..., bytes]] = {
    'crosshair_sine_1khz': synth_crosshair_sine_1khz,
    'lock_tail_note': synth_lock_tail_note,
    'hostile_radar_loop': synth_hostile_radar_loop,
    'lock_acquired': synth_lock_acquired,
    'lock_lost': synth_lock_lost,
    'hit_confirm': synth_hit_confirm,
    'target_shield_down': synth_target_shield_down,
    'target_destroyed': synth_target_destroyed,
}


class CombatSoundBank:
    """Swappable WAV sound bank: prefers optional ``<dir>/<key>.wav``, falls back to synth."""

    def __init__(self, sound_dir: Path | str | None = None) -> None:
        env_dir = os.environ.get('ELITE_ACCESS_COMBAT_SFX_DIR', '').strip()
        resolved = sound_dir if sound_dir is not None else (Path(env_dir) if env_dir else None)
        self.sound_dir: Path | None = Path(resolved) if resolved is not None else None
        self._cache: dict[str, bytes] = {}

    def get_wav(self, key: str) -> bytes:
        if key in self._cache:
            return self._cache[key]
        if key not in SYNTH_TABLE:
            raise KeyError(f'Unknown combat sound key: {key}')
        data: bytes | None = None
        if self.sound_dir is not None:
            candidate = self.sound_dir / f'{key}.wav'
            if candidate.is_file():
                raw = candidate.read_bytes()
                if raw.startswith(b'RIFF') and b'WAVE' in raw[:16]:
                    data = raw
        if data is None:
            data = SYNTH_TABLE[key]()
        self._cache[key] = data
        return data

    def all_wavs(self) -> dict[str, bytes]:
        return {k: self.get_wav(k) for k in SOUND_KEYS}
