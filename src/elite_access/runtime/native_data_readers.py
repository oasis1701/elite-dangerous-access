"""Native RAM readers backed by ShipStateHub and DataFlowHub (with hybrid Journal event passthrough)."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Callable
import uuid

from ..official_data import OfficialOrigin, OfficialSample


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _utc_iso(now_dt: datetime | None = None) -> str:
    dt = now_dt or datetime.now(timezone.utc)
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse_iso_dt(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def seed_clock_sync_from_official_dir(
    clock_sync: Any,
    journal_dir: Path | str | None,
    *,
    now_wall: datetime | None = None,
    max_file_age_s: float = 3600.0,
) -> bool:
    """One-shot read-only startup clock-offset calibration from Status.json or latest Journal log.

    Compares the Frontier UTC ``timestamp`` written inside ``Status.json`` (or the last
    non-header record of the newest ``Journal.*.log``) against that file's OS ``st_mtime_ns``
    (stamped by the local PC clock at write time) so ``OfficialClockSync`` is already
    calibrated before the first native RAM Status/Event sample is emitted. Never polled at runtime.
    """
    if clock_sync is None or journal_dir is None:
        return False
    observe_fn = getattr(clock_sync, 'observe_live_write', None)
    if not callable(observe_fn):
        return False
    jdir = Path(journal_dir)
    if not jdir.is_dir():
        return False
    now_dt = now_wall or datetime.now(timezone.utc)
    now_utc = now_dt.astimezone(timezone.utc) if now_dt.tzinfo is not None else now_dt.replace(tzinfo=timezone.utc)

    def _try_calibrate(ev_ts: datetime | None, mtime_ns: int) -> bool:
        if ev_ts is None or mtime_ns <= 0:
            return False
        mtime_utc = datetime.fromtimestamp(mtime_ns / 1_000_000_000, tz=timezone.utc)
        if abs((now_utc - mtime_utc).total_seconds()) > max_file_age_s:
            return False
        observe_fn(ev_ts, mtime_utc, mtime_lag_seconds=0.0)
        return bool(getattr(clock_sync, 'calibrated', True))

    # 1. Status.json (single atomic object written with Frontier UTC timestamp)
    status_path = jdir / 'Status.json'
    try:
        if status_path.is_file():
            st = status_path.stat()
            raw_text = status_path.read_text(encoding='utf-8', errors='replace').strip()
            if raw_text:
                obj = json.loads(raw_text)
                if isinstance(obj, dict) and _try_calibrate(_parse_iso_dt(obj.get('timestamp')), st.st_mtime_ns):
                    return True
    except (OSError, ValueError, TypeError):
        pass

    # 2. Fallback: last non-header/non-shutdown record of the newest Journal.*.log
    try:
        journals = sorted(
            (p for p in jdir.glob('Journal.*.log') if p.is_file()),
            key=lambda p: p.stat().st_mtime_ns,
            reverse=True,
        )
    except OSError:
        journals = []
    for jpath in journals[:2]:
        try:
            st = jpath.stat()
            with jpath.open('rb') as fh:
                size = st.st_size
                fh.seek(max(0, size - 8192))
                tail = fh.read().decode('utf-8', errors='replace')
            for line in reversed(tail.splitlines()):
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                # Only the actual final non-empty record matches st.st_mtime_ns; never walk
                # backward past Shutdown/Fileheader onto an older gameplay record.
                if not isinstance(obj, dict) or obj.get('event') in {'Fileheader', 'Shutdown'}:
                    break
                if _try_calibrate(_parse_iso_dt(obj.get('timestamp')), st.st_mtime_ns):
                    return True
                break
        except (OSError, ValueError, TypeError):
            continue
    return False


def is_transient_zero_status_dict(payload: dict[str, Any] | None) -> bool:
    """Defensive guard rejecting mid-spawn zeroed Status frames (InMainShip + Pips 0/0/0 + Fuel 0)."""
    if not isinstance(payload, dict):
        return True
    flags = payload.get('Flags')
    if type(flags) is not int:
        return False
    in_main_ship = bool(flags & (1 << 24))
    docked_or_landed = bool(flags & ((1 << 0) | (1 << 1)))
    if not in_main_ship or docked_or_landed:
        return False
    pips = payload.get('Pips')
    fuel = payload.get('Fuel')
    if not isinstance(pips, (list, tuple)) or list(pips) != [0, 0, 0]:
        return False
    if not isinstance(fuel, dict):
        return False
    fm = fuel.get('FuelMain', 0.0)
    fr = fuel.get('FuelReservoir', 0.0)
    try:
        return float(fm) <= 0.0 and float(fr) <= 0.0
    except (TypeError, ValueError):
        return False


def _make_native_sample(
    *,
    source: str,
    reader_run_id: str,
    executable_path: str,
    revision: int,
    payload: dict[str, Any],
    clock: Callable[[], datetime],
    monotonic_ns: Callable[[], int],
    continuity_reason: str,
) -> OfficialSample:
    started_ns = monotonic_ns()
    now_dt = clock()
    enriched = dict(payload)
    if not isinstance(enriched.get('timestamp'), str) or not enriched['timestamp']:
        enriched['timestamp'] = _utc_iso(now_dt)
    encoded = _canonical_json(enriched)
    digest = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
    completed_ns = max(started_ns, monotonic_ns())
    origin = OfficialOrigin(
        source=source,
        reader_run_id=reader_run_id,
        path=executable_path,
        device_id='0x0',
        file_id='0x0',
        identity_method='native_ram_hub',
        continuity_epoch=1,
        continuity_reason=continuity_reason,
        start_offset=max(0, revision - 1),
        end_offset=revision,
        raw_sha256=digest,
        canonical_payload_sha256=digest,
        read_started_monotonic_ns=started_ns,
        read_completed_monotonic_ns=completed_ns,
        read_completed_at=now_dt.isoformat(),
        revision=revision,
        writer_process_verified=False,
    )
    return OfficialSample(enriched, origin)


class NativeStatusFlowReader:
    """100% native RAM status reader fed by ShipStateHub / ExternalToolsDataStore (no Status.json)."""

    def __init__(
        self,
        status_provider: Callable[[], Any],
        *,
        executable_path: str | Path,
        clock_sync: Any = None,
        enrichment_provider: Callable[[], dict[str, Any] | None] | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic_ns: Callable[[], int] | None = None,
        heartbeat_interval_s: float = 2.0,
    ) -> None:
        self._status_provider = status_provider
        self._executable_path = str(Path(executable_path).resolve())
        self._clock_sync = clock_sync
        self._enrichment_provider = enrichment_provider
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic_ns = monotonic_ns or time.monotonic_ns
        self._reader_run_id = uuid.uuid4().hex
        self._revision = 0
        self._last_digest: str | None = None
        self._last_emit_ns: int | None = None
        self._last_source_ts_ns: int | None = None
        self._last_timestamp: datetime | None = None
        self._last_emitted_timestamp: datetime | None = None
        self._heartbeat_ns = max(0, int(float(heartbeat_interval_s) * 1_000_000_000))
        self._zero_frame_drops = 0

    @property
    def reader_run_id(self) -> str:
        return self._reader_run_id

    def set_clock_sync(self, clock_sync: Any) -> None:
        self._clock_sync = clock_sync

    def drain_diagnostics(self) -> list[dict[str, Any]]:
        return []

    def poll_samples(self) -> list[OfficialSample]:
        try:
            raw = self._status_provider()
        except Exception:
            return []
        source_ts_ns: int | None = None
        if isinstance(raw, tuple) and raw:
            if len(raw) >= 2 and type(raw[1]) is int:
                source_ts_ns = raw[1]
            raw = raw[0]
        if not isinstance(raw, dict):
            return []
        if is_transient_zero_status_dict(raw):
            self._zero_frame_drops += 1
            return []

        now_dt = self._clock()
        now_utc = (
            now_dt.astimezone(timezone.utc)
            if now_dt.tzinfo is not None
            else now_dt.replace(tzinfo=timezone.utc)
        )
        raw_offset = getattr(self._clock_sync, 'offset_seconds', 0.0)
        offset_s = float((raw_offset() if callable(raw_offset) else raw_offset) or 0.0)
        calibrated_sec = (now_utc + timedelta(seconds=offset_s)).replace(microsecond=0)
        stamp_sec = calibrated_sec
        if self._last_timestamp is not None and stamp_sec < self._last_timestamp:
            # Guard against late negative clock recalibration: clamping far ahead of the
            # calibrated game clock would exceed AccessibilityEngine's +2s future limit.
            if (self._last_timestamp - calibrated_sec).total_seconds() > 2.0:
                return []
            stamp_sec = self._last_timestamp

        floor = None
        floor_fn = getattr(self._clock_sync, 'status_floor', None)
        if callable(floor_fn):
            floor = floor_fn()
        if floor is not None and stamp_sec <= floor:
            # Defer without mutating _last_digest/_last_emit_ns so the first tick after
            # stamp_sec > floor re-emits immediately instead of waiting heartbeat_interval_s.
            return []
        floor_unacked = (
            floor is not None
            and (self._last_emitted_timestamp is None or self._last_emitted_timestamp <= floor)
        )

        body = dict(raw)
        body['event'] = 'Status'
        body.pop('timestamp', None)
        if callable(self._enrichment_provider):
            try:
                extra = self._enrichment_provider()
            except Exception:
                extra = None
            if isinstance(extra, dict):
                if 'Destination' not in body and isinstance(extra.get('Destination'), dict):
                    body['Destination'] = extra['Destination']
                if 'BodyName' not in body and isinstance(extra.get('BodyName'), str) and extra['BodyName'].strip():
                    body['BodyName'] = extra['BodyName'].strip()

        digest = hashlib.sha256(_canonical_json(body).encode('utf-8')).hexdigest()
        now_ns = self._monotonic_ns()
        if digest == self._last_digest:
            # Never re-stamp an unchanged cached status dict across status_floor or heartbeat
            # unless the native collector actually completed a newer read.
            if source_ts_ns is not None and self._last_source_ts_ns is not None and source_ts_ns <= self._last_source_ts_ns:
                return []
            if not floor_unacked and (
                self._heartbeat_ns <= 0
                or self._last_emit_ns is None
                or (now_ns - self._last_emit_ns) < self._heartbeat_ns
            ):
                return []

        self._last_digest = digest
        self._last_emit_ns = now_ns
        if source_ts_ns is not None:
            self._last_source_ts_ns = source_ts_ns
        self._last_timestamp = stamp_sec
        self._last_emitted_timestamp = stamp_sec
        self._revision += 1
        body['timestamp'] = _utc_iso(stamp_sec)
        sample = _make_native_sample(
            source='status',
            reader_run_id=self._reader_run_id,
            executable_path=self._executable_path,
            revision=self._revision,
            payload=body,
            clock=lambda dt=now_utc: dt,
            monotonic_ns=self._monotonic_ns,
            continuity_reason='native_status_manager',
        )
        return [sample]


class NativeEventFlowReader:
    """100% native RAM event reader fed by DataFlowHub state-delta events (no Journal.*.log)."""

    def __init__(
        self,
        drain_events: Callable[[], list[Any]],
        *,
        executable_path: str | Path,
        clock: Callable[[], datetime] | None = None,
        monotonic_ns: Callable[[], int] | None = None,
    ) -> None:
        self._drain_events = drain_events
        self._executable_path = str(Path(executable_path).resolve())
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic_ns = monotonic_ns or time.monotonic_ns
        self._reader_run_id = uuid.uuid4().hex
        self._revision = 0

    @property
    def reader_run_id(self) -> str:
        return self._reader_run_id

    def drain_diagnostics(self) -> list[dict[str, Any]]:
        return []

    def poll_samples(self, idle_checkpoint=None) -> list[OfficialSample]:
        del idle_checkpoint
        try:
            events = self._drain_events() or []
        except Exception:
            return []
        samples: list[OfficialSample] = []
        for ev in events:
            payload = getattr(ev, 'payload', None)
            kind = getattr(ev, 'kind', None)
            if not isinstance(payload, dict) or not isinstance(kind, str) or not kind:
                continue
            # Forward journal-compatible state transitions (Docked, Undocked, SupercruiseEntry/Exit,
            # Touchdown, Liftoff, StartJump, FSDJump, NavRoute, NavRouteClear) into the engine.
            event_name = payload.get('event')
            if not isinstance(event_name, str) or not event_name:
                continue
            self._revision += 1
            samples.append(_make_native_sample(
                source='journal',
                reader_run_id=self._reader_run_id,
                executable_path=self._executable_path,
                revision=self._revision,
                payload=payload,
                clock=self._clock,
                monotonic_ns=self._monotonic_ns,
                continuity_reason='native_data_flow_hub',
            ))
        return samples


class HybridEventFlowReader:
    """Composite 'journal' reader pairing live JournalTailer with DataFlowHub RAM snapshots.

    Preserves every real-time Journal event not yet synthesized natively (DockingGranted with
    LandingPad, DockingDenied/Cancelled/Timeout, Died, Resurrect, LoadGame, ShipTargeted,
    Interdicted, ReceiveText, HeatWarning, Music, StartJump StarClass, SupercruiseExit BodyType,
    etc.) while injecting silent always-on RAM snapshots (Loadout, Missions, and initial
    late-attach Location) from DataFlowHub under one monotonic reader_run_id/revision sequence.
    """

    _NATIVE_SNAPSHOT_EVENTS: frozenset[str] = frozenset({'Loadout', 'Missions', 'Location'})
    _JOURNAL_LOCATION_EVENTS: frozenset[str] = frozenset({'LoadGame', 'Location', 'FSDJump'})
    _JOURNAL_LOADOUT_RESET_EVENTS: frozenset[str] = frozenset({'LoadGame', 'Died', 'Resurrect', 'ShipyardSwap'})
    supports_idle_checkpoint: bool = True

    def __init__(
        self,
        journal_reader: Any,
        drain_native_events: Callable[[], list[Any]],
        *,
        executable_path: str | Path,
        clock_sync: Any = None,
        clock: Callable[[], datetime] | None = None,
        monotonic_ns: Callable[[], int] | None = None,
    ) -> None:
        self._journal_reader = journal_reader
        self._drain_native_events = drain_native_events
        self._executable_path = str(Path(executable_path).resolve())
        self._clock_sync = clock_sync
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic_ns = monotonic_ns or time.monotonic_ns
        self._reader_run_id = uuid.uuid4().hex
        self._revision = 0
        self._last_read_mono_ns = 0
        self._last_read_at: datetime | None = None
        self._last_event_time: datetime | None = None
        self._journal_location_seen = False
        self._journal_loadout_seen = False
        self._last_journal_hybrid_rev = 0
        self._pending_diagnostics: list[dict[str, Any]] = []

    @property
    def reader_run_id(self) -> str:
        return self._reader_run_id

    def set_clock_sync(self, clock_sync: Any) -> None:
        self._clock_sync = clock_sync
        setter = getattr(self._journal_reader, 'set_clock_sync', None)
        if callable(setter):
            setter(clock_sync)

    def drain_diagnostics(self) -> list[dict[str, Any]]:
        out = list(self._pending_diagnostics)
        self._pending_diagnostics.clear()
        return out

    def poll_samples(self, idle_checkpoint=None) -> list[OfficialSample]:
        try:
            raw_journal = self._journal_reader.poll_samples(idle_checkpoint=idle_checkpoint)
        except TypeError:
            raw_journal = self._journal_reader.poll_samples()
        except Exception:
            raw_journal = []
        try:
            raw_diags = self._journal_reader.drain_diagnostics() or []
        except Exception:
            raw_diags = []

        out: list[OfficialSample] = []
        jrev_to_hrev: dict[int, int] = {}
        prev_journal_hybrid_rev = self._last_journal_hybrid_rev
        for sample in raw_journal or []:
            self._revision += 1
            hrev = self._revision
            jrev_to_hrev[sample.origin.revision] = hrev
            self._last_journal_hybrid_rev = hrev

            start_ns = sample.origin.read_started_monotonic_ns
            comp_ns = max(sample.origin.read_completed_monotonic_ns, self._last_read_mono_ns)
            if start_ns > comp_ns:
                start_ns = comp_ns
            comp_dt = _parse_iso_dt(sample.origin.read_completed_at) or self._clock()
            if self._last_read_at is not None and comp_dt < self._last_read_at:
                comp_dt = self._last_read_at
            self._last_read_mono_ns = comp_ns
            self._last_read_at = comp_dt

            ev_dt = _parse_iso_dt(sample.payload.get('timestamp'))
            if ev_dt is not None and (self._last_event_time is None or ev_dt > self._last_event_time):
                self._last_event_time = ev_dt
            ev_name = sample.payload.get('event')
            if ev_name in self._JOURNAL_LOCATION_EVENTS:
                self._journal_location_seen = True
            if ev_name == 'Loadout':
                self._journal_loadout_seen = True
            elif ev_name in self._JOURNAL_LOADOUT_RESET_EVENTS:
                self._journal_loadout_seen = False

            origin = replace(
                sample.origin,
                reader_run_id=self._reader_run_id,
                revision=hrev,
                read_started_monotonic_ns=start_ns,
                read_completed_monotonic_ns=comp_ns,
                read_completed_at=comp_dt.isoformat(),
            )
            out.append(OfficialSample(sample.payload, origin))

        for diag in raw_diags:
            if not isinstance(diag, dict):
                continue
            orig_after = diag.get('after_revision', 0)
            if not isinstance(orig_after, int) or orig_after < 0:
                orig_after = 0
            if orig_after in jrev_to_hrev:
                mapped = jrev_to_hrev[orig_after]
            else:
                prior = [hrev for jrev, hrev in jrev_to_hrev.items() if jrev <= orig_after]
                if prior:
                    mapped = max(prior)
                elif orig_after > 0:
                    mapped = prev_journal_hybrid_rev
                else:
                    mapped = 0
            remapped = dict(diag)
            remapped['after_revision'] = mapped
            self._pending_diagnostics.append(remapped)

        try:
            native_events = self._drain_native_events() or []
        except Exception:
            native_events = []

        for ev in native_events:
            payload = getattr(ev, 'payload', None)
            if not isinstance(payload, dict):
                continue
            event_name = payload.get('event')
            if event_name not in self._NATIVE_SNAPSHOT_EVENTS:
                continue
            if event_name == 'Location' and self._journal_location_seen:
                continue
            if event_name == 'Loadout' and self._journal_loadout_seen:
                continue

            now_dt = self._clock()
            if self._last_read_at is not None and now_dt < self._last_read_at:
                now_dt = self._last_read_at
            raw_offset = getattr(self._clock_sync, 'offset_seconds', 0.0)
            offset_s = float((raw_offset() if callable(raw_offset) else raw_offset) or 0.0)
            # Reuse the latest recent Journal timestamp (or lag 2s behind live game clock, well
            # within AccessibilityEngine.max_age_seconds=5.0) so an in-flight Journal line from
            # the previous second is never rejected for official_timestamp_reversed.
            recent_cutoff = (now_dt + timedelta(seconds=offset_s - 3.0)).replace(microsecond=0)
            if self._last_event_time is not None and self._last_event_time >= recent_cutoff:
                target_ev_dt = self._last_event_time
            else:
                target_ev_dt = (now_dt + timedelta(seconds=offset_s - 2.0)).replace(microsecond=0)
                if self._last_event_time is not None and target_ev_dt < self._last_event_time:
                    target_ev_dt = self._last_event_time
            self._last_event_time = target_ev_dt
            if event_name == 'Location':
                obs_floor = getattr(self._clock_sync, 'observe_status_floor', None)
                if callable(obs_floor):
                    obs_floor(target_ev_dt)

            mono_ns = max(self._monotonic_ns(), self._last_read_mono_ns)
            self._last_read_mono_ns = mono_ns
            self._last_read_at = now_dt
            self._revision += 1
            enriched = dict(payload)
            enriched['timestamp'] = _utc_iso(target_ev_dt)
            out.append(_make_native_sample(
                source='journal',
                reader_run_id=self._reader_run_id,
                executable_path=self._executable_path,
                revision=self._revision,
                payload=enriched,
                clock=lambda dt=now_dt: dt,
                monotonic_ns=lambda ns=mono_ns: ns,
                continuity_reason='native_data_flow_hub',
            ))
        return out


@dataclass(frozen=True)
class _NativeCompanionSnapshot:
    payload: dict[str, Any]


class NativeCompanionFlowReader:
    """100% native RAM projection for Cargo, NavRoute, and ModulesInfo (zero disk JSON reads)."""

    def __init__(
        self,
        snapshot_provider: Callable[[], Any],
        *,
        kind: str,
    ) -> None:
        self._snapshot_provider = snapshot_provider
        self._kind = str(kind)
        self._last_digest: str | None = None
        self._latest: _NativeCompanionSnapshot | None = None

    def latest(self) -> _NativeCompanionSnapshot | None:
        return self._latest

    def poll_snapshot(self) -> _NativeCompanionSnapshot | None:
        try:
            snap = self._snapshot_provider()
        except Exception:
            return None
        if snap is None:
            if self._kind != 'Cargo' or self._latest is None:
                return None
            # There is no current reading. What the hold had before may be sold by now, so nobody may name it.
            payload = {**self._latest.payload, 'ListUnread': True}
        elif self._kind == 'Cargo':
            payload = snap.to_cargo_dict()
        elif self._kind == 'NavRoute':
            payload = snap.to_nav_route_dict()
        elif self._kind == 'ModulesInfo':
            payload = snap.to_modules_info_dict()
        else:
            return None
        digest = hashlib.sha256(_canonical_json(payload).encode('utf-8')).hexdigest()
        if digest == self._last_digest:
            return None
        self._last_digest = digest
        self._latest = _NativeCompanionSnapshot(payload=payload)
        return self._latest

    def poll(self) -> dict[str, Any] | None:
        snap = self.poll_snapshot()
        return snap.payload if snap is not None else None
