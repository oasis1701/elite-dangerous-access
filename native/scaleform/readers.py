"""Which readers belong to which screen.

A reading goes through these lists from top to bottom. ``FIRST_TEXTS`` collects the texts of the item by its kind. ``ROWS`` and
``SCREENS`` know the item or its screen, and ``SHARED`` in ``screens/fallbacks.py`` fills what is still missing on any screen.
``LAST`` words the result, or reads the page around the item by its blocks (``blocks.py``). ``STATES`` corrects the states, once the item's own fields have been read.

To read a new screen, add its page to ``blocks.py``. If something about it is special, write a reader for that (see ``reading.py``)
and add it here.
"""
from __future__ import annotations

from native.scaleform.blocks import module_row, page_around, system_faction
from native.scaleform.dom import _TABULAR_CONTAINER_CLASSES, _collect_named_texts, _collect_structured_texts
from native.scaleform.focus_format import _order_and_clean_texts
from native.scaleform.labels import _STEPPER_CLASSES
from native.scaleform.reading import Focus, Reader, Reading
from native.scaleform.screens.avatar_commander import (
    _AVATAR_EDITOR_ROOTS, _COMMANDER_CREATION_ROOTS, avatar_editor, commander_creation,
)
from native.scaleform.screens.boarding import boarding
from native.scaleform.screens.cockpit_panels import help_popup, internal_panel, landing_popup, refinery_item
from native.scaleform.screens.codex_discoveries import discoveries
from native.scaleform.screens.codex_reading import codex_open, codex_page
from native.scaleform.screens.contact_pages import contact_page
from native.scaleform.screens.death_rebuy import death_insurance
from native.scaleform.screens.engineers import engineers
from native.scaleform.screens.fallbacks import SHARED
from native.scaleform.screens.map_card import map_card
from native.scaleform.screens.map_ui import map_drawer, map_screen
from native.scaleform.screens.market import market
from native.scaleform.screens.mission_board import mission_board
from native.scaleform.screens.missions_and_codex import codex_sections, livery, mission_category, mission_context
from native.scaleform.screens.navigation import contact, navigation_row
from native.scaleform.screens.new_commander import _NEW_COMMANDER_WIZARD_ROOTS, new_commander
from native.scaleform.screens.options_controls import options
from native.scaleform.screens.outfitting_rows import OUTFITTING_ROWS, outfitting, outfitting_wording
from native.scaleform.screens.ship_shop import ship_shop
from native.scaleform.screens.station_header import station_header
from native.scaleform.screens.station_services import (
    ship_shop_context, station_contact, station_contacts_window, station_menu, station_unavailable,
)
from native.scaleform.screens.synthesis import synthesis
from native.scaleform.screens.text_input import text_input
from native.scaleform.screens.widgets import _SLIDER_CLASSES, _read_numeric_stepper_texts, _read_slider_texts


def plain_texts(focus: Focus, reading: Reading) -> None:
    reading.texts, reading.description = _order_and_clean_texts(_collect_named_texts(focus.graph, focus.node, max_nodes=48))


def table_texts(focus: Focus, reading: Reading) -> None:
    reading.texts, reading.description = _collect_structured_texts(focus.graph, focus.node, max_nodes=160)


def stepper(focus: Focus, reading: Reading) -> None:
    reading.texts = _read_numeric_stepper_texts(focus.graph, focus.node, focus.obj, focus.cache)
    if not reading.texts:
        plain_texts(focus, reading)


def slider(focus: Focus, reading: Reading) -> None:
    reading.texts = _read_slider_texts(focus.graph, focus.node, focus.obj, focus.ancestors, focus.cache)
    if not reading.texts:
        plain_texts(focus, reading)


# By the class of the item. The first list that has it counts.
FIRST_TEXTS: dict[str, Reader] = {
    **dict.fromkeys(_TABULAR_CONTAINER_CLASSES, table_texts),
    **dict.fromkeys(_SLIDER_CLASSES, slider),
    **dict.fromkeys(_STEPPER_CLASSES, stepper),
    'MissionCategoryItem': mission_category,
}
ROWS: dict[str, Reader] = {
    **OUTFITTING_ROWS, 'SystemFaction': system_faction, **dict.fromkeys(('RefineryBin', 'RefineryButton'), refinery_item),
}

# By the class of the screen, in the order they run.
SCREENS: dict[str | None, tuple[Reader, ...]] = {
    **dict.fromkeys(_COMMANDER_CREATION_ROOTS, (commander_creation,)),
    **dict.fromkeys(_NEW_COMMANDER_WIZARD_ROOTS, (new_commander, commander_creation)),
    **dict.fromkeys(_AVATAR_EDITOR_ROOTS, (avatar_editor,)),
    'CockpitInternalPanelApp': (internal_panel, synthesis),
    'CodexApp': (codex_sections, codex_page, discoveries),
    'CommanderLogApp': (engineers,),
    'DeathInsuranceMenu2App': (death_insurance,),
    'HelpPopupApp': (help_popup,),
    'HumanoidBoardingPanelApp': (boarding,),
    'LandingPopupApp': (landing_popup,),
    'LiveryApp': (livery,),
    'MapUIApp': (map_screen, map_card),
    'MissionBoardApp': (mission_context, mission_board),
    'OptionScreen2App': (options,),
    'Outfitting3App': (outfitting,),
    'ShipShop2App': (ship_shop_context, ship_shop),
    'StationContactApp': (station_contact, contact_page),
    'StationMenu2App': (station_contacts_window, station_menu),
    'TradeCargoMenu2App': (market,),
}
LAST: dict[str | None, tuple[Reader, ...]] = {
    **dict.fromkeys(('CockpitInternalPanelApp', 'CodexApp'), (page_around,)),
    'Outfitting3App': (outfitting_wording,),
    'StationMenu2App': (station_header,),
}
LAST_ROWS: dict[str, Reader] = {
    'LocationRow': navigation_row, **dict.fromkeys(('TargetListRow', 'TargetDemandButton'), contact),
    **dict.fromkeys(('PowerListRow', 'PowerListPriority'), module_row),
}
STATES: dict[str | None, tuple[Reader, ...]] = {'MapUIApp': (map_drawer,), 'StationMenu2App': (station_unavailable,)}


def readers_for(focus: Focus, reading: Reading) -> tuple[Reader, ...]:
    """All readers for this item in their order, up to the states."""
    first = text_input if reading.is_text_input else FIRST_TEXTS.get(focus.short_cls, plain_texts)
    row, last_row = ROWS.get(focus.short_cls), LAST_ROWS.get(focus.short_cls)
    return (first, *((row,) if row else ()), *SCREENS.get(focus.root_class, ()), *SHARED, *LAST.get(focus.root_class, ()),
            *((last_row,) if last_row else ()))


def state_readers_for(focus: Focus) -> tuple[Reader, ...]:
    return (*STATES.get(focus.root_class, ()), codex_open)
