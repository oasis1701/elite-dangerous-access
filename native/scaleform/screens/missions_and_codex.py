"""MissionBoardApp, LiveryApp, and CodexApp context readers."""
from __future__ import annotations

from typing import Any

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform.cuts import note_limit, spoken_desc, spoken_part
from native.scaleform.dom import (
    _collect_named_texts,
    _collect_structured_texts,
    _find_ancestor,
    _merge_desc,
    _read_ref_or_child_all_texts,
    _read_ref_or_child_node,
    _read_ref_or_child_text,
    _read_tooltip_item_texts,
    _safe_from_display,
)
from native.scaleform.focus_format import (
    _clean_text_token,
    _looks_like_description_sentence,
    _order_and_clean_texts,
    _sanitize_scaleform_text,
)
from native.scaleform._i18n import _pick
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens.livery import livery_item, livery_slot
from native.scaleform.screens._batch import _children, _read_refs_or_child_texts_batch
from native.scaleform.screens.mission_depot import _peek_mission_depot_context


_MISSION_DETAILS_CLASSES = frozenset({'MissionDetailsPanel', 'PassengerMissionDetailsPanel'})
_MISSION_BOARD_WAIT_SKIP_NAMES = frozenset({'newMissionsPanel', 'boardSelection', 'mainPage'})
_MISSION_BOARD_WAIT_NAME_HINTS = ('wait', 'load', 'spinner', 'busy')


def _peek_mission_board_wait_state(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    cache: UISessionCache | None,
) -> str | None:
    """Return the native wait-state text (e.g. 'Stand by') when MissionBoardApp Content._inWaitState is True."""
    content_anc = _find_ancestor(ancestors, classes=('Content',))
    if content_anc is None:
        return None
    content_node, _ = content_anc
    content_obj = _safe_from_display(graph, content_node)
    if content_obj is None:
        return None
    in_wait = _read_field_fast(graph, content_obj, '_inWaitState', 'boolean', cache)
    if in_wait is not True:
        return None

    priority: list[dict] = []
    others: list[dict] = []
    visited: set[int] = set()
    try:
        for ch in reversed(graph.menu.children(content_node)[:16]):
            if ch.get('own_visible') is False:
                continue
            cname = ch.get('name') or ''
            if cname in _MISSION_BOARD_WAIT_SKIP_NAMES:
                continue
            cname_low = cname.lower()
            if any(hint in cname_low for hint in _MISSION_BOARD_WAIT_NAME_HINTS):
                priority.append(ch)
            else:
                others.append(ch)
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        priority = []
        others = []
    queue = priority + others

    while queue and len(visited) < 16:
        cur = queue.pop(0)
        addr = cur['address']
        if addr in visited or cur.get('own_visible') is False:
            continue
        visited.add(addr)
        if cur.get('kind') == 'text':
            try:
                raw_txt = graph.menu.text(cur)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                raw_txt = None
            cleaned = _clean_text_token(raw_txt)
            if cleaned:
                return cleaned
            continue
        if cur.get('kind') != 'container':
            continue
        try:
            for ch in reversed(graph.menu.children(cur)[:8]):
                if ch.get('own_visible') is not False and ch['address'] not in visited:
                    queue.append(ch)
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass
    return _pick('임무 게시판 불러오는 중', 'Mission board loading')


def _collect_mission_details_texts(
    graph: DiscoveryPacket,
    details_node: dict,
    cache: UISessionCache | None,
) -> tuple[tuple[str, ...], str | None]:
    """Collect structured mission briefing texts (objective, location, time, reward) from MissionDetailsPanel."""
    raw_texts: list[str] = []
    seen_texts: set[str] = set()
    stack = [details_node]
    visited: set[int] = set()
    skip_exact = {'+', 'OBJECTIVE', 'LOCATION', 'Details', 'Mission', 'Reward Options', '(Choose one upon mission completion)'}
    while stack and len(visited) < 260:
        cur = stack.pop()
        addr = cur['address']
        if addr in visited or cur.get('own_visible') is False:
            continue
        visited.add(addr)
        if cur.get('name') in ('backgroundIconAsset', 'threatBackground', 'infoIcon', 'image', 'rewardIcon'):
            continue
        if cur.get('kind') == 'text':
            try:
                val = graph.menu.text(cur)
                norm = _sanitize_scaleform_text(val, drop_symbols=True)
                if norm and norm not in skip_exact and norm not in seen_texts:
                    seen_texts.add(norm)
                    raw_texts.append(norm)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass
            continue
        if cur.get('kind') == 'container':
            try:
                for ch in reversed(graph.menu.children(cur)):
                    if ch['address'] not in visited:
                        stack.append(ch)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass
    if stack:
        note_limit('mission_details', details_node, 260)
    if not raw_texts:
        return (), None
    # Keep concise key facts in primary tuple and put long sentences in description if any.
    primary: list[str] = []
    desc_parts: list[str] = []
    for t in raw_texts:
        if _looks_like_description_sentence(t):
            desc_parts.append(t)
        else:
            primary.append(t)
    if not primary and desc_parts:
        return tuple(desc_parts[:4]), ' '.join(desc_parts[4:]) or None
    return tuple(primary), ' '.join(desc_parts) or None


def mission_category(focus: Focus, reading: Reading) -> None:
    """A category of the Mission Board, with the heading and the notice of an empty list above it. Its pictures are left out."""
    def drawn(part: dict, names: tuple[str, ...] | None, limit: int) -> list[tuple[str, str]]:
        found = []
        for kid in _children(focus.graph, part)[:limit]:
            if kid.get('kind') == 'text' and kid.get('own_visible') is not False and (names is None or kid.get('name') in names):
                text = _text_of(focus.graph, kid)
                if text.strip():
                    found.append((kid.get('name') or '', text))
        return found

    board = _find_ancestor(focus.ancestors, classes=('MissionManagementNew', 'MissionPanel'))
    above = drawn(board[0], ('header', 'noMissions'), 24) if board is not None else []
    reading.texts, reading.description = _order_and_clean_texts(drawn(focus.node, None, 8) + above)


def _text_of(graph: Any, node: dict) -> str:
    try:
        text = graph.menu.text(node)
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return ''
    return text if isinstance(text, str) else ''


def livery(focus: Focus, reading: Reading) -> None:
    """Extract LiveryApp BrowseItemsScreen itemInfoPanel, ConfirmPurchasePopup, ChangeNamePopup, FiltersPopup, and the items and slots."""
    graph, node, short_cls, ancestors, cache = focus.graph, focus.node, focus.short_cls, focus.ancestors, focus.cache
    # 1. ConfirmPurchasePopup (ARX purchase safety: item, cost, wallet, warnings)
    cp = _find_ancestor(ancestors, classes=('ConfirmPurchasePopup',), names=('confirmPurchasePopup',))
    if cp is not None:
        cp_node, _ = cp
        cp_obj = _safe_from_display(graph, cp_node)
        cp_warn_flds = (
            'errorDisplay', 'noCompatibleItemLabel', 'noShipNotificationContainer',
            'odysseyLabel', 'odysseyContentContainer', 'notifyLabel', 'itemDesc',
        )
        cp_txts = _read_refs_or_child_texts_batch(
            graph, cp_obj, cp_node,
            ('categoryLbl', 'itemNameLbl', 'itemCostTitle', 'itemCost', 'walletTitle', 'wallet', *cp_warn_flds),
            cache,
        )
        parts: list[str] = []
        cat = cp_txts['categoryLbl']
        item_nm = cp_txts['itemNameLbl']
        if item_nm:
            parts.append(f'{cat}: {item_nm}' if cat and cat != item_nm else item_nm)
        elif cat:
            parts.append(cat)
        cost_t = cp_txts['itemCostTitle']
        cost_v = cp_txts['itemCost']
        if cost_v:
            parts.append(f'{cost_t}: {cost_v}' if cost_t else cost_v)
        wal_t = cp_txts['walletTitle']
        wal_v = cp_txts['wallet']
        if wal_v:
            parts.append(f'{wal_t}: {wal_v}' if wal_t else wal_v)
        for wfld in cp_warn_flds:
            wtxt = cp_txts[wfld]
            if wtxt and wtxt not in parts:
                parts.append(wtxt)
        reading.description = _merge_desc(reading.description, parts)
        return

    # 2. ChangeNamePopup
    cn = _find_ancestor(ancestors, classes=('ChangeNamePopup',), names=('changeNamePopup',))
    if cn is not None:
        cn_node, _ = cn
        cn_obj = _safe_from_display(graph, cn_node)
        cname = node.get('name') or ''
        cn_flds: list[str] = ['header', 'description']
        if cname == 'shipNameInput':
            cn_flds.append('nameLabel')
        elif cname == 'shipIDInput':
            cn_flds.extend(('idLabel', 'carrierIDLabel'))
        cn_txts = _read_refs_or_child_texts_batch(graph, cn_obj, cn_node, cn_flds, cache)
        field_hint: str | None = None
        if cname == 'shipNameInput':
            field_hint = cn_txts['nameLabel']
        elif cname == 'shipIDInput':
            field_hint = cn_txts['idLabel'] or cn_txts['carrierIDLabel']
        if field_hint and field_hint not in reading.texts:
            reading.texts = (field_hint,) + reading.texts
        cparts: list[str] = []
        for cfld in ('header', 'description'):
            ct = cn_txts[cfld]
            if ct and ct not in reading.texts and ct not in cparts:
                cparts.append(ct)
        reading.description = _merge_desc(reading.description, cparts)
        return

    # 3. FiltersPopup
    fp = _find_ancestor(ancestors, classes=('FiltersPopup',), names=('filtersPopup',))
    if fp is not None:
        if not reading.texts:
            fp_node, _ = fp
            fp_obj = _safe_from_display(graph, fp_node)
            nf = _read_ref_or_child_text(graph, fp_obj, fp_node, 'noFiltersLbl', cache)
            if nf:
                reading.texts = (nf,)
        return

    # 4. The items and slots
    if short_cls in ('ItemButton', 'PackItemButton'):
        livery_item(focus, reading)
    elif short_cls == 'SlotButton':
        livery_slot(focus, reading)


def codex_sections(focus: Focus, reading: Reading) -> None:
    """Extract CodexApp breadCrumbs, StatisticsGrid and SectionedScreen."""
    graph, node, short_cls, ancestors, cache = focus.graph, focus.node, focus.short_cls, focus.ancestors, focus.cache
    # 1. Live breadCrumbs trail from Content
    content = _find_ancestor(ancestors, classes=('Content',))
    if content is None and ancestors:
        content = ancestors[0]
    if content is not None:
        c_node, _ = content
        c_obj = _safe_from_display(graph, c_node)
        bc_texts, _ = _read_ref_or_child_all_texts(graph, c_obj, c_node, 'breadCrumbs', cache, max_depth=3, max_nodes=96)
        if bc_texts:
            reading.section_label = ' > '.join(bc_texts)

    # 2. The Discoveries pages and their window are read in screens/codex_discoveries.py.

    # 3. StatisticsGrid fallback when focusing an inner container with empty texts
    sg = _find_ancestor(ancestors, classes=('StatisticsGrid',))
    if sg is not None and not reading.texts:
        sg_texts, sg_desc = _collect_structured_texts(graph, sg[0], max_nodes=480)
        if sg_texts:
            reading.texts = spoken_part(graph, sg_texts, 16)
            if not reading.description and sg_desc:
                reading.description = sg_desc
            return

    # 4. DiscoveryArticleScreen (SectionedScreen) mainContent paragraphs
    sec = _find_ancestor(ancestors, classes=('DiscoveryArticleScreen', 'SectionedScreen'))
    if sec is not None:
        sec_node, _ = sec
        sec_obj = _safe_from_display(graph, sec_node)
        in_main = _find_ancestor(ancestors, names=('mainContent',)) is not None or (node.get('name') or '') == 'mainContent'
        if (in_main and not reading.texts) or (not reading.description and (in_main or short_cls in ('ArticleToggleButton', 'SubCategoryButton'))):
            mc_texts, mc_desc = _read_ref_or_child_all_texts(
                graph, sec_obj, sec_node, 'mainContent', cache, max_depth=3, max_nodes=480, structured=True,
            )
            para_parts = [p for p in mc_texts if p not in reading.texts]
            if mc_desc and mc_desc not in para_parts:
                para_parts.append(mc_desc)
            if in_main and not reading.texts and para_parts:
                reading.texts = tuple(para_parts[:4])
                if len(para_parts) > 4:
                    reading.description = _merge_desc(reading.description, spoken_desc(graph, para_parts[4:], 5), sep=' ')
            elif para_parts:
                reading.description = _merge_desc(reading.description, spoken_desc(graph, para_parts, 4), sep=' ')


def mission_context(focus: Focus, reading: Reading) -> None:
    """Extract MissionBoardApp filterTooltip, side-panel buttonToolTip, Passenger Lounge, Depot, Popups."""
    graph, node, short_cls, ancestors, cache = focus.graph, focus.node, focus.short_cls, focus.ancestors, focus.cache
    wait_text = _peek_mission_board_wait_state(graph, ancestors, cache)
    if wait_text is not None:
        reading.texts, reading.description, reading.is_wait_state = (wait_text,), None, True
        return

    # 1. MissionContactFilter -> sibling MissionBoardSelection.filterTooltip
    if short_cls == 'MissionContactFilter':
        mbs = _find_ancestor(ancestors, classes=('MissionBoardSelection',), names=('boardSelection', 'newMissionsPanel'))
        if mbs is None and ancestors:
            mbs = ancestors[0]
        if mbs is not None:
            m_node, _ = mbs
            m_obj = _safe_from_display(graph, m_node)
            ft_obj, ft_node = _read_ref_or_child_node(graph, m_obj, m_node, 'filterTooltip', cache, max_depth=3)
            if ft_obj is not None or ft_node is not None:
                ft_flds = (
                    'factionContainer', 'nameContainer', 'contactNameContainer',
                    'missionsContainer', 'missionsNumberContainer', 'policyContainer',
                )
                ft_vals = _read_refs_or_child_texts_batch(
                    graph, ft_obj, ft_node, (*ft_flds, 'quoteContainer'), cache, max_depth=2,
                )
                fparts: list[str] = []
                for fld in ft_flds:
                    val = ft_vals[fld]
                    if val and val not in fparts:
                        fparts.append(val)
                if not fparts and ft_node is not None:
                    ft_txts, ft_desc = _order_and_clean_texts(_collect_named_texts(graph, ft_node, max_nodes=32))
                    fparts.extend(ft_txts)
                    if ft_desc:
                        reading.description = _merge_desc(reading.description, [ft_desc])
                qtxt = ft_vals['quoteContainer']
                if qtxt:
                    reading.description = _merge_desc(reading.description, [qtxt])
                if fparts:
                    merged = list(fparts)
                    for t0 in reading.texts:
                        if t0 not in merged:
                            merged.append(t0)
                    reading.texts = tuple(merged)
        return

    # 2. Side panels with icon-only buttonBox + buttonToolTip
    side = _find_ancestor(
        ancestors,
        classes=('FactionInformationPanel', 'CommunityGoalDetailsSidePanel', 'PassengerCabinSelectionSidePanel'),
    )
    if side is not None:
        s_node, _ = side
        s_obj = _safe_from_display(graph, s_node)
        if not reading.texts:
            tip_obj, tip_node = _read_ref_or_child_node(graph, s_obj, s_node, 'buttonToolTip', cache, max_depth=2)
            tip_texts = _read_tooltip_item_texts(graph, tip_obj, tip_node, cache)
            if tip_texts:
                reading.texts = tip_texts
        side_flds = ('errorTitle', 'errorDescription', 'allocationLabel', 'VIPNotification', 'autoFillNotification')
        side_txts = _read_refs_or_child_texts_batch(graph, s_obj, s_node, side_flds, cache, max_depth=2)
        sparts: list[str] = []
        for sfld in side_flds:
            st = side_txts[sfld]
            if st and st not in reading.texts and st not in sparts:
                sparts.append(st)
        reading.description = _merge_desc(reading.description, sparts)
        return

    # 3. CabinItem confirmBtn / cancelBtn inside PassengerCabinSelectPanel
    ci = _find_ancestor(ancestors, classes=('CabinItem',))
    if ci is not None:
        cname = node.get('name') or ''
        merged = list(reading.texts)
        if cname in ('confirmBtn', 'cancelBtn') or not merged:
            ci_node, _ = ci
            ci_obj = _safe_from_display(graph, ci_node)
            ci_txts = _read_refs_or_child_texts_batch(
                graph, ci_obj, ci_node, ('labelField', 'currValue', 'maxValue', 'confirmField'), cache, max_depth=2,
            )
            clbl = ci_txts['labelField']
            cval = ci_txts['currValue']
            mval = ci_txts['maxValue']
            cfield = ci_txts['confirmField']
            if clbl and clbl not in merged:
                merged.append(clbl)
            if cval and mval:
                cap = f'{cval} / {mval.lstrip("/ ").strip()}'
                if cap not in merged:
                    merged.append(cap)
            if cfield and cfield not in merged:
                reading.description = _merge_desc(reading.description, [cfield])
        reading.texts = tuple(merged)
        return

    # 4. PassengerHubPanel / PassengerCabinSelectPanel -> sibling PassengerShipInfo seats
    ph = _find_ancestor(ancestors, classes=('PassengerHubPanel', 'PassengerCabinSelectPanel'))
    if ph is not None and not reading.description:
        mbs = _find_ancestor(ancestors, classes=('MissionBoardSelection',))
        if mbs is not None:
            m_node, _ = mbs
            m_obj = _safe_from_display(graph, m_node)
            psi_obj, psi_node = _read_ref_or_child_node(graph, m_obj, m_node, 'passengerShipInfo', cache, max_depth=3)
            if psi_obj is not None or psi_node is not None:
                psi_flds = ('shipName', 'seatsText', 'boardingText', 'economySeats', 'businessSeats', 'firstSeats', 'luxurySeats')
                psi_txts = _read_refs_or_child_texts_batch(graph, psi_obj, psi_node, psi_flds, cache, max_depth=2)
                seat_parts: list[str] = []
                for fld in psi_flds:
                    val = psi_txts[fld]
                    if val and val not in seat_parts:
                        seat_parts.append(val)
                if seat_parts:
                    reading.description = _merge_desc(reading.description, seat_parts)
        return

    # 5. PassengerProfilePopup
    pp = _find_ancestor(ancestors, classes=('PassengerProfilePopup',), names=('passengerProfilePopup',))
    if pp is not None:
        pp_node, _ = pp
        pp_obj = _safe_from_display(graph, pp_node)
        pp_txts = _read_refs_or_child_texts_batch(
            graph, pp_obj, pp_node, ('popupTitle', 'title', 'quote'), cache, max_depth=2,
        )
        pparts: list[str] = []
        for fld in ('popupTitle', 'title', 'quote'):
            val = pp_txts[fld]
            if val and val not in reading.texts and val not in pparts:
                pparts.append(val)
        traits_txts, _ = _read_ref_or_child_all_texts(graph, pp_obj, pp_node, 'traitsList', cache, max_depth=2, max_nodes=32)
        for tr in traits_txts:
            if tr not in pparts:
                pparts.append(tr)
        if not reading.texts and pparts:
            reading.texts, reading.description = tuple(pparts[:4]), _merge_desc(reading.description, pparts[4:])
            return
        reading.description = _merge_desc(reading.description, pparts)
        return

    # 6. AcceptMissionPopup
    amp = _find_ancestor(ancestors, classes=('AcceptMissionPopup',))
    if amp is not None:
        amp_node, _ = amp
        amp_obj = _safe_from_display(graph, amp_node)
        ctexts, cdesc = _read_ref_or_child_all_texts(graph, amp_obj, amp_node, 'content', cache, max_depth=2, max_nodes=48)
        cparts = [t0 for t0 in ctexts if t0 not in reading.texts]
        if cdesc:
            cparts.append(cdesc)
        reading.description = _merge_desc(reading.description, cparts)
        return

    # 7. MissionDepotButton / MissionDepotPanel
    depot_handled, depot_texts, depot_desc = _peek_mission_depot_context(
        graph, node, short_cls, ancestors, reading.texts, reading.description, cache,
    )
    if depot_handled:
        reading.texts, reading.description = depot_texts, depot_desc
        return

    # 8. MissionRewardPanel empty container fallback -> reportFolder
    mrp = _find_ancestor(ancestors, classes=('MissionRewardPanel',), names=('missionRewardPanel',))
    if mrp is not None and not reading.texts:
        mrp_node, _ = mrp
        mrp_obj = _safe_from_display(graph, mrp_node)
        rtexts, rdesc = _read_ref_or_child_all_texts(graph, mrp_obj, mrp_node, 'reportFolder', cache, max_depth=2, max_nodes=160, structured=True)
        if rtexts:
            reading.texts, reading.description = spoken_part(graph, rtexts, 8), _merge_desc(reading.description, [rdesc] if rdesc else [])
            return

