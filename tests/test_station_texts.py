"""The name and type of a station, read from the station itself when the station services give none."""
from __future__ import annotations

import struct
import unittest

from native.data_flow.entity_readers import KNOWN_DATA_FLOW_POOLS_BY_BUILD, NativeEntityContextReader

NEW = 'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'
OLD = 'ed5a8f8cd10f9a80d3bda5badd7ba1d4fcfc15996c8c7e018852cb170e264b63'
UNPROVEN = 'acfbf3b2e497bb93390756dbb8c8e763982a22b14e790574a0f249bb1cbb18fd'
STATION, NAME, TYPE = 0x20000080, 0x30000000, 0x30001000


def text(words: str) -> bytes:
    raw = words.encode()
    return struct.pack('<QQI', len(raw), len(raw), 1) + raw + bytes(64)


class _Session:
    module_base = 0x140000000
    packet_id = 1

    def __init__(self, name_at: int, type_at: int) -> None:
        body = bytearray(0x5D0)
        struct.pack_into('<Q', body, name_at, NAME)
        struct.pack_into('<Q', body, type_at, TYPE)
        self.parts = {STATION: bytes(body), NAME: text('Archias Port'), TYPE: text('Station')}

    def read(self, address: int, size: int, *_owner: int) -> bytes:
        for start, raw in self.parts.items():
            if start <= address < start + len(raw):
                return raw[address - start:address - start + size].ljust(size, b'\0')
        raise AssertionError(hex(address))

    def read_batch(self, rows: list) -> list[bytes]:
        return [self.read(*row) for row in rows]


class _Registry:
    _slot_cache: dict = {}

    def resolve_active_components(self, *_args: object, **_kwargs: object) -> dict[str, int]:
        return {'StationComponent': STATION}


class StationTexts(unittest.TestCase):
    def read(self, build: str, name_at: int, type_at: int):
        self.assertIn(build, KNOWN_DATA_FLOW_POOLS_BY_BUILD)
        reader = NativeEntityContextReader()
        reader.pool_registry = _Registry()
        return reader.read_in_packet(_Session(name_at, type_at), {}, build_id=build)

    def test_name_and_type_on_the_present_build(self) -> None:
        found = self.read(NEW, 0x390, 0x3B0)
        self.assertEqual(found.station_name, 'Archias Port')
        self.assertEqual(found.station_type.casefold(), 'station')

    def test_the_older_build_keeps_its_places(self) -> None:
        self.assertEqual(self.read(OLD, 0x370, 0x390).station_name, 'Archias Port')

    def test_an_unproven_build_never_takes_the_name_for_the_type(self) -> None:
        found = self.read(UNPROVEN, 0x390, 0x3B0)
        self.assertEqual((getattr(found, 'station_name', ''), getattr(found, 'station_type', '')), ('', ''))


if __name__ == '__main__':
    unittest.main()
