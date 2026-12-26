"""The star or planet next to the ship in supercruise, as the game itself measures it."""
from __future__ import annotations

import math
import struct
import time
from typing import Any, Callable

from elite_access.native_client import NativeReadError
from native.datastore_bridge import _is_plausible_user_ptr
from native.menu_watch_probe import PacketAnchorChanged

from .constants import (
    BODY_ID_OFF,
    BODY_ID_SHIFT,
    BODY_RADIUS_OFF,
    CRUISE_BODY_DISTANCE_OFF,
    CRUISE_BODY_NAME_OFF,
    CRUISE_BODY_OFF,
    CRUISE_READ_SIZE,
    PLACE_AXES_OFF,
    PLACE_BODY_ID_OFF,
    PLACE_READ_SIZE,
    PLANET_BODY_VT_BY_BUILD,
    STAR_BODY_VT_BY_BUILD,
    STAR_RADIUS_OFF,
    _clean_float,
    _read_cobra_ref_string,
    _rethrow_if_packet_dead,
)
from .views import NearBodyView


def _direction_to_centre(place: bytes) -> tuple[float, float, float] | None:
    """The place holds the ship's right, up and forward and then its position, each as three numbers and an empty one."""
    v = struct.unpack_from('<15d', place, PLACE_AXES_OFF)
    here = v[12:15]
    far = math.sqrt(sum(x * x for x in here))
    if not math.isfinite(far) or far < 1.0:
        return None
    right, up, forward = (-sum(a * b for a, b in zip(v[i:i + 3], here)) / far for i in (0, 4, 8))
    size = math.sqrt(right * right + up * up + forward * forward)
    return (right, forward, up) if 0.98 < size < 1.02 else None


def read_near_body(
    session: Any, *, build_id: str, mb: int, read_verified: Callable[[str, int], tuple[int, bytes] | None], now_mono: float | None,
) -> NearBodyView | None:
    """None on a game version where the places are not known, and an empty view when no body is near."""
    planet_vt = PLANET_BODY_VT_BY_BUILD.get(build_id)
    if planet_vt is None:
        return None
    now = time.monotonic() if now_mono is None else float(now_mono)
    nothing = NearBodyView(captured_mono=now)
    cruise = read_verified('CruiseModeComponent', CRUISE_READ_SIZE)
    if cruise is None:
        return nothing  # the ship has this part only in supercruise
    at, buf = cruise
    body, name_at = struct.unpack_from('<QQ', buf, CRUISE_BODY_OFF)
    distance = _clean_float(struct.unpack_from('<d', buf, CRUISE_BODY_DISTANCE_OFF)[0], min_v=1.0, max_v=1e17)
    if not _is_plausible_user_ptr(body) or distance is None:
        return nothing
    try:
        head = session.read(body, BODY_ID_OFF + 8, at + CRUISE_BODY_OFF, body, 0x800)
        kind, number = struct.unpack_from('<Q', head, 0)[0], struct.unpack_from('<Q', head, BODY_ID_OFF)[0]
        name = _read_cobra_ref_string(session, at + CRUISE_BODY_NAME_OFF, name_at, max_len=80) if _is_plausible_user_ptr(name_at) else ''
        star = kind == mb + STAR_BODY_VT_BY_BUILD[build_id]
        if kind != mb + planet_vt and not star:
            return NearBodyView(captured_mono=now, name=name, distance_m=distance)
        raw = session.read(body + (STAR_RADIUS_OFF if star else BODY_RADIUS_OFF), 4 if star else 8, at + CRUISE_BODY_OFF, body, 0x800)
    except (NativeReadError, PacketAnchorChanged, ValueError, struct.error) as exc:
        _rethrow_if_packet_dead(session, exc)
        return nothing
    radius = _clean_float(struct.unpack('<f' if star else '<d', raw)[0], min_v=1e3 if star else 1e4, max_v=2e12 if star else 1e9)
    place = read_verified('SpaceLocationComponent', PLACE_READ_SIZE)
    same = place is not None and (star or number >> BODY_ID_SHIFT != 0) and struct.unpack_from('<Q', place[1], PLACE_BODY_ID_OFF)[0] == number
    return NearBodyView(captured_mono=now, name=name, distance_m=distance, radius_m=radius, is_planet=not star, is_star=star, same_place=same,
                        direction=_direction_to_centre(place[1]) if same else None)
