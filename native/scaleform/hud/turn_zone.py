"""Read the blue zone the cockpit speed gauge shows, and how many speed bars are lit.

``components::Speed.turningSpeed`` holds 21 mark clips along the speed scale, the fastest first.
The game shows only the marks inside the blue zone and moves them with engine power. The speed bar
has the same 21 steps, so a pilot is in the blue when the last lit bar lies on a shown mark.
Found live on build b1e9c86c (4.5.0.2) on 2026-12-23.
"""
from __future__ import annotations

import struct
from typing import Any

from elite_access.native_client import NativeReadError
from native.menu_watch_probe import PacketAnchorChanged
from native.movie_timeline import DISPLAY_VTABLE_RVA
from native.scaleform.memory import _io_read_many, _read_field_fast, _read_number_field, _read_reference_fast
from native.scaleform.models import UIReadAborted

MARK_COUNT = 21
_STOPPED_FRAME = 22  # _speedFrame with no bar lit; lower frames are reverse speed
_CHILDREN_OFF = 0xD8
_FLAGS_OFF = 0x6A
_VISIBLE = 0x4000
_DISPLAY_SPAN = 0xE8


def zone_from_marks(shown: list[bool]) -> tuple[int, int] | None:
    """Lowest and highest shown mark, counted 1 to 21 from the slow end, or None if they don't form one block."""
    marks = [MARK_COUNT - i for i, on in enumerate(shown) if on]
    if len(shown) != MARK_COUNT or not marks or max(marks) - min(marks) + 1 != len(marks):
        return None
    return min(marks), max(marks)


def read_turn_limits(graph: Any, speed: dict, cache: Any) -> tuple[float, float] | None:
    """Return the slow and fast end of the blue zone as shares of the top speed with full engine power, or None.

    The gauge works its marks out from these numbers, and the marks end up to one bar early. Found live on
    2026-12-23. They were a quarter and three quarters of the present top speed at even and at full engine power.
    """
    holder = _read_reference_fast(graph, speed, 'turningSpeed', cache)
    if holder is None or holder.get('own_visible') is False:
        return None
    top = _read_number_field(graph, speed, '_maxSpeed', cache)
    low, high = (_read_number_field(graph, holder, name, cache) for name in ('_lower', '_upper'))
    if None in (top, low, high) or not 0.05 <= top <= 1.05 or not 0 <= low < high <= top * 1.001:
        return None
    return round(low, 4), round(high, 4)


def read_turn_zone(graph: Any, speed: dict, cache: Any) -> tuple[int | None, tuple[int, int] | None]:
    """Return ``(lit speed bars, blue zone)``; a part that can't be verified is None."""
    try:
        frame = _read_field_fast(graph, speed, '_speedFrame', 'int32', cache)
        bars = frame - _STOPPED_FRAME if type(frame) is int and 0 < frame <= _STOPPED_FRAME + MARK_COUNT else None
        holder = _read_reference_fast(graph, speed, 'turningSpeed', cache)
        if holder is None or holder.get('own_visible') is False:
            return bars, None
        io, display, slot = graph.io, holder['display'], holder['as3'] + 0x88
        array, count = struct.unpack('<2Q', io.read(display + _CHILDREN_OFF, 16, slot, display, _DISPLAY_SPAN))
        if count != MARK_COUNT or not array or array & 7:
            return bars, None
        table = io.read(array, count * 16, display + _CHILDREN_OFF, array, count * 16)
        marks = [struct.unpack_from('<Q', table, i * 16)[0] for i in range(count)]
        if any(not m or m & 7 for m in marks):
            return bars, None
        keys = []
        for i, mark in enumerate(marks):
            keys.append((mark, 8, array + i * 16, mark, _DISPLAY_SPAN))
            keys.append((mark + _FLAGS_OFF, 2, array + i * 16, mark, _DISPLAY_SPAN))
        raws = _io_read_many(io, tuple(keys))
        clip = struct.pack('<Q', graph.base + DISPLAY_VTABLE_RVA)
        if any(raw != clip for raw in raws[::2]):
            return bars, None
        return bars, zone_from_marks([bool(struct.unpack('<H', raw)[0] & _VISIBLE) for raw in raws[1::2]])
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return None, None
