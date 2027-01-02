"""Opt-in, anonymized EDDN (Elite Dangerous Data Network) contributor.

Strictly disabled by default (``enabled=False``). When enabled by the player,
this module observes official Elite Dangerous Journal events and adjacent
station files (``Market.json``, ``Outfitting.json``, ``Shipyard.json``), scrubs
personal / Commander-specific / localized fields via :mod:`eddn_schemas`, and
uploads gzip-compressed JSON payloads asynchronously in a background daemon
thread so speech and flight latency are never affected.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import queue
import threading
import time
from typing import Any
import urllib.error
import urllib.request
import uuid

from elite_access.eddn_schemas import (
    ALLOWED_JOURNAL_EVENTS,
    DISALLOWED_FACTION_KEYS,
    DISALLOWED_JOURNAL_KEYS,
    EDDN_GATEWAY_URL,
    EDDN_SOFTWARE_NAME,
    EDDN_SOFTWARE_VERSION,
    SCHEMA_COMMODITY_V3,
    SCHEMA_JOURNAL_V1,
    SCHEMA_OUTFITTING_V2,
    SCHEMA_SHIPYARD_V2,
    anonymize_uploader_id,
    is_finite_star_pos,
    is_live_game_version,
    normalize_commodity_name,
    sanitize_commodity_message,
    sanitize_journal_message,
    sanitize_outfitting_message,
    sanitize_shipyard_message,
)

__all__ = [
    'ALLOWED_JOURNAL_EVENTS',
    'DISALLOWED_FACTION_KEYS',
    'DISALLOWED_JOURNAL_KEYS',
    'EDDN_GATEWAY_URL',
    'EDDN_SOFTWARE_NAME',
    'EDDN_SOFTWARE_VERSION',
    'EddnContributor',
    'SCHEMA_COMMODITY_V3',
    'SCHEMA_JOURNAL_V1',
    'SCHEMA_OUTFITTING_V2',
    'SCHEMA_SHIPYARD_V2',
    'UploadTransport',
    'anonymize_uploader_id',
    'is_live_game_version',
    'normalize_commodity_name',
]

_MAX_ADJACENT_JSON_BYTES = 4 * 1024 * 1024
_MAX_QUEUE_SIZE = 64
_MAX_DEDUP_CACHE = 128
_UPLOAD_TIMEOUT_S = 10.0
_BACKOFF_BASE_S = 30.0
_BACKOFF_MAX_S = 300.0
_MAX_NOTES = 64
_MAX_REPLY_CHARS = 300
_STATION_FILE_EVENTS = frozenset({'Market', 'Outfitting', 'Shipyard'})
# The only events that say where the ship is. CarrierLocation, StartJump and FSDTarget name other systems.
_PLACE_EVENTS = frozenset({'Location', 'FSDJump', 'CarrierJump'})

UploadTransport = Callable[[str, bytes, dict[str, str], float], int]


def _read_bounded_json(path: Path) -> dict[str, Any] | None:
    try:
        st = path.stat()
        if st.st_size <= 0 or st.st_size > _MAX_ADJACENT_JSON_BYTES:
            return None
        parsed = json.loads(path.read_text(encoding='utf-8-sig'))
        return parsed if isinstance(parsed, dict) else None
    except (OSError, ValueError):
        return None


def _default_upload_transport(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> int:
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return int(getattr(resp, 'status', 200))


class EddnContributor:
    """Asynchronous, strictly opt-in EDDN uploader with schema scrubbing and fail-closed guards."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        journal_dir: Path | None = None,
        gateway_url: str = EDDN_GATEWAY_URL,
        software_name: str = EDDN_SOFTWARE_NAME,
        software_version: str = EDDN_SOFTWARE_VERSION,
        transport: UploadTransport | None = None,
        timeout_s: float = _UPLOAD_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.RLock()
        self._enabled = bool(enabled)
        self._journal_dir: Path | None = Path(journal_dir) if journal_dir is not None else None
        self._gateway_url = str(gateway_url or EDDN_GATEWAY_URL).strip()
        self._software_name = str(software_name or EDDN_SOFTWARE_NAME).strip()
        self._software_version = str(software_version or EDDN_SOFTWARE_VERSION).strip()
        self._transport: UploadTransport = transport or _default_upload_transport
        self._timeout_s = float(timeout_s)
        self._clock = clock

        self._session_fallback_uploader = uuid.uuid4().hex
        self._uploader_id: str | None = None
        self._gameversion: str | None = None
        self._gamebuild: str | None = None
        self._horizons: bool | None = None
        self._odyssey: bool | None = None
        self._game_mode: str | None = None
        self._star_system: str | None = None
        self._star_pos: list[float] | None = None
        self._system_address: int | None = None

        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=_MAX_QUEUE_SIZE)
        self._dedup_order: deque[str] = deque()
        self._dedup_set: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._in_flight = 0
        self._idle_cond = threading.Condition(self._lock)
        self._closed = False
        self._backoff_until: float = 0.0
        self._consecutive_failures: int = 0

        self._sent_count = 0
        self._failed_count = 0
        self._dropped_count = 0
        self._last_error: str | None = None
        self._last_sent_at: str | None = None
        self._notes: deque[dict[str, Any]] = deque(maxlen=_MAX_NOTES)

        if self._enabled:
            if self._journal_dir is not None:
                self.seed_from_journal_dir(self._journal_dir)
            self._ensure_thread_locked()

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_journal_dir(self, journal_dir: Path | None) -> None:
        with self._lock:
            self._journal_dir = Path(journal_dir) if journal_dir is not None else None
            should_seed = self._enabled and self._journal_dir is not None and not self._closed
            jdir = self._journal_dir
        if should_seed and jdir is not None:
            self.seed_from_journal_dir(jdir)

    def set_enabled(self, enabled: bool) -> bool:
        new_val = bool(enabled)
        should_seed_dir: Path | None = None
        thread_to_join: threading.Thread | None = None
        with self._lock:
            if self._closed:
                self._enabled = False
                return False
            self._enabled = new_val
            if new_val:
                if self._journal_dir is not None and self._gameversion is None:
                    should_seed_dir = self._journal_dir
                self._ensure_thread_locked()
            else:
                self._drain_queue_locked()
                self._stop.set()
                try:
                    self._queue.put_nowait(None)
                except queue.Full:
                    pass
                thread_to_join = self._thread
                self._thread = None
        if thread_to_join is not None and thread_to_join.is_alive() and threading.current_thread() is not thread_to_join:
            thread_to_join.join(timeout=1.5)
        if should_seed_dir is not None:
            self.seed_from_journal_dir(should_seed_dir)
        return new_val

    def seed_from_journal_dir(self, journal_dir: Path) -> None:
        """One-shot read of the latest Journal file to recover version/system context on mid-session attach."""
        try:
            candidates = sorted(
                Path(journal_dir).glob('Journal.*.log'),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        if not candidates:
            return
        latest = candidates[0]
        try:
            with latest.open('r', encoding='utf-8-sig', errors='replace') as fh:
                for line in fh:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        obj = json.loads(stripped)
                    except ValueError:
                        continue
                    if isinstance(obj, dict):
                        self._update_context(obj)
        except OSError:
            return

    def _update_context(self, payload: Mapping[str, Any]) -> None:
        ev = payload.get('event')
        with self._lock:
            if ev == 'Fileheader':
                gv = payload.get('gameversion')
                if isinstance(gv, str) and gv.strip():
                    self._gameversion = gv.strip()
                gb = payload.get('build')
                if isinstance(gb, str) and gb.strip():
                    self._gamebuild = gb  # EDDN wants it unchanged, with its trailing space
                # Odyssey means something else here than in LoadGame, so EDDN does not want it from here.
                # A long session goes on in a second file without a LoadGame, so the known flags stay.
            elif ev == 'Commander':
                ident = payload.get('FID') or payload.get('Name')
                hashed = anonymize_uploader_id(ident)
                if hashed:
                    self._uploader_id = hashed
            elif ev == 'LoadGame':
                ident = payload.get('FID') or payload.get('Commander')
                hashed = anonymize_uploader_id(ident)
                if hashed:
                    self._uploader_id = hashed
                gv = payload.get('gameversion')
                if isinstance(gv, str) and gv.strip():
                    self._gameversion = gv.strip()
                gb = payload.get('build')
                if isinstance(gb, str) and gb.strip():
                    self._gamebuild = gb
                horizons, odyssey = payload.get('Horizons'), payload.get('Odyssey')
                self._horizons = horizons if isinstance(horizons, bool) else None
                self._odyssey = odyssey if isinstance(odyssey, bool) else None
                gm = payload.get('GameMode')
                self._game_mode = gm.strip() if isinstance(gm, str) and gm.strip() else None
            elif ev == 'Shutdown':
                self._game_mode = None

            if ev in _PLACE_EVENTS:
                # Name, position and address change together, so that they never mix two systems.
                name, spos, saddr = (payload.get(key) for key in ('StarSystem', 'StarPos', 'SystemAddress'))
                self._star_system = name.strip() if isinstance(name, str) and name.strip() else None
                self._star_pos = [float(c) for c in spos] if is_finite_star_pos(spos) else None
                self._system_address = saddr if isinstance(saddr, int) and not isinstance(saddr, bool) else None

    def on_journal_event(self, payload: Mapping[str, Any] | None) -> bool:
        """Observe a live Journal event; returns True if an EDDN payload was enqueued."""
        if not isinstance(payload, Mapping):
            return False
        self._update_context(payload)
        with self._lock:
            if not self._enabled or self._closed:
                return False
            if self._game_mode == 'CQC':
                return False
            if not is_live_game_version(self._gameversion):
                return False
            ctx = (
                self._uploader_id or self._session_fallback_uploader,
                self._gameversion or '',
                self._gamebuild or '',
                self._horizons,
                self._odyssey,
                self._star_system,
                list(self._star_pos) if self._star_pos is not None else None,
                self._system_address,
                self._journal_dir,
            )

        uploader_id, gameversion, gamebuild, horizons, odyssey, star_system, star_pos, system_address, jdir = ctx
        ev_name = payload.get('event')

        schema_ref: str | None = None
        message: dict[str, Any] | None = None

        if ev_name in ALLOWED_JOURNAL_EVENTS:
            schema_ref = SCHEMA_JOURNAL_V1
            message = sanitize_journal_message(
                payload,
                star_system=star_system,
                star_pos=star_pos,
                system_address=system_address,
                horizons=horizons,
                odyssey=odyssey,
            )
        elif ev_name == 'Market' and jdir is not None:
            raw_market = _read_bounded_json(jdir / 'Market.json')
            if raw_market is not None and self._market_id_matches(payload, raw_market):
                schema_ref = SCHEMA_COMMODITY_V3
                message = sanitize_commodity_message(raw_market, horizons=horizons, odyssey=odyssey)
        elif ev_name == 'Outfitting' and jdir is not None:
            raw_out = _read_bounded_json(jdir / 'Outfitting.json')
            if raw_out is not None and self._market_id_matches(payload, raw_out):
                schema_ref = SCHEMA_OUTFITTING_V2
                message = sanitize_outfitting_message(raw_out, horizons=horizons, odyssey=odyssey)
        elif ev_name == 'Shipyard' and jdir is not None:
            raw_ship = _read_bounded_json(jdir / 'Shipyard.json')
            if raw_ship is not None and self._market_id_matches(payload, raw_ship):
                schema_ref = SCHEMA_SHIPYARD_V2
                message = sanitize_shipyard_message(raw_ship, horizons=horizons, odyssey=odyssey)

        if schema_ref is None or message is None:
            if ev_name in ALLOWED_JOURNAL_EVENTS or ev_name in _STATION_FILE_EVENTS:
                with self._lock:
                    self._notes.append({'event': ev_name, 'result': 'skipped'})
            return False

        header: dict[str, Any] = {
            'uploaderID': uploader_id,
            'softwareName': self._software_name,
            'softwareVersion': self._software_version,
            'gameversion': gameversion,
            'gamebuild': gamebuild,
        }

        envelope: dict[str, Any] = {
            '$schemaRef': schema_ref,
            'header': header,
            'message': message,
        }
        return self._enqueue(envelope)

    @staticmethod
    def _market_id_matches(event_payload: Mapping[str, Any], file_payload: Mapping[str, Any]) -> bool:
        ev_mid = event_payload.get('MarketID')
        file_mid = file_payload.get('MarketID')
        if isinstance(ev_mid, int) and not isinstance(ev_mid, bool):
            return isinstance(file_mid, int) and not isinstance(file_mid, bool) and ev_mid == file_mid
        return isinstance(file_mid, int) and not isinstance(file_mid, bool)

    def _enqueue(self, envelope: dict[str, Any]) -> bool:
        dedup_key = hashlib.sha256(
            json.dumps(
                {'$schemaRef': envelope['$schemaRef'], 'message': envelope['message']},
                sort_keys=True,
                separators=(',', ':'),
            ).encode('utf-8')
        ).hexdigest()
        with self._lock:
            if not self._enabled or self._closed:
                return False
            if dedup_key in self._dedup_set:
                return False
            self._dedup_set.add(dedup_key)
            self._dedup_order.append(dedup_key)
            while len(self._dedup_order) > _MAX_DEDUP_CACHE:
                oldest = self._dedup_order.popleft()
                self._dedup_set.discard(oldest)
            self._ensure_thread_locked()
            try:
                self._queue.put_nowait(envelope)
                return True
            except queue.Full:
                self._dropped_count += 1
                self._note_locked(envelope, 'dropped')
                return False

    def _note_locked(self, envelope: Mapping[str, Any], result: str, detail: str = '') -> None:
        message = envelope['message']
        schema = envelope['$schemaRef'].partition('/schemas/')[2]
        self._notes.append({
            'schema': schema,
            'event': message.get('event') or schema.partition('/')[0],
            'system': message.get('StarSystem') or message.get('systemName'),
            'result': result,
            **({'detail': detail} if detail else {}),
        })

    def drain_notes(self) -> list[dict[str, Any]]:
        """Return what became of each message since the last call, for the session log."""
        with self._lock:
            notes = list(self._notes)
            self._notes.clear()
        return notes

    def _ensure_thread_locked(self) -> None:
        if self._closed or not self._enabled:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name='elite-eddn-uploader',
            daemon=True,
        )
        self._thread.start()

    def _drain_queue_locked(self) -> None:
        while True:
            try:
                envelope = self._queue.get_nowait()
            except queue.Empty:
                break
            if envelope is not None:
                self._dropped_count += 1
                self._note_locked(envelope, 'dropped')

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                self._queue.task_done()
                break
            should_send = False
            with self._lock:
                if self._enabled and not self._closed:
                    now = self._clock()
                    if now < self._backoff_until:
                        self._dropped_count += 1
                        self._note_locked(item, 'dropped')
                    else:
                        self._in_flight += 1
                        should_send = True
            try:
                if should_send:
                    self._send_envelope(item)
            finally:
                if should_send:
                    with self._lock:
                        self._in_flight = max(0, self._in_flight - 1)
                        self._idle_cond.notify_all()
                self._queue.task_done()

    def _send_envelope(self, envelope: dict[str, Any]) -> None:
        raw_json = json.dumps(envelope, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        body = gzip.compress(raw_json)
        headers = {
            'Content-Type': 'application/json; charset=utf-8',
            'Content-Encoding': 'gzip',
            'User-Agent': f'{self._software_name}/{self._software_version}',
        }
        try:
            status_code = int(self._transport(self._gateway_url, body, headers, self._timeout_s))
            if 200 <= status_code < 300:
                with self._lock:
                    self._sent_count += 1
                    self._consecutive_failures = 0
                    self._backoff_until = 0.0
                    self._last_error = None
                    self._last_sent_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
                    self._note_locked(envelope, 'sent')
            else:
                self._record_failure(envelope, f'http_{status_code}', backoff=(status_code == 429 or status_code >= 500))
        except urllib.error.HTTPError as exc:
            code = getattr(exc, 'code', 0)
            try:
                # EDDN says in its reply which rule a message broke.
                detail = exc.read(_MAX_REPLY_CHARS).decode('utf-8', 'replace')
            except Exception:
                detail = ''
            self._record_failure(envelope, f'http_{code}', backoff=(code == 429 or code >= 500), detail=detail)
        except Exception as exc:
            self._record_failure(envelope, type(exc).__name__, backoff=True)

    def _record_failure(self, envelope: Mapping[str, Any], err: str, *, backoff: bool, detail: str = '') -> None:
        with self._lock:
            self._failed_count += 1
            self._last_error = err
            self._note_locked(envelope, err, detail)
            if backoff:
                self._consecutive_failures += 1
                delay = min(_BACKOFF_MAX_S, _BACKOFF_BASE_S * (2 ** min(self._consecutive_failures - 1, 4)))
                self._backoff_until = self._clock() + delay

    def flush(self, timeout_s: float = 2.0) -> bool:
        """Wait until all queued and in-flight envelopes are processed (helper for deterministic tests)."""
        deadline = time.monotonic() + max(0.05, float(timeout_s))
        while time.monotonic() < deadline:
            with self._lock:
                if self._queue.empty() and self._in_flight == 0:
                    return True
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                self._idle_cond.wait(timeout=min(0.02, rem))
        with self._lock:
            return self._queue.empty() and self._in_flight == 0

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'live_eligible': is_live_game_version(self._gameversion) and self._game_mode != 'CQC',
                'gameversion': self._gameversion,
                'sent': self._sent_count,
                'failed': self._failed_count,
                'dropped': self._dropped_count,
                'last_error': self._last_error,
                'last_sent_at': self._last_sent_at,
            }

    def close(self, timeout_s: float = 2.0) -> None:
        with self._lock:
            self._closed = True
            self._enabled = False
            self._drain_queue_locked()
            self._stop.set()
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
            thread = self._thread
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=timeout_s)
