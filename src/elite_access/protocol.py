"""Versioned observations and explicit, nullable UI state.

An envelope describes where data was collected; it does not authenticate its
source or prove that a native object is the focused control.
"""

from __future__ import annotations

import copy
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Mapping


SOURCES = frozenset({"journal", "status", "native", "visual", "fixture", "system", "input"})


class ProtocolError(ValueError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ProtocolError("timestamp must be a UTC ISO string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProtocolError("invalid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ProtocolError("timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def _text(value: Any, field: str, *, nullable: bool = False, limit: int = 4096) -> None:
    if nullable and value is None:
        return
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ProtocolError(f"{field} must be nonempty text, at most {limit} characters")
    if any(ord(char) < 32 and char not in "\n\t" for char in value):
        raise ProtocolError(f"{field} contains a control character")


@dataclass(frozen=True)
class Observation:
    build_id: str
    session_id: str
    seq: int
    observed_at: str
    source: str
    kind: str
    payload: dict[str, Any]
    schema: int = 1

    def __post_init__(self) -> None:
        if type(self.schema) is not int or self.schema != 1:
            raise ProtocolError("unsupported observation schema")
        _text(self.build_id, "build_id", limit=256)
        _text(self.session_id, "session_id", limit=256)
        _text(self.kind, "kind", limit=128)
        if type(self.seq) is not int or self.seq < 1:
            raise ProtocolError("seq must be a positive integer")
        parse_timestamp(self.observed_at)
        if not isinstance(self.source, str) or self.source not in SOURCES:
            raise ProtocolError("unknown observation source")
        if not isinstance(self.payload, dict):
            raise ProtocolError("payload must be an object")
        try:
            encoded = json.dumps(self.payload, ensure_ascii=False, allow_nan=False)
            if json.loads(encoded) != self.payload:
                raise ProtocolError("payload must use JSON object keys and values")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ProtocolError("payload must contain finite JSON values") from exc
        object.__setattr__(self, "payload", copy.deepcopy(self.payload))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Observation:
        required = {"schema", "build_id", "session_id", "seq", "observed_at", "source", "kind", "payload"}
        if not isinstance(value, Mapping) or set(value) != required:
            raise ProtocolError("observation envelope fields do not match schema 1")
        return cls(**dict(value))


@dataclass(frozen=True)
class SemanticState:
    screen_id: str | None = None
    control_id: str | None = None
    role: str | None = None
    label: str | None = None
    value: str | int | float | bool | None = None
    focused: bool | None = None
    selected: bool | None = None
    enabled: bool | None = None
    visible: bool | None = None
    position: int | None = None
    count: int | None = None
    generation: int | None = None
    source: str | None = None
    observed_at: str | None = None

    def __post_init__(self) -> None:
        for name in ("screen_id", "control_id", "role", "label"):
            _text(getattr(self, name), name, nullable=True)
        for name in ("focused", "selected", "enabled", "visible"):
            if getattr(self, name) is not None and type(getattr(self, name)) is not bool:
                raise ProtocolError(f"{name} must be boolean or null")
        for name in ("position", "count", "generation"):
            value = getattr(self, name)
            minimum = 0 if name == "generation" else 1
            if value is not None and (type(value) is not int or value < minimum):
                raise ProtocolError(f"{name} is outside its integer domain")
        if self.position is not None and self.count is not None and self.position > self.count:
            raise ProtocolError("position exceeds count")
        if self.value is not None and type(self.value) not in (str, int, float, bool):
            raise ProtocolError("value must be a JSON scalar or null")
        if isinstance(self.value, str):
            _text(self.value, "value")
        if isinstance(self.value, float) and not math.isfinite(self.value):
            raise ProtocolError("value must be finite")
        if self.source is not None and (not isinstance(self.source, str) or self.source not in SOURCES):
            raise ProtocolError("unknown semantic source")
        if self.observed_at is not None:
            parse_timestamp(self.observed_at)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> SemanticState:
        if not isinstance(value, Mapping):
            raise ProtocolError("semantic state must be an object")
        if set(value) - cls.__dataclass_fields__.keys():
            raise ProtocolError("unknown semantic state field")
        return cls(**dict(value))


@dataclass(frozen=True)
class SpeechLease:
    """Issuer-scoped delivery token; consistency checks, not authentication.

    current_menu is accepted only by its fixed host provider using an exact
    in-memory message/monotonic-lease pair, never by the native semantic engine.
    """

    build_id: str
    session_id: str
    epoch: int
    scope: str
    revision: int
    issued_at: str
    expires_at: str

    def __post_init__(self) -> None:
        _text(self.build_id, 'lease build_id', limit=256)
        _text(self.session_id, 'lease session_id', limit=256)
        if type(self.epoch) is not int or self.epoch < 1 or type(self.revision) is not int or self.revision < 0:
            raise ProtocolError('invalid speech lease revision')
        if not isinstance(self.scope, str) or self.scope not in {
            'session', 'status', 'journal', 'journal_event', 'native',
            'catalog', 'current_menu', 'dashboard', 'hud_query', 'flight_guidance',
        }:
            raise ProtocolError('unknown speech lease scope')
        if parse_timestamp(self.expires_at) < parse_timestamp(self.issued_at):
            raise ProtocolError('speech lease expires before issuance')

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> SpeechLease:
        if not isinstance(value, Mapping) or set(value) != cls.__dataclass_fields__.keys():
            raise ProtocolError('speech lease fields do not match')
        return cls(**dict(value))


FOLLOWS = ':follows'  # the end of the key of a menu line that adds to the one before and must not cut it off


@dataclass(frozen=True)
class SpeechMessage:
    text: str
    priority: int
    key: str
    live_eligible: bool = True
    lease: SpeechLease | None = None

    def __post_init__(self) -> None:
        _text(self.text, "speech text")
        _text(self.key, "speech key", limit=512)
        if type(self.priority) is not int or not 0 <= self.priority <= 100:
            raise ProtocolError("priority must be an integer from 0 to 100")
        if type(self.live_eligible) is not bool:
            raise ProtocolError("live_eligible must be boolean")
        if self.lease is not None:
            lease = self.lease
            if isinstance(lease, Mapping):
                lease = SpeechLease.from_dict(lease)
                object.__setattr__(self, 'lease', lease)
            if not isinstance(lease, SpeechLease):
                raise ProtocolError('speech lease must be a SpeechLease or null')
            SpeechLease.from_dict(asdict(lease))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
