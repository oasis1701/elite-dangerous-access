"""Walking on foot: joins what stands around, the object list, the beacon and speech (agreed with the owner, 2026-12-28).

The provider's thread reads the player several times a second and moves the beacon at once. Speech comes from the worker's own thread.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Any

from ..foot.walk import GATE, LIFT, SHIP, DistanceCalls, FootPose, Leg, button_direction, legs
from ..i18n import pick, t
from ..srv.steer_sound import DriveCue
from ..ui import UIProvider
from .object_tracking import FOOT, FRESH_S

READ_EVERY_S = 0.1  # our own choice. A mouse turns quicker than an SRV
REACHED_M = {SHIP: 2.0, GATE: 2.0, LIFT: 2.5}  # our own choice for the lift: the owner stood at its door, 2.2 meters from its middle
LEFT_AGAIN_M, BOARDING_M = 4.0, 15.0  # our own choices. This near to the ship, a prompt is the one to board
STANDING_MS = 0.4  # our own choice. Walking is about 4 meters a second
AIM_AGAIN_S = 1.5  # our own choice: a label that is gone for less than this was only at the edge of the look
HERE_M = 0.5  # our own choice: nearer than this a direction says nothing


@dataclass(frozen=True)
class FootSeen:
    pose: FootPose
    legs: dict[str, Leg]
    objects: tuple
    at: float
    moving: bool


class OnFootMixin:
    """Belongs to the worker. It stands before ``ObjectTrackingMixin``, because on foot the object list has other things in it."""

    _foot_lock = threading.RLock()  # so that no late cue reaches the beacon after boarding, which would keep it silent in flight
    _foot_monitor_active = False
    _foot_seen: FootSeen | None = None
    _foot_goal: tuple | None = None  # what the beacon leads to
    _foot_arrived = False
    _foot_said = False  # "On foot"
    _foot_aiming = False  # the beacon of the ship leads to a button
    _foot_label_at = -math.inf  # when a label was last there

    def _is_on_foot(self) -> bool:
        return self._read_valid_state('context.vehicle') == 'on_foot'

    def _sync_foot_monitoring(self, *, vehicle_ctx: str | None, open_screen: bool) -> None:
        if not isinstance(self.provider, UIProvider):
            return
        want = vehicle_ctx == 'on_foot' and not open_screen
        if want != self._foot_monitor_active:
            if want:
                self._foot_before: dict[str, int] = {}
                self._foot_calls = DistanceCalls()
            self._foot_monitor_active = want
            self.provider.set_ground_monitoring('foot', self._on_foot_sample if want else None, **({'interval_s': READ_EVERY_S} if want else {}))
        if vehicle_ctx not in ('on_foot', None):  # None is a moment in which nobody knows
            self._end_foot()

    def _end_foot(self) -> None:
        with self._foot_lock:
            if self._foot_seen is not None:
                self._foot_seen = self._foot_goal = None
                self._cue_driver(None)
                self._aim_on_foot(None)
            self._foot_arrived = self._foot_said = False

    def _on_foot_sample(self, reading: Any, _grids: tuple) -> bool:
        """Runs on the provider's thread."""
        with self._foot_lock:
            if reading is None or not self._foot_monitor_active:
                return False
            now, before = time.monotonic(), self._foot_seen
            found = legs(reading.pose, reading.things, self._foot_before)
            moving = before is not None and before.pose.entity == reading.pose.entity and (
                math.dist(before.pose.position, reading.pose.position) >= STANDING_MS * (now - before.at))
            self._foot_seen = FootSeen(reading.pose, found, tuple(_as_object(leg) for leg in found.values()), now, moving)
            self._point_foot_beacon()
        return False

    def _foot_leg(self, seen: FootSeen | None) -> Leg | None:
        """The way to what the beacon is on."""
        tracked = getattr(self, '_tracked_object', None)
        return seen.legs.get(tracked.key[1]) if seen is not None and tracked is not None and tracked.key[0] == FOOT else None

    def _point_foot_beacon(self) -> None:
        """Safe on every thread."""
        with self._foot_lock:
            seen, tracked = self._foot_seen, getattr(self, '_tracked_object', None)
            leg = self._foot_leg(seen)
            arrived = self._foot_arrived and tracked is not None and tracked.key == self._foot_goal
            self._cue_driver(DriveCue(leg.azimuth_deg, None, seen.moving, above_deg=-seen.pose.looks_up_deg) if leg is not None and not arrived else None)
            now = time.monotonic()
            if self._foot_display_has('foot_label'):
                self._foot_label_at = now
            to_button = arrived and leg is not None and leg.button is not None and now - self._foot_label_at >= AIM_AGAIN_S
            self._aim_on_foot(button_direction(seen.pose, leg.button) if to_button else None)

    def _aim_on_foot(self, aim: Any) -> None:
        """Lead the look to a button with the sounds of the ship, up and down included. The chime says that it is right."""
        if aim is not None or self._foot_aiming:
            self._foot_aiming = aim is not None
            if self.spatial_beacon is not None:
                self.spatial_beacon.update_compass(aim)

    # --- the object list --------------------------------------------------------------------------------------

    def _objects_around(self) -> tuple | None:
        if not self._is_on_foot():
            return super()._objects_around()
        seen = self._foot_seen
        return seen.objects if seen is not None and time.monotonic() - seen.at <= FRESH_S else None

    def _tracked_compass_snapshot(self) -> Any:
        """The sounds for flying have nothing to do on foot."""
        tracked = getattr(self, '_tracked_object', None)
        return None if tracked is not None and tracked.key[0] == FOOT else super()._tracked_compass_snapshot()

    # --- speech -----------------------------------------------------------------------------------------------

    def _poll_on_foot(self) -> None:
        if self.engine is None or not self._foot_monitor_active or not self._is_on_foot():
            return
        if not self._foot_said:
            self._foot_said = True
            self._say_on_foot(pick('도보', 'On foot'), 'foot:here')
        with self._foot_lock:
            seen, tracked = self._foot_seen, getattr(self, '_tracked_object', None)
            leg = self._foot_leg(seen)
            if leg is None:
                self._foot_goal = None
                return
            if time.monotonic() - seen.at > FRESH_S:
                return
            if tracked.key != self._foot_goal:
                self._foot_goal, self._foot_arrived = tracked.key, False
                self._foot_calls.start(leg.left_m)
            can_board = leg.kind == SHIP and leg.left_m <= BOARDING_M and self._foot_display_has('foot_prompt')
            step = self._foot_calls.call(leg.left_m)
            if self._foot_arrived:
                if leg.left_m > LEFT_AGAIN_M and not can_board:
                    self._foot_arrived = False
                    self._point_foot_beacon()
                return
            if leg.left_m <= REACHED_M[leg.kind] or can_board:
                self._foot_arrived = True
                self._point_foot_beacon()
                line = t('{name} 도착', 'Reached {name}', name=tracked.name), 'foot:reached'
            elif step is not None:
                line = t('{n}미터', '{n} meters', n=step), 'foot:distance'
            else:
                return
        self._say_on_foot(*line)

    def _foot_display_has(self, what: str) -> bool:
        latest = getattr(self.provider, 'latest_ship_computer_snapshot', None)
        return callable(latest) and getattr(latest(max_age_s=FRESH_S), what, None) is not None

    def _say_on_foot(self, text: str, key: str) -> None:
        self.deliver([self.engine.make_message(text, 55, key, scope='status')])
        self.record('system', 'foot_line', {'text': text})


def _as_object(leg: Leg) -> Any:
    from native.surroundings import SpaceObject

    side = math.radians(leg.azimuth_deg)
    way = (math.sin(side), 0.0, math.cos(side)) if leg.left_m >= HERE_M else (0.0, 0.0, 0.0)
    return SpaceObject((FOOT, leg.kind), leg.kind, leg.left_m, way, own=leg.kind == SHIP)
