"""Horizon sounds near a planet: a tone while the ship is upside down, and a chime when it is level.

- The tone plays only while the ship is upside down. It comes from the side to roll towards, wobbles at
  4.2 Hz and keeps one note. It starts and stops with the spoken "Ship inverted" and "Upright recovered".
- The level chime plays once when roll and pitch settle within 3 degrees after the ship was tilted by
  more than 5. While the compass beacon guides, it would be mistaken for the beacon's own chime, so
  then it plays only once after the ship was upside down, when the wings are nearly level again.
- A separate chime says that the ground below is flat enough to land on.
- Uses Synthizer ScalarPannedSource (simple stereo L/R panner) and shares ref-counted
  process-global Synthizer initialization with SpatialCompassBeacon.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any, Callable

from .attitude_monitor import INVERTED_ENTER_DEG, INVERTED_EXIT_DEG
from .spatial_beacon import (
    SAMPLE_RATE,
    _encode_wav_mono,
    acquire_synthizer_context,
    release_synthizer_context,
)

HORIZON_BASE_HZ = 330
LEVEL_ENTER_DEG = 3.0
LEVEL_EXIT_DEG = 5.0
UPRIGHT_DEG = 10.0  # our own choice: wings this close to level count as upright again
HORIZON_MAX_GAIN = 0.36
HORIZON_CHIME_GAIN = 0.58
STALE_TIMEOUT_NS = 2_500_000_000
INVERTED_TREMOLO_HZ = 4.2


def synth_soft_sine_tone(
    base_hz: int = HORIZON_BASE_HZ,
    *,
    sample_rate: int = SAMPLE_RATE,
) -> bytes:
    """Synthesize a seamless 1.0s pure soft sine wave (exact integer cycle, zero click)."""
    n = sample_rate
    two_pi_f = 2.0 * math.pi * float(base_hz)
    samples = [math.sin(two_pi_f * (i / sample_rate)) for i in range(n)]
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.68)


def synth_level_chime(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a soft pure-sine two-note level confirmation chime (E5 -> B5)."""
    dur = 0.28
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    notes = ((0.00, 0.13, 659.25), (0.10, 0.17, 987.77))
    for start_s, length_s, freq in notes:
        i0 = int(start_s * sample_rate)
        sn = int(length_s * sample_rate)
        att = max(1, int(0.014 * sample_rate))
        rel = max(1, int(0.060 * sample_rate))
        for j in range(sn):
            idx = i0 + j
            if idx >= n:
                break
            t = j / sample_rate
            env = 1.0
            if j < att:
                env = 0.5 * (1.0 - math.cos(math.pi * j / att))
            elif j > sn - rel:
                env = 0.5 * (1.0 - math.cos(math.pi * (sn - j) / rel))
            samples[idx] += math.sin(two_pi * freq * t) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.72)


def synth_terrain_ready_chime(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a warm pure-sine rising triad chime (C5 -> E5 -> G5) for suitable landing terrain."""
    dur = 0.34
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    notes = ((0.00, 0.12, 523.25), (0.09, 0.12, 659.25), (0.18, 0.16, 783.99))
    for start_s, length_s, freq in notes:
        i0 = int(start_s * sample_rate)
        sn = int(length_s * sample_rate)
        att = max(1, int(0.012 * sample_rate))
        rel = max(1, int(0.055 * sample_rate))
        for j in range(sn):
            idx = i0 + j
            if idx >= n:
                break
            t = j / sample_rate
            env = 1.0
            if j < att:
                env = 0.5 * (1.0 - math.cos(math.pi * j / att))
            elif j > sn - rel:
                env = 0.5 * (1.0 - math.cos(math.pi * (sn - j) / rel))
            samples[idx] += math.sin(two_pi * freq * t) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.72)


def compute_roll_guidance_pan(
    roll_deg: float | None,
    *,
    level_enter_deg: float = LEVEL_ENTER_DEG,
) -> float:
    """Map ship roll angle (-180..+180] to 1A guidance stereo pan (-1.0 left .. +1.0 right).

    Positive roll_deg means the ship is banked right (right wing down), so the pilot
    must roll LEFT to return to level -> pan LEFT (< 0.0).
    Negative roll_deg means banked left -> pilot must roll RIGHT -> pan RIGHT (> 0.0).
    Across the inverted hemisphere (|roll| > 90 deg), keeps full-strength pan (1.0)
    toward the shortest roll back to upright so 180 deg never collapses to center.
    """
    if roll_deg is None or not math.isfinite(roll_deg):
        return 0.0
    mag_deg = abs(float(roll_deg))
    if mag_deg <= level_enter_deg:
        return 0.0
    direction = -1.0 if roll_deg > 0.0 else 1.0
    if mag_deg >= 90.0:
        return direction
    span = max(1.0, 90.0 - level_enter_deg)
    norm = min(1.0, (mag_deg - level_enter_deg) / span)
    pan_mag = 0.22 + 0.78 * (norm ** 0.70)
    return max(-1.0, min(1.0, direction * pan_mag))


def compute_pitch_guidance_bend(
    pitch_deg: float | None,
    *,
    target_pitch_deg: float = 0.0,
) -> float:
    """Map pitch error (-90..+90 deg) to smooth pure-sine pitch_bend (0.66 .. 1.50)."""
    if pitch_deg is None or not math.isfinite(pitch_deg):
        return 1.0
    err = max(-90.0, min(90.0, float(pitch_deg) - float(target_pitch_deg)))
    if abs(err) < 0.75:
        return 1.0
    mag = (abs(err) / 90.0) ** 0.75
    if err > 0.0:
        return min(1.50, 1.0 + mag * 0.50)
    return max(0.66, 1.0 - mag * 0.34)


class SynthizerHorizonBackend:
    """Real-time Synthizer ScalarPannedSource (simple stereo pan) backend for horizon audio."""

    def __init__(self, *, sine_wav: bytes, chime_wav: bytes, terrain_wav: bytes | None = None) -> None:
        sy, ctx = acquire_synthizer_context()
        self._sy = sy
        self._ctx = ctx
        self._closed = False
        self._chime_sources: list[tuple[float, Any, Any]] = []
        self._sine_buf = None
        self._chime_buf = None
        self._terrain_buf = None
        self._src = None
        self._gen = None
        try:
            self._sine_buf = sy.Buffer.from_encoded_data(sine_wav)
            self._chime_buf = sy.Buffer.from_encoded_data(chime_wav)
            self._terrain_buf = sy.Buffer.from_encoded_data(terrain_wav) if terrain_wav else None

            self._src = sy.ScalarPannedSource(self._ctx, panning_scalar=0.0)
            self._src.gain.value = 0.0
            self._gen = sy.BufferGenerator(self._ctx)
            self._gen.buffer.value = self._sine_buf
            self._gen.looping.value = True
            self._src.add_generator(self._gen)
        except Exception:
            for obj in (self._gen, self._src, self._sine_buf, self._chime_buf, self._terrain_buf):
                if obj is not None:
                    try:
                        obj.dec_ref()
                    except Exception:
                        pass
            release_synthizer_context()
            raise

    def _reap_chimes(self) -> None:
        now = time.monotonic()
        keep = []
        for expire_at, src, gen in self._chime_sources:
            if now >= expire_at:
                try:
                    src.remove_generator(gen)
                except Exception:
                    pass
                for obj in (gen, src):
                    try:
                        obj.dec_ref()
                    except Exception:
                        pass
            else:
                keep.append((expire_at, src, gen))
        self._chime_sources = keep

    def set_tone(self, pan: float, gain: float, pitch_bend: float) -> None:
        if self._closed:
            return
        self._reap_chimes()
        self._src.panning_scalar.value = max(-1.0, min(1.0, float(pan)))
        self._src.gain.value = max(0.0, min(1.0, float(gain)))
        self._gen.pitch_bend.value = max(0.55, min(1.65, float(pitch_bend)))

    def play_level_chime(self) -> None:
        if self._closed:
            return
        self._reap_chimes()
        src = self._sy.ScalarPannedSource(self._ctx, panning_scalar=0.0)
        src.gain.value = HORIZON_CHIME_GAIN
        gen = self._sy.BufferGenerator(self._ctx)
        gen.buffer.value = self._chime_buf
        src.add_generator(gen)
        self._chime_sources.append((time.monotonic() + 0.55, src, gen))

    def play_terrain_ready_chime(self) -> None:
        if self._closed or self._terrain_buf is None:
            return
        self._reap_chimes()
        src = self._sy.ScalarPannedSource(self._ctx, panning_scalar=0.0)
        src.gain.value = HORIZON_CHIME_GAIN
        gen = self._sy.BufferGenerator(self._ctx)
        gen.buffer.value = self._terrain_buf
        src.add_generator(gen)
        self._chime_sources.append((time.monotonic() + 0.60, src, gen))

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for _exp, src, gen in self._chime_sources:
            try:
                src.remove_generator(gen)
            except Exception:
                pass
            for obj in (gen, src):
                try:
                    obj.dec_ref()
                except Exception:
                    pass
        self._chime_sources.clear()
        try:
            self._src.gain.value = 0.0
            self._src.remove_generator(self._gen)
        except Exception:
            pass
        for obj in (self._gen, self._src, self._sine_buf, self._chime_buf, self._terrain_buf):
            if obj is not None:
                try:
                    obj.dec_ref()
                except Exception:
                    pass
        release_synthizer_context()


class HorizonAudioBeacon:
    """Thread-safe soft-sine simple-panning artificial horizon beacon with 60 Hz smoothing."""

    def __init__(
        self,
        *,
        backend_factory: Callable[..., Any] | None = None,
        level_enter_deg: float = LEVEL_ENTER_DEG,
        level_exit_deg: float = LEVEL_EXIT_DEG,
        lazy_init: bool | None = None,
    ) -> None:
        self._backend_factory = backend_factory
        self._lazy_init = (backend_factory is None) if lazy_init is None else bool(lazy_init)
        self._level_enter_deg = float(level_enter_deg)
        self._level_exit_deg = float(level_exit_deg)
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        # Lock order invariant: acquire _backend_lock BEFORE _lock, never _lock -> _backend_lock.
        self._backend_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._backend: Any = None
        self._backend_error: str | None = None
        self._closed = False
        self._sine_wav: bytes | None = None
        self._chime_wav: bytes | None = None
        self._terrain_wav: bytes | None = None

        self._enabled = False
        self._docked = False
        self._landed = False
        self._gui_focus: int | None = 0
        self._dashboard_open = False
        self._foreground = True

        self._orbital_active = False
        self._pitch_deg: float | None = None
        self._roll_deg: float | None = None
        self._target_pitch_deg = 0.0
        self._last_sample_ns: int | None = None
        self._has_been_tilted = False
        self._is_level = False
        self._inverted = False
        self._righting = False  # was upside down and is not upright yet
        self._beacon_guiding = False
        self._pending_chime = False
        self._pending_terrain_chime = False
        self._phase_t0 = time.monotonic()

        self._cur_pan = 0.0
        self._cur_gain = 0.0
        self._cur_pitch = 1.0
        self._chime_count = 0
        self._terrain_chime_count = 0

    def _ensure_backend(self) -> bool:
        with self._lock:
            if self._closed or self._backend_error is not None:
                return False
            if self._backend is not None:
                return True
            sine_wav = self._sine_wav
            chime_wav = self._chime_wav
            terrain_wav = self._terrain_wav
            factory = self._backend_factory
        try:
            if sine_wav is None:
                sine_wav = synth_soft_sine_tone()
            if chime_wav is None:
                chime_wav = synth_level_chime()
            if terrain_wav is None:
                terrain_wav = synth_terrain_ready_chime()
            if factory is not None:
                try:
                    backend = factory(sine_wav=sine_wav, chime_wav=chime_wav, terrain_wav=terrain_wav)
                except TypeError:
                    backend = factory(sine_wav=sine_wav, chime_wav=chime_wav)
            else:
                backend = SynthizerHorizonBackend(sine_wav=sine_wav, chime_wav=chime_wav, terrain_wav=terrain_wav)
        except Exception as exc:
            with self._cond:
                self._backend_error = type(exc).__name__
                self._enabled = False
                self._cur_gain = 0.0
                self._pending_chime = False
                self._pending_terrain_chime = False
                self._cond.notify_all()
            return False
        discard = False
        with self._lock:
            self._sine_wav = sine_wav
            self._chime_wav = chime_wav
            self._terrain_wav = terrain_wav
            if self._closed:
                discard = True
            else:
                self._backend = backend
        if discard:
            try:
                backend.close()
            except Exception:
                pass
            return False
        return True

    def _ensure_thread_locked(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._audio_loop, name='elite-horizon-beacon', daemon=True)
        self._thread.start()

    def _should_tick_locked(self) -> bool:
        if self._closed or self._stop.is_set() or self._backend_error is not None:
            return False
        if self._cur_gain > 0.0 or self._pending_chime or self._pending_terrain_chime:
            return True
        return self._enabled and self._orbital_active and self._inverted and self._context_allows_locked()

    def _context_allows_locked(self) -> bool:
        return (
            not self._docked
            and not self._landed
            and not self._dashboard_open
            and self._foreground
            and self._gui_focus in (None, 0)
        )

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_enabled(self, enabled: bool) -> bool:
        want = bool(enabled)
        if not want:
            with self._cond:
                self._enabled = False
                self._pending_chime = False
                self._cond.notify_all()
            return False
        with self._lock:
            if self._closed or self._backend_error is not None:
                return False
            need_sync_init = (not self._lazy_init) and (self._backend is None)
        if need_sync_init:
            with self._backend_lock:
                if not self._ensure_backend():
                    return False
        with self._cond:
            if self._closed or self._backend_error is not None:
                return False
            self._enabled = True
            self._ensure_thread_locked()
            self._cond.notify_all()
            return True

    def toggle(self) -> bool:
        with self._lock:
            cur = self._enabled
        return self.set_enabled(not cur)

    def set_target_pitch(self, target_pitch_deg: float = 0.0) -> None:
        clamped = max(-60.0, min(60.0, float(target_pitch_deg)))
        with self._cond:
            if clamped != self._target_pitch_deg:
                self._target_pitch_deg = clamped
                self._cond.notify_all()

    def set_beacon_guiding(self, guiding: bool) -> None:
        """Tell whether the compass beacon is pointing the way right now."""
        with self._cond:
            self._beacon_guiding = bool(guiding)

    def update_context(
        self,
        *,
        docked: bool | None = None,
        landed: bool | None = None,
        gui_focus: int | None = None,
        dashboard_open: bool | None = None,
        foreground: bool | None = None,
    ) -> None:
        with self._cond:
            prev = (
                self._docked,
                self._landed,
                self._gui_focus,
                self._dashboard_open,
                self._foreground,
            )
            if docked is not None:
                self._docked = bool(docked)
            if landed is not None:
                self._landed = bool(landed)
            if gui_focus is not None or docked is not None:
                self._gui_focus = gui_focus
            if dashboard_open is not None:
                self._dashboard_open = bool(dashboard_open)
            if foreground is not None:
                self._foreground = bool(foreground)
            changed = (
                self._docked,
                self._landed,
                self._gui_focus,
                self._dashboard_open,
                self._foreground,
            ) != prev
            if not self._context_allows_locked():
                if self._pending_chime or self._pending_terrain_chime:
                    self._pending_chime = False
                    self._pending_terrain_chime = False
                    changed = True
            if changed:
                self._cond.notify_all()

    def notify_terrain_ready(self) -> None:
        """Play a distinct warm triad chime when flat suitable landing terrain appears below."""
        with self._cond:
            if self._closed or self._backend_error is not None or not self._context_allows_locked():
                return
            self._pending_terrain_chime = True
            self._ensure_thread_locked()
            self._cond.notify_all()

    def update_orbital(self, snapshot: Any | None, *, now_ns: int | None = None) -> None:
        ts = time.monotonic_ns() if now_ns is None else int(now_ns)
        with self._cond:
            if snapshot is None or not getattr(snapshot, 'active', False):
                self._orbital_active = False
                self._pitch_deg = None
                self._roll_deg = None
                self._is_level = False
                self._has_been_tilted = False
                self._inverted = False
                self._righting = False
                self._pending_chime = False
                self._cond.notify_all()
                return

            pitch = getattr(snapshot, 'pitch_deg', None)
            roll = getattr(snapshot, 'roll_deg', None)
            if pitch is None and roll is None:
                self._orbital_active = False
                self._cond.notify_all()
                return

            self._orbital_active = True
            self._pitch_deg = float(pitch) if pitch is not None else None
            self._roll_deg = float(roll) if roll is not None else None
            self._last_sample_ns = ts

            pitch_err = abs((self._pitch_deg or 0.0) - self._target_pitch_deg) if self._pitch_deg is not None else 0.0
            roll_err = abs(self._roll_deg) if self._roll_deg is not None else 0.0

            chime = False
            if self._roll_deg is not None:
                self._inverted = roll_err > INVERTED_EXIT_DEG if self._inverted else roll_err >= INVERTED_ENTER_DEG
                if self._inverted:
                    self._righting = True
                elif self._righting and roll_err <= UPRIGHT_DEG:
                    self._righting = False
                    chime = self._beacon_guiding

            if self._is_level:
                if roll_err > self._level_exit_deg or pitch_err > self._level_exit_deg:
                    self._is_level = False
                    self._has_been_tilted = True
            else:
                if roll_err > self._level_enter_deg or pitch_err > self._level_enter_deg:
                    self._has_been_tilted = True
                elif not self._inverted and roll_err <= self._level_enter_deg and pitch_err <= self._level_enter_deg:
                    self._is_level = True
                    if self._has_been_tilted and not self._beacon_guiding:
                        chime = True
            if chime and self._enabled and self._context_allows_locked():
                self._pending_chime = True
            if self._enabled and self._context_allows_locked():
                self._ensure_thread_locked()
            self._cond.notify_all()

    def _compute_targets_locked(self, now_ns: int) -> tuple[float, float, float, bool]:
        """Compute ``(target_pan, target_gain, target_pitch_bend, fire_chime)``."""
        fresh = (
            self._last_sample_ns is not None
            and 0 <= (now_ns - self._last_sample_ns) <= STALE_TIMEOUT_NS
        )
        can_sound = self._enabled and self._orbital_active and fresh and self._context_allows_locked()
        if not can_sound:
            self._pending_chime = False
            return self._cur_pan, 0.0, self._cur_pitch, False

        fire_chime = False
        if self._pending_chime:
            self._pending_chime = False
            fire_chime = True

        if not self._inverted:
            return self._cur_pan, 0.0, 1.0, fire_chime

        elapsed = time.monotonic() - self._phase_t0
        wobble = 0.22 + 0.78 * (0.5 * (1.0 + math.sin(2.0 * math.pi * INVERTED_TREMOLO_HZ * elapsed)))
        return compute_roll_guidance_pan(self._roll_deg), HORIZON_MAX_GAIN * wobble, 1.0, fire_chime

    def step_once(self, *, now_ns: int | None = None) -> None:
        ts = time.monotonic_ns() if now_ns is None else int(now_ns)
        with self._backend_lock:
            with self._lock:
                need_init = (
                    self._backend is None
                    and self._backend_error is None
                    and not self._closed
                    and self._context_allows_locked()
                    and (self._pending_terrain_chime or (self._enabled and self._orbital_active))
                )
            if need_init:
                self._ensure_backend()
                if now_ns is None:
                    ts = time.monotonic_ns()  # opening the output takes time, and newer samples must not count as invalid
            with self._lock:
                backend = self._backend
                if backend is None or self._closed or self._backend_error is not None:
                    return
                t_pan, t_gain, t_pitch, fire_chime = self._compute_targets_locked(ts)
                fire_terrain = False
                if self._pending_terrain_chime and self._context_allows_locked():
                    self._pending_terrain_chime = False
                    fire_terrain = True
                else:
                    self._pending_terrain_chime = False
                if t_gain == 0.0 and self._cur_gain < 0.01:
                    self._cur_gain = 0.0
                else:
                    g_alpha = 0.28 if t_gain > self._cur_gain else 0.22
                    self._cur_gain += (t_gain - self._cur_gain) * g_alpha
                self._cur_pan += (t_pan - self._cur_pan) * 0.28
                self._cur_pitch += (t_pitch - self._cur_pitch) * 0.24
                pan_out = self._cur_pan
                gain_out = self._cur_gain
                pitch_out = self._cur_pitch
                if fire_chime:
                    self._chime_count += 1
                if fire_terrain:
                    self._terrain_chime_count += 1
            try:
                backend.set_tone(pan_out, gain_out, pitch_out)
                if fire_chime:
                    backend.play_level_chime()
                if fire_terrain:
                    fn = getattr(backend, 'play_terrain_ready_chime', None)
                    if callable(fn):
                        fn()
            except Exception as exc:
                with self._cond:
                    self._backend_error = type(exc).__name__
                    self._enabled = False
                    self._cur_gain = 0.0
                    self._pending_chime = False
                    self._pending_terrain_chime = False
                    self._cond.notify_all()

    def _audio_loop(self) -> None:
        while not self._stop.is_set():
            with self._cond:
                while not self._stop.is_set() and not self._should_tick_locked():
                    self._cond.wait(timeout=0.5)
                if self._stop.is_set():
                    break
            self.step_once()
            self._stop.wait(1.0 / 60.0)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'orbital_active': self._orbital_active,
                'is_level': self._is_level,
                'inverted': self._inverted,
                'beacon_guiding': self._beacon_guiding,
                'pitch_deg': self._pitch_deg,
                'roll_deg': self._roll_deg,
                'target_pitch_deg': self._target_pitch_deg,
                'pan': round(self._cur_pan, 3),
                'gain': round(self._cur_gain, 3),
                'chime_count': self._chime_count,
                'terrain_chime_count': self._terrain_chime_count,
                'backend_error': self._backend_error,
            }

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._enabled = False
            self._orbital_active = False
            self._pending_chime = False
            self._pending_terrain_chime = False
            self._stop.set()
            self._cond.notify_all()
            thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=0.6)
        with self._backend_lock:
            with self._lock:
                backend = self._backend
                self._backend = None
            if backend is not None:
                try:
                    backend.close()
                except Exception:
                    pass
