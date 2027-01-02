"""The way to a thing for somebody on foot in a hangar, and the distances that are said on it.

It knows nothing about the game. Only left, right and the way along the floor count, never the height. The hangar is one solid thing in
the game's memory, so the walls inside it are not known. The way is straight apart from two places. It goes through the middle of the gate,
and it goes up the steps in the lobby, because the lifts stand on a platform 2 meters high. The platform is not in memory as a thing of its
own either. Its steps are where the owner went up and down at Coelho Station on 28 December 2026, seen from the gate. No other station has
been tried. The distances are agreed with the owner, and all other numbers are our own choices.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Iterable

from ..fine_aim import SignalDirection, View, direction_for_beacon
from ..vectors import Vec3, cross, dot

SHIP, LIFT, GATE, LOBBY = 'ship', 'lift', 'gate', 'lobby'
STEPS_M = (50, 40, 30, 20, 10, 5)
AGAIN_M = 5.0  # who has gone back this far beyond a step hears it again
CLEARLY_NEARER_M = 3.0
GATE_ROOM_M = 2.0  # the way leads to a point this far before the middle of the gate, and to one as far behind it
STAIRS_M, STAIRS_SIDE_M = (17.5, 21.9), -4.1  # from the gate to the foot and to the top of the steps, and how far to the right they are
HALF_UP_M = 1.0
# The button of a lift from the middle of its door at the floor: into the wall, to the right and up. The game had it there in memory when the
# owner stood before it on 28 December 2026, and all doors of a lift are the same thing.
BUTTON_M = (-1.24, 0.76, 1.61)
EYES_M = 1.6  # above the feet
ON_BUTTON_DEG, OFF_BUTTON_DEG = 5.0, 9.0
IN_LINE_M = 1.0  # who is this near to the line through the gate goes straight on


@dataclass(frozen=True)
class FootPose:
    """Where the feet of the player are, straight up, and which way the head points, without its height."""

    entity: int
    position: Vec3
    up: Vec3
    ahead: Vec3
    look: Vec3 | None = None  # where the head really points

    @property
    def looks_up_deg(self) -> float:
        """Below 0 for somebody who looks down."""
        return math.degrees(math.asin(max(-1.0, min(1.0, dot(self.look, self.up))))) if self.look is not None else 0.0


@dataclass(frozen=True)
class Thing:
    kind: str
    entity: int
    place: Vec3


@dataclass(frozen=True)
class Leg:
    kind: str
    points: tuple[Vec3, ...]  # the next one first. All are as high as the player
    left_m: float  # along the points
    azimuth_deg: float  # to the next point, right above 0
    button: Vec3 | None = None  # what has to be looked at there


def _level(way: Vec3, up: Vec3) -> Vec3:
    rise = dot(way, up)
    return tuple(w - rise * u for w, u in zip(way, up))


def _minus(a: Vec3, b: Vec3) -> Vec3:
    return tuple(p - q for p, q in zip(a, b))


@dataclass(frozen=True)
class _Lobby:
    """The gate and the steps behind it, as high as the player."""

    gate: Vec3
    through: Vec3  # from the hangar into the lobby
    right: Vec3
    height_m: float  # of the player above the floor of the hangar

    def at(self, along: float, side: float = 0.0) -> Vec3:
        return tuple(g + along * t + side * r for g, t, r in zip(self.gate, self.through, self.right))

    def along(self, place: Vec3) -> float:
        return dot(_minus(place, self.gate), self.through)

    def side(self, place: Vec3) -> float:
        return dot(_minus(place, self.gate), self.right)


def _way(pose: FootPose, goal: Vec3, lobby: _Lobby | None) -> tuple[Vec3, ...]:
    if lobby is None:
        return (goal,)
    here, there = lobby.along(pose.position), lobby.along(goal)
    # Each passage as whether the player and the goal are behind it, its two ends, and how far to the side it is.
    passages = (
        (here > 0.0, there > 0.0 if abs(there) > 0.1 else here > 0.0, (-GATE_ROOM_M, GATE_ROOM_M), 0.0),  # who goes to the gate itself does not pass it
        # Before the platform and on its edge somebody stands equally far along the lobby, so the height tells where they are.
        (lobby.height_m > HALF_UP_M, there > STAIRS_M[1], STAIRS_M, STAIRS_SIDE_M),
    )
    points: list[Vec3] = []
    for is_behind, has_to_be, ends, side in passages if there > here else passages[::-1]:
        if is_behind != has_to_be:
            before, behind = ends if has_to_be else ends[::-1]
            if points or abs(lobby.side(pose.position) - side) > IN_LINE_M:
                points.append(lobby.at(before, side))
            points.append(lobby.at(behind, side))
    return (*points, goal)


def _leg(pose: FootPose, kind: str, goal: Vec3, lobby: _Lobby | None) -> Leg:
    points = _way(pose, goal, lobby)
    left = sum(math.dist(a, b) for a, b in zip((pose.position, *points), points))
    way = _minus(points[0], pose.position)
    return Leg(kind, points, left, math.degrees(math.atan2(dot(way, cross(pose.up, pose.ahead)), dot(way, pose.ahead))))


def _lobby_of(pose: FootPose, things: list[Thing], floor: list[Thing]) -> _Lobby | None:
    gate, room = (next((i for i, t in enumerate(floor) if t.kind == kind), None) for kind in (GATE, LOBBY))
    if gate is None or room is None:
        return None
    through = _minus(floor[room].place, floor[gate].place)
    length = math.hypot(*through)
    if length < 0.5:
        return None
    through = tuple(c / length for c in through)
    return _Lobby(floor[gate].place, through, cross(pose.up, through), dot(_minus(pose.position, things[gate].place), pose.up))


def legs(pose: FootPose, things: Iterable[Thing], before: dict[str, int]) -> dict[str, Leg]:
    """The way to the nearest thing of each kind, except for the lobby, which is only passed. ``before`` holds which
    one it was the last time, so that two that are equally near do not take turns, and is brought up to date."""
    things = list(things)
    floor = [Thing(t.kind, t.entity, tuple(a + b for a, b in zip(pose.position, _level(_minus(t.place, pose.position), pose.up)))) for t in things]
    lobby = _lobby_of(pose, things, floor)
    buttons = {t.entity: tuple(p + sum(m * way[i] for m, way in zip(BUTTON_M, (lobby.through, lobby.right, pose.up))) for i, p in enumerate(t.place))
               for t in things if t.kind == LIFT} if lobby is not None else {}
    found: dict[str, tuple[Leg, int]] = {}
    for thing in floor:
        if thing.kind == LOBBY:
            continue
        leg = replace(_leg(pose, thing.kind, thing.place, lobby), button=buttons.get(thing.entity))
        far, best = leg.left_m - CLEARLY_NEARER_M * (before.get(thing.kind) == thing.entity), found.get(thing.kind)
        if best is None or far < best[0].left_m - CLEARLY_NEARER_M * (before.get(thing.kind) == best[1]):
            found[thing.kind] = leg, thing.entity
    before.clear()
    before.update({kind: entity for kind, (_leg_, entity) in found.items()})
    return {kind: leg for kind, (leg, _entity) in found.items()}


def button_direction(pose: FootPose, button: Vec3) -> SignalDirection | None:
    """Where a button is for the eyes of the player, for the beacon of the ship."""
    if pose.look is None:
        return None
    way = tuple(b - p - EYES_M * u for b, p, u in zip(button, pose.position, pose.up))
    far, right = math.hypot(*way), cross(pose.up, pose.ahead)
    if far < 0.1:
        return None
    return direction_for_beacon(View(right, cross(pose.look, right), pose.look), tuple(c / far for c in way), ON_BUTTON_DEG, OFF_BUTTON_DEG, 1.5)


class DistanceCalls:
    """Says each distance once on the way."""

    def __init__(self) -> None:
        self._open: set[int] = set()

    def start(self, left_m: float) -> None:
        self._open = {s for s in STEPS_M if s < left_m}

    def call(self, left_m: float) -> int | None:
        passed = {s for s in self._open if left_m <= s}
        self._open = (self._open - passed) | {s for s in STEPS_M if left_m > s + AGAIN_M}
        return min(passed) if passed else None
