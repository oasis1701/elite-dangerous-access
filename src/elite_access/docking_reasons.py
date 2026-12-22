"""Plain wording for the reason codes in the journal's DockingDenied event."""
from __future__ import annotations

from .i18n import pick

# The journal gives a code such as "NoSpace", never player wording. Codes come from
# EliteDangerous64.exe (build b1e9c86c) and the journal documentation.
_DOCKING_DENIED_REASONS: dict[str, tuple[str, str]] = {
    'NoSpace': ('빈 착륙 패드 없음', 'no free landing pad'),
    'TooLarge': ('함선이 너무 큼', 'your ship is too large'),
    'Hostile': ('적대 관계', 'the station is hostile to you'),
    'Offences': ('위반 기록 있음', 'you have outstanding offences'),
    'Distance': ('거리가 너무 멂, 7.5km 이내로 접근', 'too far away, move within 7.5 km'),
    'ActiveFighter': ('함재기 미회수', 'your fighter is still deployed'),
    'JumpImminent': ('항공모함 도약 임박', 'the carrier is about to jump'),
    'RestrictedAccess': ('출입 제한', 'access is restricted'),
    'DockOffline': ('도킹 시설 작동 중지', 'the dock is offline'),
}


def docking_denied_reason(code: str | None) -> str | None:
    """Return player wording for a reason code. Unknown codes are returned as they are."""
    if not code or code == 'NoReason':
        return None
    names = _DOCKING_DENIED_REASONS.get(code)
    return pick(*names) if names else code
