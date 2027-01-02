"""3D HRTF spatial audio compass beacon using Synthizer.

Guidance towards a navigation target:
- Short ticks positioned in 3D HRTF space (Synthizer PannerStrategy.HRTF, right-handed
  Z-up: +X right, +Y forward, +Z up). Which tick plays, and how fast, says whether the
  target is above, below, level or behind. ``beacon_ticks`` holds the rules and sounds.
- When the ship enters the aligned cone (in front & off_axis <= 6.5 deg), the ticks stop
  and a warm ascending two-tone chime (G4 -> D5) plays dead center once, with hysteresis
  exit at > 9.5 deg. In supercruise the limits are 4 and 5 deg, see ``SUPERCRUISE_ALIGN_ENTER_DEG``.
- Combat uses the same ticks. In weapon range they carry on until the target is in the
  firing cone, where ``combat_audio`` takes over with its steady lock tone. That tone gives
  the side, and only soft above and below ticks play under it.
- The real sound output has only the ticks and the chime. The old 155 Hz tone is left for stand-in
  backends in tests that cannot play ticks.
- In an SRV ``set_drive_cue`` replaces all of this. The beacon then asks only for left and right, with the
  sounds of ``srv.steer_sound``.
- Immediately silences on toggle off, no active target, docking, open panels,
  open '/' dashboard, foreground loss, or shutdown.
"""
from __future__ import annotations

import atexit
import math
import threading
import time
from typing import Any, Callable

from .srv.steer_sound import (
    CHOIR_GAIN, CHOIR_RATIOS, STANDING_SHARE, ChoirVoices, DriveCue, SteerPlanner, choir_levels, loudness, semitones,
)
from .beacon_ticks import LEVEL_DEG, LEVEL_HYSTERESIS_DEG, Tick, TickPlanner, TickVoices, synth_tick_wavs
from ._spatial_synth import (
    DEFAULT_BASE_HZ,
    DEFAULT_UPPER_AIR,
    SAMPLE_RATE,
    _elevation_pitch_bend,
    _encode_wav_mono,
    _enhance_near_center_vector,
    synth_ascending_two_tone,
    synth_thick_solid_tone,
)


DEFAULT_RADIUS = 2.0
ALIGN_ENTER_DEG = 6.5
ALIGN_EXIT_DEG = 9.5
# Supercruise Assist takes over only within about 5 degrees (18 starts measured on 24 and 25 December 2026), so in
# supercruise the beacon must not say "lined up" before that. 4 and 5 are our own choice, the game's value was not found.
# Combat still uses the wide limits above while a targeted ship is out of weapon range, and may need its own later.
SUPERCRUISE_ALIGN_ENTER_DEG = 4.0
SUPERCRUISE_ALIGN_EXIT_DEG = 5.0
# Cargo scoop: predicted miss / allowed miss at which a locked beacon starts sounding again.
SCOOP_PATH_EXIT_ERROR = 1.25
STALE_TIMEOUT_NS = 2_500_000_000
SOLID_MAX_GAIN = 0.68
CHIME_GAIN = 0.68
REAR_PULSE_PERIOD_S = 0.42
REAR_PULSE_ON_S = 0.14
REAR_PITCH_SCALE = 0.84
TICK_TIMER_MAX_S = 0.01
LOCK_TICK_GAIN = 0.5  # height ticks under the lock tone
CHOIR_FADE_S, CHOIR_GLIDE_S = 0.05, 0.06  # of the owner's sound page: how fast the choir comes, goes and changes its note
_NO_CHOIR = (0.0,) * len(CHOIR_RATIOS)


_SYNTHIZER_LOCK = threading.Lock()
_SYNTHIZER_REFS = 0
_SYNTHIZER_MOD: Any = None
_SYNTHIZER_ATEXIT_REGISTERED = False
_SYNTHIZER_CTX_REFS = 0
_SYNTHIZER_CTX: Any = None


def _shutdown_synthizer_at_exit() -> None:
    """Shut down Synthizer once at OS process exit (never mid-process)."""
    global _SYNTHIZER_MOD, _SYNTHIZER_CTX, _SYNTHIZER_CTX_REFS, _SYNTHIZER_REFS
    with _SYNTHIZER_LOCK:
        ctx = _SYNTHIZER_CTX
        _SYNTHIZER_CTX = None
        _SYNTHIZER_CTX_REFS = 0
        mod = _SYNTHIZER_MOD
        _SYNTHIZER_MOD = None
        _SYNTHIZER_REFS = 0
    if ctx is not None:
        try:
            ctx.dec_ref()
        except Exception:
            pass
    if mod is not None:
        try:
            mod.shutdown()
        except Exception:
            pass


def acquire_synthizer() -> Any:
    """Thread-safe process-global synthizer.initialize() (once per OS process).

    Synthizer C++ only permits a single ``initialize()`` / ``shutdown()`` cycle
    per process; calling ``shutdown()`` mid-process and later ``initialize()``
    again raises ``SynthizerError: Library has already been initialized in this
    process [1]`` (breaking reconnects/restarts in the persistent GUI launcher).
    """
    global _SYNTHIZER_REFS, _SYNTHIZER_MOD, _SYNTHIZER_ATEXIT_REGISTERED
    import synthizer as sy

    with _SYNTHIZER_LOCK:
        if _SYNTHIZER_MOD is None:
            try:
                sy.initialize()
            except Exception as exc:
                if 'already been initialized' not in str(exc).lower():
                    raise
            _SYNTHIZER_MOD = sy
            if not _SYNTHIZER_ATEXIT_REGISTERED:
                atexit.register(_shutdown_synthizer_at_exit)
                _SYNTHIZER_ATEXIT_REGISTERED = True
        _SYNTHIZER_REFS += 1
        return _SYNTHIZER_MOD


def release_synthizer() -> None:
    """Decrement active Synthizer reference count without mid-process shutdown."""
    global _SYNTHIZER_REFS
    with _SYNTHIZER_LOCK:
        if _SYNTHIZER_REFS <= 0:
            _SYNTHIZER_REFS = 0
            return
        _SYNTHIZER_REFS -= 1


def acquire_synthizer_context() -> tuple[Any, Any]:
    """Thread-safe ref-counted process-global single synthizer.Context().

    On Windows WASAPI, creating a second synthizer.Context() in the same process
    silences the first Context's output stream. Sharing one Context lets both
    Source3D (HRTF 3D compass) and ScalarPannedSource (stereo horizon beacon)
    mix cleanly onto a single OS audio stream without mutual interference.
    """
    global _SYNTHIZER_CTX_REFS, _SYNTHIZER_CTX
    sy = acquire_synthizer()
    init_err: BaseException | None = None
    with _SYNTHIZER_LOCK:
        if _SYNTHIZER_CTX is None:
            ctx = None
            try:
                ctx = sy.Context()
                ctx.default_panner_strategy.value = sy.PannerStrategy.HRTF
                ctx.position.value = (0.0, 0.0, 0.0)
                ctx.orientation.value = (0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
                _SYNTHIZER_CTX = ctx
            except BaseException as exc:
                if ctx is not None:
                    try:
                        ctx.dec_ref()
                    except Exception:
                        pass
                init_err = exc
        if init_err is None:
            _SYNTHIZER_CTX_REFS += 1
            return sy, _SYNTHIZER_CTX
    release_synthizer()
    raise init_err


def release_synthizer_context() -> None:
    """Release one reference to the shared synthizer.Context(), freeing when 0."""
    global _SYNTHIZER_CTX_REFS, _SYNTHIZER_CTX
    should_release_sy = False
    try:
        with _SYNTHIZER_LOCK:
            if _SYNTHIZER_CTX_REFS <= 0:
                _SYNTHIZER_CTX_REFS = 0
                return
            _SYNTHIZER_CTX_REFS -= 1
            should_release_sy = True
            if _SYNTHIZER_CTX_REFS == 0 and _SYNTHIZER_CTX is not None:
                ctx_to_free = _SYNTHIZER_CTX
                try:
                    ctx_to_free.dec_ref()
                except Exception:
                    pass
                finally:
                    _SYNTHIZER_CTX = None
    finally:
        if should_release_sy:
            release_synthizer()


class SynthizerHrtfBackend:
    """Real-time Synthizer HRTF audio backend for the 3D compass beacon."""

    def __init__(self, *, chime_wav: bytes) -> None:
        sy, ctx = acquire_synthizer_context()
        self._sy = sy
        self._ctx = ctx
        self._closed = False
        self._chime_sources: list[tuple[float, Any, Any]] = []
        self._chime_buf = None
        self._ticks: TickVoices | None = None
        self._choir = ChoirVoices(sy, ctx)
        try:
            self._chime_buf = sy.Buffer.from_encoded_data(chime_wav)
        except Exception:
            release_synthizer_context()
            raise

    def load_ticks(self, wavs: dict[str, tuple[bytes, ...]]) -> None:
        self._ticks = TickVoices(self._sy, self._ctx, wavs)

    def play_tick(self, tick: Tick, duck_scale: float = 1.0, pitch: float = 1.0) -> None:
        if not self._closed and self._ticks is not None:
            self._ticks.play(tick, duck_scale, pitch)

    def set_choir(self, position: tuple[float, float, float], levels: tuple[float, ...], pitch: float, gain: float) -> None:
        if not self._closed:
            self._choir.update(position, levels, pitch, gain)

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

    def set_solid(self, position: tuple[float, float, float], gain: float, pitch_bend: float) -> None:
        """Move the ticks. The loudness and pitch belong to the old tone, which this output does not have."""
        if self._closed:
            return
        self._reap_chimes()
        if self._ticks is not None:
            self._ticks.move(position)

    def play_lock_chime(self) -> None:
        if self._closed:
            return
        self._reap_chimes()
        src = self._sy.Source3D(self._ctx, self._sy.PannerStrategy.HRTF)
        src.position.value = (0.0, DEFAULT_RADIUS, 0.0)
        src.gain.value = CHIME_GAIN
        gen = self._sy.BufferGenerator(self._ctx)
        gen.buffer.value = self._chime_buf
        src.add_generator(gen)
        self._chime_sources.append((time.monotonic() + 0.65, src, gen))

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
        if self._ticks is not None:
            self._ticks.close()
        self._choir.close()
        try:
            self._chime_buf.dec_ref()
        except Exception:
            pass
        release_synthizer_context()


class SpatialCompassBeacon:
    """Thread-safe 3D HRTF compass beacon controller with hysteresis & 60 Hz smoothing."""

    def __init__(
        self,
        *,
        backend_factory: Callable[..., Any] | None = None,
        radius: float = DEFAULT_RADIUS,
        align_enter_deg: float = ALIGN_ENTER_DEG,
        align_exit_deg: float = ALIGN_EXIT_DEG,
        lazy_init: bool | None = None,
    ) -> None:
        self._backend_factory = backend_factory
        self._lazy_init = (backend_factory is None) if lazy_init is None else bool(lazy_init)
        self._radius = float(radius)
        self._align_enter_deg = float(align_enter_deg)
        self._align_exit_deg = float(align_exit_deg)
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        # Lock order invariant: acquire _backend_lock BEFORE _lock, never _lock -> _backend_lock.
        self._backend_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._backend: Any = None
        self._backend_error: str | None = None
        self._closed = False
        self._solid_wav: bytes | None = None
        self._chime_wav: bytes | None = None

        self._enabled = False
        self._docked = False
        self._gui_focus: int | None = 0
        self._dashboard_open = False
        self._foreground = True

        self._target_active = False
        self._target_in_front = True
        self._target_vec: tuple[float, float, float] = (0.0, 1.0, 0.0)
        self._target_el_deg = 0.0
        self._last_compass_ns: int | None = None
        self._locked_aligned = False
        self._pending_chime = False
        self._suppress_lock_chime = False
        self._target_duck_scale = 1.0
        self._combat_pursuit = False
        self._yield_to_crosshair = False
        self._aim_cone_deg: float | None = None
        self._precise = False
        self._phase_t0 = time.monotonic()
        self._target_off_deg = 180.0
        # Backends without play_tick keep the solid tone.
        self._ticks_supported = False
        self._ticks_active = False
        self._planner = TickPlanner()
        self._next_due = 0.0

        # Driving an SRV
        self._drive_cue: DriveCue | None = None
        self._drive_ns = 0
        self._steer = SteerPlanner()
        self._choir_gain = 0.0
        self._choir_pitch = 1.0
        self._choir_at = 0.0

        # Smoothed audio state
        self._cur_vec: tuple[float, float, float] = (0.0, 1.0, 0.0)
        self._cur_gain = 0.0
        self._cur_pitch = 1.0
        self._cur_duck_scale = 1.0
        self._chime_count = 0

    def _ensure_backend(self) -> bool:
        """Initialize WAV buffers and audio backend under _backend_lock (never while holding _lock)."""
        with self._lock:
            if self._closed or self._backend_error is not None:
                return False
            if self._backend is not None:
                return True
            solid_wav = self._solid_wav
            chime_wav = self._chime_wav
            factory = self._backend_factory
        backend = None
        try:
            if chime_wav is None:
                chime_wav = synth_ascending_two_tone()
            if factory is not None:
                if solid_wav is None:
                    solid_wav = synth_thick_solid_tone()
                backend = factory(solid_wav=solid_wav, chime_wav=chime_wav)
            else:
                backend = SynthizerHrtfBackend(chime_wav=chime_wav)
            ticks_supported = callable(getattr(backend, 'play_tick', None))
            if ticks_supported:
                backend.load_ticks(synth_tick_wavs())
        except Exception as exc:
            if backend is not None:
                try:
                    backend.close()
                except Exception:
                    pass
            with self._cond:
                self._backend_error = type(exc).__name__
                self._enabled = False
                self._cur_gain = 0.0
                self._locked_aligned = False
                self._pending_chime = False
                self._cond.notify_all()
            return False
        discard = False
        with self._lock:
            self._solid_wav = solid_wav
            self._chime_wav = chime_wav
            if self._closed:
                discard = True
            else:
                self._backend = backend
                self._ticks_supported = ticks_supported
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
        self._thread = threading.Thread(target=self._audio_loop, name='elite-spatial-beacon', daemon=True)
        self._thread.start()

    def _is_stale_locked(self, now_ns: int | None = None) -> bool:
        if self._last_compass_ns is None:
            return True
        ts = time.monotonic_ns() if now_ns is None else now_ns
        return (ts - self._last_compass_ns) > STALE_TIMEOUT_NS

    def _should_tick_locked(self) -> bool:
        if self._closed or self._stop.is_set() or self._backend_error is not None:
            return False
        if self._pending_chime or self._cur_gain > 0.0 or self._choir_gain > 0.0:
            return True
        if not self._enabled:
            return False
        if self._backend is None:
            return True
        if self._drive_cue is not None:
            return self._context_allows_audio_locked() and self._drive_is_fresh_locked()
        return (
            self._context_allows_audio_locked()
            and self._target_active
            and not self._is_stale_locked()
            and (not self._yield_to_crosshair or self._height_needs_ticks_locked())
        )

    def _drive_is_fresh_locked(self) -> bool:
        return self._drive_cue is not None and time.monotonic_ns() - self._drive_ns <= STALE_TIMEOUT_NS

    def _height_needs_ticks_locked(self) -> bool:
        return self._ticks_supported and abs(self._target_el_deg) > LEVEL_DEG - LEVEL_HYSTERESIS_DEG

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def guiding(self) -> bool:
        """Whether the beacon is on and has a target to point at."""
        with self._lock:
            if self._drive_cue is not None:
                return self._enabled and self._drive_is_fresh_locked()
            return self._enabled and self._target_active and not self._is_stale_locked()

    def set_enabled(self, enabled: bool) -> bool:
        """Enable or disable the 3D beacon.

        Returns True when enabled (with synchronous backend init when ``lazy_init=False``,
        or scheduled for background worker init when ``lazy_init=True`` where any init
        failure later clears ``enabled`` and populates ``status()['backend_error']``).
        """
        want = bool(enabled)
        if not want:
            with self._cond:
                changed = (
                    self._enabled
                    or self._locked_aligned
                    or self._pending_chime
                    or self._suppress_lock_chime
                    or self._target_duck_scale != 1.0
                    or self._cur_duck_scale != 1.0
                    or self._cur_gain != 0.0
                    or self._choir_gain != 0.0
                )
                self._enabled = False
                self._choir_gain = 0.0
                self._locked_aligned = False
                self._pending_chime = False
                self._suppress_lock_chime = False
                self._target_duck_scale = 1.0
                self._cur_duck_scale = 1.0
                self._cur_gain = 0.0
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
                        backend.set_solid((0.0, self._radius, 0.0), 0.0, 1.0)
                        if callable(getattr(backend, 'set_choir', None)):
                            backend.set_choir((0.0, self._radius, 0.0), _NO_CHOIR, 1.0, 0.0)
                    except Exception:
                        pass
            return False

        with self._lock:
            if self._closed or self._backend_error is not None:
                self._enabled = False
                return False
            need_sync_init = (not self._lazy_init) and (self._backend is None)

        if need_sync_init:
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
            self._locked_aligned = False
            self._pending_chime = False
            self._ensure_thread_locked()
            now_ticking = self._should_tick_locked()
            if (not was_ticking and now_ticking) or (not was_enabled and now_ticking):
                self._cond.notify_all()
            return True

    def toggle(self) -> bool:
        with self._lock:
            want = not self._enabled
        return self.set_enabled(want)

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
                self._locked_aligned = False
                self._pending_chime = False
            changed = (self._docked, self._gui_focus, self._dashboard_open, self._foreground) != prev
            now_ticking = self._should_tick_locked()
            if (was_ticking != now_ticking) or (changed and now_ticking):
                self._cond.notify_all()

    def _context_allows_audio_locked(self) -> bool:
        if not self._enabled or self._docked or self._dashboard_open or not self._foreground:
            return False
        if self._gui_focus not in (None, 0):
            return False
        return True

    def set_duck_scale(self, scale: float) -> None:
        """Smoothly duck the 3D guide beacon during collider soundscapes without ever cutting it off."""
        if not isinstance(scale, bool) and isinstance(scale, (int, float)) and math.isfinite(scale):
            clamped = max(0.25, min(1.0, float(scale)))
        else:
            clamped = 1.0
        with self._cond:
            if clamped != self._target_duck_scale:
                self._target_duck_scale = clamped
                if self._should_tick_locked():
                    self._cond.notify_all()

    def set_combat_state(
        self, *, pursuit: bool = False, yield_to_crosshair: bool = False, aim_cone_deg: float | None = None,
    ) -> None:
        """Tell the beacon what the fight needs from it.

        ``pursuit`` tracks faster but otherwise guides like navigation. ``aim_cone_deg`` is the
        firing cone while in weapon range: guidance then runs until the lock tone takes over,
        without the chime and silence of navigation. ``yield_to_crosshair`` means that tone is on,
        so only soft ticks for the height are left.
        """
        with self._cond:
            was_ticking = self._should_tick_locked()
            p = bool(pursuit)
            y = bool(yield_to_crosshair)
            changed = (
                (p != self._combat_pursuit) or (y != self._yield_to_crosshair) or (aim_cone_deg != self._aim_cone_deg)
            )
            self._combat_pursuit = p
            self._yield_to_crosshair = y
            self._aim_cone_deg = aim_cone_deg
            if self._aim_cone_deg is not None or self._yield_to_crosshair:
                self._locked_aligned = False
                self._pending_chime = False
            now_ticking = self._should_tick_locked()
            if (was_ticking != now_ticking) or (changed and now_ticking):
                self._cond.notify_all()

    @property
    def precise(self) -> bool:
        """Whether the narrow supercruise limits decide what counts as lined up."""
        with self._lock:
            return self._precise

    def set_precise(self, precise: bool) -> None:
        """Use the narrow supercruise limits from the next compass reading on, or the wide ones."""
        with self._lock:
            self._precise = bool(precise)

    def update_compass(self, snapshot, *, suppress_lock_chime: bool = False) -> None:
        """Feed a fresh CompassSnapshot from UIProvider (or None when unavailable)."""
        with self._cond:
            now_ns = time.monotonic_ns()
            was_ticking = self._should_tick_locked()
            was_chime = self._pending_chime
            if snapshot is None or not getattr(snapshot, 'active', False):
                changed = (
                    self._target_active
                    or self._locked_aligned
                    or self._pending_chime
                    or self._suppress_lock_chime
                )
                self._target_active = False
                self._locked_aligned = False
                self._pending_chime = False
                self._suppress_lock_chime = False
                now_ticking = self._should_tick_locked()
                if (was_ticking != now_ticking) or (changed and now_ticking):
                    self._cond.notify_all()
                return
            was_active = self._target_active
            self._target_active = True
            self._last_compass_ns = now_ns
            in_front = bool(getattr(snapshot, 'in_front', False))
            self._target_in_front = in_front
            vec = tuple(float(c) for c in snapshot.vector)
            self._target_vec = _enhance_near_center_vector((vec[0], vec[1], vec[2]), in_front)
            if not was_active:
                self._cur_vec = self._target_vec
            self._target_el_deg = float(getattr(snapshot, 'elevation_deg', 0.0))
            self._target_off_deg = float(getattr(snapshot, 'off_axis_deg', 180.0))
            self._suppress_lock_chime = bool(suppress_lock_chime)

            if self._aim_cone_deg is not None or self._yield_to_crosshair:
                # In weapon range only the lock tone may say "on target".
                self._locked_aligned = False
                self._pending_chime = False
                if self._aim_cone_deg is not None:
                    # Fixed weapons have a cone narrower than the level zone. Scale the height so
                    # "level" is only heard at a height that can bring the lock tone.
                    self._target_el_deg *= max(1.0, self._align_enter_deg / max(1.0, self._aim_cone_deg))
            else:
                off_deg = self._target_off_deg
                enter_deg, exit_deg = self._align_enter_deg, self._align_exit_deg
                if self._precise:
                    enter_deg, exit_deg = SUPERCRUISE_ALIGN_ENTER_DEG, SUPERCRUISE_ALIGN_EXIT_DEG
                    # Scale the ticks with the window. Otherwise they would say "level" at a height that is still too far off.
                    scale = self._align_enter_deg / enter_deg
                    self._target_el_deg *= scale
                    self._target_off_deg *= scale
                lined_up = in_front and off_deg <= enter_deg
                drifted = not in_front or off_deg > exit_deg
                path_error = getattr(snapshot, 'scoop_path_error', None)
                if path_error is not None:
                    # A small angle can still miss the scoop, so a canister is judged by the path.
                    lined_up = in_front and path_error <= 1.0
                    drifted = not in_front or path_error > SCOOP_PATH_EXIT_ERROR
                    # Scale the ticks the same way, so they say "level" only when the height is right.
                    scale = path_error * self._align_enter_deg / max(off_deg, 0.1)
                    self._target_el_deg *= scale
                    self._target_off_deg *= scale
                if self._suppress_lock_chime:
                    # While curving around a collider detour, keep guiding smoothly without
                    # firing the final-destination lock chime prematurely.
                    self._locked_aligned = False
                    self._pending_chime = False
                elif self._locked_aligned:
                    if drifted:
                        self._locked_aligned = False
                else:
                    if lined_up:
                        self._locked_aligned = True
                        if self._context_allows_audio_locked():
                            self._pending_chime = True

            now_ticking = self._should_tick_locked()
            if (was_ticking != now_ticking) or (not was_chime and self._pending_chime):
                self._cond.notify_all()

    def set_drive_cue(self, cue: DriveCue | None) -> None:
        """Guide a driver by this cue. None gives the beacon back to flight."""
        with self._cond:
            was_driving, was_ticking = self._drive_cue is not None, self._should_tick_locked()
            self._drive_cue, self._drive_ns = cue, time.monotonic_ns()
            if was_driving != (cue is not None):
                self._locked_aligned = self._pending_chime = False
                self._steer.reset()
                self._planner.reset()
            if was_ticking != self._should_tick_locked():
                self._cond.notify_all()

    def _drive_locked(self) -> tuple[tuple[float, float, float], Tick | None, float, float]:
        """One step of driving: where the sound is, the tick that is due, and its loudness and pitch."""
        cue = self._drive_cue
        self._locked_aligned = self._pending_chime = False
        self._cur_gain = 0.0
        heard = self._context_allows_audio_locked() and self._drive_is_fresh_locked()
        self._ticks_active = heard and self._ticks_supported
        if not heard:
            self._steer.reset()
        tick = self._steer.plan(time.perf_counter(), cue) if self._ticks_active else None
        self._next_due = self._steer.next_due
        off = abs(cue.azimuth_deg)
        # In front the sound goes further to the side than the destination, so that a small angle can be heard.
        side = math.radians(cue.azimuth_deg if off > 90.0 else math.copysign((off / 90.0) ** 0.72 * 90.0, cue.azimuth_deg))
        self._move_locked((math.sin(side), math.cos(side), 0.0), 0.42)
        note = semitones(cue.slope_deg)
        gain, pitch = (1.0, 1.0) if self._steer.zone in ('behind', 'above', 'below') else (loudness(note), 2.0 ** (note / 12.0))
        share = (1.0 if cue.moving else STANDING_SHARE) if heard and self._steer.zone == 'tone' else 0.0
        self._fade_choir_locked(share * loudness(note), pitch)
        return tuple(c * self._radius for c in self._cur_vec), tick, gain, pitch

    def _fade_choir_locked(self, wanted: float, pitch: float) -> None:
        now = time.perf_counter()
        passed, self._choir_at = min(0.1, now - self._choir_at), now
        if self._choir_gain == 0.0:
            self._choir_pitch = pitch
        self._choir_pitch += (pitch - self._choir_pitch) * (1.0 - math.exp(-passed / CHOIR_GLIDE_S))
        self._choir_gain += (wanted * CHOIR_GAIN - self._choir_gain) * (1.0 - math.exp(-passed / CHOIR_FADE_S))
        if wanted == 0.0 and self._choir_gain < 0.002:
            self._choir_gain = 0.0

    def _move_locked(self, to: tuple[float, float, float], share: float) -> None:
        """Bring the sound a part of the way to where it belongs."""
        x, y, z = (a + (b - a) * share for a, b in zip(self._cur_vec, to))
        size = math.sqrt(x * x + y * y + z * z)
        self._cur_vec = (x / size, y / size, z / size) if size > 1e-4 else (x, y, z)

    def _fly_locked(self) -> tuple[tuple[float, float, float], float, float, Tick | None, float, bool]:
        """One step of flight: where the sound is, loudness and pitch of the old tone, the tick with its loudness, and the chime."""
        play_chime = False
        tick: Tick | None = None
        stale = self._is_stale_locked()
        can_play = (
            self._context_allows_audio_locked()
            and self._target_active
            and not stale
            and (not self._yield_to_crosshair or self._height_needs_ticks_locked())
        )
        tick_gain = LOCK_TICK_GAIN if self._yield_to_crosshair else 1.0
        self._ticks_active = can_play and self._ticks_supported and not self._locked_aligned
        if not self._ticks_active:
            self._planner.reset()
        if not can_play:
            target_gain = 0.0
            self._pending_chime = False
        elif self._locked_aligned:
            target_gain = 0.0
            if self._pending_chime:
                play_chime = True
                self._pending_chime = False
                self._chime_count += 1
        elif self._ticks_active:
            target_gain = 0.0
            tick = self._planner.plan(
                time.perf_counter(),
                elevation_deg=self._target_el_deg,
                in_front=self._target_in_front,
                hold=self._suppress_lock_chime and self._target_off_deg <= self._align_enter_deg,
                height_only=self._yield_to_crosshair,
            )
        else:
            if self._target_in_front:
                target_gain = SOLID_MAX_GAIN * self._cur_duck_scale
            else:
                # Unmistakable steady single-pulse with full silence gaps when target is behind.
                phase = (time.monotonic() - self._phase_t0) % REAR_PULSE_PERIOD_S
                target_gain = (SOLID_MAX_GAIN * 0.92 * self._cur_duck_scale) if phase < REAR_PULSE_ON_S else 0.0

        # Smooth 3D position interpolation (snappier in combat pursuit to cut overshoot lag)
        alpha_pos = 0.72 if self._combat_pursuit else 0.42
        self._move_locked(self._target_vec, alpha_pos)

        if not self._target_in_front and can_play and not self._locked_aligned:
            alpha_gain = 0.68 if target_gain == 0.0 else 0.55
        else:
            alpha_gain = 0.45 if target_gain == 0.0 else 0.30
        self._cur_gain += (target_gain - self._cur_gain) * alpha_gain
        if target_gain == 0.0 and self._cur_gain < 0.008:
            self._cur_gain = 0.0

        target_pitch = _elevation_pitch_bend(self._target_el_deg)
        if not self._target_in_front:
            if self._combat_pursuit:
                # Preserve clear up/down pitch contrast behind the ship so the pilot knows
                # immediately whether Pitch Up (K) or Pitch Down (I) flips faster.
                target_pitch = max(0.65, min(1.42, target_pitch * 0.92))
            else:
                target_pitch = max(0.65, target_pitch * REAR_PITCH_SCALE)
        alpha_pitch = 0.55 if self._combat_pursuit else 0.30
        self._cur_pitch += (target_pitch - self._cur_pitch) * alpha_pitch

        self._next_due = self._planner.next_due
        return tuple(c * self._radius for c in self._cur_vec), self._cur_gain, self._cur_pitch, tick, tick_gain, play_chime

    def step_once(self) -> None:
        """Advance smoothing & backend audio by one tick (also callable directly in tests)."""
        with self._backend_lock:
            with self._lock:
                need_init = (
                    self._backend is None
                    and self._enabled
                    and not self._closed
                    and self._backend_error is None
                )
            if need_init and not self._ensure_backend():
                return

            with self._lock:
                backend = self._backend
                if backend is None or self._closed or self._backend_error is not None:
                    return
                duck_alpha = 0.25 if self._target_duck_scale < self._cur_duck_scale else 0.14
                self._cur_duck_scale += (self._target_duck_scale - self._cur_duck_scale) * duck_alpha
                if abs(self._target_duck_scale - self._cur_duck_scale) < 0.005:
                    self._cur_duck_scale = self._target_duck_scale
                choir_was = self._choir_gain
                if self._drive_cue is not None:
                    pos, tick, tick_gain, tick_pitch = self._drive_locked()
                    gain, pitch, play_chime = 0.0, 1.0, False
                else:
                    pos, gain, pitch, tick, tick_gain, play_chime = self._fly_locked()
                    tick_pitch = 1.0
                    if choir_was > 0.0:
                        self._fade_choir_locked(0.0, self._choir_pitch)
                choir = (self._choir_pitch, self._choir_gain * self._cur_duck_scale) if choir_was > 0.0 or self._choir_gain > 0.0 else None

            try:
                backend.set_solid(pos, gain, pitch)
                if tick is not None and tick_pitch == 1.0:
                    backend.play_tick(tick, self._cur_duck_scale * tick_gain)
                elif tick is not None:
                    backend.play_tick(tick, self._cur_duck_scale * tick_gain, tick_pitch)
                if choir is not None and callable(getattr(backend, 'set_choir', None)):
                    backend.set_choir(pos, choir_levels(time.perf_counter()), *choir)
                if play_chime:
                    backend.play_lock_chime()
            except Exception as exc:
                with self._cond:
                    self._backend_error = type(exc).__name__
                    self._enabled = False
                    self._cur_gain = self._choir_gain = 0.0
                    self._locked_aligned = False
                    self._pending_chime = False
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
                if not self._should_tick_locked():
                    continue
                if not self._ticks_active:
                    self._cond.wait(1.0 / 60.0)
                    continue
                delay = self._next_due - time.perf_counter()
            # Condition waits are only accurate to about 16 ms on Windows, which makes fast
            # ticks uneven. time.sleep uses a high-resolution timer there.
            time.sleep(max(0.0005, min(TICK_TIMER_MAX_S, delay)))

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'backend_ready': self._backend is not None,
                'backend_error': self._backend_error,
                'target_active': self._target_active,
                'locked_aligned': self._locked_aligned,
                'combat_pursuit': self._combat_pursuit,
                'ticks_active': self._ticks_active,
                'yield_to_crosshair': self._yield_to_crosshair,
                'chime_count': self._chime_count,
                'gain': round(self._cur_gain, 3),
                'duck_scale': round(self._cur_duck_scale, 3),
                'detour_active': self._suppress_lock_chime,
                'vector': [round(c, 3) for c in self._cur_vec],
            }

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._enabled = False
            self._locked_aligned = False
            self._pending_chime = False
            self._cur_gain = 0.0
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
