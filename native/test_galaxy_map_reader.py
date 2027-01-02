"""Offline unit tests for NativeGalaxyMapReader and 3-tier native system naming."""
from __future__ import annotations

import math
import struct
import unittest

from elite_access.native_client import NativeReadError
from native.as3_catalog import BUILD_ID
from native.data_flow import DataFlowHub
from native.data_flow.galaxy_map_reader import (
    KNOWN_GALAXY_MAP_POOLS_BY_BUILD,
    NativeGalaxyMapReader,
    decode_system_address_coords,
    format_boxel_suffix,
    generate_sector_name_4d50e40,
    generate_word_4d51360,
    is_galaxy_map_build_supported,
    resolve_procedural_system_name,
    unpack_star_record_pos,
    wang_hash_u64,
)
from native.data_flow.star_index import cell_id, cell_of_system, cells_around
from native.data_flow.route_reader import _SOL_ORIGIN, decode_route_star_pos


ASKED = (0x0000025235FF983A, 0x0000049C280025A1)


class _FakeMemory:
    """Sparse flat address-space helper simulating Cobra pool slabs and heap structs."""

    def __init__(self, module_base: int = 0x7FF7D8B00000) -> None:
        self.mb = module_base
        self._chunks: dict[int, bytearray] = {}

    def alloc(self, addr: int, size: int) -> bytearray:
        buf = bytearray(size)
        self._chunks[addr] = buf
        return buf

    def write(self, addr: int, data: bytes) -> None:
        for base, buf in self._chunks.items():
            if base <= addr and addr + len(data) <= base + len(buf):
                off = addr - base
                buf[off:off + len(data)] = data
                return
        buf = bytearray(data)
        self._chunks[addr] = buf

    def read_bytes(self, addr: int, size: int) -> bytes:
        for base, buf in self._chunks.items():
            if base <= addr and addr + size <= base + len(buf):
                off = addr - base
                return bytes(buf[off:off + size])
        raise NativeReadError('invalid_fake_address')


class _FakeGalMapSession:
    def __init__(self, mem: _FakeMemory, *, build_id: str = BUILD_ID, fail_first_swap: bool = False) -> None:
        self._mem = mem
        self.build_id = build_id
        self.module_base = mem.mb
        self.closed = False
        self.connection_failed = False
        self.packet_id: int | None = None
        self.supports_fast_packet = True
        self._fail_first_swap = fail_first_swap
        self._attempts = 0
        self.game = {'pid': 100, 'creation': '1', 'build_id': build_id}

    def begin(self, max_commands: int, max_elapsed_ms: int, *, fast: bool = False) -> dict:
        self.packet_id = 1
        return {'packet_id': 1, 'pending': True, 'validated': False}

    def read(self, address: int, size: int, owner_slot: int, expected_owner: int, span: int) -> bytes:
        return self._mem.read_bytes(address, size)

    def read_batch(self, requests) -> list[bytes]:
        return [self.read(*req) for req in requests]

    def module_batch(self, reqs) -> list[bytes]:
        return [self._mem.read_bytes(self.module_base + rva, size) for rva, size in reqs]

    def end_retry(self) -> dict:
        self._attempts += 1
        self.packet_id = None
        if self._fail_first_swap and self._attempts == 1:
            raise NativeReadError('owner_anchor_mismatch')
        return {'validated': True}

    def discard(self) -> None:
        self.packet_id = None


class GalaxyMapMathAndNamingTests(unittest.TestCase):
    def test_fail_closed_on_unknown_build(self) -> None:
        self.assertTrue(is_galaxy_map_build_supported(BUILD_ID))
        expected_pools = {'GalaxySystem', 'StellarForgeLiveManager', 'GalaxyMapCamera', 'GalaxyForgeNaming'}
        for bid, specs in KNOWN_GALAXY_MAP_POOLS_BY_BUILD.items():
            with self.subTest(build_id=bid):
                self.assertEqual({sp.name for sp in specs}, expected_pools)
        self.assertFalse(is_galaxy_map_build_supported('deadbeef'))
        self.assertFalse(is_galaxy_map_build_supported(None))

        reader = NativeGalaxyMapReader()
        mem = _FakeMemory()
        sess = _FakeGalMapSession(mem, build_id='0000unknown')
        self.assertIsNone(reader.read_galaxy_map(sess, {'build_id': '0000unknown'}))

    def test_unpack_star_record_pos_and_system_address_coords(self) -> None:
        # Match verified live WISE J004945 StarRecord values:
        # pk=0x000004e120004b48, flg=0x4a08 (class=T enum=8), sx=0x0134, sy=0x0125, sz=0x00a8
        pk = 0x000004E120004B48
        gx, gy, gz = unpack_star_record_pos(pk, 0x0134, 0x0125, 0x00A8)
        pos = decode_route_star_pos(gx, gy, gz)
        self.assertIsNotNone(pos)
        self.assertAlmostEqual(pos[0], -15.375, places=4)
        self.assertAlmostEqual(pos[1], -15.84375, places=4)
        self.assertAlmostEqual(pos[2], -9.75, places=4)

        lvl, n2, bx, by, bz, _ = decode_system_address_coords(0x049C280025A1)
        self.assertEqual(lvl, 1)
        self.assertEqual(n2, 2)
        self.assertEqual(bx >> 7, 39)
        self.assertEqual(by >> 7, 32)
        self.assertEqual(bz >> 7, 18)

    def test_sector_name_and_region_resolution(self) -> None:
        tables = {
            'init': (('Wreg', 100), ('Al', 200)),
            'after_vowel': (('oe', 10),),
            'after_cons': (('oe', 10),),
            'stop_vowel': (('b', 1),),
            'stop_cons': (('oe', 1),),
            'thresh_vowel': 1,
            'thresh_cons': 1,
        }
        # Test word generator with single/continuation paths
        word = generate_word_4d51360(0, tables)
        self.assertEqual(word, 'Wregoe')
        self.assertTrue(generate_sector_name_4d50e40(0x1234, tables))

        # Test region sphere resolution taking priority over procedural naming
        sys_addr = 0x049C280025A1
        gx, gy, gz = unpack_star_record_pos(sys_addr, 0, 0, 0)
        rx = int((49985.0 - 50.0) * 32)
        ry = int((40985.0 - 50.0) * 32)
        rz = int((24105.0 - 50.0) * 32)
        regions = (
            (_SOL_ORIGIN[0], _SOL_ORIGIN[1], _SOL_ORIGIN[2], 60.0 ** 2, 'Core Sys Sector', (rx, ry, rz)),
        )
        rname, tag = resolve_procedural_system_name(sys_addr, gx, gy, gz, tables, regions)
        self.assertEqual(tag, 'region')
        self.assertTrue(rname.startswith('Core Sys Sector '))

        # Outside region sphere falls back cleanly to procedural sector naming
        pg_name, pg_tag = resolve_procedural_system_name(sys_addr, gx + 1000.0, gy, gz, tables, regions)
        self.assertEqual(pg_tag, 'procedural')
        self.assertEqual(format_boxel_suffix(0, 0, 2), 'AA-A a2')
        self.assertTrue(pg_name.endswith('-2'))


class NativeGalaxyMapReaderIntegrationTests(unittest.TestCase):
    def _build_synthetic_galaxy_map(self) -> tuple[_FakeMemory, dict[str, int]]:
        mem = _FakeMemory()
        mb = mem.mb
        specs = {sp.name: sp for sp in KNOWN_GALAXY_MAP_POOLS_BY_BUILD[BUILD_ID]}

        def build_pool(name: str, inst_addr: int, inst_size: int) -> None:
            sp = specs[name]
            pool_addr = mb + sp.pool_rva
            slab_addr = inst_addr - sp.instance_offset
            slab_size = sp.instance_offset + inst_size + 0x40
            mem.alloc(pool_addr, 0x40)
            mem.write(pool_addr + sp.slab_offset, struct.pack('<Q', slab_addr))
            mem.alloc(slab_addr, slab_size)
            mem.write(slab_addr + 0x48, struct.pack('<Q', slab_size))
            mem.write(inst_addr, struct.pack('<Q', mb + sp.vtable_rva))

        cam_inst = 0x17700B10080
        system_inst = 0x17700AC0080
        gfn_inst = 0x17701D35880
        build_pool('GalaxyMapCamera', cam_inst, 0x4C0)
        build_pool('GalaxySystem', system_inst, 0x260)
        live_inst, model = 0x17750000080, 0x17750010000
        build_pool('StellarForgeLiveManager', live_inst, 0x880)
        mem.write(live_inst + 0x5D0, struct.pack('<Q', model))
        mem.alloc(model, 0x3B0)
        mem.write(model + 0x258, struct.pack('<Q', ASKED[0]))
        build_pool('GalaxyForgeNaming', gfn_inst, 0x400)

        # Populate GalaxyMapCamera: pitch=45deg, yaw=30deg, zoom=25.0, pivot=(-10, 0, 10)
        pitch = math.radians(45.0)
        yaw = math.radians(30.0)
        piv_g = (_SOL_ORIGIN[0] - 10.0, _SOL_ORIGIN[1], _SOL_ORIGIN[2] + 10.0)
        eye_g = (piv_g[0] - 10.0, piv_g[1] + 17.677, piv_g[2] - 15.0)
        mem.write(cam_inst + 0xE0, struct.pack('<f 12x f 12x f', pitch, yaw, 25.0))
        mem.write(cam_inst + 0x150, struct.pack('<3f', *piv_g))
        mem.write(cam_inst + 0x160, struct.pack('<3f', math.cos(yaw), 0.0, -math.sin(yaw)))
        mem.write(cam_inst + 0x170, struct.pack('<3f', 0.354, 0.707, 0.612))
        mem.write(cam_inst + 0x180, struct.pack('<3f', 0.354, -0.707, 0.612))
        mem.write(cam_inst + 0x190, struct.pack('<3f', *eye_g))

        # Selection component (+0x440 -> hovered +0x260, selected +0x268)
        p440 = 0x17700AB00D8
        sw1 = 0x177278E9430  # Catalog system "WISE J004945"
        sw2 = 0x177278E9500  # CustomDB system "Rohini"
        sw3 = 0x177278E95D0  # Procedural system "Wregoeu ..."
        mem.alloc(p440, 0x2A0)
        mem.write(cam_inst + 0x440, struct.pack('<Q', p440))
        mem.write(p440 + 0x260, struct.pack('<QQ', sw3, sw1))

        # Catalog string + StarRecords
        cat_str_ptr = 0x1771115092F  # intentionally unaligned (packed string arena!)
        mem.alloc(0x17711150920, 0x60)
        mem.write(cat_str_ptr, b'WISE J004945\x00')

        rec1 = 0x177223E0440
        rec2 = 0x177223E04B0
        rec3 = 0x177223E0520
        for sw_p, addr, rec_p in (
            (sw1, 0x000004E120004B48, rec1),
            (sw2, 0x0000025235FF983A, rec2),
            (sw3, 0x0000049C280025A1, rec3),
        ):
            mem.alloc(sw_p, 0x80)
            mem.write(sw_p + 0x20, struct.pack('<I 4x Q Q Q', 2, addr, 0x177183FF960, rec_p))
            mem.alloc(rec_p, 0x60)

        # StarRecord 1: WISE J004945 (class T = enum 8), catalog string ptr
        mem.write(rec1, struct.pack('<QQ', 0x000004E120004B48, cat_str_ptr))
        mem.write(rec1 + 0x40, struct.pack('<HHHH', 8, 0x0134, 0x0125, 0x00A8))

        # StarRecord 2: Rohini (class K = enum 4), no catalog ptr -> hits customDB!
        mem.write(rec2, struct.pack('<QQ', 0x0000025235FF983A, 0))
        mem.write(rec2 + 0x40, struct.pack('<HHHH', 4, 100, 200, 300))

        # StarRecord 3: Procedural (class M = enum 5), far outside Sol region sphere
        mem.write(rec3, struct.pack('<QQ', 0x0000049C280025A1, 0))
        mem.write(rec3 + 0x40, struct.pack('<HHHH', 5, 10, 20, 30))

        # What belongs to another star, and Frontier's own test systems, are not stars of the map.
        companion, test_system, test_name = 0x177223E0590, 0x177223E0600, 0x17711150A00
        for rec_p in (companion, test_system):
            mem.alloc(rec_p, 0x60)
        mem.alloc(test_name, 0x60)
        mem.write(test_name, b'TestRender\x00')
        mem.write(companion, struct.pack('<QQ', 0x000024E120004B48, cat_str_ptr))
        mem.write(companion + 0x40, struct.pack('<HHHH', 8, 0x0134, 0x0125, 0x00A8))
        mem.write(test_system, struct.pack('<QQ', 0x000044E120004B48, test_name))
        mem.write(test_system + 0x40, struct.pack('<HHHH', 8, 0x0134, 0x0125, 0x00A8))
        for rec_p in (rec1, rec2, rec3, test_system):
            mem.write(rec_p + 0x24, struct.pack('<i', -1))
        mem.write(companion + 0x24, struct.pack('<i', 7))

        # The table of cells: one bucket, so that every entry is in the same chain.
        buckets, base = 0x17730000000, 0x17730001000
        mem.alloc(buckets, 0x40)
        mem.write(system_inst + 0xB0, struct.pack('<QQ', buckets, 1))
        cells = ((0x000004E120004B48, (rec1, companion, test_system)), (0x0000025235FF983A, (rec2,)), (0x0000049C280025A1, (rec3,)))
        mem.write(buckets, struct.pack('<Q', base))
        for idx, (addr, records) in enumerate(cells):
            entry = base + idx * 0x1000
            cell, pointers = entry + 0x100, entry + 0x800
            for place, size in ((entry, 0x20), (cell, 0x60), (pointers, 0x40)):
                mem.alloc(place, size)
            mem.write(entry, struct.pack('<QQQ', entry + 0x1000 if idx < 2 else buckets, cell_of_system(addr), cell))
            mem.write(cell + 0x20, struct.pack('<Q', cell_of_system(addr)))
            mem.write(cell + 0x30, struct.pack('<QQ', pointers, len(records)))
            mem.write(pointers, struct.pack(f'<{len(records)}Q', *records))

        # CustomDB at gfn + 0x140
        cdb_ptr = 0x17701A4DED8
        b_outer = 0x177114FD9A0
        node_outer = 0x17717547040
        b_inner = 0x17717547100
        node_inner = 0x17717547180
        custom_rec = 0x17712210C60
        custom_str = 0x17712210CE0
        mem.write(gfn_inst + 0x140, struct.pack('<Q', cdb_ptr))
        mem.alloc(cdb_ptr, 0xA0)
        mem.write(cdb_ptr + 0x40, struct.pack('<QQQQ', b_outer, 1, 0, 1))
        mem.alloc(b_outer, 0x30)
        mem.write(b_outer, struct.pack('<Q', node_outer))
        mem.alloc(node_outer, 0x60)
        mem.write(node_outer, struct.pack('<QQ QQQQ', b_outer, 0x0000025235FF983A, b_inner, 1, 0, 1))
        mem.alloc(b_inner, 0x30)
        mem.write(b_inner, struct.pack('<Q', node_inner))
        mem.alloc(node_inner, 0x60)
        mem.write(node_inner, struct.pack('<QQQ', b_inner, 0x0000025235FF983A, custom_rec))
        mem.alloc(custom_rec, 0x60)
        mem.alloc(custom_str, 0x40)
        mem.write(custom_str, b'Rohini\x00')
        mem.write(custom_rec + 0x08, struct.pack('<Q', custom_str))
        mem.write(custom_rec + 0x3C, struct.pack('<I', 0x8000))

        # SectorNameGenerator at [[gfn + 0xb0] + 0x180]
        p_b0 = 0x17700ADB8E0
        sgen = 0x17721BBA3A0
        mem.write(gfn_inst + 0xB0, struct.pack('<Q', p_b0))
        mem.alloc(p_b0, 0x240)
        mem.write(p_b0 + 0x180, struct.pack('<Q', sgen))
        mem.alloc(sgen, 0x100)
        arena = 0x1771C2EC980
        mem.alloc(arena, 0x100)
        mem.write(arena + 0x03, b'Wreg\x00')
        mem.write(arena + 0x10, b'oe\x00')
        t_init = 0x177216467F0
        t_cont = 0x17721910C60
        t_stop = 0x177215623A0
        mem.alloc(t_init, 0x40)
        mem.alloc(t_cont, 0x40)
        mem.alloc(t_stop, 0x40)
        mem.write(t_init, struct.pack('<QII', arena + 0x03, 100, 0))
        mem.write(t_cont, struct.pack('<QII', arena + 0x10, 10, 0))
        mem.write(t_stop, struct.pack('<QII', arena + 0x10, 1, 0))
        mem.write(sgen + 0x70, struct.pack('<QI', t_init, 1))
        mem.write(sgen + 0x80, struct.pack('<QI', t_cont, 1))
        mem.write(sgen + 0x90, struct.pack('<QI', t_cont, 1))
        mem.write(sgen + 0xA0, struct.pack('<QI', t_stop, 100000000))
        mem.write(sgen + 0xB0, struct.pack('<QI', t_stop, 100000000))

        return mem, {'cam': cam_inst}

    def test_synthetic_read_galaxy_map_3tier_naming_and_retry(self) -> None:
        mem, _ = self._build_synthetic_galaxy_map()
        sess = _FakeGalMapSession(mem, fail_first_swap=True)
        hub = DataFlowHub()

        near = (-15.0, -15.0, -10.0)
        snap = hub.read_galaxy_map(sess, {'pid': 100, 'creation': '1', 'build_id': BUILD_ID}, around=near, radius=5.0, systems=ASKED)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertAlmostEqual(snap.camera.yaw_deg, 30.0, places=2)
        self.assertEqual(snap.camera.zoom, 25.0)
        self.assertAlmostEqual(snap.camera.pivot_pos[0], -10.0, places=3)

        # Only the real star that is near, and it says that the rest of the space around was not there to read.
        self.assertEqual([(s.star_system, s.name_source, s.star_class) for s in snap.stars], [('WISE J004945', 'catalog', 'T')])
        self.assertAlmostEqual(snap.stars[0].star_pos[0], -15.375, places=4)
        self.assertEqual(snap.around, near)
        self.assertFalse(snap.all_loaded)

        self.assertEqual(snap.ship_system, ASKED[0])

        # The systems that were asked for, the one under the map's centre and the one that is picked.
        found = {s.system_address: s for s in snap.systems}
        self.assertEqual(set(found), {*ASKED, 0x000004E120004B48})
        self.assertEqual(snap.camera.selected_system_address, 0x000004E120004B48)
        self.assertEqual(snap.camera.hovered_system_address, 0x0000049C280025A1)
        self.assertEqual((found[ASKED[0]].star_system, found[ASKED[0]].name_source, found[ASKED[0]].star_class), ('Rohini', 'custom_db', 'G'))
        self.assertEqual(found[ASKED[1]].name_source, 'procedural')
        self.assertTrue(found[ASKED[1]].star_system.startswith('Wrego'))

    def test_names_agree_with_names_the_game_stores(self) -> None:
        # Region corners and stored names from 4.5.0.2, and the address of Beagle Point as players publish it.
        core = ((49985.0, 40985.0, 24105.0, 2500.0, 'Core Sys Sector', (1597920, 1309920, 769760)),)
        address = 4999 << 30 | 4095 << 17 | 2412 << 3
        self.assertEqual(resolve_procedural_system_name(address, 49996.5, 40958.3, 24125.5, None, core)[0], 'Core Sys Sector EB-O a6-0')
        alrai = ((49987.0, 40959.0, 24148.0, 1e4, 'Alrai Sector', (1596044, 1310029, 771304)),)
        address = 4998 << 30 | 4095 << 17 | 2414 << 3
        self.assertEqual(resolve_procedural_system_name(address, 49987.2, 40958.8, 24148.4, None, alrai)[0], 'Alrai Sector XI-T a3-0')
        tables = {'init': (('X', 10),), 'after_cons': (), 'thresh_cons': 0}
        self.assertTrue(resolve_procedural_system_name(81973396946, 48873.4, 40850.8, 89374.7, tables, ())[0].endswith(' ZQ-L c24-0'))

    def test_an_inhabited_system_without_a_stored_name_gets_its_own(self) -> None:
        mem, _ = self._build_synthetic_galaxy_map()
        system_inst, first, second, table, text = 0x17700AC0080, 0x17740000000, 0x17740001000, 0x17740002000, 0x17740009001
        mem.write(system_inst + 0x128, struct.pack('<Q', first))
        for place, size in ((first, 0x400), (second, 0x40), (table, 0x200), (0x17740009000, 0x60)):
            mem.alloc(place, size)
        mem.write(first + 0x328, struct.pack('<Q', second))
        mem.write(second, struct.pack('<QQ', table, 2))
        mem.write(table, struct.pack('<QQq', 5, 0, -1))
        mem.write(table + 0x70, struct.pack('<QQq', ASKED[1], text, 3))
        mem.write(text, b'Arare\x00')
        game = {'pid': 100, 'creation': '1', 'build_id': BUILD_ID}
        reader = NativeGalaxyMapReader()
        for _ in range(2):  # read, and kept
            names = {s.star_system for s in reader.read_galaxy_map(_FakeGalMapSession(mem), game, systems=ASKED).systems}
            self.assertEqual(names, {'WISE J004945', 'Rohini', 'Arare'})
        mem.write(table, struct.pack('<QQq', 5, 0, 1000))  # another kind of table: no names from it
        names = {s.star_system for s in NativeGalaxyMapReader().read_galaxy_map(_FakeGalMapSession(mem), game, systems=ASKED).systems}
        self.assertNotIn('Arare', names)

    def test_kept_cells_say_the_same_and_an_id_that_is_not_loaded_is_left_out(self) -> None:
        mem, _ = self._build_synthetic_galaxy_map()
        reader, game = NativeGalaxyMapReader(), {'pid': 100, 'creation': '1', 'build_id': BUILD_ID}
        first, second = (reader.read_galaxy_map(_FakeGalMapSession(mem), game, systems=(*ASKED, 0x123456789B)) for _ in range(2))
        self.assertEqual(first.systems, second.systems)
        self.assertEqual(len(first.systems), 3)

    def test_reads_a_cell_again_that_the_game_unloaded_and_loaded_elsewhere(self) -> None:
        # The list of the cell keeps its place and length, but the star record is somewhere else. What was kept must not fail for good.
        from native.menu_watch_probe import PacketAnchorChanged

        class Checked(_FakeGalMapSession):
            """Refuses a pointer that has changed, as the collector does."""

            def read(self, address, size, owner_slot, expected_owner, span):
                if self.packet_id is None:
                    raise ValueError('watch_read_invalid')
                if struct.unpack('<Q', self._mem.read_bytes(owner_slot, 8))[0] != expected_owner:
                    self.packet_id = None
                    raise PacketAnchorChanged(1)
                return super().read(address, size, owner_slot, expected_owner, span)

        mem, _ = self._build_synthetic_galaxy_map()
        reader, game = NativeGalaxyMapReader(), {'pid': 100, 'creation': '1', 'build_id': BUILD_ID}
        first = reader.read_galaxy_map(Checked(mem), game, systems=ASKED)
        old, new = 0x177223E0440, 0x177223F0000
        mem.alloc(new, 0x60)
        mem.write(new, mem.read_bytes(old, 0x60))
        mem.write(0x17730001800, struct.pack('<Q', new))
        mem.write(old, b'\xdd' * 0x60)
        self.assertEqual(reader.read_galaxy_map(Checked(mem), game, systems=ASKED).systems, first.systems)

    def test_a_cell_that_is_not_what_its_entry_says_gives_no_answer(self) -> None:
        mem, _ = self._build_synthetic_galaxy_map()
        mem.write(0x17730001100 + 0x20, struct.pack('<Q', 1))
        reader = NativeGalaxyMapReader()
        self.assertIsNone(reader.read_galaxy_map(_FakeGalMapSession(mem), {'build_id': BUILD_ID}, systems=ASKED))

    def test_cells_around_a_place_hold_the_place_at_every_size(self) -> None:
        # Arima, from the journal, with the address the game gives it
        ids = cells_around((26.09375, -25.3125, 31.15625), 1.0)
        self.assertIn(cell_of_system(5370319620968), ids)
        self.assertEqual({i & 7 for i in ids}, set(range(8)))
        self.assertEqual(cell_id(0, 5001, 4095, 2413), cell_of_system(5370319620968))

    def test_unvalidated_packet_does_not_commit_naming_caches_before_retry(self) -> None:
        from native.data_flow.galaxy_map_reader import NativeGalaxyMapReader
        from native.menu_watch_probe import PacketAnchorChanged

        mem, _ = self._build_synthetic_galaxy_map()
        sess = _FakeGalMapSession(mem, fail_first_swap=False)
        reader = NativeGalaxyMapReader()
        game = {'pid': 100, 'creation': '1', 'build_id': BUILD_ID}

        orig_end = sess.end_retry
        end_calls = [0]

        def flaky_end():
            end_calls[0] += 1
            if end_calls[0] == 1:
                return {'validated': False}
            return orig_end()

        sess.end_retry = flaky_end
        orig_load = reader._load_customdb_map
        load_calls = [0]

        def flaky_load(s, p, slot):
            load_calls[0] += 1
            if load_calls[0] == 1:
                return {}, False
            if load_calls[0] == 2:
                raise PacketAnchorChanged('swap_mid_customdb')
            return orig_load(s, p, slot)

        reader._load_customdb_map = flaky_load
        snap = reader.read_galaxy_map(sess, game, max_attempts=3, systems=ASKED)
        self.assertIsNotNone(snap)
        assert snap is not None
        by_name = {s.star_system: s for s in snap.systems}
        self.assertIn('Rohini', by_name)
        self.assertEqual(by_name['Rohini'].name_source, 'custom_db')
        self.assertIsNotNone(reader._regions_center)
        self.assertIn(0x0000025235FF983A, reader._custom_names)
        self.assertEqual(load_calls[0], 3)

        # Standalone unvalidated end_retry must not populate _regions_center or _custom_names.
        reader2 = NativeGalaxyMapReader()
        sess2 = _FakeGalMapSession(mem, fail_first_swap=False)
        sess2.end_retry = lambda: {'validated': False}
        self.assertIsNone(reader2.read_galaxy_map(sess2, game, max_attempts=1))
        self.assertIsNone(reader2._regions_center)
        self.assertEqual(reader2._custom_names, {})
        self.assertIsNone(reader2._phoneme_tables)

    def test_non_finite_camera_params_rejected_without_poisoning_cache(self) -> None:
        from native.data_flow.galaxy_map_reader import NativeGalaxyMapReader

        mem, addrs = self._build_synthetic_galaxy_map()
        cam_inst = addrs['cam']
        mem.write(cam_inst + 0xE0 + 0x20, struct.pack('<f', float('nan')))
        sess = _FakeGalMapSession(mem)
        reader = NativeGalaxyMapReader()
        game = {'pid': 100, 'creation': '1', 'build_id': BUILD_ID}
        self.assertIsNone(reader.read_galaxy_map(sess, game, max_attempts=1))
        self.assertIsNone(reader._regions_center)

        # Non-finite pivot also fails closed.
        mem.write(cam_inst + 0xE0 + 0x20, struct.pack('<f', 25.0))
        mem.write(cam_inst + 0x150, struct.pack('<fff', float('nan'), 0.0, 0.0))
        self.assertIsNone(reader.read_galaxy_map(sess, game, max_attempts=1))
        self.assertIsNone(reader._regions_center)


if __name__ == '__main__':
    unittest.main()
