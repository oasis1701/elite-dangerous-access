"""One short spoken line whenever the beacon starts pointing at something else (agreed with the owner, 2026-12-24)."""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

from ..destination import current_destination
from ..enhanced_beacon.planet_guide import AROUND, AWAY, GATE
from ..enhanced_beacon.speech import clean_beacon_destination_name
from ..i18n import pick, t
from ..ui import UIProvider
from .constants import DRIVES_OR_FLIES

# These times are our own choices.
SETTLE_S = 1.0  # a shorter change, such as one missed reading of the scanner, is not spoken
UNSURE_SETTLE_S = 4.0  # while the game's readings do not agree yet on what it is
AFTER_JUMP_S = 3.0  # the destination moves on along the route a moment after the arrival
NOTHING_S = 5.0  # with nothing to point at for this long, the same thing counts as new again
NAME_JUST_SAID_S = 8.0
FRESH_S = 2.5


@dataclass(frozen=True)
class BeaconSubject:
    key: tuple
    text: str  # what follows "Beacon on"
    sure: bool = True


class BeaconLineMonitor:
    """Decides when the line is due. It knows nothing about the game."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.said: tuple | None = None
        self._waiting: tuple | None = None
        self._since = 0.0
        self._nothing_since: float | None = None

    def hold(self) -> None:
        """The beacon is silent or on a detour, so wait and keep what was said."""
        self._waiting = self._nothing_since = None

    def mark_said(self, subject: BeaconSubject) -> None:
        self.said = subject.key
        self.hold()

    def update(self, subject: BeaconSubject | None, now: float) -> BeaconSubject | None:
        if subject is None:
            self._waiting = None
            if self._nothing_since is None:
                self._nothing_since = now
            elif now - self._nothing_since >= NOTHING_S:
                self.said = None
            return None
        self._nothing_since = None
        if subject.key == self.said:
            self._waiting = None
            return None
        if subject.key != self._waiting:
            self._waiting, self._since = subject.key, now
        if now - self._since < (SETTLE_S if subject.sure else UNSURE_SETTLE_S):
            return None
        self.mark_said(subject)
        return subject


class BeaconLineMixin:
    """Works out what the beacon points at and says it. Runs on the main thread only."""

    def _beacon_line_monitor(self) -> BeaconLineMonitor:
        monitor = getattr(self, '_beacon_line', None)
        if monitor is None:
            monitor = self._beacon_line = BeaconLineMonitor()
        return monitor

    def _beacon_subject(self, now: float) -> BeaconSubject | None:
        compass = getattr(self, '_latest_raw_compass_snap', None)
        if compass is None or not getattr(compass, 'active', False):
            return None
        source = getattr(compass, 'source', 'compass')
        flags = getattr(self, '_cached_flight_flags', None) or {}
        if source in ('radar_target', 'cargo_scoop'):
            return BeaconSubject(('target',), pick('표적', 'target'), source == 'cargo_scoop' or flags.get('target_known', True))
        tracked = getattr(self, '_tracked_object', None)
        if source == 'tracked' and tracked is not None:
            return BeaconSubject(('tracked', tracked.key), t('추적 중인 {name}', 'tracked {name}', name=tracked.name))
        if source == 'location_pointer':
            # The game's label for the arrow is "Target", which sounds like a target that the pilot has selected.
            name = None if flags.get('srv') else getattr(compass, 'target_name', None)
            name = name or pick('목표 지점', 'waypoint')
            return BeaconSubject(('pointer', name), name)
        return self._destination_subject(now)

    def _destination_subject(self, now: float) -> BeaconSubject:
        destination, _known = current_destination(self)
        name = clean_beacon_destination_name(destination.name) if destination is not None else None
        if not name:
            return BeaconSubject(('destination', ''), pick('목적지', 'destination'), sure=False)
        provider = getattr(self, 'provider', None)
        hud = provider.latest_hud_snapshot(max_age_s=3.5) if isinstance(provider, UIProvider) else None
        shown = clean_beacon_destination_name(getattr(hud, 'cruise_name', None))
        sure = isinstance(self._read_valid_state('location.system'), str) and (
            not shown or shown.casefold() == name.casefold())
        key = ('destination', name.casefold(), destination.other_system)
        if not destination.other_system:
            return BeaconSubject(key, name, sure)
        said_name, said_at = getattr(self, '_next_jump_said', (None, 0.0))
        if said_name == name.casefold() and now - said_at < NAME_JUST_SAID_S:
            return BeaconSubject(key, pick('다음 도약', 'next jump'), sure)  # "Next jump Wolfsegen" was just spoken
        return BeaconSubject(key, t('다음 도약, {name}', 'next jump, {name}', name=name), sure)

    def _note_next_jump_line(self, now: float) -> None:
        """Remember when the mod said the name of the next jump, which it does when the game selects it."""
        name = self._read_valid_state('navigation.next_jump_system')
        name = name.strip().casefold() if isinstance(name, str) and name.strip() else None
        if not hasattr(self, '_next_jump_seen'):
            self._next_jump_seen = name  # it was selected before the mod looked, so nobody heard it
        elif name != self._next_jump_seen:
            self._next_jump_seen = name
            self._next_jump_said = (name, now)

    def _beacon_on_detour(self) -> bool:
        if getattr(self, '_beacon_blind', False):
            return True  # it is quiet until the scanner is back, so it is on nothing
        solution = getattr(self, '_latest_enhanced_solution', None)
        decision = getattr(self, '_last_beacon_mode_decision', None)
        return bool(
            solution is not None and solution.detour_active
            and solution.detour_kind not in (AROUND, GATE, AWAY)  # the lines about the planet name the port themselves
            and not getattr(self, '_beacon_overruled', False)
            and not (decision is not None and decision.is_combat)  # in a fight the solution is an old one
        )

    def _path_clear_with_beacon(self, text: str) -> str:
        """Add to "Path clear" what the beacon points at from now on."""
        now = time.monotonic()
        subject = self._beacon_subject(now)
        if subject is None:
            destination, known = current_destination(self)
            # Then the beacon falls silent, and the pilot hears why. A reading that is missing does not count.
            return t('{text}, 목적지 없음', '{text}, no destination', text=text) if known and destination is None else text
        if not subject.sure:
            return text
        self._beacon_line_monitor().mark_said(subject)
        return t('{text}, 비콘: {what}', '{text}, beacon on {what}', text=text, what=subject.text)

    def _poll_beacon_line(self, now: float | None = None) -> None:
        if self.engine is None:
            return
        now = time.monotonic() if now is None else now
        monitor = self._beacon_line_monitor()
        self._note_next_jump_line(now)
        beacon = getattr(self, 'spatial_beacon', None)
        flags = getattr(self, '_cached_flight_flags', None) or {}
        if (
            beacon is None or not beacon.enabled or flags.get('docked') or flags.get('landed')
            or not self._is_in_game_cockpit() or self._read_valid_state('context.vehicle') not in DRIVES_OR_FLIES
        ):
            monitor.reset()
            return
        if flags.get('interdicted'):
            monitor.reset()  # the interdiction has its own line, and afterwards the pilot hears what comes next
            return
        if flags.get('fsd_jump'):
            self._beacon_line_after = now + AFTER_JUMP_S
        gui_focus = self._read_valid_state('navigation.gui_focus')
        gate = getattr(self, 'dashboard_gate', None)
        reading = getattr(self, '_latest_scoop_reference', None)
        if (
            now < getattr(self, '_beacon_line_after', 0.0)
            or (type(gui_focus) is int and gui_focus != 0)
            or (gate is not None and gate.is_open)
            or not self._is_game_foreground()
            or (getattr(self, '_docking_computer_active', False) and not flags.get('supercruise'))
            or reading is None or now - reading[1] > FRESH_S
            or self._beacon_on_detour()
            or (  # the mod says "Beacon on escape vector"
                getattr(self, '_escape_align_active', False) and not getattr(self, '_escape_align_is_jump', False))
        ):
            monitor.hold()
            return
        waited = now - monitor._since
        subject = monitor.update(self._beacon_subject(now), now)
        if subject is None or getattr(getattr(self, 'controller', None), 'verbosity', 'normal') == 'quiet':
            return
        text = t('비콘: {what}', 'Beacon on {what}', what=subject.text)
        self.deliver([self.engine.make_message(text, 50, 'beacon:subject', scope='status')])
        self.record('system', 'beacon_line', {'text': text, 'sure': subject.sure, 'waited_s': round(waited, 1)})
