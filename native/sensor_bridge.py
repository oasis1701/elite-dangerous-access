"""Pure read-only Cobra SensorSystem + ECS TransformComponent bridge for Elite Dangerous.

Reads live-verified normal-space sensor contacts directly from ``SensorSystem``
(anchored via ``RadarRenderSystem``'s ``radar_obj - 0x800`` with primary vtable
provenance ``0x5511360`` on verified Odyssey 4.4.2.1 build ``ed5a8f8c...``):

- ``SensorSystem + 0x0F0``: normal-space detected contact hash table
  - ``node + 0x08``: ``EntityHandle`` target (``entity = *(u64*)(handle_obj + 0xC8)``)
  - ``node + 0x14`` (``f32``): exact true meter distance for EVERY contact (including
    untargeted flanking ships, wakes, canisters, nav beacons, and unresolved blips
    beyond radar hologram rim saturation)
  - ``node + 0x18`` (``f32``, 4.5.0.2): how a ship stands towards us. The game's code (RVA 0x38CBA40) calls it hostile at -90 and
    below and friendly at 4 and above, and takes the largest float for "not identified yet"
  - ``node + 0x1C`` (``u32``): contact visibility/category flags (``0x800`` = hidden)
- ``SensorSystem + 0x3F0``: own-ship ``TransformComponent`` (true ship body frame,
  world position, and 3D linear velocity at ``+0x2B8``)
- ``SensorSystem + 0x480``: ``TargetingSystem`` (exact locked-target ``handle_obj``)
- Contact ``Entity`` (``ent - 0x30``, vtable ``0x512A940``) -> O(1) ECS slot lookup ->
  - ``DynamicTransform`` (vtable ``0x553DAC8``): 4x4 matrix at ``+0x188/+0x278``,
    instant 3D linear velocity (m/s) at ``+0x2B8``
  - ``StaticTransform`` (vtable ``0x553DF60``): world position at ``+0x178``

Zero writes, zero injection, zero OCR; requires fast-packet collector support, bounds
total node visits & reads safely below packet limits, and runs optional gunsight reads
in a separate fast packet after closing ``SensorSystem``.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import time
from typing import Any

from elite_access.native_client import NativeReadError
from native.menu_watch_probe import PacketAnchorChanged
from native.sensor_recipes import KNOWN_SENSOR_RECIPES_BY_BUILD
from native.sensor_transforms import (
    _MAX_COMPONENT_SLOT,
    _MAX_LOCKED_ISOLATED_RETRIES,
    _MAX_NON_ENTITY_XFORM_CACHE,
    _MAX_PACKET_COMMANDS,
    _MAX_PACKET_READ_BUDGET,
    _MAX_SPEED_MPS,
    _MAX_TRANSFORM_PACKET_RETRIES,
    _MAX_VTABLE_MISMATCH_SKIPS,
    _MAX_WORLD_COORD_ABS,
    _NON_ENTITY_XFORM_TTL_S,
    _USER_ADDR_MAX,
    _USER_ADDR_MIN,
    _cache_epoch,
    _discard_packet,
    _end_packet,
    _enrich_contacts_transforms,
    _finite_vec3,
    _is_plausible_user_ptr,
    _is_unit_basis_vec,
    _read_batch_chunked,
    _read_xform_component,
    _record_non_entity_ptr,
    _resolve_now_mono,
    _sync_non_entity_cache,
)

_MAX_SENSOR_BUCKETS = 256
_MAX_BUCKET_CHAIN = 24
_MAX_SENSOR_CONTACTS = 64
_MAX_SENSOR_NODES_VISITED = 192
_HIDDEN_CONTACT_MASK = 0x800
_SHIP_FLAGS = 0x81
_MIN_ASPECT_SPEED_MPS = 15.0
_MAX_DISTANCE_M = 500_000.0


@dataclass(frozen=True)
class SensorContact:
    """A verified read-only normal-space contact from Cobra ``SensorSystem``."""

    handle_obj: int
    flags: int
    distance_m: float
    is_locked: bool
    is_dynamic: bool
    local_xyz_m: tuple[float, float, float] | None = None
    unit_xyz: tuple[float, float, float] | None = None
    speed_mps: float | None = None
    closing_speed_mps: float | None = None
    aspect_deg: float | None = None  # which way it flies: 0 straight away from us, 180 straight at us
    entity: int = 0  # what its components name as their owner
    standing: float | None = None  # how a ship stands towards us, see the top of this file. None when the place is not known

    def to_record(self) -> dict[str, Any]:
        return {
            'handle_obj': hex(self.handle_obj),
            'flags': hex(self.flags),
            'distance_m': round(self.distance_m, 2),
            'is_locked': self.is_locked,
            'is_dynamic': self.is_dynamic,
            'local_xyz_m': [round(v, 2) for v in self.local_xyz_m] if self.local_xyz_m is not None else None,
            'speed_mps': round(self.speed_mps, 2) if self.speed_mps is not None else None,
            'closing_speed_mps': round(self.closing_speed_mps, 2) if self.closing_speed_mps is not None else None,
        }


@dataclass(frozen=True)
class SensorSnapshot:
    """Immutable read-only snapshot of normal-space ``SensorSystem`` contacts."""

    sensor_addr: int
    own_pos: tuple[float, float, float]
    own_vel: tuple[float, float, float]
    own_speed_mps: float
    own_local_vel: tuple[float, float, float] | None = None  # right, forward, up
    locked_handle: int = 0
    contacts: tuple[SensorContact, ...] = ()
    far_contacts: tuple[SensorContact, ...] = ()  # beyond normal space, as in supercruise. Only the object list uses them
    lead_unit_xyz: tuple[float, float, float] | None = None
    lead_distance_m: float | None = None
    lead_offset_deg: float | None = None
    gimbal_tracking: bool = False
    gimbal_locked: bool = False
    gimbal_miss_m: float | None = None
    gimbal_seen: bool = False
    own_axes: tuple[tuple[float, float, float], ...] | None = None  # right, up, forward
    gun_ranges: tuple[tuple[float, float], ...] | None = None  # see native/gun_ranges.py
    guns_locked: bool | None = None
    turrets: tuple[Any, ...] | None = None  # native.gun_ranges.Turret, or None when that is not known
    scoop_place: tuple[float, float, float] | None = None  # see native/scoop_place.py
    own_hit: int | None = None  # when we last hit the target

    @property
    def locked_contact(self) -> SensorContact | None:
        for c in self.contacts:
            if c.is_locked:
                return c
        return None


def _read_sensor_contacts_phase1(
    session: Any,
    *,
    braw: bytes,
    buckets_ptr: int,
    num_buckets: int,
    locked_handle: int,
    h_ent_off: int,
    ent_base_delta: int,
    reads_used: int,
    standing_off: int | None = None,
    standings: dict[int, float] | None = None,
) -> list[tuple[int, int, float, bool, int]]:
    """Walk SensorSystem contact hash table with level-by-level read_batch + 8B handle reads."""
    raw_contacts: list[tuple[int, int, float, bool, int]] = []
    use_batch = (
        bool(getattr(session, 'supports_read_batch', False))
        and callable(getattr(session, 'read_batch', None))
    )

    if use_batch:
        frontier: list[tuple[int, int, int, int]] = []
        for bi in range(int(num_buckets)):
            baddr = buckets_ptr + bi * 8
            node = struct.unpack_from('<Q', braw, bi * 8)[0]
            if _is_plausible_user_ptr(node) and node != baddr:
                frontier.append((baddr, baddr, node, 0))

        seen_nodes: set[int] = set()
        pending_contacts: list[tuple[int, int, float, bool, int]] = []
        while (
            frontier
            and len(pending_contacts) < _MAX_SENSOR_CONTACTS
            and len(seen_nodes) < _MAX_SENSOR_NODES_VISITED
        ):
            wave: list[tuple[int, int, int, int]] = []
            for baddr, src_slot, node, steps in frontier:
                if (
                    node in seen_nodes
                    or steps >= _MAX_BUCKET_CHAIN
                    or len(seen_nodes) >= _MAX_SENSOR_NODES_VISITED
                ):
                    continue
                if reads_used + len(pending_contacts) + 3 >= _MAX_PACKET_READ_BUDGET:
                    break
                seen_nodes.add(node)
                reads_used += 1
                wave.append((baddr, src_slot, node, steps))
            if not wave:
                break

            node_blobs = _read_batch_chunked(
                session,
                [(node, 0x24, src_slot, node, 0x24) for _baddr, src_slot, node, _steps in wave],
            )
            next_frontier: list[tuple[int, int, int, int]] = []
            for (baddr, _src_slot, cur_node, steps), nraw in zip(wave, node_blobs):
                if len(nraw) < 0x24:
                    continue
                nxt = struct.unpack_from('<Q', nraw, 0x00)[0]
                handle_obj = struct.unpack_from('<Q', nraw, 0x08)[0]
                dist_f14 = struct.unpack_from('<f', nraw, 0x14)[0]
                flags = struct.unpack_from('<I', nraw, 0x1C)[0]

                if _is_plausible_user_ptr(nxt) and nxt != baddr and (steps + 1) < _MAX_BUCKET_CHAIN:
                    next_frontier.append((baddr, cur_node, nxt, steps + 1))

                if (flags & _HIDDEN_CONTACT_MASK) != 0:
                    continue
                if not _is_plausible_user_ptr(handle_obj):
                    continue
                if not (math.isfinite(dist_f14) and dist_f14 >= 0.0):
                    continue
                if len(pending_contacts) < _MAX_SENSOR_CONTACTS:
                    if standing_off is not None and standings is not None:
                        standings[handle_obj] = struct.unpack_from('<f', nraw, standing_off)[0]
                    is_locked = (locked_handle != 0 and handle_obj == locked_handle)
                    pending_contacts.append((handle_obj, flags, float(dist_f14), is_locked, cur_node))
            frontier = next_frontier

        if pending_contacts:
            h_reqs = [
                (handle_obj + h_ent_off, 8, cur_node + 0x08, handle_obj, h_ent_off + 8)
                for handle_obj, _fl, _d, _lk, cur_node in pending_contacts
            ]
            h_blobs = _read_batch_chunked(session, h_reqs)
            for (handle_obj, flags, dist_f14, is_locked, _cur_node), hraw in zip(pending_contacts, h_blobs):
                base_ptr = 0
                if len(hraw) >= 8:
                    ent_ptr = struct.unpack_from('<Q', hraw, 0)[0]
                    if _is_plausible_user_ptr(ent_ptr):
                        cand_base = ent_ptr - ent_base_delta
                        if _is_plausible_user_ptr(cand_base):
                            base_ptr = cand_base
                raw_contacts.append((handle_obj, flags, dist_f14, is_locked, base_ptr))
        return raw_contacts

    seen_nodes_serial: set[int] = set()
    budget_hit = False
    for bi in range(int(num_buckets)):
        if budget_hit or len(raw_contacts) >= _MAX_SENSOR_CONTACTS or len(seen_nodes_serial) >= _MAX_SENSOR_NODES_VISITED:
            break
        baddr = buckets_ptr + bi * 8
        node = struct.unpack_from('<Q', braw, bi * 8)[0]
        src_slot = baddr
        steps = 0
        while _is_plausible_user_ptr(node) and node != baddr and steps < _MAX_BUCKET_CHAIN:
            if (
                node in seen_nodes_serial
                or len(raw_contacts) >= _MAX_SENSOR_CONTACTS
                or len(seen_nodes_serial) >= _MAX_SENSOR_NODES_VISITED
                or reads_used + 3 >= _MAX_PACKET_READ_BUDGET
            ):
                if reads_used + 3 >= _MAX_PACKET_READ_BUDGET:
                    budget_hit = True
                break
            seen_nodes_serial.add(node)
            steps += 1
            reads_used += 1
            nraw = session.read(node, 0x24, src_slot, node, 0x24)
            if len(nraw) < 0x24:
                break
            nxt = struct.unpack_from('<Q', nraw, 0x00)[0]
            handle_obj = struct.unpack_from('<Q', nraw, 0x08)[0]
            dist_f14 = struct.unpack_from('<f', nraw, 0x14)[0]
            flags = struct.unpack_from('<I', nraw, 0x1C)[0]
            src_slot = node
            node = nxt

            if (flags & _HIDDEN_CONTACT_MASK) != 0:
                continue
            if not _is_plausible_user_ptr(handle_obj):
                continue
            if not (math.isfinite(dist_f14) and dist_f14 >= 0.0):
                continue

            is_locked = (locked_handle != 0 and handle_obj == locked_handle)
            base_ptr = 0
            reads_used += 1
            hraw = session.read(handle_obj + h_ent_off, 8, src_slot + 0x08, handle_obj, h_ent_off + 8)
            if len(hraw) >= 8:
                ent_ptr = struct.unpack_from('<Q', hraw, 0)[0]
                if _is_plausible_user_ptr(ent_ptr):
                    cand_base = ent_ptr - ent_base_delta
                    if _is_plausible_user_ptr(cand_base):
                        base_ptr = cand_base

            if standing_off is not None and standings is not None:
                standings[handle_obj] = struct.unpack_from('<f', nraw, standing_off)[0]
            raw_contacts.append((handle_obj, flags, float(dist_f14), is_locked, base_ptr))
    return raw_contacts


def _aspect_deg(
    unit_xyz: tuple[float, float, float] | None,
    speed_mps: float | None,
    closing_mps: float | None,
    own_vel: tuple[float, float, float],
    our_right: tuple[float, float, float],
    our_up: tuple[float, float, float],
    our_fwd: tuple[float, float, float],
) -> float | None:
    """Angle between a contact's course and the line from us to it, or None when it hardly moves."""
    if unit_xyz is None or speed_mps is None or closing_mps is None or speed_mps < _MIN_ASPECT_SPEED_MPS:
        return None
    line = [unit_xyz[0] * our_right[i] + unit_xyz[1] * our_up[i] + unit_xyz[2] * our_fwd[i] for i in range(3)]
    away_mps = sum(own_vel[i] * line[i] for i in range(3)) - closing_mps
    return math.degrees(math.acos(max(-1.0, min(1.0, away_mps / speed_mps))))


def read_sensor_snapshot(
    session: Any,
    *,
    radar_obj_addr: int,
    build_id: str | None,
    cache: Any | None = None,
    now_mono: float | None = None,
) -> SensorSnapshot | None:
    """Read normal-space ``SensorSystem`` contacts using pure RPM.

    Returns ``None`` cleanly (fail-closed) if ``build_id`` is unverified,
    ``supports_fast_packet`` is absent, ``radar_obj_addr`` is invalid, or any
    transient pointer/packet check fails.
    """
    if session is None or not build_id or not _is_plausible_user_ptr(radar_obj_addr):
        return None
    recipe = KNOWN_SENSOR_RECIPES_BY_BUILD.get(build_id)
    if not recipe:
        return None
    if getattr(session, 'closed', False) or getattr(session, 'connection_failed', False):
        return None
    if getattr(session, 'packet_id', None) is not None:
        return None
    if not getattr(session, 'supports_fast_packet', False):
        return None
    if not callable(getattr(session, 'module_read', None)):
        return None

    module_base = getattr(session, 'module_base', None)
    if not isinstance(module_base, int) or module_base <= 0:
        return None

    ss_base = radar_obj_addr - recipe['radar_obj_to_sensor_offset']
    if not _is_plausible_user_ptr(ss_base):
        return None

    sensor_vt = recipe['sensor_vtable_rva']
    hash_off = recipe['contacts_hash_offset']
    own_xf_off = recipe['own_xform_offset']
    targ_off = recipe['targeting_offset']
    ent_vt = recipe['entity_vtable_rva']
    h_ent_off = recipe['entity_handle_ent_offset']
    ent_base_delta = recipe['entity_interface_to_base_offset']
    tid_rva = recipe['xform_type_id_rva']
    dyn_vt = recipe['xform_dynamic_vtable_rva']
    static_vt = recipe['xform_static_vtable_rva']
    static_pos_off = recipe['xform_static_pos_offset']
    dyn_vel_off = recipe['xform_dyn_vel_offset']
    t_mode_off = recipe['targeting_mode_offset']
    t_h1_off = recipe['targeting_handle1_offset']
    t_h2_off = recipe['targeting_handle2_offset']
    t_ship_off = recipe.get('targeting_ship_offset')

    cache_matches_build = (
        cache is not None
        and getattr(cache, 'build_id', None) in (None, build_id)
    )

    own_pos: tuple[float, float, float] | None = None
    own_vel: tuple[float, float, float] = (0.0, 0.0, 0.0)
    our_right: tuple[float, float, float] | None = None
    our_up: tuple[float, float, float] | None = None
    our_fwd: tuple[float, float, float] | None = None
    own_speed = 0.0
    locked_handle = 0
    raw_contacts: list[tuple[int, int, float, bool, int]] = []
    standings: dict[int, float] = {}

    packet_open = False
    reads_used = 0
    try:
        session.begin(_MAX_PACKET_COMMANDS, 1500, fast=True)
        packet_open = True

        # 1) Resolve TransformComponent ECS type_id (constant per process lifetime)
        tid_xform = getattr(cache, 'xform_type_id', None) if cache_matches_build else None
        if not isinstance(tid_xform, int) or tid_xform <= 0 or tid_xform > 65535:
            reads_used += 1
            tid_raw = session.module_read(tid_rva, 4)
            if len(tid_raw) < 4:
                return None
            tid_xform = struct.unpack('<I', tid_raw)[0]
            if tid_xform == 0 or tid_xform > 65535:
                return None
            if cache_matches_build and hasattr(cache, 'xform_type_id'):
                cache.xform_type_id = tid_xform

        # 2) Validate SensorSystem vtable & read hash header, own_xform, targeting_if
        reads_used += 4
        ss_fields = session.object_fields(
            ss_base,
            sensor_vt,
            ((hash_off, 16), (own_xf_off, 8), (targ_off, 8)),
        )
        buckets_ptr, num_buckets = struct.unpack('<2Q', ss_fields[(hash_off, 16)])
        own_xf_ptr = struct.unpack('<Q', ss_fields[(own_xf_off, 8)])[0]
        targ_if = struct.unpack('<Q', ss_fields[(targ_off, 8)])[0]

        if not _is_plausible_user_ptr(own_xf_ptr):
            return None

        reads_used += 2
        own_kind, own_pos, own_vel, our_right, our_up, our_fwd = _read_xform_component(
            session,
            own_xf_ptr,
            ss_base + own_xf_off,
            module_base=module_base,
            dyn_vt_rva=dyn_vt,
            static_vt_rva=static_vt,
            static_pos_off=static_pos_off,
            dyn_vel_off=dyn_vel_off,
        )
        if own_kind != 'dynamic' or own_pos is None or our_right is None or our_up is None or our_fwd is None:
            return None

        own_speed = math.sqrt(own_vel[0] ** 2 + own_vel[1] ** 2 + own_vel[2] ** 2)

        # 3) Read locked target handle from TargetingSystem
        if _is_plausible_user_ptr(targ_if):
            t_need = max(t_mode_off + 4, t_h1_off + 8, t_h2_off + 8, (t_ship_off or 0) + 8)
            reads_used += 1
            traw = session.read(targ_if, t_need, ss_base + targ_off, targ_if, t_need)
            if len(traw) >= t_need:
                t_mode = struct.unpack_from('<I', traw, t_mode_off)[0]
                if t_mode == 1:
                    # On 1 January 2027 both led to the same ship, canister or material, and only with a subsystem chosen did they differ.
                    for off in (t_ship_off, t_h1_off):
                        cand = struct.unpack_from('<Q', traw, off)[0] if off is not None else 0
                        if _is_plausible_user_ptr(cand):
                            locked_handle = cand
                            break
                elif t_mode == 2:
                    cand = struct.unpack_from('<Q', traw, t_h2_off)[0]
                    if _is_plausible_user_ptr(cand):
                        locked_handle = cand

        # 4) Walk SensorSystem +0x0F0 normal-space contact hash table with strict node & command budgets.
        # Only strictly owner-anchored reads occur inside Phase 1 (zero speculative object_fields).
        if _is_plausible_user_ptr(buckets_ptr) and 0 < num_buckets <= _MAX_SENSOR_BUCKETS:
            reads_used += 1
            braw = session.read(
                buckets_ptr,
                int(num_buckets) * 8,
                ss_base + hash_off,
                buckets_ptr,
                int(num_buckets) * 8,
            )
            if len(braw) >= int(num_buckets) * 8:
                raw_contacts = _read_sensor_contacts_phase1(
                    session,
                    braw=braw,
                    buckets_ptr=buckets_ptr,
                    num_buckets=int(num_buckets),
                    locked_handle=locked_handle,
                    h_ent_off=h_ent_off,
                    ent_base_delta=ent_base_delta,
                    reads_used=reads_used,
                    standing_off=recipe.get('contact_standing_offset'),
                    standings=standings,
                )

        validated = _end_packet(session)
        packet_open = False
        if not validated:
            return None
    except PacketAnchorChanged:
        packet_open = False
        return None
    except (NativeReadError, OSError, RuntimeError, ValueError, KeyError, struct.error):
        return None
    finally:
        if packet_open:
            _discard_packet(session)

    # 5) Phase 2: Resolve contact Entity -> TransformComponent in an isolated fast packet
    # using collector-valid object_fields(base_ptr, ent_vt, ...) after Phase 1 has validated.
    now = _resolve_now_mono(now_mono)
    enriched_map = _enrich_contacts_transforms(
        session,
        raw_contacts,
        module_base=module_base,
        tid_xform=tid_xform,
        ent_vt=ent_vt,
        dyn_vt=dyn_vt,
        static_vt=static_vt,
        static_pos_off=static_pos_off,
        dyn_vel_off=dyn_vel_off,
        own_pos=own_pos,
        own_vel=own_vel,
        our_right=our_right,
        our_up=our_up,
        our_fwd=our_fwd,
        cache=cache if cache_matches_build else None,
        now_mono=now,
        schema_off=recipe.get('entity_schema_offset', 0x10),
    )
    contacts: list[SensorContact] = []
    far_contacts: list[SensorContact] = []
    for idx, (handle_obj, flags, dist_f14, is_locked, base_ptr) in enumerate(raw_contacts):
        info = enriched_map.get(idx)
        if info is not None:
            is_dynamic, true_dist_m, local_xyz_m, unit_xyz, speed_mps, closing_mps = info
        else:
            is_dynamic = False
            true_dist_m = dist_f14
            local_xyz_m = None
            unit_xyz = None
            speed_mps = None
            closing_mps = None
        (contacts if dist_f14 <= _MAX_DISTANCE_M else far_contacts).append(SensorContact(
            handle_obj=handle_obj,
            flags=flags,
            distance_m=true_dist_m,
            is_locked=is_locked,
            is_dynamic=is_dynamic,
            local_xyz_m=local_xyz_m,
            unit_xyz=unit_xyz,
            speed_mps=speed_mps,
            closing_speed_mps=closing_mps,
            aspect_deg=_aspect_deg(unit_xyz, speed_mps, closing_mps, own_vel, our_right, our_up, our_fwd),
            entity=base_ptr + ent_base_delta if base_ptr else 0,
            standing=standings.get(handle_obj) if flags & _SHIP_FLAGS == _SHIP_FLAGS else None,
        ))

    # 6) Phase 3: Optionally read CockpitGunsightComponent in its OWN separate fast packet AFTER
    # SensorSystem and contact transforms close so any stale gunsight pointer never invalidates them.
    lead_unit_xyz: tuple[float, float, float] | None = None
    lead_distance_m: float | None = None
    lead_offset_deg: float | None = None
    gimbal_tracking = False
    gimbal_locked = False
    gimbal_miss_m: float | None = None
    gimbal_seen = False
    locked_c = next((c for c in contacts if c.is_locked), None)
    if (
        locked_c is not None
        and locked_c.unit_xyz is not None
        and 'gunsight_pool_rva' in recipe
        and own_pos is not None
        and our_right is not None
        and our_up is not None
        and our_fwd is not None
    ):
        try:
            from native.gunsight_bridge import read_gunsight_snapshot

            gs = read_gunsight_snapshot(
                session,
                module_base=module_base,
                recipe=recipe,
                own_pos=own_pos,
                our_right=our_right,
                our_up=our_up,
                our_fwd=our_fwd,
                target_unit_xyz=locked_c.unit_xyz,
                target_distance_m=locked_c.distance_m,
                locked_handle=locked_handle,
                target_is_dynamic=locked_c.is_dynamic,
                cache=cache if cache_matches_build else None,
                now_mono=now_mono,
            )
            if gs is not None:
                lead_unit_xyz = gs.lead_unit_xyz
                lead_distance_m = gs.lead_distance_m
                lead_offset_deg = gs.lead_offset_deg
                gimbal_tracking = bool(gs.gimbal_tracking)
                gimbal_locked = bool(gs.gimbal_locked)
                gimbal_miss_m = gs.gimbal_miss_m
                gimbal_seen = bool(gs.gimbal_seen)
        except Exception:
            pass

    # 7) Our turrets, and how far the guns of the active fire group reach. The reach only matters with a target.
    gun_ranges = guns_lock = own_hit = turrets = None
    if cache is not None and cache_matches_build:
        try:
            from native.gun_ranges import GunCache, guns_locked, read_gun_ranges, read_own_hit

            guns = getattr(cache, 'guns', None)
            if not isinstance(guns, GunCache):
                guns = cache.guns = GunCache()
            reach = read_gun_ranges(
                session, build_id=build_id, sensor=ss_base, sensor_type=sensor_vt, cache=guns, now=now)
            turrets = guns.turrets
            if locked_c is not None:
                gun_ranges, guns_lock = reach, guns_locked(guns)
                own_hit = read_own_hit(
                    session, build_id=build_id, target=locked_c.entity, sensor=ss_base, sensor_type=sensor_vt, cache=guns, now=now)
        except Exception:  # an extra, and the contacts have to go on without it
            pass

    # 8) Where the cargo scoop sits, for the beacon to a canister.
    scoop = None
    if cache is not None and cache_matches_build:
        try:
            from native.scoop_place import ScoopCache, read_scoop_place

            if not isinstance(getattr(cache, 'scoop', None), ScoopCache):
                cache.scoop = ScoopCache()
            scoop = read_scoop_place(session, build_id=build_id, sensor=ss_base, sensor_type=sensor_vt, cache=cache.scoop, now=now)
        except Exception:  # an extra as well
            pass

    return SensorSnapshot(
        sensor_addr=ss_base,
        own_pos=own_pos,
        own_vel=own_vel,
        own_speed_mps=own_speed,
        own_local_vel=tuple(
            sum(v * a for v, a in zip(own_vel, axis)) for axis in (our_right, our_fwd, our_up)),
        locked_handle=locked_handle,
        contacts=tuple(contacts),
        far_contacts=tuple(far_contacts),
        lead_unit_xyz=lead_unit_xyz,
        lead_distance_m=lead_distance_m,
        lead_offset_deg=lead_offset_deg,
        gimbal_tracking=gimbal_tracking,
        gimbal_locked=gimbal_locked,
        gimbal_miss_m=gimbal_miss_m,
        gimbal_seen=gimbal_seen,
        own_axes=(our_right, our_up, our_fwd),
        gun_ranges=gun_ranges,
        guns_locked=guns_lock,
        own_hit=own_hit,
        turrets=turrets,
        scoop_place=scoop,
    )
