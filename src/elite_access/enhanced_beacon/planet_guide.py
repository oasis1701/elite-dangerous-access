"""One decision for every part of the mod: how to reach a destination that is on or near a planet.

The game's compass points straight at the destination, even through the planet. This module says whether
the planet is in between and where to fly instead:

- ``around``: the planet hides the destination. Fly around it at a safe height.
- ``gate``: a port on the ground is in view, but a straight line would come in too flat or too steep. Fly to a
  point above and before the port, from where the descent has a good angle.
- ``away``: the planet hides a destination far beyond it, and the ship is so close that a turn could end in the planet.
  Fly straight away from it first.
- ``descend``: straight to the port.
- ``direct``: the destination is not on the ground and in view, so the compass is right.

The planet's size, the ship's height and the distance to the destination come from the game. A planet that the ship
only passes is known from the part of the game that slows the ship down. The direction to
the planet comes from its sphere on the scanner. The size of that sphere is not to scale (measured
2026-12-23: 13 degrees for a planet that covered 46), so it is not used. Whether something is hidden is our
own calculation, because no mark of the game for it has been found. Vectors are right, forward, up.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any

from ..i18n import t
from .models import GuidedBeaconSolution, _angles_from_unit_vec, _clone_compass_snapshot

Vec = tuple[float, float, float]

# The game's own "Supercruise Assist and Orbit" circled at exactly half the planet's radius (measured 2026-12-23).
AROUND_HEIGHT_RATIO = 0.5
WIDE_HEIGHT_RATIO = 1.0       # our own choice: on the way to somewhere far beyond it, the ship comes in fast and needs room
HIDDEN_BAND = 0.03            # keeps the decision from flickering at the horizon
STATION_MARGIN_DEG = 12.0     # our own choice: room to leave when passing the planet on the way to a station,
STATION_MARGIN_SHARE = 0.6    # and at most this share of how large the planet looks, so that a far one stays small
# The game stopped the ship at 1.10 times the radius of Sharur A 3, three times on 2026-12-24. The rest are our own choices.
CLOSEST_PASS_RATIO = 1.2      # no straight way to a far destination comes closer to the planet's centre than this
FAR_BEYOND_RATIO = 3.0        # a destination this many radii above the planet belongs somewhere else
AWAY_ENTER_RATIO, AWAY_EXIT_RATIO = 1.25, 2.0  # fly away from closer than the first until farther than the second


@dataclass(frozen=True)
class Room:
    """How far to stay from the centre, in radii."""

    closest_pass: float = CLOSEST_PASS_RATIO
    wide_height: float = WIDE_HEIGHT_RATIO
    away_enter: float = AWAY_ENTER_RATIO
    away_exit: float = AWAY_EXIT_RATIO


PLANET_ROOM = Room()
# KNOWN LIMIT: the distance at which the game stops the ship has been measured for one planet and one star only. If an
# emergency stop comes although the beacon was followed, compare it with these numbers first and correct the room below.
#
#   Body         Kind               Radius            Stopped at        In radii
#   Sharur A 3   planet, no ground   70,656,322 m      77,726,952 m     1.100, which is 1.1 radii and 5 km
#   Orna         T star, 1,102 K    118,456,600 m     169,067,776 m     1.427, and the rule behind it is not known
#
# Both distances are the game's own numbers, caught in recordings. It works them out on its stack, where the mod can't
# read them reliably. Hotter and larger stars may have another ratio. A planet to land on was never tried.
#
# After a jump the ship arrived 2.38 radii from Wolfsegen (T), 2.15 from Tarnkappe A (L) and 1.94 from Sharur A (K).
# It need not turn around there, so "away" begins closer than that. All four numbers are our own choices.
STAR_ROOM = Room(closest_pass=1.7, wide_height=2.0, away_enter=1.8, away_exit=2.5)
# Our own choices, after players' advice to descend at about 40 to 45 degrees from 100 to 200 km. To be
# checked against a real glide. The angle is the one at which the ship would arrive at the port.
DESCENT_DEG = 40.0
FLAT_ENTER_DEG, FLAT_EXIT_DEG = 34.0, 24.0
STEEP_ENTER_DEG, STEEP_EXIT_DEG = 60.0, 50.0  # 60 is where the game's own angle scale turned red on Dromi 3 a
GATE_DISTANCE_M = 200_000.0
GATE_RADIUS_RATIO = 0.3       # small moons get a closer gate,
GATE_LEAST_M = 110_000.0      # but not so close that there is no room to turn
GROUND_TOLERANCE = 0.02       # how exactly the port must lie on the surface to count as being on the ground
GROUND_TOLERANCE_FAR = 0.05   # added for each planet radius of distance, because directions are a little inexact
GROUND_CHANGE_AFTER = 8       # readings in a row before a port changes between ground and space
SPEAK_AFTER_S = 1.0
BRIDGE_GAP_S = 3.0            # a missing reading is bridged this long with the last one
REMEMBER_S = 60.0             # and what was said is remembered this long, for example while a panel is open
SPEAK_DISTANCE_BELOW_M = 299_792_458.0


AROUND, GATE, AWAY = 'planet_around', 'planet_gate', 'planet_away'  # kinds of detour that this guide makes
KINDS = {'around': AROUND, 'gate': GATE, 'away': AWAY}


@dataclass(frozen=True)
class PlanetFacts:
    radius_m: float
    height_m: float
    distance_m: float
    name: str | None = None
    on_ground: bool | None = None  # None when the game does not say, and False for a planet without a ground to land on
    planet: str | None = None
    star: bool = False
    only_passing: bool = False  # from supercruise itself, for planets that the ship passes on the way to somewhere else


@dataclass(frozen=True)
class PlanetStep:
    stage: str
    vector: Vec
    text: str | None = None
    came_into_view: bool = False

    @property
    def off_compass(self) -> bool:
        """Whether the beacon must point elsewhere than the game's compass."""
        return self.stage in KINDS


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _mix(a: Vec, ka: float, b: Vec, kb: float) -> Vec:
    return (a[0] * ka + b[0] * kb, a[1] * ka + b[1] * kb, a[2] * ka + b[2] * kb)


def _unit(v: Vec) -> Vec | None:
    size = math.sqrt(_dot(v, v))
    return (v[0] / size, v[1] / size, v[2] / size) if size > 1e-6 else None


def _across(v: Vec, axis: Vec) -> Vec | None:
    """The part of ``v`` at a right angle to ``axis``, or None when there is hardly any."""
    rest = _mix(v, 1.0, axis, -_dot(v, axis))
    return _unit(rest) if _dot(rest, rest) > 0.01 else None


def horizon_distance_m(radius_m: float, height_m: float) -> float:
    return math.sqrt(max(0.0, (radius_m + height_m) ** 2 - radius_m ** 2))


def arrival_angle_deg(radius_m: float, height_m: float, distance_m: float) -> float:
    """The angle above the ground at which a pilot at the port would see the ship."""
    centre = radius_m + height_m
    return math.degrees(math.asin(max(-1.0, min(1.0, (
        centre ** 2 - radius_m ** 2 - distance_m ** 2) / (2.0 * radius_m * distance_m)))))


class PlanetGuide:
    """Follows one approach. Not thread-safe; the caller holds its lock."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.stage: str | None = None
        self._name: str | None = None
        self._hidden = self._leaving = self._far = False
        self._too_steep = False
        self._ground: bool | None = None
        self._ground_doubts = 0
        self._new_since: float | None = None
        self._said_stage: str | None = None
        self._was_hidden = False
        self._facts: PlanetFacts | None = None
        self._facts_at = self._seen_at = -math.inf

    def forget_said(self) -> None:
        """The last words did not reach the pilot, so say where the destination is once somebody listens."""
        self._said_stage = None
        self._new_since = -math.inf

    def update(self, facts: PlanetFacts | None, down: Vec | None, target: Vec | None, *, now: float) -> PlanetStep | None:
        """Return where to fly, or None when the planet does not matter or the numbers do not fit together."""
        down = _unit(down) if down is not None else None
        target = _unit(target) if target is not None else None
        if facts is not None and min(facts.radius_m, facts.height_m, facts.distance_m) <= 0.0:
            facts = None
        if facts is not None and facts.name != self._name:
            self.reset()
            self._name = facts.name
        if facts is not None:
            self._facts, self._facts_at = facts, now
        elif now - self._facts_at <= BRIDGE_GAP_S:
            facts = self._facts
        if facts is None or down is None or target is None:
            if now - self._seen_at > REMEMBER_S:
                self.reset()
            return None
        self._seen_at = now
        room = STAR_ROOM if facts.star else PLANET_ROOM
        radius, centre, distance = facts.radius_m, facts.radius_m + facts.height_m, facts.distance_m
        from_centre = _mix(target, distance, down, -centre)
        above_ground = math.sqrt(_dot(from_centre, from_centre)) / radius - 1.0
        tolerance = GROUND_TOLERANCE + GROUND_TOLERANCE_FAR * distance / radius
        if above_ground < -3.0 * tolerance:  # deep underground: the scanner's sphere is another body
            return None
        far = above_ground > FAR_BEYOND_RATIO
        if facts.only_passing and not far:
            return None  # close to a planet to land on, the game gives exact numbers for it
        # Something in a low orbit can belong to the same planet as a port, so the game's word is only a hint.
        on_ground = not far and facts.on_ground is not False and self._settle_ground(
            abs(above_ground) <= tolerance * (1.5 if facts.on_ground else 1.0))

        horizon = horizon_distance_m(radius, facts.height_m)
        hidden = distance > horizon * (1.0 - HIDDEN_BAND if self._hidden else 1.0 + HIDDEN_BAND)
        if hidden and not on_ground:
            planet_deg = math.degrees(math.asin(radius / centre))
            apart_deg = math.degrees(math.acos(max(-1.0, min(1.0, _dot(down, target)))))
            blocked_deg = planet_deg + min(STATION_MARGIN_DEG, STATION_MARGIN_SHARE * planet_deg)
            if far:
                blocked_deg = max(blocked_deg, math.degrees(math.asin(min(1.0, room.closest_pass * radius / centre))) + 2.0)
            hidden = apart_deg < blocked_deg + (3.0 if self._hidden else 0.0)
        self._hidden, self._far = hidden, far
        self._leaving = far and hidden and centre < radius * (room.away_exit if self._leaving else room.away_enter)

        if self._leaving:
            stage, vector = 'away', (-down[0], -down[1], -down[2])
        elif hidden:
            stage, vector = 'around', self._around(radius, centre, down, target, room.wide_height if far else AROUND_HEIGHT_RATIO)
        elif on_ground:
            stage, vector = self._approach(facts, down, target, from_centre)
        else:
            stage, vector = 'direct', target
        text, came_into_view = self._speak(stage, facts, on_ground, now)
        self.stage = stage
        return PlanetStep(stage, vector, text, came_into_view)

    def _settle_ground(self, looks_grounded: bool) -> bool:
        """Keep to the first answer until enough readings in a row speak against it."""
        if self._ground is None:
            self._ground = looks_grounded
        self._ground_doubts = self._ground_doubts + 1 if looks_grounded != self._ground else 0
        if self._ground_doubts >= GROUND_CHANGE_AFTER:
            self._ground, self._ground_doubts = looks_grounded, 0
        return self._ground

    @staticmethod
    def _around(radius: float, centre: float, down: Vec, target: Vec, height_ratio: float) -> Vec:
        """Along the planet towards the side where the destination comes into view first."""
        side = _across(target, down) or _across((0.0, 1.0, 0.0), down) or _across((0.0, 0.0, 1.0), down) or (1.0, 0.0, 0.0)
        safe = radius * (1.0 + height_ratio)
        if centre >= safe:
            from_down = math.asin(safe / centre)
        else:
            from_down = math.pi / 2 + math.radians(20.0) * min(1.0, 1.5 * (safe - centre) / (safe - radius))
        return _mix(down, math.cos(from_down), side, math.sin(from_down))

    def _approach(self, facts: PlanetFacts, down: Vec, target: Vec, from_centre: Vec) -> tuple[str, Vec]:
        angle = arrival_angle_deg(facts.radius_m, facts.height_m, facts.distance_m)
        gate_m = min(GATE_DISTANCE_M, max(GATE_LEAST_M, GATE_RADIUS_RATIO * facts.radius_m))
        self._too_steep = angle > (STEEP_ENTER_DEG if self.stage == 'descend' else STEEP_EXIT_DEG)
        flat = angle < (FLAT_EXIT_DEG if self.stage == 'descend' else FLAT_ENTER_DEG)
        # Closer than the gate there is no room left to climb for a better angle.
        if not self._too_steep and (not flat or facts.distance_m <= 1.2 * gate_m):
            return 'descend', target
        up = _unit(from_centre)
        away = _across(_mix(target, -1.0, target, 0.0), up) if up else None
        if up is None or away is None:  # straight above the port, so any way out will do
            away = _across((0.0, 1.0, 0.0), down) or _across((0.0, 0.0, 1.0), down)
        if up is None or away is None:
            return 'descend', target
        lean = math.radians(DESCENT_DEG)
        gate = _mix(up, gate_m * math.sin(lean), away, gate_m * math.cos(lean))
        vector = _unit((
            target[0] * facts.distance_m + gate[0],
            target[1] * facts.distance_m + gate[1],
            target[2] * facts.distance_m + gate[2],
        ))
        return ('gate', vector) if vector is not None else ('descend', target)

    def _speak(self, stage: str, facts: PlanetFacts, on_ground: bool, now: float) -> tuple[str | None, bool]:
        """Say a new stage once it has lasted a moment, so that a short flicker stays silent."""
        if stage != self.stage:
            self._new_since = now
        if self._new_since is None or now - self._new_since < SPEAK_AFTER_S:
            return None, False
        self._new_since = None
        if stage == self._said_stage:
            return None, False
        first, before = self._said_stage is None, self._said_stage
        self._said_stage = stage
        name, to = facts.name or t('목적지', 'The destination'), facts.name or t('목적지', 'the destination')
        if stage in ('around', 'away') and self._far:
            self._was_hidden = True
            planet = facts.planet or t('행성', 'The planet')
            if stage == 'away':
                return t('{planet} 길을 막음, 비콘이 먼저 행성에서 멀어지도록 안내', '{planet} is in the way, beacon guiding you away first', planet=planet), False
            return t('{planet} 길을 막음, 비콘이 우회 안내', '{planet} is in the way, beacon guiding you around it', planet=planet), False
        if stage == 'around':
            self._was_hidden = True
            return t('{name}, 행성 반대편, 비콘이 우회 안내', '{name} is on the far side of the planet, beacon guiding you around', name=name), False
        parts, came_into_view = [], self._was_hidden
        if self._was_hidden:
            self._was_hidden = False
            # Before a descent the beacon leads to a point above the port first, so it is not on the port yet.
            parts.append(t('{name} 보임', '{name} in view', name=name) if stage == 'gate'
                         else t('경로 개방, 비콘: {name}', 'Path clear, beacon on {name}', name=to))
            if facts.distance_m < SPEAK_DISTANCE_BELOW_M:
                parts.append(_distance(facts.distance_m))
        elif first and on_ground:
            parts.append(t('{name}, 행성 이쪽 편', '{name} is on this side of the planet', name=name))
        if stage == 'descend':
            if came_into_view:
                parts.append(t('지금 하강', 'descend now'))
            elif parts:
                parts.append(t('비콘이 그곳을 가리킴, 지금 하강', 'beacon on it, descend now'))
            else:
                parts.append(t('지금 하강, 비콘: {name}', 'Descend now, beacon on {name}', name=to))
        elif stage == 'gate' and self._too_steep and before == 'descend':
            parts.append(t('하강하기에 너무 가까움, 비콘이 지나쳐 가도록 안내', 'Too close to descend, beacon guiding you past the port'))
        return (', '.join(parts) or None), came_into_view


def _distance(metres: float) -> str:
    km = metres / 1000.0
    if km >= 1000.0:
        return t('{v:.1f}메가미터', '{v:.1f} megameters', v=km / 1000.0)
    return t('{v}킬로미터', '{v} kilometers', v=round(km))


def apply_planet_step(solution: GuidedBeaconSolution, step: PlanetStep, compass: Any) -> GuidedBeaconSolution:
    """Point the beacon where the guide says. An obstacle or star that the router steers around comes first."""
    # Beside the planet another planet or moon on the scanner may not turn the ship back.
    first = solution.detour_active and not (step.stage == 'away' and solution.detour_kind in ('planet_body', 'hazard_star'))
    if first or not step.off_compass:
        return replace(solution, planet_stage=step.stage)
    az, el, off, in_front, aligned = _angles_from_unit_vec(step.vector)
    return replace(
        solution, planet_stage=step.stage, guided_vector=step.vector, guided_azimuth_deg=az, guided_elevation_deg=el,
        guided_off_axis_deg=off, guided_in_front=in_front, guided_aligned=aligned,
        guided_snapshot=_clone_compass_snapshot(compass, step.vector), detour_active=True,
        detour_kind=KINDS[step.stage],
    )
