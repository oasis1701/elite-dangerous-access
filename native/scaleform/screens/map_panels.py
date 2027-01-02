"""MapUIApp LHS panel, ViewStack, button tooltip, and RHS summary readers."""
from __future__ import annotations

import re

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform.dom import (
    _collect_named_texts,
    _collect_structured_texts,
    _find_ancestor,
    _read_ref_or_child_node,
    _read_ref_or_child_text,
    _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token, _order_and_clean_texts
from native.scaleform.labels import _short_class_name
from native.scaleform.memory import (
    _display_node_with_name,
    _read_dynamic_object_strings,
    _read_field_fast,
    _read_reference_fast,
    _read_references_fast,
    _safe_short_class_name,
)
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.screens.map_card import spoken_card
from native.scaleform.screens._batch import _read_refs_or_child_nodes_batch, _read_string_fields_fast
from native.scaleform.screens.widgets import _read_label_container_text


_MAP_LHS_PANEL_CLASSES: frozenset[str] = frozenset({
    'GMRouteSettingsComponent',
    'GMCheckboxButtonListComponent',
    'GMRadioButtonListComponent',
    'GMSizeFilterComponent',
    'GMOptionsComponent',
    'GMTradeRouteFilterComponent',
    'GMCommodityFiltersComponent',
    'GMPowerPlayDetailsComponent',
    'PowerplayActivityPanelComponent',
    'PowerplayDetailsComponent',
    'GMThargoidWarComponent',
    'BookmarkListPanelComponent',
    'SMPointsOfInterestComponent',
    'SMPointsOfInterestCarriersComponent',
    'SMFactionListComponent',
    'SMFactionDetailsComponent',
    'SMSummaryComponent',
    'GMYourFleetComponent',
    'GMMissionListComponent',
    'SMObjectDetailListComponent',
    'SMAntiXenoComponent',
    'SMOrganicSummaryComponent',
    'SMObjectSummaryComponent',
    'SMColonisationSystemClaimComponent',
})

_MAP_POPUP_CLASSES: frozenset[str] = frozenset({
    'BookmarkAddPopup',
    'BookmarkManagementPopup',
    'ColonisationManagementPopup',
    'ConstructionPopup',
    'OperationsLoadingScreenPopup',
    'InvitePopup',
})


def _read_lhs_header_texts(
    graph: DiscoveryPacket,
    panel_obj: dict | None,
    panel_node: dict | None,
    cache: UISessionCache | None,
    *,
    prefer_main: bool = False,
) -> tuple[str, ...]:
    """Read heading texts from a MapUIApp LHS/RHS panel's lhsHeader / rhsHeader / header."""
    if panel_obj is None and panel_node is not None:
        panel_obj = _safe_from_display(graph, panel_node)
    if panel_obj is None:
        return ()

    out: list[str] = []
    hdr_refs = _read_references_fast(graph, panel_obj, ('lhsHeader', 'rhsHeader'), cache)
    # 1. components::LHSHeaderDetails (mainHeadingLabel, headingLabel)
    hdr_ref = hdr_refs.get('lhsHeader')
    if hdr_ref is not None and hdr_ref.get('own_visible') is not False:
        order = ('mainHeadingLabel', 'headingLabel') if prefer_main else ('headingLabel', 'mainHeadingLabel')
        for hfld in order:
            val = _read_label_container_text(graph, hdr_ref, hfld, cache)
            if val and val not in out:
                out.append(val)
        if not out and hdr_ref.get('display') in graph.nodes:
            hnode = _display_node_with_name(graph, hdr_ref['display'], path=[])
            htexts, _ = _order_and_clean_texts(_collect_named_texts(graph, hnode, max_nodes=16))
            for val in htexts[:2]:
                if val and val not in out:
                    out.append(val)
        if out:
            return tuple(out)

    # 2. components::RHSHeaderDetails (containerLabel, systemLabel)
    rhs_ref = hdr_refs.get('rhsHeader')
    if rhs_ref is not None and rhs_ref.get('own_visible') is not False:
        for hfld in ('containerLabel', 'systemLabel'):
            val = _read_label_container_text(graph, rhs_ref, hfld, cache)
            if val and val not in out:
                out.append(val)
        if out:
            return tuple(out)

    # 3. Direct header field fallback
    hdr_txt = _read_ref_or_child_text(graph, panel_obj, panel_node, 'header', cache, max_depth=2)
    if hdr_txt:
        return (hdr_txt,)
    return ()


def _find_visible_viewstack_child(
    graph: DiscoveryPacket,
    vs_obj: dict | None,
    vs_node: dict | None,
    cache: UISessionCache | None,
) -> tuple[dict | None, dict | None]:
    """Return (child_obj, child_node) for the active visible panel inside a ViewStack / container."""
    if vs_node is None and vs_obj is not None and vs_obj.get('display') in graph.nodes:
        vs_node = _display_node_with_name(graph, vs_obj['display'], path=[])
    if vs_node is None or vs_node.get('kind') != 'container':
        return None, None
    try:
        children = graph.menu.children(vs_node)
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        return None, None
    if not children:
        return None, None

    if vs_obj is not None:
        vidx = _read_field_fast(graph, vs_obj, '_visibleIndex', 'int32', cache)
        if type(vidx) is int and 0 <= vidx < len(children):
            cand = children[vidx]
            if cand.get('kind') == 'container' and cand.get('own_visible') is not False:
                return _safe_from_display(graph, cand), cand

    for ch in children[:24]:
        if ch.get('kind') == 'container' and ch.get('own_visible') is not False:
            return _safe_from_display(graph, ch), ch
    return None, None


def _find_active_lhs_panel(
    graph: DiscoveryPacket,
    lhp_obj: dict | None,
    lhp_node: dict | None,
    cache: UISessionCache | None,
    *,
    mbpl_obj: dict | None = None,
    mbpl_node: dict | None = None,
) -> tuple[dict | None, dict | None]:
    """Locate the currently visible panel inside MapUIApp LeftHandPanel or MenuButtonsAndPanelListComponent."""
    if mbpl_obj is not None or mbpl_node is not None:
        vs_obj, vs_node = _read_ref_or_child_node(
            graph, mbpl_obj, mbpl_node, 'panelsViewStack', cache, max_depth=2,
        )
        if vs_obj is not None or vs_node is not None:
            p_obj, p_node = _find_visible_viewstack_child(graph, vs_obj, vs_node, cache)
            if p_obj is not None or p_node is not None:
                return p_obj, p_node

    if lhp_obj is None and lhp_node is not None:
        lhp_obj = _safe_from_display(graph, lhp_node)
    if lhp_obj is None:
        return None, None

    lhp_panels = _read_refs_or_child_nodes_batch(
        graph, lhp_obj, lhp_node, ('menuBtnsLevel1', 'defaultLeftPanel'), cache, max_depth=2,
    )
    # 1. Level-1 submenu container (menuBtnsLevel1 -> MenuButtonsAndPanelListComponent -> panelsViewStack)
    lvl1_obj, lvl1_node = lhp_panels['menuBtnsLevel1']
    if lvl1_node is not None and lvl1_node.get('own_visible') is not False:
        queue: list[tuple[dict, int]] = [(lvl1_node, 0)]
        seen: set[int] = set()
        while queue and len(seen) < 32:
            cur, d = queue.pop(0)
            caddr = cur['address']
            if caddr in seen or cur.get('own_visible') is False:
                continue
            seen.add(caddr)
            cobj = _safe_from_display(graph, cur)
            ccls = _safe_short_class_name(graph, cobj, cache)
            if ccls == 'MenuButtonsAndPanelListComponent':
                vs_obj, vs_node = _read_ref_or_child_node(graph, cobj, cur, 'panelsViewStack', cache, max_depth=2)
                p_obj, p_node = _find_visible_viewstack_child(graph, vs_obj, vs_node, cache)
                if p_obj is not None or p_node is not None:
                    return p_obj, p_node
            elif ccls in _MAP_LHS_PANEL_CLASSES:
                return cobj, cur
            if d < 4 and cur.get('kind') == 'container':
                try:
                    for ch in graph.menu.children(cur)[:16]:
                        if ch['address'] not in seen:
                            queue.append((ch, d + 1))
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    pass

    # 2. Direct single-level drawer (defaultLeftPanel -> active left-hand panel child)
    dlp_obj, dlp_node = lhp_panels['defaultLeftPanel']
    if dlp_node is not None and dlp_node.get('own_visible') is not False:
        queue = [(dlp_node, 0)]
        seen = set()
        while queue and len(seen) < 32:
            cur, d = queue.pop(0)
            caddr = cur['address']
            if caddr in seen or cur.get('own_visible') is False:
                continue
            seen.add(caddr)
            cobj = _safe_from_display(graph, cur)
            ccls = _safe_short_class_name(graph, cobj, cache)
            if ccls == 'MenuButtonsAndPanelListComponent':
                vs_obj, vs_node = _read_ref_or_child_node(graph, cobj, cur, 'panelsViewStack', cache, max_depth=2)
                p_obj, p_node = _find_visible_viewstack_child(graph, vs_obj, vs_node, cache)
                if p_obj is not None or p_node is not None:
                    return p_obj, p_node
            elif ccls in _MAP_LHS_PANEL_CLASSES or (
                cobj is not None and _read_reference_fast(graph, cobj, 'lhsHeader', cache) is not None
            ):
                return cobj, cur
            if d < 4 and cur.get('kind') == 'container':
                try:
                    for ch in graph.menu.children(cur)[:16]:
                        if ch['address'] not in seen:
                            queue.append((ch, d + 1))
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    pass
    return None, None


def _humanize_map_icon_token(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s or s.lower() == 'none':
        return None
    s = re.sub(r'^(?:Icon|GM|SM|Map|LHS|RHS)[_-]?', '', s)
    s = re.sub(r'(?:Icon|Btn|Button)$', '', s)
    s = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', s)
    s = s.replace('_', ' ').replace('-', ' ').strip()
    return _clean_text_token(s)


def button_name(graph: DiscoveryPacket, btn_obj: dict | None, cache: UISessionCache | None) -> str | None:
    """The game's own name of a map button. The button carries the key to it, also while its panel covers the tooltip."""
    raw = _read_dynamic_object_strings(graph, btn_obj, '_data', ('label',), cache, raw_text=True).get('label') or ''
    if '$' not in raw or cache is None:
        return None
    if raw not in cache.words:
        cache.words_wanted.add(raw)
    return cache.words.get(raw) or None


def _peek_map_button_details(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
    short_cls: str,
    toggled: bool | None,
    cache: UISessionCache | None = None,
    *,
    btn_obj: dict | None = None,
) -> tuple[tuple[str, ...], str | None]:
    """Resolve focused MapUIApp LHSMenuButton / RHSMenuButton label from tooltip, _data, or open drawer."""
    content_node = None
    for anc_node, anc_cls in ancestors:
        if _short_class_name(anc_cls) == 'Content':
            content_node = anc_node
            break
    if content_node is None and ancestors:
        content_node = ancestors[0][0]
    if content_node is None:
        content_obj = None
    else:
        try:
            content_obj = graph.from_display(content_node['address'], content_node['owner_slot'])
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            content_obj = None

    if short_cls == 'LHSMenuButton':
        detail_fields = ('lhsButtonDetailsComponent',)
    else:
        detail_fields = ('rhsButtonDetailsComponent', 'gmBuyDataButtonDetailsComponent')

    if content_obj is not None:
        try:
            drefs = _read_references_fast(graph, content_obj, detail_fields, cache)
            for fld in detail_fields:
                dref = drefs.get(fld)
                if dref is not None and dref.get('own_visible') is not False and dref.get('display') in graph.nodes:
                    dnode = _display_node_with_name(graph, dref['display'], path=[])
                    dtexts, ddesc = _order_and_clean_texts(_collect_named_texts(graph, dnode, max_nodes=32))
                    if dtexts:
                        return dtexts, ddesc
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass

    # Primary own-object source: MenuButton.onDSLabelChange/onDSSubLabelChange populate _data.label/_data.subLabel
    # directly on the button even when its tooltip popup is hidden by an open drawer (e.g. Pilots' Federation L1).
    data_icon: str | None = None
    if btn_obj is not None:
        try:
            dprops = _read_dynamic_object_strings(
                graph, btn_obj, '_data', ('subLabel', 'label', 'iconString'), cache,
            )
            data_icon = dprops.get('iconString')
            btn_parts: list[str] = []
            for key in ('subLabel', 'label'):
                val = dprops.get(key)
                if val and val not in btn_parts:
                    btn_parts.append(val)
            if btn_parts:
                return tuple(btn_parts), None
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass

    # When a toolbar button is toggled open, its drawer covers the tooltip popup; read the drawer header.
    if short_cls == 'RHSMenuButton' and toggled is True and content_obj is not None:
        try:
            rhp = _read_reference_fast(graph, content_obj, 'rightHandPanel', cache)
            if rhp is not None and rhp.get('own_visible') is not False:
                cur_p = _read_reference_fast(graph, rhp, '_currentDisplayedPanel', cache)
                if cur_p is not None and cur_p.get('own_visible') is not False and cur_p.get('display') in graph.nodes:
                    cnode = _display_node_with_name(graph, cur_p['display'], path=[])
                    hdr_texts: list[str] = []
                    hdr_ref = _read_reference_fast(graph, cur_p, 'rhsHeader', cache)
                    if hdr_ref is not None and hdr_ref.get('own_visible') is not False:
                        for hfld in ('containerLabel', 'systemLabel'):
                            val = _read_label_container_text(graph, hdr_ref, hfld, cache)
                            if val and val not in hdr_texts:
                                hdr_texts.append(val)
                    if hdr_texts:
                        return tuple(hdr_texts), None
                    stexts, _ = _collect_structured_texts(graph, cnode, max_nodes=48)
                    if stexts:
                        return stexts[:2], None
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass

    if short_cls == 'LHSMenuButton':
        try:
            mbpl = _find_ancestor(ancestors, classes=('MenuButtonsAndPanelListComponent',))
            if mbpl is not None:
                mbpl_node, _ = mbpl
                mbpl_obj = _safe_from_display(graph, mbpl_node)
                p_obj, p_node = _find_active_lhs_panel(
                    graph, None, None, cache, mbpl_obj=mbpl_obj, mbpl_node=mbpl_node,
                )
                if p_obj is not None or p_node is not None:
                    hdr = _read_lhs_header_texts(graph, p_obj, p_node, cache, prefer_main=False)
                    if hdr:
                        return hdr, None
            if toggled is True:
                lhp_anc = _find_ancestor(ancestors, classes=('LeftHandPanel',), names=('leftHandPanel',))
                lhp_node = lhp_anc[0] if lhp_anc is not None else None
                lhp_obj = _safe_from_display(graph, lhp_node) if lhp_node is not None else (
                    _read_reference_fast(graph, content_obj, 'leftHandPanel', cache) if content_obj is not None else None
                )
                p_obj, p_node = _find_active_lhs_panel(graph, lhp_obj, lhp_node, cache)
                if p_obj is not None or p_node is not None:
                    hdr = _read_lhs_header_texts(graph, p_obj, p_node, cache, prefer_main=True)
                    if hdr:
                        return hdr, None
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            pass

    # Final fallback: icon string from _data.iconString or _icon / _imageStream slots.
    if btn_obj is not None:
        hum = _humanize_map_icon_token(data_icon)
        if hum:
            return (hum,), None
        icon_vals = _read_string_fields_fast(graph, btn_obj, ('_icon', '_imageStream'), cache)
        for cand in (icon_vals['_icon'], icon_vals['_imageStream']):
            hum = _humanize_map_icon_token(cand)
            if hum:
                return (hum,), None
    return (), None


def _peek_map_rhs_summary(
    graph: DiscoveryPacket,
    ancestors: tuple[tuple[dict, str | None], ...],
) -> tuple[tuple[str, ...], str | None]:
    """Read structured system/body summary when focus enters a MapUIApp RHS ScrollPane VBox."""
    target_node = None
    for idx in range(len(ancestors) - 1, -1, -1):
        anc_node, anc_cls = ancestors[idx]
        short = _short_class_name(anc_cls)
        if short.endswith('ComponentRHS') or short.endswith('SummaryComponent'):
            target_node = anc_node
            break
        if idx > 0 and ancestors[idx - 1][0].get('name') == 'panelsContainer':
            target_node = anc_node
            break
    if target_node is None:
        return (), None
    return spoken_card(graph, target_node), None
