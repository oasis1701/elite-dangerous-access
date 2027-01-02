"""Left Alt + Q moves the beacon between the target and the destination (agreed with the owner, 2026-12-25).

The beacon follows a target by itself, also the station the ship has just left, because the game keeps that one targeted until
supercruise. This key gives the destination the beacon without touching either of them. The choice holds until the pilot picks
something else, or the target, the destination or this stretch of the flight is over.
"""
from __future__ import annotations

from dataclasses import dataclass
import time

from ..destination import current_destination
from ..i18n import pick, t
from .beacon_line import BeaconSubject
from .object_tracking import GROUND, SCOOP, tracked_name

GONE_S = 1.5  # our own choice: one missed reading does not end the choice
UNNAMED = ('radar',)  # the radar shows a target that the list of objects does not know


@dataclass(frozen=True)
class BeaconChoice:
    """The pilot wants the destination although there is a target."""

    target: tuple | None
    supercruise: bool


def _on_target(subject: BeaconSubject | None) -> bool:
    return subject is not None and subject.key[0] in ('target', 'tracked')


class BeaconSwitchMixin:
    """Belongs to the worker. The provider's thread only checks whether ``_beacon_choice`` is set."""

    def _targeted_now(self) -> tuple[tuple | None, bool]:
        """What the game has targeted, and whether that could be read."""
        objects = self._objects_around()
        found = self._game_target(objects) if objects is not None else None
        if found is None and getattr(self, '_latest_radar_target_pos', None) is not None:
            return UNNAMED, True
        return found, objects is not None

    def _picked_subject(self, now: float) -> BeaconSubject | None:
        """What the beacon is on. Near flat ground to land on and in the scooping zone it rests, but that is still what the pilot picked."""
        subject = self._beacon_subject(now)
        tracked = getattr(self, '_tracked_object', None)
        if subject is None and self._beacon_choice is None and tracked is not None and tracked.key[0] in (GROUND, SCOOP):
            return BeaconSubject(('tracked', tracked.key), t('추적 중인 {name}', 'tracked {name}', name=tracked.name))
        return subject

    def _handle_beacon_switch_hotkey(self) -> None:
        text = self._switch_beacon(time.monotonic())
        self.deliver([self.engine.make_message(text, 55, f'hud:beacon_switch:{time.monotonic_ns()}', scope='hud_query')])
        self.record('system', 'beacon_switch', {'text': text, 'to_destination': self._beacon_choice is not None})

    def _switch_beacon(self, now: float) -> str:
        self._beacon_choice = getattr(self, '_beacon_choice', None)
        flags = getattr(self, '_cached_flight_flags', None) or {}
        beacon = getattr(self, 'spatial_beacon', None)
        if beacon is None or not beacon.enabled:
            return pick('비콘이 꺼져 있습니다', 'Beacon is off')
        if flags.get('docked') or flags.get('landed'):
            return pick('착륙 중에는 비콘을 전환할 수 없습니다', 'The beacon rests until you take off')
        if flags.get('interdicted'):
            return pick('차단 중에는 비콘을 전환할 수 없습니다', "The beacon can't be switched during an interdiction")
        before = self._picked_subject(now)
        if self._beacon_choice is None and _on_target(before):
            return self._to_destination(before, now)
        return self._to_target(before, flags, now)

    def _to_destination(self, before: BeaconSubject, now: float) -> str:
        destination, known = current_destination(self)
        if destination is None:
            why = pick('목적지 없음', 'No destination') if known else pick('목적지를 읽을 수 없음', "The destination can't be read")
            return t('{why}, 비콘 유지: {what}', '{why}, beacon stays on {what}', why=why, what=before.text)
        self._beacon_choice = BeaconChoice(self._targeted_now()[0], self._read_valid_state('flight.supercruise') is True)
        self._point_beacon_afresh()
        after = self._beacon_subject(now)
        if after is None or _on_target(after):  # the compass shows nothing
            self._forget_beacon_choice()
            return t('목적지 방향을 알 수 없음, 비콘 유지: {what}', 'No direction to the destination, beacon stays on {what}', what=before.text)
        return self._say_beacon_on(after, after.text if self._is_next_jump(after) else t('목적지, {name}', 'destination, {name}', name=after.text))

    def _to_target(self, before: BeaconSubject | None, flags: dict, now: float) -> str:
        choice = self._beacon_choice
        if choice is not None:
            self._forget_beacon_choice()
            after = self._picked_subject(now)
            if _on_target(after):
                name = self._target_name() if after.key[0] == 'target' else None
                return self._say_beacon_on(after, t('표적, {name}', 'target, {name}', name=name) if name else after.text)
        if before is None:
            return pick('표적도 목적지도 없음', 'No target and no destination')
        why = pick('표적 없음', 'No target')
        if self._targeted_now()[0] is not None or getattr(self, '_tracked_object', None) is not None:
            if flags.get('fsd_charging'):
                self._beacon_choice = choice
                why = pick('FSD 충전 중', 'FSD charging')
            elif flags.get('target_yields'):
                why = pick('표적이 곧 목적지', 'The target is the destination')
        return t('{why}, 비콘 유지: {what}', '{why}, beacon stays on {what}', why=why, what=before.text)

    @staticmethod
    def _is_next_jump(subject: BeaconSubject) -> bool:
        return subject.key[0] == 'destination' and len(subject.key) > 2 and bool(subject.key[2])

    def _say_beacon_on(self, subject: BeaconSubject, what: str) -> str:
        self._beacon_line_monitor().mark_said(subject)
        return t('비콘: {what}', 'Beacon on {what}', what=what)

    def _target_name(self) -> str | None:
        objects = self._as_the_pilot_knows_them(self._objects_around() or ())
        found = next((o for o in objects if o.is_target), None)
        return tracked_name(found) if found is not None and found.kind != 'unknown' else getattr(found, 'name', None)

    def _forget_beacon_choice(self) -> None:
        self._beacon_choice = self._beacon_choice_gone = None
        self._point_beacon_afresh()

    def _poll_beacon_choice(self, now: float | None = None) -> None:
        """End the choice when what it was about is over. The beacon's own line then says where it points."""
        choice = getattr(self, '_beacon_choice', None)
        if choice is None or self.engine is None:
            return
        now = time.monotonic() if now is None else now
        flags = getattr(self, '_cached_flight_flags', None) or {}
        supercruise = self._read_valid_state('flight.supercruise')
        target, readable = self._targeted_now()
        why = None
        if any(flags.get(k) for k in ('docked', 'landed', 'fsd_jump')) or (type(supercruise) is bool and supercruise != choice.supercruise):
            why = 'leaving'
        elif target not in (None, UNNAMED, choice.target) and choice.target != UNNAMED:
            why = 'new target'
        else:
            no_target = readable and target is None and getattr(self, '_tracked_object', None) is None
            gone = no_target or current_destination(self) == (None, True)
            since = getattr(self, '_beacon_choice_gone', None)
            self._beacon_choice_gone = None if not gone else now if since is None else since
            if gone and now - self._beacon_choice_gone >= GONE_S:
                why = 'no target' if no_target else 'no destination'
        if why:
            self._forget_beacon_choice()
            self.record('system', 'beacon_choice_ended', {'why': why})
