"""Leads to the place near a star where the fuel scoop works, from the dashboard (agreed with the owner, 2026-12-31).

It is tracked like flat ground: the beacon points to it until the pilot picks something else. The pilot flies.
"""
from __future__ import annotations

import math
import time
from typing import Any

from ..enhanced_beacon.planet_guide import IN_THE_WAY_RADII
from ..enhanced_beacon.router import SAME_BODY
from ..enhanced_beacon.scoop_zone import GOOD_BELOW, SCOOPS_BELOW, TURN_BACK_AT, closeness, stops_at_m, way_past
from ..i18n import pick, t
from ..radar_readouts import fuel_and_star, is_scoopable_star_class
from ..star_avoidance import SAFE_SCOOPING_HEAT_CEILING_PCT
from .beacon_line import BeaconSubject
from .object_tracking import SCOOP, Tracked

FULL = 0.995
HEAT_UNREAD_S = 2.0  # our own choice: without the heat nobody can say that it is safe to stay


class ScoopingMixin:
    """Belongs to the worker."""

    _scoop_good_said = False
    _scoop_heat_at = 0.0  # when the heat was known last

    def _scoop_is_tracked(self) -> bool:
        tracked = getattr(self, '_tracked_object', None)
        return tracked is not None and tracked.key[0] == SCOOP

    def _star_to_scoop(self) -> tuple[float, float, float] | None:
        """Right, forward and up to the star, while the beacon really leads past it. Only then may the warnings about this star rest.

        They have to come when the beacon is off or on something else, and for every other star or planet. Safe on every thread.
        """
        tracked, beacon = getattr(self, '_tracked_object', None), getattr(self, 'spatial_beacon', None)
        if (tracked is None or tracked.key[0] != SCOOP or getattr(self, '_beacon_choice', None) is not None
                or beacon is None or not beacon.enabled or self._read_valid_state('warning.interdicted') is True):
            return None
        star = self._star_of(tracked.key, self._objects_around())
        return (star.unit_ruf[0], star.unit_ruf[2], star.unit_ruf[1]) if star is not None else None

    def _scoops_or_nears(self, body: Any) -> bool:
        """Whether this ball of the scanner is the star that the pilot scoops or flies to."""
        if self._read_valid_state('flight.scooping_fuel') is True:
            return True
        star = self._star_to_scoop()
        far = math.hypot(body.x, body.y, body.z) if star is not None and body is not None else 0.0
        return far > 0.0 and (body.x * star[0] + body.z * star[1] + body.y * star[2]) / far >= SAME_BODY

    @staticmethod
    def _star_of(key: tuple, objects: Any) -> Any:
        return next((o for o in objects or () if o.key == key[1] and o.unit_ruf is not None and o.radius_m), None)

    @staticmethod
    def _nearest_star(objects: Any) -> Any:
        stars = [o for o in objects or () if o.kind == 'star' and o.radius_m and o.unit_ruf is not None
                 and o.distance_m <= IN_THE_WAY_RADII * o.radius_m]
        return min(stars, key=lambda o: o.distance_m, default=None)

    def _scoop_place(self, key: tuple, objects: Any) -> Any:
        """The zone as a thing that the beacon can point to. None while the star is not in the list."""
        from native.surroundings import SpaceObject

        star = self._star_of(key, objects)
        if star is None:
            return None
        share = closeness(star.radius_m, star.distance_m)
        return SpaceObject(key, SCOOP, max(0.0, star.distance_m - SCOOPS_BELOW * stops_at_m(star.radius_m)), way_past(star.unit_ruf, share))

    def _scoop_share(self, key: tuple) -> float | None:
        star = self._star_of(key, self._objects_around())
        return closeness(star.radius_m, star.distance_m) if star is not None else None

    def _scoop_rests(self, key: tuple) -> bool:
        """The ship is where it should be, so the beacon has nothing to tell."""
        if self._read_valid_state('flight.scooping_fuel') is not True:
            return False
        share = self._scoop_share(key)
        return share is not None and TURN_BACK_AT <= share <= GOOD_BELOW

    def _too_hot_to_scoop(self) -> bool:
        heat = self._fresh_heat_pct()
        return self._read_valid_state('warning.overheating') is True or (heat is not None and heat >= SAFE_SCOOPING_HEAT_CEILING_PCT)

    # --- the line in the dashboard ----------------------------------------------------------------------------

    def _why_no_scooping(self, star: Any) -> str | None:
        value = self._read_valid_state
        if value('context.vehicle') != 'ship' or value('flight.supercruise') is not True:
            return pick('슈퍼크루즈에서만 가능', 'only in supercruise')
        if self.spatial_beacon is None or not self.spatial_beacon.enabled:
            return pick('비콘이 꺼져 있음', 'the beacon is off')
        known = fuel_and_star(self)
        if known.has_scoop is False:
            return pick('연료 스쿠프 없음', 'no fuel scoop')
        if known.fuel is not None and known.capacity is not None and known.fuel >= FULL * known.capacity:
            return pick('연료 가득 참', 'fuel tank full')
        if star is None:
            return pick('가까운 항성 없음', 'no star close enough')
        system, name = str(value('location.system') or '').casefold(), str(star.name or '').casefold()
        if not system or name not in (system, f'{system} a'):  # only of the star of the arrival is the class known
            return t('{star}의 분류를 알 수 없음', 'class of {star} not known', star=star.name or pick('항성', 'the star'))
        if known.star_class is None:
            return t('{star}의 분류를 알 수 없음', 'class of {star} not known', star=star.name)
        if not is_scoopable_star_class(known.star_class):
            return t('{cls}형 항성, 연료 보충 불가', 'class {cls} star, not scoopable', cls=known.star_class)
        if self._fresh_heat_pct() is None:
            return pick('열을 읽을 수 없음', 'heat not known')
        return pick('함선이 너무 뜨거움', 'ship too hot') if self._too_hot_to_scoop() else None

    def _scoop_guidance_line(self) -> tuple[str, bool]:
        """What the dashboard says, and whether Enter does something."""
        if self._scoop_is_tracked():
            return pick('켜짐', 'on'), True
        star = self._nearest_star(self._objects_around())
        why = self._why_no_scooping(star)
        if why is not None:
            return t('사용 불가, {why}', 'not available, {why}', why=why), False
        return t('꺼짐, {star}', 'off, {star}', star=star.name), True

    def _toggle_scoop_guidance(self) -> str:
        if self._scoop_is_tracked():
            return self._end_tracking(pick('추적 중지', 'Tracking stopped'))
        objects = self._objects_around()
        star = self._nearest_star(objects)
        why = self._why_no_scooping(star)
        if why is not None:
            return t('사용 불가, {why}', 'Not available, {why}', why=why)
        name = pick('스쿠핑 구역', 'scooping zone')
        self._let_go_of_the_star()
        self._scoop_good_said, self._scoop_heat_at = False, time.monotonic()
        self._tracked_object = Tracked((SCOOP, star.key), name, self._game_target(objects), True)
        self._tracked_seen, self._tracked_missing_since = (self._scoop_place(self._tracked_object.key, objects), time.monotonic()), None
        self._scanner_unread_since, self._scanner_unread_said = None, False
        if getattr(self, '_object_list', None) is not None:
            self._object_list.chosen = None  # so that Home stops this, and does not track something that was picked long ago
        self._beacon_choice = None  # the last thing picked gets the beacon
        self._point_beacon_afresh()
        self.record('system', 'scooping_started', {'star': star.name, 'radius_m': star.radius_m, 'distance_m': star.distance_m})
        self._beacon_line_monitor().mark_said(BeaconSubject(('tracked', self._tracked_object.key), name))
        return t('비콘: 스쿠핑 구역, {star}', 'Beacon to the scooping zone, {star}', star=star.name)

    def _let_go_of_the_star(self) -> None:
        """End a way around the star, which would lead away from the zone."""
        lock = getattr(self, '_enhanced_lock', None)
        if lock is None:
            return
        with lock:
            self._planet_stage = None
            for guide, end in ((getattr(self, 'enhanced_router', None), 'forget_way'), (getattr(self, 'planet_guide', None), 'reset')):
                if guide is not None:
                    getattr(guide, end)()

    # --- on the way -------------------------------------------------------------------------------------------

    def _poll_scooping(self) -> None:
        if not self._scoop_is_tracked() or self.engine is None:
            return
        now, scoops, known = time.monotonic(), self._read_valid_state('flight.scooping_fuel') is True, fuel_and_star(self)
        if self._fresh_heat_pct() is not None:
            self._scoop_heat_at = now
        full = known.fuel is not None and known.capacity is not None and known.fuel >= FULL * known.capacity
        hot, unread = self._too_hot_to_scoop(), now - self._scoop_heat_at >= HEAT_UNREAD_S
        if full or hot or unread:
            self._tracked_object = self._tracked_seen = None
            self._point_beacon_afresh()
            self.record('system', 'tracking_ended', {'why': 'full' if full else 'hot' if hot else 'heat unread', 'name': 'scooping zone'})
            # While the ship scoops, other monitors speak about a full tank and about heat. The beacon's own line says where it points now.
            if not full and (unread or not scoops):
                text = pick('함선이 너무 뜨거움, 스쿠핑 구역 안내 종료', 'Ship too hot, beacon off the scooping zone') if hot else pick(
                    '열을 읽을 수 없음, 스쿠핑 구역 안내 종료', 'Heat not known, beacon off the scooping zone')
                self.deliver([self.engine.make_message(text, 70, 'scooping:ended', scope='status')])
            return
        share = self._scoop_share(self._tracked_object.key)
        if share is None:
            return
        if not self._scoop_good_said and scoops and TURN_BACK_AT <= share <= GOOD_BELOW:
            self._scoop_good_said = True
            self.deliver([self.engine.make_message(pick('채취 속도 좋음, X를 누르세요', 'Good scooping speed, press X'), 65, 'scooping:good', scope='status')])
            self.record('system', 'scooping_good', {'share': round(share, 4)})
        elif self._scoop_good_said and not scoops and share > SCOOPS_BELOW:
            self._scoop_good_said = False
