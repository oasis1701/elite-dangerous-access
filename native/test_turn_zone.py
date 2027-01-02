"""Blue marks and lit bars of the cockpit speed gauge, over a synthetic display tree."""
import struct
import unittest
from unittest.mock import patch

from elite_access.native_client import NativeReadError
from native.movie_timeline import DISPLAY_VTABLE_RVA
from native.scaleform.hud import turn_zone
from native.scaleform.hud.turn_zone import MARK_COUNT, read_turn_limits, read_turn_zone, zone_from_marks

BASE, HOLDER, ARRAY, MARKS, AS3 = 0x140000000, 0x20000, 0x30000, 0x40000, 0x50000


class _Io:
    def __init__(self, shown, *, count=MARK_COUNT, bad_vtable=None):
        self.mem = {}
        self.put(HOLDER + 0xD8, struct.pack('<2Q', ARRAY, count))
        for i in range(MARK_COUNT):
            mark = MARKS + i * 0x200
            self.put(ARRAY + i * 16, struct.pack('<2Q', mark, 0))
            self.put(mark, struct.pack('<Q', BASE + (0x123 if i == bad_vtable else DISPLAY_VTABLE_RVA)))
            self.put(mark + 0x6A, struct.pack('<H', 0x6FA0 if (MARK_COUNT - i) in shown else 0x2FA0))

    def put(self, address, raw):
        self.mem.update({address + i: b for i, b in enumerate(raw)})

    def read(self, address, size, slot, owner, span):
        if slot != AS3 + 0x88 and bytes(self.mem.get(slot + i, 0) for i in range(8)) != struct.pack('<Q', owner):
            raise NativeReadError('owner_changed')
        assert owner <= address and address + size <= owner + span
        return bytes(self.mem[address + i] for i in range(size))


class _Graph:
    base = BASE

    def __init__(self, io):
        self.io = io


def _read(io, frame=22, holder={'display': HOLDER, 'as3': AS3, 'own_visible': True}):
    with patch.object(turn_zone, '_read_field_fast', return_value=frame), \
         patch.object(turn_zone, '_read_reference_fast', return_value=holder):
        return read_turn_zone(_Graph(io), {'as3': 1}, None)


class TurnZoneTests(unittest.TestCase):
    def test_marks_seen_live_at_three_power_settings(self):
        for low, high in ((4, 10), (5, 15), (3, 8)):
            self.assertEqual(_read(_Io(range(low, high + 1)), frame=29), (7, (low, high)))

    def test_bars_from_the_gauge_frame(self):
        io = _Io(range(4, 11))
        self.assertEqual([_read(io, frame=f)[0] for f in (22, 43, 20, 44, None)], [0, 21, -2, None, None])

    def test_hidden_or_unverified_marks_give_no_zone(self):
        self.assertEqual(_read(_Io(()), 29), (7, None))
        self.assertEqual(_read(_Io({4, 5, 9}), 29), (7, None))
        self.assertEqual(_read(_Io(range(4, 11), count=20), 29), (7, None))
        self.assertEqual(_read(_Io(range(4, 11), bad_vtable=3), 29), (7, None))
        self.assertEqual(_read(_Io(range(4, 11)), 29, None), (7, None))
        self.assertEqual(_read(_Io(range(4, 11)), 29, {'display': HOLDER, 'as3': AS3, 'own_visible': False}), (7, None))

    def test_a_failed_read_reaches_the_caller_so_the_packet_is_dropped(self):
        io = _Io(range(4, 11))
        io.read = lambda *a: (_ for _ in ()).throw(NativeReadError('gone'))
        with self.assertRaises(NativeReadError):
            _read(io, 29)

    def test_exact_limits_come_from_the_gauges_own_numbers(self):
        def limits(top, low, high, holder={'display': HOLDER, 'as3': AS3, 'own_visible': True}):
            values = {'_maxSpeed': top, '_lower': low, '_upper': high}
            with patch.object(turn_zone, '_read_number_field', side_effect=lambda _g, _i, name, _c: values[name]), \
                 patch.object(turn_zone, '_read_reference_fast', return_value=holder):
                return read_turn_limits(None, {'as3': 1}, None)

        self.assertEqual(limits(0.727273, 0.181818, 0.545455), (0.1818, 0.5455))
        self.assertEqual(limits(1.0, 0.25, 0.75), (0.25, 0.75))
        for bad in ((None, 0.18, 0.55), (0.73, None, 0.55), (0.73, 0.55, 0.18), (0.73, 0.18, 0.9)):
            self.assertIsNone(limits(*bad))
        self.assertIsNone(limits(1.0, 0.25, 0.75, None))
        self.assertIsNone(limits(1.0, 0.25, 0.75, {'own_visible': False}))

    def test_zone_from_marks_needs_all_marks(self):
        self.assertIsNone(zone_from_marks([True] * 5))


if __name__ == '__main__':
    unittest.main()
