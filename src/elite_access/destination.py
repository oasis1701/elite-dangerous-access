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


def route_goal(nav_route: Any) -> str | None:
    """Where the plotted route ends: the last system, or the place in it that the player plotted to."""
    last = next(reversed(_route_entries(nav_route)), {})
    system, end = _text(last.get('StarSystem')), nav_route.get('End') if isinstance(nav_route, dict) else None
    if not system or not isinstance(end, dict) or end.get('SystemAddress') != last.get('SystemAddress'):
        return system or None
    if name := _text(end.get('Name')):
        return t('{sys}의 {name}', '{name} in {sys}', name=name, sys=system)
    return t('{sys}의 이름을 알 수 없는 장소', 'a place in {sys}, name not known', sys=system)


def _light_years(a: dict | None, b: dict) -> float | None:
    try:
        distance = math.dist(a['StarPos'], b['StarPos'])
    except (KeyError, TypeError, ValueError):
        return None
    return distance if math.isfinite(distance) and distance > 0.0 else None


def _is_locked(nav_target: Any) -> bool:
    locked_id = getattr(nav_target, 'locked_target_id', None)
    return type(locked_id) is int and locked_id >= 0


def _next_hop(system: Any, nav_route: Any, current_system: str | None) -> dict | None:
    """The entry of the plotted route for this system address, unless the ship is already there."""
    hop = next((e for e in _route_entries(nav_route) if system is not None and e.get('SystemAddress') == system), None)
    name = _text(hop.get('StarSystem')) if hop is not None else ''
    return hop if name and current_system and name.casefold() != current_system.casefold() else None


def is_cleared(nav_target: Any, status_destination: Any, nav_route: Any, current_system: str | None) -> bool:
    """True when game memory lists this system's targets, none of them is locked, and no plotted route leads on.

    Clearing a nearby target also takes the lock off the next system. The route stays, and the game locks the system again
    in supercruise (recorded on 2026-12-31).
    """
    count = getattr(nav_target, 'system_target_count', 0)
    if type(count) is not int or count <= 0 or _is_locked(nav_target) or _text(getattr(nav_target, 'target_name', '')):
        return False
    system = status_destination.get('System') if isinstance(status_destination, dict) else None
    return _next_hop(system, nav_route, current_system) is None


def resolve_destination(
    nav_target: Any, status_destination: Any, nav_route: Any, current_system: str | None,
) -> Destination | None:
    """Name the locked destination, using the official files when game memory gives only its address."""
    if is_cleared(nav_target, status_destination, nav_route, current_system):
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
    if _next_hop(system, nav_route, current_system) is not None:
        here = next((e for e in entries if _text(e.get('StarSystem')).casefold() == current_system.casefold()), None)
        return Destination(name or hop_name, True, _light_years(here, hop))
    name = name or hop_name
    return Destination(name) if name else None


def read_status_place(worker: Any) -> tuple[bool, dict | None, str | None]:
    """Whether Status.json could be read, its Destination, and the planet the ship is at. An unchanged file is not read again."""
    path = getattr(worker, '_status_json_path', None)
    if path is None:
        return False, None, None
    try:
        stat = Path(path).stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        cached = getattr(worker, '_status_destination_cache', None)
        if cached is not None and cached[0] == key:
            return True, *cached[1]
        raw = Path(path).read_bytes()
        data = json.loads(raw.decode('utf-8-sig')) if 0 < len(raw) <= _MAX_STATUS_BYTES else None
    except (OSError, ValueError):
        return False, None, None
    if not isinstance(data, dict):
        return False, None, None
    destination = data.get('Destination')
    destination = destination if isinstance(destination, dict) else None
    place = destination, _text(data.get('BodyName')) or None
    worker._status_destination_cache = (key, place)
    return True, *place


def same_place(approach_id: Any, destination_id: Any, body_name: Any, destination_name: Any) -> bool:
    """Whether the destination is the planet the ship is at, or a place on it. A port on the ground has the planet's number."""
    if approach_id is not None and destination_id is not None and approach_id == destination_id:
        return True
    return is_the_planet(body_name, destination_name)


def is_the_planet(body_name: Any, destination_name: Any) -> bool:
    """Whether the planet the ship is at is itself the destination. The distance is then the one to its centre."""
    here, there = _text(body_name), _text(destination_name)
    return bool(here) and here.casefold() == there.casefold()


def route_and_system(worker: Any) -> tuple[dict | None, str | None]:
    """The plotted route and the name of the system the ship is in."""
    snapshot = getattr(getattr(worker, 'engine', None), 'companion_snapshot', None)
    system = worker._read_valid_state('location.system')
    return snapshot('NavRoute') if callable(snapshot) else None, system if isinstance(system, str) else None


def current_destination(worker: Any) -> tuple[Destination | None, bool]:
    """Return the worker's destination, and whether None really means that there is none."""
    ship = worker._latest_ship_state_snapshot()
    nav_target = getattr(ship, 'nav_target', None) if ship is not None else None
    readable, status, _body = read_status_place(worker)
    destination = resolve_destination(nav_target, status, *route_and_system(worker))
    # A locked destination that cannot be named is unknown, not absent.
    return destination, (nav_target is not None or readable) and (destination is not None or not _is_locked(nav_target))


def _marker_distance(hud: Any, name: str) -> str | None:
    """The distance on the marker with this name in front of the ship. None when two places share the name."""
    names = {name.casefold(), (clean_beacon_destination_name(name) or name).casefold()}
    found = {distance for label, distance in getattr(hud, 'markers', ()) if label.casefold() in names}
    return found.pop() if len(found) == 1 else None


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
    if not distance and name:
        distance = _marker_distance(hud, name)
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


def beacon_place_line(name: str, distance: str | None, azimuth_deg: float, side_only: bool) -> str:
    """What the beacon is on in the SRV. The direction is said only when the distance is not known."""
    if distance:
        return f'{name}, {distance}'
    left, off = azimuth_deg < 0.0, round(abs(azimuth_deg))
    if side_only:
        where = pick('뒤쪽', 'behind') if off > 90 else pick('왼쪽', 'to the left') if left else pick('오른쪽', 'to the right')
    elif off < 3:
        where = pick('앞', 'ahead')
    else:
        where = t('왼쪽 {n}도', '{n} degrees left', n=off) if left else t('오른쪽 {n}도', '{n} degrees right', n=off)
    return t('{name}, {where}, 거리 알 수 없음', '{name}, {where}, distance not known', name=name, where=where)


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
