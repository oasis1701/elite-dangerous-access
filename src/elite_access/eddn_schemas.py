"""Schema constants and fail-closed sanitizers for EDCD/EDDN payloads.

Implements privacy-first scrubbing for official EDCD/EDDN schemas:
- ``https://eddn.edcd.io/schemas/journal/1``
- ``https://eddn.edcd.io/schemas/commodity/3``
- ``https://eddn.edcd.io/schemas/outfitting/2``
- ``https://eddn.edcd.io/schemas/shipyard/2``
"""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import math
import re
from typing import Any


EDDN_GATEWAY_URL = 'https://eddn.edcd.io:4430/upload/'
EDDN_SOFTWARE_NAME = 'EliteDangerousAccess'
# EDDN asks for a new version whenever what we send changes. 'fork' keeps it apart from upstream's.
EDDN_SOFTWARE_VERSION = '1.0.0-beta.5+fork.1'

SCHEMA_JOURNAL_V1 = 'https://eddn.edcd.io/schemas/journal/1'
SCHEMA_COMMODITY_V3 = 'https://eddn.edcd.io/schemas/commodity/3'
SCHEMA_OUTFITTING_V2 = 'https://eddn.edcd.io/schemas/outfitting/2'
SCHEMA_SHIPYARD_V2 = 'https://eddn.edcd.io/schemas/shipyard/2'

# High-value system/station/body Journal events accepted by journal/1.
ALLOWED_JOURNAL_EVENTS: frozenset[str] = frozenset({
    'Docked',
    'FSDJump',
    'Location',
    'CarrierJump',
    'Scan',
    'SAASignalsFound',
})

# Top-level keys explicitly disallowed by EDCD journal-v1.0.json or carrying personal state.
DISALLOWED_JOURNAL_KEYS: frozenset[str] = frozenset({
    'ActiveFine',
    'CockpitBreach',
    'BoostUsed',
    'FuelLevel',
    'FuelUsed',
    'JumpDist',
    'Latitude',
    'Longitude',
    'Wanted',
    'IsNewEntry',
    'NewTraitsDiscovered',
    'Traits',
    'VoucherAmount',
    'Commander',
    'FID',
    'SquadronName',
    'Taxi',
    'Multicrew',
    'OnFoot',
})

# Keys explicitly disallowed inside Factions[] by EDCD journal-v1.0.json.
DISALLOWED_FACTION_KEYS: frozenset[str] = frozenset({
    'HappiestSystem',
    'HomeSystem',
    'MyReputation',
    'SquadronFaction',
})

_COMMODITY_NAME_RE = re.compile(r'^\$(.+?)_name;$', re.IGNORECASE)
_OUTFITTING_MODULE_RE = re.compile(r'(^Hpt_|^hpt_|^Int_|^int_|_Armour_|_armour_)')
_OUTFITTING_ALLOWED_SKUS: frozenset[str] = frozenset({
    '',
    'ELITE_HORIZONS_V_PLANETARY_LANDINGS',
})
_NON_LIVE_VERSION_RE = re.compile(r'(?:beta|alpha|test|legacy)', re.IGNORECASE)


def anonymize_uploader_id(raw_identity: str | None) -> str:
    """Return a deterministic, irreversible SHA-256 hex uploader ID (never raw Commander name)."""
    clean = str(raw_identity or '').strip()
    if not clean:
        return ''
    digest = hashlib.sha256(f'eda-eddn-v1:{clean}'.encode('utf-8')).hexdigest()
    return digest[:32]


def is_live_game_version(gameversion: str | None) -> bool:
    """True only for Elite Dangerous Live 4.x builds (rejects Legacy 3.x and beta/test builds)."""
    if not isinstance(gameversion, str) or not gameversion.strip():
        return False
    text = gameversion.strip()
    if _NON_LIVE_VERSION_RE.search(text):
        return False
    return text.startswith('4.')


def normalize_commodity_name(raw_name: Any) -> str:
    """Convert Journal Market.json commodity symbol (e.g. ``$Gold_Name;``) into EDDN symbolic name."""
    if not isinstance(raw_name, str):
        return ''
    clean = raw_name.strip()
    if not clean:
        return ''
    match = _COMMODITY_NAME_RE.match(clean)
    if match:
        clean = match.group(1)
    return clean.strip().lower()


def is_finite_star_pos(value: Any) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return False
    for coord in value:
        if isinstance(coord, bool) or not isinstance(coord, (int, float)):
            return False
        if not math.isfinite(float(coord)):
            return False
    return True


def _strip_localised_recursive(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if not isinstance(k, str):
                continue
            if k.endswith('_Localised'):
                continue
            cleaned[k] = _strip_localised_recursive(v)
        return cleaned
    if isinstance(obj, list):
        return [_strip_localised_recursive(item) for item in obj]
    return obj


def sanitize_journal_message(
    event_payload: Mapping[str, Any],
    *,
    star_system: str | None,
    star_pos: list[float] | None,
    system_address: int | None,
    horizons: bool | None,
    odyssey: bool | None,
) -> dict[str, Any] | None:
    """Build a schema-compliant EDDN ``journal/1`` message or return ``None`` if incomplete."""
    ev_name = event_payload.get('event')
    if ev_name not in ALLOWED_JOURNAL_EVENTS:
        return None
    ts = event_payload.get('timestamp')
    if not isinstance(ts, str) or not ts.strip():
        return None

    msg = _strip_localised_recursive(event_payload)
    if not isinstance(msg, dict):
        return None
    for bad_key in DISALLOWED_JOURNAL_KEYS:
        msg.pop(bad_key, None)

    factions = msg.get('Factions')
    if isinstance(factions, list):
        cleaned_factions = []
        for fac in factions:
            if not isinstance(fac, dict):
                continue
            fac_clean = {k: v for k, v in fac.items() if k not in DISALLOWED_FACTION_KEYS}
            cleaned_factions.append(fac_clean)
        msg['Factions'] = cleaned_factions

    # Docked, Scan and SAASignalsFound lack a part of the place. Fill it in from where the ship is, but only
    # when the parts they do have name the same system. EDDN requires this check.
    name, spos, addr = msg.get('StarSystem'), msg.get('StarPos'), msg.get('SystemAddress')
    has_name = isinstance(name, str) and bool(name.strip())
    has_pos = is_finite_star_pos(spos)
    has_addr = isinstance(addr, int) and not isinstance(addr, bool)
    if not (has_name and has_pos and has_addr):
        if star_system is None or star_pos is None or system_address is None:
            return None
        if (has_name and name.strip() != star_system) or (has_addr and addr != system_address):
            return None
        if not has_name:
            msg['StarSystem'] = star_system
        if not has_pos:
            msg['StarPos'] = star_pos
        if not has_addr:
            msg['SystemAddress'] = system_address
    msg['StarPos'] = [float(c) for c in msg['StarPos']]

    if isinstance(horizons, bool):
        msg['horizons'] = horizons
    if isinstance(odyssey, bool):
        msg['odyssey'] = odyssey
    return msg


def sanitize_commodity_message(
    market_payload: Mapping[str, Any],
    *,
    horizons: bool | None,
    odyssey: bool | None,
) -> dict[str, Any] | None:
    """Build a schema-compliant EDDN ``commodity/3`` message from ``Market.json``."""
    ts = market_payload.get('timestamp')
    sys_name = market_payload.get('StarSystem')
    sta_name = market_payload.get('StationName')
    market_id = market_payload.get('MarketID')
    raw_items = market_payload.get('Items')
    if (
        not isinstance(ts, str) or not ts.strip()
        or not isinstance(sys_name, str) or not sys_name.strip()
        or not isinstance(sta_name, str) or not sta_name.strip()
        or isinstance(market_id, bool) or not isinstance(market_id, int)
        or not isinstance(raw_items, list)
    ):
        return None

    commodities: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        cat = str(item.get('Category') or '').strip().casefold()
        cat_name = str(item.get('categoryname') or '').strip().casefold()
        if 'nonmarketable' in cat or cat_name == 'nonmarketable':
            continue
        legality = str(item.get('Legality') or '').strip()
        if legality:
            continue
        name = normalize_commodity_name(item.get('Name'))
        if not name:
            continue
        req_ints = ('MeanPrice', 'BuyPrice', 'Stock', 'SellPrice', 'Demand')
        if any(isinstance(item.get(k), bool) or not isinstance(item.get(k), int) for k in req_ints):
            continue
        sb = item.get('StockBracket')
        db = item.get('DemandBracket')
        if sb not in (0, 1, 2, 3, '') or isinstance(sb, bool):
            continue
        if db not in (0, 1, 2, 3, '') or isinstance(db, bool):
            continue
        commodities.append({
            'name': name,
            'meanPrice': int(item['MeanPrice']),
            'buyPrice': int(item['BuyPrice']),
            'stock': int(item['Stock']),
            'stockBracket': sb,
            'sellPrice': int(item['SellPrice']),
            'demand': int(item['Demand']),
            'demandBracket': db,
        })

    if not commodities:
        return None

    msg: dict[str, Any] = {
        'systemName': sys_name.strip(),
        'stationName': sta_name.strip(),
        'marketId': int(market_id),
        'timestamp': ts.strip(),
        'commodities': commodities,
    }
    sta_type = market_payload.get('StationType')
    if isinstance(sta_type, str) and sta_type.strip():
        msg['stationType'] = sta_type.strip()
    carrier_access = market_payload.get('CarrierDockingAccess')
    if isinstance(carrier_access, str) and carrier_access.strip():
        msg['carrierDockingAccess'] = carrier_access.strip()
    if isinstance(horizons, bool):
        msg['horizons'] = horizons
    if isinstance(odyssey, bool):
        msg['odyssey'] = odyssey
    return msg


def sanitize_outfitting_message(
    outfitting_payload: Mapping[str, Any],
    *,
    horizons: bool | None,
    odyssey: bool | None,
) -> dict[str, Any] | None:
    """Build a schema-compliant EDDN ``outfitting/2`` message from ``Outfitting.json``."""
    ts = outfitting_payload.get('timestamp')
    sys_name = outfitting_payload.get('StarSystem')
    sta_name = outfitting_payload.get('StationName')
    market_id = outfitting_payload.get('MarketID')
    raw_items = outfitting_payload.get('Items')
    if (
        not isinstance(ts, str) or not ts.strip()
        or not isinstance(sys_name, str) or not sys_name.strip()
        or not isinstance(sta_name, str) or not sta_name.strip()
        or isinstance(market_id, bool) or not isinstance(market_id, int)
        or not isinstance(raw_items, list)
    ):
        return None

    modules_set: set[str] = set()
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        sku = str(item.get('sku') or '').strip()
        if sku and sku not in _OUTFITTING_ALLOWED_SKUS:
            continue
        mod_name = item.get('Name')
        if not isinstance(mod_name, str):
            continue
        clean = mod_name.strip()
        if not clean or not _OUTFITTING_MODULE_RE.search(clean):
            continue
        modules_set.add(clean)

    if not modules_set:
        return None

    msg: dict[str, Any] = {
        'systemName': sys_name.strip(),
        'stationName': sta_name.strip(),
        'marketId': int(market_id),
        'timestamp': ts.strip(),
        'modules': sorted(modules_set),
    }
    if isinstance(horizons, bool):
        msg['horizons'] = horizons
    if isinstance(odyssey, bool):
        msg['odyssey'] = odyssey
    return msg


def sanitize_shipyard_message(
    shipyard_payload: Mapping[str, Any],
    *,
    horizons: bool | None,
    odyssey: bool | None,
) -> dict[str, Any] | None:
    """Build a schema-compliant EDDN ``shipyard/2`` message from ``Shipyard.json``."""
    ts = shipyard_payload.get('timestamp')
    sys_name = shipyard_payload.get('StarSystem')
    sta_name = shipyard_payload.get('StationName')
    market_id = shipyard_payload.get('MarketID')
    raw_list = shipyard_payload.get('PriceList')
    if (
        not isinstance(ts, str) or not ts.strip()
        or not isinstance(sys_name, str) or not sys_name.strip()
        or not isinstance(sta_name, str) or not sta_name.strip()
        or isinstance(market_id, bool) or not isinstance(market_id, int)
        or not isinstance(raw_list, list)
    ):
        return None

    ships_set: set[str] = set()
    for item in raw_list:
        if not isinstance(item, Mapping):
            continue
        ship_type = item.get('ShipType')
        if not isinstance(ship_type, str):
            continue
        clean = ship_type.strip()
        if not clean or clean.casefold() == 'cobramkiv':
            continue
        ships_set.add(clean)

    if not ships_set:
        return None

    msg: dict[str, Any] = {
        'systemName': sys_name.strip(),
        'stationName': sta_name.strip(),
        'marketId': int(market_id),
        'timestamp': ts.strip(),
        'ships': sorted(ships_set),
    }
    if isinstance(horizons, bool):
        msg['horizons'] = horizons
    if isinstance(odyssey, bool):
        msg['odyssey'] = odyssey
    return msg
