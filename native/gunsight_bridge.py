"""Pure read-only Cobra CockpitGunsightComponent bridge for 3D weapon reticles and lead indicator.

Reads live 3D gunsight nodes from ``CockpitGunsightComponent`` (pool ``0x5FB8120``,
vtable ``0x5351798`` / ``0x5351D40``, sub-vtable ``0x5351958`` / ``0x5351F68`` at ``+0x158``,
RB-tree at ``+0x388`` count / ``+0x390`` root) using pure ``ReadProcessMemory``.

Live-verified on Odyssey 4.4.2.1 (build ``ed5a8f8c...``) against moving Combat Training
targets:
- ``scale[0] ~= 0.375``: 3D locked target reticle (0.00 deg vs locked target)
- ``scale[0] ~= 0.1875``: ship boresight convergence reticle at target range
- ``scale[0] ~= 0.0938``, ``mode == [1, 0]``: fixed/hitscan weapon reticles
- ``scale[0] ~= 0.0938``, ``mode == [0, 0]``:
  - Live ballistic predictive lead indicator (``LeadingSight``) offset ahead along the
    target's velocity vector
  - Live gimbal weapon tracking reticle (sways near boresight when unlocked, snaps onto
    the target/lead point inside the gimbal cone)

Zero writes, zero injection, zero OCR; runs in its own bounded fast packet so a stale
gunsight pointer or transient mismatch can never invalidate a completed ``SensorSystem`` read.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import time
from typing import Any

from elite_access.native_client import NativeReadError
from native.menu_watch_probe import PacketAnchorChanged
from native.sensor_transforms import _read_batch_chunked

_USER_ADDR_MIN = 0x10000
_USER_ADDR_MAX = 1 << 47
_MAX_POOL_SLOTS = 32
_MAX_TREE_NODES = 96
_MAX_WORLD_COORD_ABS = 1e8
_DYNAMIC_NO_LEAD_REWALK_COOLDOWN_S = 0.4


def _is_plausible_user_ptr(addr: int) -> bool:
    return type(addr) is int and _USER_ADDR_MIN <= addr < _USER_ADDR_MAX and (addr & 7) == 0


def _is_finite_number(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val)


def _finite_vec3(v: Any, *, max_abs: float = _MAX_WORLD_COORD_ABS) -> bool:
    return (
        isinstance(v, (tuple, list))
        and len(v) == 3
        and all(_is_finite_number(c) and abs(float(c)) <= max_abs for c in v)
    )


def _angle_between_deg(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    if not (_finite_vec3(a, max_abs=2.0) and _finite_vec3(b, max_abs=2.0)):
        return 180.0
    raw_dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
    if not math.isfinite(raw_dot):
        return 180.0
    dot = max(-1.0, min(1.0, raw_dot))
    return math.degrees(math.acos(dot))


def _invalidate_gunsight_cache(cache: Any | None) -> None:
    if cache is None:
        return
    if hasattr(cache, 'gunsight_addr'):
        cache.gunsight_addr = None
    if hasattr(cache, 'gunsight_vt'):
        cache.gunsight_vt = None
    if hasattr(cache, 'gunsight_vt_off'):
        cache.gunsight_vt_off = 0
    if hasattr(cache, 'gunsight_tree_count'):
        cache.gunsight_tree_count = 0
    if hasattr(cache, 'gunsight_cached_nodes'):
        cache.gunsight_cached_nodes = ()
    if hasattr(cache, 'gunsight_last_walk_mono'):
        cache.gunsight_last_walk_mono = -1e9
    if hasattr(cache, 'gunsight_last_locked_handle'):
        cache.gunsight_last_locked_handle = 0


def _end_packet(session: Any) -> bool:
    end_fn = getattr(session, 'end_retry', None)
    if not callable(end_fn):
        end_fn = getattr(session, 'end', None)
    if not callable(end_fn):
        return False
    res = end_fn()
    if isinstance(res, dict) and res.get('validated') is not True:
        return False
    return True


def _discard_packet(session: Any) -> None:
    if getattr(session, 'closed', False) or getattr(session, 'connection_failed', False):
        return
    if hasattr(session, 'packet_id') and getattr(session, 'packet_id', None) is None:
        return
    discard = getattr(session, 'discard', None)
    if callable(discard):
        try:
            discard()
        except Exception:
            pass


@dataclass(frozen=True)
class GunsightNode:
    """Single visible 3D gunsight/reticle node from ``CockpitGunsightComponent + 0x390``."""

    node_id: int
    active: bool
    visible: bool
    mode: tuple[int, int]
    scale: tuple[float, float]
    distance_m: float
    unit_xyz: tuple[float, float, float]
    off_axis_deg: float


# How close to the target's distance a mark must be to count as a gun's sight. Our own choice, from two recorded fights. The lead marker
# was mostly 3 to 5% off, and a sight mostly under 0.4%, which is how far the ship moves between the two readings.
_SAME_DISTANCE = 0.005


@dataclass(frozen=True)
class GunsightSnapshot:
    """Classified live 3D gunsight summary (predictive lead + gimbal tracking)."""

    gunsight_addr: int
    visible_nodes: tuple[GunsightNode, ...] = ()
    lead_unit_xyz: tuple[float, float, float] | None = None
    lead_distance_m: float | None = None
    lead_offset_deg: float | None = None
    gimbal_tracking: bool = False
    weapon_reticle_count: int = 0
    gimbal_locked: bool = False  # the game itself shows the gun locked on
    gimbal_miss_m: float | None = None  # how far the gun points from the lead marker, at the target's distance
    gimbal_seen: bool = False  # a gimballed gun's aim was readable, so tracking=False means it is not following


def classify_gunsight_nodes(
    nodes: tuple[GunsightNode, ...],
    *,
    gunsight_addr: int = 0,
    target_unit_xyz: tuple[float, float, float] | None = None,
    target_distance_m: float | None = None,
) -> GunsightSnapshot:
    """Identify Cobra's live predictive lead reticle and gimbal tracking state from visible nodes."""
    vis = tuple(n for n in nodes if n.visible and n.active)
    if not vis:
        return GunsightSnapshot(gunsight_addr=gunsight_addr)

    valid_tgt_unit = target_unit_xyz if _finite_vec3(target_unit_xyz, max_abs=2.0) else None
    valid_tgt_dist = (
        float(target_distance_m)
        if (_is_finite_number(target_distance_m) and float(target_distance_m) > 1.0)
        else None
    )

    weapon_count = 0
    lead_candidates: list[tuple[float, GunsightNode]] = []
    gimbal_reticles: list[GunsightNode] = []

    target_off_axis = (
        math.degrees(math.acos(max(-1.0, min(1.0, float(valid_tgt_unit[2])))))
        if valid_tgt_unit is not None
        else None
    )

    for n in vis:
        sc0 = n.scale[0]
        if not (_is_finite_number(sc0) and 0.04 <= float(sc0) <= 0.14):
            continue
        if n.mode == (1, 0):
            weapon_count += 1
            continue
        if n.mode != (0, 0):
            continue

        weapon_count += 1
        if valid_tgt_unit is None or valid_tgt_dist is None or not _is_finite_number(n.distance_m):
            gimbal_reticles.append(n)
            continue

        dist_ratio = abs(float(n.distance_m) - valid_tgt_dist) / max(valid_tgt_dist, 100.0)
        ang_to_tgt = _angle_between_deg(n.unit_xyz, valid_tgt_unit)

        # The sight of a gun at rest stays near the nose (< 2.2 deg). The game draws a gun's sight at the target's own distance and
        # the lead marker nearer or farther, which tells them apart when the target is close to the nose as well.
        if (
            target_off_axis is not None
            and (target_off_axis > 6.0 or dist_ratio <= _SAME_DISTANCE)
            and _is_finite_number(n.off_axis_deg)
            and n.off_axis_deg < 2.2
        ):
            gimbal_reticles.append(n)
            continue

        # Predictive lead indicator (or gimbal reticle snapped onto lead) sits near target range
        # and 0.15..18 deg ahead of target
        if dist_ratio <= 0.25 and 0.15 <= ang_to_tgt <= 18.0:
            lead_candidates.append((ang_to_tgt, n))
        else:
            gimbal_reticles.append(n)

    lead_unit: tuple[float, float, float] | None = None
    lead_dist: float | None = None
    lead_off: float | None = None
    secondary_lead_reticles: list[GunsightNode] = []
    if lead_candidates:
        lead_candidates.sort(key=lambda item: item[0])
        lead_off, lead_node = lead_candidates[0]
        lead_unit = lead_node.unit_xyz
        lead_dist = float(lead_node.distance_m)
        secondary_lead_reticles = [node for _, node in lead_candidates[1:]]

    # Native gimbal tracking: any gimbal reticle (including one snapped onto the predictive lead
    # point alongside the lead indicator) actively pulled within <= 2.5 deg of ref_aim
    gimbal_tracking = False
    ref_aim = lead_unit if lead_unit is not None else valid_tgt_unit
    if ref_aim is not None and target_off_axis is not None and target_off_axis <= 18.0:
        for g in (*gimbal_reticles, *secondary_lead_reticles):
            if _angle_between_deg(g.unit_xyz, ref_aim) <= 2.5:
                gimbal_tracking = True
                break
    # When a gimballed gun locks on, the game shows a second reticle on exactly its line of fire, and
    # removes it when the gun lets go. In a recorded fight (build b1e9c86c) all 262 samples with it had
    # the gun turned off the nose. The tolerance only covers rounding.
    gimbal_locked = False
    gimbal_miss_m: float | None = None
    if valid_tgt_unit is not None:
        small = [n for n in vis if n.mode == (0, 0) and _is_finite_number(n.scale[0]) and 0.04 <= n.scale[0] <= 0.14]
        on_line = next((
            (a, b) for i, a in enumerate(small) for b in small[:i]
            if _angle_between_deg(a.unit_xyz, b.unit_xyz) <= 0.05
        ), None)
        if on_line is not None:
            gimbal_tracking = gimbal_locked = True
            # What is left is the lead marker. A gun that swings after a fast crossing ship trails it.
            markers = [n for n in small if n is not on_line[0] and n is not on_line[1]]
            if markers and valid_tgt_dist is not None:
                miss_deg = min(_angle_between_deg(on_line[0].unit_xyz, n.unit_xyz) for n in markers)
                gimbal_miss_m = math.radians(miss_deg) * valid_tgt_dist
    # Besides the lead marker there are only sights of guns, so another mark near the nose is a gun at rest.
    gimbal_seen = gimbal_tracking or any(
        _is_finite_number(g.off_axis_deg) and g.off_axis_deg < 2.2 for g in (*gimbal_reticles, *secondary_lead_reticles)
    )

    return GunsightSnapshot(
        gunsight_addr=gunsight_addr,
        visible_nodes=vis,
        lead_unit_xyz=lead_unit,
        lead_distance_m=lead_dist,
        lead_offset_deg=round(lead_off, 2) if lead_off is not None else None,
        gimbal_tracking=gimbal_tracking,
        weapon_reticle_count=weapon_count,
        gimbal_locked=gimbal_locked,
        gimbal_miss_m=gimbal_miss_m,
        gimbal_seen=gimbal_seen,
    )


def _find_gunsight_instance_in_packet(
    session: Any,
    *,
    module_base: int,
    recipe: dict[str, int],
) -> tuple[int, int, int] | None:
    """Locate active ``CockpitGunsightComponent`` inside its Cobra pool slab.

    Returns ``(instance_addr, matched_vtable_rva, vtable_offset)`` where ``vtable_offset``
    is ``0`` for primary/alt vtables and ``0x158`` for sub-interface vtables.
    """
    pool_rva = recipe.get('gunsight_pool_rva')
    if not isinstance(pool_rva, int) or pool_rva <= 0:
        return None
    vt_primary = recipe['gunsight_vtable_rva']
    vt_alt = recipe['gunsight_alt_vtable_rva']
    vt_sub = recipe['gunsight_sub_vtable_rva']
    vt_alt_sub = recipe['gunsight_alt_sub_vtable_rva']

    ghdr = session.module_read(pool_rva, 0x80)
    if len(ghdr) < 0x78:
        return None
    slab = struct.unpack_from('<Q', ghdr, 0x30)[0]
    stride = struct.unpack_from('<Q', ghdr, 0x68)[0]
    slab_sz = struct.unpack_from('<Q', ghdr, 0x70)[0]
    if not _is_plausible_user_ptr(slab) or stride < 0x3A0 or stride > 0x2000 or slab_sz <= 0x80:
        return None
    n_slots = min(_MAX_POOL_SLOTS, int((slab_sz - 0x80) // stride))
    for i in range(n_slots):
        off = 0x80 + i * stride
        head = session.read(slab + off, 0x168, module_base + pool_rva + 0x30, slab, off + 0x168)
        if len(head) < 0x168:
            continue
        vt0 = struct.unpack_from('<Q', head, 0x00)[0] - module_base
        vt158 = struct.unpack_from('<Q', head, 0x158)[0] - module_base
        if vt0 in (vt_primary, vt_alt):
            return (slab + off, vt0, 0)
        if vt158 in (vt_sub, vt_alt_sub):
            return (slab + off, vt158, 0x158)
    return None


def read_gunsight_in_open_packet(
    session: Any,
    *,
    module_base: int,
    recipe: dict[str, int],
    own_pos: tuple[float, float, float],
    our_right: tuple[float, float, float],
    our_up: tuple[float, float, float],
    our_fwd: tuple[float, float, float],
    target_unit_xyz: tuple[float, float, float] | None = None,
    target_distance_m: float | None = None,
    locked_handle: int = 0,
    target_is_dynamic: bool = False,
    cache: Any | None = None,
    now_mono: float | None = None,
) -> GunsightSnapshot | None:
    """Read live 3D gunsight nodes inside an already-open fast ``ModuleWatchSession`` packet.

    Does NOT swallow ``PacketAnchorChanged`` / ``NativeReadError`` so callers can handle
    packet abort/discard cleanly. Prefer ``read_gunsight_snapshot()`` to run gunsight reads
    in an isolated fast packet.
    """
    if 'gunsight_pool_rva' not in recipe:
        return None
    cnt_off = recipe['gunsight_tree_count_offset']
    root_off = recipe['gunsight_tree_root_offset']

    gs_addr = getattr(cache, 'gunsight_addr', None) if cache is not None else None
    gs_vt = getattr(cache, 'gunsight_vt', None) if cache is not None else None
    gs_vt_off = int(getattr(cache, 'gunsight_vt_off', 0) or 0) if cache is not None else 0

    if not (isinstance(gs_addr, int) and _is_plausible_user_ptr(gs_addr) and isinstance(gs_vt, int) and 0 <= gs_vt_off < cnt_off):
        found = _find_gunsight_instance_in_packet(session, module_base=module_base, recipe=recipe)
        if found is None:
            _invalidate_gunsight_cache(cache)
            return None
        gs_addr, gs_vt, gs_vt_off = found
        if cache is not None and hasattr(cache, 'gunsight_addr'):
            _invalidate_gunsight_cache(cache)
            cache.gunsight_addr = gs_addr
            cache.gunsight_vt = gs_vt
            if hasattr(cache, 'gunsight_vt_off'):
                cache.gunsight_vt_off = gs_vt_off

    rel_cnt_off = cnt_off - gs_vt_off
    fields = session.object_fields(gs_addr + gs_vt_off, gs_vt, ((rel_cnt_off, 16),))
    cnt, root = struct.unpack('<2Q', fields[(rel_cnt_off, 16)])
    sentinel = gs_addr + root_off
    if cnt == 0 or cnt > 128 or not _is_plausible_user_ptr(root) or root == sentinel:
        return GunsightSnapshot(gunsight_addr=gs_addr)

    # Pruned-path cache: invalidate immediately when locked_handle or cnt changes so newly visible
    # predictive lead reticles appear on the very first frame without waiting 2.0s.
    now_m = (
        float(now_mono)
        if (now_mono is not None and not isinstance(now_mono, bool) and isinstance(now_mono, (int, float)) and math.isfinite(float(now_mono)))
        else time.monotonic()
    )
    cached_path_set: set[int] | None = None
    if cache is not None and hasattr(cache, 'gunsight_cached_nodes'):
        prev_handle = int(getattr(cache, 'gunsight_last_locked_handle', 0) or 0)
        if prev_handle != locked_handle:
            cache.gunsight_cached_nodes = ()
            cache.gunsight_last_walk_mono = -1e9
            if hasattr(cache, 'gunsight_last_locked_handle'):
                cache.gunsight_last_locked_handle = locked_handle
        c_cnt = getattr(cache, 'gunsight_tree_count', 0)
        c_nodes = getattr(cache, 'gunsight_cached_nodes', ())
        c_last = getattr(cache, 'gunsight_last_walk_mono', -1e9)
        if c_cnt == cnt and c_nodes and 0.0 <= (now_m - c_last) < 2.0:
            cached_path_set = {int(a) for a, _ in c_nodes}

    nodes: list[GunsightNode] = []
    visited: set[int] = set()
    parent_map: dict[int, int] = {}
    vis_node_addrs: list[int] = []
    frontier: list[tuple[int, int, int]] = [(root, gs_addr + root_off, 0)]
    while frontier and len(visited) < _MAX_TREE_NODES:
        wave: list[tuple[int, int, int]] = []
        for nd, src_slot, par_nd in frontier:
            if not _is_plausible_user_ptr(nd) or nd == sentinel or nd in visited:
                continue
            if cached_path_set is not None and nd not in cached_path_set:
                continue
            if len(visited) >= _MAX_TREE_NODES:
                break
            visited.add(nd)
            parent_map[nd] = par_nd
            wave.append((nd, src_slot, par_nd))
        if not wave:
            break

        node_blobs = _read_batch_chunked(
            session,
            [(nd, 0x58, src_slot, nd, 0x58) for nd, src_slot, _par_nd in wave],
        )
        next_frontier: list[tuple[int, int, int]] = []
        for (nd, _src_slot, _par_nd), nr in zip(wave, node_blobs):
            if len(nr) < 0x54:
                continue
            lp, rp = struct.unpack_from('<2Q', nr, 0x00)
            if _is_plausible_user_ptr(lp) and lp != sentinel:
                next_frontier.append((lp, nd + 0x00, nd))
            if _is_plausible_user_ptr(rp) and rp != sentinel:
                next_frontier.append((rp, nd + 0x08, nd))

            act = bool(nr[0x30])
            vis = bool(nr[0x31])
            if not (act and vis):
                continue
            vis_node_addrs.append(nd)
            wid = struct.unpack_from('<I', nr, 0x20)[0]
            s34, s38 = struct.unpack_from('<2f', nr, 0x34)
            wpos = struct.unpack_from('<3f', nr, 0x40)
            b50, b51 = int(nr[0x50]), int(nr[0x51])
            if not (_finite_vec3(wpos) and math.isfinite(s34) and math.isfinite(s38)):
                continue
            dx = wpos[0] - own_pos[0]
            dy = wpos[1] - own_pos[1]
            dz = wpos[2] - own_pos[2]
            lx = dx * our_right[0] + dy * our_right[1] + dz * our_right[2]
            ly = dx * our_up[0] + dy * our_up[1] + dz * our_up[2]
            lz = dx * our_fwd[0] + dy * our_fwd[1] + dz * our_fwd[2]
            d = math.sqrt(lx * lx + ly * ly + lz * lz)
            if not (math.isfinite(d) and d > 1e-2):
                continue
            ux, uy, uz = lx / d, ly / d, lz / d
            off_deg = math.degrees(math.acos(max(-1.0, min(1.0, uz))))
            nodes.append(GunsightNode(
                node_id=wid,
                active=act,
                visible=vis,
                mode=(b50, b51),
                scale=(float(s34), float(s38)),
                distance_m=d,
                unit_xyz=(ux, uy, uz),
                off_axis_deg=off_deg,
            ))
        frontier = next_frontier

    classified = classify_gunsight_nodes(
        tuple(nodes),
        gunsight_addr=gs_addr,
        target_unit_xyz=target_unit_xyz,
        target_distance_m=target_distance_m,
    )

    if cache is not None and hasattr(cache, 'gunsight_cached_nodes'):
        if cached_path_set is None:
            keep: set[int] = {root}
            for va in vis_node_addrs:
                cur = va
                guard = 0
                while cur and cur not in keep and guard < 32:
                    keep.add(cur)
                    cur = parent_map.get(cur, 0)
                    guard += 1
            cache.gunsight_tree_count = cnt
            cache.gunsight_cached_nodes = tuple((a, 0) for a in keep)
            cache.gunsight_last_walk_mono = now_m
            if hasattr(cache, 'gunsight_last_locked_handle'):
                cache.gunsight_last_locked_handle = locked_handle
        elif not nodes:
            cache.gunsight_cached_nodes = ()
            cache.gunsight_last_walk_mono = -1e9
        elif target_is_dynamic and classified.lead_unit_xyz is None:
            elapsed = now_m - float(getattr(cache, 'gunsight_last_walk_mono', -1e9))
            if elapsed < 0.0 or elapsed >= _DYNAMIC_NO_LEAD_REWALK_COOLDOWN_S:
                # Re-walk RB-tree at bounded intervals so newly visible lead nodes appear without thrashing
                cache.gunsight_cached_nodes = ()
                cache.gunsight_last_walk_mono = -1e9

    return classified


def read_gunsight_snapshot(
    session: Any,
    *,
    module_base: int,
    recipe: dict[str, int],
    own_pos: tuple[float, float, float],
    our_right: tuple[float, float, float],
    our_up: tuple[float, float, float],
    our_fwd: tuple[float, float, float],
    target_unit_xyz: tuple[float, float, float] | None = None,
    target_distance_m: float | None = None,
    locked_handle: int = 0,
    target_is_dynamic: bool = False,
    cache: Any | None = None,
    now_mono: float | None = None,
) -> GunsightSnapshot | None:
    """Read live 3D gunsight nodes in an isolated bounded fast packet (fail-closed)."""
    if session is None or 'gunsight_pool_rva' not in recipe:
        return None
    if getattr(session, 'closed', False) or getattr(session, 'connection_failed', False):
        return None
    if getattr(session, 'packet_id', None) is not None:
        return None
    if not getattr(session, 'supports_fast_packet', False):
        return None
    if not callable(getattr(session, 'module_read', None)):
        return None
    if not isinstance(module_base, int) or module_base <= 0:
        return None

    packet_open = False
    try:
        session.begin(256, 800, fast=True)
        packet_open = True
        gs = read_gunsight_in_open_packet(
            session,
            module_base=module_base,
            recipe=recipe,
            own_pos=own_pos,
            our_right=our_right,
            our_up=our_up,
            our_fwd=our_fwd,
            target_unit_xyz=target_unit_xyz,
            target_distance_m=target_distance_m,
            locked_handle=locked_handle,
            target_is_dynamic=target_is_dynamic,
            cache=cache,
            now_mono=now_mono,
        )
        validated = _end_packet(session)
        packet_open = False
        if not validated:
            return None
        return gs
    except PacketAnchorChanged:
        packet_open = False
        _invalidate_gunsight_cache(cache)
        return None
    except (NativeReadError, OSError, RuntimeError, ValueError, KeyError, AttributeError, TypeError, struct.error):
        _invalidate_gunsight_cache(cache)
        return None
    finally:
        if packet_open:
            _discard_packet(session)
