"""Where the ship is heading, kept apart from the object the player has selected nearby.

The game holds both at once. After undocking with a route plotted, the station can stay the
selected target while the compass already points at the next star system.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
from typing import Any

from .enhanced_beacon.speech import clean_beacon_destination_name
from .i18n import pick, t

# A targeted body address holds the system address in its low 55 bits and the body number above them.
_SYSTEM_MASK = (1 << 55) - 1
_MAX_STATUS_BYTES = 65536


@dataclass(frozen=True)
class Destination:
    name: str
    other_system: bool = False
    distance_ly: float | None = None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ''


def _route_entries(nav_route: Any) -> list[dict]:
    route = nav_route.get('Route') if isinstance(nav_route, dict) else None
    return [e for e in route if isinstance(e, dict)] if isinstance(route, list) else []


def _light_years(a: dict | None, b: dict) -> float | None:
    try:
        distance = math.dist(a['StarPos'], b['StarPos'])
    except (KeyError, TypeError, ValueError):
        return None
    return distance if math.isfinite(distance) and distance > 0.0 else None


def _is_locked(nav_target: Any) -> bool:
    locked_id = getattr(nav_target, 'locked_target_id', None)
    return type(locked_id) is int and locked_id >= 0


def _is_cleared(nav_target: Any) -> bool:
    """True when game memory lists this system's targets and none of them is locked."""
    count = getattr(nav_target, 'system_target_count', 0)
    return (type(count) is int and count > 0 and not _is_locked(nav_target)
            and not _text(getattr(nav_target, 'target_name', '')))


def resolve_destination(
    nav_target: Any, status_destination: Any, nav_route: Any, current_system: str | None,
) -> Destination | None:
    """Name the locked destination, using the official files when game memory gives only its address."""
    if _is_cleared(nav_target):
        return None  # Status.json can still hold the destination that was just cleared.
    status = status_destination if isinstance(status_destination, dict) else {}
    name, system = '', None
    if _is_locked(nav_target):
        name = _text(getattr(nav_target, 'target_name', ''))
        address = getattr(nav_target, 'body_address', 0)
        if type(address) is int and address > 0:
            system = address & _SYSTEM_MASK
            if status.get('System') != system:
                status = {}  # Status.json has not caught up with the new destination yet.
    if not name:
        name = _text(status.get('Name_Localised')) or _text(status.get('Name'))
    if system is None and type(status.get('System')) is int:
        system = status['System']

    entries = _route_entries(nav_route)
    hop = next((e for e in entries if system is not None and e.get('SystemAddress') == system), None)
    hop_name = _text(hop.get('StarSystem')) if hop is not None else ''
    if hop_name and current_system and hop_name.casefold() != current_system.casefold():
        here = next((e for e in entries if _text(e.get('StarSystem')).casefold() == current_system.casefold()), None)
        return Destination(name or hop_name, True, _light_years(here, hop))
    name = name or hop_name
    return Destination(name) if name else None


def _read_status_destination(worker: Any) -> tuple[bool, dict | None]:
    """Return whether Status.json could be read, and its Destination. An unchanged file is not read again."""
    path = getattr(worker, '_status_json_path', None)
    if path is None:
        return False, None
    try:
        stat = Path(path).stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        cached = getattr(worker, '_status_destination_cache', None)
        if cached is not None and cached[0] == key:
            return True, cached[1]
        raw = Path(path).read_bytes()
        data = json.loads(raw.decode('utf-8-sig')) if 0 < len(raw) <= _MAX_STATUS_BYTES else None
    except (OSError, ValueError):
        return False, None
    if not isinstance(data, dict):
        return False, None
    destination = data.get('Destination')
    destination = destination if isinstance(destination, dict) else None
    worker._status_destination_cache = (key, destination)
    return True, destination


def current_destination(worker: Any) -> tuple[Destination | None, bool]:
    """Return the worker's destination, and whether None really means that there is none."""
    ship = worker._latest_ship_state_snapshot()
    nav_target = getattr(ship, 'nav_target', None) if ship is not None else None
    readable, status = _read_status_destination(worker)
    snapshot = getattr(getattr(worker, 'engine', None), 'companion_snapshot', None)
    route = snapshot('NavRoute') if callable(snapshot) else None
    system = worker._read_valid_state('location.system')
    destination = resolve_destination(nav_target, status, route, system if isinstance(system, str) else None)
    # A locked destination that cannot be named is unknown, not absent.
    return destination, (nav_target is not None or readable) and (destination is not None or not _is_locked(nav_target))


def format_destination_readout(
    destination: Destination | None, hud: Any, *, known: bool = True, supercruise: bool = False, receding: bool = False,
) -> str:
    """Format Left Alt + D. The selected target is used only when it is the destination itself."""
    from native.scaleform.hud.telemetry_format import format_distance_value, format_hud_telemetry
    from native.scaleform.models import HudTelemetrySnapshot

    name = destination.name if destination is not None else ''
    other_system = destination is not None and destination.other_system
    distance = getattr(hud, 'cruise_distance', None)
    if distance:
        # The HUD's destination panel is live, so it wins over a name that is about to change.
        shown = _text(getattr(hud, 'cruise_name', None))
        if shown and shown.casefold() != name.casefold():
            name, other_system = shown, False
        elif not name and not getattr(hud, 'target_type', None):
            name = _text(getattr(hud, 'target_name', None))
    elif name and _text(getattr(hud, 'target_name', None)).casefold() == name.casefold():
        distance = hud.target_distance
    if not distance and destination is not None and destination.distance_ly is not None:
        distance = f'{destination.distance_ly:.2f}Ly'

    spoken = clean_beacon_destination_name(name) or name
    if not spoken and not distance:
        return pick('설정된 목적지 없음', 'No destination') if known else format_hud_telemetry(None, 'distance')
    if spoken and (other_system or _text(distance).endswith('Ly')):
        text = t('다음 도약, {name}', 'Next jump, {name}', name=spoken)
        return f'{text}, {format_distance_value(distance)}' if distance else text
    if hud is None and not distance:
        return format_hud_telemetry(None, 'distance', destination_fallback=spoken)
    row = replace(hud or HudTelemetrySnapshot(), target_name=spoken or None, target_type=None, target_distance=distance)
    return format_hud_telemetry(row, 'distance', supercruise=supercruise, receding=receding)


def supercruise_assist_state(worker: Any) -> str | None:
    """Return 'active' while the assist flies, 'waiting' while it is only switched on, 'off', or None if unknown."""
    flying = worker._read_valid_state('flight.supercruise_assist')
    supercruise = worker._read_valid_state('flight.supercruise')
    if type(flying) is not bool or type(supercruise) is not bool:
        return None
    if flying:
        return 'active'
    assist = getattr(worker._latest_ship_state_snapshot(), 'assist', None)
    target = getattr(assist, 'supercruise_assist_target', None)
    return 'waiting' if supercruise and type(target) is int and target != -1 else 'off'


def supercruise_assist_reason(worker: Any) -> str | None:
    """The game's own prompt for why the assist waits, such as 'align with target destination', or None."""
    if worker._read_valid_state('flight.fsd_charging') is True:
        return None  # the same place on the screen then says how the charging goes
    latest = getattr(getattr(worker, 'provider', None), 'latest_ship_computer_snapshot', None)
    prompt = getattr(latest(max_age_s=2.5), 'drive_prompt', None) if callable(latest) else None
    if not isinstance(prompt, str) or not prompt.strip() or 'supercruise assist active' in prompt.casefold():
        return None
    prompt = prompt.strip().rstrip('.')
    return prompt[:1].lower() + prompt[1:]


def supercruise_assist_waiting_text(worker: Any) -> str:
    text, reason = pick('슈퍼크루즈 어시스트 대기 중', 'Supercruise Assist waiting'), supercruise_assist_reason(worker)
    return f'{text}, {reason}' if reason else text


def build_destination_readout(worker: Any, hud: Any, *, supercruise: bool, receding: bool) -> str:
    """Collect the worker's destination and format the ``Left Alt + D`` readout."""
    destination, known = current_destination(worker)
    text = format_destination_readout(destination, hud, known=known, supercruise=supercruise, receding=receding)
    assist = supercruise_assist_state(worker) if supercruise else None
    if assist == 'active':
        text = f"{text}, {pick('슈퍼크루즈 어시스트 활성', 'Supercruise Assist active')}"
    elif assist == 'waiting':
        text = f'{text}, {supercruise_assist_waiting_text(worker)}'
    return text
