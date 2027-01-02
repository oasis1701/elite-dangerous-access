"""Scooping: "lined up" has to mean that the canister will reach the scoop."""
from __future__ import annotations

import unittest

from elite_access.beacon_ticks import TickPlanner
from elite_access.enhanced_beacon.models import _clone_compass_snapshot
from elite_access.enhanced_beacon.speech import TurnCountdownMonitor, format_turn_directive
from elite_access.i18n import use_language
from elite_access.spatial_beacon import SpatialCompassBeacon
from native.scaleform.hud.compass_math import (
    cargo_scoop_true_deg,
    cargo_scoop_vector_from_twips,
    format_compass_direction,
)
from native.scaleform.models import CompassSnapshot

# Panel readings (distance, icon x, icon y) recorded on 4.5.0.2, 2026-12-22. Collected at 18 m/s.
HIT = (('119m', 2070, 1648), ('101m', 2040, 1643), ('74m', 1969, 1630), ('52m', 1890, 1608),
       ('38m', 1768, 1583), ('29m', 1633, 1555), ('20m', 1363, 1499))
# Issue 28, steady heading at 8 m/s, missed. Azimuth and elevation were on the old 16 degree scale.
MISS = tuple((d, round(2240 + az / 16 * 1280), round(1680 - el / 16 * 720)) for d, az, el in (
    ('128m', 1.36, -3.89), ('105m', 1.66, -4.27), ('68m', 2.55, -5.76), ('44m', 3.98, -7.18)))


def snapshot(distance: str | None, x: int, y: int) -> CompassSnapshot:
    vec, az, el, off, aligned, in_zone, error = cargo_scoop_vector_from_twips(x, y, distance_text=distance)
    return CompassSnapshot(
        active=True, in_front=True, prev_dir=1, raw_x=x, raw_y=y, vector=vec, azimuth_deg=az, elevation_deg=el,
        off_axis_deg=off, aligned=aligned, validated=True, source='cargo_scoop', scoop_in_range=in_zone,
        scoop_path_error=error, target_name='Canister', target_distance=distance,
    )


class ScoopPathAlignmentTests(unittest.TestCase):
    def beacon(self) -> SpatialCompassBeacon:
        beacon = SpatialCompassBeacon(backend_factory=lambda **_: None, lazy_init=True)
        self.addCleanup(beacon.close)
        beacon.set_enabled(True)
        return beacon

    def test_beacon_stays_locked_on_the_recorded_hit(self):
        beacon = self.beacon()
        for reading in HIT:
            beacon.update_compass(snapshot(*reading))
            self.assertTrue(beacon.status()['locked_aligned'], reading)
            self.assertTrue(snapshot(*reading).scoop_in_range or reading[0] in ('119m', '101m', '74m'), reading)

    def test_beacon_keeps_guiding_on_the_recorded_miss(self):
        beacon = self.beacon()
        for reading in MISS:
            snap = snapshot(*reading)
            beacon.update_compass(snap)
            self.assertFalse(beacon.status()['locked_aligned'], reading)
            self.assertFalse(snap.aligned, reading)
            self.assertFalse(snap.scoop_in_range, reading)

    def test_locked_beacon_sounds_again_when_the_path_starts_to_miss(self):
        beacon = self.beacon()
        beacon.update_compass(snapshot('100m', 2240, 1680))
        self.assertTrue(beacon.status()['locked_aligned'])
        beacon.update_compass(snapshot(*MISS[-1]))
        self.assertFalse(beacon.status()['locked_aligned'])

    def test_ticks_say_below_on_the_recorded_miss(self):
        beacon = self.beacon()
        for reading in MISS:
            beacon.update_compass(snapshot(*reading))
            tick = TickPlanner().plan(
                0.0, elevation_deg=beacon._target_el_deg, in_front=True)
            self.assertEqual(tick.name, 'below', reading)

    def test_capture_zone_is_spoken_only_when_the_path_reaches_the_scoop(self):
        for lang, inside, outside in (('en', 'in capture zone', 'outside capture zone'), ('ko', '포획 구역', '포획 구역 밖')):
            with use_language(lang):
                self.assertTrue(format_compass_direction(snapshot('100m', 2240, 1680)).endswith(inside))
                self.assertTrue(format_compass_direction(snapshot(*MISS[1])).endswith(outside))
                # Close enough to centre from far away, but nobody can tell yet whether it will reach.
                far = snapshot('800m', 2340, 1680)
                self.assertTrue(far.aligned)
                self.assertNotIn(inside, format_compass_direction(far))

    def test_spoken_degrees_are_real_ones(self):
        self.assertAlmostEqual(cargo_scoop_true_deg(16.0), 8.0, places=3)
        with use_language('en'):
            # Recorded: 12.7 m left and 12.4 m below the scoop line at 259 m, 3 degrees each way.
            text = format_turn_directive(snapshot('259m', 1789, 1927), concise=True)
        self.assertEqual(text, 'left 3 degrees, down 3 degrees')

    def test_turn_countdown_speaks_real_degrees(self):
        for lang, expected, distance in (
            ('en', 'Left 8 degrees', '300m'), ('ko', '왼쪽으로 8도', '300m'), ('en', 'Left 8 degrees', None),
        ):
            with self.subTest(lang=lang, distance=distance), use_language(lang):
                monitor, spoken = TurnCountdownMonitor(step_cooldown_s=0.35), []
                for i, x in enumerate((640, 900, 1000, 1080, 1160)):  # 20 down to 13.5 on the doubled scale
                    spoken.append(monitor.update(snapshot(distance, x, 1680), now_mono=10.0 + i * 0.5))
                self.assertIn(expected, [s[0] for s in spoken if s])

    def test_a_detour_drops_the_path_error(self):
        snap = snapshot(*MISS[0])
        self.assertIsNotNone(snap.scoop_path_error)
        self.assertIsNone(_clone_compass_snapshot(snap, (0.5, 0.8, 0.0)).scoop_path_error)

    def test_unreadable_distances_fall_back_to_the_panel(self):
        for text in (',m', '1,2m', '', '3.2Mm', None):
            self.assertIsNone(snapshot(text, 2240, 1680).scoop_path_error, text)
        self.assertIsNotNone(snapshot('1,250m', 2240, 1680).scoop_path_error)

    def test_without_a_distance_the_panel_position_still_decides(self):
        snap = snapshot(None, 2240, 1680)
        self.assertIsNone(snap.scoop_path_error)
        self.assertTrue(snap.aligned)
        self.assertTrue(snap.scoop_in_range)


if __name__ == '__main__':
    unittest.main()
