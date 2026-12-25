"""Pure-audio 1 kHz combat crosshair, 3D hostile soundscape, and swappable combat SFX.

Clean-room original implementation sharing the single process-global Synthizer
WASAPI Context from ``spatial_beacon.acquire_synthizer_context()``.

Layers provided by ``CombatAudioEngine``:
- Layer 2 (Lock tone): a steady 1 kHz tone while the gun is on the target, which moves to the
  target's side, with a lower note while the player is on its tail. Outside the firing cone the
  ticks of ``SpatialCompassBeacon`` guide, and this layer is silent.
- Layer 3 (1-vs-Many Hostile Soundscape): Up to 2 simultaneous 3D HRTF looping
  emitters for non-targeted nearby/rear hostile ships on radar, pitched in a
  low 240 Hz register cleanly separated from the 1 kHz crosshair.
- Layer 4 (Instant Tactical Oneshot SFX): Lock acquired/lost, hit confirmation
  tick, target shield down, and target destroyed cues.

Every sound asset is served via ``CombatSoundBank`` so any provisional
procedural WAV can later be replaced by dropping ``<name>.wav`` into an
override directory (or setting ``ELITE_ACCESS_COMBAT_SFX_DIR``) without touching
any combat or runtime logic.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from .combat_sfx import (
    CROSSHAIR_BASE_HZ,
    SOUND_KEYS,
    SYNTH_TABLE as _SYNTH_TABLE,
    CombatSoundBank,
    synth_crosshair_sine_1khz,
    synth_hit_confirm,
    synth_hostile_radar_loop,
    synth_lock_acquired,
    synth_lock_lost,
    synth_target_destroyed,
    synth_target_shield_down,
)
from .spatial_beacon import (
    DEFAULT_RADIUS,
    SAMPLE_RATE,
    STALE_TIMEOUT_NS,
    acquire_synthizer_context,
    release_synthizer_context,
)


CROSSHAIR_TRACK_GAIN = 0.30
CROSSHAIR_LOCK_GAIN = 0.38
CROSSHAIR_LOCK_OUTER_GAIN = 0.32
# The lock tone moves to the target's side and is all the way over at this angle. A gimballed gun
# lets go at about 28 degrees, so the pilot hears the target slide away before that.
LOCK_PAN_FULL_DEG = 22.0
LOCK_PAN_CURVE = 0.7
LOCK_TAIL_NOTE_RATIO = 1.15
# The lock tone gets louder as the hits get stronger. This is its volume where they do almost nothing. Our own choice.
LOCK_QUIETEST = 0.03
CROSSHAIR_CENTER_BOOST_DEG = 4.0
HOSTILE_LOOP_MAX_GAIN = 0.28
ONESHOT_DEFAULT_GAIN = 0.48
MAX_HOSTILE_EMITTERS = 2

ELEVATION_LEVEL_DEADBAND_DEG = 6.0
PULSE_MIN_HZ = 2.4
PULSE_MAX_HZ = 6.8
PURSUIT_ELEV_PULSE_HZ = 1.8
PURSUIT_ELEV_GAIN = 0.21
PULSE_DUTY = 0.44


@dataclass(frozen=True)
class CrosshairState:
    """Computed Layer 2 auditory crosshair state for one target sample."""

    phase: str  # 'off' | 'pursuit' | 'crosshair' | 'lock'
    locked: bool = False
    elevation_zone: str = 'level'  # 'up' | 'level' | 'down'
    pan: float = 0.0
    pitch_bend: float = 1.0
    pulse_hz: float = 0.0
    gain: float = 0.0
    on_tail: bool = False  # adds the lower note to the lock tone


@dataclass(frozen=True)
class HostileEmitterSpec:
    """One non-targeted hostile 3D HRTF emitter slot (ship-local Right/Forward/Up)."""

    vector: tuple[float, float, float]
    gain: float = HOSTILE_LOOP_MAX_GAIN
    pitch_bend: float = 1.0


def compute_crosshair_pan(azimuth_deg: float) -> float:
    """Map front-hemisphere azimuth (-90..+90 deg) to crisp non-linear stereo pan (-1..+1)."""
    az = max(-90.0, min(90.0, float(azimuth_deg)))
    if abs(az) < 0.5:
        return 0.0
    mag = min(1.0, (abs(az) / 45.0) ** 0.75)
    return round(math.copysign(mag, az), 4)


def compute_elevation_zone(elevation_deg: float) -> str:
    """Classify target elevation into unmistakable 'up' / 'level' / 'down' chirp zone."""
    el = max(-90.0, min(90.0, float(elevation_deg)))
    if el > ELEVATION_LEVEL_DEADBAND_DEG:
        return 'up'
    if el < -ELEVATION_LEVEL_DEADBAND_DEG:
        return 'down'
    return 'level'


def compute_crosshair_pitch_bend(elevation_deg: float) -> float:
    """Map target elevation (-90..+90 deg) to subtle steepness scaling on top of two-note intervals."""
    el = max(-90.0, min(90.0, float(elevation_deg)))
    if abs(el) <= ELEVATION_LEVEL_DEADBAND_DEG:
        return 1.0
    eff = (abs(el) - ELEVATION_LEVEL_DEADBAND_DEG) / (90.0 - ELEVATION_LEVEL_DEADBAND_DEG)
    curve = max(0.0, min(1.0, eff)) ** 0.72
    if el > 0.0:
        return round(1.0 + 0.18 * curve, 4)  # steeper above -> slightly brighter two-note up
    return round(1.0 - 0.14 * curve, 4)      # steeper below -> slightly deeper two-note down


def compute_pursuit_elevation_state(
    *,
    azimuth_deg: float,
    elevation_deg: float,
    in_front: bool,
) -> CrosshairState:
    """Gentle out-of-range front-hemisphere up/down two-note cue (silent when level or behind).

    Eliminates elevation blindness at 4-6 km while keeping 155 Hz pursuit distinct from
    in-range crosshair and NEVER playing the continuous 1 kHz solid lock tone out of range.
    """
    if not in_front:
        return CrosshairState(phase='pursuit')
    zone = compute_elevation_zone(elevation_deg)
    if zone == 'level':
        return CrosshairState(phase='pursuit', elevation_zone='level')
    return CrosshairState(
        phase='crosshair',
        locked=False,
        elevation_zone=zone,
        pan=compute_crosshair_pan(azimuth_deg),
        pitch_bend=compute_crosshair_pitch_bend(elevation_deg),
        pulse_hz=PURSUIT_ELEV_PULSE_HZ,
        gain=PURSUIT_ELEV_GAIN,
    )


def compute_lock_pan(azimuth_deg: float) -> float:
    """Side of the lock tone, from -1 (left) to 1 (right). Small angles are exaggerated."""
    share = min(1.0, abs(float(azimuth_deg)) / LOCK_PAN_FULL_DEG)
    return math.copysign(share ** LOCK_PAN_CURVE, azimuth_deg)


def lock_volume(strength: float | None) -> float:
    """How loud the lock tone is for hits that do this share of full damage. Unknown counts as full.

    The ear hears ratios, so equal steps in strength multiply the volume by the same amount.
    """
    return 1.0 if strength is None else LOCK_QUIETEST ** (1.0 - max(0.0, min(1.0, strength)))


def compute_crosshair_pulse_hz(off_axis_deg: float, cone_enter_deg: float) -> float:
    """Compute pulse rate (Hz) accelerating from 90 deg edge toward the firing cone."""
    cone = max(1.0, min(30.0, float(cone_enter_deg)))
    off = max(cone, min(90.0, float(off_axis_deg)))
    span = max(1.0, 90.0 - cone)
    frac = max(0.0, min(1.0, (off - cone) / span))
    hz = PULSE_MAX_HZ - (PULSE_MAX_HZ - PULSE_MIN_HZ) * (frac ** 0.75)
    return round(max(PULSE_MIN_HZ, min(PULSE_MAX_HZ, hz)), 3)


def compute_crosshair_state(
    *,
    azimuth_deg: float,
    elevation_deg: float,
    off_axis_deg: float,
    in_front: bool,
    in_range: bool,
    cone_enter_deg: float = 10.0,
    cone_exit_deg: float = 13.0,
    was_locked: bool = False,
    native_locked: bool = False,
) -> CrosshairState:
    """Evaluate Layer 2 crosshair parameters; never emits solid lock out of range or behind."""
    if not in_range or not in_front:
        return CrosshairState(phase='pursuit')

    enter = max(1.0, float(cone_enter_deg))
    exit_deg = max(enter + 0.5, float(cone_exit_deg))
    off = max(0.0, float(off_axis_deg))

    if native_locked:
        locked = True
    elif was_locked:
        locked = off <= exit_deg
    else:
        locked = off <= enter

    if locked:
        lock_gain = CROSSHAIR_LOCK_GAIN if off <= CROSSHAIR_CENTER_BOOST_DEG else CROSSHAIR_LOCK_OUTER_GAIN
        return CrosshairState(
            phase='lock',
            locked=True,
            pan=0.0,
            pitch_bend=1.0,
            pulse_hz=0.0,
            gain=lock_gain,
        )

    return CrosshairState(
        phase='crosshair',
        locked=False,
        elevation_zone=compute_elevation_zone(elevation_deg),
        pan=compute_crosshair_pan(azimuth_deg),
        pitch_bend=compute_crosshair_pitch_bend(elevation_deg),
        pulse_hz=compute_crosshair_pulse_hz(off, enter),
        gain=CROSSHAIR_TRACK_GAIN,
    )


def export_audition_wavs(out_dir: Path | str, *, bank: CombatSoundBank | None = None) -> list[Path]:
    """Export all provisional combat WAVs for user audition."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    sb = bank or CombatSoundBank()
    written: list[Path] = []
    for key in SOUND_KEYS:
        path = target / f'{key}.wav'
        path.write_bytes(sb.get_wav(key))
        written.append(path)
    return written


# ---------------------------------------------------------------------------
# Synthizer backend & thread-safe 60 Hz CombatAudioEngine
# ---------------------------------------------------------------------------


class SynthizerCombatAudioBackend:
    """Real-time Synthizer backend sharing the process-global WASAPI Context."""

    def __init__(self, *, wavs: Mapping[str, bytes]) -> None:
        sy, ctx = acquire_synthizer_context()
        self._sy = sy
        self._ctx = ctx
        self._closed = False
        self._buffers: dict[str, Any] = {}
        self._crosshair_src = None
        self._crosshair_gen = None
        self._tail_src = None
        self._tail_gen = None
        self._hostile_slots: list[tuple[Any, Any]] = []
        self._oneshots: list[tuple[float, Any, Any]] = []
        try:
            for key, raw in wavs.items():
                self._buffers[key] = sy.Buffer.from_encoded_data(raw)

            # Layer 2: Doppler-free ScalarPannedSource for crisp 1 kHz stereo crosshair
            self._crosshair_src = sy.ScalarPannedSource(self._ctx)
            self._crosshair_src.panning_scalar.value = 0.0
            self._crosshair_src.gain.value = 0.0
            self._crosshair_gen = sy.BufferGenerator(self._ctx)
            self._crosshair_gen.buffer.value = self._buffers['crosshair_sine_1khz']
            self._crosshair_gen.looping.value = True
            self._crosshair_src.add_generator(self._crosshair_gen)
            self._tail_src = sy.ScalarPannedSource(self._ctx)
            self._tail_src.gain.value = 0.0
            self._tail_gen = sy.BufferGenerator(self._ctx)
            self._tail_gen.buffer.value = self._buffers['lock_tail_note']
            self._tail_gen.looping.value = True
            self._tail_src.add_generator(self._tail_gen)

            # Layer 3: Up to 2 HRTF 3D emitters for non-targeted nearby/rear hostiles
            for _ in range(MAX_HOSTILE_EMITTERS):
                hsrc = sy.Source3D(self._ctx, sy.PannerStrategy.HRTF)
                hsrc.position.value = (0.0, DEFAULT_RADIUS, 0.0)
                hsrc.gain.value = 0.0
                hgen = sy.BufferGenerator(self._ctx)
                hgen.buffer.value = self._buffers['hostile_radar_loop']
                hgen.looping.value = True
                hsrc.add_generator(hgen)
                self._hostile_slots.append((hsrc, hgen))
        except Exception:
            self.close()
            raise

    def _reap_oneshots(self) -> None:
        now = time.monotonic()
        keep = []
        for exp, src, gen in self._oneshots:
            if now >= exp:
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
                keep.append((exp, src, gen))
        self._oneshots = keep

    def set_crosshair(self, *, pan: float, gain: float, pitch_bend: float) -> None:
        if self._closed or self._crosshair_src is None or self._crosshair_gen is None:
            return
        self._reap_oneshots()
        self._crosshair_src.panning_scalar.value = max(-1.0, min(1.0, float(pan)))
        self._crosshair_src.gain.value = max(0.0, min(1.0, float(gain)))
        self._crosshair_gen.pitch_bend.value = max(0.5, min(2.0, float(pitch_bend)))
        if gain <= 0.0 and self._tail_src is not None:
            self._tail_src.gain.value = 0.0  # the lower note never sounds without the lock tone

    def set_tail_note(self, *, pan: float, gain: float) -> None:
        if self._closed or self._tail_src is None:
            return
        self._tail_src.panning_scalar.value = max(-1.0, min(1.0, float(pan)))
        self._tail_src.gain.value = max(0.0, min(1.0, float(gain)))

    def set_hostile_emitters(self, emitters: Sequence[tuple[tuple[float, float, float], float, float]]) -> None:
        if self._closed:
            return
        self._reap_oneshots()
        for idx, (hsrc, hgen) in enumerate(self._hostile_slots):
            if idx < len(emitters):
                pos, gain, pitch = emitters[idx]
                hsrc.position.value = pos
                hsrc.gain.value = max(0.0, min(1.0, float(gain)))
                hgen.pitch_bend.value = max(0.65, min(1.5, float(pitch)))
            else:
                hsrc.gain.value = 0.0

    def play_oneshot(self, key: str, *, gain: float = ONESHOT_DEFAULT_GAIN) -> None:
        if self._closed:
            return
        buf = self._buffers.get(key)
        if buf is None:
            return
        self._reap_oneshots()
        src = self._sy.ScalarPannedSource(self._ctx)
        src.panning_scalar.value = 0.0
        src.gain.value = max(0.0, min(1.0, float(gain)))
        gen = self._sy.BufferGenerator(self._ctx)
        gen.buffer.value = buf
        src.add_generator(gen)
        self._oneshots.append((time.monotonic() + 0.65, src, gen))

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for _exp, src, gen in self._oneshots:
            try:
                src.remove_generator(gen)
            except Exception:
                pass
            for obj in (gen, src):
                try:
                    obj.dec_ref()
                except Exception:
                    pass
        self._oneshots.clear()
        for hsrc, hgen in self._hostile_slots:
            try:
                hsrc.gain.value = 0.0
                hsrc.remove_generator(hgen)
            except Exception:
                pass
            for obj in (hgen, hsrc):
                try:
                    obj.dec_ref()
                except Exception:
                    pass
        self._hostile_slots.clear()
        if self._crosshair_src is not None and self._crosshair_gen is not None:
            try:
                self._crosshair_src.gain.value = 0.0
                self._crosshair_src.remove_generator(self._crosshair_gen)
            except Exception:
                pass
        if self._tail_src is not None and self._tail_gen is not None:
            try:
                self._tail_src.gain.value = 0.0
                self._tail_src.remove_generator(self._tail_gen)
            except Exception:
                pass
        for obj in (self._tail_gen, self._tail_src, self._crosshair_gen, self._crosshair_src, *self._buffers.values()):
            if obj is not None:
                try:
                    obj.dec_ref()
                except Exception:
                    pass
        self._tail_gen = None
        self._tail_src = None
        self._crosshair_gen = None
        self._crosshair_src = None
        self._buffers.clear()
        release_synthizer_context()


class CombatAudioEngine:
    """Thread-safe 60 Hz controller for Layer 2 (1 kHz crosshair), Layer 3 (hostiles), Layer 4 (SFX)."""

    def __init__(
        self,
        *,
        backend_factory: Callable[..., Any] | None = None,
        sound_bank: CombatSoundBank | None = None,
        radius: float = DEFAULT_RADIUS,
        lazy_init: bool | None = None,
    ) -> None:
        self._backend_factory = backend_factory
        self._sound_bank = sound_bank or CombatSoundBank()
        self._lazy_init = (backend_factory is None) if lazy_init is None else bool(lazy_init)
        self._radius = float(radius)
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        # Lock order invariant: acquire _backend_lock BEFORE _lock.
        self._backend_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._backend: Any = None
        self._backend_error: str | None = None
        self._closed = False

        self._enabled = False
        self._docked = False
        self._gui_focus: int | None = 0
        self._dashboard_open = False
        self._foreground = True

        self._crosshair = CrosshairState(phase='off')
        self._last_crosshair_ns: int | None = None
        self._hostiles: tuple[HostileEmitterSpec, ...] = ()
        self._last_hostiles_ns: int | None = None
        self._pending_sfx: list[tuple[str, float]] = []

        self._cur_gain = 0.0
        self._cur_tail_gain = 0.0
        self._cur_pan = 0.0
        self._cur_pitch = 1.0
        self._sfx_count = 0
        self._backend_hostiles_active = False

    def _ensure_backend(self) -> bool:
        with self._lock:
            if self._closed or self._backend_error is not None:
                return False
            if self._backend is not None:
                return True
            factory = self._backend_factory
            bank = self._sound_bank
        try:
            wavs = bank.all_wavs()
            backend = factory(wavs=wavs) if factory is not None else SynthizerCombatAudioBackend(wavs=wavs)
        except Exception as exc:
            with self._cond:
                self._backend_error = type(exc).__name__
                self._enabled = False
                self._cur_gain = 0.0
                self._pending_sfx.clear()
                self._cond.notify_all()
            return False
        discard = False
        with self._lock:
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
        self._thread = threading.Thread(target=self._audio_loop, name='elite-combat-audio', daemon=True)
        self._thread.start()

    def _context_allows_audio_locked(self) -> bool:
        if not self._enabled or self._docked or self._dashboard_open or not self._foreground:
            return False
        if self._gui_focus not in (None, 0):
            return False
        return True

    def _has_active_audio_locked(self, now_ns: int | None = None) -> bool:
        if self._cur_gain > 0.0 or self._backend_hostiles_active:
            return True
        if not self._context_allows_audio_locked():
            return False
        ts = time.monotonic_ns() if now_ns is None else now_ns
        cross_active = (
            self._crosshair.phase in ('crosshair', 'lock')
            and self._last_crosshair_ns is not None
            and (ts - self._last_crosshair_ns) <= STALE_TIMEOUT_NS
        )
        hostiles_active = (
            bool(self._hostiles)
            and self._last_hostiles_ns is not None
            and (ts - self._last_hostiles_ns) <= STALE_TIMEOUT_NS
        )
        return cross_active or hostiles_active or bool(self._pending_sfx)

    def _should_tick_locked(self) -> bool:
        if self._closed or self._stop.is_set() or self._backend_error is not None:
            return False
        return self._has_active_audio_locked()

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_enabled(self, enabled: bool) -> bool:
        want = bool(enabled)
        if not want:
            with self._cond:
                changed = (
                    self._enabled
                    or self._crosshair.phase != 'off'
                    or bool(self._hostiles)
                    or bool(self._pending_sfx)
                    or self._cur_gain != 0.0
                    or self._backend_hostiles_active
                )
                self._enabled = False
                self._crosshair = CrosshairState(phase='off')
                self._last_crosshair_ns = None
                self._hostiles = ()
                self._last_hostiles_ns = None
                self._pending_sfx.clear()
                self._cur_gain = 0.0
                self._cur_tail_gain = 0.0
                self._backend_hostiles_active = False
                if changed:
                    self._cond.notify_all()
            with self._backend_lock:
                with self._lock:
                    backend = (
                        self._backend
                        if (changed and not self._enabled and not self._closed and self._backend_error is None)
                        else None
                    )
                if backend is not None:
                    try:
                        backend.set_crosshair(pan=0.0, gain=0.0, pitch_bend=1.0)
                        backend.set_hostile_emitters(())
                    except Exception:
                        pass
            return False

        with self._lock:
            if self._closed or self._backend_error is not None:
                self._enabled = False
                return False
            need_sync = (not self._lazy_init) and (self._backend is None)

        if need_sync:
            with self._backend_lock:
                if not self._ensure_backend():
                    with self._lock:
                        self._enabled = False
                    return False

        with self._cond:
            if self._closed or self._backend_error is not None:
                self._enabled = False
                return False
            was_ticking = self._should_tick_locked()
            was_enabled = self._enabled
            self._enabled = True
            self._ensure_thread_locked()
            now_ticking = self._should_tick_locked()
            if (not was_ticking and now_ticking) or (not was_enabled and now_ticking):
                self._cond.notify_all()
            return True

    def update_context(
        self,
        *,
        docked: bool | None = None,
        gui_focus: int | None = None,
        dashboard_open: bool | None = None,
        foreground: bool | None = None,
    ) -> None:
        with self._cond:
            was_ticking = self._should_tick_locked()
            prev = (self._docked, self._gui_focus, self._dashboard_open, self._foreground)
            if docked is not None:
                self._docked = bool(docked)
            if gui_focus is not None or docked is not None:
                self._gui_focus = gui_focus
            if dashboard_open is not None:
                self._dashboard_open = bool(dashboard_open)
            if foreground is not None:
                self._foreground = bool(foreground)
            if not self._context_allows_audio_locked():
                self._pending_sfx.clear()
            changed = (self._docked, self._gui_focus, self._dashboard_open, self._foreground) != prev
            now_ticking = self._should_tick_locked()
            if (was_ticking != now_ticking) or (changed and now_ticking):
                self._cond.notify_all()

    def update_crosshair(self, state: CrosshairState | None) -> None:
        with self._cond:
            was_ticking = self._should_tick_locked()
            prev_phase = self._crosshair.phase
            if state is None or state.phase not in ('crosshair', 'lock'):
                self._crosshair = CrosshairState(phase='off')
                self._last_crosshair_ns = None
            else:
                self._crosshair = state
                self._last_crosshair_ns = time.monotonic_ns()
            now_ticking = self._should_tick_locked()
            if (was_ticking != now_ticking) or (now_ticking and prev_phase != self._crosshair.phase):
                self._cond.notify_all()

    def update_hostiles(self, emitters: Sequence[HostileEmitterSpec]) -> None:
        with self._cond:
            was_ticking = self._should_tick_locked()
            was_nonempty = bool(self._hostiles)
            self._hostiles = tuple(emitters[:MAX_HOSTILE_EMITTERS])
            self._last_hostiles_ns = time.monotonic_ns() if self._hostiles else None
            now_ticking = self._should_tick_locked()
            if (was_ticking != now_ticking) or (now_ticking and was_nonempty != bool(self._hostiles)):
                self._cond.notify_all()

    def play_sfx(self, key: str, *, gain: float = ONESHOT_DEFAULT_GAIN) -> bool:
        if key not in _SYNTH_TABLE:
            return False
        with self._cond:
            if not self._context_allows_audio_locked():
                return False
            if len(self._pending_sfx) < 8:
                self._pending_sfx.append((key, float(gain)))
            self._cond.notify_all()
            return True

    def step_once(self, *, dt_s: float | None = None) -> None:  # dt_s only served the old aiming beeps
        with self._backend_lock:
            with self._lock:
                if self._closed or self._backend_error is not None:
                    return
                if self._backend is None:
                    if not self._has_active_audio_locked():
                        return
                    need_init = True
                else:
                    need_init = False
            if need_init and not self._ensure_backend():
                return

            with self._lock:
                backend = self._backend
                if backend is None or self._closed or self._backend_error is not None:
                    return
                now_ns = time.monotonic_ns()

                can_play = self._context_allows_audio_locked()
                cross_stale = (
                    self._last_crosshair_ns is None
                    or (now_ns - self._last_crosshair_ns) > STALE_TIMEOUT_NS
                )
                cross = self._crosshair if (can_play and not cross_stale) else CrosshairState(phase='off')

                if cross.phase == 'lock':
                    target_gain = cross.gain
                    target_pan = cross.pan
                    target_pitch = 1.0
                else:
                    target_gain = 0.0
                    target_pan = self._cur_pan
                    target_pitch = 1.0

                alpha_gain = 0.78 if target_gain == 0.0 else 0.70
                self._cur_gain += (target_gain - self._cur_gain) * alpha_gain
                if target_gain == 0.0 and self._cur_gain < 0.005:
                    self._cur_gain = 0.0
                self._cur_pan += (target_pan - self._cur_pan) * 0.85
                tail_target = target_gain * LOCK_TAIL_NOTE_RATIO if cross.phase == 'lock' and cross.on_tail else 0.0
                self._cur_tail_gain += (tail_target - self._cur_tail_gain) * alpha_gain
                if self._cur_gain == 0.0 or (tail_target == 0.0 and self._cur_tail_gain < 0.005):
                    self._cur_tail_gain = 0.0  # the engine stops stepping once the tone is silent
                self._cur_pitch += (target_pitch - self._cur_pitch) * 0.80

                hostile_stale = (
                    self._last_hostiles_ns is None
                    or (now_ns - self._last_hostiles_ns) > STALE_TIMEOUT_NS
                )
                hostile_cmds: list[tuple[tuple[float, float, float], float, float]] = []
                if can_play and not hostile_stale and self._hostiles:
                    r = self._radius
                    for spec in self._hostiles:
                        vx, vy, vz = spec.vector
                        hostile_cmds.append(((vx * r, vy * r, vz * r), spec.gain, spec.pitch_bend))

                sfx_batch = list(self._pending_sfx) if can_play else []
                self._pending_sfx.clear()
                self._sfx_count += len(sfx_batch)
                self._backend_hostiles_active = bool(hostile_cmds)

                pan = self._cur_pan
                gain = self._cur_gain
                tail_gain = self._cur_tail_gain
                pitch = self._cur_pitch

            try:
                backend.set_crosshair(pan=pan, gain=gain, pitch_bend=pitch)
                if hasattr(backend, 'set_tail_note'):
                    backend.set_tail_note(pan=pan, gain=tail_gain)
                backend.set_hostile_emitters(hostile_cmds)
                for key, sgain in sfx_batch:
                    backend.play_oneshot(key, gain=sgain)
            except Exception as exc:
                with self._cond:
                    self._backend_error = type(exc).__name__
                    self._enabled = False
                    self._cur_gain = 0.0
                    self._backend_hostiles_active = False
                    self._pending_sfx.clear()
                    self._cond.notify_all()

    def _audio_loop(self) -> None:
        while True:
            with self._cond:
                while not self._stop.is_set() and not self._should_tick_locked():
                    self._cond.wait()
                if self._stop.is_set():
                    return
            self.step_once()
            with self._cond:
                if self._stop.is_set():
                    return
                if self._should_tick_locked():
                    self._cond.wait(1.0 / 60.0)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'backend_ready': self._backend is not None,
                'backend_error': self._backend_error,
                'phase': self._crosshair.phase,
                'locked': self._crosshair.locked,
                'elevation_zone': self._crosshair.elevation_zone,
                'pan': round(self._cur_pan, 3),
                'pitch_bend': round(self._cur_pitch, 3),
                'gain': round(self._cur_gain, 3),
                'hostile_count': len(self._hostiles),
                'sfx_count': self._sfx_count,
            }

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._enabled = False
            self._crosshair = CrosshairState(phase='off')
            self._hostiles = ()
            self._pending_sfx.clear()
            self._cur_gain = 0.0
            self._backend_hostiles_active = False
            self._stop.set()
            self._cond.notify_all()
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(1.0)
        with self._backend_lock:
            with self._lock:
                backend = self._backend
                self._backend = None
            if backend is not None:
                try:
                    backend.close()
                except Exception:
                    pass
