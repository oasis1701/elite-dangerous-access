"""OptionScreen2App keybinding slot classification, row labels, and context reader."""
from __future__ import annotations

from elite_access.native_client import NativeReadError
from native.menu_discovery import DiscoveryPacket
from native.menu_watch_probe import PacketAnchorChanged
from native.scaleform._i18n import _pick
from native.scaleform.dom import (
    _display_node_for_ref,
    _find_ancestor,
    _merge_desc,
    _read_node_first_text,
    _read_ref_or_child_node,
    _read_ref_or_child_text,
    _read_text_ref,
    _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_dynamic_object_strings, _read_reference_fast, _safe_short_class_name
from native.scaleform.models import UIReadAborted, UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens.widgets import _SLIDER_CLASSES, _is_non_interactive_chrome


_OPTION_KEYBIND_BUTTON_CLASSES = frozenset({
    'MenuListButton',
    'Button',
    'KeyBindingButton',
    'BindingButton',
})
_OPTION_NON_KEYBIND_HINTS = (
    'slider', 'mute', 'toggle', 'check', 'radio', 'combo', 'drop', 'stepper', 'volume', 'audio',
)
_OPTION_LAYOUT_WRAPPER_CLASSES = frozenset({
    '', 'Box', 'HBox', 'VBox', 'HSqueezePane', 'VSqueezePane', 'Container', 'Sprite', 'MovieClip',
})
_OPTION_MUTE_TOKENS = frozenset({'muted', 'unmuted'})


def _collect_option_keybind_buttons(
    graph: DiscoveryPacket,
    slot_node: dict,
    cache: UISessionCache | None,
    *,
    depth: int = 0,
) -> list[dict] | None:
    """Recursively collect keybind button nodes under OptionItemRenderer.valuesContainer.

    Returns a list of keybind button (or wrapper) nodes, or ``None`` if any non-keybind
    interactive control (slider, combo, mute/toggle, stepper, etc.) is encountered.
    Handles both flat ``valuesContainer -> [Button0, Button1]`` and live Scaleform
    ``valuesContainer (HSqueezePane) -> Box -> Sprite (_content) -> [MenuListButton0, MenuListButton1]``
    where built-in Flash ``Sprite``/``MovieClip`` nodes raise ``ValueError`` on custom-traits lookup.
    """
    name_l = (slot_node.get('name') or '').lower()
    if any(h in name_l for h in _OPTION_NON_KEYBIND_HINTS):
        return None
    slot_obj = _safe_from_display(graph, slot_node)
    slot_cls = _safe_short_class_name(graph, slot_obj, cache)
    cls_l = slot_cls.lower()
    if slot_cls in _SLIDER_CLASSES or any(h in cls_l for h in _OPTION_NON_KEYBIND_HINTS):
        return None
    if slot_cls in _OPTION_KEYBIND_BUTTON_CLASSES:
        return [slot_node]
    if slot_cls in _OPTION_LAYOUT_WRAPPER_CLASSES and depth < 3 and slot_node.get('kind') == 'container':
        try:
            sub_kids = [
                ch for ch in graph.menu.children(slot_node)[:8]
                if ch.get('kind') == 'container' and ch.get('own_visible') is not False
            ]
        except (NativeReadError, UIReadAborted, PacketAnchorChanged):
            raise
        except Exception:
            sub_kids = []
        found: list[dict] = []
        for sub in sub_kids:
            sub_btns = _collect_option_keybind_buttons(graph, sub, cache, depth=depth + 1)
            if sub_btns is None:
                return None
            found.extend(sub_btns)
        return found
    if slot_cls.endswith('Skin') or _is_non_interactive_chrome(slot_cls):
        return []
    return None


def _option_keybind_slots(
    graph: DiscoveryPacket,
    node: dict,
    short_cls: str,
    vc_kids: list[dict],
    merged: list[str],
    cache: UISessionCache | None,
) -> list[dict] | None:
    """Return the [Primary, Secondary] slot nodes only for genuine Controls key-binding rows."""
    if short_cls not in _OPTION_KEYBIND_BUTTON_CLASSES:
        return None
    node_name_l = (node.get('name') or '').lower()
    if any(h in node_name_l for h in _OPTION_NON_KEYBIND_HINTS):
        return None
    if any(t.strip().lower() in _OPTION_MUTE_TOKENS for t in merged):
        return None
    keybind_slots: list[dict] = []
    for ch in vc_kids:
        btns = _collect_option_keybind_buttons(graph, ch, cache)
        if btns is None:
            return None
        keybind_slots.extend(btns)
    if len(keybind_slots) != 2:
        return None
    return keybind_slots


def _read_option_row_label(
    graph: DiscoveryPacket,
    oir_obj: dict | None,
    oir_node: dict | None,
    vc_node: dict | None,
    cache: UISessionCache | None,
) -> str | None:
    """Read the setting title from an OptionItemRenderer via its AS3 skin, label child, or non-value text."""
    # 1. Verified AS3 skin chain: OptionItemRenderer._skin -> label -> _skin -> textField.
    if oir_obj is not None:
        oir_skin = _read_reference_fast(graph, oir_obj, '_skin', cache)
        if oir_skin is not None and oir_skin.get('own_visible') is not False:
            lbl_obj = _read_reference_fast(graph, oir_skin, 'label', cache)
            if lbl_obj is not None and lbl_obj.get('own_visible') is not False:
                lbl_skin = _read_reference_fast(graph, lbl_obj, '_skin', cache)
                if lbl_skin is not None and lbl_skin.get('own_visible') is not False:
                    txt = _read_text_ref(graph, lbl_skin, 'textField', cache)
                    if txt:
                        return txt
                txt = _read_text_ref(graph, lbl_obj, 'textField', cache)
                if txt:
                    return txt
                lbl_node = _display_node_for_ref(graph, lbl_obj)
                if lbl_node is not None:
                    txt = _read_node_first_text(graph, lbl_node, max_nodes=16)
                    if txt:
                        return txt
            txt = _read_text_ref(graph, oir_skin, 'label', cache)
            if txt:
                return txt

    # 2. Direct label / labelContainer lookup on OptionItemRenderer.
    row_lbl = _read_ref_or_child_text(graph, oir_obj, oir_node, 'label', cache, max_depth=4)
    if row_lbl:
        return row_lbl
    row_lbl = _read_ref_or_child_text(graph, oir_obj, oir_node, 'labelContainer', cache, max_depth=4)
    if row_lbl:
        return row_lbl

    # 3. Fallback: first visible text inside OptionItemRenderer outside valuesContainer.
    if oir_node is not None and oir_node.get('kind') == 'container':
        vc_addr = vc_node['address'] if vc_node is not None else None
        queue: list[tuple[dict, int]] = [(oir_node, 0)]
        seen: set[int] = set()
        while queue and len(seen) < 32:
            cur, depth = queue.pop(0)
            addr = cur['address']
            if addr in seen or cur.get('own_visible') is False:
                continue
            if addr != oir_node['address'] and (addr == vc_addr or cur.get('name') == 'valuesContainer'):
                continue
            seen.add(addr)
            if cur.get('kind') == 'text':
                try:
                    cand = _clean_text_token(graph.menu.text(cur))
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    cand = None
                if cand and len(cand) > 1 and cand.lower() not in _OPTION_MUTE_TOKENS:
                    return cand
            elif depth < 5 and cur.get('kind') == 'container':
                try:
                    for ch in graph.menu.children(cur)[:16]:
                        if ch['address'] not in seen:
                            queue.append((ch, depth + 1))
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    pass
    return None


def options(focus: Focus, reading: Reading) -> None:
    """Extract OptionScreen2App Content.dialogBox and OptionItemRenderer row label + slot + right pane."""
    graph, node, short_cls, ancestors, cache = focus.graph, focus.node, focus.short_cls, focus.ancestors, focus.cache
    # 1. Content.dialogBox keybinding capture / confirm modal
    db = _find_ancestor(ancestors, classes=('DialogBox',), names=('dialogBox',))
    if db is not None:
        db_node, _ = db
        db_obj = _safe_from_display(graph, db_node)
        dtitle = _read_ref_or_child_text(graph, db_obj, db_node, 'title', cache, max_depth=4)
        dbody = _read_ref_or_child_text(graph, db_obj, db_node, 'dialog', cache, max_depth=4)
        if dtitle:
            reading.popup_label = dtitle
        dparts: list[str] = []
        if dtitle and dtitle not in reading.texts and dtitle != reading.popup_label:
            dparts.append(dtitle)
        if dbody and dbody not in reading.texts:
            dparts.append(dbody)
        if not reading.texts and dparts:
            reading.texts = tuple(dparts)
            return
        reading.description = _merge_desc(reading.description, dparts)
        return

    # 2. OptionItemRenderer row label + Primary/Secondary slot + Content right pane
    oir = _find_ancestor(ancestors, classes=('OptionItemRenderer',))
    if oir is not None or short_cls == 'OptionItemRenderer':
        oir_node = oir[0] if oir is not None else node
        oir_obj = _safe_from_display(graph, oir_node)
        # A row with a plus sign opens with the game's "UI Nested Toggle" key. Its slider stays short, because each step is said.
        if short_cls not in _SLIDER_CLASSES:
            row = _read_dynamic_object_strings(graph, oir_obj, '_data', ('canExpand', 'expanded'), cache, scalars=True)
            if row.get('canExpand') is True:
                reading.expanded = row.get('expanded')
        merged = list(reading.texts)
        row_lbl: str | None = None
        if oir is not None:
            oir_idx = next(
                (i for i in range(len(ancestors) - 1, -1, -1) if ancestors[i][0]['address'] == oir_node['address']),
                -1,
            )
            sub_ancestors = ancestors[oir_idx + 1:] if oir_idx >= 0 else ancestors
            vc = _find_ancestor(sub_ancestors, names=('valuesContainer',))
            if vc is None:
                vc = _find_ancestor(sub_ancestors, classes=('HSqueezePane',))
            vc_node = vc[0] if vc is not None else None
            row_lbl = _read_option_row_label(graph, oir_obj, oir_node, vc_node, cache)
            # Determine Primary vs Secondary binding slot ONLY for genuine Controls key-binding rows.
            if vc_node is not None:
                try:
                    vc_kids = [
                        ch for ch in graph.menu.children(vc_node)[:8]
                        if ch.get('kind') == 'container' and ch.get('own_visible') is not False
                    ]
                except (NativeReadError, UIReadAborted, PacketAnchorChanged):
                    raise
                except Exception:
                    vc_kids = []
                keybind_slots = _option_keybind_slots(graph, node, short_cls, vc_kids, merged, cache)
                if keybind_slots is not None:
                    anc_addrs = {a[0]['address'] for a in ancestors} | {node['address']}
                    slot_idx: int | None = None
                    for idx, ch in enumerate(keybind_slots):
                        if ch['address'] in anc_addrs:
                            slot_idx = idx
                            break
                    if slot_idx == 0:
                        slot_tag = 'Primary'
                    elif slot_idx == 1:
                        slot_tag = 'Secondary'
                    else:
                        slot_tag = None
                    if not merged:
                        merged.append(_pick('미지정', 'Unbound'))
                    if slot_tag and slot_tag not in merged:
                        merged.insert(0, slot_tag)
            if row_lbl and row_lbl.casefold() not in {m.casefold() for m in merged}:
                merged.insert(0, row_lbl)

        # Peek OptionScreen2App Content right pane (descriptionHeading/description/bindingHeading/bindingLabel/warning/controlTooltip)
        content = _find_ancestor(ancestors, classes=('Content',))
        if content is None and ancestors:
            content = ancestors[0]
        if content is not None:
            c_node, _ = content
            c_obj = _safe_from_display(graph, c_node)
            rparts: list[str] = []
            for fld in ('descriptionHeading', 'description', 'bindingHeading', 'bindingLabel', 'warning', 'controlTooltip'):
                if fld == 'warning':
                    wc_obj, wc_node = _read_ref_or_child_node(graph, c_obj, c_node, 'warningContainer', cache, max_depth=2)
                    if wc_obj is None and wc_node is None:
                        wt = _read_ref_or_child_text(graph, c_obj, c_node, 'warning', cache, max_depth=2)
                    else:
                        wt = _read_ref_or_child_text(graph, wc_obj, wc_node, 'warning', cache, max_depth=2)
                else:
                    wt = _read_ref_or_child_text(graph, c_obj, c_node, fld, cache, max_depth=2)
                if not wt:
                    continue
                if fld == 'descriptionHeading' and oir is not None and not row_lbl:
                    row_lbl = wt
                    if wt.casefold() not in {m.casefold() for m in merged}:
                        merged.insert(0, wt)
                    continue
                wt_cf = wt.casefold()
                if wt_cf not in {m.casefold() for m in merged} and wt_cf not in {r.casefold() for r in rparts}:
                    rparts.append(wt)
            reading.description = _merge_desc(reading.description, rparts)
        reading.texts = tuple(merged)
        return
