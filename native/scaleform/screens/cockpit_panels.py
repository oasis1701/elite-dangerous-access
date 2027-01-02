"""Cockpit internal/role panels, fire-group columns, dialog shim, and help/landing popups."""
from __future__ import annotations

import re

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform._i18n import _pick, _t
from native.scaleform.dom import (
    _collect_named_texts,
    _find_ancestor,
    _merge_desc,
    _read_node_first_text,
    _read_ref_or_child_all_texts,
    _read_ref_or_child_text,
    _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token, _order_and_clean_texts
from native.scaleform.labels import (
    POPUP_LABELS,
    _AUDIO_CONTROL_FALLBACK_LABELS,
    _short_class_name,
)
from native.scaleform.memory import _cached_class_name
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.reading import Focus, Reading


def _read_fire_group_column_labels(graph: DiscoveryPacket, ancestors: tuple[tuple[dict, str | None], ...],
                                   cache: UISessionCache | None) -> list[str]:
    for anc_node, anc_cls in reversed(ancestors):
        if _short_class_name(anc_cls) == 'FireGroupManagementPanel':
            labels: list[str] = []
            try:
                children = graph.menu.children(anc_node)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                return []
            for ch in children[:24]:
                if ch.get('own_visible') is False or ch.get('kind') != 'container':
                    continue
                try:
                    cobj = graph.from_display(ch['address'], ch['owner_slot'])
                    ccls = _short_class_name(_cached_class_name(graph, cobj, cache))
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    continue
                if ccls == 'FireGroupColumn':
                    ctexts, _ = _order_and_clean_texts(_collect_named_texts(graph, ch, max_nodes=8))
                    if ctexts:
                        labels.append(ctexts[0])
            return labels
    return []


def _peek_dialog_panel_shim(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
) -> tuple[tuple[str, ...], str | None]:
    """Resolve ChatWindowApp DialogPanelButton tooltip label and DialogPanelShim message body."""
    btn_label: tuple[str, ...] = ()
    body_parts: list[str] = []
    footer_parts: list[str] = []
    seen_body: set[str] = set()
    for anc_node, anc_cls in reversed(ancestors):
        if anc_node.get('name') == 'dialogPanel' or _short_class_name(anc_cls) == 'DialogPanelShim':
            queue: list[tuple[dict, bool]] = [(anc_node, False)]
            visited: set[int] = set()
            while queue and len(visited) < 160:
                cur, in_footer = queue.pop(0)
                caddr = cur['address']
                if caddr in visited or cur.get('own_visible') is False:
                    continue
                visited.add(caddr)
                cname = cur.get('name') or ''
                if cname == 'tooltip':
                    if not btn_label:
                        t_texts, _ = _order_and_clean_texts(_collect_named_texts(graph, cur, max_nodes=12))
                        if t_texts:
                            btn_label = t_texts
                    continue
                if cname in ('buttonBarContainer', 'buttonList', 'background', 'focusIndicator'):
                    continue
                next_footer = in_footer or (cname == 'footerField')
                if cur.get('kind') == 'text':
                    try:
                        tok = _clean_text_token(graph.menu.text(cur))
                        if tok and tok not in seen_body:
                            seen_body.add(tok)
                            if next_footer:
                                footer_parts.append(tok)
                            else:
                                body_parts.append(tok)
                    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                        raise
                    except Exception:
                        pass
                elif cur.get('kind') == 'container':
                    try:
                        for ch in graph.menu.children(cur)[:24]:
                            if ch['address'] not in visited:
                                queue.append((ch, next_footer))
                    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                        raise
                    except Exception:
                        pass
            break
    ordered_parts = body_parts + footer_parts
    desc = ' '.join(ordered_parts) if ordered_parts else None
    return btn_label, desc


def _peek_role_panel_screen_title(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
) -> str | None:
    """Read sibling screenTitleLabel inside RolePanel3App.tabbedContentPanel as VerticalTab title."""
    for anc_node, anc_cls in reversed(ancestors):
        if anc_node.get('name') == 'tabbedContentPanel' or _short_class_name(anc_cls) == 'TabbedContentPanel':
            queue = [anc_node]
            visited: set[int] = set()
            while queue and len(visited) < 48:
                cur = queue.pop(0)
                caddr = cur['address']
                if caddr in visited or cur.get('own_visible') is False:
                    continue
                visited.add(caddr)
                if cur.get('name') == 'tabBar':
                    continue
                if cur.get('name') == 'screenTitleLabel':
                    t_texts, _ = _order_and_clean_texts(_collect_named_texts(graph, cur, max_nodes=8))
                    if t_texts:
                        return t_texts[0]
                    return None
                if cur.get('kind') == 'container':
                    try:
                        for ch in graph.menu.children(cur)[:12]:
                            if ch['address'] not in visited:
                                queue.append(ch)
                    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                        raise
                    except Exception:
                        pass
            return None
    return None


def refinery_item(focus: Focus, reading: Reading) -> None:
    """'Bin 1, Bertrandite, 16%' or 'Hopper, Coltan, 20%'. The same mineral can be in both, and Vent belongs to the hopper."""
    if focus.short_cls == 'RefineryButton':
        part = _pick('호퍼', 'Hopper')
    elif reading.focused_index is None:
        part = _pick('저장칸', 'Bin')
    else:
        part, reading.focused_index = _t('저장칸 {}', 'Bin {}', reading.focused_index + 1), None
    reading.texts = (part, *reading.texts)


def internal_panel(focus: Focus, reading: Reading) -> None:
    """Extract CockpitInternalPanelApp AudioPanel.autoRemoveToggle, AudioPlayer.nowPlayingLabel, CargoTransfer*Popup, Perks."""
    graph, node, short_cls, ancestors, cache = focus.graph, focus.node, focus.short_cls, focus.ancestors, focus.cache
    node_name = node.get('name') or ''

    # 1. AudioPanel.autoRemoveToggle -> sibling TextArea inside parent HBox
    if node_name == 'autoRemoveToggle' and not reading.texts and ancestors:
        parent_node = ancestors[-1][0]
        if parent_node.get('kind') == 'container':
            try:
                for sib in graph.menu.children(parent_node)[:8]:
                    if sib['address'] == node['address'] or sib.get('own_visible') is False:
                        continue
                    sib_txt = _read_node_first_text(graph, sib, max_nodes=12)
                    if sib_txt:
                        reading.texts = (sib_txt,)
                        break
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                pass
        return

    # 2. AudioPanel / AudioPlayer nowPlayingLabel
    ap = _find_ancestor(ancestors, classes=('AudioPlayer', 'AudioPanel'), names=('audioPlayer', 'audioPanel'))
    if ap is not None and (node_name in _AUDIO_CONTROL_FALLBACK_LABELS or short_cls in ('Button', 'Slider')):
        ap_node, _ = ap
        ap_obj = _safe_from_display(graph, ap_node)
        np_txt = _read_ref_or_child_text(graph, ap_obj, ap_node, 'nowPlayingLabel', cache, max_depth=3)
        if not np_txt:
            np_txt = _read_ref_or_child_text(graph, ap_obj, ap_node, 'emptyLabel', cache, max_depth=3)
        if np_txt and np_txt not in reading.texts:
            reading.description = _merge_desc(reading.description, [np_txt])
        return

    # 3. CargoTransferSwitchPopup / CargoTransferWarningPopup / CargoTransferPopup
    ct_warn = _find_ancestor(ancestors, classes=('CargoTransferWarningPopup',), names=('warningPopup',))
    if ct_warn is not None:
        w_node, _ = ct_warn
        w_obj = _safe_from_display(graph, w_node)
        wparts: list[str] = []
        for fld in ('warningHeader', 'warningLabel'):
            wt = _read_ref_or_child_text(graph, w_obj, w_node, fld, cache, max_depth=2)
            if wt and wt not in reading.texts and wt not in wparts:
                wparts.append(wt)
        reading.description = _merge_desc(reading.description, wparts)
        return

    ct_sw = _find_ancestor(ancestors, classes=('CargoTransferSwitchPopup',), names=('switchPopup',))
    if ct_sw is not None:
        s_node, _ = ct_sw
        s_obj = _safe_from_display(graph, s_node)
        sparts: list[str] = []
        for fld in ('titleLabel', 'descriptionLabel'):
            st = _read_ref_or_child_text(graph, s_obj, s_node, fld, cache, max_depth=2)
            if st and st not in reading.texts and st not in sparts:
                sparts.append(st)
        reading.description = _merge_desc(reading.description, sparts)
        return

    ct = _find_ancestor(ancestors, classes=('CargoTransferPopup',), names=('cargoTransferPopup',))
    if ct is not None:
        c_node, _ = ct
        c_obj = _safe_from_display(graph, c_node)
        merged = list(reading.texts)
        if not merged:
            tt = _read_ref_or_child_text(graph, c_obj, c_node, 'toggleTooltip', cache, max_depth=2)
            if tt:
                merged.append(tt)
        cparts: list[str] = []
        for fld in ('leftHeader', 'rightHeader', 'footerMessage', 'unavailableText', 'emptyTitle', 'emptyDescription'):
            ft = _read_ref_or_child_text(graph, c_obj, c_node, fld, cache, max_depth=2)
            if ft and ft not in merged and ft not in cparts:
                cparts.append(ft)
        reading.texts, reading.description = tuple(merged), _merge_desc(reading.description, cparts)
        return

    # 4. Perks (Synthesis) popup: moduleLabel + recipeInfo
    perks = _find_ancestor(ancestors, classes=('Perks',))
    if perks is not None:
        pk_node, _ = perks
        pk_obj = _safe_from_display(graph, pk_node)
        mlbl = _read_ref_or_child_text(graph, pk_obj, pk_node, 'moduleLabel', cache, max_depth=2)
        if mlbl:
            reading.popup_label = mlbl
        rtexts, rdesc = _read_ref_or_child_all_texts(graph, pk_obj, pk_node, 'recipeInfo', cache, max_depth=2, max_nodes=160, structured=True)
        rparts = [t0 for t0 in rtexts if t0 not in reading.texts]
        if rdesc:
            rparts.append(rdesc)
        reading.description = _merge_desc(reading.description, rparts)
        return

    # 5. EjectCargoPopup: announce selected cargo header (popupHeader) and item descriptionText.
    eject_pop = _find_ancestor(ancestors, classes=('EjectCargoPopup',), names=('ejectCargoPopup',))
    if eject_pop is not None:
        ep_node, _ = eject_pop
        ep_obj = _safe_from_display(graph, ep_node)
        ep_base = POPUP_LABELS['EjectCargoPopup']
        ep_hdr = _read_ref_or_child_text(graph, ep_obj, ep_node, 'popupHeader', cache, max_depth=2)
        if ep_hdr:
            reading.popup_label = f'{ep_base}: {ep_hdr}'
        elif reading.popup_label is None or reading.popup_label == POPUP_LABELS['InfoPopup']:
            reading.popup_label = ep_base
        if not reading.description:
            ep_desc = _read_ref_or_child_text(graph, ep_obj, ep_node, 'descriptionText', cache, max_depth=2)
            if ep_desc and ep_desc not in reading.texts:
                reading.description = ep_desc
        return

    # 6. CargoListRow / CargoListRowOdyssey: read label, quantity, cost, and detail cleanly in semantic order.
    if short_cls in ('CargoListRow', 'CargoListRowOdyssey'):
        row_obj = _safe_from_display(graph, node)
        c_label = _read_ref_or_child_text(graph, row_obj, node, 'label', cache, max_depth=2)
        c_qty = _read_ref_or_child_text(graph, row_obj, node, 'quantity', cache, max_depth=2)
        c_cost = _read_ref_or_child_text(graph, row_obj, node, 'cost', cache, max_depth=2)
        c_detail = _read_ref_or_child_text(graph, row_obj, node, 'detail', cache, max_depth=2)
        if c_label:
            c_parts: list[str] = [c_label]
            if c_qty:
                if re.fullmatch(r'\d+(?:,\d+)*', c_qty):
                    c_parts.append(_t('{}톤', '{}t', c_qty))
                else:
                    c_parts.append(c_qty)
            if c_cost:
                if re.fullmatch(r'\d+(?:,\d+)*', c_cost):
                    c_parts.append(_t('평균가 {} CR', 'Avg {} CR', c_cost))
                else:
                    c_parts.append(c_cost)
            reading.texts = tuple(c_parts)
            if c_detail:
                reading.description = c_detail
        return



def help_popup(focus: Focus, reading: Reading) -> None:
    """Extract HelpPopupApp Content headerLabel, helpTextTitle, helpTextLabel, and pageIndexLabel."""
    graph, node, ancestors, cache = focus.graph, focus.node, focus.ancestors, focus.cache
    content = _find_ancestor(ancestors, classes=('Content',))
    if content is None and ancestors:
        content = ancestors[0]
    c_node = content[0] if content is not None else node
    c_obj = _safe_from_display(graph, c_node)

    header_txt = _read_ref_or_child_text(graph, c_obj, c_node, 'headerLabel', cache, max_depth=3)
    title_txt = _read_ref_or_child_text(graph, c_obj, c_node, 'helpTextTitle', cache, max_depth=3)
    body_txt = _read_ref_or_child_text(graph, c_obj, c_node, 'helpTextLabel', cache, max_depth=4)
    page_txt = _read_ref_or_child_text(graph, c_obj, c_node, 'pageIndexLabel', cache, max_depth=3)

    if header_txt and title_txt and header_txt.casefold() != title_txt.casefold():
        reading.section_label = header_txt
        reading.popup_label = title_txt
    elif header_txt or title_txt:
        reading.popup_label = title_txt or header_txt

    if not reading.texts:
        cname = node.get('name') or ''
        if cname == 'previousButton':
            reading.texts = ('Previous',)
        elif cname == 'nextButton':
            reading.texts = ('Next',)
        elif cname == 'closeButton':
            reading.texts = ('Close',)

    desc_parts: list[str] = []
    for part in (page_txt, body_txt):
        if part and part not in reading.texts and part not in desc_parts:
            desc_parts.append(part)
    reading.description = _merge_desc(reading.description, desc_parts)


def landing_popup(focus: Focus, reading: Reading) -> None:
    """Extract LandingPopupApp LandingPopup and TutorialPopup titles and body fields."""
    graph, ancestors, cache = focus.graph, focus.ancestors, focus.cache
    tp = _find_ancestor(ancestors, classes=('TutorialPopup',), names=('tutorialPopup',))
    if tp is not None:
        tp_node, _ = tp
        tp_obj = _safe_from_display(graph, tp_node)
        role_lbl = _read_ref_or_child_text(graph, tp_obj, tp_node, 'roleLabel', cache, max_depth=3)
        title_txt = _read_ref_or_child_text(graph, tp_obj, tp_node, 'title', cache, max_depth=3)
        sub_txt = _read_ref_or_child_text(graph, tp_obj, tp_node, 'subtitle', cache, max_depth=3)
        desc_txt = _read_ref_or_child_text(graph, tp_obj, tp_node, 'description', cache, max_depth=3)

        if role_lbl and title_txt and role_lbl.casefold() != title_txt.casefold():
            reading.section_label = role_lbl
            reading.popup_label = title_txt
        elif title_txt or role_lbl:
            reading.popup_label = title_txt or role_lbl

        body_parts: list[str] = []
        for part in (sub_txt, desc_txt):
            if part and part not in reading.texts and part not in body_parts:
                body_parts.append(part)
        reading.description = _merge_desc(reading.description, body_parts)
        return

    lp = _find_ancestor(ancestors, classes=('LandingPopup',), names=('landingPopup',))
    if lp is not None:
        lp_node, _ = lp
        lp_obj = _safe_from_display(graph, lp_node)
        mode_txt = _read_ref_or_child_text(graph, lp_obj, lp_node, 'mode', cache, max_depth=3)
        mm_txt = _read_ref_or_child_text(graph, lp_obj, lp_node, 'matchmakingType', cache, max_depth=3)
        if mode_txt and mm_txt and mode_txt.casefold() != mm_txt.casefold():
            reading.section_label = mode_txt
            reading.popup_label = mm_txt
        elif mode_txt or mm_txt:
            reading.popup_label = mode_txt or mm_txt

        skip_lower = {
            s.casefold() for s in (reading.section_label, reading.popup_label, *reading.texts) if isinstance(s, str) and s
        }
        body_parts = []
        for fld in ('desc', 'crimeDescLabel', 'commanderName', 'commanderRank', 'shipName', 'shipType'):
            val = _read_ref_or_child_text(graph, lp_obj, lp_node, fld, cache, max_depth=3)
            if val and val.casefold() not in skip_lower and val not in body_parts:
                body_parts.append(val)
        reading.description = _merge_desc(reading.description, body_parts)
        return

