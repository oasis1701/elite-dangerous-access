"""Bilingual formatting for CockpitGaugePanelApp speed, throttle, distance, and vitals."""
from __future__ import annotations

from collections.abc import Mapping
import math
import re

from native.scaleform._i18n import _is_korean, _pick, _plural_en, _t
from native.scaleform.dom import _PLAIN_NUMBER_RE
from native.scaleform.labels import _LocalizedLabelMap
from native.scaleform.models import HudTelemetrySnapshot


def hud_is_reversing(snap: HudTelemetrySnapshot | None) -> bool:
    """Return True when live HUD telemetry indicates reverse throttle or negative signed speed."""
    if snap is None:
        return False
    if (snap.throttle_desired is not None
            and math.isfinite(snap.throttle_desired)
            and snap.throttle_desired <= -0.05):
        return True
    if snap.speed_text:
        s = snap.speed_text.strip()
        if s.startswith('-') and _PLAIN_NUMBER_RE.match(s):
            try:
                return float(s[1:].replace(',', '')) > 0.0
            except ValueError:
                return False
    return False


def format_speed_value(speed_text: str | None, *, throttle_desired: float | None = None) -> str | None:
    if not speed_text:
        return None
    s = speed_text.strip()
    if not s:
        return None
    if _PLAIN_NUMBER_RE.match(s):
        if s.startswith('-'):
            mag = s[1:]
            num = float(mag.replace(',', ''))
            return '0 m/s' if num == 0.0 else _t('후진 {} m/s', 'Reverse {} m/s', mag)
        mag = s.lstrip('+')
        num = float(mag.replace(',', ''))
        if (throttle_desired is not None and math.isfinite(throttle_desired)
                and throttle_desired <= -0.05 and num > 0.0):
            return _t('후진 {} m/s', 'Reverse {} m/s', mag)
        return f'{mag} m/s'
    return s


def format_throttle_value(
    desired: float | None, *, supercruise: bool = False, top: float | None = None,
) -> str | None:
    """Word the lever position.

    The gauge keeps the lever as a share of the top speed with full engine power, so a lever fully
    forward reads 0.73 at even power. ``top`` is the present top speed on that scale, and dividing by
    it gives the lever's own travel. Four lever steps recorded on 2026-12-23 came out at exactly 25,
    50, 75 and 100 percent. Reverse and supercruise use another scale and keep the gauge's number.
    """
    if desired is None or not math.isfinite(desired) or not (-1.05 <= desired <= 1.05):
        return None
    if not supercruise and desired > 0 and top is not None and math.isfinite(top) and top > 0:
        desired = min(1.0, desired / top)
    pct = round(abs(desired) * 100)
    if pct == 0:
        return _pick('스로틀 0%', 'Throttle 0%')
    if desired < 0:
        return _t('후진 스로틀 {}%', 'Reverse throttle {}%', pct)
    if supercruise:
        return _t('가속 게이지 {}%', 'Supercruise throttle {}%', pct)
    return _t('스로틀 {}%', 'Throttle {}%', pct)


_DIST_UNIT_RE = re.compile(r'^([<>]?\s*[0-9][0-9,]*(?:\.[0-9]+)?)\s*(kLs|Ls|Mm|Ly)$')
_DIST_UNIT_SPECS: dict[str, tuple[str, str]] = {
    'Mm': ('메가미터', 'megameters'),
    'Ls': ('광초', 'light seconds'),
    'kLs': ('킬로광초', 'kilo light seconds'),
    'Ly': ('광년', 'light years'),
}
_DIST_UNIT_KR: Mapping[str, str] = _LocalizedLabelMap(_DIST_UNIT_SPECS)


def format_distance_value(dist_text: str | None) -> str | None:
    """Clarify astronomical units (Mm/Ls/kLs/Ly) so NVDA never confuses Mm with meters."""
    if not dist_text:
        return None
    s = dist_text.strip()
    m = _DIST_UNIT_RE.match(s)
    if m:
        return f'{m.group(1)} {_DIST_UNIT_KR[m.group(2)]}'
    return s


def _format_supercruise_eta(eta_seconds: float | None) -> str | None:
    if eta_seconds is None or eta_seconds <= 0.0:
        return None
    total = max(1, round(eta_seconds))
    if _is_korean():
        if total < 60:
            return f'약 {total}초'
        mins, secs = divmod(total, 60)
        if mins < 60:
            return f'약 {mins}분 {secs}초' if secs >= 5 else f'약 {mins}분'
        hours, rem_m = divmod(mins, 60)
        return f'약 {hours}시간 {rem_m}분' if rem_m else f'약 {hours}시간'
    if total < 60:
        return f'about {_plural_en(total, "second")}'
    mins, secs = divmod(total, 60)
    if mins < 60:
        if secs >= 5:
            return f'about {_plural_en(mins, "minute")} {_plural_en(secs, "second")}'
        return f'about {_plural_en(mins, "minute")}'
    hours, rem_m = divmod(mins, 60)
    if rem_m:
        return f'about {_plural_en(hours, "hour")} {_plural_en(rem_m, "minute")}'
    return f'about {_plural_en(hours, "hour")}'


def format_time_at_current_speed(eta_seconds: float | None) -> str | None:
    """Word the HUD's distance / speed figure, for example ``8 seconds at current speed``.

    The ship slows all the way in, so on a good approach the figure stays near 7 seconds for a
    minute. Calling it an ETA made it sound like an arrival time.
    """
    text = _format_supercruise_eta(eta_seconds)
    if text is None:
        return None
    return _t('현재 속도로 {}', '{} at current speed', text.removeprefix('약 ').removeprefix('about '))


def _format_target_combat_parts(
    snapshot: HudTelemetrySnapshot,
    target_name: str | None,
    target_dist: str | None,
) -> list[str]:
    """Build concise bilingual combat/target telemetry fragments preserving game labels verbatim."""
    parts: list[str] = []
    seen_lower: set[str] = set()
    if target_name:
        parts.append(target_name)
        seen_lower.add(target_name.casefold())
    if snapshot.target_type and snapshot.target_type.casefold() not in seen_lower:
        parts.append(snapshot.target_type)
        seen_lower.add(snapshot.target_type.casefold())
    if target_dist:
        parts.append(_t('거리 {}', 'distance {}', target_dist))
    for line in snapshot.target_info_lines:
        if line and line.casefold() not in seen_lower:
            parts.append(line)
            seen_lower.add(line.casefold())
    st = snapshot.target_shield_state
    pct = snapshot.target_shield_pct
    if st == 'active':
        parts.append(
            _t('표적 보호막 {}%', 'Target shields {}%', pct)
            if pct is not None
            else _pick('표적 보호막 활성', 'Target shields active')
        )
    elif st == 'overcharge':
        parts.append(
            _t('표적 보호막 과충전 {}%', 'Target shields overcharged {}%', pct)
            if pct is not None
            else _pick('표적 보호막 과충전', 'Target shields overcharged')
        )
    elif st == 'recharging':
        parts.append(
            _t('표적 보호막 충전 중 {}%', 'Target shields recharging {}%', pct)
            if pct is not None
            else _pick('표적 보호막 충전 중', 'Target shields recharging')
        )
    elif st == 'off':
        parts.append(_pick('표적 보호막 꺼짐', 'Target shields down'))
    elif pct is not None:
        parts.append(_t('표적 보호막 {}%', 'Target shields {}%', pct))
    if snapshot.target_hull_text:
        parts.append(_t('표적 선체 {}', 'Target hull {}', snapshot.target_hull_text))
    if snapshot.target_module_name and snapshot.target_module_health:
        parts.append(_t('하위 표적 {} {}', 'Sub-target {} {}', snapshot.target_module_name, snapshot.target_module_health))
    elif snapshot.target_module_name:
        parts.append(_t('하위 표적 {}', 'Sub-target {}', snapshot.target_module_name))
    elif snapshot.target_module_health:
        parts.append(_t('하위 표적 {}', 'Sub-target {}', snapshot.target_module_health))
    if snapshot.legal_plate_text:
        parts.append(_t('법적 상태 {}', 'Legal status {}', snapshot.legal_plate_text))
    return parts


def format_shield_value(shield_text: str | None, shields_up: bool | None = None) -> str | None:
    """Word the shields. While they are down, the cockpit's percent is how far their restart has got.

    They come on when it reaches 100 and then start at half strength, so the percent alone sounds like
    nearly full shields when there are none.
    """
    if shields_up is not False:
        return _t('보호막 {}', 'Shields {}', shield_text) if shield_text else None
    m = re.search(r'[0-9]+(?:\.[0-9]+)?', shield_text or '')
    if m is None or float(m.group()) <= 0.0:
        return _pick('보호막 꺼짐', 'Shields down')
    return _t('보호막 꺼짐, 재가동 중, {}', 'Shields down, restarting, {}', shield_text)


def format_hud_telemetry(
    snapshot: HudTelemetrySnapshot | None,
    topic: str,
    *,
    destination_fallback: str | None = None,
    docked: bool = False,
    supercruise: bool = False,
    receding: bool = False,
    shields_up: bool | None = None,
) -> str:
    """Format a verified HudTelemetrySnapshot into concise bilingual NVDA flight telemetry.

    ``receding`` (from the live supercruise approach monitor) suppresses the closing-only ETA
    and states that the target is falling behind instead.
    """
    if snapshot is None:
        if topic == 'speed':
            return _pick('속도 정보 확인 불가', 'Speed unavailable')
        if topic == 'distance':
            if destination_fallback:
                return _t('{}, 거리 확인 불가', '{}, distance unavailable', destination_fallback)
            return _pick('목적지 거리 확인 불가', 'Destination distance unavailable')
        if topic == 'vitals':
            return _pick('기체 상태 확인 불가', 'Ship vitals unavailable')
        if topic in ('combat', 'target'):
            return _pick('표적 전투 정보 확인 불가', 'Target combat info unavailable')
        return _pick('비행 텔레메트리 확인 불가', 'Flight telemetry unavailable')

    speed_str = format_speed_value(snapshot.speed_text, throttle_desired=snapshot.throttle_desired)
    throttle_str = format_throttle_value(
        snapshot.throttle_desired, supercruise=supercruise, top=snapshot.throttle_top)
    target_name = snapshot.target_name or destination_fallback
    target_dist = format_distance_value(snapshot.target_distance)
    eta_str: str | None = None
    if (supercruise and not receding and topic in ('distance', 'summary')
            and snapshot.target_distance and snapshot.speed_text):
        try:
            from elite_access.flight_monitor import compute_supercruise_eta_seconds
            eta_s = compute_supercruise_eta_seconds(snapshot.target_distance, snapshot.speed_text)
            eta_str = format_time_at_current_speed(eta_s)
        except Exception:
            eta_str = None
    receding_str = _pick('멀어지는 중', 'receding') if (supercruise and receding) else None

    speed_is_nonzero_plain = False
    if snapshot.speed_text:
        raw_spd = snapshot.speed_text.strip()
        if _PLAIN_NUMBER_RE.match(raw_spd):
            try:
                speed_is_nonzero_plain = float(raw_spd.lstrip('+-').replace(',', '')) > 0.0
            except ValueError:
                speed_is_nonzero_plain = False
    is_reversing_speed = bool(speed_str and speed_is_nonzero_plain and hud_is_reversing(snapshot))

    if topic == 'speed':
        parts: list[str] = []
        if speed_str:
            parts.append(speed_str if is_reversing_speed else _t('속도 {}', 'Speed {}', speed_str))
        if docked and (snapshot.speed_text in {'0', '0.0', None}):
            parts.append(_pick('도킹 중', 'Docked'))
        elif throttle_str:
            parts.append(throttle_str)
        if supercruise and snapshot.cruise_speed and snapshot.cruise_speed != snapshot.speed_text:
            parts.append(_t('목표 속도 {}', 'Target speed {}', snapshot.cruise_speed))
        return ', '.join(parts) if parts else _pick('속도 정보 확인 불가', 'Speed unavailable')

    if topic == 'distance':
        if target_dist:
            parts = []
            if target_name:
                parts.append(target_name)
                parts.append(_t('거리 {}', 'distance {}', target_dist))
            else:
                parts.append(_t('표적 거리 {}', 'Target distance {}', target_dist))
            if eta_str:
                parts.append(eta_str)
            elif receding_str:
                parts.append(receding_str)
            if snapshot.cruise_alignment:
                parts.append(snapshot.cruise_alignment)
            return ', '.join(parts)
        if target_name:
            return _t('{}, 거리 미표시', '{}, distance not shown', target_name)
        return _pick('선택된 목적지나 표적 없음', 'No destination or target selected')

    if topic == 'vitals':
        parts = []
        shield_str = format_shield_value(snapshot.shield_text, shields_up)
        if snapshot.fuel_pct is not None:  # in an SRV
            shield_str = shield_str[:1].lower() + shield_str[1:] if shield_str else None
            hull = _t('선체 {}', 'Hull {}', snapshot.hull_text) if snapshot.hull_text else None
            line = ', '.join(p for p in (hull, shield_str, _t('연료 {}%', 'fuel {}%', snapshot.fuel_pct)) if p)
            return line[:1].upper() + line[1:]
        if shield_str:
            parts.append(shield_str)
        if snapshot.hull_text:
            parts.append(_t('선체 {}', 'Hull {}', snapshot.hull_text))
        if snapshot.heat_text:
            parts.append(_t('열 {}', 'Heat {}', snapshot.heat_text))
        return ', '.join(parts) if parts else _pick('기체 상태 확인 불가', 'Ship vitals unavailable')

    if topic == 'summary':
        parts = []
        if speed_str:
            parts.append(speed_str if is_reversing_speed else _t('속도 {}', 'Speed {}', speed_str))
        if docked and (snapshot.speed_text in {'0', '0.0', None}):
            parts.append(_pick('도킹 중', 'Docked'))
        if target_dist:
            parts.append(f'{target_name} {target_dist}' if target_name else _t('거리 {}', 'distance {}', target_dist))
            if eta_str:
                parts.append(eta_str)
            elif receding_str:
                parts.append(receding_str)
        elif target_name:
            parts.append(_t('{}, 거리 미표시', '{}, distance not shown', target_name))
        else:
            parts.append(_pick('표적 없음', 'No target'))
        return ', '.join(parts) if parts else _pick('비행 텔레메트리 확인 불가', 'Flight telemetry unavailable')

    if topic in ('combat', 'target'):
        parts = _format_target_combat_parts(snapshot, target_name, target_dist)
        return ', '.join(parts) if parts else _pick('선택된 표적 없음', 'No target selected')

    if topic == 'all':
        parts = []
        if speed_str:
            parts.append(speed_str if is_reversing_speed else _t('속도 {}', 'Speed {}', speed_str))
        if docked and (snapshot.speed_text in {'0', '0.0', None}):
            parts.append(_pick('도킹 중', 'Docked'))
        shield_str = format_shield_value(snapshot.shield_text, shields_up)
        if shield_str:
            parts.append(shield_str)
        if snapshot.hull_text:
            parts.append(_t('선체 {}', 'Hull {}', snapshot.hull_text))
        if snapshot.heat_text:
            parts.append(_t('열 {}', 'Heat {}', snapshot.heat_text))
        parts.extend(_format_target_combat_parts(snapshot, target_name, target_dist))
        return ', '.join(parts) if parts else _pick('비행 텔레메트리 확인 불가', 'Flight telemetry unavailable')

    return _pick('비행 텔레메트리 확인 불가', 'Flight telemetry unavailable')
