"""Pure read-only native Galaxy Map 3D camera, stars around a place, and naming reader."""
from __future__ import annotations

import math
import struct
import time
from typing import Any

from elite_access.native_client import NativeReadError
from native.datastore_bridge import _is_plausible_user_ptr, _read_chunked
from native.menu_watch_probe import PacketAnchorChanged
from native.ui_root import CobraComponentPoolSpec, CobraPoolRegistry

from .models import (
    GalaxyMapCameraView,
    GalaxyMapSnapshot,
    GalaxyMapStarView,
)
from .route_reader import (
    _SOL_ORIGIN,
    decode_route_star_pos,
)
from .star_index import NOT_REAL, IndexedStar, StarIndex, cell_of_system, cells_around

KNOWN_GALAXY_MAP_POOLS_BY_BUILD: dict[str, tuple[CobraComponentPoolSpec, ...]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': (
        CobraComponentPoolSpec('GalaxySystem', 0x60A6460, vtable_rva=0x55F1A58),
        CobraComponentPoolSpec('StellarForgeLiveManager', 0x60A71E0, vtable_rva=0x55F6178),
        CobraComponentPoolSpec('GalaxyMapCamera', 0x60A24C0, vtable_rva=0x55E3288),
        CobraComponentPoolSpec('GalaxyForgeNaming', 0x5FC90D0, vtable_rva=0x55F7A60),
    ),
}
_POOL_SPECS_BY_NAME: dict[str, dict[str, CobraComponentPoolSpec]] = {
    bid: {sp.name: sp for sp in specs}
    for bid, specs in KNOWN_GALAXY_MAP_POOLS_BY_BUILD.items()
}

_MAX_USER_VA = 0x7FFF00000000
_MIN_USER_VA = 0x10000
_VOWELS = frozenset('AEIOUYaeiouy')
_REGION_RESCAN_DISTANCE_LY = 250.0
_REGION_CAPTURE_RADIUS_LY = 1000.0
_REGION_MOST_NODES = 4000  # 4.5.0.2 has 620


def is_galaxy_map_build_supported(build_id: str | None) -> bool:
    """Return True only for builds with verified Galaxy Map pool/struct offsets."""
    return isinstance(build_id, str) and build_id in KNOWN_GALAXY_MAP_POOLS_BY_BUILD


def _is_user_va(ptr: int) -> bool:
    """Validate unaligned user-space pointers (including packed string arenas)."""
    return _MIN_USER_VA <= ptr < _MAX_USER_VA


def wang_hash_u64(key: int) -> int:
    """Thomas Wang 64-bit integer mix used by Frontier hash tables."""
    key &= 0xFFFFFFFFFFFFFFFF
    not_k = (~key) & 0xFFFFFFFFFFFFFFFF
    rcx = (((key << 0x12) & 0xFFFFFFFFFFFFFFFF) + not_k) & 0xFFFFFFFFFFFFFFFF
    rax = rcx ^ (rcx >> 0x1F)
    rcx = (rax * 0x15) & 0xFFFFFFFFFFFFFFFF
    rax = rcx ^ (rcx >> 0xB)
    rcx = (rax * 0x41) & 0xFFFFFFFFFFFFFFFF
    rax = rcx ^ (rcx >> 0x16)
    return rax & 0xFFFFFFFF


def unpack_star_record_pos(packed_key: int, sx: int, sy: int, sz: int) -> tuple[float, float, float]:
    """Unpack StarRecord raw galactic grid coordinates (gx, gy, gz) in Ly."""
    lvl = packed_key & 7
    bx = ((packed_key >> 3) << lvl) & 0x3FFF
    by = ((packed_key >> (17 - lvl)) << lvl) & 0x1FFF
    cl_eff = (0x1E - 2 * lvl) & 0x3F
    bz = ((packed_key >> cl_eff) << lvl) & 0x3FFF
    return (
        (bz * 320 + sx) * 0.03125,
        (by * 320 + sy) * 0.03125,
        (bx * 320 + sz) * 0.03125,
    )


def decode_system_address_coords(sys_addr: int) -> tuple[int, int, int, int, int, int]:
    """Decode Frontier 64-bit SystemAddress into (lvl, n2, bx, by, bz, sector_id)."""
    lvl = sys_addr & 7
    n2_mask = (1 << (11 + 3 * lvl)) - 1
    n2 = (sys_addr >> (44 - 3 * lvl)) & n2_mask
    bx = ((sys_addr >> (30 - 2 * lvl)) << lvl) & 0x3FFF
    by = ((sys_addr >> (17 - lvl)) << lvl) & 0x1FFF
    bz = ((sys_addr >> 3) << lvl) & 0x3FFF
    sector_id = ((bz >> 7) << 14) | ((by >> 7) << 7) | (bx >> 7)
    return lvl, n2, bx, by, bz, sector_id


def format_boxel_suffix(idx_val: int, lvl: int, n2: int) -> str:
    """Format Elite's 26^3 boxel triple + mass code suffix (e.g. ``CF-M b2``)."""
    n1, d = divmod(idx_val, 17576)
    c1 = chr(65 + d % 26)
    d //= 26
    c2 = chr(65 + d % 26)
    d //= 26
    c3 = chr(65 + d % 26)
    first = f'{n1}-' if n1 else ''  # the game writes d127 and not d0-127
    return f'{c1}{c2}-{c3} {chr(97 + lvl)}{first}{n2}'


def generate_word_4d51360(val: int, tables: dict[str, Any]) -> str:
    """Generate one sector word from Frontier's weighted phoneme transition tables."""
    tbl = tables['init']
    r9d = val
    out: list[str] = []
    for _ in range(16):
        if not tbl:
            break
        total = tbl[-1][1]
        if total <= 0:
            break
        q = r9d // total
        rem = r9d % total
        lo_cum, hi_cum, picked = 0, tbl[0][1], tbl[0][0]
        for idx, (word, cum) in enumerate(tbl):
            if cum > rem:
                picked = word
                hi_cum = cum
                lo_cum = tbl[idx - 1][1] if idx > 0 else 0
                break
        if not picked:
            break
        out.append(picked)
        r9d = (hi_cum - lo_cum) * q - lo_cum + rem
        if picked[0] in _VOWELS:
            stop_tbl = tables.get('stop_vowel') or ()
            if r9d < tables.get('thresh_vowel', 0) and r9d < len(stop_tbl):
                end_tok = stop_tbl[r9d][0]
                if end_tok:
                    out.append(end_tok)
                break
            tbl = tables.get('after_vowel') or ()
        else:
            stop_tbl = tables.get('stop_cons') or ()
            if r9d < tables.get('thresh_cons', 0) and r9d < len(stop_tbl):
                end_tok = stop_tbl[r9d][0]
                if end_tok:
                    out.append(end_tok)
                break
            tbl = tables.get('after_cons') or ()
    return ''.join(out)


def generate_sector_name_4d50e40(sector_id: int, tables: dict[str, Any]) -> str:
    """Generate the procedural 1- or 2-word sector name for ``sector_id``."""
    eax = (sector_id * 0x1001) & 0xFFFFFFFF
    r9 = eax ^ (eax >> 0x16)
    eax = (r9 * 0x11) & 0xFFFFFFFF
    r9 = eax ^ (eax >> 9)
    eax = (r9 * 0x401) & 0xFFFFFFFF
    r8 = eax ^ (eax >> 2)
    eax = (r8 * 0x81) & 0xFFFFFFFF
    h = eax ^ (eax >> 0xC)
    div = 1 if sector_id < 0x4000 else 2
    num_words = (h % div) + 1
    words = [0, 0]
    tmp = sector_id
    r8_i = 0
    r9_i = 0
    while tmp:
        words[r8_i] |= (tmp & 1) << r9_i
        if r8_i + 1 < num_words:
            r8_i += 1
        else:
            r8_i = 0
            r9_i += 1
        tmp >>= 1
    w1 = generate_word_4d51360(words[0], tables)
    if num_words >= 2:
        w2 = generate_word_4d51360(words[1], tables)
        return f'{w1} {w2}' if w2 else w1
    return w1


def resolve_procedural_system_name(
    sys_addr: int,
    gx: float,
    gy: float,
    gz: float,
    phoneme_tables: dict[str, Any] | None,
    regions: tuple[tuple[float, float, float, float, str, tuple[int, int, int]], ...],
) -> tuple[str, str]:
    """Resolve Tier-3 region-sphere or procedural sector system name."""
    lvl, n2, bx, by, bz, sector_id = decode_system_address_coords(sys_addr)
    best_reg = None
    for cx, cy, cz, rsq, rname, rxyz in regions:
        if (gx - cx) ** 2 + (gy - cy) ** 2 + (gz - cz) ** 2 < rsq:
            if best_reg is None or rsq < best_reg[0]:
                best_reg = (rsq, rname, rxyz)
    if best_reg is not None:
        _, sec_name, (rx, ry, rz) = best_reg
        # Cells count from the one that holds the corner of the region. Compared with the names the game stores, 2026-12-26.
        edge = 320 << lvl
        x, y, z = ((b >> lvl) - corner // edge for b, corner in ((bx, rx), (by, ry), (bz, rz)))
        idx_reg = ((z & 0x7F) << 14) | ((y & 0x7F) << 7) | (x & 0x7F)
        return f'{sec_name} {format_boxel_suffix(idx_reg, lvl, n2)}', 'region'
    if phoneme_tables:
        sec_name = generate_sector_name_4d50e40(sector_id, phoneme_tables)
        box_x = (bx >> lvl) & (0x7F >> lvl)
        box_y = (by >> lvl) & (0x7F >> lvl)
        box_z = (bz >> lvl) & (0x7F >> lvl)
        idx_zyx = box_x + (box_y << 7) + (box_z << 14)
        return f'{sec_name} {format_boxel_suffix(idx_zyx, lvl, n2)}', 'procedural'
    return '', 'unknown'


class NativeGalaxyMapReader:
    """Stateful read-only reader for Galaxy Map camera, stars around a place, and naming tables."""

    def __init__(self) -> None:
        self._registry = CobraPoolRegistry(KNOWN_GALAXY_MAP_POOLS_BY_BUILD)
        self._identity: tuple[str, int] | None = None
        self._phoneme_tables: dict[str, Any] | None = None
        self._regions_center: tuple[float, float, float] | None = None
        self._regions: tuple[tuple[float, float, float, float, str, tuple[int, int, int]], ...] = ()
        self._custom_names: dict[int, str] = {}
        self._index = StarIndex(wang_hash_u64, unpack_star_record_pos)

    def invalidate(self) -> None:
        self._registry.invalidate()
        self._identity = None
        self._phoneme_tables = None
        self._regions_center = None
        self._regions = ()
        self._custom_names = {}
        self._index.invalidate()

    def _pool_anchor(self, mb: int, build_id: str, name: str, inst: int) -> tuple[int, int]:
        spec = _POOL_SPECS_BY_NAME[build_id][name]
        cached = self._registry._slot_cache.get(name)
        slab = cached[0] if cached is not None else (inst - spec.instance_offset)
        return mb + spec.pool_rva + spec.slab_offset, slab

    @staticmethod
    def _read_cstr_safe(session, slot: int, ptr: int, anchor: int) -> str:
        if not _is_user_va(ptr):
            return ''
        try:
            raw = session.read(ptr, 48, slot, anchor, 0x60)
            return raw.split(b'\x00', 1)[0].decode('utf-8', 'replace')
        except (NativeReadError, PacketAnchorChanged, ValueError):
            return ''

    def _load_phoneme_tables(self, session, p_b0: int, gfn: int) -> dict[str, Any] | None:
        if not _is_plausible_user_ptr(p_b0):
            return None
        sub = session.read(p_b0, 0x200, gfn + 0xB0, p_b0, 0x240)
        sgen_ptr = struct.unpack_from('<Q', sub, 0x180)[0]
        if not _is_plausible_user_ptr(sgen_ptr):
            return None
        sgen = session.read(sgen_ptr, 0xC8, p_b0 + 0x180, sgen_ptr, 0x100)
        specs = (
            ('init', 0x70),
            ('after_vowel', 0x80),
            ('after_cons', 0x90),
            ('stop_vowel', 0xA0),
            ('stop_cons', 0xB0),
        )
        tables: dict[str, Any] = {}
        for key, off in specs:
            ptr, cnt = struct.unpack_from('<QI', sgen, off)
            if not _is_plausible_user_ptr(ptr) or cnt <= 0 or cnt > 5000:
                tables[key] = ()
                continue
            tbuf = _read_chunked(session, ptr, cnt * 16, sgen_ptr + off, ptr, cnt * 16 + 0x20)
            ptrs_cums = [struct.unpack_from('<QI', tbuf, k * 16) for k in range(cnt)]
            valid_ptrs = [(k, sp) for k, (sp, _) in enumerate(ptrs_cums) if _is_user_va(sp)]
            if not valid_ptrs:
                tables[key] = ()
                continue
            idx_min, min_p = min(valid_ptrs, key=lambda kv: kv[1])
            max_p = max(sp for _, sp in valid_ptrs)
            if max_p - min_p < 4096:
                blk = _read_chunked(
                    session, min_p, (max_p - min_p) + 32, ptr + idx_min * 16, min_p, (max_p - min_p) + 0x60,
                )
                tables[key] = tuple(
                    (
                        blk[sp - min_p:].split(b'\x00', 1)[0].decode('utf-8', 'replace')
                        if _is_user_va(sp)
                        else '',
                        cum,
                    )
                    for sp, cum in ptrs_cums
                )
            else:
                tables[key] = tuple(
                    (self._read_cstr_safe(session, ptr + k * 16, sp, sp), cum)
                    for k, (sp, cum) in enumerate(ptrs_cums)
                )
        tables['thresh_vowel'] = struct.unpack_from('<I', sgen, 0xA8)[0]
        tables['thresh_cons'] = struct.unpack_from('<I', sgen, 0xB8)[0]
        return tables

    def _scan_region_octree(
        self,
        session,
        gfn: int,
        gfn_buf: bytes,
        cam_gxyz: tuple[float, float, float],
    ) -> tuple[tuple[tuple[float, float, float, float, str, tuple[int, int, int]], ...], bool]:
        r_children = struct.unpack_from('<8Q', gfn_buf, 0x1C0 + 0x18)
        visited: set[int] = set()
        stack: list[tuple[int, int]] = [
            (child, gfn + 0x1C0 + 0x18 + idx * 8)
            for idx, child in enumerate(r_children)
            if _is_plausible_user_ptr(child)
        ]
        found: list[tuple[float, float, float, float, str, tuple[int, int, int]]] = []
        complete = True
        nodes_done = 0
        cx0, cy0, cz0 = cam_gxyz
        capture_sq = _REGION_CAPTURE_RADIUS_LY ** 2
        while stack and nodes_done < _REGION_MOST_NODES:
            np, slot = stack.pop()
            if np in visited or not _is_plausible_user_ptr(np):
                continue
            visited.add(np)
            nodes_done += 1
            try:
                nb = session.read(np, 0x70, slot, np, 0xA0)
            except NativeReadError:
                complete = False
                continue
            cur_it = struct.unpack_from('<Q', nb, 0x10)[0]
            cur_slot = np + 0x10
            sentinel = np + 0x10
            for _ in range(32):
                if not _is_plausible_user_ptr(cur_it) or cur_it == sentinel or cur_it == np:
                    break
                try:
                    itb = session.read(cur_it, 0x58, cur_slot, cur_it, 0x80)
                except NativeReadError:
                    complete = False
                    break
                nxt_it = struct.unpack_from('<Q', itb, 0x18)[0]
                cx, cy, cz, rsq = struct.unpack_from('<ffff', itb, 0x38)
                desc_p = struct.unpack_from('<Q', itb, 0x50)[0]
                dist_sq = (cx - cx0) ** 2 + (cy - cy0) ** 2 + (cz - cz0) ** 2
                if dist_sq < max(rsq * 2.0, capture_sq) and _is_plausible_user_ptr(desc_p):
                    try:
                        db = session.read(desc_p, 0x28, cur_it + 0x50, desc_p, 0x40)
                        name_p = struct.unpack_from('<Q', db, 0)[0]
                        rx, ry, rz = struct.unpack_from('<iii', db, 0x18)
                        rname = self._read_cstr_safe(session, desc_p, name_p, name_p)
                        if rname:
                            found.append((cx, cy, cz, rsq, rname, (rx, ry, rz)))
                    except NativeReadError:
                        complete = False
                cur_slot = cur_it + 0x18
                cur_it = nxt_it
            for idx, child in enumerate(struct.unpack_from('<8Q', nb, 0x18)):
                if _is_plausible_user_ptr(child):
                    stack.append((child, np + 0x18 + idx * 8))
        return tuple(found), (complete and not stack)

    def _load_customdb_map(
        self,
        session,
        cdb_ptr: int,
        gfn_p140_slot: int,
    ) -> tuple[dict[int, str], bool]:
        """Load custom-renamed procedural system overrides into a ``({SystemAddress: name}, complete)`` pair."""
        out: dict[int, str] = {}
        if not _is_plausible_user_ptr(cdb_ptr):
            return out, True
        try:
            cdb = session.read(cdb_ptr, 0x80, gfn_p140_slot, cdb_ptr, 0xA0)
            buckets_ptr, cap, _, cnt = struct.unpack_from('<QQQQ', cdb, 0x40)
            if not _is_plausible_user_ptr(buckets_ptr) or cap == 0 or cnt == 0 or cap > 8192:
                return out, True
            raw_b = _read_chunked(session, buckets_ptr, cap * 8, cdb_ptr + 0x40, buckets_ptr, cap * 8 + 0x20)
            outer_nodes: list[tuple[int, int]] = []
            for idx in range(cap):
                slot = buckets_ptr + idx * 8
                node = struct.unpack_from('<Q', raw_b, idx * 8)[0]
                if node != slot and _is_plausible_user_ptr(node):
                    outer_nodes.append((slot, node))
            visited_outer: set[int] = set()
            inner_maps: list[tuple[int, int, int]] = []
            while outer_nodes:
                next_outer: list[tuple[int, int]] = []
                for ch in range(0, len(outer_nodes), 64):
                    chunk = outer_nodes[ch:ch + 64]
                    blobs = session.read_batch([(n, 0x40, sl, n, 0x60) for sl, n in chunk])
                    for (sl, n), nb in zip(chunk, blobs):
                        visited_outer.add(n)
                        nxt, _, ib_ptr, ib_cap, _, ib_cnt = struct.unpack_from('<QQ QQQQ', nb, 0)
                        if ib_cnt > 0 and ib_cap > 0 and ib_cap <= 4096 and _is_plausible_user_ptr(ib_ptr):
                            inner_maps.append((n + 0x10, ib_ptr, ib_cap))
                        in_buckets = buckets_ptr <= nxt < buckets_ptr + cap * 8
                        if not in_buckets and _is_plausible_user_ptr(nxt) and nxt not in visited_outer:
                            next_outer.append((n, nxt))
                outer_nodes = next_outer[:512]
            inner_nodes: list[tuple[int, int, int, int]] = []
            for ib_owner, ib_ptr, ib_cap in inner_maps:
                rb2 = _read_chunked(session, ib_ptr, ib_cap * 8, ib_owner, ib_ptr, ib_cap * 8 + 0x20)
                for j in range(ib_cap):
                    s2 = ib_ptr + j * 8
                    n2 = struct.unpack_from('<Q', rb2, j * 8)[0]
                    if n2 != s2 and _is_plausible_user_ptr(n2):
                        inner_nodes.append((s2, n2, ib_ptr, ib_cap))
            rec_items: list[tuple[int, int, int]] = []
            visited_inner: set[int] = set()
            while inner_nodes:
                next_inner: list[tuple[int, int, int, int]] = []
                for ch in range(0, len(inner_nodes), 64):
                    chunk = inner_nodes[ch:ch + 64]
                    blobs = session.read_batch([(n, 0x28, sl, n, 0x60) for sl, n, _, _ in chunk])
                    for (sl, n, ib_ptr, ib_cap), nb2 in zip(chunk, blobs):
                        visited_inner.add(n)
                        nxt2, sys_addr, rec_ptr = struct.unpack_from('<QQQ', nb2, 0)
                        if sys_addr > 0 and _is_plausible_user_ptr(rec_ptr):
                            rec_items.append((sys_addr, n + 0x10, rec_ptr))
                        in_ib = ib_ptr <= nxt2 < ib_ptr + ib_cap * 8
                        if not in_ib and _is_plausible_user_ptr(nxt2) and nxt2 not in visited_inner:
                            next_inner.append((n, nxt2, ib_ptr, ib_cap))
                inner_nodes = next_inner[:512]
            name_reqs: list[tuple[int, int, int, int, int]] = []
            name_addrs: list[int] = []
            for ch in range(0, len(rec_items), 64):
                chunk = rec_items[ch:ch + 64]
                rec_blobs = session.read_batch([(rp, 0x44, sl, rp, 0x60) for _, sl, rp in chunk])
                for (sys_addr, _, rp), rec in zip(chunk, rec_blobs):
                    rn_p = struct.unpack_from('<Q', rec, 8)[0]
                    rf = struct.unpack_from('<I', rec, 0x3C)[0]
                    if ((rf >> 15) & 1) and _is_user_va(rn_p):
                        name_reqs.append((rn_p, 48, rp + 8, rn_p, 0x60))
                        name_addrs.append(sys_addr)
            for ch in range(0, len(name_reqs), 64):
                sblobs = session.read_batch(name_reqs[ch:ch + 64])
                for sys_addr, sblob in zip(name_addrs[ch:ch + 64], sblobs):
                    s = sblob.split(b'\x00', 1)[0].decode('utf-8', 'replace')
                    if s:
                        out[sys_addr] = s
        except (NativeReadError, ValueError):
            return out, False
        return out, True

    def _read_camera(
        self,
        session,
        mb: int,
        build_id: str,
        cam_inst: int,
    ) -> tuple[GalaxyMapCameraView, tuple[float, float, float]]:
        os_c, sl_c = self._pool_anchor(mb, build_id, 'GalaxyMapCamera', cam_inst)
        cbuf = session.read(cam_inst, 0x460, os_c, sl_c, (cam_inst - sl_c) + 0x4C0)
        yaw_rad, zoom = struct.unpack_from('<f 12x f', cbuf, 0xF0)
        piv_g = struct.unpack_from('<fff', cbuf, 0x150)
        if not (math.isfinite(yaw_rad) and math.isfinite(zoom)):
            raise ValueError('non_finite_camera_params')
        if not all(math.isfinite(c) for c in piv_g):
            raise ValueError('non_finite_camera_pivot')
        piv_sol = decode_route_star_pos(*piv_g) or (0.0, 0.0, 0.0)

        hovered_addr: int | None = None
        selected_addr: int | None = None
        p440 = struct.unpack_from('<Q', cbuf, 0x440)[0]
        if _is_plausible_user_ptr(p440):
            try:
                p_hov, p_sel = struct.unpack('<QQ', session.read(p440 + 0x260, 16, cam_inst + 0x440, p440, 0x2A0))
                if _is_plausible_user_ptr(p_hov):
                    sw = session.read(p_hov, 0x30, p440 + 0x260, p_hov, 0x50)
                    st_v, addr_v = struct.unpack_from('<I 4x Q', sw, 0x20)
                    if st_v == 2 and addr_v > 0:
                        hovered_addr = addr_v
                if _is_plausible_user_ptr(p_sel):
                    sw = session.read(p_sel, 0x30, p440 + 0x268, p_sel, 0x50)
                    st_v, addr_v = struct.unpack_from('<I 4x Q', sw, 0x20)
                    if st_v == 2 and addr_v > 0:
                        selected_addr = addr_v
            except NativeReadError:
                pass

        cam_view = GalaxyMapCameraView(
            yaw_deg=math.degrees(yaw_rad),
            zoom=float(zoom),
            pivot_pos=piv_sol,
            hovered_system_address=hovered_addr,
            selected_system_address=selected_addr,
        )
        return cam_view, piv_g

    def _commit_naming_cache(self, staged: dict[str, Any]) -> None:
        if 'phoneme_tables' in staged:
            self._phoneme_tables = staged['phoneme_tables']
        if 'regions' in staged:
            self._regions = staged['regions']
        if 'custom_names' in staged:
            self._custom_names = staged['custom_names']
        if 'regions_center' in staged:
            self._regions_center = staged['regions_center']

    def _ship_system(self, session, mb: int, build_id: str, live: int | None) -> int | None:
        """The address of the system the ship is in, from the game's model of it (see ``native/surroundings.py``)."""
        if not live:
            return None
        slot, slab = self._pool_anchor(mb, build_id, 'StellarForgeLiveManager', live)
        model = struct.unpack('<Q', session.read(live + 0x5D0, 8, slot, slab, live - slab + 0x5E0))[0]
        if not _is_plausible_user_ptr(model):
            return None
        return struct.unpack('<Q', session.read(model + 0x258, 8, live + 0x5D0, model, 0x260))[0] or None

    def _named(self, session, stars: list[IndexedStar], anchor: tuple[int, int, int], phoneme_tables, regions, custom_names) -> dict[int, GalaxyMapStarView]:
        with_name = [s for s in stars if _is_user_va(s.name_ptr)]
        blobs = StarIndex._read(session, [(s.name_ptr, 48, s.record + 8, s.name_ptr, 0x60) for s in with_name])
        own = {s.system_address: b.split(b'\x00', 1)[0].decode('utf-8', 'replace') for s, b in zip(with_name, blobs)}
        lived_in = self._index.own_names(session, *anchor, [s.system_address for s in stars if not own.get(s.system_address)])
        out = {}
        for s in stars:
            name, source = own.get(s.system_address, ''), 'catalog'
            if not name:
                name, source = lived_in.get(s.system_address) or custom_names.get(s.system_address, ''), 'custom_db'
            if not name:
                name, source = resolve_procedural_system_name(s.system_address, *s.grid, phoneme_tables, regions)
            if name not in NOT_REAL:
                out[s.system_address] = GalaxyMapStarView(
                    system_address=s.system_address, star_system=name or f'0x{s.system_address:x}', star_class=s.star_class,
                    star_pos=s.star_pos, name_source=source)
        return out

    def _read_in_packet_core(
        self,
        session,
        game: dict[str, Any] | None,
        *,
        build_id: str | None = None,
        around: tuple[float, float, float] | None = None,
        radius: float = 0.0,
        systems: tuple[int, ...] = (),
    ) -> tuple[GalaxyMapSnapshot | None, dict[str, Any]]:
        """Read the camera, the asked, hovered and picked systems and the stars around a place, staging cache updates until validation."""
        staged: dict[str, Any] = {}
        bid = str(build_id or getattr(session, 'build_id', '') or (game.get('build_id') if isinstance(game, dict) else '') or '')
        if not is_galaxy_map_build_supported(bid):
            return None, staged
        mb = getattr(session, 'module_base', None)
        if not isinstance(mb, int) or mb <= 0:
            return None, staged
        cur_id = (bid, mb)
        if self._identity is not None and self._identity != cur_id:
            self.invalidate()
        self._identity = cur_id

        active = self._registry.resolve_active_components(session, {'build_id': bid, **(game or {})})
        cam_inst = active.get('GalaxyMapCamera')
        system_inst = active.get('GalaxySystem')
        gfn_inst = active.get('GalaxyForgeNaming')
        if not (cam_inst and system_inst):
            return None, staged

        cam_view, piv_g = self._read_camera(session, mb, bid, cam_inst)
        phoneme_tables = self._phoneme_tables
        regions = self._regions
        custom_names = self._custom_names
        piv_finite = all(math.isfinite(c) for c in piv_g)

        p_140 = 0
        if gfn_inst:
            os_gfn, sl_gfn = self._pool_anchor(mb, bid, 'GalaxyForgeNaming', gfn_inst)
            gfn_buf = session.read(gfn_inst, 0x3A0, os_gfn, sl_gfn, (gfn_inst - sl_gfn) + 0x400)
            p_b0 = struct.unpack_from('<Q', gfn_buf, 0xB0)[0]
            p_140 = struct.unpack_from('<Q', gfn_buf, 0x140)[0]
            if phoneme_tables is None:
                loaded_pt = self._load_phoneme_tables(session, p_b0, gfn_inst)
                if loaded_pt is not None:
                    phoneme_tables = loaded_pt
                    staged['phoneme_tables'] = loaded_pt
            center = self._regions_center
            need_regions = (
                center is None
                or not all(math.isfinite(c) for c in center)
                or (piv_finite and math.dist(center, piv_g) >= _REGION_RESCAN_DISTANCE_LY)
            )
            if need_regions and piv_finite:
                loaded_regions, regions_ok = self._scan_region_octree(session, gfn_inst, gfn_buf, piv_g)
                loaded_custom, custom_ok = self._load_customdb_map(session, p_140, gfn_inst + 0x140)
                regions = loaded_regions
                custom_names = loaded_custom
                if regions_ok and custom_ok:
                    staged['regions'] = loaded_regions
                    staged['custom_names'] = loaded_custom
                    staged['regions_center'] = piv_g

        ship_system = self._ship_system(session, mb, bid, active.get('StellarForgeLiveManager'))
        asked = {a for a in (*systems, cam_view.hovered_system_address, cam_view.selected_system_address, ship_system) if a}
        near_ids = cells_around(around, radius) if around is not None else []
        anchor = (system_inst, *self._pool_anchor(mb, bid, 'GalaxySystem', system_inst))
        cells = self._index.read(session, *anchor, [*near_ids, *map(cell_of_system, asked)])
        near = [s for i in near_ids for s in cells.get(i, ()) if math.dist(s.star_pos, around) <= radius]
        found = [s for i in {cell_of_system(a) for a in asked} for s in cells.get(i, ()) if s.system_address in asked]
        named = self._named(session, [*near, *found], anchor, phoneme_tables, regions, custom_names)
        return GalaxyMapSnapshot(
            captured_mono=time.monotonic(),
            build_id=bid,
            camera=cam_view,
            ship_system=ship_system,
            around=around,
            stars=tuple(named[s.system_address] for s in near if s.system_address in named),
            all_loaded=all(i in cells for i in near_ids),
            systems=tuple(named[s.system_address] for s in found if s.system_address in named),
        ), staged

    def read_galaxy_map(
        self,
        session,
        game: dict[str, Any] | None,
        *,
        max_attempts: int = 3,
        around: tuple[float, float, float] | None = None,
        radius: float = 0.0,
        systems: tuple[int, ...] = (),
    ) -> GalaxyMapSnapshot | None:
        """Open a bounded batch read packet with buffer-swap retries and return a snapshot."""
        if session is None or getattr(session, 'closed', False) or getattr(session, 'connection_failed', False):
            return None
        bid = str(getattr(session, 'build_id', '') or (game.get('build_id') if isinstance(game, dict) else '') or '')
        if not is_galaxy_map_build_supported(bid):
            return None

        attempts = max(1, int(max_attempts))
        for attempt in range(attempts):
            # One failure is common while the map moves. After more, the game may have moved what is kept, and the old places would always fail.
            if 0 < attempt == attempts - 1:
                self._index.invalidate()
            packet_open = False
            try:
                session.begin(max_commands=4096, max_elapsed_ms=2500, fast=True)
                packet_open = True
                snap, staged = self._read_in_packet_core(session, game, build_id=bid, around=around, radius=radius, systems=systems)
                end_fn = getattr(session, 'end_retry', None) or getattr(session, 'end', None)
                end_res = end_fn() if callable(end_fn) else None
                packet_open = False
                if isinstance(end_res, dict) and end_res.get('validated', True) is not True:
                    continue
                if snap is not None:
                    self._commit_naming_cache(staged)
                    self._index.keep()
                return snap
            except (PacketAnchorChanged, NativeReadError, ValueError, KeyError):
                continue
            finally:
                if packet_open and getattr(session, 'packet_id', None) is not None:
                    discard = getattr(session, 'discard', None)
                    if callable(discard):
                        try:
                            discard()
                        except Exception:
                            pass
        return None
