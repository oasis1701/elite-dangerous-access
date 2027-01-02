"""The whole list of the Navigation tab, read from made-up memory."""
from __future__ import annotations

import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from elite_access.i18n import use_language
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform import memory as m
from native.scaleform.screens import navigation as nav

BASE = 0x140000000


class Memory:
    """Lays out Objects as the game does. ``read`` checks, like the collector, that the owner still points there."""

    def __init__(self):
        self.data, self.next, self.nodes, self.requests = {}, 0x20000000, {}, 0

    def put(self, raw, at=None):
        at = at or self.next
        self.next = max(self.next, (at + len(raw) + 0xFF) & ~0xFF)
        self.data[at] = bytearray(raw)
        return at

    def text(self, text):
        if text not in self.nodes:
            raw = text.encode()
            self.nodes[text] = self.put(struct.pack('<Q24xI4x', self.put(raw), len(raw)))
        return self.nodes[text]

    def object(self, **values):
        keys, vals = b'', b''
        for name, value in values.items():
            keys += struct.pack('<QQ', 0, self.text(name))
            kind, what = ((1, 0xABCD00 | value) if type(value) is bool else (2, 0xABCD << 32 | value) if type(value) is int else (0x0a, self.text(value)))
            vals += struct.pack('<I12xQ8x', kind, what)
        n, table = len(values), self.next
        self.put(struct.pack('<8xI4xQI4xQQ', n, table + 0x48, n, 0, 0).ljust(64, b'\0') + struct.pack('<Q', (1 << n) - 1))
        struct.pack_into('<QQ', self.data[table], 32, self.put(keys), self.put(vals))
        return self.put(struct.pack('<Q40xQ', BASE + m._AS3_DYNAMIC_OBJECT_VTABLE_RVA, table))

    def array(self, objects):
        values = self.put(b''.join(struct.pack('<I12xQ8x', 0x0C, at) for at in objects))
        head = bytearray(0x88)
        struct.pack_into('<Q', head, 0, BASE + m._AS3_ARRAY_VTABLE_RVA)
        struct.pack_into('<I', head, 0x40, len(objects))
        struct.pack_into('<QQ', head, 0x78, values, len(objects))
        return self.put(head)

    def find(self, at, size):
        start = max((a for a in self.data if a <= at), default=None)
        raw = self.data[start][at - start:at - start + size] if start is not None else b''
        if len(raw) != size:
            raise ValueError('read_failed')
        return bytes(raw)

    def read(self, at, size, slot, owner, _span):
        if slot != 1 and struct.unpack('<Q', self.find(slot, 8))[0] != owner and not self.find(owner, 8):
            raise PacketAnchorChanged('moved')
        return self.find(at, size)

    def read_many(self, keys):
        self.requests += 1
        return tuple(self.read(*key) for key in keys)


def row(name, number, kind, depth, metres=None, **more):
    return {'label': name, 'id': number, 'type': kind, 'depth': depth, 'distance': f'$DISTANCE:#value={metres:.6f};' if metres else '-', **more}


class WholeList(unittest.TestCase):
    def read(self, rows, focused=0):
        io = Memory()
        array = io.array([io.object(**r) for r in rows])
        focus = SimpleNamespace(graph=SimpleNamespace(io=io, base=BASE), cache=None, ancestors=())
        with patch.object(nav, '_location_list', return_value={'as3': 1, 'owner_slot': 1, 'traits': 1}), \
                patch.object(nav, '_read_plain_ref_ptr', return_value=(array, 1)), use_language('en'):
            return nav.read_navigation_list(focus, SimpleNamespace(focused_index=focused)), io

    def test_every_row_with_what_the_search_needs(self):
        found, _io = self.read([
            row('Dromi', 1, 1, 0, 5e11), row('Dromi 1', 2, 28, 1, 1500.5), row('Dromi 1 a', 3, 28, 2), row('\x0eFRANCESCA\x0f T8Z-LVZ', 4, 32, 1, 9.0),
            row('$MULTIPLAYER_SCENARIO14_TITLE;', 5, 24, 1, 7.0, isMissionObjective=True, isTargetLocation=False),
            row('Sol', 6, 0, 0, 9.46e16, isTargetLocation=True), row('Stephen Works ++', 7, 8, 2, 12.0, securityLevel=2)], focused=3)
        self.assertEqual(found, nav.NavList((
            nav.NavRow(1, 'Dromi', 'star', None, 5e11), nav.NavRow(2, 'Dromi 1', 'landable planet', None, 1500.5), nav.NavRow(3, 'Dromi 1 a', 'landable moon'),
            nav.NavRow(4, 'FRANCESCA T8Z-LVZ', 'fleet carrier', None, 9.0), nav.NavRow(5, '$MULTIPLAYER_SCENARIO14_TITLE;', None, None, 7.0, mission=True),
            nav.NavRow(6, 'Sol', 'star system', None, 9.46e16, locked=True),
            nav.NavRow(7, 'Stephen Works ++', 'medium settlement', 'medium security', 12.0)), 3))

    def test_a_row_without_a_name_keeps_its_place(self):
        found, _io = self.read([row('A', 1, 1, 0), {'type': 2, 'depth': 1}, row('B', 3, 7, 1)])
        self.assertEqual([(r.id, r.name) for r in found.rows], [(1, 'A'), (None, ''), (3, 'B')])

    def test_a_long_list_takes_few_requests(self):
        found, io = self.read([row(f'Place {i}', i, 7, 1, i + 1) for i in range(124)])
        self.assertEqual(len(found.rows), 124)
        self.assertLess(io.requests, 40)


if __name__ == '__main__':
    unittest.main()
