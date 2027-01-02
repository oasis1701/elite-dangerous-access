"""Tick guidance for the 3D compass beacon: which tick plays, when, and how it sounds.

A target in front plays one tick for its height against the nose:
- 'above' (two quick rising notes) or 'below' (a full, lower ping), from about one a
  second when far off to ``FASTEST_HZ`` just before level;
- 'level' (a hollow console beep) once the height is right, in a fixed "beep beep" rhythm.
  It never speeds up, so faster ticking only ever means height. The side it comes from
  says which way to turn.
A target behind plays 'behind' (a short, rough buzz) at a fixed pace, followed by the 'above' or
'below' tick unless it is level. High always means the target is above the nose.

``spatial_beacon`` decides whether the beacon may sound at all, and supplies the direction.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any

from ._spatial_synth import SAMPLE_RATE, _encode_wav_mono


LEVEL_DEG = 5.0            # height that counts as level
LEVEL_HYSTERESIS_DEG = 1.5
FAR_DEG = 60.0             # slowest ticking from here outwards
SLOWEST_HZ = 1.2
FASTEST_HZ = 20.0
BEHIND_PERIOD_S = 0.9
BEHIND_TICK_DELAY_S = 0.3
LEVEL_PERIOD_S = 0.8       # one "beep beep" and its pause
LEVEL_PAIR_DELAY_S = 0.14

_TICK_SECONDS = 0.36
_MASTER_GAIN = 0.8
_FULL_TICK_GAP_S = 0.3     # from this gap upwards a tick rings out in full
_WAV_PEAK = 0.9
MOST_PITCH = 2.0           # Synthizer raises an error above this
_HIGH = '_high'
# Gaps that get their own shortened copy, so fast ticks fade before the next one starts.
FADE_GAPS_S = (0.05, 0.065, 0.085, 0.11, 0.15, 0.2, 0.27)


@dataclass(frozen=True)
class _Recipe:
    hz: float
    partials: tuple[tuple[float, float, float], ...]  # (frequency ratio, amount, decay seconds)
    attack_s: float
    loudness: float
    second_note: tuple[float, float] | None = None    # (semitones, start seconds)
    echo: tuple[float, float] | None = None           # (delay seconds, amount)
    hold_s: float = 0.0                               # full level before the decay starts
    detune: float = 0.0                               # adds a second voice this much sharper
    roughness: tuple[float, float] | None = None      # (flutter Hz, depth)


_RECIPES: dict[str, _Recipe] = {
    'above': _Recipe(587.3, ((1, 1.0, 0.05), (2, 0.05, 0.03)), 0.004, 0.570, second_note=(5.0, 0.022)),
    'level': _Recipe(622.3, ((1, 1.0, 0.045), (3, 0.16, 0.03), (5, 0.04, 0.015)), 0.005, 0.658),
    'below': _Recipe(
        370.0,
        ((1, 1.0, 0.10125), (2, 0.38, 0.0675), (3, 0.16, 0.0405), (4, 0.06, 0.0243)),
        0.004, 0.691, echo=(0.11, 0.28),
    ),
    # Sits above the engine rumble, so a loud ship does not mask it. Louder than
    # the other ticks because it is so short.
    'behind': _Recipe(
        311.1, ((1, 1.0, 0.016), (2, 0.7, 0.014), (3, 0.5, 0.012), (5, 0.3, 0.01)),
        0.002, 1.3, hold_s=0.055, detune=0.014, roughness=(55.0, 0.8),
    ),
}
TICK_NAMES = tuple(_RECIPES)


@dataclass(frozen=True)
class Tick:
    """One tick to play now. ``gap_s`` is the time until the next one."""

    name: str
    gap_s: float

    @property
    def gain(self) -> float:
        """Playback gain, a little lower when ticks come fast so a run does not get louder."""
        return _RECIPES[self.name].loudness * _MASTER_GAIN / _WAV_PEAK * max(0.03, min(1.0, self.gap_s)) ** 0.22

    @property
    def fade_index(self) -> int:
        """Index into the tick's WAV list: the longest shortened copy that fits, or the full one."""
        if self.gap_s >= _FULL_TICK_GAP_S:
            return len(FADE_GAPS_S)
        return max((i for i, gap in enumerate(FADE_GAPS_S) if gap <= self.gap_s + 1e-6), default=0)


def tick_rate_hz(off_deg: float, there_deg: float = LEVEL_DEG) -> float:
    """Ticks per second for a height or a side: slow at ``FAR_DEG``, climbing steeply towards ``there_deg``."""
    closeness = 1.0 - max(0.0, min(1.0, (abs(off_deg) - there_deg) / (FAR_DEG - there_deg)))
    return SLOWEST_HZ * (FASTEST_HZ / SLOWEST_HZ) ** (closeness ** 1.3)


class TickPlanner:
    """Decides which tick is due at a given moment. Not thread-safe; the beacon holds its lock."""

    def __init__(self) -> None:
        self._zone = 'level'
        self.reset()

    def reset(self) -> None:
        """Forget the rhythm, so the next tick after a silence plays at once."""
        self._mode: str | None = None
        self._last = -math.inf
        self._follow_up_at: float | None = None
        self.next_due = -math.inf

    def _update_zone(self, elevation_deg: float) -> str:
        limit = LEVEL_DEG if self._zone == 'level' else LEVEL_DEG - LEVEL_HYSTERESIS_DEG
        if abs(elevation_deg) <= limit:
            self._zone = 'level'
        else:
            self._zone = 'above' if elevation_deg > 0.0 else 'below'
        return self._zone

    def plan(
        self, now: float, *, elevation_deg: float, in_front: bool, hold: bool = False, height_only: bool = False,
    ) -> Tick | None:
        """Return the tick due at ``now``, if any, and set ``next_due`` for the caller's timer.

        ``hold`` plays the level rhythm whatever the height, for a ship already on course.
        ``height_only`` leaves the level rhythm out, for when another sound gives the side.
        """
        zone = self._update_zone(elevation_deg)
        mode = ('level' if hold else zone) if in_front else 'behind'
        if mode != self._mode:
            self.reset()
            self._mode = mode
        if mode == 'behind':
            follow_up = None if zone == 'level' else Tick(zone, BEHIND_PERIOD_S)
            return self._plan_pair(
                now, Tick('behind', BEHIND_PERIOD_S), follow_up, BEHIND_TICK_DELAY_S, BEHIND_PERIOD_S,
            )
        if mode == 'level' and height_only:
            self.next_due = now + 0.02
            return None
        if mode == 'level':
            beep = Tick('level', _FULL_TICK_GAP_S)
            return self._plan_pair(now, beep, beep, LEVEL_PAIR_DELAY_S, LEVEL_PERIOD_S)
        gap = 1.0 / tick_rate_hz(elevation_deg)
        return Tick(mode, gap) if self._advance(now, gap) else None

    def _plan_pair(
        self, now: float, first: Tick, second: Tick | None, delay: float, period: float,
    ) -> Tick | None:
        """Two sounds ``delay`` apart, repeating every ``period``. ``second`` may be silent."""
        if self._follow_up_at is not None and now >= self._follow_up_at:
            self._follow_up_at = None
            self.next_due = self._last + period
            if second is not None:
                return second
        if self._advance(now, period):
            self._follow_up_at = self._last + delay
            self.next_due = self._follow_up_at
            return first
        if self._follow_up_at is not None:
            self.next_due = self._follow_up_at
        return None

    def _advance(self, now: float, gap: float) -> bool:
        """Step the rhythm when a tick is due, keeping even spacing unless it has fallen behind."""
        due = self._last + gap
        if now < due:
            self.next_due = due
            return False
        self._last = due if now - due < gap * 0.5 else now
        self.next_due = self._last + gap
        return True


def _render(recipe: _Recipe) -> list[float]:
    count = int(SAMPLE_RATE * _TICK_SECONDS)
    second_at = recipe.second_note[1] if recipe.second_note else math.inf
    second_ratio = 2.0 ** (recipe.second_note[0] / 12.0) if recipe.second_note else 1.0
    step = 2.0 * math.pi * recipe.hz / SAMPLE_RATE
    samples = [0.0] * count
    phase = 0.0
    for i in range(count):
        t = i / SAMPLE_RATE
        second = t >= second_at
        note_t = t - second_at if second else t
        ratio = second_ratio if second else 1.0
        phase += step * ratio
        fade_t = max(0.0, note_t - recipe.hold_s)
        value = 0.0
        for mult, amount, decay in recipe.partials:
            wave = math.sin(phase * mult)
            if recipe.detune:
                wave += 0.7 * math.sin(phase * mult * (1.0 + recipe.detune))
            value += amount * wave * math.exp(-fade_t / decay)
        if recipe.roughness:
            value *= 1.0 - recipe.roughness[1] * (0.5 + 0.5 * math.cos(2.0 * math.pi * recipe.roughness[0] * t))
        if note_t < recipe.attack_s:
            value *= 0.5 - 0.5 * math.cos(math.pi * note_t / recipe.attack_s)
        if not second:
            value *= max(0.0, min(1.0, (second_at - t) / 0.005))
        samples[i] = value
    if recipe.echo:
        delay = int(recipe.echo[0] * SAMPLE_RATE)
        for i in range(count - 1, delay - 1, -1):
            samples[i] += samples[i - delay] * recipe.echo[1]
    for i in range(count - 900, count):
        samples[i] *= (count - i) / 900.0
    return samples


def _shorten(samples: list[float], gap_s: float) -> list[float]:
    start = int(gap_s * 0.6 * SAMPLE_RATE)
    tau = gap_s * 0.13 * SAMPLE_RATE
    end = min(len(samples), int(gap_s * 1.4 * SAMPLE_RATE))
    return samples[:start] + [samples[i] * math.exp(-(i - start) / tau) for i in range(start, end)]


def synth_tick_wavs() -> dict[str, tuple[bytes, ...]]:
    """Build every tick as WAV bytes: one shortened copy per ``FADE_GAPS_S`` entry, then the full tick.

    ``level_high`` is the level tick an octave up, for notes that are too high for ``MOST_PITCH``."""
    bank: dict[str, tuple[bytes, ...]] = {}
    for name, recipe in _RECIPES.items():
        full = _render(recipe)
        full_peak = max(abs(s) for s in full)
        copies = [_shorten(full, gap) for gap in FADE_GAPS_S] + [full]
        bank[name] = tuple(
            _encode_wav_mono(c, peak_target=_WAV_PEAK * max(abs(s) for s in c) / full_peak) for c in copies
        )
        if name == 'level':
            bank[name + _HIGH] = tuple(
                _encode_wav_mono(c, sample_rate=2 * SAMPLE_RATE, peak_target=_WAV_PEAK * max(abs(s) for s in c) / full_peak)
                for c in copies
            )
    return bank


class TickVoices:
    """Plays ticks through one 3D source on the shared Synthizer context."""

    def __init__(self, sy: Any, ctx: Any, wavs: dict[str, tuple[bytes, ...]]) -> None:
        self._sy = sy
        self._ctx = ctx
        self._playing: list[tuple[float, Any]] = []
        self._buffers: dict[str, list[Any]] = {}
        self._source = sy.Source3D(ctx, sy.PannerStrategy.HRTF)
        try:
            for name, copies in wavs.items():
                self._buffers[name] = []
                for wav in copies:
                    self._buffers[name].append(sy.Buffer.from_encoded_data(wav))
        except Exception:
            self.close()
            raise

    def move(self, position: tuple[float, float, float]) -> None:
        self._source.position.value = position

    def play(self, tick: Tick, duck_scale: float = 1.0, pitch: float = 1.0) -> None:
        """``pitch`` makes the note higher and the tick shorter, or lower and longer."""
        self._release_finished()
        gen = self._sy.BufferGenerator(self._ctx)
        self._playing.append((time.monotonic() + _TICK_SECONDS / pitch + 0.15, gen))
        copy = Tick(tick.name, tick.gap_s * pitch).fade_index
        high = pitch > MOST_PITCH and tick.name + _HIGH in self._buffers
        gen.buffer.value = self._buffers[tick.name + _HIGH if high else tick.name][copy]
        gen.gain.value = tick.gain * duck_scale
        if pitch != 1.0:
            gen.pitch_bend.value = min(MOST_PITCH, pitch / 2.0 if high else pitch)
        self._source.add_generator(gen)

    def _release_finished(self, *, everything: bool = False) -> None:
        now = time.monotonic()
        while self._playing and (everything or now >= self._playing[0][0]):
            _expires, gen = self._playing.pop(0)
            try:
                self._source.remove_generator(gen)
            except Exception:
                pass
            gen.dec_ref()

    def close(self) -> None:
        self._release_finished(everything=True)
        for obj in (self._source, *(buf for copies in self._buffers.values() for buf in copies)):
            try:
                obj.dec_ref()
            except Exception:
                pass
        self._buffers.clear()
