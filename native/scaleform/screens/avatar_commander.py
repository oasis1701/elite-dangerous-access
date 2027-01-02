"""NewCommander creation wizard and Holo-Me AvatarEditorScreenApp context readers."""
from __future__ import annotations

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform._i18n import _pick
from native.scaleform.cuts import note_limit
from native.scaleform.dom import (
    _find_ancestor,
    _merge_desc,
    _read_node_first_text,
    _read_ref_or_child_node,
    _read_ref_or_child_text,
    _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.labels import POPUP_LABELS, _short_class_name
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import (
    _read_refs_or_child_nodes_batch,
    _read_refs_or_child_texts_batch,
)


_AVATAR_EDITOR_ROOTS = frozenset({
    'AvatarEditorScreenApp',
    'AvatarEditorApp',
    'CommanderCreatorApp',
    'HumanoidEditorApp',
})
_COMMANDER_CREATION_ROOTS = frozenset({
    'NewCommanderScreen2App',
    'NewCommanderScreenApp',
    'NewCommanderApp',
    'NewCommander2App',
    'AvatarEditorScreenApp',
    'AvatarEditorApp',
    'CommanderCreatorApp',
    'HumanoidEditorApp',
    'AccountLinkingApp',
    'AccountLinkingScreenApp',
})
_GENERIC_WIZARD_BUTTON_LABELS = frozenset({
    'next', 'confirm', 'continue', 'accept', 'select', 'back', 'finish',
    'create', 'ok', 'yes', 'no', 'cancel', 'play', 'start', 'buy', 'skip',
})


_AVATAR_ROW_CLASSES = (
    'HSelectorItem',
    'SliderItem',
    'ButtonItem',
    'SwatchItem',
    'RandomiseHeaderItem',
    'CollapsibleItem',
    'HeaderItem',
)
_AVATAR_GRID_PANEL_CLASSES = (
    'ItemSelectorPanel',
    'ColorSelectorPanel',
    'SaveLoadCommanderPanel',
)
_AVATAR_GRID_ITEM_CLASSES = frozenset({'EquipableItem', 'ColorPickerItem', 'SaveSlotItem'})
_NAME_ENTRY_SKIP_NAMES = frozenset({
    'inputfield',
    'textfield',
    'nameerrorlabel',
    'waitspinner',
    'namestatusasset',
    'nameerroricon',
    'background',
    'hitbox',
})


def _collect_texts_excluding(
    graph: DiscoveryPacket,
    root_node: dict,
    *,
    exclude_addrs: set[int] | frozenset[int] = frozenset(),
    exclude_names: frozenset[str] = frozenset(),
    max_nodes: int = 80,
) -> list[str]:
    """Collect cleaned display-order texts under root_node while skipping excluded subtrees."""
    out: list[str] = []
    seen_txt: set[str] = set()
    visited: set[int] = set()
    stack: list[dict] = [root_node]
    while stack and len(visited) < max_nodes:
        cur = stack.pop()
        caddr = cur['address']
        if caddr in visited or caddr in exclude_addrs or cur.get('own_visible') is False:
            continue
        cname_low = (cur.get('name') or '').strip().lower()
        if cname_low and cname_low in exclude_names:
            continue
        visited.add(caddr)
        if cur.get('kind') == 'text':
            try:
                raw_txt = graph.menu.text(cur)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                raw_txt = None
            tok = _clean_text_token(raw_txt)
            if tok and tok not in seen_txt:
                seen_txt.add(tok)
                out.append(tok)
        elif cur.get('kind') == 'container':
            try:
                kids = graph.menu.children(cur)
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                kids = ()
            for ch in reversed(kids):
                if ch['address'] not in visited:
                    stack.append(ch)
    if stack:
        note_limit('commander_texts', root_node, max_nodes)
    return out


def _peek_avatar_editor_tab_label(
    graph: DiscoveryPacket,
    content_obj: dict | None,
    content_node: dict | None,
    cache: UISessionCache | None,
) -> tuple[str | None, str | None]:
    """Resolve active AvatarEditorApp tab via Content._currentTabIndex + Content.tabBar."""
    tb_obj, tb_node = _read_ref_or_child_node(graph, content_obj, content_node, 'tabBar', cache, max_depth=2)
    if tb_node is None:
        return None, None
    tab_idx = (
        _read_field_fast(graph, content_obj, '_currentTabIndex', 'int32', cache)
        if content_obj is not None
        else None
    )
    if (type(tab_idx) is not int or tab_idx < 0) and tb_obj is not None:
        tab_idx = _read_field_fast(graph, tb_obj, '_selectedIndex', 'int32', cache)

    # core.components::TabBar < RadioButtonGroup < Box < Container stores tab buttons in _content.
    _cnt_obj, tab_holder = _read_ref_or_child_node(graph, tb_obj, tb_node, '_content', cache, max_depth=1)
    if tab_holder is None:
        best_holder = tb_node
        best_count = 0
        try:
            direct = [c for c in graph.menu.children(tb_node)[:8] if c.get('kind') == 'container' and c.get('own_visible') is not False]
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            direct = []
        for cand in direct:
            try:
                ckids = [k for k in graph.menu.children(cand)[:16] if k.get('kind') == 'container' and k.get('own_visible') is not False]
            except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                raise
            except Exception:
                ckids = []
            if len(ckids) > best_count:
                best_count = len(ckids)
                best_holder = cand
        tab_holder = best_holder

    try:
        tab_kids = [
            c for c in graph.menu.children(tab_holder)[:16]
            if c.get('kind') == 'container' and c.get('own_visible') is not False
        ]
    except (NativeReadError, UIReadAborted, PacketAnchorChanged):
        raise
    except Exception:
        tab_kids = []

    if type(tab_idx) is int and 0 <= tab_idx < len(tab_kids):
        lbl = _read_node_first_text(graph, tab_kids[tab_idx], max_nodes=24)
        if lbl:
            return f'avatar_tab_{tab_idx}', lbl

    # Fallback: find the toggled tab button directly if _currentTabIndex was unavailable.
    for idx, tkid in enumerate(tab_kids):
        tobj = _safe_from_display(graph, tkid)
        if tobj is not None and _read_field_fast(graph, tobj, '_toggled', 'boolean', cache) is True:
            lbl = _read_node_first_text(graph, tkid, max_nodes=24)
            if lbl:
                return f'avatar_tab_{idx}', lbl
    return None, None


def commander_creation(focus: Focus, reading: Reading) -> None:
    """Extract ConfirmPurchasePopup warnings, validation errors, and step summary on NewCommander/AvatarEditor/AccountLinking."""
    graph, ancestors, cache = focus.graph, focus.ancestors, focus.cache
    # 1. ConfirmPurchasePopup (ARX starter bundle safety: cost, wallet, warnings)
    cp = _find_ancestor(ancestors, classes=('ConfirmPurchasePopup',), names=('confirmPurchasePopup',))
    if cp is not None:
        cp_node, _ = cp
        cp_obj = _safe_from_display(graph, cp_node)
        cp_flds = (
            'categoryLbl', 'itemNameLbl', 'itemCost', 'wallet',
            'errorDisplay', 'errorMessage', 'warningMessage', 'notifyLabel', 'itemDesc',
        )
        cp_txts = _read_refs_or_child_texts_batch(graph, cp_obj, cp_node, cp_flds, cache, max_depth=3)
        parts: list[str] = []
        for fld in cp_flds:
            wt = cp_txts[fld]
            if wt and wt not in reading.texts and wt not in parts:
                parts.append(wt)
        reading.popup_label, reading.description = reading.popup_label or POPUP_LABELS['ConfirmPurchasePopup'], _merge_desc(reading.description, parts)
        return

    # 2. Enclosing screen/popup validation error or summary context on action buttons.
    if not ancestors:
        return

    merged_texts = list(reading.texts)
    extra_desc: list[str] = []
    first_low = merged_texts[0].strip().lower() if merged_texts else ''
    is_generic_action = (not merged_texts) or (first_low in _GENERIC_WIZARD_BUTTON_LABELS)

    target_anc = None
    for anc_node, anc_cls in reversed(ancestors):
        ashort = _short_class_name(anc_cls)
        if any(k in ashort for k in ('Screen', 'Popup', 'Dialog', 'Summary', 'Details', 'Selector', 'Location', 'Panel')):
            target_anc = anc_node
            break
    if target_anc is None:
        target_anc = ancestors[0][0]

    t_obj = _safe_from_display(graph, target_anc)
    err_flds = ('errorMessage', 'errorDisplay', 'warningMessage', 'warning', 'errorLabel', 'errorText')
    err_txts = _read_refs_or_child_texts_batch(graph, t_obj, target_anc, err_flds, cache, max_depth=3)
    for efld in err_flds:
        et = err_txts[efld]
        if et and et not in merged_texts and et not in extra_desc:
            if len(et) <= 120:
                merged_texts.append(et)
            else:
                extra_desc.append(et)

    if is_generic_action and not reading.description:
        sum_flds = (
            'title', 'heading', 'header', 'packageTitle', 'subTitle',
            'systemName', 'systemDescription', 'description', 'summary',
        )
        sum_txts = _read_refs_or_child_texts_batch(graph, t_obj, target_anc, sum_flds, cache, max_depth=3)
        for sfld in sum_flds:
            st = sum_txts[sfld]
            if st and st not in merged_texts and st not in extra_desc:
                extra_desc.append(st)

    reading.texts, reading.description = tuple(merged_texts), _merge_desc(reading.description, extra_desc)


def avatar_editor(focus: Focus, reading: Reading) -> None:
    """AS3-verified context extractor for AvatarEditorApp (New Commander Creator & Holo-Me).

    Handles NameEntry, active TabBar tab, row ItemRenderers (HSelectorItem/SliderItem/ButtonItem/
    SwatchItem/RandomiseHeaderItem/CollapsibleItem/HeaderItem), icon-only selector panels
    (ItemSelectorPanel/ColorSelectorPanel/SaveLoadCommanderPanel/DetailsPanel), and popups.
    """
    graph, node, obj, short_cls, ancestors, cache = focus.graph, focus.node, focus.obj, focus.short_cls, focus.ancestors, focus.cache
    extra_toggled: bool | None = None
    extra_expanded: bool | None = None
    merged_texts = list(reading.texts)

    # 1. ConfirmPurchasePopup (ARX store safety inside Holo-Me)
    if _find_ancestor(ancestors, classes=('ConfirmPurchasePopup',), names=('confirmPurchasePopup',)) is not None:
        commander_creation(focus, reading)
        return

    # 2. AvatarEditorApp popups (BasicPopup, SaveExitPopup, CancelPopup, WarningPopup)
    pop_anc = _find_ancestor(
        ancestors,
        classes=('BasicPopup', 'SaveExitPopup', 'CancelPopup', 'WarningPopup'),
        names=('basicPopup', 'saveExitPopup', 'cancelPopup', 'SKUWarningPopup'),
    )
    if pop_anc is not None:
        p_node, p_cls = pop_anc
        p_short = _short_class_name(p_cls) or (p_node.get('name') or '')
        p_obj = _safe_from_display(graph, p_node)
        if p_short == 'BasicPopup' or (p_node.get('name') or '') == 'basicPopup':
            bp_txts = _read_refs_or_child_texts_batch(
                graph, p_obj, p_node, ('title', 'description'), cache, max_depth=3,
            )
            ptitle = bp_txts['title']
            pdesc = bp_txts['description']
            reading.popup_label = ptitle or reading.popup_label or POPUP_LABELS['BasicPopup']
            if pdesc:
                reading.description = _merge_desc(reading.description, [pdesc])
        elif p_short in ('SaveExitPopup', 'CancelPopup') or (p_node.get('name') or '') in ('saveExitPopup', 'cancelPopup'):
            se_flds = ('header', 'warning', 'terminateDescription', 'pilotName', 'combatRank', 'wageCut', 'balance')
            se_txts = _read_refs_or_child_texts_batch(graph, p_obj, p_node, se_flds, cache, max_depth=3)
            phdr = se_txts['header']
            reading.popup_label = phdr or reading.popup_label or POPUP_LABELS.get(p_short, POPUP_LABELS['ConfirmationPopup'])
            p_parts: list[str] = []
            for pfld in se_flds[1:]:
                pt = se_txts[pfld]
                if pt and pt not in merged_texts and pt not in p_parts:
                    p_parts.append(pt)
            if not p_parts:
                excl_addrs: set[int] = {node['address']}
                btn_nodes = _read_refs_or_child_nodes_batch(
                    graph, p_obj, p_node, ('confirmButton', 'backButton'), cache, max_depth=2,
                )
                for b_fld in ('confirmButton', 'backButton'):
                    _bo, b_node = btn_nodes[b_fld]
                    if b_node is not None:
                        excl_addrs.add(b_node['address'])
                fallback_txts = _collect_texts_excluding(
                    graph,
                    p_node,
                    exclude_addrs=excl_addrs,
                    exclude_names=frozenset({'confirmbutton', 'backbutton', 'background', 'hitbox', 'warningicon', 'rule'}),
                    max_nodes=48,
                )
                for ft in fallback_txts:
                    if ft not in merged_texts and ft != reading.popup_label and ft not in p_parts:
                        p_parts.append(ft)
            if p_parts:
                reading.description = _merge_desc(reading.description, p_parts)
        else:
            reading.popup_label = reading.popup_label or POPUP_LABELS['WarningPopup']
            w_txts = _collect_texts_excluding(
                graph, p_node, exclude_addrs={node['address']}, max_nodes=48,
            )
            w_parts = [t for t in w_txts if t not in merged_texts]
            if w_parts:
                reading.description = _merge_desc(reading.description, w_parts)
        reading.texts = tuple(merged_texts)
        return

    # 3. Locate components::Content for NameEntry and active TabBar detection.
    content_anc = _find_ancestor(ancestors, classes=('Content',))
    content_node = content_anc[0] if content_anc is not None else (ancestors[0][0] if ancestors else None)
    content_obj = _safe_from_display(graph, content_node) if content_node is not None else None

    # 4. NameEntry screen (Commander Name registration inside AvatarEditorApp)
    ne_anc = _find_ancestor(ancestors, classes=('NameEntry',), names=('nameEntry',))
    ne_obj: dict | None = None
    ne_node: dict | None = None
    if ne_anc is not None:
        ne_node = ne_anc[0]
        ne_obj = _safe_from_display(graph, ne_node)
    elif content_obj is not None or content_node is not None:
        ne_obj, ne_node = _read_ref_or_child_node(graph, content_obj, content_node, 'nameEntry', cache, max_depth=3)

    if ne_node is not None and ne_node.get('own_visible') is not False and (ne_obj is None or ne_obj.get('own_visible') is not False):
        ne_refs = _read_refs_or_child_nodes_batch(
            graph, ne_obj, ne_node, ('inputField', 'nameErrorLabel', 'waitSpinner'), cache, max_depth=3,
        )
        inp_obj, inp_node = ne_refs['inputField']
        excl_addrs: set[int] = set()
        if inp_node is not None:
            excl_addrs.add(inp_node['address'])
        err_obj, err_node = ne_refs['nameErrorLabel']
        if err_node is not None:
            excl_addrs.add(err_node['address'])
        ne_labels = _collect_texts_excluding(
            graph, ne_node, exclude_addrs=excl_addrs, exclude_names=_NAME_ENTRY_SKIP_NAMES, max_nodes=80,
        )
        ne_heading = ne_labels[0] if ne_labels else None
        cmdr_prompt: str | None = None
        ne_instructions: list[str] = []
        if len(ne_labels) >= 2:
            if len(ne_labels[-1]) <= 24:
                cmdr_prompt = ne_labels[-1]
                ne_instructions = ne_labels[1:-1]
            else:
                ne_instructions = ne_labels[1:]
        if ne_heading:
            reading.section_name = 'nameEntry'
            reading.section_label = ne_heading
        err_txt = _read_node_first_text(graph, err_node, max_nodes=12) if err_node is not None else None
        ws_obj, ws_node = ne_refs['waitSpinner']
        checking_txt = _pick('확인 중', 'Checking') if (ws_obj is not None or ws_node is not None) else None

        if reading.is_text_input:
            if cmdr_prompt and cmdr_prompt != reading.input_value and cmdr_prompt not in merged_texts:
                merged_texts.insert(0, cmdr_prompt)
            if err_txt and err_txt not in merged_texts:
                merged_texts.append(err_txt)
            if checking_txt and checking_txt not in merged_texts:
                merged_texts.append(checking_txt)
            if ne_instructions:
                reading.description = _merge_desc(reading.description, ne_instructions)
        else:
            if err_txt and err_txt not in merged_texts:
                merged_texts.append(err_txt)
            if checking_txt and checking_txt not in merged_texts:
                merged_texts.append(checking_txt)
            first_low = merged_texts[0].strip().lower() if merged_texts else ''
            if first_low in ('confirm', 'accept', 'continue', 'next', '확인', '계속') and inp_node is not None:
                cur_name = _read_node_first_text(graph, inp_node, max_nodes=16)
                if cur_name:
                    summary = f'{cmdr_prompt} {cur_name}' if cmdr_prompt else cur_name
                    reading.description = _merge_desc(reading.description, [summary])
        reading.texts = tuple(merged_texts)
        return

    # 5. Active TabBar tab label (Body / Complexion / Hair / Face / Head / Accessories / Cosmetics)
    if reading.section_label is None and (content_obj is not None or content_node is not None):
        t_sec_name, t_sec_label = _peek_avatar_editor_tab_label(graph, content_obj, content_node, cache)
        if t_sec_label:
            reading.section_name = t_sec_name
            reading.section_label = t_sec_label

    # 6. DetailsPanel (item info / ARX pack details)
    dp_anc = _find_ancestor(ancestors, classes=('DetailsPanel',), names=('detailsPanel',))
    if dp_anc is not None:
        dp_node, _ = dp_anc
        dp_obj = _safe_from_display(graph, dp_node)
        dp_flds = ('itemName', 'purchasedLabel', 'failedWarning', 'description', 'details', 'packIncludedHeading', 'includedItemsTextArea')
        dp_txts = _read_refs_or_child_texts_batch(graph, dp_obj, dp_node, dp_flds, cache, max_depth=3)
        dp_name = dp_txts['itemName']
        if dp_name and reading.popup_label is None:
            reading.popup_label = dp_name
        dp_parts: list[str] = []
        for dfld in dp_flds[1:]:
            dt = dp_txts[dfld]
            if dt and dt not in merged_texts and dt not in dp_parts:
                dp_parts.append(dt)
        if dp_parts:
            reading.description = _merge_desc(reading.description, dp_parts)

    # 7. Sub-panels for icon-only grid items (ItemSelectorPanel / ColorSelectorPanel / SaveLoadCommanderPanel)
    isp_anc = _find_ancestor(ancestors, classes=_AVATAR_GRID_PANEL_CLASSES)
    if isp_anc is not None:
        isp_node, isp_cls = isp_anc
        isp_short = _short_class_name(isp_cls)
        isp_obj = _safe_from_display(graph, isp_node)
        hdr_keys = ('title', 'subtitle') if isp_short == 'SaveLoadCommanderPanel' else ('optionLabel', 'categoryLabel')
        want_grid_item = short_cls in _AVATAR_GRID_ITEM_CLASSES or not merged_texts
        isp_text_flds = list(hdr_keys)
        if want_grid_item:
            isp_text_flds.extend(('itemName', 'purchasedLabel', 'description', 'details'))
        isp_txts = _read_refs_or_child_texts_batch(graph, isp_obj, isp_node, isp_text_flds, cache, max_depth=3)
        p_opt = isp_txts[hdr_keys[0]]
        p_cat = isp_txts[hdr_keys[1]]
        if p_opt:
            p_opt = p_opt.rstrip('/ ').strip() or None
        if p_cat:
            p_cat = p_cat.rstrip('/ ').strip() or None
        hdr_parts: list[str] = []
        sec_low = (reading.section_label or '').strip().lower()
        for h in (p_opt, p_cat):
            if not h:
                continue
            if h.lower() == sec_low and (p_cat if h == p_opt else p_opt):
                continue
            if not any(existing.lower() == h.lower() for existing in hdr_parts):
                hdr_parts.append(h)
        if hdr_parts and reading.popup_label is None:
            reading.popup_label = ' - '.join(hdr_parts)

        if want_grid_item:
            # Odyssey ItemSelectorPanel populates purchasing.components::InfoDisplayComponent (itemInfo);
            # ColorSelectorPanel / SaveLoadCommanderPanel / legacy layouts populate itemName directly.
            info_obj, info_node = _read_ref_or_child_node(graph, isp_obj, isp_node, 'itemInfo', cache, max_depth=3)
            isp_nodes = _read_refs_or_child_nodes_batch(
                graph, isp_obj, isp_node, ('tickbox', 'padlock'), cache, max_depth=2,
            )
            info_txts: dict[str, str | None] = {}
            if info_obj is not None or info_node is not None:
                info_txts = _read_refs_or_child_texts_batch(
                    graph, info_obj, info_node,
                    ('nameLabel', 'price', 'onSaleTag', 'descriptionText', 'miscInfoLabel', 'notificationLabelContainer'),
                    cache, max_depth=2,
                )
            item_name = info_txts.get('nameLabel') or isp_txts['itemName']
            if item_name and item_name not in merged_texts:
                merged_texts.insert(0, item_name)
            if short_cls in ('EquipableItem', 'SaveSlotItem'):
                own_txts = _read_refs_or_child_texts_batch(
                    graph, obj, node, ('category', 'availableItems', 'numItems'), cache, max_depth=2,
                )
                own_cat = own_txts['category']
                if own_cat and own_cat not in merged_texts:
                    merged_texts.append(own_cat)
                for cnt_fld in ('availableItems', 'numItems'):
                    ct = own_txts[cnt_fld]
                    if ct and ct not in merged_texts:
                        merged_texts.append(ct)
            obj_node_flds = ['tickbox', 'padlock']
            if short_cls == 'EquipableItem':
                obj_node_flds.append('shopIcon')
            obj_nodes = _read_refs_or_child_nodes_batch(graph, obj, node, obj_node_flds, cache, max_depth=2)
            # Equipped / selected tickbox check (item itself or panel)
            tk_obj, tk_node = obj_nodes['tickbox']
            if tk_obj is not None or tk_node is not None:
                extra_toggled = True
            else:
                ptk_obj, ptk_node = isp_nodes['tickbox']
                if ptk_obj is not None or ptk_node is not None:
                    extra_toggled = True
            # Price / owned / locked / ARX store status
            info_price = info_txts.get('price')
            info_sale = info_txts.get('onSaleTag')
            info_owned = (
                _read_field_fast(graph, info_obj, '_isOwned', 'boolean', cache)
                if info_obj is not None
                else None
            )
            purchased_lbl = isp_txts['purchasedLabel']
            pad_obj, pad_node = obj_nodes['padlock']
            if pad_obj is None and pad_node is None:
                pad_obj, pad_node = isp_nodes['padlock']
            shop_obj, shop_node = obj_nodes.get('shopIcon', (None, None))
            if info_price and info_owned is not True and info_price not in merged_texts:
                merged_texts.append(info_price)
            if info_sale and info_sale not in merged_texts:
                merged_texts.append(info_sale)
            if purchased_lbl and purchased_lbl not in merged_texts:
                merged_texts.append(purchased_lbl)
            elif pad_obj is not None or pad_node is not None:
                locked_tok = _pick('잠김', 'Locked')
                if locked_tok not in merged_texts:
                    merged_texts.append(locked_tok)
            elif (shop_obj is not None or shop_node is not None) and not info_price and info_owned is not True:
                store_tok = _pick('상점 항목', 'Store item')
                if store_tok not in merged_texts:
                    merged_texts.append(store_tok)
            # Item description & details (InfoDisplayComponent + panel fields)
            isp_desc_parts: list[str] = []
            if info_obj is not None or info_node is not None:
                for dfld in ('descriptionText', 'miscInfoLabel', 'notificationLabelContainer'):
                    dt = info_txts.get(dfld)
                    if dt and dt not in merged_texts and dt not in isp_desc_parts:
                        isp_desc_parts.append(dt)
            for dfld in ('description', 'details'):
                dt = isp_txts[dfld]
                if dt and dt not in merged_texts and dt not in isp_desc_parts:
                    isp_desc_parts.append(dt)
            if isp_desc_parts:
                reading.description = _merge_desc(reading.description, isp_desc_parts)

    # 8. Row ItemRenderers (HSelectorItem, SliderItem, ButtonItem, SwatchItem, RandomiseHeaderItem, CollapsibleItem, HeaderItem)
    row_anc = _find_ancestor(ancestors[-5:], classes=_AVATAR_ROW_CLASSES)
    if row_anc is not None:
        row_node, row_cls = row_anc
        row_short = _short_class_name(row_cls)
        row_obj = _safe_from_display(graph, row_node)
        title_fld = 'label' if row_short == 'CollapsibleItem' else 'title'
        row_title = _read_ref_or_child_text(graph, row_obj, row_node, title_fld, cache, max_depth=3)
        if row_short == 'CollapsibleItem' and row_obj is not None:
            row_exp = _read_field_fast(graph, row_obj, '_expanded', 'boolean', cache)
            if row_exp is not None:
                extra_expanded = row_exp
        node_name_low = (node.get('name') or '').strip().lower()
        if row_short == 'RandomiseHeaderItem' and node_name_low == 'randomise':
            rand_tok = 'Randomise'
            merged_texts = [row_title, rand_tok] if row_title else [rand_tok]
        elif row_title:
            if not merged_texts or merged_texts[0].strip().lower() != row_title.strip().lower():
                merged_texts.insert(0, row_title)

    reading.texts, reading.toggled, reading.expanded = tuple(merged_texts), extra_toggled, extra_expanded
