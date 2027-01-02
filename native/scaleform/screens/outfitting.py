"""Outfitting3App slots screen, section context, and shop/equipped item detail readers."""
from __future__ import annotations

from typing import Any

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform._i18n import _pick, _t
from native.scaleform.blocks import page_lines
from native.scaleform.dom import (
    _SLOT_SIZE_RE,
    _collect_structured_texts,
    _find_ancestor,
    _read_ref_or_child_node,
    _read_ref_or_child_text,
    _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.labels import _short_class_name
from native.scaleform.memory import (
    _display_node_with_name,
    _read_fields_fast,
    _read_references_fast,
)
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.screens._batch import (
    _read_refs_or_child_nodes_batch,
    _read_refs_or_child_texts_batch,
    _read_string_fields_fast,
)
from native.scaleform.screens.outfitting_helpers import (
    _clean_outfitting_transfer_time,
    _outfitting_panel_matches_focus,
)


def _peek_slots_screen_state(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    cache: UISessionCache | None,
    *,
    need_item_title: bool = True,
    need_group_name: bool = True,
    need_equip_actions: bool = True,
    known_normal_mode: bool = False,
) -> dict[str, Any]:
    """Read live SlotsScreen mode, group header, and visible itemDetails/equipItemDetails labels."""
    state: dict[str, Any] = {
        'slots_screen': False,
        'title': None,
        'group_name': None,
        'equip_mode': False,
        'current_item_title': None,
        'equip_item_title': None,
        'equip_action_text': None,
        'equip_disabled_text': None,
    }
    slots = _find_ancestor(ancestors, classes=('SlotsScreen',), names=('slotsScreen',))
    if slots is None:
        return state
    state['slots_screen'] = True
    s_node, _ = slots
    s_obj = _safe_from_display(graph, s_node)
    try:
        if need_group_name:
            state['group_name'] = _read_ref_or_child_text(graph, s_obj, s_node, 'groupName', cache, max_depth=3)
        if known_normal_mode:
            return state

        equip_cat = None
        equip_grp = None
        if s_obj is not None:
            s_flds = _read_fields_fast(
                graph, s_obj, (('_equipCategoryID', 'int32'), ('_equipGroupID', 'int32')), cache,
            )
            equip_cat = s_flds.get('_equipCategoryID')
            equip_grp = s_flds.get('_equipGroupID')

        if need_item_title:
            det_nodes = _read_refs_or_child_nodes_batch(
                graph, s_obj, s_node, ('itemDetails', 'equipItemDetails'), cache, max_depth=4,
            )
            cur_obj, cur_node = det_nodes['itemDetails']
            eq_obj, eq_node = det_nodes['equipItemDetails']
        else:
            cur_obj, cur_node = None, None
            eq_obj, eq_node = _read_ref_or_child_node(graph, s_obj, s_node, 'equipItemDetails', cache, max_depth=4)

        if cur_obj is not None or cur_node is not None:
            cur_vis = (cur_obj.get('own_visible') if cur_obj is not None else None)
            if cur_vis is None and cur_node is not None:
                cur_vis = cur_node.get('own_visible')
            if cur_vis is not False:
                state['current_item_title'] = _read_ref_or_child_text(
                    graph, cur_obj, cur_node, 'itemTitle', cache, max_depth=3,
                )

        eq_visible = False
        if eq_obj is not None or eq_node is not None:
            eq_vis = (eq_obj.get('own_visible') if eq_obj is not None else None)
            if eq_vis is None and eq_node is not None:
                eq_vis = eq_node.get('own_visible')
            if eq_vis is not False:
                eq_visible = True
                if need_equip_actions:
                    eq_txts = _read_refs_or_child_texts_batch(
                        graph, eq_obj, eq_node, ('itemTitle', 'actionLabel', 'actionDisabledLabel'),
                        cache, max_depth=3,
                    )
                    state['equip_item_title'] = eq_txts['itemTitle']
                    state['equip_action_text'] = eq_txts['actionLabel']
                    state['equip_disabled_text'] = eq_txts['actionDisabledLabel']
                else:
                    state['equip_item_title'] = _read_ref_or_child_text(
                        graph, eq_obj, eq_node, 'itemTitle', cache, max_depth=3,
                    )

        # Avoid walking titleLabel in normal mode when SlotsScreen already proved _equipCategoryID < 0
        # and equipItemDetails is hidden.
        if equip_cat is None and not eq_visible:
            state['title'] = _read_ref_or_child_text(graph, s_obj, s_node, 'titleLabel', cache, max_depth=3)

        title_low = (state['title'] or '').lower()
        state['equip_mode'] = bool(
            (type(equip_cat) is int and equip_cat >= 0)
            or (type(equip_grp) is int and equip_grp >= 0 and eq_visible)
            or eq_visible
            or ('select slot' in title_low)
        )
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        pass
    return state


def _resolve_outfitting_section_context(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    short_cls: str,
    node_name: str | None,
    cache: UISessionCache | None,
    *,
    slots_state: dict[str, Any] | None = None,
    force_equip_mode: bool = False,
    known_normal_mode: bool = False,
) -> tuple[str | None, str | None]:
    """Derive concise subscreen/pane context for Outfitting3App SlotsScreen and ShopBrowserScreen."""
    _SLOT_ACTION_BUTTONS = ('storedModulesButton', 'buyAndStoreModulesButton', 'storeMultipleButton', 'backButton')
    is_slot_section_ctrl = (
        short_cls in ('ItemSlotGroupButton', 'ItemSlot')
        or node_name in _SLOT_ACTION_BUTTONS
    )
    if slots_state is None and is_slot_section_ctrl:
        if _find_ancestor(ancestors, classes=('SlotsScreen',), names=('slotsScreen',)) is not None:
            slots_state = _peek_slots_screen_state(
                graph,
                ancestors,
                cache,
                need_item_title=False,
                need_group_name=(short_cls == 'ItemSlot'),
                need_equip_actions=False,
                known_normal_mode=(known_normal_mode and short_cls == 'ItemSlot'),
            )
    if slots_state is not None and slots_state.get('slots_screen'):
        equip_mode = bool(force_equip_mode or slots_state.get('equip_mode'))
        grp = slots_state.get('group_name')
        eq_mod = slots_state.get('equip_item_title')
        if short_cls == 'ItemSlotGroupButton':
            if equip_mode:
                lbl = (
                    _t('슬롯 선택, 장착 대상 {}, 슬롯 그룹', 'Select slot for {}, slot groups', eq_mod)
                    if eq_mod
                    else _pick('슬롯 선택, 슬롯 그룹', 'Select slot, slot groups')
                )
                return f'outfitting_equip_groups:{eq_mod or ""}', lbl
            return 'outfitting_slot_groups', _pick('슬롯 그룹', 'Slot groups')
        if short_cls == 'ItemSlot':
            if equip_mode:
                if grp and eq_mod:
                    lbl = _t('슬롯 선택, {}, 장착 대상 {}', 'Select slot for {1}, {0}', grp, eq_mod)
                elif eq_mod:
                    lbl = _t('슬롯 선택, 장착 대상 {}', 'Select slot for {}', eq_mod)
                elif grp:
                    lbl = _t('슬롯 선택, {}', 'Select slot, {}', grp)
                else:
                    lbl = _pick('슬롯 선택', 'Select slot')
                return f'outfitting_equip_slots:{grp or ""}:{eq_mod or ""}', lbl
            if grp:
                return f'outfitting_slots:{grp}', _t('{} 슬롯', '{} slots', grp)
            return 'outfitting_slots', _pick('슬롯 목록', 'Module slots')
        if node_name in _SLOT_ACTION_BUTTONS:
            if equip_mode:
                return f'outfitting_equip_actions:{eq_mod or ""}', _pick('슬롯 선택 모드', 'Select slot mode')
            return 'outfitting_actions', _pick('보관 및 구매', 'Storage and shop')
        return None, None

    if short_cls not in ('ShopGroupButton', 'ShopCategoryItem', 'ShopItem'):
        return None, None
    sbs = _find_ancestor(ancestors, classes=('ShopBrowserScreen',), names=('shopBrowserScreen',))
    if sbs is not None:
        sbs_node, _ = sbs
        sbs_obj = _safe_from_display(graph, sbs_node)
        sbs_title: str | None = None
        try:
            sbs_title = (_read_ref_or_child_text(graph, sbs_obj, sbs_node, 'titleLabel', cache, max_depth=3)
                         or _read_ref_or_child_text(graph, sbs_obj, None, 'categoryName', cache))
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            sbs_title = None
        prefix_ko = f'{sbs_title}, ' if sbs_title else ''
        prefix_en = f'{sbs_title}, ' if sbs_title else ''
        if short_cls == 'ShopGroupButton':
            return f'outfitting_shop_groups:{sbs_title or ""}', _pick(f'{prefix_ko}모듈 분류', f'{prefix_en}Module groups')
        if short_cls == 'ShopCategoryItem':
            return f'outfitting_shop_categories:{sbs_title or ""}', _pick(f'{prefix_ko}모듈 카테고리', f'{prefix_en}Module categories')
        if short_cls == 'ShopItem':
            return f'outfitting_shop_items:{sbs_title or ""}', _pick(f'{prefix_ko}모듈 목록', f'{prefix_en}Modules')
    return None, None


def _peek_shop_item_details(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    cache: UISessionCache | None = None,
    *,
    include_slot_info: bool = True,
    expected_item_name: str | None = None,
    only_panel: str | None = None,
    panel: bool = True,
    with_stats: bool = True,
) -> dict[str, Any]:
    """Read price, slot compatibility, warnings, and module specs from Outfitting3App sibling panels."""
    result: dict[str, Any] = {
        'cost': None,
        'cost_desc': None,
        'extra': None,
        'item_desc': None,
        'slot_size': None,
        'credits': None,
        'slot_unavailable': None,
        'slot_availability': None,
        'storage_system': None,
        'transfer_time': None,
        'stats': (),
    }
    anchor = None
    anchor_is_screen = False
    anchor_is_slots_screen = False
    main_area_anchor = None
    for anc_node, anc_cls in reversed(ancestors):
        anc_name = anc_node.get('name') or ''
        anc_short = _short_class_name(anc_cls)
        if anc_name == 'mainArea' and main_area_anchor is None:
            main_area_anchor = anc_node
            continue
        if anc_short == 'ShopBrowserScreen' or anc_name == 'shopBrowserScreen':
            anchor = anc_node
            anchor_is_screen = True
            break
        if anc_short == 'SlotsScreen' or anc_name == 'slotsScreen':
            anchor = anc_node
            anchor_is_screen = True
            anchor_is_slots_screen = True
            break
    if anchor is None:
        anchor = main_area_anchor
    if anchor is None:
        return result
    try:
        ib_obj = None
        ib_node: dict | None = None
        slot_obj = None
        slot_node: dict | None = None
        slot_ref_hidden = False
        sbs_obj = None
        if anchor_is_screen:
            try:
                sbs_obj = graph.from_display(anchor['address'], anchor['owner_slot'])
                if only_panel:
                    detail_fields: tuple[str, ...] = (only_panel,)
                else:
                    detail_fields = ('itemDetails', 'equipItemDetails', 'infoBox') if anchor_is_slots_screen else ('infoBox', 'itemDetails')
                want_slot_ref = include_slot_info and not anchor_is_slots_screen
                batch_fields = detail_fields + (('selectedSlotInfo',) if want_slot_ref else ())
                sbs_refs = _read_references_fast(graph, sbs_obj, batch_fields, cache)
                for dfld in detail_fields:
                    ref_ib = sbs_refs.get(dfld)
                    if ref_ib and ref_ib.get('own_visible') is not False:
                        ib_obj = ref_ib
                        if ref_ib.get('display') in graph.nodes:
                            ib_node = _display_node_with_name(graph, ref_ib['display'], path=[])
                        break
                if want_slot_ref:
                    ref_slot = sbs_refs.get('selectedSlotInfo')
                    if ref_slot is not None and ref_slot.get('own_visible') is False:
                        slot_ref_hidden = True
                    elif ref_slot:
                        slot_obj = ref_slot
                        if ref_slot.get('display') in graph.nodes:
                            slot_node = _display_node_with_name(graph, ref_slot['display'], path=[])
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                ib_obj = None

        need_slot_bfs = include_slot_info and not anchor_is_slots_screen and slot_obj is None and not slot_ref_hidden
        if ib_obj is None or need_slot_bfs:
            info_box = None
            if only_panel:
                target_detail_names: tuple[str, ...] = (only_panel,)
            else:
                target_detail_names = ('itemDetails', 'equipItemDetails', 'infoBox') if anchor_is_slots_screen else ('infoBox', 'itemDetails')
            max_bfs_depth = 8 if anchor_is_screen else 5
            queue = [(anchor, 0)]
            seen_bfs: set[int] = set()
            while queue and len(seen_bfs) < 96 and (info_box is None or (include_slot_info and not anchor_is_slots_screen and slot_node is None)):
                cur, cur_d = queue.pop(0)
                caddr = cur['address']
                if caddr in seen_bfs or cur.get('own_visible') is False:
                    continue
                seen_bfs.add(caddr)
                cname = cur.get('name') or ''
                if cname in target_detail_names and info_box is None:
                    info_box = cur
                    continue
                if include_slot_info and not anchor_is_slots_screen and cname == 'selectedSlotInfo' and slot_node is None:
                    slot_node = cur
                    continue
                if cur_d >= max_bfs_depth or cur.get('kind') != 'container' or cname in ('itemMenu', 'itemStatsScrollPane', 'loadoutStats', 'itemSlotMenu'):
                    continue
                chs = graph.menu.children(cur)[:8]
                # Visit trailing children first so right-hand VBox / infoBox / itemDetails / selectedSlotInfo come first.
                for ch in reversed(chs):
                    if ch['address'] not in seen_bfs and ch.get('own_visible') is not False:
                        queue.append((ch, cur_d + 1))
            if ib_obj is None and info_box is not None:
                ib_node = info_box
                ib_obj = graph.from_display(info_box['address'], info_box['owner_slot'])
            if include_slot_info and not anchor_is_slots_screen and slot_obj is None and slot_node is not None:
                try:
                    slot_obj = graph.from_display(slot_node['address'], slot_node['owner_slot'])
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    slot_obj = None

        if include_slot_info and (slot_obj is not None or (not anchor_is_slots_screen and slot_node is not None)):
            raw_slot = None
            raw_credits = None
            if slot_obj is not None:
                try:
                    slot_txts = _read_refs_or_child_texts_batch(
                        graph, slot_obj, None, ('slotSizeLabel', 'creditsValue'), cache,
                    )
                    raw_slot = slot_txts['slotSizeLabel']
                    raw_credits = slot_txts['creditsValue']
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    raw_slot = raw_credits = None
            if (raw_slot is None or raw_credits is None) and slot_node is not None:
                try:
                    q_sl = [(slot_node, '', 0)]
                    seen_sl: set[int] = set()
                    while q_sl and len(seen_sl) < 64 and (raw_slot is None or raw_credits is None):
                        scur, sowner, sd = q_sl.pop(0)
                        saddr = scur['address']
                        if saddr in seen_sl or scur.get('own_visible') is False:
                            continue
                        seen_sl.add(saddr)
                        sname = scur.get('name') or ''
                        cur_owner = sname if sname in ('slotSizeLabel', 'creditsValue') else sowner
                        if scur.get('kind') == 'text' and cur_owner:
                            tval = _clean_text_token(graph.menu.text(scur))
                            if tval:
                                if cur_owner == 'slotSizeLabel' and raw_slot is None:
                                    raw_slot = tval
                                elif cur_owner == 'creditsValue' and raw_credits is None:
                                    raw_credits = tval
                        elif scur.get('kind') == 'container' and sd < 8:
                            for sch in graph.menu.children(scur)[:12]:
                                if sch['address'] not in seen_sl:
                                    q_sl.append((sch, cur_owner, sd + 1))
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    pass
            if raw_slot:
                m_slot = _SLOT_SIZE_RE.search(raw_slot)
                if m_slot:
                    result['slot_size'] = int(m_slot.group(1))
            if raw_credits:
                result['credits'] = raw_credits

        if ib_obj is None or not panel:
            return result

        # Verify that the sibling details panel matches the currently focused module
        # so rapid scrolling never attaches the previous item's specs/price/warnings.
        if expected_item_name:
            try:
                title_fld = 'itemTitle' if anchor_is_slots_screen else 'itemName'
                panel_title = _read_ref_or_child_text(
                    graph, ib_obj, ib_node, title_fld, cache, max_depth=3,
                )
                if panel_title and not _outfitting_panel_matches_focus(panel_title, expected_item_name):
                    return result
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass

        # Batch top-level sibling panel refs on ib_obj (itemCost, itemStatsScrollPane/itemStats,
        # and when not SlotsScreen: slotAvailability, storageStatus).
        ib_ref_fields: list[str] = ['itemCost', 'itemStatsScrollPane', 'itemStats']
        if not anchor_is_slots_screen:
            ib_ref_fields.extend(('slotAvailability', 'storageStatus'))
        ib_refs = _read_references_fast(graph, ib_obj, ib_ref_fields, cache)

        try:
            item_cost = ib_refs.get('itemCost')
            if item_cost is not None and item_cost.get('own_visible') is not False:
                cost_txts = _read_refs_or_child_texts_batch(
                    graph, item_cost, None, ('costLabel', 'descriptionLabel'), cache,
                )
                result['cost'] = cost_txts['costLabel']
                result['cost_desc'] = cost_txts['descriptionLabel']
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass

        if not anchor_is_slots_screen:
            try:
                sa_obj = ib_refs.get('slotAvailability')
                sa_node: dict | None = None
                if sa_obj is not None:
                    if sa_obj.get('own_visible') is False:
                        sa_obj = None
                    elif sa_obj.get('display') in graph.nodes:
                        sa_node = _display_node_with_name(graph, sa_obj['display'], path=[])
                        if sa_node.get('own_visible') is False:
                            sa_obj, sa_node = None, None
                elif ib_node is not None:
                    sa_obj, sa_node = _read_ref_or_child_node(
                        graph, None, ib_node, 'slotAvailability', cache, max_depth=3,
                    )
                if sa_obj is not None or sa_node is not None:
                    sa_txts = _read_refs_or_child_texts_batch(
                        graph, sa_obj, sa_node,
                        ('unavailableLabel', 'availableSlotCountLabel', 'emptySlotCountLabel'),
                        cache, max_depth=2,
                    )
                    unavail = sa_txts['unavailableLabel']
                    if unavail:
                        result['slot_unavailable'] = unavail
                    else:
                        avail_parts: list[str] = []
                        for sfld in ('availableSlotCountLabel', 'emptySlotCountLabel'):
                            sv = sa_txts[sfld]
                            if sv and sv not in avail_parts:
                                avail_parts.append(sv)
                        if avail_parts:
                            result['slot_availability'] = ', '.join(avail_parts)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass

            try:
                ss_obj = ib_refs.get('storageStatus')
                ss_node: dict | None = None
                if ss_obj is not None:
                    if ss_obj.get('own_visible') is False:
                        ss_obj = None
                    elif ss_obj.get('display') in graph.nodes:
                        ss_node = _display_node_with_name(graph, ss_obj['display'], path=[])
                        if ss_node.get('own_visible') is False:
                            ss_obj, ss_node = None, None
                elif ib_node is not None:
                    ss_obj, ss_node = _read_ref_or_child_node(
                        graph, None, ib_node, 'storageStatus', cache, max_depth=3,
                    )
                if ss_obj is not None or ss_node is not None:
                    if ss_obj is not None:
                        ss_strs = _read_string_fields_fast(
                            graph, ss_obj, ('_storageSystem', '_transferTime'), cache,
                        )
                        st_sys = _clean_text_token(ss_strs['_storageSystem'])
                        tr_time = _clean_outfitting_transfer_time(
                            _clean_text_token(ss_strs['_transferTime']),
                        )
                        if st_sys:
                            result['storage_system'] = st_sys
                        if tr_time:
                            result['transfer_time'] = tr_time
                    if (not result['storage_system'] or not result['transfer_time']) and ss_node is not None:
                        ss_rows, _ = _collect_structured_texts(graph, ss_node, max_nodes=48)
                        for srow in ss_rows:
                            sl = srow.lower()
                            if sl.startswith('location:') and not result['storage_system']:
                                loc_val = srow.split(':', 1)[1].strip()
                                if loc_val:
                                    result['storage_system'] = loc_val
                            elif sl.startswith('transfer time:') and not result['transfer_time']:
                                tt_val = _clean_outfitting_transfer_time(srow.split(':', 1)[1].strip())
                                if tt_val:
                                    result['transfer_time'] = tt_val
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass

        try:
            fallback_node = ib_node if anchor_is_slots_screen else None
            detail_txts = _read_refs_or_child_texts_batch(
                graph, ib_obj, fallback_node,
                ('additionalInfo', 'effectName', 'effectDescription', 'actionDisabledLabel', 'itemDescription'),
                cache, max_depth=2,
            )
            # The box for an experimental effect is hidden as a whole on a module without one, and still
            # holds the text of an example inside.
            effect_box = _read_references_fast(graph, ib_obj, ('effectDetails',), cache).get('effectDetails')
            if effect_box is not None and effect_box.get('own_visible') is False:
                detail_txts['effectName'] = detail_txts['effectDescription'] = None
            extra_parts: list[str] = []
            for efld in ('additionalInfo', 'effectName', 'effectDescription', 'actionDisabledLabel'):
                val = detail_txts[efld]
                if val and val not in extra_parts:
                    extra_parts.append(val)
            if extra_parts:
                result['extra'] = ', '.join(extra_parts)
            result['item_desc'] = detail_txts['itemDescription']
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass

        if not with_stats:
            return result

        # Read module specs from itemStatsScrollPane (ShopBrowserScreen) or itemStats (SlotsScreen).
        stats_node: dict | None = None
        for st_fld in ('itemStatsScrollPane', 'itemStats'):
            stats_ref = ib_refs.get(st_fld)
            if stats_ref is not None and stats_ref.get('own_visible') is not False and stats_ref.get('display') in graph.nodes:
                stats_node = _display_node_with_name(graph, stats_ref['display'], path=[])
                if stats_node.get('own_visible') is False:
                    stats_node = None
                else:
                    break

        if stats_node is None and ib_node is not None:
            try:
                q_st = [(ib_node, 0)]
                seen_st: set[int] = set()
                while q_st and len(seen_st) < 48 and stats_node is None:
                    scur, sd = q_st.pop(0)
                    saddr = scur['address']
                    if saddr in seen_st or scur.get('own_visible') is False:
                        continue
                    seen_st.add(saddr)
                    if scur.get('name') in ('itemStatsScrollPane', 'itemStats'):
                        stats_node = scur
                        break
                    if sd >= 6 or scur.get('kind') != 'container':
                        continue
                    for sch in graph.menu.children(scur)[:12]:
                        if sch['address'] not in seen_st and sch.get('own_visible') is not False:
                            q_st.append((sch, sd + 1))
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                stats_node = None

        if stats_node is not None:
            try:
                stat_rows = page_lines(graph, stats_node, cache, strict=False)
                clean_stats = tuple(
                    s for s in stat_rows
                    if s and s.lower() not in ('statistics', 'stats', 'module stats', 'no stats', '-')
                )
                result['stats'] = clean_stats
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass

        return result
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return result
