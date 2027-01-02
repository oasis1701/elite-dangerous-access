"""Typed read-only data models for the native DataFlowHub."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GameSessionView:
    """Live session and vehicle-context flags from DataStore /gameState."""

    is_online: bool = False
    is_supercruise: bool = False
    is_hyperspace: bool = False
    is_charging_fsd: bool = False
    is_fss: bool = False
    is_srv: bool = False
    is_fighter: bool = False
    is_shuttle: bool = False
    is_multicrew: bool = False
    is_training: bool = False
    is_tutorial_flow: bool = False
    is_cqc: bool = False
    has_carrier_access: bool = False
    is_carrier_owner: bool = False
    platform: str = ''


@dataclass(frozen=True)
class CommanderView:
    """Live commander identity, credits, ARX, merits, and legal status."""

    commander_name: str = ''
    credits: int | None = None
    arx: int | None = None
    merits: int | None = None
    legal_state: str | None = None
    avatar_icon: str = ''


@dataclass(frozen=True)
class RouteHop:
    """One star system hop along the plotted galaxy route."""

    star_system: str
    star_class: str = ''
    distance_ly: float | None = None
    system_address: int | None = None
    star_pos: tuple[float, float, float] | None = None


@dataclass(frozen=True)
class RouteEnd:
    """A station, settlement, carrier, planet or moon where the plotted route ends."""

    system_address: int
    name: str = ''  # empty when it is not known


@dataclass(frozen=True)
class LocationRouteView:
    """Live location, station, nav-target destination, and plotted route hops."""

    star_system: str = ''
    body_name: str = ''
    station_name: str = ''
    station_type: str = ''
    station_faction: str = ''
    station_government: str = ''
    station_economy: str = ''
    station_market_id: int | None = None
    destination_name: str = ''
    destination_system: str = ''
    destination_body_id: int | None = None
    route_hops: tuple[RouteHop, ...] = ()
    route_remaining_jumps: int = 0
    route_end: RouteEnd | None = None  # None when the route ends at the system itself

    @property
    def route_destination(self) -> str:
        if self.route_hops:
            return self.route_hops[-1].star_system
        return ''


@dataclass(frozen=True)
class CargoItemView:
    """One commodity entry in the commander's live cargo hold."""

    name: str
    localised_name: str = ''
    count: int = 0
    stolen: int = 0

    @property
    def display_name(self) -> str:
        return self.localised_name or self.name


@dataclass(frozen=True)
class ModuleItemView:
    """One fitted module entry from DataStore /Spaceship/Modules."""

    slot: str
    item: str
    localised_name: str = ''
    health_pct: float | None = None
    power: float | None = None
    priority: int | None = None
    on: bool = True

    @property
    def display_name(self) -> str:
        return self.localised_name or self.item


@dataclass(frozen=True)
class InventoryModulesView:
    """Live cargo inventory, cargo bay summary, and fitted ship modules."""

    cargo_items: tuple[CargoItemView, ...] = ()
    cargo_used: int = 0
    cargo_capacity: int | None = None
    cargo_mass_t: float = 0.0
    modules: tuple[ModuleItemView, ...] = ()
    ship_type: str = ''
    ship_name: str = ''
    ship_ident: str = ''
    cargo_reads_failed: int = 0  # how many times in a row the list of the cargo could not be read


@dataclass(frozen=True)
class MissionItemView:
    """One mission entry from DataStore /MissionBoard."""

    mission_id: str
    name: str
    faction: str = ''
    destination_system: str = ''
    destination_station: str = ''
    reward: int | None = None
    completed: bool = False


@dataclass(frozen=True)
class MissionsView:
    """Live active and completed mission lists."""

    active: tuple[MissionItemView, ...] = ()
    completed: tuple[MissionItemView, ...] = ()

    @property
    def active_count(self) -> int:
        return len(self.active)

    @property
    def completed_count(self) -> int:
        return len(self.completed)


@dataclass(frozen=True)
class CommsNotificationsView:
    """Live ship-computer messages, starport news, and server notices."""

    recent_messages: tuple[str, ...] = ()
    new_messages: tuple[str, ...] = ()
    server_status_message: str = ''
    starport_news: tuple[str, ...] = ()


@dataclass(frozen=True)
class GalaxyMapCameraView:
    """Where the Galaxy Map's camera looks, and the systems under its centre and picked."""

    yaw_deg: float = 0.0
    zoom: float = 0.0
    pivot_pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    hovered_system_address: int | None = None
    selected_system_address: int | None = None


@dataclass(frozen=True)
class GalaxyMapStarView:
    """One star system of the Galaxy Map with 3-tier native name resolution."""

    system_address: int
    star_system: str
    star_class: str = ''
    star_pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    name_source: str = 'unknown'


@dataclass(frozen=True)
class GalaxyMapSnapshot:
    """The Galaxy Map's camera with the stars around a place, the ship's system, and the systems that were asked for, hovered or picked."""

    captured_mono: float = 0.0
    build_id: str = ''
    camera: GalaxyMapCameraView = GalaxyMapCameraView()
    ship_system: int | None = None  # the address of the system the ship is in
    around: tuple[float, float, float] | None = None
    stars: tuple[GalaxyMapStarView, ...] = ()
    all_loaded: bool = False  # whether the game had loaded all of the space that was asked for
    systems: tuple[GalaxyMapStarView, ...] = ()


@dataclass(frozen=True)
class MapPlace:
    """One place on the System Map, with what belongs to it and what stands on its ground."""

    key: int  # stays the same while the map is open
    # star, centre, planet, moon, belt, station, installation, megaship, titan, colony_ship, construction, slot, carrier, squadron, carriers or
    # squadrons, on the ground port, settlement or depot, and unknown
    kind: str
    name: str | None = None
    x: float = 0.0
    y: float = 0.0
    number: int = 0  # the system's number with the body's number from bit 55 on. Carriers and the ground have that of their planet
    count: int = 0  # how many carriers a group has
    children: tuple[MapPlace, ...] = ()
    ground: tuple[MapPlace, ...] = ()
    inside: tuple[MapPlace, ...] = ()  # the carriers of a group, which the map draws as one
    face: tuple[float, float] | None = None  # on the ground: how far east and north on the globe, in radians, as the view around the planet turns
    type: str = ''  # the game's type of an unknown place, for the log


@dataclass(frozen=True)
class SystemMapSnapshot:
    """The open System Map."""

    captured_mono: float
    system: int
    name: str
    top: MapPlace | None  # None while the map loads
    pointer: tuple[float, float]
    under: int = 0  # the key of the place under the pointer
    view: str = 'map'  # or orrery, where the places are drawn as they are in space. There is no pointer to move then
    opened: int = 0  # the key of the place whose card is open
    destination: int = 0  # the number of the body or station where the ship's route ends
    destination_record: int = 0  # the number of the station, settlement or carrier there, 0 for a star or planet
    destination_name: str | None = None  # its name
    around: int = 0  # the key of the planet that the view turns around after zooming in. The keys then turn the view and move no pointer
    face: tuple[float, float] = (0.0, 0.0)  # where the view stands around it, east and north. The game picks what is within 8 degrees
    ship_system: int = 0  # the number of the system the ship is in
    cut: bool = False  # there were more places than the reader takes
    loading: bool = False  # the map is open and has no places yet


@dataclass(frozen=True)
class DataFlowEvent:
    """Deterministic native state-delta event emitted by DataFlowHub without Journal files."""

    kind: str
    domain: str
    payload: dict[str, Any]
    observed_mono: float


@dataclass(frozen=True)
class DataFlowSnapshot:
    """Unified read-only snapshot of all non-ship game data domains."""

    captured_mono: float = 0.0
    generation: int = 0
    build_id: str = ''
    source_roots: tuple[str, ...] = ()
    entity_pools: tuple[str, ...] = ()
    etds_subsystem_count: int = 0
    session: GameSessionView = GameSessionView()
    commander: CommanderView = CommanderView()
    location_route: LocationRouteView = LocationRouteView()
    inventory_modules: InventoryModulesView = InventoryModulesView()
    missions: MissionsView = MissionsView()
    comms: CommsNotificationsView = CommsNotificationsView()

    def query(self, domain: str) -> Any:
        """Query a single data domain view (or ``'all'`` for the full snapshot)."""
        key = str(domain or '').strip().lower()
        mapping: dict[str, Any] = {
            'all': self,
            'session': self.session,
            'commander': self.commander,
            'location_route': self.location_route,
            'location': self.location_route,
            'route': self.location_route,
            'inventory_modules': self.inventory_modules,
            'cargo': self.inventory_modules,
            'modules': self.inventory_modules,
            'missions': self.missions,
            'comms': self.comms,
        }
        return mapping.get(key)

    def to_cargo_dict(self) -> dict[str, Any]:
        """Project live cargo into the companion-compatible dict schema (zero disk reads)."""
        inv = self.inventory_modules
        items = [
            {
                'Name': item.name,
                'Name_Localised': item.display_name,
                'Count': item.count,
                'Stolen': item.stolen,
            }
            for item in inv.cargo_items
            if item.count > 0
        ]
        count = inv.cargo_used if inv.cargo_used > 0 else sum(item.count for item in inv.cargo_items)
        return {
            'event': 'Cargo',
            'Vessel': 'Ship',
            'Count': int(count),
            'Inventory': items,
            # One or two missed readings keep the list from before (our own choice).
            'ListUnread': inv.cargo_reads_failed >= 3 or bool(inv.cargo_reads_failed and not items),
        }

    def to_nav_route_dict(self) -> dict[str, Any]:
        """Project live plotted route into the companion-compatible dict schema (zero disk reads)."""
        hops = []
        for hop in self.location_route.route_hops:
            entry: dict[str, Any] = {'StarSystem': hop.star_system}
            if hop.system_address is not None:
                entry['SystemAddress'] = hop.system_address
            if hop.star_pos is not None:
                entry['StarPos'] = [hop.star_pos[0], hop.star_pos[1], hop.star_pos[2]]
            if hop.star_class:
                entry['StarClass'] = hop.star_class
            if hop.distance_ly is not None:
                entry['Distance'] = hop.distance_ly
            hops.append(entry)
        end = self.location_route.route_end
        return {
            'event': 'NavRoute',
            'Route': hops,
            **({'End': {'SystemAddress': end.system_address, 'Name': end.name}} if end is not None else {}),
        }

    def to_modules_info_dict(self) -> dict[str, Any]:
        """Project live fitted modules into the companion-compatible dict schema (zero disk reads)."""
        mods = []
        for mod in self.inventory_modules.modules:
            entry: dict[str, Any] = {
                'Slot': mod.slot,
                'Item': mod.item,
                'Item_Localised': mod.display_name,
                'On': mod.on,
            }
            if mod.power is not None:
                entry['Power'] = mod.power
            if mod.priority is not None:
                entry['Priority'] = mod.priority
            if mod.health_pct is not None:
                entry['Health'] = round(max(0.0, min(100.0, mod.health_pct)) / 100.0, 4)
            mods.append(entry)
        return {
            'event': 'ModuleInfo',
            'Modules': mods,
        }
