"""The way through a hangar on foot, with the places measured at Coelho Station on 28 December 2026."""
from __future__ import annotations

from dataclasses import replace
import math
import unittest

from elite_access.foot.walk import GATE, LIFT, LOBBY, SHIP, DistanceCalls, FootPose, Thing, button_direction, legs
from elite_access.vectors import cross

UP = (math.sqrt(3) / 2, -0.5, 0.0)
ACROSS = cross(UP, (0.0, 0.0, 1.0))  # to the right of somebody who looks at the gate
BOARDING = Thing(SHIP, 1, (0.0, 0.0, 0.0))
GATE_AT, LOBBY_AT = Thing(GATE, 2, (0.0, 0.0, 29.5)), Thing(LOBBY, 3, (0.0, 0.0, 35.5))
LEFT_LIFT, RIGHT_LIFT = (Thing(LIFT, number, tuple(side * a + 2.0 * u for a, u in zip(ACROSS, UP))[:2] + (61.0,)) for number, side in ((4, -2.0), (5, 2.0)))
HANGAR = (BOARDING, GATE_AT, LOBBY_AT, LEFT_LIFT, RIGHT_LIFT)


def at(along, side=0.0, turned=0.0):
    """Somebody this far towards the gate and to the right, turned to the right by so many degrees."""
    turn = math.radians(turned)
    ahead = tuple(math.sin(turn) * a + math.cos(turn) * z for a, z in zip(ACROSS, (0.0, 0.0, 1.0)))
    high = max(0.0, min(2.0, (along - 48.0) * 0.8)) if along > 50 or side < -3 else 0.0  # the platform with the lifts, and its steps
    return FootPose(9, tuple(side * a + along * z + high * u for a, z, u in zip(ACROSS, (0.0, 0.0, 1.0), UP)), UP, ahead, ahead)


class WayTests(unittest.TestCase):
    def along(self, leg):
        """The points of a way as meters along the hangar and to the right."""
        return [(round(p[2], 1), round(sum(a * b for a, b in zip(p, ACROSS)), 1)) for p in leg.points]

    def test_from_the_ship_through_the_gate_and_up_the_steps_to_the_lift(self):
        leg = legs(at(0), HANGAR, {LIFT: LEFT_LIFT.entity})[LIFT]
        self.assertEqual(self.along(leg), [(31.5, 0.0), (47.0, -4.1), (51.4, -4.1), (61.0, -2.0)])
        self.assertAlmostEqual(leg.azimuth_deg, 0.0, 3)
        self.assertAlmostEqual(leg.left_m, 31.5 + math.hypot(15.5, 4.1) + 4.4 + math.hypot(9.6, 2.1), 0)

    def test_the_same_way_back(self):
        leg = legs(at(59, side=-2.5, turned=180), HANGAR, {})[SHIP]
        self.assertEqual(self.along(leg), [(51.4, -4.1), (47.0, -4.1), (31.5, 0.0), (27.5, 0.0), (0.0, 0.0)])

    def test_who_stands_before_the_middle_of_the_platform_is_led_to_the_steps(self):
        """The owner got stuck there on 28 December 2026."""
        leg = legs(at(49.0, side=-1.5), HANGAR, {})[LIFT]
        self.assertEqual(self.along(leg)[0], (47.0, -4.1))
        self.assertLess(leg.azimuth_deg, -90)

    def test_on_the_steps_it_leads_on_and_not_back(self):
        for along in (47.5, 49.0, 49.4, 50.5):
            self.assertLess(abs(legs(at(along, side=-4.4), HANGAR, {})[LIFT].azimuth_deg), 25, along)
            self.assertLess(abs(legs(at(along, side=-4.4, turned=180), HANGAR, {})[SHIP].azimuth_deg), 25, along)

    def test_right_in_the_gate_it_leads_on_and_not_back(self):
        for along in (28.0, 29.4, 29.6, 31.0):
            self.assertLess(abs(legs(at(along), HANGAR, {})[LIFT].azimuth_deg), 20, along)

    def test_beside_the_gate_the_way_leads_in_front_of_it_first(self):
        leg = legs(at(20, side=10), HANGAR, {})[LIFT]
        self.assertEqual(self.along(leg)[:2], [(27.5, 0.0), (31.5, 0.0)])

    def test_who_turns_right_has_the_way_on_the_left(self):
        self.assertAlmostEqual(legs(at(0, turned=40), HANGAR, {})[LIFT].azimuth_deg, -40.0, 3)

    def test_on_the_same_side_of_the_gate_the_way_is_straight(self):
        self.assertEqual(len(legs(at(20, side=8), HANGAR, {})[SHIP].points), 1)

    def test_without_a_lobby_nobody_knows_which_way_the_gate_faces(self):
        self.assertEqual(len(legs(at(0), (BOARDING, GATE_AT, LEFT_LIFT), {})[LIFT].points), 1)

    def test_a_lift_stays_chosen_until_another_is_clearly_nearer(self):
        before, chosen = {}, []
        for side in (0.1, -0.1, 0.1, -0.1):
            legs(at(58, side=side), HANGAR, before)
            chosen.append(before[LIFT])
        self.assertEqual(len(set(chosen)), 1)
        for side, lift in ((6, RIGHT_LIFT), (-6, LEFT_LIFT)):
            legs(at(59, side=side), HANGAR, before)
            self.assertEqual(before[LIFT], lift.entity)

    def test_the_button_of_the_lift_is_where_the_owner_saw_it(self):
        """At 20:53 on 28 December 2026 the picture had it 25 degrees to the right and 2 above the middle."""
        door = Thing(LIFT, 6, tuple(61.0 * z + 6.0 * -a + 2.0 * u for z, a, u in zip((0.0, 0.0, 1.0), ACROSS, UP)))
        pose = at(58.88, side=-5.46, turned=-11)
        leg = legs(pose, (GATE_AT, LOBBY_AT, door), {})[LIFT]
        found = button_direction(pose, leg.button)
        self.assertAlmostEqual(math.degrees(math.atan2(found.vector[0], found.vector[1])), 25.3, delta=1.5)
        self.assertAlmostEqual(math.degrees(math.atan2(found.vector[2], found.vector[1])), 2.2, delta=2.0)  # 2 centimeters of height

    def test_who_looks_down_has_the_button_above(self):
        pose = at(58.9, side=-1.2)
        leg = legs(pose, HANGAR, {LIFT: LEFT_LIFT.entity})[LIFT]
        down = replace(pose, look=tuple(0.5 * a - math.sqrt(3) / 2 * u for a, u in zip(pose.ahead, UP)))
        self.assertAlmostEqual(down.looks_up_deg, -60.0, 3)
        self.assertGreater(button_direction(down, leg.button).elevation_deg, 40)

    def test_without_a_lobby_the_place_of_the_button_is_not_known(self):
        self.assertIsNone(legs(at(0), (LEFT_LIFT,), {})[LIFT].button)
        self.assertIsNone(legs(at(0), HANGAR, {})[SHIP].button)

    def test_height_does_not_count(self):
        high = Thing(LIFT, 4, tuple(p + 3 * u for p, u in zip((0.0, 0.0, 29.5), UP)))
        self.assertAlmostEqual(legs(at(0), (high,), {})[LIFT].left_m, 29.5, 3)

    def test_the_gate_is_a_place_to_go_to_and_the_lobby_is_not(self):
        found = legs(at(0), HANGAR, {})
        self.assertEqual(set(found), {SHIP, LIFT, GATE})
        self.assertEqual(self.along(found[GATE]), [(29.5, 0.0)])

    def test_from_the_lifts_the_gate_is_reached_over_the_steps(self):
        leg = legs(at(59, side=-2.5, turned=180), HANGAR, {})[GATE]
        self.assertEqual(self.along(leg), [(51.4, -4.1), (47.0, -4.1), (29.5, 0.0)])


class DistanceTests(unittest.TestCase):
    def walk(self, start, *distances):
        calls = DistanceCalls()
        calls.start(start)
        return [said for d in distances if (said := calls.call(d)) is not None]

    def test_each_step_once_on_the_way(self):
        self.assertEqual(self.walk(60, *(60 - 0.6 * i for i in range(100))), [50, 40, 30, 20, 10, 5])

    def test_what_is_behind_at_the_start_is_not_said(self):
        self.assertEqual(self.walk(35, 35, 34, 31, 29.9, 22), [30])

    def test_standing_on_a_step_does_not_repeat_it(self):
        self.assertEqual(self.walk(25, 20.1, 19.9, 20.2, 19.8, 20.3, 19.9), [20])

    def test_after_going_back_it_comes_again(self):
        self.assertEqual(self.walk(25, 19, 28, 19), [20, 20])

    def test_a_jump_over_several_steps_says_only_the_last(self):
        self.assertEqual(self.walk(60, 18), [20])


if __name__ == '__main__':
    unittest.main()
