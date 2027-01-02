"""Driving an SRV: joins the ground, the beacon and the object list, and speaks (agreed with the owner, 2026-12-27).

The provider's thread reads the SRV several times a second and tells the beacon at once. Speech comes from the worker's own thread.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import threading
import time
from typing import Any, Callable

from ..combat_audio import CROSSHAIR_LOCK_GAIN, CrosshairState, compute_lock_pan, lock_volume
from ..destination import current_destination
from ..flight_monitor import parse_normal_space_distance_km, parse_percent_value
from ..i18n import pick, t
from ..srv.bearing import level_bearing, turret_direction
from ..srv.drive import Drive, Moment
from ..srv.guide import Goal
from ..srv.shot import ENOUGH, Shot
from ..srv.speech import DriveState
from ..srv.steer_sound import DriveCue
from ..srv.terrain import STANDING_MS
from ..srv.walls import DATALINK
from ..vectors import dot
from ..ui import UIProvider
from .object_tracking import tracked_name

ELSEWHERE = ('elsewhere',)  # the beacon is on something that is not in the object list
LET_GO_S = 1.0  # our own choice: a target that is missing for less than this is still the target
REACHED_M, LEFT_AGAIN_M = 20.0, 40.0  # agreed with the owner
BEACON_FRESH_S = 2.5
GAUGE_FRESH_S = 2.0
TARGET_SETTLE_S = 0.5  # our own choice, shorter than the beacon's own line waits
GRAVITY_AGAIN_S, MOST_GRAVITY_TRIES = 10.0, 6  # our own choice. The display hides the text now and then
PANEL_AGAIN_S = 30.0  # our own choice of how long the place of a destination from the navigation panel holds
LOG_EVERY_S = 1.0
SELECTS_M = {'generator': 48.0, 'shield': 48.0}  # T took the generator of the training at 48 meters and never at 59 or more (28 December 2026)
# A gun that was locked on pointed 0.5 to 2.3 degrees beside the middle of its target, and one that was not 16 degrees or more.
GUN_ON_DEG, GUN_OFF_DEG = 3.0, 4.5
BLOCKED_S = 1.0  # our own choice of how long something has to be in the way before it is said
SHOT_EVERY_S = 0.4  # our own choice of how often to look whether the shot is clear on the way


@dataclass(frozen=True)
class GunSight:
    """What the gun of the SRV points at."""

    key: tuple
    on: bool  # it points at the target
    blocked: bool  # but something stands in between
    side_deg: float  # from the nose to the target


class SrvDriveMixin:
    """Belongs to the worker."""

    _srv_lock = threading.RLock()  # so that no late cue reaches the beacon after the drive has ended, which would keep it silent in flight
    _srv_monitor_active = False
    _srv_drive: Drive | None = None  # exists from the start of a drive until the pilot is somewhere else
    _srv_arrived: tuple | None = None  # the object that was reached, while the beacon rests there
    _srv_gravity: tuple[float, int | None] | None = None  # with the number of the planet it was read at
    _srv_gravity_tries, _srv_gravity_tried = 0, -1e9
    _srv_gauge: tuple[Any, float] | None = None  # the last reading of the gauges, until it was looked at
    _srv_gauge_seen: tuple[Any, float] | None = None
    _srv_target: tuple[tuple | None, float, bool] = (None, 0.0, False)  # what the game has targeted, since when, and whether it was said
    _srv_untargeted_since: float | None = None
    _srv_elsewhere_since: float | None = None
    _srv_logged = 0.0
    _srv_route_always = False  # the setting that leads around steep ground without the key
    _srv_route_for: tuple | None = None  # what the route leads to, or what the pilot wanted no route to
    _srv_panel_goal: tuple[Goal, float] | None = None
    _srv_panel_asked = -1e9
    _srv_aimed_at = -1e9
    _srv_aimed: Goal | None = None  # what the beacon was last on. In turret mode the scanner gives nothing, so this is kept
    _srv_sight: GunSight | None = None
    _srv_blocked: tuple[tuple, float, bool] | None = None  # the target behind something, since when, and whether it was said
    _srv_shot_at, _srv_shot_clear = -1e9, 0  # when it was last looked for, and how often in a row it was clear

    def _sync_srv_monitoring(self, *, vehicle_ctx: str | None, open_screen: bool) -> None:
        """Read the SRV while the pilot drives. ``open_screen`` is a panel, a map or the mod's own dashboard."""
        if not isinstance(self.provider, UIProvider):
            return
        want = vehicle_ctx == 'srv' and not open_screen
        if want and self._srv_drive is None:
            self._srv_drive = Drive(self._drive_aside)
            self._srv_target, self._srv_gravity_tries, self._srv_gauge = (None, 0.0, False), 0, None
        if want != self._srv_monitor_active:
            self._srv_monitor_active = want
            self.provider.set_ground_monitoring('srv', self._on_srv_sample if want else None)
        if vehicle_ctx not in ('srv', None):  # None is a moment in which nobody knows
            self._end_srv_drive()

    def _end_srv_drive(self) -> None:
        with self._srv_lock:
            if self._srv_drive is not None:
                self._srv_drive.close()
                self._srv_panel_goal = self._srv_route_for = None
                self._srv_drive = self._srv_arrived = self._srv_aimed = self._srv_blocked = None
                self._cue_driver(None)
                self._sound_gun(None)

    @staticmethod
    def _drive_aside(work: Callable[[], None]) -> None:
        threading.Thread(target=work, name='elite-srv-ground', daemon=True).start()

    def _on_srv_sample(self, pose: Any, grids: tuple) -> bool:
        """Runs on the provider's thread. True when all grids have to be read again."""
        drive = self._srv_drive
        if drive is None:
            return False
        again = drive.feed(pose, grids, time.monotonic())
        with self._srv_lock:
            if drive.over and drive.pose is not None and self._srv_drive is drive:
                drive.close()
                self._srv_panel_goal = self._srv_route_for = None
                self._srv_drive, self._srv_arrived, self._srv_aimed = Drive(self._drive_aside), None, None
        self._point_drive_beacon()
        return again

    # --- the beacon -------------------------------------------------------------------------------------------

    def _beacon_is_driven(self) -> bool:
        """Whether the sounds for driving have taken over from those for flying. Safe on every thread."""
        drive = self._srv_drive
        return drive is not None and drive.pose is not None

    def _cue_driver(self, cue: DriveCue | None) -> None:
        tell = getattr(getattr(self, 'spatial_beacon', None), 'set_drive_cue', None)
        if callable(tell):
            tell(cue)

    def _point_drive_beacon(self) -> None:
        """Tell the beacon where the destination is for a driver. Safe on every thread."""
        with self._srv_lock:
            drive = self._srv_drive
            if drive is None:
                return
            now = time.monotonic()
            moment, compass = drive.moment(now), self._driver_reading(now)
            if moment is not None and compass is not None:
                on = self._srv_goal(moment, now) if compass.source in ('tracked', 'radar_target') else None
                self._srv_aimed = on or (self._srv_aimed if self._turret_leads() else None)
                self._srv_aimed_at = now
            elif moment is not None and now - self._srv_aimed_at > BEACON_FRESH_S and not self._turret_leads():
                self._srv_aimed = None  # let go of
            if self._turret_leads() and moment is not None:
                self._cue_driver(None)
                self.spatial_beacon.update_compass(self._turret_cue(drive, moment))
            else:
                self._cue_driver(self._drive_cue(drive, now))
            self._sound_gun(self._look_along_the_gun(drive, moment))

    def _turret_leads(self) -> bool:
        """Whether the pilot turns the turret and the beacon has something to aim it at. Safe on every thread."""
        return self._srv_aimed is not None and self._read_valid_state('controls.srv_turret') is True

    def _turret_cue(self, drive: Drive, moment: Moment) -> Any:
        goal = self._srv_aimed
        if goal is None or moment.view is None:
            return None
        shot = self._shot_at(drive, moment, goal)
        return turret_direction(moment.pose, moment.view.to_grid.back(shot.aim), min(shot.own.half) if shot.own is not None else 1.0)

    # --- the gun ----------------------------------------------------------------------------------------------

    def _gun_target(self, moment: Moment) -> Goal | None:
        """What the game has selected. In turret mode the scanner gives nothing, and what the beacon was on takes its place."""
        objects = self._objects_around() or ()
        key = self._game_target(objects)
        found = next((o for o in objects if o.key == key), None) if key is not None else None
        return _goal_of(found, moment) if found is not None else self._srv_aimed if self._turret_leads() else None

    def _look_along_the_gun(self, drive: Drive, moment: Moment | None) -> GunSight | None:
        """Safe on every thread."""
        goal = self._gun_target(moment) if moment is not None and moment.view is not None and moment.pose.gun is not None else None
        if goal is None:
            return None
        shot, to_grid = self._shot_at(drive, moment, goal), moment.view.to_grid
        if shot.own is not None and shot.own.kind == DATALINK:
            return None  # that is scanned and not shot, and the chime of the beacon says when
        if shot.own is not None and shot.own.wrecked:
            return None
        gun, aim = to_grid.point(moment.pose.gun[0]), to_grid.direction(moment.pose.gun[1])
        way = tuple(b - a for a, b in zip(gun, shot.aim))
        far = math.hypot(*way)
        if far < 1.0:
            return None
        off = math.degrees(math.acos(max(-1.0, min(1.0, dot(aim, way) / far))))
        was = self._srv_sight
        on = off <= (GUN_OFF_DEG if was is not None and was.on and was.key == goal.key else GUN_ON_DEG)
        side = level_bearing(tuple(dot(axis, tuple(b - a for a, b in zip(moment.pose.position, goal.position)))
                                   for axis in (moment.pose.right, moment.pose.nose, moment.pose.roof)), moment.pose)
        return GunSight(goal.key, on, on and not shot.reaches(gun), side or 0.0)

    def _sound_gun(self, sight: GunSight | None) -> None:
        """The lock tone of the ship while the gun is on the target and nothing is in between."""
        self._srv_sight = sight
        audio, beacon = getattr(self, 'combat_audio', None), getattr(self, 'spatial_beacon', None)
        flags = getattr(self, '_cached_flight_flags', None) or {}
        strength = self._hit_strength() if sight is not None and sight.on else None
        in_range = strength > 0.0 if strength is not None else not flags.get('weapons_out_of_range', False)
        tone = None
        if sight is not None and sight.on and not sight.blocked and in_range and not flags.get('hud_analysis_mode', False):
            tone = CrosshairState(phase='lock', locked=True, pan=0.0 if self._turret_leads() else compute_lock_pan(sight.side_deg),
                                  gain=CROSSHAIR_LOCK_GAIN * lock_volume(strength))
        if audio is not None:
            audio.update_crosshair(tone if audio.enabled else None)
        settle = getattr(beacon, 'set_combat_state', None)
        if callable(settle):
            settle(yield_to_crosshair=tone is not None and audio is not None and bool(audio.enabled))

    def _blocked_lines(self, now: float) -> list[tuple[str, int, str]]:
        """Say once why there is no tone although the gun is locked on."""
        sight = self._srv_sight
        if sight is None or not sight.blocked:
            if sight is None or sight.on:
                self._srv_blocked = None
            return []
        if self._srv_blocked is None or self._srv_blocked[0] != sight.key:
            self._srv_blocked = sight.key, now, False
        _key, since, said = self._srv_blocked
        if said or now - since < BLOCKED_S:
            return []
        self._srv_blocked = sight.key, since, True
        return [(pick('사선이 막혀 있음', 'Wall in the way'), 60, 'srv:blocked')]

    def _drive_cue(self, drive: Drive, now: float) -> DriveCue | None:
        moment, compass = drive.moment(now), self._driver_reading(now)
        if moment is None or compass is None:
            return None
        if self._srv_arrived is not None and self._picked(compass)[0] in (self._srv_arrived, None, ELSEWHERE):
            return None
        on_route = drive.guide.azimuth(moment.pose)
        if on_route is not None:
            return DriveCue(on_route, drive.slope_deg, abs(moment.pose.forward_ms) >= STANDING_MS)
        side_only = bool(getattr(compass, 'side_only', False))
        azimuth = compass.azimuth_deg if compass.source == 'location_pointer' else level_bearing(compass.vector, moment.pose)
        if azimuth is None:
            azimuth = compass.azimuth_deg
        return DriveCue(azimuth, drive.slope_deg, abs(moment.pose.forward_ms) >= STANDING_MS, side_only)

    def _driver_reading(self, now: float) -> Any:
        """What the beacon is on, or None when it is on nothing."""
        reading, compass = getattr(self, '_latest_scoop_reference', None), getattr(self, '_latest_raw_compass_snap', None)
        if reading is None or now - reading[1] > BEACON_FRESH_S or compass is None or not compass.active:
            return None
        return compass

    def _picked(self, compass: Any) -> tuple[tuple | None, Any]:
        """The key of the object the beacon is on, and the object. The key is None while the scanner does not say."""
        if compass.source not in ('tracked', 'radar_target'):
            return ELSEWHERE, None  # a whole settlement or the arrow of the training
        objects, tracked = self._objects_around() or (), getattr(self, '_tracked_object', None)
        if compass.source == 'tracked':
            key = tracked.key if tracked is not None else None
        else:
            key = self._game_target(objects)
        return key, next((o for o in objects if o.key == key), None)

    # --- the route --------------------------------------------------------------------------------------------

    def _srv_goal(self, moment: Moment, now: float, *, ask: bool = False) -> Goal | None:
        """Where the beacon leads to. None when its distance is not known. ``ask`` may wait for a reading."""
        compass = self._driver_reading(now)
        if compass is None or compass.source == 'location_pointer':
            return None
        if compass.source in ('tracked', 'radar_target'):
            key, found = self._picked(compass)
            if key is None or found is None or found.unit_ruf is None:
                return None
            return _goal_of(found, moment)
        destination, _known = current_destination(self)
        key = ('panel', destination.name if destination is not None else '')
        last = self._srv_panel_goal
        if last is not None and last[0].key == key and (now - last[1] < PANEL_AGAIN_S or not ask):
            return last[0]
        if not ask:
            return None
        self._srv_panel_asked = now
        hud = self.provider.request_hud_snapshot(topic='distance', timeout=0.5) if isinstance(self.provider, UIProvider) else None
        self._refresh_owner_after_blocking_call()
        far = parse_normal_space_distance_km(getattr(hud, 'cruise_distance', None))
        if far is None:
            self._srv_panel_goal = None
            return None
        goal = Goal(key, moment.pose.at(compass.vector, far * 1000.0))
        self._srv_panel_goal = (goal, now)
        return goal

    def _handle_srv_route_hotkey(self) -> None:
        text = self._switch_srv_route(time.monotonic())
        if text:
            self.deliver([self.engine.make_message(text, 55, f'hud:srv_route:{time.monotonic_ns()}', scope='hud_query')])
        self.record('system', 'srv_route', {'text': text})

    def _switch_srv_route(self, now: float) -> str | None:
        """What is to be said at once. A route is said when it is planned."""
        drive = self._srv_drive
        moment = drive.moment(now) if drive is not None else None
        if moment is not None and drive.guide.on:
            drive.guide.switch_off()
            self._point_drive_beacon()
            return pick('경로 끔', 'Route off')
        if moment is None or moment.view is None:
            return pick('지형 알 수 없음', 'Ground not known')
        if self.spatial_beacon is None or not self.spatial_beacon.enabled:
            return pick('비콘이 꺼져 있습니다', 'Beacon is off')
        if self._driver_reading(now) is None:
            return pick('표적도 목적지도 없음', 'No target and no destination')
        goal = self._srv_goal(moment, now, ask=True)
        if goal is None:
            return pick('경로 없음, 거리를 알 수 없음', 'No route, the distance is not known')
        self._srv_route_for = goal.key
        drive.guide.switch_on(goal, moment.view, self._gravity_here(), now, solids=drive.solids)
        return None

    def _handle_srv_shot_hotkey(self) -> None:
        text = self._switch_srv_shot(time.monotonic())
        if text:
            self.deliver([self.engine.make_message(text, 55, f'hud:srv_shot:{time.monotonic_ns()}', scope='hud_query')])
        self.record('system', 'srv_shot', {'text': text})

    def _switch_srv_shot(self, now: float) -> str | None:
        """Lead to a place with a clear shot at what the beacon is on. What is to be said at once. The way is said when it is planned."""
        drive = self._srv_drive
        moment = drive.moment(now) if drive is not None else None
        if moment is not None and drive.guide.goal is not None and drive.guide.goal.shot:
            drive.guide.switch_off()
            self._point_drive_beacon()
            return pick('경로 끔', 'Route off')
        if moment is None or moment.view is None:
            return pick('지형 알 수 없음', 'Ground not known')
        if drive.solids is None:
            return pick('건물 위치를 읽을 수 없음', "Can't read the walls")
        if self.spatial_beacon is None or not self.spatial_beacon.enabled:
            return pick('비콘이 꺼져 있습니다', 'Beacon is off')
        compass = self._driver_reading(now)
        goal = self._srv_goal(moment, now) if compass is not None and compass.source in ('tracked', 'radar_target') else None
        if goal is None:
            return pick('표적 없음', 'No target')
        goal = replace(goal, shot=True, farthest_m=self._selects_from(compass))
        if self._shot_at(drive, moment, goal).is_open(moment.view.x, moment.view.z):
            return pick('사격 가능', 'Clear shot')
        self._srv_route_for, self._srv_arrived, self._srv_shot_clear = goal.key, None, 0
        drive.guide.switch_on(goal, moment.view, self._gravity_here(), now, solids=drive.solids)
        return None

    def _selects_from(self, compass: Any) -> float:
        """How near the SRV has to be for the game to select this thing."""
        _key, found = self._picked(compass)
        return SELECTS_M.get(getattr(found, 'model', None), 1000.0)

    @staticmethod
    def _shot_at(drive: Drive, moment: Moment, goal: Goal) -> Shot:
        view = moment.view
        return Shot(*drive.surroundings(view), view.to_grid.point(goal.position), goal.farthest_m, goal.entity)

    def _shot_lines(self, drive: Drive, moment: Moment, goal: Goal, now: float) -> list[str]:
        """End the way as soon as the shot is clear, so that the beacon is on the target again."""
        if now - self._srv_shot_at < SHOT_EVERY_S or moment.view is None:
            return []
        self._srv_shot_at = now
        shot, view = self._shot_at(drive, moment, goal), moment.view
        self._srv_shot_clear = self._srv_shot_clear + 1 if shot.is_open(view.x, view.z) else 0
        clear = self._srv_shot_clear >= 2
        if not clear and not drive.guide.is_there(moment.pose):
            return []
        clear = clear or shot.share(view.x, view.z) >= ENOUGH
        drive.guide.switch_off()
        self._point_drive_beacon()
        return [pick('사격 가능', 'Clear shot') if clear else pick('여기서는 사격할 수 없음', 'No clear shot from here')]

    def _route_lines(self, drive: Drive, moment: Moment, now: float) -> list[str]:
        compass = self._driver_reading(now)
        ask = self._srv_route_always and self._srv_route_for is None and now - self._srv_panel_asked >= PANEL_AGAIN_S
        goal = self._srv_goal(moment, now, ask=ask) if compass is not None else None
        said = []
        if goal is not None and goal.key != self._srv_route_for:
            was_on = drive.guide.on
            drive.guide.switch_off()
            self._srv_route_for = goal.key if self._srv_route_always else None
            if self._srv_route_always and moment.view is not None and self._srv_arrived != goal.key:
                drive.guide.switch_on(goal, moment.view, self._gravity_here(), now, quiet=True, solids=drive.solids)
            elif self._srv_route_always:
                self._srv_route_for = None  # tried again when the ground is there
            if was_on and not drive.guide.on:
                said.append(pick('경로 끔', 'Route off'))
        if goal is not None and drive.guide.goal is not None and drive.guide.goal.shot:
            goal = replace(goal, shot=True, farthest_m=drive.guide.goal.farthest_m)
            said += self._shot_lines(drive, moment, goal, now)
        said += drive.guide.update(goal, moment.view, moment.pose, self._gravity_here(), now, drive.solids)
        if said or drive.guide.on:
            self._point_drive_beacon()
        return said

    # --- speech -----------------------------------------------------------------------------------------------

    def _gravity_here(self) -> float | None:
        """The gravity that the orbital display last showed for this planet. None is taken as 1 G."""
        gravity, planet = self._srv_gravity or (None, None)
        return gravity if planet == getattr(self, '_planet_here_id', None) else None

    def _ask_for_gravity(self, now: float) -> None:
        """The SRV has the planet display of the ship, with the gravity on it."""
        if self._gravity_here() is not None or self._srv_gravity_tries >= MOST_GRAVITY_TRIES or now - self._srv_gravity_tried < GRAVITY_AGAIN_S:
            return
        self._srv_gravity_tries, self._srv_gravity_tried = self._srv_gravity_tries + 1, now
        found = self.provider.request_orbital_snapshot(timeout=0.5) if isinstance(self.provider, UIProvider) else None
        self._refresh_owner_after_blocking_call()
        gravity = getattr(found, 'gravity_g', None)
        if gravity is not None:
            self._srv_gravity = (gravity, getattr(self, '_planet_here_id', None))

    def _poll_srv_drive(self) -> None:
        drive, now = self._srv_drive, time.monotonic()
        if drive is None or self.engine is None:
            return
        moment = drive.moment(now)
        said = drive.lines(self._gravity_here(), now, self._srv_aimed)
        if moment is None:
            drive.speech.pause()
        else:
            said += self._gauge_lines(drive, moment, now) + self._arrival_lines(now) + self._target_lines(now) + self._blocked_lines(now)
            said += [(text, 55, 'srv:route') for text in self._route_lines(drive, moment, now)]
        for text, priority, key in said:
            self.deliver([self.engine.make_message(text, priority, key, scope='status')])
            self.record('system', 'srv_line', {'text': text})
        if moment is not None and now - self._srv_logged >= LOG_EVERY_S:
            self._srv_logged = now
            cue = self._drive_cue(drive, now)
            aim = self._turret_cue(drive, moment) if self._turret_leads() else None
            self.record('system', 'srv_state', {
                'speed': round(moment.pose.forward_ms, 1), 'slope': None if drive.slope_deg is None else round(drive.slope_deg),
                'lean': None if moment.lean_deg is None else round(moment.lean_deg), 'lights': self._srv_lights(), 'in_the_air': moment.in_the_air, 'ground': moment.known, 'azimuth': None if cue is None else round(cue.azimuth_deg),
                'turret': None if aim is None else [round(aim.off_axis_deg), round(aim.elevation_deg)]})

        if moment is not None:
            self._ask_for_gravity(now)  # last, because it waits for the reader

    def _on_srv_gauge(self, snapshot: Any) -> None:
        """Runs on the provider's thread."""
        self._srv_gauge = (snapshot, time.monotonic())

    def _srv_lights(self) -> list[str | None] | None:
        """The lights for "Board Ship" and the brake. For the log."""
        gauge = self._srv_gauge
        return [gauge[0].board_light, gauge[0].brake_light] if gauge is not None else None  # the log takes no tuples

    def _gauge_lines(self, drive: Drive, moment: Moment, now: float) -> list[tuple[str, int, str]]:
        gauge = self._srv_gauge
        if gauge is None or gauge is self._srv_gauge_seen:
            if gauge is not None and now - gauge[1] > GAUGE_FRESH_S:
                drive.speech.pause()
            return []
        self._srv_gauge_seen, (shown, _at) = gauge, gauge
        if drive.without_pose:  # the pilot may be back in the ship, and these are its gauges then
            drive.speech.pause()
            return []
        hull = parse_percent_value(shown.hull_text)
        return drive.speech.update(DriveState(
            throttle=shown.throttle_desired, hull_pct=None if hull is None else round(hull), forward_ms=moment.pose.forward_ms,
            lean_deg=moment.lean_deg, braking=shown.brake_light not in (None, 'neutral'),
            can_board=None if shown.board_light is None else shown.board_light != 'neutral'), now)

    def _without_srv_echo(self, kind: Any, event: dict[str, Any], messages: list) -> list:
        """The journal reports the hull too, in large steps. While the gauge is read, its line is enough."""
        drive = self._srv_drive
        gauge = self._srv_gauge_seen or self._srv_gauge
        fresh = gauge is not None and time.monotonic() - gauge[1] <= GAUGE_FRESH_S  # it is not read behind a panel or another window
        if kind != 'HullDamage' or event.get('PlayerPilot') is False or drive is None or not drive.speech.knows_hull or not fresh:
            return messages
        return [m for m in messages if m.key != 'ship:hull_damage']

    def _target_lines(self, now: float) -> list[tuple[str, int, str]]:
        """Name what the pilot has targeted. It takes the place of the beacon's own line, which has no name for it."""
        objects = self._objects_around()
        if objects is None:
            return []
        key = self._game_target(objects)
        if key is not None:
            self._srv_untargeted_since = None
            if key != self._srv_target[0]:
                self._srv_target = (key, now, False)
        elif self._srv_target[0] is not None:
            self._srv_untargeted_since = now if self._srv_untargeted_since is None else self._srv_untargeted_since
            if now - self._srv_untargeted_since >= LET_GO_S:
                self._srv_target = (None, now, False)
        if key is None or self._srv_target[2] or now - self._srv_target[1] < TARGET_SETTLE_S:
            return []
        self._srv_target = (key, now, True)
        name, compass, subject = self._target_name(), self._driver_reading(now), None
        if self.spatial_beacon is not None and self.spatial_beacon.enabled and compass is not None and compass.source == 'radar_target':
            subject = self._beacon_subject(now)
        if subject is None:
            return [(t('표적: {name}', 'Target, {name}', name=name or pick('미확인 물체', 'Unknown object')), 50, 'srv:target')]
        self._beacon_line_monitor().mark_said(subject)
        what = t('표적, {name}', 'target, {name}', name=name) if name else subject.text
        return [(t('비콘: {what}', 'Beacon on {what}', what=what), 50, 'srv:target')]

    def _arrival_lines(self, now: float) -> list[tuple[str, int, str]]:
        compass = self._driver_reading(now)
        if compass is None:
            return []
        key, found = self._picked(compass)
        if key != ELSEWHERE:
            self._srv_elsewhere_since = None
            if key is not None and key != self._srv_arrived:
                self._srv_arrived = None
        elif self._srv_arrived is not None:  # one missed reading of the scanner looks the same as a target that was let go
            self._srv_elsewhere_since = now if self._srv_elsewhere_since is None else self._srv_elsewhere_since
            if now - self._srv_elsewhere_since >= LET_GO_S:
                self._srv_arrived = None
                self._point_drive_beacon()
        if found is None:
            return []
        if self._srv_arrived is not None:
            if found.distance_m > LEFT_AGAIN_M:
                self._srv_arrived = None
        elif found.distance_m <= REACHED_M and not (self._srv_drive.guide.goal is not None and self._srv_drive.guide.goal.shot):
            self._srv_arrived = key
            self._srv_drive.guide.switch_off()
            name = tracked_name(self._as_the_pilot_knows_them((found,))[0])
            self._point_drive_beacon()
            return [(t('{name} 도착', 'Reached {name}', name=name), 60, 'srv:reached')]
        self._point_drive_beacon()
        return []


def _goal_of(found: Any, moment: Moment) -> Goal | None:
    if found.unit_ruf is None:
        return Goal(found.key, found.place) if found.place is not None else None
    right, up, ahead = found.unit_ruf
    # The direction is a little older than the pose, so while the SRV turns only the place is right.
    return Goal(found.key, found.place or moment.pose.at((right, ahead, up), found.distance_m))
