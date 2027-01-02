"""The sounds of the beacon while driving an SRV or walking. They ask for left and right, and their note is the ground ahead.

- Behind, the buzz of the space beacon comes from the side of the shorter turn. It never changes its note.
- To a side, the hollow tick of the space beacon comes from there and gets faster towards the middle.
- In the middle a soft choir plays, more softly while the SRV stands. Its voices rise and fall one by one. The owner chose it by ear on
  27 December 2026, because a tone that stays on the same frequencies hurts their ears. Its recipe is ``choir1`` in the owner's sound page.
- On foot, the ticks for above and below of the space beacon come first while the player looks far up or down (the owner's idea, 28 December 2026).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from .._spatial_synth import SAMPLE_RATE, _encode_wav_mono
from ..beacon_ticks import BEHIND_PERIOD_S, SLOWEST_HZ, Tick, TickPlanner, tick_rate_hz

BEHIND_DEG, BEHIND_BACK_DEG = 92.0, 88.0
LOOK_OFF_DEG, LOOK_LEVEL_DEG = 20.0, 12.0  # agreed with the owner: roughly level is enough for walking. The second is our own choice
MIDDLE_DEG, MIDDLE_OUT_DEG = 10.0, 13.0  # the owner tried and approved 10 degrees
LEVEL_SLOPE_DEG = 3.0  # our own choice of what counts as level
FULL_SLOPE_DEG, FULL_SEMITONES = 30.0, 12.0  # approved by ear
MOST_SEMITONES = 1.4 * FULL_SEMITONES
CHOIR_HZ = 311.1
# Approved by ear on the sound page is half of this, with a soft hum under it. The game is louder than that hum. The first drives say nothing
# about it, because only the faintest voice came out then.
CHOIR_GAIN = 2 * 0.35 * 0.4
STANDING_SHARE = 0.4  # how loud the choir is while the SRV stands. Our own choice
CHOIR_RATIOS = (0.5, 1.0, 1.005, 0.995, 2.0, 2.009, 3.0)
_AMOUNTS = ((0.25, 4), (0.4, 0), (0.4, 1), (0.4, 2), (0.2, 3), (0.2, 5), (0.06, 6))  # how loud each voice gets, and which sway it follows
# Each voice is a loop of one second with whole waves, so that the end meets the start. The loops are 1.5 times too high, because the
# highest note is 2.6 times the level one and the output can only double a note.
_LOOPS_HZ, _WAV_PEAK = tuple(round(1.5 * CHOIR_HZ * ratio) for ratio in CHOIR_RATIOS), 0.9


@dataclass(frozen=True)
class DriveCue:
    """What the beacon has to tell the driver now."""

    azimuth_deg: float  # to the destination, right above 0
    slope_deg: float | None  # of the ground ahead, None while it is not known
    moving: bool
    side_only: bool = False  # only the side is known, not the angle
    above_deg: float = 0.0  # how far above the look of somebody on foot straight ahead is. An SRV has none


def semitones(slope_deg: float | None) -> float:
    """How far the note is from the level one: up for a climb and down for a descent."""
    if slope_deg is None or abs(slope_deg) < LEVEL_SLOPE_DEG:
        return 0.0
    note = (abs(slope_deg) - LEVEL_SLOPE_DEG) / (FULL_SLOPE_DEG - LEVEL_SLOPE_DEG) * FULL_SEMITONES
    return math.copysign(min(MOST_SEMITONES, note), slope_deg)


def loudness(semis: float) -> float:
    """Low notes play louder and high ones softer, so that they sound alike."""
    return 2.0 ** (-semis / 24.0)


class SteerPlanner(TickPlanner):
    """Decides which tick is due for a bearing. In the middle there is none, because the choir plays there."""

    def reset(self) -> None:
        super().reset()
        self.zone = 'ticks'

    def _find_zone(self, cue: DriveCue) -> str:
        if abs(cue.above_deg) > (LOOK_LEVEL_DEG if self.zone in ('above', 'below') else LOOK_OFF_DEG):
            return 'above' if cue.above_deg > 0.0 else 'below'
        off = abs(cue.azimuth_deg)
        if off > (BEHIND_BACK_DEG if self.zone == 'behind' else BEHIND_DEG):
            return 'behind'
        if not cue.side_only and off <= (MIDDLE_OUT_DEG if self.zone == 'tone' else MIDDLE_DEG):
            return 'tone'
        return 'ticks'

    def plan(self, now: float, cue: DriveCue) -> Tick | None:
        zone = self._find_zone(cue)
        if zone != self._mode:
            super().reset()
            self._mode = self.zone = zone
        if zone == 'tone':
            self.next_due = now + 0.02
            return None
        if zone in ('above', 'below'):
            gap = 1.0 / tick_rate_hz(cue.above_deg, LOOK_LEVEL_DEG)
            return Tick(zone, gap) if self._advance(now, gap) else None
        if zone == 'behind':
            return Tick('behind', BEHIND_PERIOD_S) if self._advance(now, BEHIND_PERIOD_S) else None
        gap = 1.0 / (SLOWEST_HZ if cue.side_only else tick_rate_hz(cue.azimuth_deg, MIDDLE_DEG))
        return Tick('level', gap) if self._advance(now, gap) else None


def _sway(t: float, k: int) -> float:
    """Between 0 and 1, never in the same rhythm twice."""
    return 0.5 + 0.5 * math.sin(t * (0.9 + k * 0.23) + k * 2.1) * math.sin(t * (0.37 + k * 0.11) + k * 4.7)


def choir_levels(now: float) -> tuple[float, ...]:
    """How loud each voice of the choir is, one for each of ``CHOIR_RATIOS``."""
    whole = 0.35 + 0.65 * _sway(now, 7)
    return tuple(amount * _sway(now, k) * whole for amount, k in _AMOUNTS)


class ChoirVoices:
    """The choir as one looping sine for each voice. Nothing is made before it sounds.

    Each voice has a 3D source of its own, because Synthizer plays only the last of several sounds on one source."""

    def __init__(self, sy: Any, ctx: Any) -> None:
        self._sy, self._ctx = sy, ctx
        self._voices: list[tuple[Any, Any, Any]] = []  # source, generator and buffer
        self._silent = True

    def _make(self) -> None:
        for hz in _LOOPS_HZ:
            wave = [math.sin(2.0 * math.pi * hz * i / SAMPLE_RATE) for i in range(SAMPLE_RATE)]
            source = self._sy.Source3D(self._ctx, self._sy.PannerStrategy.HRTF)
            voice = self._sy.BufferGenerator(self._ctx)
            buffer = self._sy.Buffer.from_encoded_data(_encode_wav_mono(wave, peak_target=_WAV_PEAK))
            self._voices.append((source, voice, buffer))
            voice.gain.value = 0.0
            voice.buffer.value = buffer
            voice.looping.value = True
            source.add_generator(voice)

    def update(self, position: tuple[float, float, float], levels: tuple[float, ...], pitch: float, gain: float) -> None:
        if gain <= 0.0 and self._silent:
            return
        if not self._voices:
            self._make()
        self._silent = gain <= 0.0
        for (source, voice, _buffer), ratio, hz, level in zip(self._voices, CHOIR_RATIOS, _LOOPS_HZ, levels):
            source.position.value = position
            voice.pitch_bend.value = ratio * pitch * CHOIR_HZ / hz
            voice.gain.value = level * max(0.0, gain) / _WAV_PEAK

    def close(self) -> None:
        for source, voice, buffer in self._voices:
            try:
                source.remove_generator(voice)
            except Exception:
                pass
            for thing in (voice, buffer, source):
                try:
                    thing.dec_ref()
                except Exception:
                    pass
        self._voices, self._silent = [], True
