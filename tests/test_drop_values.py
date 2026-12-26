"""The drop values of CockpitHUD on 4.5.0.2, with numbers from the flight to Mawson Dock on 2026-12-23."""
from __future__ import annotations

import struct
import unittest

from elite_access.accessibility import AccessibilityEngine
from elite_access.dashboard import ShipDashboard
from elite_access.i18n import use_language
from native.ship_state import ShipStateHub
from native.ship_state.constants import _COCKPIT_INFO_CTRL_VT_BY_BUILD, cockpit_hud_layout
from native.test_ship_state_hub import _encode_cobra_xor_bool, _encode_cobra_xor_float
from tests.test_cargo_lts_offsets import BUILD_4502, BUILD_ED5A, MOD_BASE, _build_ship_session

CD_SLAB, HUD_OFF = 0x20EB4000000, 0x100


def _session(*, dist: float, dist_max: float, speed: float, speed_max: float, near: bool, slow: bool, aligned: bool,
             approach: bool = True, batch: bool = True):
    sess = _build_ship_session(
        BUILD_4502, cb_cap_rel=0x2D8, cb_used_rel=0x2DC, cb_mass_rel=0x2E8, lts_cnt_rel=0x2E0, lts_lock_rel=0x3AC,
        supports_read_batch=batch,
    )
    raw = sess._heap[CD_SLAB]
    link = struct.unpack_from('<Q', raw, HUD_OFF + 0x270)[0]
    struct.pack_into('<QQ', raw, HUD_OFF + 0x270, 0x1234, link)
    for at, value in ((0x1300, 25_914.0), (0x1320, dist_max), (0x1340, speed_max), (0x1380, dist), (0x13A0, speed)):
        struct.pack_into('<Q', raw, HUD_OFF + at, _encode_cobra_xor_float(value))
    for at, on in ((0x13E0, near), (0x1400, slow), (0x1420, aligned), (0x1440, approach)):
        struct.pack_into('<H', raw, HUD_OFF + at, _encode_cobra_xor_bool(on, 0x5A))
    return sess


READY = {'dist': 999_900.0, 'dist_max': 1_000_000.0, 'speed': 146_200.0, 'speed_max': 1_000_000.0, 'near': True, 'slow': True, 'aligned': True}
CRUISING = {'dist': 189.5e9, 'dist_max': 1_190_000.0, 'speed': 60e6, 'speed_max': 1_010_000.0, 'near': False, 'slow': False, 'aligned': True}


def _read(hub: ShipStateHub, sess):
    snap = hub.read_snapshot(sess, sess.game, include_status=False, include_telemetry=True)
    assert snap is not None and snap.nav_target is not None
    return snap


def _destination_line(snap) -> str:
    dash = ShipDashboard(AccessibilityEngine(), ship_state_snapshot_getter=lambda: snap)
    return {it.id: it.value_text for it in dash._build_category_items('navigation')}['nav.destination']


class DropValues(unittest.TestCase):
    def test_ready_to_drop(self) -> None:
        for lang in ('ko', 'en'):
            for batch in (False, True):
                with self.subTest(lang=lang, batch=batch), use_language(lang):
                    snap = _read(ShipStateHub(), _session(**READY, batch=batch))
                    nav = snap.nav_target
                    self.assertTrue(nav.cruise_approach_active and nav.safe_disengage_ready and nav.distance_in_range)
                    self.assertAlmostEqual(nav.best_distance_m, 999_900.0, delta=1)
                    self.assertAlmostEqual(nav.cruise_speed_max_m_s, 1_000_000.0, delta=1)
                    self.assertIn('Safe disengage ready' if lang == 'en' else '안전 해제 가능', _destination_line(snap))

    def test_each_switch_of_the_game_counts(self) -> None:
        for name in ('near', 'slow', 'aligned', 'approach'):
            with self.subTest(name):
                self.assertFalse(_read(ShipStateHub(), _session(**{**READY, name: False})).nav_target.safe_disengage_ready)

    def test_a_planet_gives_no_drop_message(self) -> None:
        """Around a planet the distance is the one to the orbit, and the game leaves the approach switch off."""
        nav = _read(ShipStateHub(), _session(**READY, approach=False)).nav_target
        self.assertFalse(nav.safe_disengage_ready or nav.distance_in_range)
        self.assertIsNone(nav.best_distance_m)

    def test_slow_down_is_only_said_when_the_ship_would_overshoot(self) -> None:
        with use_language('en'):
            snap = _read(ShipStateHub(), _session(**CRUISING))
            self.assertTrue(snap.nav_target.speed_too_fast)
            self.assertNotIn('Slow down', _destination_line(snap))
            close = _read(ShipStateHub(), _session(**{**CRUISING, 'dist': 200e6}))
            self.assertIn('Slow down', _destination_line(close))

    def test_the_texts_of_whatever_is_ahead_are_not_the_destination(self) -> None:
        self.assertIsNone(cockpit_hud_layout(BUILD_4502).texts)
        self.assertEqual(_read(ShipStateHub(), _session(**READY)).nav_target.target_name, '')

    def test_the_whole_cockpit_is_read_only_once(self) -> None:
        sess, hub, sizes = _session(**READY), ShipStateHub(), []
        # The other display in the cockpit has to be there too, or the reader keeps looking for it.
        struct.pack_into('<Q', sess._heap[CD_SLAB], 0x1600, MOD_BASE + _COCKPIT_INFO_CTRL_VT_BY_BUILD[BUILD_4502])
        plain = sess.read

        def read(addr, size, *args):
            if CD_SLAB <= addr < CD_SLAB + 0x2000:
                sizes.append(size)
            return plain(addr, size, *args)
        sess.read = read
        _read(hub, sess)
        self.assertGreater(max(sizes), 0x100)
        sizes.clear()
        self.assertTrue(_read(hub, sess).nav_target.safe_disengage_ready)
        self.assertLess(max(sizes), 0x200)

    def test_warnings_come_from_the_cockpit_in_use(self) -> None:
        """After some jumps the cockpit in use is the second one, and the first keeps its last warnings."""
        for batch in (False, True):
            with self.subTest(batch=batch):
                sess, hub = _session(**READY, batch=batch), ShipStateHub()
                raw = sess._heap[CD_SLAB]
                vt = MOD_BASE + _COCKPIT_INFO_CTRL_VT_BY_BUILD[BUILD_4502]
                layout = cockpit_hud_layout(BUILD_4502)
                live_hud = bytes(raw[HUD_OFF:HUD_OFF + layout.read_size])
                old, new = 0x1990, 0x1990 + 0x6170
                raw.extend(bytes(max(0, 0xC000 - len(raw))))
                struct.pack_into('<Q', raw, 0x48, 0xC000)  # the size of the list
                for at, missiles, torpedoes in ((old, 1, 0), (new, 0, 1)):
                    struct.pack_into('<Q', raw, at, vt)
                    struct.pack_into('<i', raw, at + 0x168, missiles)
                    struct.pack_into('<I', raw, at + 0x16C, torpedoes)
                first = _read(hub, sess).ship_computer
                self.assertEqual((first.missile_alert, first.torpedo_alert), (1, 0))
                # The game moves on to the second cockpit. The first display keeps its type but loses its link.
                raw[HUD_OFF + 0x6170:HUD_OFF + 0x6170 + layout.read_size] = live_hud
                struct.pack_into('<Q', raw, HUD_OFF + layout.lts_ptr, 0)
                for _ in range(3):
                    now = _read(hub, sess).ship_computer
                self.assertEqual((now.missile_alert, now.torpedo_alert), (0, 1))

    def test_ready_does_not_stay_when_reading_fails(self) -> None:
        sess, hub = _session(**READY), ShipStateHub()

        def at(now):
            return hub.read_snapshot(sess, sess.game, include_status=False, include_telemetry=True, now_mono=now).nav_target
        self.assertTrue(at(10.0).safe_disengage_ready)
        good_end = sess.end

        def bad_end():
            good_end()
            return {'validated': False}
        sess.end = bad_end
        self.assertTrue(at(11.0).safe_disengage_ready)  # one missed read is normal
        nav = at(12.5)
        self.assertFalse(nav.safe_disengage_ready or nav.cruise_approach_active)
        self.assertIsNone(nav.best_distance_m)
        self.assertEqual(nav.locked_target_id, 4242)
        sess.end = good_end
        self.assertTrue(at(13.0).safe_disengage_ready)

    def test_the_distance_is_not_given_to_a_selected_ship(self) -> None:
        from types import SimpleNamespace

        from elite_access.ui.reader import _DefaultScaleformReader
        from native.scaleform.models import HudTelemetrySnapshot
        ship = SimpleNamespace(nav_target=_read(ShipStateHub(), _session(**READY)).nav_target)

        def merged(name):
            hud = HudTelemetrySnapshot(speed_text='1', heat_text='1%', heat_warning=False, target_name=name, target_distance=None, validated=True, elapsed_ms=0)
            return _DefaultScaleformReader._merge_hud_with_ship_state(hud, ship, None).target_distance
        self.assertIsNone(merged('Viper'))
        self.assertIsNotNone(merged(None))

    def test_a_planet_ahead_is_still_announced_within_drop_range(self) -> None:
        from elite_access.enhanced_beacon import EnhancedBeaconRouter
        from native.radar_bridge import RadarSnapshot
        from tests.test_enhanced_beacon import _sphere
        from native.scaleform.models import CompassSnapshot
        nav = _read(ShipStateHub(), _session(**READY)).nav_target
        radar = RadarSnapshot(visible=True, spheres=(_sphere(0.0, 0.0, 1.0, 0.3),))
        ahead = CompassSnapshot(active=True, in_front=True, vector=(0.0, 1.0, 0.0), azimuth_deg=0.0, elevation_deg=0.0,
                                off_axis_deg=0.0, aligned=True, validated=True)
        sol = EnhancedBeaconRouter().evaluate(ahead, radar_snap=radar, supercruise=True, nav_target=nav, now_mono=50.0)
        self.assertTrue(sol.detour_active)

    def test_older_versions_keep_their_places(self) -> None:
        old = cockpit_hud_layout(BUILD_ED5A)
        self.assertEqual((old.lts_ptr, old.dist, old.approach, old.near_enough, old.target_kind), (0x270, 0x1168, 0x1228, None, True))
        self.assertEqual(cockpit_hud_layout(None), old)


if __name__ == '__main__':
    unittest.main()
