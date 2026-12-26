"""Always-on 1-hop Cobra pool readers for non-ship game context (zero UI menus required).

Reads live verified Cobra component singletons directly via ``CobraPoolRegistry`` so
``DataFlowHub`` retains current star system, docked station metadata, commander name,
and ship archetype even while flying in cockpit with no Scaleform menu mounted.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import struct
from typing import Any

from elite_access.native_client import NativeReadError
from native.datastore_bridge import _is_plausible_user_ptr, _read_chunked
from native.menu_watch_probe import PacketAnchorChanged
from native.ship_state.constants import (
    _parse_system_name_token,
    _read_cobra_ref_string,
    _rethrow_if_packet_dead,
)
from native.ui_root import CobraComponentPoolSpec, CobraPoolRegistry


KNOWN_DATA_FLOW_POOLS_BY_BUILD: dict[str, tuple[CobraComponentPoolSpec, ...]] = {
    'ed5a8f8cd10f9a80d3bda5badd7ba1d4fcfc15996c8c7e018852cb170e264b63': (
        CobraComponentPoolSpec('CockpitServicesActivity', 0x6046520, vtable_rva=0x560C4C8),
        CobraComponentPoolSpec('StationComponent', 0x5FAB7C0, vtable_rva=0x5325670),
        CobraComponentPoolSpec('NonStationMissionsComponent', 0x5F8A150, vtable_rva=0x5263CD0),
        CobraComponentPoolSpec('StationMissionHub', 0x5FABC70, vtable_rva=0x5326AB8),
        CobraComponentPoolSpec('MissionProgressionComponent', 0x5F017E0, vtable_rva=0x525E2A8),
        CobraComponentPoolSpec('PlayerManager', 0x5F2D880, vtable_rva=0x52A0128),
    ),
    'acfbf3b2e497bb93390756dbb8c8e763982a22b14e790574a0f249bb1cbb18fd': (
        CobraComponentPoolSpec('CockpitServicesActivity', 0x610D4D0, vtable_rva=0x56C63F8),
        CobraComponentPoolSpec('StationComponent', 0x6071A50, vtable_rva=0x53D8090),
        CobraComponentPoolSpec('NonStationMissionsComponent', 0x6050240, vtable_rva=0x53159B0),
        CobraComponentPoolSpec('StationMissionHub', 0x6071F00, vtable_rva=0x53D9508),
        CobraComponentPoolSpec('MissionProgressionComponent', 0x5FC6E60, vtable_rva=0x530FEB0),
        CobraComponentPoolSpec('PlayerManager', 0x5FF2F40, vtable_rva=0x5352328),
    ),
    'ab682e9ac14c595729e260b7ee952b396672b0865a4a841f6782c51ed26d229e': (
        CobraComponentPoolSpec('CockpitServicesActivity', 0x610D4D0, vtable_rva=0x56C6668),
        CobraComponentPoolSpec('StationComponent', 0x6071A50, vtable_rva=0x53D82C0),
        CobraComponentPoolSpec('NonStationMissionsComponent', 0x6050240, vtable_rva=0x5315AB8),
        CobraComponentPoolSpec('StationMissionHub', 0x6071F00, vtable_rva=0x53D9738),
        CobraComponentPoolSpec('MissionProgressionComponent', 0x5FC6E60, vtable_rva=0x530FFB8),
        CobraComponentPoolSpec('PlayerManager', 0x5FF2F40, vtable_rva=0x5352488),
    ),
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': (
        CobraComponentPoolSpec('CockpitServicesActivity', 0x610D4D0, vtable_rva=0x56C6748),
        CobraComponentPoolSpec('StationComponent', 0x6071A60, vtable_rva=0x53D8370),
        CobraComponentPoolSpec('NonStationMissionsComponent', 0x6050250, vtable_rva=0x5315B28),
        CobraComponentPoolSpec('StationMissionHub', 0x6071F10, vtable_rva=0x53D97E8),
        CobraComponentPoolSpec('MissionProgressionComponent', 0x5FC6E60, vtable_rva=0x5310028),
        CobraComponentPoolSpec('PlayerManager', 0x5FF2F40, vtable_rva=0x53524E8),
    ),
}

# Verified 1-hop field offsets on build ed5a8f8c...
_CSA_STATION_NAME_OFF = 0x4D0
_CSA_SYSTEM_TOKEN_OFF = 0x4D8
_CSA_FACTION_OFF = 0x4E0
_CSA_GOV_TOKEN_OFF = 0x4E8
_CSA_ECON_TOKEN_OFF = 0x4F0
_CSA_STATION_TYPE_OFF = 0x508
_CSA_READ_SIZE = 0x520

# Where StationComponent keeps the station's name and type. Both moved by 0x20 in 4.5. On b1e9c86c the name was compared
# with recordings of five stations on 2026-12-26, and the game's code uses the same places on ab682e9a. A build that is not
# listed gets no name from here, because the name would be read as the type.
STATION_TEXT_OFFSETS_BY_BUILD: dict[str, tuple[int, int]] = {
    'ed5a8f8cd10f9a80d3bda5badd7ba1d4fcfc15996c8c7e018852cb170e264b63': (0x370, 0x390),
    'ab682e9ac14c595729e260b7ee952b396672b0865a4a841f6782c51ed26d229e': (0x390, 0x3B0),
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': (0x390, 0x3B0),
}

_NSMC_SYSTEM_OFF = 0x198
_NSMC_READ_SIZE = 0x1B0

_SMH_SYSTEM_OFF = 0x0F0
_SMH_READ_SIZE = 0x110

_MPC_STATION_ID_OFF = 0x188
_MPC_SHIP_SIG_OFF = 0x3B0
_MPC_READ_SIZE = 0x3D0

_PM_COMMANDER_OFF = 0x210
_PM_READ_SIZE = 0x230

_RE_STATION_ID = re.compile(r'^station:(\d+)$')
_RE_LOCAL_SHIP_SIG = re.compile(r'^localplayer_ship:([^:]+):([A-Za-z0-9_]+?)(?:-[^:]+)?:')
_RE_SIMPLE_GOV_ECON = re.compile(r'^\$(?:government|economy)_([A-Za-z0-9_]+);?$')
_RE_STATION_TYPE_TOK = re.compile(r'^\$([A-Za-z0-9_]+)_NAME;?$')


def parse_station_market_id(raw: str) -> int | None:
    if not raw:
        return None
    m = _RE_STATION_ID.match(raw.strip())
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def parse_localplayer_ship_signature(raw: str) -> tuple[str, str]:
    """Parse ``localplayer_ship:<CMDR>:<ship_type>-<mode>:<id>`` -> ``(cmdr, ship_type)``."""
    if not raw:
        return '', ''
    m = _RE_LOCAL_SHIP_SIG.match(raw.strip())
    if not m:
        return '', ''
    return m.group(1).strip(), m.group(2).strip()


def clean_named_token(raw: str) -> str:
    """Convert Frontier simple tokens like ``$government_Corporate;`` or ``$CORIOLIS_NAME;`` to labels."""
    txt = (raw or '').strip()
    if not txt:
        return ''
    m = _RE_SIMPLE_GOV_ECON.match(txt)
    if m:
        return m.group(1).strip()
    m = _RE_STATION_TYPE_TOK.match(txt)
    if m:
        return m.group(1).replace('_', ' ').title()
    if txt.startswith('$'):
        return ''
    return txt


@dataclass(frozen=True)
class NativeEntityContext:
    """Live always-on game context read directly from 1-hop Cobra component pools."""

    commander_name: str = ''
    star_system: str = ''
    station_name: str = ''
    station_type: str = ''
    station_faction: str = ''
    station_government: str = ''
    station_economy: str = ''
    station_market_id: int | None = None
    ship_type: str = ''
    active_pools: tuple[str, ...] = ()


class NativeEntityContextReader:
    """Batched 1-hop reader for always-on non-ship Cobra singletons inside an open watch packet."""

    def __init__(
        self,
        pools_by_build: dict[str, tuple[CobraComponentPoolSpec, ...]] | None = None,
    ) -> None:
        self._pools_by_build = (
            pools_by_build if pools_by_build is not None else KNOWN_DATA_FLOW_POOLS_BY_BUILD
        )
        self.pool_registry = CobraPoolRegistry(self._pools_by_build)

    def invalidate(self) -> None:
        self.pool_registry.invalidate()

    def read_in_packet(
        self,
        session,
        game: dict[str, Any],
        *,
        build_id: str,
    ) -> NativeEntityContext | None:
        """Read verified always-on Cobra singletons inside an ALREADY-OPEN packet."""
        specs_tuple = self._pools_by_build.get(build_id)
        if not specs_tuple:
            return None
        mb = getattr(session, 'module_base', None)
        if not isinstance(mb, int) or mb <= 0:
            return None
        spec_by_name = {sp.name: sp for sp in specs_tuple}
        active = self.pool_registry.resolve_active_components(session, game)
        if not active:
            return None

        def _read_comp(name: str, size: int) -> tuple[int, bytes] | None:
            inst = active.get(name)
            sp = spec_by_name.get(name)
            if not inst or sp is None:
                return None
            cached = self.pool_registry._slot_cache.get(name)
            slab = cached[0] if cached is not None else (inst - sp.instance_offset)
            owner_slot = mb + sp.pool_rva + sp.slab_offset
            span = (inst - slab) + size + 0x100
            try:
                buf = _read_chunked(session, inst, size, owner_slot, slab, span)
            except (NativeReadError, PacketAnchorChanged, ValueError) as exc:
                _rethrow_if_packet_dead(session, exc)
                return None
            return (inst, buf) if len(buf) >= size else None

        def _ref_str(inst: int, buf: bytes, off: int, max_len: int = 128) -> str:
            if off + 8 > len(buf):
                return ''
            ptr = struct.unpack_from('<Q', buf, off)[0]
            if not _is_plausible_user_ptr(ptr):
                return ''
            return _read_cobra_ref_string(session, inst + off, ptr, max_len=max_len)

        commander_name = ''
        star_system = ''
        station_name = ''
        station_type = ''
        station_faction = ''
        station_government = ''
        station_economy = ''
        station_market_id: int | None = None
        ship_type = ''

        # 1. CockpitServicesActivity -> station name, star system, faction/gov/econ/type
        csa = _read_comp('CockpitServicesActivity', _CSA_READ_SIZE)
        if csa is not None:
            inst, buf = csa
            station_name = _ref_str(inst, buf, _CSA_STATION_NAME_OFF, 96)
            star_system = _parse_system_name_token(_ref_str(inst, buf, _CSA_SYSTEM_TOKEN_OFF, 128))
            station_faction = _ref_str(inst, buf, _CSA_FACTION_OFF, 96)
            station_government = clean_named_token(_ref_str(inst, buf, _CSA_GOV_TOKEN_OFF, 64))
            station_economy = clean_named_token(_ref_str(inst, buf, _CSA_ECON_TOKEN_OFF, 64))
            station_type = clean_named_token(_ref_str(inst, buf, _CSA_STATION_TYPE_OFF, 64))

        # 2. StationComponent -> station name/type corroboration
        texts = STATION_TEXT_OFFSETS_BY_BUILD.get(build_id)
        if texts and (not station_name or not station_type):
            sc = _read_comp('StationComponent', max(texts) + 8)
            if sc is not None:
                inst, buf = sc
                if not station_name:
                    station_name = _ref_str(inst, buf, texts[0], 96)
                if not station_type:
                    station_type = clean_named_token(_ref_str(inst, buf, texts[1], 64))

        # 3. NonStationMissionsComponent & StationMissionHub -> star system fallback (works off-station)
        if not star_system:
            nsmc = _read_comp('NonStationMissionsComponent', _NSMC_READ_SIZE)
            if nsmc is not None:
                star_system = _parse_system_name_token(_ref_str(nsmc[0], nsmc[1], _NSMC_SYSTEM_OFF, 96))
        if not star_system:
            smh = _read_comp('StationMissionHub', _SMH_READ_SIZE)
            if smh is not None:
                star_system = _parse_system_name_token(_ref_str(smh[0], smh[1], _SMH_SYSTEM_OFF, 96))

        # 4. MissionProgressionComponent -> market id, commander name & ship type signature
        mpc = _read_comp('MissionProgressionComponent', _MPC_READ_SIZE)
        if mpc is not None:
            inst, buf = mpc
            station_market_id = parse_station_market_id(_ref_str(inst, buf, _MPC_STATION_ID_OFF, 64))
            cmdr_sig, ship_sig = parse_localplayer_ship_signature(_ref_str(inst, buf, _MPC_SHIP_SIG_OFF, 144))
            if cmdr_sig:
                commander_name = cmdr_sig
            if ship_sig:
                ship_type = ship_sig

        # 5. PlayerManager -> authoritative always-on commander name
        pm = _read_comp('PlayerManager', _PM_READ_SIZE)
        if pm is not None:
            pm_cmdr = _ref_str(pm[0], pm[1], _PM_COMMANDER_OFF, 96)
            if pm_cmdr:
                commander_name = pm_cmdr

        return NativeEntityContext(
            commander_name=commander_name,
            star_system=star_system,
            station_name=station_name,
            station_type=station_type,
            station_faction=station_faction,
            station_government=station_government,
            station_economy=station_economy,
            station_market_id=station_market_id,
            ship_type=ship_type,
            active_pools=tuple(sorted(active.keys())),
        )
