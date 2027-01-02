"""The keys of the object list, and tracking one object with the beacon (agreed with the owner, 2026-12-24).

The beacon is on the last thing the pilot picked. Tracking an object therefore moves it there even when the game has a target, and
targeting something in the game afterwards ends the tracking. So do a frame shift drive that charges, docking, and going into or out of
supercruise.
"""
from __future__ import annotations

from dataclasses import dataclass, is_dataclass, replace
import math
import time
from typing import Any

from ..i18n import pick, t
from ..object_list import BODIES, INDOORS, PARTS, ObjectList, direction, distance_text, label, scanned_pilot
from .constants import DRIVES_OR_FLIES, ship_is_landed

FRESH_S = 2.5
OWN_SIZE_M = 60.0  # our own choice: a hit this near to a ship, a chunk or a canister is that thing
ROCK_REACH = 2.0  # our own choice: the box around a rock reaches this much farther than our estimate of its surface
NEAR_M = 100.0  # our own choice
GROUND = 'ground'  # the key of flat ground that the pilot is led to. It is not in the list, and landing.py knows where it is
SCOOP = 'scoop'  # the first part of the key of the place where a star can be scooped, and the star's own key follows. See scooping.py
FOOT = 'foot'  # the first part of the key of a thing that the player walks to, see on_foot.py
UNREAD = ('unread',)  # what the game has targeted was not known when the tracking began
LOST_S = 4.0  # our own choice: an object that is missing for this long is gone

OBJECT_TOPICS = {
    'object_next': ('step', 1), 'object_previous': ('step', -1),
    'object_category_next': ('change_category', 1), 'object_category_previous': ('change_category', -1),
    'object_range_up': ('change_range', 1), 'object_range_down': ('change_range', -1),
    'object_track': (None, 0), 'object_where': (None, 0),
}


@dataclass(frozen=True)
class Tracked:
    key: tuple
    name: str
    target_then: tuple | None  # what the game had targeted at that time
    supercruise: bool = False


def tracked_name(o: Any) -> str:
    """The name inside a sentence, such as "tracked large rock" but "tracked Eagle"."""
    if o.kind == 'chunk':
        return pick('채굴 조각', 'Mining Fragment')
    if o.kind in BODIES and o.name:
        return o.name
    name = label(o)
    own_words = o.own or o.kind in INDOORS or (o.kind in PARTS and not o.name) or o.kind == 'rock' or o.kind in BODIES or (o.kind in ('ship', 'station', 'unknown') and not o.model and not o.name)
    return name[:1].lower() + name[1:] if own_words else name


class ObjectTrackingMixin:
    """Belongs to the worker. The provider's thread only reads ``_tracked_object`` through ``_tracked_compass_snapshot``."""

    def _note_scanned_pilot(self, kind: Any, event: dict[str, Any]) -> None:
        """Remember whose ships were scanned, because only their pilots are named on screen."""
        if kind in ('LoadGame', 'FSDJump', 'SupercruiseEntry'):
            self._scanned_pilots = set()
        elif kind == 'ShipTargeted' and (name := scanned_pilot(event)):
            self._scanned_pilots = {*getattr(self, '_scanned_pilots', ()), name}
        self._note_known_bodies(kind, event)

    def _note_known_bodies(self, kind: Any, event: dict[str, Any]) -> None:
        """Remember which stars and planets the pilot can know by name: all of them where people live, and elsewhere the scanned ones."""
        if kind in ('FSDJump', 'CarrierJump') or (kind == 'Location' and 'Population' in event):
            self._bodies_all_known, self._bodies_scanned = bool(event.get('Population')), set()
        elif kind == 'FSSAllBodiesFound':
            self._bodies_all_known = True
        elif kind == 'Scan' and event.get('BodyName'):
            self._bodies_scanned = {*getattr(self, '_bodies_scanned', ()), event['BodyName']}

    def _name_is_known(self, name: Any) -> bool:
        return bool(getattr(self, '_bodies_all_known', False)) or name in getattr(self, '_bodies_scanned', ())

    def _as_the_pilot_knows_them(self, objects: tuple) -> tuple:
        known = getattr(self, '_scanned_pilots', ())
        objects = tuple(replace(o, name=None) if o.kind in BODIES and not self._name_is_known(o.name) else o for o in objects)
        return tuple(replace(o, pilot=None) if o.pilot and o.pilot not in known else o for o in objects)

    def _objects_around(self) -> tuple | None:
        radar = getattr(self, '_latest_radar_snap', None)
        seen = float(getattr(self, '_latest_radar_snap_mono', 0.0) or 0.0)
        found = getattr(radar, 'surroundings', None) if radar is not None else None
        now = time.monotonic()
        if found is not None and now - seen <= FRESH_S:
            self._last_surroundings = (found, seen)
            return found
        # One missed reading must not hand the keys back to the game for a moment.
        last = getattr(self, '_last_surroundings', None)
        return last[0] if last is not None and now - last[1] <= FRESH_S else None

    def _sync_object_keys(self) -> None:
        """Claim Page Up, Page Down and Home only in the cockpit, while there is something to read."""
        gate = getattr(self, 'dashboard_gate', None)
        if gate is None:
            return
        in_front = bool(self._is_game_foreground())
        if in_front != getattr(self, '_game_was_in_front', None):
            self._game_was_in_front = in_front
            self.record('system', 'game_window', {'in_front': in_front})
        value = self._read_valid_state
        on_foot = value('context.vehicle') == 'on_foot'  # the game calls the player docked in a hangar
        # After a switch to another window the last reading is old for a moment. The keys stay ours all the same.
        gate.configure(object_keys_active=bool(
            self._is_in_game_cockpit() and value('navigation.gui_focus') in (None, 0)
            and (on_foot or (value('context.vehicle') in DRIVES_OR_FLIES and value('vehicle.docked') is not True and not ship_is_landed(value)))
            and (self._objects_around() is not None or getattr(self, '_last_surroundings', None) is not None)))

    def _handle_object_hotkey(self, topic: str) -> None:
        objects, now = self._objects_around(), time.monotonic()
        tracked = getattr(self, '_tracked_object', None)
        if objects is None and not (topic in ('object_where', 'object_track') and tracked is not None and tracked.key[0] == GROUND):
            text = (pick('정보 없음', 'No reading') if self._read_valid_state('context.vehicle') == 'on_foot'
                    else pick('스캐너 정보 없음', 'No scanner reading'))
        else:
            objects = self._as_the_pilot_knows_them(objects or ())
            around = getattr(self, '_object_list', None)
            if around is None:
                around = self._object_list = ObjectList()
            supercruise = self._read_valid_state('flight.supercruise')
            if type(supercruise) is bool:
                around.in_supercruise(supercruise)
            around.own_first = self._read_valid_state('context.vehicle') == 'on_foot'
            action, by = OBJECT_TOPICS[topic]
            text = (self._where_is_it(objects) if topic == 'object_where'
                    else self._toggle_tracking(around.current(objects), objects) if action is None
                    else getattr(around, action)(objects, by, now, tracked.key if tracked else None))
        self.deliver([self.engine.make_message(text, 55, f'hud:object_list:{time.monotonic_ns()}', scope='hud_query')])
        self.record('system', 'object_list', {'topic': topic, 'text': text, 'objects': len(objects or ())})

    def _find_tracked(self, tracked: Tracked, objects: tuple) -> Any:
        """The tracked thing as it is now, or None while it can't be seen."""
        if tracked.key[0] == SCOOP:
            return self._scoop_place(tracked.key, objects)
        if tracked.key[0] != GROUND:
            return next((o for o in objects if o.key == tracked.key), None)
        from native.surroundings import SpaceObject

        aim = self._ground_aim()
        return SpaceObject(tracked.key, GROUND, aim.distance_m, aim.unit_ruf) if aim is not None else None

    def _ground_place_line(self) -> str | None:
        """Where the flat ground is that the pilot is led to. None when there is none."""
        tracked = getattr(self, '_tracked_object', None)
        return self._where_is_it(()) if tracked is not None and tracked.key[0] == GROUND else None

    def _where_is_it(self, objects: tuple) -> str:
        """How far away the tracked object is, and roughly where."""
        tracked = getattr(self, '_tracked_object', None)
        if tracked is None:
            return pick('추적 중인 물체 없음', 'Nothing tracked')
        found = self._find_tracked(tracked, objects)
        if found is None:
            return t('추적 중인 {name}, 지금은 보이지 않음', 'Tracked {name}, not in sight right now', name=tracked.name)
        parts = (distance_text(found.distance_m), direction(found.unit_ruf), t('추적 중인 {name}', 'tracked {name}', name=tracked.name))
        return ', '.join(p for p in parts if p)

    def _toggle_tracking(self, chosen: Any, objects: tuple) -> str:
        tracked = getattr(self, '_tracked_object', None)
        if tracked is not None and (chosen is None or chosen.key == tracked.key):
            return self._end_tracking(pick('추적 중지', 'Tracking stopped'))
        if chosen is None:
            return pick('선택된 물체 없음. Page Down으로 고르세요', 'Nothing selected. Page Down picks something')
        if chosen.unit_ruf is None:
            return t('{name}의 방향을 알 수 없습니다', 'The direction of the {name} is not known', name=tracked_name(chosen))
        name = tracked_name(chosen)
        self._tracked_object = Tracked(chosen.key, name, self._game_target(objects), self._read_valid_state('flight.supercruise') is True)
        self._tracked_seen, self._tracked_missing_since = (chosen, time.monotonic()), None
        self._scanner_unread_since, self._scanner_unread_said = None, False
        self._beacon_choice = None  # the last thing picked gets the beacon
        self._point_beacon_afresh()
        subject = t('추적 중인 {name}', 'tracked {name}', name=name)
        beacon = getattr(self, 'spatial_beacon', None)
        if beacon is None or not beacon.enabled:
            return t('{name} 추적. 비콘이 꺼져 있습니다', 'Tracking {name}. The beacon is off', name=name)
        from .beacon_line import BeaconSubject
        self._beacon_line_monitor().mark_said(BeaconSubject(('tracked', chosen.key), subject))
        return t('비콘: {what}', 'Beacon on {what}', what=subject)

    @staticmethod
    def _game_target(objects: tuple) -> tuple | None:
        return next((o.key for o in objects if o.is_target), None)

    def _end_tracking(self, text: str) -> str:
        """Stop, and add what the beacon is on from now on."""
        self._tracked_object = self._tracked_seen = None
        self._point_beacon_afresh()
        return text if self._read_valid_state('context.vehicle') == 'on_foot' else self._path_clear_with_beacon(text)

    def _point_beacon_afresh(self) -> None:
        self._latest_raw_compass_snap = self._resolve_live_compass_snapshot(getattr(self, '_last_compass_snap', None))

    def _poll_tracking(self, now: float | None = None) -> None:
        """End the tracking when the pilot picked something else in the game, leaves, or the object is gone."""
        tracked = getattr(self, '_tracked_object', None)
        if tracked is None or self.engine is None:
            return
        now = time.monotonic() if now is None else now
        flags = getattr(self, '_cached_flight_flags', None) or {}
        why = None
        supercruise = self._read_valid_state('flight.supercruise')
        changed = type(supercruise) is bool and supercruise != tracked.supercruise  # the game sets up its objects again there
        vehicle, on_foot = self._read_valid_state('context.vehicle'), tracked.key[0] == FOOT
        changed = changed or (vehicle is not None and on_foot != (vehicle == 'on_foot'))  # stepped out or went aboard
        gone = not on_foot and any(flags.get(k) for k in ('fsd_charging', 'fsd_jump', 'docked', 'landed'))
        if changed or gone or not self._is_in_game_cockpit():
            why, text = 'leaving', pick('추적 중지', 'Tracking stopped')
        else:
            objects = self._objects_around()
            on_ground = tracked.key[0] == GROUND
            if objects is not None:
                target = self._game_target(objects)
                if tracked.target_then == UNREAD:
                    self._tracked_object = tracked = replace(tracked, target_then=target)
                if target is None and tracked.target_then is not None:
                    self._tracked_object = tracked = replace(tracked, target_then=None)
                elif target is not None and target != tracked.target_then:
                    self._tracked_object = self._tracked_seen = None  # the beacon's own line says "Beacon on target"
                    self._point_beacon_afresh()
                    self.record('system', 'tracking_ended', {'why': 'target', 'name': tracked.name})
                    return
                found = self._find_tracked(tracked, objects)
                if found is not None or on_ground:  # the ground does not go away
                    self._tracked_missing_since = None
                    if found is None:
                        self._tracked_seen = None
                    elif found.unit_ruf is not None:  # without a direction the last one stays, and the beacon goes quiet when it is old
                        self._tracked_seen = (found, now)
                elif getattr(self, '_tracked_missing_since', None) is None:
                    self._tracked_missing_since = now
            else:  # nothing was read, so nobody knows whether it is gone
                self._tracked_missing_since = None
            missing = getattr(self, '_tracked_missing_since', None)
            if missing is not None and now - missing >= LOST_S:
                why, text = 'lost', t('추적하던 {name} 사라짐', 'Tracked {name} lost', name=tracked.name)
            self._note_unreadable_scanner(tracked, self._ground_aim() is not None if on_ground else objects is not None, now)
        if why:
            landed = flags.get('landed') and tracked.key[0] == GROUND
            text = self._end_tracking(text)
            if landed:  # that was the point of it, and the game says "Landing Successful"
                return
            self.deliver([self.engine.make_message(text, 60, 'beacon:tracking', scope='status')])
            self.record('system', 'tracking_ended', {'why': why, 'name': tracked.name, 'text': text})

    def _note_unreadable_scanner(self, tracked: Tracked, readable: bool, now: float) -> None:
        """Say once why the beacon went quiet. Behind another window or a panel that is normal, so nothing is said there."""
        in_cockpit = (self._is_game_foreground() and self._read_valid_state('navigation.gui_focus') in (None, 0)
                      and not getattr(getattr(self, 'dashboard_gate', None), 'is_open', False))
        turret_leads = getattr(self, '_turret_leads', None)  # the scanner gives nothing then, and the beacon does without it
        if readable or not in_cockpit or (turret_leads is not None and turret_leads()):
            self._scanner_unread_since = None
            if readable:
                self._scanner_unread_said = False
            return
        if getattr(self, '_scanner_unread_since', None) is None:
            self._scanner_unread_since = now
        if now - self._scanner_unread_since < LOST_S or getattr(self, '_scanner_unread_said', False):
            return
        if not getattr(getattr(self, 'spatial_beacon', None), 'enabled', False):
            return
        self._scanner_unread_said = True
        self._beacon_line_monitor().reset()  # so that its own line says when the beacon is back
        text = (self._why_ground_unread() if tracked.key[0] == GROUND
                else t('위치를 알 수 없음, 추적 중인 {name}의 비콘 멈춤', 'Your position is not known, beacon for the tracked {name} paused', name=tracked.name)
                if tracked.key[0] == FOOT
                else t('스캐너 정보 없음, 추적 중인 {name}의 비콘 멈춤', 'No scanner reading, beacon for the tracked {name} paused', name=tracked.name))
        self.deliver([self.engine.make_message(text, 60, 'beacon:tracking', scope='status')])
        self.record('system', 'tracking_paused', {'name': tracked.name, 'text': text})

    def _without_tracked_obstacle(self, collision: Any) -> Any:
        """The collision reading without the tracked object itself, so that the beacon does not lead around where the pilot wants to go.

        Only the beacon uses this. The spoken obstacle warning still comes.
        """
        tracked, seen = getattr(self, '_tracked_object', None), getattr(self, '_tracked_seen', None)
        hit = getattr(collision, 'impact_local_ruf', None)
        if tracked is None or seen is None or not is_dataclass(collision):
            return collision
        o = next((o for o in self._objects_around() or () if o.key == tracked.key), seen[0])
        if o.unit_ruf is None or o.kind in ('station', GROUND):
            return collision
        cleared = replace(collision, impact_state=0, proximity_state=0)
        if hit is None:  # only "something is near", which has no place. Next to the tracked object it is that.
            return cleared if o.distance_m <= NEAR_M and not collision.impact_state else collision
        size = o.size_m or 0.0
        middle = [u * (o.distance_m + size) for u in o.unit_ruf]
        if math.dist(middle, hit) > max(OWN_SIZE_M, size * ROCK_REACH):
            return collision
        return cleared

    def _seen_from_scoop(self, found: Any) -> tuple[tuple[float, float, float], float] | None:
        """The direction that brings the cargo scoop to tracked cargo, and how far off the path is, where 1 is just good enough.

        The scoop sits below and behind the nose. Flying the nose at a canister pushes it away, which happened on 1 January 2027.
        None while the scoop is in, for everything that can't be scooped, and when nobody knows where the scoop is. Safe on every thread."""
        from native.scaleform.hud.compass_math import cargo_scoop_allowed_m
        from native.surroundings import CARGO, CHUNK, MATERIAL

        place = getattr(getattr(self, '_latest_radar_snap', None), 'scoop_place', None)
        if place is None or found is None or found.kind not in (CARGO, CHUNK, MATERIAL) or self._read_valid_state('controls.cargo_scoop') is not True:
            return None
        way = [u * found.distance_m - p for u, p in zip(found.unit_ruf, place)]
        far = math.hypot(*way)
        if far < 0.1:
            return None
        return (way[0] / far, way[1] / far, way[2] / far), round(math.hypot(way[0], way[1]) / cargo_scoop_allowed_m(far), 3)

    def _tracked_compass_snapshot(self) -> Any:
        """Where the tracked object is, for the beacon. Safe on every thread."""
        tracked, seen = getattr(self, '_tracked_object', None), getattr(self, '_tracked_seen', None)
        if tracked is None or (seen is None and tracked.key[0] != GROUND):
            return None
        if tracked.key[0] == GROUND:
            found, aim = self._find_tracked(tracked, ()), self._ground_aim()
            known = found is not None and aim is not None and not aim.quiet
        else:
            objects = self._objects_around()
            found = self._find_tracked(tracked, objects or ())
            found = found if found is not None and found.unit_ruf is not None else None
            # An object that is not in the list right now keeps its place for a moment, but not across a long gap.
            known = found is not None or (objects is not None and time.monotonic() - seen[1] < LOST_S)
            found = found or seen[0]
            known = known and not (tracked.key[0] == SCOOP and self._scoop_rests(tracked.key))
        from native.radar_bridge import radar_local_to_compass_vector
        from native.scaleform.models import CompassSnapshot
        right, up, forward = found.unit_ruf if found is not None else (0.0, 0.0, 1.0)
        from_scoop = self._seen_from_scoop(found)
        if from_scoop is not None:
            right, up, forward = from_scoop[0]
        vector, azimuth, elevation, off_axis, in_front, aligned = radar_local_to_compass_vector(right, up, forward)
        return CompassSnapshot(
            # The last direction is wrong as soon as the ship turns. Without a reading the beacon is quiet, and not on something else.
            active=known, in_front=in_front, prev_dir=1 if in_front else 3, raw_x=round(right * 1000), raw_y=round(up * 1000),
            vector=vector, azimuth_deg=azimuth, elevation_deg=elevation, off_axis_deg=off_axis, aligned=aligned, validated=True,
            source='tracked', target_name=tracked.name[:1].upper() + tracked.name[1:],
            target_distance=distance_text(found.distance_m) or None if found is not None else None,
            scoop_path_error=from_scoop[1] if from_scoop is not None else None)
