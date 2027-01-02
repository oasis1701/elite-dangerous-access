"""Serial bounded read protocol for the owned native research collector."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import io
import json
import math
from pathlib import Path
import queue
import subprocess
import threading
from typing import Callable

from .windows import process_identity, same_process


def integer(value, low=0, high=0x7FFFFFFFFFFF):
    if isinstance(value, bool):
        raise ValueError('정수 필드에 boolean을 사용할 수 없습니다.')
    result = int(value, 0) if isinstance(value, str) else int(value)
    if isinstance(value, float) or not low <= result <= high:
        raise ValueError('허용된 정수 범위를 벗어났습니다.')
    return result


_RAW_PACKET_LOG_CHARS = 16 * 1024  # At most 64 KiB of pending UTF-8 text.
_MAX_COLLECTOR_LINE_CHARS = 1048576  # Accommodates full 256 KiB read_batch hex payloads plus JSON envelope.
_PENDING_PACKET_ROWS = ('native_pending_sample', 'native_pending_module_sample',
                        'native_pending_object_snapshot', 'native_pending_batch_sample',
                        'native_pending_module_batch_sample')


class NativeReadError(RuntimeError):
    pass


def _reject_json_constant(value):
    raise ValueError(value)


class NativeReadSession:
    def __init__(self, binary: Path, game: dict, build_id: str, *, output: Path | None = None,
                 observer: Callable[[dict], None] | None = None, timeout: float = 10,
                 metrics: bool = True):
        self.binary, self.game, self.build_id = binary.resolve(strict=True), game, build_id
        if not math.isfinite(timeout) or not 0 < timeout <= 60:
            raise ValueError('collector timeout must be finite, positive and at most 60 seconds')
        if not isinstance(metrics, bool):
            raise TypeError('collector metrics flag must be a bool')
        self.output, self.observer, self.timeout, self.metrics = output, observer, timeout, metrics
        self.log = None
        self.errors = None
        self.child = None
        self.command_id = 0
        self.messages = queue.Queue()
        self.identity = None
        self.server_greeting = None
        self.lock = threading.Lock()
        self.closed = False
        self.connection_failed = False
        self._buffered_raw_chars = None

    def _pump(self):
        try:
            while True:
                line = self.child.stdout.readline(_MAX_COLLECTOR_LINE_CHARS + 1)
                if not line:
                    break
                if len(line) > _MAX_COLLECTOR_LINE_CHARS or not line.endswith('\n'):
                    self.messages.put(NativeReadError('collector_line_invalid'))
                    return
                self.messages.put(line)
        except (OSError, ValueError) as error:
            self.messages.put(error)
        finally:
            self.messages.put(None)

    def _flush_packet_log(self):
        if self.log is None:
            self._buffered_raw_chars = 0
            return
        try:
            self.log.flush()
        except (OSError, ValueError) as error:
            self.connection_failed = True
            raise NativeReadError('collector_raw_packet_log_flush_failed') from error
        self._buffered_raw_chars = 0

    @contextmanager
    def _buffer_pending_raw_log(self):
        """The product reader opts in for a single owned packet at a time."""
        if (self._buffered_raw_chars is not None or self.closed or self.connection_failed
                or getattr(self, 'packet_id', None) is not None):
            raise NativeReadError('collector_raw_packet_log_unavailable')
        self._buffered_raw_chars = 0
        try:
            yield
        except BaseException as error:
            if self._buffered_raw_chars:
                try:
                    self._flush_packet_log()
                except NativeReadError as log_error:
                    error.add_note(str(log_error))
            raise
        else:
            if self._buffered_raw_chars:
                self._flush_packet_log()
        finally:
            self._buffered_raw_chars = None

    def _write_buffered_packet_row(self, line):
        if self.log is None:
            return
        size = len(line)
        if self._buffered_raw_chars and self._buffered_raw_chars + size > _RAW_PACKET_LOG_CHARS:
            self._flush_packet_log()
        self._buffered_raw_chars += size
        try:
            if self.log.write(line) != size:
                raise OSError('collector_raw_packet_log_short_write')
        except (OSError, ValueError) as error:
            self.connection_failed = True
            raise NativeReadError('collector_raw_packet_log_write_failed') from error

    def _next(self):
        try:
            line = self.messages.get(timeout=self.timeout)
        except queue.Empty as error:
            self.connection_failed = True
            raise NativeReadError('collector_timeout') from error
        if line is None or isinstance(line, Exception):
            self.connection_failed = True
            raise NativeReadError('collector_connection_closed') from line if isinstance(line, Exception) else None
        buffered = self._buffered_raw_chars is not None
        if self.log is not None:
            if buffered:
                self._write_buffered_packet_row(line)
            else:
                self.log.write(line)
                self.log.flush()
        try:
            item = json.loads(line, parse_constant=_reject_json_constant)
            if not isinstance(item, dict) or item.get('schema') != 1 or item.get('source') != 'native' or not isinstance(item.get('payload'), dict):
                raise ValueError('invalid native record')
        except ValueError as error:
            self.connection_failed = True
            raise NativeReadError('collector_record_invalid') from error
        if buffered and (item.get('kind') not in _PENDING_PACKET_ROWS
                         or self._buffered_raw_chars >= _RAW_PACKET_LOG_CHARS):
            # The original end row and every earlier byte must be flushed
            # before the decoder, proof builder or caller can accept the end.
            self._flush_packet_log()
        if self.observer:
            self.observer(item)
        return item

    def __enter__(self):
        if self.closed or self.child is not None:
            raise NativeReadError('collector_session_already_used')
        if not same_process(self.game):
            raise NativeReadError('game_identity_changed')
        self.digest = hashlib.sha256(self.binary.read_bytes()).hexdigest()
        if self.output is not None:
            self.output.parent.mkdir(parents=True, exist_ok=True)
            self.log = self.output.open('w', encoding='utf-8', newline='\n')
            self.errors = self.output.with_suffix('.stderr.txt').open('wb')
            stderr_target = self.errors
        else:
            self.log = None
            self.errors = None
            stderr_target = subprocess.DEVNULL
        command = [str(self.binary), '--pid', str(self.game['pid']), '--expected-path', self.game['path'],
                   '--expected-sha256', self.build_id, '--expected-creation', str(self.game['creation']), '--serve']
        if self.metrics:
            command.append('--metrics')
        try:
            self.child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr_target,
                                          text=True, encoding='utf-8', errors='strict', bufsize=65536,
                                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if isinstance(self.child.stdin, io.TextIOWrapper):
                self.child.stdin.reconfigure(newline='\n', line_buffering=False)
            self.identity = process_identity(self.child.pid)
            self.reader_thread = threading.Thread(target=self._pump, daemon=True)
            self.reader_thread.start()
            first = self._next()
            payload = first['payload']
            if first.get('kind') == 'native_error' and payload.get('reason') == 'open_process_failed' and payload.get('win32_error') == 5 and same_process(self.game):
                raise NativeReadError('open_process_failed')  # access denied, as when only the game runs as administrator
            if (first.get('kind') != 'native_identity' or payload.get('pid') != self.game['pid'] or
                    str(payload.get('creation_filetime')) != str(self.game['creation']) or payload.get('image_sha256') != self.build_id):
                raise NativeReadError('collector_identity_mismatch')
            self.module_base = int(payload['module_base'], 0)
            ready = self._next()
            if ready.get('kind') != 'native_server_ready':
                raise NativeReadError('collector_not_ready')
            self.server_greeting = ready['payload']
            return self
        except Exception:
            self.close()
            raise

    def read(self, address: int, size: int, owner_slot: int, expected_owner: int, span: int) -> bytes:
        values = [integer(address, 1), integer(size, 1, 4096), integer(owner_slot, 1), integer(expected_owner, 1), integer(span, 1, 1048576)]
        if address < expected_owner or address + size > expected_owner + span:
            raise NativeReadError('outside_owner_span')
        with self.lock:
            if self.closed or self.child is None or self.child.poll() is not None:
                raise NativeReadError('collector_not_running')
            if self.connection_failed:
                raise NativeReadError('collector_connection_failed')
            self.command_id += 1
            try:
                self.child.stdin.write('read ' + ' '.join(map(str, values)) + '\n')
                self.child.stdin.flush()
            except (OSError, ValueError) as error:
                self.connection_failed = True
                raise NativeReadError('collector_write_failed') from error
            item = self._next()
            payload = item['payload']
            if payload.get('command_id') != self.command_id:
                self.connection_failed = True
                raise NativeReadError('collector_response_out_of_order')
            if item.get('kind') == 'native_error':
                self.connection_failed = payload.get('terminal') is True
                raise NativeReadError(payload.get('reason', 'native_error'))
            if (item.get('kind') != 'native_sample' or payload.get('pid') != self.game['pid'] or
                    str(payload.get('creation_filetime')) != str(self.game['creation']) or
                    payload.get('build_id') != self.build_id or int(payload.get('address', '0'), 0) != address or
                    payload.get('size') != size or payload.get('double_read_equal') is not True or
                    payload.get('owner_anchor_checked') is not True):
                self.connection_failed = True
                raise NativeReadError('collector_sample_mismatch')
            try:
                value = bytes.fromhex(payload['bytes_hex'])
            except (KeyError, ValueError, TypeError) as error:
                self.connection_failed = True
                raise NativeReadError('collector_bytes_invalid') from error
            if len(value) != size:
                self.connection_failed = True
                raise NativeReadError('collector_sample_incomplete')
            return value

    def close(self):
        self.closed = True
        child = self.child
        error = None
        try:
            if child is not None:
                if child.poll() is None:
                    try:
                        if child.stdin and not child.stdin.closed:
                            child.stdin.write('quit\n')
                            child.stdin.flush()
                        child.wait(timeout=3)
                    except (OSError, ValueError, subprocess.TimeoutExpired):
                        if child.poll() is None:
                            if not self.identity or not same_process(self.identity):
                                raise NativeReadError('collector_ownership_unconfirmed')
                            # Popen holds the originally created process handle.
                            # The PID check is evidence, never the kill target.
                            child.terminate()
                            try:
                                child.wait(timeout=3)
                            except subprocess.TimeoutExpired as cause:
                                raise NativeReadError('collector_termination_timeout') from cause
                if child.poll() is None:
                    raise NativeReadError('collector_still_running')
                reader = getattr(self, 'reader_thread', None)
                if reader:
                    reader.join(1)
                    if reader.is_alive():
                        raise NativeReadError('collector_reader_still_running')
                while not self.messages.empty():
                    message = self.messages.get_nowait()
                    if isinstance(message, str) and getattr(self, 'log', None) and not self.log.closed:
                        self.log.write(message)
                for pipe in (child.stdin, child.stdout):
                    if pipe and not pipe.closed:
                        pipe.close()
                self.child = None
        except Exception as caught:
            error = caught
            # Keep child/pipes for a retry. Closing stdout while _pump is
            # blocked inside readline can wait forever on its I/O lock.
        finally:
            for name in ('log', 'errors'):
                stream = getattr(self, name, None)
                if stream and not stream.closed:
                    stream.close()
        if error:
            raise error

    def __exit__(self, *_):
        self.close()
