"""While the drive charges, the game holds a second, empty StatusManager in the first slot (seen on 4.5.0.2, 2026-12-30)."""
from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT), str(ROOT / 'tests')]

from native.build_profiles import clear_build_profile_cache
from native.status_bridge import KNOWN_STATUS_PROFILES_BY_BUILD, NativeStatusBridge
from test_status_manager_altitude import BUILD_4502, MOD_BASE, SLAB_BASE, _populate_core, _StatusMemorySession

FIRST, REAL = 0x80, 0x6A8  # where the two copies were in the recording
CHARGING = 0x1020008


class StatusManagerCopiesTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_build_profile_cache()
        self.addCleanup(clear_build_profile_cache)
        self.sess = _StatusMemorySession(BUILD_4502)
        self.sess._slab[FIRST:FIRST + 8] = bytes(8)
        self.bridge = NativeStatusBridge()

    def put(self, offset: int, flags: int | None) -> None:
        """Place a copy, empty when there are no flags."""
        self.sess.status_mgr_addr = SLAB_BASE + offset
        self.sess.write_at(0, bytes(0x150))
        self.sess.write_at(0, struct.pack('<Q', MOD_BASE + KNOWN_STATUS_PROFILES_BY_BUILD[BUILD_4502].vtable_rva))
        if flags is not None:
            _populate_core(self.sess, flags=flags)

    def remove(self, offset: int) -> None:
        self.sess._slab[offset:offset + 8] = bytes(8)

    def flags(self) -> int:
        snap = self.bridge.read_snapshot(self.sess, self.sess.game)
        self.assertIsNotNone(snap)
        return snap.flags

    def test_empty_first_copy_is_passed_over(self) -> None:
        self.put(REAL, CHARGING)
        self.put(FIRST, None)
        self.assertEqual(self.flags(), CHARGING)

    def test_looking_again_during_the_charge_keeps_the_real_copy(self) -> None:
        self.put(REAL, CHARGING)
        self.assertEqual(self.flags(), CHARGING)
        self.put(FIRST, None)
        self.assertEqual(self.flags(), CHARGING)
        self.bridge.invalidate()  # one read went wrong
        self.assertEqual(self.flags(), CHARGING)

    def test_empty_copy_is_left_as_soon_as_another_one_is_filled(self) -> None:
        self.put(FIRST, None)  # in hyperspace there is only the empty one
        self.assertEqual(self.flags(), 0)
        self.put(REAL, CHARGING)
        self.assertEqual(self.flags(), CHARGING)

    def test_filled_first_copy_needs_no_search(self) -> None:
        self.put(FIRST, CHARGING)
        self.assertEqual(self.flags(), CHARGING)
        self.assertEqual(self.bridge._status_mgr, SLAB_BASE + FIRST)

    def test_real_copy_that_is_gone_is_not_used(self) -> None:
        self.put(REAL, CHARGING)
        self.assertEqual(self.flags(), CHARGING)
        self.put(FIRST, None)
        self.remove(REAL)
        self.bridge.invalidate()
        self.assertEqual(self.flags(), 0)


if __name__ == '__main__':
    unittest.main()
