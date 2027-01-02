"""Read-only Scaleform compass, cargo scoop reticle, and location-pointer reader."""
from __future__ import annotations

import math
import struct

from elite_access.native_client import NativeReadError
from native.current_menu_probe import BUILD_ID, Limits, identity_key, number
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.module_watch import ModuleWatchReads
from native.scaleform.dom import _clean_hud_text, _collect_named_texts, _display_node_for_ref
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.hud._fast_root import (
    _batch_fields,
    _batch_refs,
    capture_hud_fast_entry,
    gauges_fit,
    validate_hud_roots_fast,
)
from native.scaleform.hud.compass_math import (
    CARGO_SCOOP_DEFAULT_CENTRAL_HEIGHT,
    CARGO_SCOOP_DEFAULT_CENTRAL_WIDTH,
    CARGO_SCOOP_DEFAULT_HEIGHT,
    CARGO_SCOOP_DEFAULT_WIDTH,
    _DISPLAY_GEOM_PTR_OFFSET,
    cargo_scoop_exit_vector_from_twips,
    cargo_scoop_vector_from_twips,
    PointerWatch,
    compass_vector_from_twips,
    driver_pointer_direction,
    location_pointer_vector_from_deg,
)
from native.scaleform.hud.telemetry import _read_target_panel_summary, _shown_material
from native.scaleform.memory import (
    _cached_class_name,
    _display_node_with_name,
    _read_field_fast,
    _read_reference_fast,
)
from native.scaleform.models import CompassSnapshot, UIReadAborted, UISessionCache
from native.scaleform.resources import (
    _finish_packet,
    _read_registered_resources_fast,
    _read_resource_chain_fast,
    _validate_group_non_target_holders,
)
from native.ui_scheduler_discovery import read_ui_scheduler_components


_COMPASS_APP_CLASSES = frozenset({'CockpitGaugePanelApp', 'TargetSightsApp'})


def _sort_compass_resources(rows: list[dict], cache: UISessionCache | None) -> list[dict]:
    if cache is None or len(rows) <= 1:
        return rows

    def _rank(row: dict) -> int:
        cached = cache.get_resource_class(number(row['resource']))
        if cached == 'CockpitGaugePanelApp':
            return 0
        if cached == 'TargetSightsApp':
            return 1
        if cached is None:
            return 2
        return 3

    return sorted(rows, key=_rank)


def _read_location_pointer(
    graph: DiscoveryPacket,
    io: ModuleWatchReads,
    root: dict,
    root_addr: int,
    cache: UISessionCache | None,
    driver_nose: tuple[float, float, float] | None = None,
) -> tuple[str | None, float | None, bool] | None:
    """Read an active 3D waypoint LocationPointer from TargetSightsApp._largeIndicators.

    ``driver_nose`` is the direction of an SRV. The box around a settlement does not take the arrow away there,
    unless the arrow has stopped following the SRV.

    Returns ``(label, pointer_rotation_deg, show_pointer)`` when a visible
    ``components::LocationPointer`` (e.g. tutorial checkpoint ``Target``) is active,
    else ``None``.
    """
    try:
        root_node = graph.nodes.get(root_addr, {})
        if root_node.get('own_visible') is not True:
            return None
        large_node = None
        large_ref = _read_reference_fast(graph, root, '_largeIndicators', cache)
        if large_ref is not None and large_ref.get('own_visible') is not False:
            large_node = _display_node_for_ref(graph, large_ref)
        if large_node is None:
            rn = {**root_node, 'path': []}
            for ch in graph.menu.children(rn)[:8]:
                if ch.get('own_visible') is False or ch.get('kind') != 'container':
                    continue
                try:
                    co = graph.from_display(ch['address'], ch['owner_slot'])
                    cn = _cached_class_name(graph, co, cache)
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    continue
                if cn == 'components::LargeIndicators':
                    large_node = ch
                    break
        if large_node is None:
            return None

        lp_candidate: dict | None = None
        boxed = False
        for child in graph.menu.children(large_node)[:24]:
            if child.get('own_visible') is not True or child.get('kind') != 'container':
                continue
            try:
                lp_obj = graph.from_display(child['address'], child['owner_slot'])
                lp_cls = _cached_class_name(graph, lp_obj, cache)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                continue
            # Fail closed when a ship/contact TargetData bracket is visibly active:
            # Elite stops updating the tutorial LocationPointer while a combat/contact
            # target is locked, leaving stale frozen rotation values in the atlas pool.
            if lp_cls == 'components::TargetData':
                if driver_nose is None or cache is None:
                    return None
                boxed = True
            if lp_candidate is None and lp_cls in ('components::LocationPointer', 'components::LocationPointerLimpet'):
                lp_candidate = lp_obj

        if lp_candidate is None:
            return None
        tint_ref = _read_reference_fast(graph, lp_candidate, 'tint', cache)
        if tint_ref is None or tint_ref.get('own_visible') is False:
            return None
        tint_node = _display_node_for_ref(graph, tint_ref)
        if tint_node is None:
            return None
        label: str | None = None
        show_pointer = False
        rot_deg: float | None = None
        for sub in graph.menu.children(tint_node)[:12]:
            sname = sub.get('name')
            if sname == 'pointer':
                show_pointer = (sub.get('own_visible') is True)
                p_addr = sub['address']
                p_slot = sub['owner_slot']
                try:
                    gptr = struct.unpack(
                        '<Q', io.read(p_addr + _DISPLAY_GEOM_PTR_OFFSET, 8, p_slot, p_addr, 0xe8),
                    )[0]
                    if gptr and not (gptr & 7):
                        rot = struct.unpack(
                            '<d', io.read(gptr + 0x18, 8, p_addr + _DISPLAY_GEOM_PTR_OFFSET, gptr, 0x20),
                        )[0]
                        if math.isfinite(rot) and -3600.0 <= rot <= 3600.0:
                            rot_deg = float(rot)
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    pass
            elif sname in ('leftLabel', 'rightLabel') and sub.get('own_visible') is not False and sub.get('kind') == 'text':
                try:
                    cleaned = _clean_hud_text(graph.menu.text(sub))
                    if cleaned and not cleaned.startswith('&'):
                        label = cleaned
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    pass
        if driver_nose is not None and cache is not None:
            if cache.pointer_watch is None:
                cache.pointer_watch = PointerWatch()
            if not cache.pointer_watch.alive(rot_deg, show_pointer, driver_nose) and boxed:
                return None
        return (label, rot_deg, show_pointer)
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return None


def read_compass_state(
    session,
    *,
    game: dict,
    cache: UISessionCache | None = None,
    limits: Limits | None = None,
    driver_nose: tuple[float, float, float] | None = None,
) -> CompassSnapshot | None:
    """Read live 3D compass target vector from CockpitGaugePanelApp._content.compass."""
    if identity_key(session.game) != identity_key(game) or session.build_id != BUILD_ID:
        raise ValueError('scaleform_compass_identity_mismatch')

    if cache is not None and cache.module_base != session.module_base:
        cache.clear(session.module_base)

    limits = limits or Limits(max_requests=2500, max_seconds=1.2, max_nodes=256, max_depth=16, max_children=256)
    io = ModuleWatchReads(session, limits, emit=None)
    io.pending_late_texts = []
    io.pending_text_validators = []

    if getattr(session, 'supports_fast_packet', False) is True:
        session.begin(limits.max_requests, math.ceil(limits.max_seconds * 1000), fast=True)
    else:
        session.begin(limits.max_requests, math.ceil(limits.max_seconds * 1000))
    found_gauge = False
    cmp_visible = False
    prev_dir = 0
    raw_x = 0
    raw_y = 0
    scoop_visible = False
    scoop_canister_visible = False
    scoop_icon_has_xy = False
    scoop_raw_x = 0
    scoop_raw_y = 0
    scoop_width = CARGO_SCOOP_DEFAULT_WIDTH
    scoop_height = CARGO_SCOOP_DEFAULT_HEIGHT
    scoop_cwidth = CARGO_SCOOP_DEFAULT_CENTRAL_WIDTH
    scoop_cheight = CARGO_SCOOP_DEFAULT_CENTRAL_HEIGHT
    scoop_warning: str | None = None
    scoop_target_name: str | None = None
    scoop_target_dist: str | None = None
    found_target_sights = False
    has_locked_target = False
    loc_ptr_result: tuple[str | None, float | None, bool] | None = None
    packet_end = None
    failed = False

    def _read_gauge_panel(graph: DiscoveryPacket, root: dict) -> None:
        nonlocal found_gauge, cmp_visible, prev_dir, raw_x, raw_y
        nonlocal scoop_visible, scoop_canister_visible, scoop_icon_has_xy
        nonlocal scoop_raw_x, scoop_raw_y, scoop_width, scoop_height
        nonlocal scoop_cwidth, scoop_cheight, scoop_warning
        nonlocal scoop_target_name, scoop_target_dist, has_locked_target, loc_ptr_result

        found_gauge = True
        crefs = _batch_refs(graph, root, ('_content', 'content'), cache, single_fn=_read_reference_fast)
        content = crefs.get('_content') or crefs.get('content')
        if content is None:
            return

        cmp_ref = _read_reference_fast(graph, content, 'compass', cache)
        if cmp_ref is not None:
            cmp_visible = cmp_ref.get('own_visible') is not False
            pdir = _read_field_fast(graph, cmp_ref, '_prevDir', 'int32', cache)
            prev_dir = int(pdir) if isinstance(pdir, int) else 0
            # _prevDir: 1=front orange, 2=front cyan (FSD/Escape Vector),
            #           3=behind orange, 4=behind cyan (FSD/Escape Vector).
            if cmp_visible and prev_dir in (1, 2, 3, 4):
                try:
                    ptr_ref = _read_reference_fast(graph, cmp_ref, 'pointer', cache)
                    if ptr_ref is None:
                        cmp_visible = False
                    else:
                        pdisp = ptr_ref.get('display')
                        pas3 = ptr_ref.get('as3')
                        if pdisp and pas3:
                            geom_ptr_raw = io.read(
                                pdisp + _DISPLAY_GEOM_PTR_OFFSET, 8, pas3 + 0x88, pdisp, 0xe8,
                            )
                            geom_addr = struct.unpack('<Q', geom_ptr_raw)[0]
                            if geom_addr and not (geom_addr & 7):
                                xy_raw = io.read(geom_addr, 8, pdisp + _DISPLAY_GEOM_PTR_OFFSET, geom_addr, 0x18)
                                raw_x, raw_y = struct.unpack('<2i', xy_raw)
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    cmp_visible = False

        try:
            cs_ref = _read_reference_fast(graph, content, 'cargoScoop', cache)
            if cs_ref is not None and cs_ref.get('own_visible') is not False:
                scoop_visible = True
                cs_vals = _batch_fields(
                    graph, cs_ref,
                    (('_width', 'number'), ('_height', 'number'),
                     ('_centralWidth', 'number'), ('_centralHeight', 'number')),
                    cache, single_fn=_read_field_fast,
                )
                w_val = cs_vals.get('_width')
                h_val = cs_vals.get('_height')
                cw_val = cs_vals.get('_centralWidth')
                ch_val = cs_vals.get('_centralHeight')
                if isinstance(w_val, (int, float)) and w_val > 1.0:
                    scoop_width = float(w_val)
                if isinstance(h_val, (int, float)) and h_val > 1.0:
                    scoop_height = float(h_val)
                if isinstance(cw_val, (int, float)) and cw_val > 1.0:
                    scoop_cwidth = float(cw_val)
                if isinstance(ch_val, (int, float)) and ch_val > 1.0:
                    scoop_cheight = float(ch_val)

                cs_refs = _batch_refs(graph, cs_ref, ('canisterBox', 'info'), cache, single_fn=_read_reference_fast)
                cbox_ref = cs_refs.get('canisterBox')
                if cbox_ref is not None:
                    cbox_vis = cbox_ref.get('own_visible') is not False
                    cb_disp = cbox_ref.get('display')
                    if cb_disp and cb_disp in graph.nodes:
                        cb_node = _display_node_with_name(graph, cb_disp, path=[])
                        for ch in graph.menu.children(cb_node)[:8]:
                            if ch.get('own_visible') is False:
                                continue
                            if ch.get('name') == 'canisterIcon' or ch.get('kind') == 'container':
                                icon_disp = ch['address']
                                icon_slot = ch['owner_slot']
                                gptr_raw = io.read(
                                    icon_disp + _DISPLAY_GEOM_PTR_OFFSET, 8, icon_slot, icon_disp, 0xe8,
                                )
                                gptr = struct.unpack('<Q', gptr_raw)[0]
                                if gptr and not (gptr & 7):
                                    xy_raw = io.read(
                                        gptr, 8, icon_disp + _DISPLAY_GEOM_PTR_OFFSET, gptr, 0x18,
                                    )
                                    scoop_raw_x, scoop_raw_y = struct.unpack('<2i', xy_raw)
                                    scoop_icon_has_xy = True
                                    if cbox_vis:
                                        scoop_canister_visible = True
                                break

                info_ref = cs_refs.get('info')
                if (info_ref is not None and info_ref.get('own_visible') is not False
                        and info_ref.get('display') in graph.nodes):
                    info_node = _display_node_with_name(graph, info_ref['display'], path=[])
                    for _fname, raw_txt in _collect_named_texts(graph, info_node, max_nodes=8):
                        cleaned = _clean_text_token(raw_txt)
                        if cleaned:
                            scoop_warning = cleaned
                            break

                scoop_target_name, _tgt_type, scoop_target_dist = _read_target_panel_summary(
                    graph, content, cache,
                )
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            scoop_visible = False
        # With a destination set, both displays show. The scoop panel counts while it is about something to scoop.
        # In an SRV the compass stays, because its routes are planned from the compass or the target.
        if scoop_visible and cmp_visible and prev_dir in (1, 2, 3, 4):
            if driver_nose is not None:
                scoop_visible = False
            elif not scoop_canister_visible:
                target_panel = _read_reference_fast(graph, content, 'targetPanel', cache)
                scoop_visible = _shown_material(graph, target_panel, cache) is not None
        if not (cmp_visible and prev_dir in (1, 2, 3, 4)) and not scoop_visible:
            try:
                locked_name, _locked_type, _locked_dist = _read_target_panel_summary(graph, content, cache)
                if locked_name:
                    has_locked_target = True
                    loc_ptr_result = None
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass

    try:
        fast_hit = validate_hud_roots_fast(
            io, session.module_base, cache, 'compass',
            read_chain_fn=_read_resource_chain_fast,
            class_name_fn=_cached_class_name,
            packet_cls=DiscoveryPacket,
        )
        in_srv = driver_nose is not None
        if fast_hit is not None and not all(gauges_fit(t['root'], in_srv) for t in fast_hit['targets'] if t['cls'] == 'CockpitGaugePanelApp'):
            fast_hit = None
            if cache is not None:
                cache.hud_roots_fast.pop('compass', None)  # so that the search below notes the right ones
        if fast_hit is not None:
            gauge_tgts = [t for t in fast_hit['targets'] if t['cls'] == 'CockpitGaugePanelApp']
            sights_tgts = [t for t in fast_hit['targets'] if t['cls'] == 'TargetSightsApp']
            for tgt in gauge_tgts:
                _read_gauge_panel(tgt['graph'], tgt['root'])
                break
            if (sights_tgts and not (cmp_visible and prev_dir in (1, 2, 3, 4))
                    and not scoop_visible and not has_locked_target):
                stgt = sights_tgts[0]
                loc_ptr_result = _read_location_pointer(
                    stgt['graph'], io, stgt['root'], stgt['root_addr'], cache, driver_nose,
                )
        else:
            registry = read_ui_scheduler_components(
                io.read, io.module_read, build_id=BUILD_ID, module_base=session.module_base,
                recheck=False,
            )
            seen: set[int] = set()
            all_settled = True
            scan_clean = True
            broke_early = False
            need_fast_seed = (
                cache is not None
                and 'compass' not in cache.hud_roots_fast
                and callable(getattr(io, 'read_many', None))
                and callable(getattr(io, 'module_read', None))
                and getattr(getattr(io, 'session', None), 'supports_read_batch', False) is True
            )
            fast_targets: list[dict] = []
            try:
                io._button_group_meta = {}
            except Exception:
                pass
            comps = registry['components']
            order = list(range(len(comps)))
            if (cache is not None and cache.gauge_component_index is not None
                    and 0 <= cache.gauge_component_index < len(comps)):
                idx0 = cache.gauge_component_index
                order = [idx0] + [i for i in order if i != idx0]
            for comp_idx in order:
                comp = comps[comp_idx]
                if found_gauge and (found_target_sights or not need_fast_seed):
                    broke_early = True
                    break
                group = _read_registered_resources_fast(io, session.module_base, comp)
                if not group['settled']:
                    all_settled = False
                    continue
                mgr = number(group['manager'])
                verified_holders = _validate_group_non_target_holders(
                    io, cache, group['resources'], _COMPASS_APP_CLASSES, seen,
                )
                for row in _sort_compass_resources(group['resources'], cache):
                    res = number(row['resource'])
                    if res in seen:
                        continue
                    seen.add(res)
                    if cache is not None and verified_holders and res in verified_holders:
                        pre_cls = cache.get_resource_class(res)
                        if pre_cls is not None and pre_cls not in _COMPASS_APP_CLASSES:
                            if found_gauge and (found_target_sights or not need_fast_seed):
                                broke_early = True
                                break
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
                            if cached_cls is not None and cached_cls not in _COMPASS_APP_CLASSES:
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

                    if cls == 'TargetSightsApp':
                        found_target_sights = True
                        fast_targets.append({
                            'comp_idx': comp_idx, 'res': res, 'node_addr': number(row['node']),
                            'mgr': mgr, 'expected_root': root_addr, 'expected_holder': holder_addr,
                            'expected_cls': cls,
                        })
                        if not (cmp_visible and prev_dir in (1, 2, 3, 4)) and not scoop_visible and not has_locked_target:
                            loc_ptr_result = _read_location_pointer(graph, io, root, root_addr, cache, driver_nose)
                        if found_gauge:
                            break
                        continue

                    if cls != 'CockpitGaugePanelApp' or not gauges_fit(root, in_srv):
                        continue

                    fast_targets.append({
                        'comp_idx': comp_idx, 'res': res, 'node_addr': number(row['node']),
                        'mgr': mgr, 'expected_root': root_addr, 'expected_holder': holder_addr,
                        'expected_cls': cls,
                    })
                    if cache is not None:
                        cache.gauge_component_index = comp_idx
                    _read_gauge_panel(graph, root)
                    if (found_target_sights or not need_fast_seed) and (
                        (cmp_visible and prev_dir in (1, 2, 3, 4)) or scoop_visible or has_locked_target or found_target_sights
                    ):
                        broke_early = True
                        break
            if cache is not None and all_settled and scan_clean and found_gauge and fast_targets and (found_target_sights or not broke_early):
                entry = capture_hud_fast_entry(
                    io, session.module_base, registry, fast_targets,
                    all_settled=all_settled, missing_optional=(not found_target_sights),
                )
                if entry is not None:
                    cache.hud_roots_fast['compass'] = entry
    except BaseException:
        failed = True
        raise
    finally:
        packet_end = _finish_packet(session, discard_only=failed)

    if (not isinstance(packet_end, dict)
            or packet_end.get('validated') is not True
            or packet_end.get('identity_and_file_verified_at_end') is not True
            or not found_gauge):
        return None

    destination = None
    if cmp_visible and prev_dir in (1, 2, 3, 4):
        vec, az_deg, el_deg, off_deg, aligned = compass_vector_from_twips(raw_x, raw_y, prev_dir)
        destination = CompassSnapshot(
            active=True,
            in_front=(prev_dir in (1, 2)),
            prev_dir=prev_dir,
            raw_x=raw_x,
            raw_y=raw_y,
            vector=vec,
            azimuth_deg=az_deg,
            elevation_deg=el_deg,
            off_axis_deg=off_deg,
            aligned=aligned,
            validated=True,
            elapsed_ms=packet_end.get('elapsed_ms', 0),
            request_count=io.count,
            source='compass',
        )
        if not scoop_visible:
            return destination

    if scoop_visible:
        if scoop_canister_visible:
            vec, az_deg, el_deg, off_deg, aligned, in_zone, path_error = cargo_scoop_vector_from_twips(
                scoop_raw_x,
                scoop_raw_y,
                width=scoop_width,
                height=scoop_height,
                central_width=scoop_cwidth,
                central_height=scoop_cheight,
                distance_text=scoop_target_dist,
            )
            return CompassSnapshot(
                active=True,
                in_front=True,
                prev_dir=1,
                raw_x=scoop_raw_x,
                raw_y=scoop_raw_y,
                vector=vec,
                azimuth_deg=az_deg,
                elevation_deg=el_deg,
                off_axis_deg=off_deg,
                aligned=aligned,
                validated=True,
                elapsed_ms=packet_end.get('elapsed_ms', 0),
                request_count=io.count,
                source='cargo_scoop',
                scoop_in_range=in_zone,
                scoop_path_error=path_error,
                scoop_out_of_cone=False,
                scoop_warning=scoop_warning,
                target_name=scoop_target_name,
                target_distance=scoop_target_dist,
                destination=destination,
            )
        if scoop_target_name or scoop_target_dist:
            exit_vec, exit_az, exit_el, exit_off = cargo_scoop_exit_vector_from_twips(
                scoop_raw_x if scoop_icon_has_xy else None,
                scoop_raw_y if scoop_icon_has_xy else None,
                width=scoop_width,
                height=scoop_height,
                central_width=scoop_cwidth,
                central_height=scoop_cheight,
            )
            return CompassSnapshot(
                active=True,
                in_front=False,
                prev_dir=3,
                raw_x=scoop_raw_x if scoop_icon_has_xy else 0,
                raw_y=scoop_raw_y if scoop_icon_has_xy else 0,
                vector=exit_vec,
                azimuth_deg=exit_az,
                elevation_deg=exit_el,
                off_axis_deg=exit_off,
                aligned=False,
                validated=True,
                elapsed_ms=packet_end.get('elapsed_ms', 0),
                request_count=io.count,
                source='cargo_scoop',
                scoop_in_range=False,
                scoop_out_of_cone=True,
                scoop_warning=scoop_warning,
                target_name=scoop_target_name,
                target_distance=scoop_target_dist,
                destination=destination,
            )
        return CompassSnapshot(
            active=False,
            in_front=False,
            prev_dir=0,
            validated=True,
            elapsed_ms=packet_end.get('elapsed_ms', 0),
            request_count=io.count,
            source='cargo_scoop',
            scoop_in_range=False,
            scoop_out_of_cone=False,
            scoop_warning=scoop_warning,
            target_name=scoop_target_name,
            target_distance=scoop_target_dist,
            destination=destination,
        )

    if loc_ptr_result is not None and not has_locked_target:
        lp_label, lp_rot, lp_show = loc_ptr_result
        vec, az_deg, el_deg, off_deg, aligned = location_pointer_vector_from_deg(
            lp_rot, show_pointer=lp_show,
        )
        driver = driver_pointer_direction(lp_rot, show_pointer=lp_show) if driver_nose is not None else None
        if driver is not None:
            vec, az_deg, side_only = driver
            el_deg, off_deg, aligned = 0.0, abs(az_deg), az_deg == 0.0
        raw_deg_c = int(round((float(lp_rot) % 360.0) * 100.0)) if lp_rot is not None else -1
        return CompassSnapshot(
            active=driver is not None or driver_nose is None,
            in_front=abs(az_deg) < 90.0,
            prev_dir=1,
            raw_x=raw_deg_c,
            raw_y=(1 if lp_show else 0),
            vector=vec,
            azimuth_deg=az_deg,
            elevation_deg=el_deg,
            off_axis_deg=off_deg,
            aligned=aligned,
            validated=True,
            elapsed_ms=packet_end.get('elapsed_ms', 0),
            request_count=io.count,
            source='location_pointer',
            target_name=lp_label,
            side_only=driver is not None and side_only,
        )

    return CompassSnapshot(
        active=False,
        in_front=False,
        prev_dir=prev_dir,
        validated=True,
        elapsed_ms=packet_end.get('elapsed_ms', 0),
        request_count=io.count,
        source='compass',
    )
