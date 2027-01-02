"""Pure read-only manual station docking pad alignment monitor and audio beacon.

Translates live ``DockingPadSnapshot`` (from ``native.docking_bridge``) plus
official ``Status.json`` flags (landing gear, docked) and optional Scaleform
docking text/speed flags into concise bilingual (KO/EN) speech cues and a soft
stereo-panned Synthizer audio guidance beacon.

Coordinate sign convention (verified for manual pad alignment guidance):
- ``pad_x``: ``+pad_x`` = pad center is to the RIGHT (move right);
  ``-pad_x`` = pad center is to the LEFT (move left).
- ``pad_z``: ``+pad_z`` = pad center is FORWARD (move forward);
  ``-pad_z`` = pad center is BEHIND (move back).
- ``pad_y``: ``+pad_y`` = ship altitude above pad (descend).
- ``orient_error``: ``+orient_error`` = yaw right to align nose with pad;
  ``-orient_error`` = yaw left to align nose with pad.

Audio beacon design (matches ``HorizonAudioBeacon`` lock/context architecture):
- Seamless pure 262 Hz (C4) sine wave on Synthizer ``ScalarPannedSource``
  (distinct from 155 Hz 3D compass and 330 Hz artificial horizon).
- Stereo pan maps lateral offset ``pad_x`` toward pad center.
- Smooth pitch bend maps longitudinal offset ``pad_z`` (higher = move forward,
  lower = move back).
- Soft ascending triad chime (C5 -> G5 -> C6) plays once when ``is_aligned``
  becomes True, and guidance tone smoothly fades to silence when aligned/centered.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Any, Callable

from .combat_arbiter import format_landing_gear_status
from .i18n import pick, t
from .spatial_beacon import (
    SAMPLE_RATE,
    _encode_wav_mono,
    acquire_synthizer_context,
    release_synthizer_context,
)

# Alert priorities aligned with PlanetaryFlightMonitor / SpeechService.
INFO = 40
FOCUS = 55
WARNING = 70
CRITICAL = 80

# Deadbands preventing speech/audio chatter near pad center.
LATERAL_DEADBAND = 0.25
LONGITUDINAL_DEADBAND = 0.25
ALTITUDE_DEADBAND = 0.25
ORIENT_DEADBAND = 0.15

# Speech debounce intervals (seconds).
GEAR_REMINDER_COOLDOWN_S = 6.0
SPEED_WARN_COOLDOWN_S = 4.0
GUIDANCE_COOLDOWN_S = 2.2
ALIGNED_CHIME_COOLDOWN_S = 2.0

# Audio beacon tuning constants (C4 = 262 Hz, distinct from 155 Hz compass and 330 Hz horizon).
DOCKING_BASE_HZ = 262
DOCKING_MAX_GAIN = 0.34
DOCKING_CHIME_GAIN = 0.58
PAD_PAN_FULL_SCALE = 15.0
PAD_PITCH_FULL_SCALE = 15.0
STALE_TIMEOUT_NS = 2_500_000_000


def _finite_opt(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def _clean_text(raw: Any) -> str:
    if not isinstance(raw, str) or '\0' in raw:
        return ''
    cleaned = ' '.join(raw.split()).strip()
    if not cleaned or cleaned.startswith('$') or cleaned.startswith('&'):
        return ''
    return cleaned


def _fmt_offset(value: float) -> str:
    mag = abs(float(value))
    if mag >= 10.0:
        return str(int(round(mag)))
    if mag >= 1.0:
        return f'{mag:.1f}'.rstrip('0').rstrip('.')
    return f'{mag:.2f}'.rstrip('0').rstrip('.')


def format_pad_directional_cue(
    pad_x: float | None,
    pad_y: float | None,
    pad_z: float | None,
    orient_error: float | None = None,
    *,
    lateral_deadband: float = LATERAL_DEADBAND,
    longitudinal_deadband: float = LONGITUDINAL_DEADBAND,
    altitude_deadband: float = ALTITUDE_DEADBAND,
    orient_deadband: float = ORIENT_DEADBAND,
) -> str:
    """Format a concise KO/EN directional guidance string from pad offsets.

    Sign convention:
    - ``+pad_x`` -> move right / ``-pad_x`` -> move left
    - ``+pad_z`` -> move forward / ``-pad_z`` -> move back
    - ``+pad_y`` -> altitude above pad -> descend
    - ``+orient_error`` -> yaw right / ``-orient_error`` -> yaw left
    """
    px = _finite_opt(pad_x)
    py = _finite_opt(pad_y)
    pz = _finite_opt(pad_z)
    oe = _finite_opt(orient_error)

    parts: list[str] = []
    if px is not None and abs(px) > lateral_deadband:
        mag = _fmt_offset(px)
        if px > 0.0:
            parts.append(t('오른쪽 {mag}', 'Right {mag}', mag=mag))
        else:
            parts.append(t('왼쪽 {mag}', 'Left {mag}', mag=mag))

    if pz is not None and abs(pz) > longitudinal_deadband:
        mag = _fmt_offset(pz)
        if pz > 0.0:
            parts.append(t('앞 {mag}', 'Forward {mag}', mag=mag))
        else:
            parts.append(t('뒤 {mag}', 'Back {mag}', mag=mag))

    if oe is not None and abs(oe) > orient_deadband:
        if oe > 0.0:
            parts.append(pick('오른쪽으로 기수 회전', 'Yaw right'))
        else:
            parts.append(pick('왼쪽으로 기수 회전', 'Yaw left'))

    if py is not None and py > altitude_deadband:
        mag = _fmt_offset(py)
        if not parts:
            parts.append(pick('중앙 정렬', 'Centered'))
        parts.append(t('하강 {mag}', 'Descend {mag}', mag=mag))

    return ', '.join(parts)


@dataclass(frozen=True)
class DockingCueResult:
    """Output of a single ``ManualDockingMonitor.update`` tick."""

    alerts: tuple[tuple[str, int, str], ...] = ()
    aligned_chime: bool = False
    pad_active: bool = False


class ManualDockingMonitor:
    """Stateful debounced speech monitor for manual station pad alignment."""

    def __init__(
        self,
        *,
        gear_cooldown_s: float = GEAR_REMINDER_COOLDOWN_S,
        speed_cooldown_s: float = SPEED_WARN_COOLDOWN_S,
        guidance_cooldown_s: float = GUIDANCE_COOLDOWN_S,
    ) -> None:
        self._gear_cooldown_s = max(0.5, float(gear_cooldown_s))
        self._speed_cooldown_s = max(0.5, float(speed_cooldown_s))
        self._guidance_cooldown_s = max(0.5, float(guidance_cooldown_s))
        self.reset()

    def reset(self) -> None:
        self._pad_active = False
        self._prev_aligned = False
        self._last_gear_warn_at = -999.0
        self._last_speed_warn_at = -999.0
        self._last_guidance_at = -999.0
        self._last_aligned_chime_at = -999.0

    def update(
        self,
        pad_snap: Any | None,
        *,
        docking_info_text: str | None = None,
        docking_speed_too_fast: bool | None = None,
        landing_gear: bool = False,
        docked: bool = False,
        pad_number: int | None = None,
        verbosity: str = 'normal',
        now_mono: float | None = None,
        docking_granted: bool | None = None,
    ) -> DockingCueResult:
        """Process one docking pad snapshot and emit debounced KO/EN speech alerts.

        ``docking_granted=False`` (no active Journal DockingGranted) suppresses all pad cues:
        the departure pad hologram stays visible during Undocked / auto-launch and must not be
        announced as a landing approach. ``None`` keeps the legacy ungated behavior.
        """
        # Reset cleanly upon docking (never duplicate Journal Docked announcement).
        if docked or docking_granted is False:
            self.reset()
            return DockingCueResult(alerts=(), aligned_chime=False, pad_active=False)

        if pad_snap is None:
            self.reset()
            return DockingCueResult(alerts=(), aligned_chime=False, pad_active=False)

        mode = getattr(pad_snap, 'mode', None)
        docked_native = bool(getattr(pad_snap, 'docked_native', False)) or mode == 3
        if docked_native:
            self.reset()
            return DockingCueResult(alerts=(), aligned_chime=False, pad_active=False)

        active = bool(getattr(pad_snap, 'active', False))
        if mode is not None:
            active = active and (mode == 2)
        if not active:
            self.reset()
            return DockingCueResult(alerts=(), aligned_chime=False, pad_active=False)

        now = time.monotonic() if now_mono is None else float(now_mono)
        alerts: list[tuple[str, int, str]] = []
        aligned_chime = False

        is_aligned = bool(getattr(pad_snap, 'is_aligned', False))
        pad_x = _finite_opt(getattr(pad_snap, 'pad_x', None))
        pad_y = _finite_opt(getattr(pad_snap, 'pad_y', None))
        pad_z = _finite_opt(getattr(pad_snap, 'pad_z', None))
        orient_error = _finite_opt(getattr(pad_snap, 'orient_error', None))
        clean_info = _clean_text(docking_info_text)
        valid_pad = pad_number if isinstance(pad_number, int) and pad_number > 0 else None

        # 1. Mode entering 2: pad alignment hologram activated.
        if not self._pad_active:
            self._pad_active = True
            self._prev_aligned = is_aligned
            self._last_guidance_at = now
            if valid_pad is not None:
                entry_msg = t(
                    '착륙 패드 {pad} 정렬 활성',
                    'Landing pad {pad} alignment active',
                    pad=valid_pad,
                )
            else:
                entry_msg = pick('착륙 패드 정렬 활성', 'Landing pad alignment active')

            if not landing_gear:
                self._last_gear_warn_at = now
                entry_msg += pick(
                    ', 랜딩 기어 수납 상태',
                    ', landing gear retracted',
                )
                alerts.append((entry_msg, WARNING, 'docking:pad_active'))
            else:
                alerts.append((entry_msg, FOCUS, 'docking:pad_active'))

            if is_aligned:
                aligned_chime = True
                self._last_aligned_chime_at = now
            return DockingCueResult(
                alerts=tuple(alerts),
                aligned_chime=aligned_chime,
                pad_active=True,
            )

        # 2. Periodic urgent reminder if landing gear is still retracted (every 6s).
        if not landing_gear and (now - self._last_gear_warn_at) >= self._gear_cooldown_s:
            self._last_gear_warn_at = now
            alerts.append((
                pick('랜딩 기어 수납 상태', 'Landing gear retracted'),
                WARNING,
                'docking:gear',
            ))

        # 3. Excessive approach speed warning (debounced 4s).
        if docking_speed_too_fast is True and (now - self._last_speed_warn_at) >= self._speed_cooldown_s:
            self._last_speed_warn_at = now
            alerts.append((
                pick('속도가 빠릅니다, 감속하세요', 'Speed too fast, slow down'),
                WARNING,
                'docking:speed',
            ))

        # 4. Aligned rising edge: False -> True triggers speech + confirmation chime.
        if is_aligned and not self._prev_aligned:
            self._prev_aligned = True
            self._last_guidance_at = now
            if (now - self._last_aligned_chime_at) >= ALIGNED_CHIME_COOLDOWN_S:
                aligned_chime = True
                self._last_aligned_chime_at = now
            if landing_gear:
                alerts.append((
                    pick('패드 정렬 완료, 천천히 하강하세요', 'Pad aligned, descend gently'),
                    FOCUS,
                    'docking:aligned',
                ))
            else:
                alerts.append((
                    pick('패드 정렬 완료, 랜딩 기어를 내리고 하강하세요', 'Pad aligned, deploy landing gear and descend'),
                    WARNING,
                    'docking:aligned',
                ))
        else:
            self._prev_aligned = is_aligned

        # 5. Debounced concise directional cues while aligning (skipped in quiet mode or when urgent alerts fire).
        if (verbosity != 'quiet'
                and not is_aligned
                and not alerts
                and (now - self._last_guidance_at) >= self._guidance_cooldown_s):
            cue = format_pad_directional_cue(pad_x, pad_y, pad_z, orient_error)
            if not cue and clean_info:
                cue = clean_info
            if cue:
                self._last_guidance_at = now
                alerts.append((cue, INFO, 'docking:guidance'))

        return DockingCueResult(
            alerts=tuple(alerts),
            aligned_chime=aligned_chime,
            pad_active=True,
        )

    @staticmethod
    def format_status_summary(
        pad_snap: Any | None = None,
        *,
        docking_info_text: str | None = None,
        docking_speed_text: str | None = None,
        landing_gear: bool = False,
        pad_number: int | None = None,
        bindings: Any = None,
        unread: bool = False,
    ) -> str:
        """Format on-demand ``Left Alt + L`` manual docking status readout (bilingual KO/EN)."""
        valid_pad = pad_number if isinstance(pad_number, int) and pad_number > 0 else None
        clean_info = _clean_text(docking_info_text)
        clean_speed = _clean_text(docking_speed_text)

        gear_str = format_landing_gear_status(landing_gear, bindings=bindings)

        if pad_snap is not None and (bool(getattr(pad_snap, 'docked_native', False)) or getattr(pad_snap, 'mode', None) == 3):
            if valid_pad is not None:
                return t('패드 {pad} 착륙 완료', 'Docked on pad {pad}', pad=valid_pad)
            return pick('착륙 완료', 'Docked')

        if pad_snap is not None and bool(getattr(pad_snap, 'active', False)):
            parts: list[str] = []
            if valid_pad is not None:
                parts.append(t('착륙 패드 {pad}', 'Landing pad {pad}', pad=valid_pad))
            else:
                parts.append(pick('착륙 패드 정렬', 'Landing pad alignment'))

            if bool(getattr(pad_snap, 'is_aligned', False)):
                parts.append(pick('정렬 완료, 천천히 하강하세요', 'Aligned, descend gently'))
            else:
                cue = format_pad_directional_cue(
                    getattr(pad_snap, 'pad_x', None),
                    getattr(pad_snap, 'pad_y', None),
                    getattr(pad_snap, 'pad_z', None),
                    getattr(pad_snap, 'orient_error', None),
                )
                parts.append(cue if cue else pick('중앙 정렬', 'Centered'))

            parts.append(gear_str)
            if clean_speed:
                parts.append(t('속도 {spd}', 'Speed {spd}', spd=clean_speed))
            if clean_info and clean_info not in parts:
                parts.append(clean_info)
            return ', '.join(parts)

        # Pad alignment hologram inactive
        parts = []
        if unread:
            if valid_pad is not None:
                parts.append(t('배정 패드 {pad}', 'Assigned pad {pad}', pad=valid_pad))
            parts.append(pick('착륙 패드 정렬을 지금 읽을 수 없음', "Landing pad alignment can't be read right now"))
        elif valid_pad is not None:
            parts.append(t('배정 패드 {pad}, 정렬 대기', 'Assigned pad {pad}, alignment inactive', pad=valid_pad))
        else:
            parts.append(pick('착륙 패드 정렬 비활성', 'Landing pad alignment inactive'))
        parts.append(gear_str)
        if clean_speed:
            parts.append(t('속도 {spd}', 'Speed {spd}', spd=clean_speed))
        if clean_info:
            parts.append(clean_info)
        return ', '.join(parts)


def synth_docking_sine_tone(
    base_hz: int = DOCKING_BASE_HZ,
    *,
    sample_rate: int = SAMPLE_RATE,
) -> bytes:
    """Synthesize a seamless 1.0s pure soft sine wave (exact integer cycle, zero click)."""
    n = sample_rate
    two_pi_f = 2.0 * math.pi * float(base_hz)
    samples = [math.sin(two_pi_f * (i / sample_rate)) for i in range(n)]
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.66)


def synth_pad_aligned_chime(*, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Synthesize a soft pure-sine ascending triad chime (C5 -> G5 -> C6) for pad alignment lock."""
    dur = 0.34
    n = int(sample_rate * dur)
    samples = [0.0] * n
    two_pi = 2.0 * math.pi
    notes = ((0.00, 0.11, 523.25), (0.09, 0.11, 783.99), (0.18, 0.15, 1046.50))
    for start_s, length_s, freq in notes:
        i0 = int(start_s * sample_rate)
        sn = int(length_s * sample_rate)
        att = max(1, int(0.012 * sample_rate))
        rel = max(1, int(0.055 * sample_rate))
        for j in range(sn):
            idx = i0 + j
            if idx >= n:
                break
            t_sec = j / sample_rate
            env = 1.0
            if j < att:
                env = 0.5 * (1.0 - math.cos(math.pi * j / att))
            elif j > sn - rel:
                env = 0.5 * (1.0 - math.cos(math.pi * (sn - j) / rel))
            samples[idx] += math.sin(two_pi * freq * t_sec) * env
    return _encode_wav_mono(samples, sample_rate=sample_rate, peak_target=0.72)


def compute_pad_lateral_pan(
    pad_x: float | None,
    *,
    deadband: float = LATERAL_DEADBAND,
    full_scale: float = PAD_PAN_FULL_SCALE,
) -> float:
    """Map lateral offset ``pad_x`` to stereo guidance pan (-1.0 left .. +1.0 right).

    ``+pad_x`` means pad center is to the right -> pan right (> 0.0).
    ``-pad_x`` means pad center is to the left -> pan left (< 0.0).
    """
    px = _finite_opt(pad_x)
    if px is None or abs(px) <= deadband:
        return 0.0
    direction = 1.0 if px > 0.0 else -1.0
    span = max(0.5, float(full_scale) - float(deadband))
    norm = min(1.0, (abs(px) - deadband) / span)
    pan_mag = 0.22 + 0.78 * (norm ** 0.70)
    return max(-1.0, min(1.0, direction * pan_mag))


def compute_pad_longitudinal_pitch(
    pad_z: float | None,
    *,
    deadband: float = LONGITUDINAL_DEADBAND,
    full_scale: float = PAD_PITCH_FULL_SCALE,
) -> float:
    """Map longitudinal offset ``pad_z`` to smooth pitch bend (0.68 .. 1.48).

    ``+pad_z`` (move forward toward pad center) -> higher pitch (> 1.0).
    ``-pad_z`` (move back toward pad center) -> lower pitch (< 1.0).
    """
    pz = _finite_opt(pad_z)
    if pz is None or abs(pz) <= deadband:
        return 1.0
    span = max(0.5, float(full_scale) - float(deadband))
    norm = min(1.0, (abs(pz) - deadband) / span)
    mag = norm ** 0.72
    if pz > 0.0:
        return min(1.48, 1.0 + mag * 0.48)
    return max(0.68, 1.0 - mag * 0.32)


class SynthizerDockingBackend:
    """Real-time Synthizer ScalarPannedSource backend for manual docking pad audio."""

    def __init__(self, *, sine_wav: bytes, chime_wav: bytes) -> None:
        sy, ctx = acquire_synthizer_context()
        self._sy = sy
        self._ctx = ctx
        self._closed = False
        self._chime_sources: list[tuple[float, Any, Any]] = []
        self._sine_buf = None
        self._chime_buf = None
        self._src = None
        self._gen = None
        try:
            self._sine_buf = sy.Buffer.from_encoded_data(sine_wav)
            self._chime_buf = sy.Buffer.from_encoded_data(chime_wav)

            self._src = sy.ScalarPannedSource(self._ctx, panning_scalar=0.0)
            self._src.gain.value = 0.0
            self._gen = sy.BufferGenerator(self._ctx)
            self._gen.buffer.value = self._sine_buf
            self._gen.looping.value = True
            self._src.add_generator(self._gen)
        except Exception:
            for obj in (self._gen, self._src, self._sine_buf, self._chime_buf):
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

    def play_aligned_chime(self) -> None:
        if self._closed:
            return
        self._reap_chimes()
        src = self._sy.ScalarPannedSource(self._ctx, panning_scalar=0.0)
        src.gain.value = DOCKING_CHIME_GAIN
        gen = self._sy.BufferGenerator(self._ctx)
        gen.buffer.value = self._chime_buf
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
        for obj in (self._gen, self._src, self._sine_buf, self._chime_buf):
            if obj is not None:
                try:
                    obj.dec_ref()
                except Exception:
                    pass
        release_synthizer_context()


class DockingAudioBeacon:
    """Thread-safe soft-sine stereo-panned manual docking pad alignment audio beacon."""

    def __init__(
        self,
        *,
        backend_factory: Callable[..., Any] | None = None,
        lateral_deadband: float = LATERAL_DEADBAND,
        longitudinal_deadband: float = LONGITUDINAL_DEADBAND,
        lazy_init: bool | None = None,
    ) -> None:
        self._backend_factory = backend_factory
        self._lazy_init = (backend_factory is None) if lazy_init is None else bool(lazy_init)
        self._lateral_deadband = float(lateral_deadband)
        self._longitudinal_deadband = float(longitudinal_deadband)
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

        self._enabled = False
        self._docked = False
        self._gui_focus: int | None = 0
        self._dashboard_open = False
        self._foreground = True

        self._pad_active = False
        self._pad_x: float | None = None
        self._pad_y: float | None = None
        self._pad_z: float | None = None
        self._is_aligned = False
        self._is_centered = False
        self._pending_chime = False
        self._last_sample_ns: int | None = None

        self._cur_pan = 0.0
        self._cur_gain = 0.0
        self._cur_pitch = 1.0
        self._chime_count = 0

    def _ensure_backend(self) -> bool:
        with self._lock:
            if self._closed or self._backend_error is not None:
                return False
            if self._backend is not None:
                return True
            sine_wav = self._sine_wav
            chime_wav = self._chime_wav
            factory = self._backend_factory
        try:
            if sine_wav is None:
                sine_wav = synth_docking_sine_tone()
            if chime_wav is None:
                chime_wav = synth_pad_aligned_chime()
            if factory is not None:
                backend = factory(sine_wav=sine_wav, chime_wav=chime_wav)
            else:
                backend = SynthizerDockingBackend(sine_wav=sine_wav, chime_wav=chime_wav)
        except Exception as exc:
            with self._cond:
                self._backend_error = type(exc).__name__
                self._enabled = False
                self._cur_gain = 0.0
                self._pending_chime = False
                self._cond.notify_all()
            return False
        discard = False
        with self._lock:
            self._sine_wav = sine_wav
            self._chime_wav = chime_wav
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
        self._thread = threading.Thread(target=self._audio_loop, name='elite-docking-beacon', daemon=True)
        self._thread.start()

    def _context_allows_locked(self) -> bool:
        return (
            not self._docked
            and not self._dashboard_open
            and self._foreground
            and self._gui_focus in (None, 0)
        )

    def _should_tick_locked(self) -> bool:
        if self._closed or self._stop.is_set() or self._backend_error is not None:
            return False
        if self._cur_gain > 0.0 or self._pending_chime:
            return True
        return self._enabled and self._pad_active and self._context_allows_locked()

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

    def update_context(
        self,
        *,
        docked: bool | None = None,
        gui_focus: int | None = None,
        dashboard_open: bool | None = None,
        foreground: bool | None = None,
    ) -> None:
        with self._cond:
            prev = (
                self._docked,
                self._gui_focus,
                self._dashboard_open,
                self._foreground,
            )
            if docked is not None:
                self._docked = bool(docked)
            if gui_focus is not None or docked is not None:
                self._gui_focus = gui_focus
            if dashboard_open is not None:
                self._dashboard_open = bool(dashboard_open)
            if foreground is not None:
                self._foreground = bool(foreground)
            changed = (
                self._docked,
                self._gui_focus,
                self._dashboard_open,
                self._foreground,
            ) != prev
            if not self._context_allows_locked():
                if self._pending_chime:
                    self._pending_chime = False
                    changed = True
            if changed:
                self._cond.notify_all()

    def update_pad(self, pad_snap: Any | None, *, now_ns: int | None = None) -> None:
        ts = time.monotonic_ns() if now_ns is None else int(now_ns)
        with self._cond:
            if (pad_snap is None
                    or bool(getattr(pad_snap, 'docked_native', False))
                    or not bool(getattr(pad_snap, 'active', False))):
                self._pad_active = False
                self._pad_x = None
                self._pad_y = None
                self._pad_z = None
                self._is_aligned = False
                self._is_centered = False
                self._pending_chime = False
                self._cond.notify_all()
                return

            px = _finite_opt(getattr(pad_snap, 'pad_x', None))
            py = _finite_opt(getattr(pad_snap, 'pad_y', None))
            pz = _finite_opt(getattr(pad_snap, 'pad_z', None))
            aligned = bool(getattr(pad_snap, 'is_aligned', False))

            prev_aligned = self._is_aligned
            self._pad_active = True
            self._pad_x = px
            self._pad_y = py
            self._pad_z = pz
            self._is_aligned = aligned
            self._last_sample_ns = ts

            lat_centered = px is None or abs(px) <= self._lateral_deadband
            lon_centered = pz is None or abs(pz) <= self._longitudinal_deadband
            self._is_centered = bool(aligned or (lat_centered and lon_centered))

            if aligned and not prev_aligned and self._enabled and self._context_allows_locked():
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
        can_sound = self._enabled and self._pad_active and fresh and self._context_allows_locked()
        if not can_sound:
            self._pending_chime = False
            return self._cur_pan, 0.0, self._cur_pitch, False

        fire_chime = False
        if self._pending_chime:
            self._pending_chime = False
            fire_chime = True

        if self._is_aligned or self._is_centered:
            return 0.0, 0.0, 1.0, fire_chime

        pan = compute_pad_lateral_pan(self._pad_x, deadband=self._lateral_deadband)
        pitch_bend = compute_pad_longitudinal_pitch(self._pad_z, deadband=self._longitudinal_deadband)
        return pan, DOCKING_MAX_GAIN, pitch_bend, fire_chime

    def step_once(self, *, now_ns: int | None = None) -> None:
        ts = time.monotonic_ns() if now_ns is None else int(now_ns)
        with self._backend_lock:
            with self._lock:
                need_init = (
                    self._backend is None
                    and self._backend_error is None
                    and not self._closed
                    and self._context_allows_locked()
                    and self._enabled
                    and self._pad_active
                )
            if need_init:
                self._ensure_backend()
            with self._lock:
                backend = self._backend
                if backend is None or self._closed or self._backend_error is not None:
                    return
                t_pan, t_gain, t_pitch, fire_chime = self._compute_targets_locked(ts)
                if t_gain == 0.0 and self._cur_gain < 0.01:
                    self._cur_gain = 0.0
                else:
                    g_alpha = 0.30 if t_gain > self._cur_gain else 0.24
                    self._cur_gain += (t_gain - self._cur_gain) * g_alpha
                self._cur_pan += (t_pan - self._cur_pan) * 0.28
                self._cur_pitch += (t_pitch - self._cur_pitch) * 0.24
                pan_out = self._cur_pan
                gain_out = self._cur_gain
                pitch_out = self._cur_pitch
                if fire_chime:
                    self._chime_count += 1
            try:
                backend.set_tone(pan_out, gain_out, pitch_out)
                if fire_chime:
                    backend.play_aligned_chime()
            except Exception as exc:
                with self._cond:
                    self._backend_error = type(exc).__name__
                    self._enabled = False
                    self._cur_gain = 0.0
                    self._pending_chime = False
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
                'pad_active': self._pad_active,
                'is_aligned': self._is_aligned,
                'is_centered': self._is_centered,
                'pad_x': self._pad_x,
                'pad_y': self._pad_y,
                'pad_z': self._pad_z,
                'pan': round(self._cur_pan, 3),
                'gain': round(self._cur_gain, 3),
                'pitch_bend': round(self._cur_pitch, 3),
                'chime_count': self._chime_count,
                'backend_error': self._backend_error,
            }

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._enabled = False
            self._pad_active = False
            self._pending_chime = False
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
