"""Leading the driver along a planned route: when to plan, what to say, and where the beacon points.

The route stays in the coordinates of the ground it was planned on. The position of the SRV never jumps, and the turn of that ground
leads from one to the other, so nothing has to be planned again when the game moves the origin of the ground.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
from typing import Callable

from ..i18n import pick, t
from ..ground_map import GroundView, Pose, Turn, Vec3
from .raised import Raised
from .route import AIM_M, Point, Route, RouteFollower, plan_route
from .shot import Shot, find_way
from .walls import Walls

# These numbers are our own choices, except for the 15 meters, which were agreed with the owner.
OFF_M = 15.0
GOES_ON_M = 60.0  # this near to the end of an unfinished route, the next piece is planned
MOVED_M = 40.0  # a goal that has moved this far needs a new plan
PLAN_AGAIN_S = 4.0
LOOKS_AHEAD_M = 60.0  # a rock that turns up on the route within this needs a new plan
LOOK_STEP_M, LEAVES_M = 0.5, 4.0
BESIDE_M = 1.5  # the room the SRV needs to a side while it steers for a point
THERE_M, PAST_M = 2.5, 1.0  # the end of the route is this near, or this little of it is left beside the SRV
SLOW_S = 1.0  # without a result for this long, the driver hears that there is something going on


@dataclass(frozen=True)
class Goal:
    key: tuple
    position: Vec3  # in the coordinates of the SRV's position
    shot: bool = False  # whether the way leads to a place with a clear shot at it, and not to the thing itself
    farthest_m: float = 1000.0  # from where the game still selects it

    @property
    def entity(self) -> int | None:
        return self.key[1] if self.key[0] == 'part' else None


@dataclass(frozen=True)
class _Plan:
    route: Route | None
    turn: Turn
    goal: Goal
    is_free: Callable[[Point, Point], bool] | None = None


def route_line(route: Route, shot: bool = False) -> str:
    far = f'{10 * round(route.length_m / 10.0):,}'
    if shot:
        return t('사격 위치까지 경로, {far}미터', 'Route to a clear shot, {far} meters', far=far)
    if route.complete:
        return t('경로, {far}미터', 'Route, {far} meters', far=far)
    return t('경로, {far}미터, 이후 알 수 없음', 'Route, {far} meters, then not known', far=far)


def no_route_line(shot: bool = False) -> str:
    if shot:
        return pick('사격 가능한 위치 없음', 'No clear shot found')
    return pick('경로를 찾을 수 없음', 'No route found')


class RouteGuide:
    """``aside`` runs the planning on another thread. ``azimuth`` may be asked from any thread."""

    def __init__(self, aside: Callable[[Callable[[], None]], None]) -> None:
        self._aside, self._lock = aside, threading.RLock()
        self.on = False
        self._forget()

    def _forget(self) -> None:
        self._solids: tuple | None = None
        self._unlooked = False  # whether these came after the last look along the route
        self._field: object = None
        self._stop: threading.Event | None = None  # of the planning that is under way
        self._result: tuple[threading.Event, _Plan] | None = None
        self._plan: _Plan | None = None
        self._follower: RouteFollower | None = None
        self._asked_at = -math.inf
        self._waits_since: float | None = None
        self._quiet = False
        self.goal: Goal | None = None

    def switch_on(self, goal: Goal, view: GroundView, gravity_g: float | None, now: float, *, quiet: bool = False, solids: tuple | None = None) -> None:
        """``quiet`` leaves out the line about the first plan, but not that there is no way."""
        with self._lock:
            self.switch_off()
            self.on, self._quiet = True, quiet
            self._waits_since = None if quiet else now
            self._solids = solids
            self._start(goal, view, gravity_g, now)

    def switch_off(self) -> None:
        with self._lock:
            if self._stop is not None:
                self._stop.set()
            self.on = False
            self._forget()

    def _start(self, goal: Goal, view: GroundView, gravity_g: float | None, now: float) -> None:
        if self._stop is not None:
            self._stop.set()
        stop = self._stop = threading.Event()
        self._asked_at, self.goal, solids = now, goal, self._solids
        x, y, z = view.to_grid.point(goal.position)

        def plan() -> None:
            walls = Walls(solids, view.to_grid, (view.x, y, view.z)) if solids else None
            field = Raised(getattr(view.field, 'field', view.field), walls) if walls is not None else view.field
            self._field = field
            if goal.shot:
                route = find_way(Shot(field, walls or Walls((), view.to_grid), (x, y, z), goal.farthest_m, goal.entity), (view.x, view.z), gravity_g, stop)
            else:
                route = plan_route(field, (view.x, view.z), (x, z), gravity_g, stop, walls)
            if not stop.is_set():
                self._result = (stop, _Plan(route, view.to_grid, goal, _free_lines(field, walls)))

        def plan_safely() -> None:
            try:
                plan()
            except Exception:  # without this the route would stay on and never lead anywhere
                if not stop.is_set():
                    self._result = (stop, _Plan(None, view.to_grid, goal))
                raise
        self._aside(plan_safely)

    def update(self, goal: Goal | None, view: GroundView | None, pose: Pose, gravity_g: float | None, now: float, solids: tuple | None = None) -> list[str]:
        """Take in a finished plan and ask for a new one when it is time. What is to be said comes back."""
        with self._lock:
            if not self.on:
                return []
            said = self._take()
            if solids is not None and solids is not self._solids:
                self._solids, self._unlooked = solids, True
            if self._waits_since is not None and now - self._waits_since >= SLOW_S and self._stop is not None:
                self._waits_since = None
                said.append(pick('계획 중', 'Planning'))
            if self.on and self._stop is None and goal is not None and view is not None and now - self._asked_at >= PLAN_AGAIN_S and (self._is_old(goal, pose) or self._is_blocked()):
                self._start(goal, view, gravity_g, now)
            return said

    def _take(self) -> list[str]:
        if self._result is None or self._result[0] is not self._stop:
            return []
        (_stop, plan), before = self._result, self._plan
        self._result = self._stop = self._waits_since = None
        if plan.route is None:
            self.on = False
            self._forget()
            return [no_route_line(plan.goal.shot)]
        self._plan, self._follower = plan, RouteFollower(plan.route)
        return [route_line(plan.route, plan.goal.shot)] if before is None and not self._quiet else []

    def _is_blocked(self) -> bool:
        """Whether something that was not known at the last plan is on the route."""
        if not self._unlooked or self._plan is None or self._follower is None or not self._solids:
            return False
        self._unlooked = False
        walls = Walls(self._solids, self._plan.turn)
        is_free = _free_lines(Raised(getattr(self._field, 'field', self._field), walls), walls, leaves_m=0.0)  # these points are ahead of the SRV
        points = self._follower.coming(LOOKS_AHEAD_M)
        return any(not is_free(a, b) for a, b in zip(points, points[1:]))

    def is_there(self, pose: Pose) -> bool:
        """Whether the SRV is at the end of the route."""
        with self._lock:
            if self._plan is None or self._follower is None:
                return False
            x, _y, z = self._plan.turn.point(pose.position)
            return math.dist((x, z), self._plan.route.points[-1]) <= THERE_M or self._follower.left_m(x, z) <= PAST_M

    def _is_old(self, goal: Goal, pose: Pose) -> bool:
        if self._plan is None or self._follower is None:
            return True
        x, _y, z = self._plan.turn.point(pose.position)
        if self._follower.off_by(x, z) > OFF_M or math.dist(goal.position, self._plan.goal.position) > MOVED_M:
            return True
        return not self._plan.route.complete and self._follower.left_m(x, z) < GOES_ON_M

    def azimuth(self, pose: Pose) -> float | None:
        """How far to the side the route leads, right above 0. None without a route, and on its last meters, where the goal itself is near."""
        with self._lock:
            if self._plan is None or self._follower is None:
                return None
            x, _y, z = self._plan.turn.point(pose.position)
            if self._follower.left_m(x, z) < AIM_M and not self._plan.goal.shot:
                end = self._plan.route.points[-1]
                # A goal inside a building has a wall around it, so the way up to the end of the route counts.
                if self._plan.is_free is None or self._plan.is_free((x, z), end) or math.dist((x, z), end) < THERE_M:
                    return None
            to_x, to_z = self._follower.aim(x, z, self._plan.is_free)
            nose_x, _up, nose_z = self._plan.turn.direction(pose.nose)
            ahead, right = (to_x - x) * nose_x + (to_z - z) * nose_z, (to_x - x) * nose_z - (to_z - z) * nose_x
            return math.degrees(math.atan2(right, ahead)) if math.hypot(ahead, right) > 1e-3 else None


def _free_lines(field: Raised, walls: Walls | None, leaves_m: float = LEAVES_M) -> Callable[[Point, Point], bool] | None:
    """Whether the SRV can drive straight from one point to another without touching anything."""
    if walls is None:
        return None

    def is_free(a: Point, b: Point) -> bool:
        steps = max(1, math.ceil(math.dist(a, b) / LOOK_STEP_M))
        before = None
        for n in range(steps + 1):
            here = tuple(p + (q - p) * n / steps for p, q in zip(a, b))
            y = field.height(*here)
            # Right at the start there may be a wall beside the SRV, which it is just leaving.
            if y is None or (n * LOOK_STEP_M >= leaves_m and walls.near((here[0], y, here[1]), BESIDE_M)):
                return False
            if before is not None and field.has_step(before[0], here, before[1], y):
                return False
            before = here, y
        return True
    return is_free
