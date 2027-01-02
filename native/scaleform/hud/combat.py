"""Read-only Scaleform CockpitHUDRingApp hardpoints and TargetSightsApp reticle reader."""
from __future__ import annotations

import math
from typing import Any

from elite_access.native_client import NativeReadError
from native.current_menu_probe import BUILD_ID, Limits, identity_key, number
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.module_watch import ModuleWatchReads
from native.scaleform.dom import (
    _clean_hud_text,
    _display_node_for_ref,
    _read_text_ref,
    _safe_from_display,
)
from native.scaleform.hud._fast_root import (
    _batch_fields,
    _batch_refs,
    capture_hud_fast_entry,
    validate_hud_roots_fast,
)
from native.scaleform.memory import (
    _cached_class_name,
    _read_field_fast,
    _read_reference_fast,
    _read_string_field_fast,
    _safe_short_class_name,
)
from native.scaleform.models import (
    CombatHudSnapshot,
    TargetSightSnapshot,
    UIReadAborted,
    UISessionCache,
    WeaponSlotSnapshot,
)
from native.scaleform.resources import (
    _finish_packet,
    _read_registered_resources_fast,
    _read_resource_chain_fast,
    _resolve_game_arg,
    _sort_resources_for_classes,
    _validate_group_non_target_holders,
)
from native.scaleform.screens._batch import texts_by_name
from native.ui_scheduler_discovery import read_ui_scheduler_components


WEAPON_STATES: dict[int, str] = {
    0: 'STATUS_IDLE',
    1: 'STATUS_RETRACTING',
    2: 'STATUS_DEPLOYING',
    3: 'STATUS_ACTIVE',
    4: 'STATUS_RELOADING',
    5: 'STATUS_OUTOFAMMO',
    6: 'STATUS_OUTOFRANGE',
    7: 'STATUS_NOLINEOFSIGHT',
    8: 'STATUS_LOWPOWER',
    9: 'STATUS_THERMALOVERLOAD',
    10: 'STATUS_OVERHEATING',
    11: 'STATUS_JAMMED',
    12: 'STATUS_MALFUNCTION',
    13: 'STATUS_DAMAGED',
    14: 'STATUS_FIRING',
    15: 'STATUS_FIRING_WHILE_DISABLED',
    16: 'STATUS_SCANNING',
    17: 'STATUS_IDLE_BUT_DISPLAY',
    18: 'STATUS_UNPOWERED',
    19: 'STATUS_TRACKING',
    20: 'STATUS_IDLE_LOCKED',
    21: 'STATUS_ACTIVE_LOCKED',
    22: 'STATUS_IDLE_LOCKED_TARGET',
    23: 'STATUS_ACTIVE_LOCKED_TARGET',
    24: 'STATUS_INVALID_TARGET',
    25: 'STATUS_TOO_FAST',
    26: 'STATUS_INRANGE',
    27: 'STATUS_CHARGING',
}

_COMBAT_HUD_APP_CLASSES = frozenset({'CockpitHUDRingApp', 'TargetSightsApp'})

_GUNSIGHT_CLASSES = frozenset({
    'Gunsight',
    'CentralGunsight',
    'AbrasionBlasterGunsight',
    'BeamGunsight',
    'BeamGunsightSmall',
    'CompositionScanner',
    'DataLinkGunsight',
    'MegashipScannerGunsight',
    'MissileGunsight',
    'ProjectileGunsight',
    'ProjectileGunsightSmall',
    'ScannerGunsight',
    'SeismicChargeGunsight',
    'XenoScannerGunsight',
})


def _read_weapon_slot_item(
    graph: DiscoveryPacket,
    slot_obj: dict,
    slot_cls: str,
    *,
    is_utility: bool,
    root_analysis_mode: bool | None,
    root_firegroup_warning: bool,
    cache: UISessionCache | None,
) -> WeaponSlotSnapshot | None:
    """Extract a WeaponSlotSnapshot from a CockpitHUDRingApp Hardpoint or UtilityHardpoint."""
    hide_vals = _batch_fields(
        graph, slot_obj,
        (('_hiding', 'boolean'), ('components:UtilityItem::_hiding', 'boolean')),
        cache, single_fn=_read_field_fast,
    )
    if hide_vals.get('_hiding') is True or hide_vals.get('components:UtilityItem::_hiding') is True:
        return None

    slot_specs: list[tuple[str, str]] = [
        ('_activeSide', 'int32'),
        ('components:ArcItem::_activeSide', 'int32'),
        ('components:UtilityItem::_activeSide', 'int32'),
        ('_currentStatus', 'int32'),
        ('components:UtilityItem::_currentStatus', 'int32'),
        ('_blockedByUIMode', 'boolean'),
        ('_analysisMode', 'boolean'),
        ('components:ArcItem::_analysisMode', 'boolean'),
    ]
    if is_utility:
        slot_specs.append(('_initialised', 'boolean'))
    svals = _batch_fields(graph, slot_obj, tuple(slot_specs), cache, single_fn=_read_field_fast)

    # Active side: 0=COMP_SIDE_LEFT, 1=COMP_SIDE_RIGHT
    side: str | None = None
    side_raw: int | None = None
    for s_fld in ('_activeSide', 'components:ArcItem::_activeSide', 'components:UtilityItem::_activeSide'):
        sv = svals.get(s_fld)
        if type(sv) is int:
            side_raw = sv
            if sv == 0:
                side = 'left'
            elif sv == 1:
                side = 'right'
            break

    # Status code (0..27 -> WEAPON_STATES) & status string read early so uninitialised
    # pooled UtilityHardpoint placeholders (_initialised=False, _activeSide not in (0,1),
    # status=0, no status string) are skipped before expensive wrapper/text walks.
    status_code: int | None = None
    for c_fld in ('_currentStatus', 'components:UtilityItem::_currentStatus'):
        cv = svals.get(c_fld)
        if type(cv) is int:
            status_code = cv
            break
    status_text = _clean_hud_text(_read_string_field_fast(graph, slot_obj, '_currentStatusStr', cache))

    if (
        is_utility
        and side is None
        and side_raw not in (0, 1)
        and status_code in (None, 0)
        and status_text is None
        and svals.get('_initialised') is False
    ):
        return None

    side_map = _batch_refs(graph, slot_obj, ('lhs', 'rhs'), cache, single_fn=_read_reference_fast)
    lhs_ref = side_map.get('lhs')
    rhs_ref = side_map.get('rhs')
    if side is None:
        if lhs_ref is not None and lhs_ref.get('own_visible') is True:
            side = 'left'
        elif rhs_ref is not None and rhs_ref.get('own_visible') is True:
            side = 'right'
        elif 'Lhs' in slot_cls:
            side = 'left'
        elif 'Rhs' in slot_cls:
            side = 'right'

    # Weapon name: prefer active side's wrapper, fallback to opposite wrapper or side clip's nameWrapper.
    name_flds = ('_rhsNameWrapper', '_lhsNameWrapper') if side == 'right' else ('_lhsNameWrapper', '_rhsNameWrapper')
    weapon_name: str | None = None
    for nfld in name_flds:
        weapon_name = _read_text_ref(graph, slot_obj, nfld, cache)
        if weapon_name:
            break
    if weapon_name is None:
        side_refs = (rhs_ref, lhs_ref) if side == 'right' else (lhs_ref, rhs_ref)
        for sref in side_refs:
            if sref is not None and sref.get('own_visible') is not False:
                weapon_name = _read_text_ref(graph, sref, 'nameWrapper', cache)
                if weapon_name:
                    break
    if weapon_name is None:
        weapon_name = _read_text_ref(graph, slot_obj, 'nameWrapper', cache)

    status_name = WEAPON_STATES.get(status_code) if status_code is not None else None

    # Status text fallback wrappers
    if status_text is None:
        st_flds = ('_rhsStatusWrapper', '_lhsStatusWrapper') if side == 'right' else ('_lhsStatusWrapper', '_rhsStatusWrapper')
        for sfld in st_flds:
            status_text = _read_text_ref(graph, slot_obj, sfld, cache)
            if status_text:
                break
    if status_text is None:
        side_refs = (rhs_ref, lhs_ref) if side == 'right' else (lhs_ref, rhs_ref)
        for sref in side_refs:
            if sref is not None and sref.get('own_visible') is not False:
                status_text = _read_text_ref(graph, sref, 'statusWrapper', cache)
                if status_text:
                    break
    if status_text is None:
        status_text = _read_text_ref(graph, slot_obj, 'statusWrapper', cache)

    # UI-mode blocking & analysis mode
    blocked_raw = svals.get('_blockedByUIMode')
    blocked_by_ui_mode = blocked_raw if isinstance(blocked_raw, bool) else root_firegroup_warning

    slot_analysis: bool | None = None
    for a_fld in ('_analysisMode', 'components:ArcItem::_analysisMode'):
        av = svals.get(a_fld)
        if isinstance(av, bool):
            slot_analysis = av
            break
    if slot_analysis is None:
        slot_analysis = root_analysis_mode

    # Tracking icon visibility
    tracking = False
    side_refs = (rhs_ref, lhs_ref) if side == 'right' else (lhs_ref, rhs_ref)
    for sref in (*side_refs, slot_obj):
        if sref is None or sref.get('own_visible') is False:
            continue
        trk = _read_reference_fast(graph, sref, 'trackingIcon', cache)
        if trk is not None:
            if trk.get('own_visible') is True:
                tracking = True
            break
    if not tracking and status_code == 19:  # STATUS_TRACKING
        tracking = True

    if weapon_name is None and status_code is None and status_text is None and not tracking:
        return None

    return WeaponSlotSnapshot(
        name=weapon_name,
        side=side,
        is_utility=is_utility,
        status_code=status_code,
        status_name=status_name,
        status_text=status_text,
        blocked_by_ui_mode=blocked_by_ui_mode,
        analysis_mode=slot_analysis,
        tracking=tracking,
    )


def _read_cockpit_hud_ring(
    graph: DiscoveryPacket,
    root: dict,
    cache: UISessionCache | None,
) -> tuple[list[WeaponSlotSnapshot], list[WeaponSlotSnapshot], bool | None, bool, str | None, str | None]:
    """Read active hardpoints, utility hardpoints, and firegroup/mode flags from CockpitHUDRingApp."""
    hardpoints: list[WeaponSlotSnapshot] = []
    utilities: list[WeaponSlotSnapshot] = []

    rvals = _batch_fields(
        graph, root, (('_analysisMode', 'boolean'), ('_showFiregroupWarning', 'boolean')),
        cache, single_fn=_read_field_fast,
    )
    am_val = rvals.get('_analysisMode')
    analysis_mode = am_val if isinstance(am_val, bool) else None
    fg_warn = rvals.get('_showFiregroupWarning') is True
    fg_lhs = _read_text_ref(graph, root, 'firegroupLhs', cache)
    fg_rhs = _read_text_ref(graph, root, 'firegroupRhs', cache)

    def _scan_container(cont_ref: dict | None, *, expect_utility: bool) -> None:
        if cont_ref is None or cont_ref.get('own_visible') is False:
            return
        cont_node = _display_node_for_ref(graph, cont_ref)
        if cont_node is None:
            return
        try:
            children = graph.menu.children(cont_node)
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            return
        for ch in children[:48]:
            if ch.get('own_visible') is False:
                continue
            ch_obj = _safe_from_display(graph, ch)
            if ch_obj is None:
                continue
            ch_cls = _safe_short_class_name(graph, ch_obj, cache)
            is_util_cls = ch_cls == 'UtilityHardpoint' or ch_cls.startswith(('UHardpointLhs', 'UHardpointRhs'))
            is_hp_cls = ch_cls == 'Hardpoint' or ch_cls.startswith(('HardpointLhs', 'HardpointRhs'))
            if expect_utility:
                if not is_util_cls:
                    continue
                slot = _read_weapon_slot_item(
                    graph, ch_obj, ch_cls,
                    is_utility=True,
                    root_analysis_mode=analysis_mode,
                    root_firegroup_warning=fg_warn,
                    cache=cache,
                )
                if slot is not None:
                    utilities.append(slot)
            else:
                if not is_hp_cls:
                    continue
                slot = _read_weapon_slot_item(
                    graph, ch_obj, ch_cls,
                    is_utility=False,
                    root_analysis_mode=analysis_mode,
                    root_firegroup_warning=fg_warn,
                    cache=cache,
                )
                if slot is not None:
                    hardpoints.append(slot)

    cont_refs = _batch_refs(graph, root, ('_arc', '_utilityContainer'), cache, single_fn=_read_reference_fast)
    arc_ref = cont_refs.get('_arc')
    if arc_ref is not None and analysis_mode is None:
        arc_am = _read_field_fast(graph, arc_ref, '_analysisMode', 'boolean', cache)
        if isinstance(arc_am, bool):
            analysis_mode = arc_am
    _scan_container(arc_ref, expect_utility=False)
    if not hardpoints:
        cont_ref = _read_reference_fast(graph, root, 'container', cache)
        _scan_container(cont_ref, expect_utility=False)

    util_ref = cont_refs.get('_utilityContainer')
    _scan_container(util_ref, expect_utility=True)

    return hardpoints, utilities, analysis_mode, fg_warn, fg_lhs, fg_rhs


def _read_target_sights(
    graph: DiscoveryPacket,
    root: dict,
    cache: UISessionCache | None,
    *,
    with_markers: bool = False,
) -> TargetSightSnapshot:
    """Read active LeadingSight, SubTargetBox, Gunsight, and MissileGunsight indicators from TargetSightsApp.

    ``with_markers`` also reads the names and distances on the navigation markers. The polling in a fight leaves them out.
    """
    markers: list[tuple[str, str]] = []
    leading_sight_visible = False
    subtarget_box_visible = False
    gunsight_state: int | None = None
    gunsight_firing = False
    gunsight_lock_text: str | None = None
    missile_locking = False
    missile_locked = False

    seen_addrs: set[int] = set()
    ind_conts = _batch_refs(
        graph, root, ('_largeIndicators', '_mediumIndicators', '_smallIndicators'),
        cache, single_fn=_read_reference_fast,
    )
    for cont_fld in ('_largeIndicators', '_mediumIndicators', '_smallIndicators'):
        cont_ref = ind_conts.get(cont_fld)
        if cont_ref is None or cont_ref.get('own_visible') is False:
            continue
        cont_node = _display_node_for_ref(graph, cont_ref)
        if cont_node is None:
            continue
        try:
            children = graph.menu.children(cont_node)
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            continue
        for ch in children[:48]:
            addr = ch.get('address')
            if (not addr or addr in seen_addrs
                    or ch.get('own_visible') is not True
                    or ch.get('kind') != 'container'):
                continue
            seen_addrs.add(addr)
            ind_obj = _safe_from_display(graph, ch)
            if ind_obj is None:
                continue
            ind_cls = _safe_short_class_name(graph, ind_obj, cache)

            if ind_cls == 'LeadingSight' or 'LeadingSight' in ind_cls:
                leading_sight_visible = True
                continue
            if ind_cls == 'SubTargetBox' or 'SubTargetBox' in ind_cls:
                subtarget_box_visible = True
                continue
            if ind_cls == 'NavMarker':
                if with_markers:
                    texts = texts_by_name(graph, ch)
                    if texts.get('label') and texts.get('distance'):
                        markers.append((texts['label'], texts['distance']))
                continue

            is_missile = ind_cls == 'MissileGunsight' or 'MissileGunsight' in ind_cls
            is_gunsight = is_missile or ind_cls in _GUNSIGHT_CLASSES or 'Gunsight' in ind_cls
            if not is_gunsight:
                continue

            ivars = _batch_fields(
                graph, ind_obj, (('_state', 'int32'), ('_firing', 'boolean')),
                cache, single_fn=_read_field_fast,
            )
            st_val = ivars.get('_state')
            if type(st_val) is int:
                if gunsight_state is None or (gunsight_state == 0 and st_val != 0):
                    gunsight_state = st_val
            if ivars.get('_firing') is True:
                gunsight_firing = True

            if is_missile:
                irefs = _batch_refs(
                    graph, ind_obj, ('_current', 'locking', 'locked'),
                    cache, single_fn=_read_reference_fast,
                )
                cur_ref = irefs.get('_current')
                locking_ref = irefs.get('locking')
                locked_ref = irefs.get('locked')
            else:
                cur_ref = _read_reference_fast(graph, ind_obj, '_current', cache)
                locking_ref = None
                locked_ref = None
            if gunsight_lock_text is None:
                if cur_ref is not None and cur_ref.get('own_visible') is not False:
                    gunsight_lock_text = _read_text_ref(graph, cur_ref, 'lockText', cache)
                if gunsight_lock_text is None:
                    gunsight_lock_text = _read_text_ref(graph, ind_obj, 'lockText', cache)

            if is_missile:
                if locking_ref is not None and locking_ref.get('own_visible') is True:
                    missile_locking = True
                    if gunsight_lock_text is None:
                        gunsight_lock_text = _read_text_ref(graph, locking_ref, 'lockText', cache)
                if locked_ref is not None and locked_ref.get('own_visible') is True:
                    missile_locked = True
                    if gunsight_lock_text is None:
                        gunsight_lock_text = _read_text_ref(graph, locked_ref, 'lockText', cache)
                if cur_ref is not None and cur_ref.get('own_visible') is not False:
                    cur_cls = _safe_short_class_name(graph, cur_ref, cache)
                    if cur_cls == 'MissileGunsightLocking':
                        missile_locking = True
                    elif cur_cls == 'MissileGunsightLocked':
                        missile_locked = True

    return TargetSightSnapshot(
        leading_sight_visible=leading_sight_visible,
        subtarget_box_visible=subtarget_box_visible,
        gunsight_state=gunsight_state,
        gunsight_firing=gunsight_firing,
        gunsight_lock_text=gunsight_lock_text,
        missile_locking=missile_locking,
        missile_locked=missile_locked,
        markers=tuple(markers),
    )


def read_combat_hud(
    session,
    context: Any = None,
    cache: UISessionCache | None = None,
    *,
    game: dict | None = None,
    limits: Limits | None = None,
    include_target_sights: bool = True,
    with_markers: bool = False,
) -> CombatHudSnapshot | None:
    """Read live CockpitHUDRingApp hardpoints/utilities and optional TargetSightsApp reticles in one packet."""
    resolved_game = _resolve_game_arg(session, context, game)
    if identity_key(session.game) != identity_key(resolved_game) or session.build_id != BUILD_ID:
        raise ValueError('scaleform_combat_hud_identity_mismatch')

    if cache is not None and cache.module_base != session.module_base:
        cache.clear(session.module_base)

    target_classes = (
        _COMBAT_HUD_APP_CLASSES if include_target_sights else frozenset({'CockpitHUDRingApp'})
    )
    limits = limits or Limits(max_requests=3500, max_seconds=1.5, max_nodes=384, max_depth=16, max_children=128)
    io = ModuleWatchReads(session, limits, emit=None)
    io.pending_late_texts = []
    io.pending_text_validators = []

    if getattr(session, 'supports_fast_packet', False) is True:
        session.begin(limits.max_requests, math.ceil(limits.max_seconds * 1000), fast=True)
    else:
        session.begin(limits.max_requests, math.ceil(limits.max_seconds * 1000))

    found_ring = False
    found_sights = False
    hardpoints: list[WeaponSlotSnapshot] = []
    utilities: list[WeaponSlotSnapshot] = []
    analysis_mode: bool | None = None
    show_firegroup_warning = False
    firegroup_lhs: str | None = None
    firegroup_rhs: str | None = None
    target_sights = TargetSightSnapshot()
    packet_end = None
    failed = False

    try:
        hud_key = 'combat_all' if include_target_sights else 'combat_ring'
        fast_hit = validate_hud_roots_fast(
            io, session.module_base, cache, hud_key,
            read_chain_fn=_read_resource_chain_fast,
            class_name_fn=_cached_class_name,
            packet_cls=DiscoveryPacket,
        )
        if fast_hit is not None:
            for tgt in fast_hit['targets']:
                cls_t, graph_t, root_t = tgt['cls'], tgt['graph'], tgt['root']
                if cls_t == 'CockpitHUDRingApp' and not found_ring:
                    found_ring = True
                    if root_t.get('own_visible') is not False:
                        (
                            hardpoints,
                            utilities,
                            analysis_mode,
                            show_firegroup_warning,
                            firegroup_lhs,
                            firegroup_rhs,
                        ) = _read_cockpit_hud_ring(graph_t, root_t, cache)
                elif include_target_sights and cls_t == 'TargetSightsApp' and not found_sights:
                    found_sights = True
                    if root_t.get('own_visible') is not False:
                        target_sights = _read_target_sights(graph_t, root_t, cache, with_markers=with_markers)
        else:
            registry = read_ui_scheduler_components(
                io.read, io.module_read, build_id=BUILD_ID, module_base=session.module_base,
                recheck=False,
            )
            seen: set[int] = set()
            all_settled = True
            scan_clean = True
            fast_targets: list[dict[str, Any]] = []
            try:
                io._button_group_meta = {}
            except Exception:
                pass
            comps = registry['components']
            order = list(range(len(comps)))
            if (cache is not None and cache.combat_component_index is not None
                    and 0 <= cache.combat_component_index < len(comps)):
                idx0 = cache.combat_component_index
                order = [idx0] + [i for i in order if i != idx0]
            for comp_idx in order:
                if found_ring and (found_sights or not include_target_sights):
                    break
                comp = comps[comp_idx]
                group = _read_registered_resources_fast(io, session.module_base, comp)
                if not group['settled']:
                    all_settled = False
                    continue
                mgr = number(group['manager'])
                verified_holders = _validate_group_non_target_holders(
                    io, cache, group['resources'], target_classes, seen,
                )
                for row in _sort_resources_for_classes(group['resources'], cache, target_classes):
                    if found_ring and (found_sights or not include_target_sights):
                        break
                    res = number(row['resource'])
                    if res in seen:
                        continue
                    seen.add(res)
                    if cache is not None and verified_holders and res in verified_holders:
                        pre_cls = cache.get_resource_class(res)
                        if pre_cls is not None and pre_cls not in target_classes:
                            continue
                    graph = DiscoveryPacket(io, session.module_base)
                    try:
                        chain = _read_resource_chain_fast(io, session.module_base, res, number(row['node']) + 16, mgr)
                        root_addr = number(chain['root'])
                        holder_addr = number(chain['holder']) if 'holder' in chain else None
                        if cache is not None:
                            prev_root = cache.resource_roots.get(res)
                            prev_holder = cache.resource_holders.get(res)
                            if ((prev_root is not None and prev_root != root_addr)
                                    or (prev_holder is not None and holder_addr is not None and prev_holder != holder_addr)):
                                cache.invalidate_resource(res, clear_traits=True)
                            cached_cls = cache.get_resource_class(res, root_addr, holder_addr=holder_addr)
                            if cached_cls is not None and cached_cls not in target_classes:
                                continue
                        root = graph.from_display(root_addr, number(chain['root_owner_slot']))
                        cls = _cached_class_name(graph, root, cache)
                        if cache is not None:
                            cache.set_resource_class(res, cls, root_addr, holder_addr=holder_addr)
                    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                        raise
                    except Exception:
                        scan_clean = False
                        continue

                    if cls == 'CockpitHUDRingApp' and not found_ring:
                        found_ring = True
                        fast_targets.append({
                            'comp_idx': comp_idx, 'res': res, 'node_addr': number(row['node']),
                            'mgr': mgr, 'expected_root': root_addr, 'expected_holder': holder_addr,
                            'expected_cls': cls,
                        })
                        if cache is not None:
                            cache.combat_component_index = comp_idx
                        if root.get('own_visible') is not False:
                            (
                                hardpoints,
                                utilities,
                                analysis_mode,
                                show_firegroup_warning,
                                firegroup_lhs,
                                firegroup_rhs,
                            ) = _read_cockpit_hud_ring(graph, root, cache)
                    elif include_target_sights and cls == 'TargetSightsApp' and not found_sights:
                        found_sights = True
                        fast_targets.append({
                            'comp_idx': comp_idx, 'res': res, 'node_addr': number(row['node']),
                            'mgr': mgr, 'expected_root': root_addr, 'expected_holder': holder_addr,
                            'expected_cls': cls,
                        })
                        if cache is not None and cache.combat_component_index is None:
                            cache.combat_component_index = comp_idx
                        if root.get('own_visible') is not False:
                            target_sights = _read_target_sights(graph, root, cache, with_markers=with_markers)
            if cache is not None and all_settled and scan_clean and fast_targets:
                missing_opt = not (found_ring and (found_sights or not include_target_sights))
                entry = capture_hud_fast_entry(
                    io, session.module_base, registry, fast_targets,
                    all_settled=all_settled, missing_optional=missing_opt,
                )
                if entry is not None:
                    cache.hud_roots_fast[hud_key] = entry
    except BaseException:
        failed = True
        raise
    finally:
        packet_end = _finish_packet(session, discard_only=failed)

    if (not isinstance(packet_end, dict)
            or packet_end.get('validated') is not True
            or packet_end.get('identity_and_file_verified_at_end') is not True
            or not (found_ring or found_sights)):
        return None

    return CombatHudSnapshot(
        hardpoints=tuple(hardpoints),
        utility_hardpoints=tuple(utilities),
        analysis_mode=analysis_mode,
        show_firegroup_warning=show_firegroup_warning,
        firegroup_lhs=firegroup_lhs,
        firegroup_rhs=firegroup_rhs,
        target_sights=target_sights,
        validated=True,
        elapsed_ms=packet_end.get('elapsed_ms', 0),
        request_count=io.count,
    )
