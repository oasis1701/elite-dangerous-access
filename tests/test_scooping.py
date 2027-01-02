"""The way to the scooping zone of a star: the game's rule, the flight past the star, the dashboard line and what is said."""
from __future__ import annotations

from dataclasses import replace
import math
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.dashboard import ShipDashboard
from elite_access.enhanced_beacon import EnhancedBeaconRouter
from elite_access.enhanced_beacon.scoop_zone import PASS_AT, SCOOPS_BELOW, closeness, stops_at_m, way_past
from elite_access.i18n import use_language
from elite_access.runtime import scooping
from elite_access.runtime.scooping import ScoopingMixin
from test_beacon_switch import _Ship
from test_object_list import thing

RBS_742 = 347_983_456.0


def star(share=2.0, way=(0.0, 0.0, 1.0), name='RBS 742', radius=RBS_742, number=7):
    return replace(thing('star', number, share * stops_at_m(radius), way, radius_m=radius, name=name), key=('body', number))


class RuleTests(unittest.TestCase):
    def test_the_distances_seen_in_the_game(self):
        self.assertAlmostEqual(stops_at_m(118_456_600.0), 169_067_776.0, delta=1000.0)  # Orna stopped the ship here
        self.assertLess(closeness(RBS_742, 633.2e6), SCOOPS_BELOW + 0.002)  # scooping began here
        self.assertGreater(closeness(947.7e6, 1686.32e6), SCOOPS_BELOW)  # the closest at Alpha Fornacis, without scooping

    def test_a_ship_that_follows_the_ticks_passes_in_the_middle_of_the_zone(self):
        """Fly it: the ship turns ten degrees a second and goes where the nose points."""
        for start in ((0.0, 0.0, 1.0), (0.6, 0.0, 0.8), (0.0, -0.5, 0.866), (0.0, 0.0, -1.0), (-0.9, 0.3, 0.316)):
            for radius in (RBS_742, 947.7e6, 84e6):
                with self.subTest(start=start, radius=radius):
                    stop, at = stops_at_m(radius), [0.0, 0.0, 0.0]
                    middle = [1.9 * stop * v / math.hypot(*start) for v in start]
                    nose, up, nearest = [0.0, 0.0, 1.0], [0.0, 1.0, 0.0], math.inf
                    for _ in range(3000):
                        to = [m - a for m, a in zip(middle, at)]
                        far = math.hypot(*to)
                        nearest = min(nearest, far / stop)
                        right = [up[1] * nose[2] - up[2] * nose[1], up[2] * nose[0] - up[0] * nose[2], up[0] * nose[1] - up[1] * nose[0]]
                        axes = (right, up, nose)
                        way = way_past(tuple(sum(a * b for a, b in zip(axis, to)) / far for axis in axes), far / stop)
                        self.assertAlmostEqual(math.hypot(*way), 1.0, places=6)
                        goal = [sum(w * axis[i] for w, axis in zip(way, axes)) for i in range(3)]
                        off = math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(goal, nose)))))
                        part = 1.0 if off <= 0.0175 else 0.0175 / off
                        nose = [n + part * (g - n) for n, g in zip(nose, goal)]
                        nose = [n / math.hypot(*nose) for n in nose]
                        along = sum(a * b for a, b in zip(up, nose))
                        up = [u - along * n for u, n in zip(up, nose)]
                        up = [u / math.hypot(*up) for u in up]
                        at = [a + 0.003 * stop * n for a, n in zip(at, nose)]
                    self.assertGreater(nearest, 1.2)
                    self.assertLess(nearest, PASS_AT + 0.02)

    def test_the_way_never_leads_to_the_star(self):
        for share in (1.0, 1.1, 1.2, 1.3, 1.5, 3.0, 12.0):
            for way in ((0.0, 0.0, 1.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (0.7071, 0.0, 0.7071)):
                off = math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(way_past(way, share), way))))))
                self.assertGreaterEqual(off + 0.01, math.degrees(math.asin(min(1.0, PASS_AT / share))))
                if share <= 1.15:
                    self.assertGreater(off, 170.0)


class _Scooper(ScoopingMixin, _Ship):
    def __init__(self, *objects, **states):
        super().__init__(*objects, **{'flight.supercruise': True, 'flight.scooping_fuel': False, 'warning.overheating': False,
                                      'location.system': 'RBS 742', **states})
        self.known, self.heat = SimpleNamespace(fuel=7.5, capacity=16.0, has_scoop=True, star_class='M'), 45.0
        self.enhanced_router, self.planet_guide, self._planet_stage = mock.Mock(), mock.Mock(), 'away'
        self._enhanced_lock = mock.MagicMock()

    def _fresh_heat_pct(self):
        return self.heat

    def be(self, share, *, scoops=False, way=(0.0, 0.0, 1.0)):
        before = len(self.spoken)
        self.states['flight.scooping_fuel'] = scoops
        self.see(star(share, way))
        self._poll_scooping()
        self._poll_tracking()
        self._point_beacon_afresh()
        return self.spoken[before:]


class GuidanceTests(unittest.TestCase):
    def setUp(self):
        self.ship = _Scooper(star())
        patcher = mock.patch.object(scooping, 'fuel_and_star', lambda ship: ship.known)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run(self, result=None):
        with use_language('en'):
            return super().run(result)

    def test_the_line_says_what_is_possible_and_why_not(self):
        self.assertEqual(self.ship._scoop_guidance_line(), ('off, RBS 742', True))
        for change, why in (({'has_scoop': False}, 'no fuel scoop'), ({'fuel': 15.95}, 'fuel tank full'), ({'star_class': 'T'}, 'class T star, not scoopable'),
                            ({'star_class': None}, 'class of RBS 742 not known')):
            with self.subTest(why):
                ship = _Scooper(star())
                vars(ship.known).update(change)
                self.assertEqual(ship._scoop_guidance_line(), (f'not available, {why}', False))
                self.assertEqual(ship._toggle_scoop_guidance(), f'Not available, {why}')
                self.assertIsNone(getattr(ship, '_tracked_object', None))
        for ship, why in ((_Scooper(star(), **{'flight.supercruise': False}), 'only in supercruise'), (_Scooper(), 'no star close enough'),
                          (_Scooper(star(40.0)), 'no star close enough'), (_Scooper(star(name='RBS 742 B')), 'class of RBS 742 B not known')):
            with self.subTest(why):
                self.assertEqual(ship._scoop_guidance_line(), (f'not available, {why}', False))
        self.ship.heat = 70.0
        self.assertEqual(self.ship._scoop_guidance_line(), ('not available, ship too hot', False))
        self.ship.heat = None
        self.assertEqual(self.ship._scoop_guidance_line(), ('not available, heat not known', False))
        self.ship.spatial_beacon.enabled = False
        self.assertEqual(self.ship._scoop_guidance_line(), ('not available, the beacon is off', False))

    def test_from_the_dashboard_to_a_full_tank(self):
        ship = self.ship
        self.assertEqual(ship._toggle_scoop_guidance(), 'Beacon to the scooping zone, RBS 742')
        ship.enhanced_router.forget_way.assert_called_once()  # the way around the star would lead away again
        self.assertIsNone(ship._planet_stage)
        self.assertEqual(ship._scoop_guidance_line(), ('on', True))
        self.assertEqual(ship.be(1.9), [])
        beacon = ship._latest_raw_compass_snap
        self.assertEqual((beacon.source, beacon.active), ('tracked', True))
        self.assertAlmostEqual(beacon.off_axis_deg, math.degrees(math.asin(PASS_AT / 1.9)), delta=0.5)
        self.assertEqual(ship._star_to_scoop(), (0.0, 1.0, 0.0))
        self.assertEqual(ship.be(1.48, scoops=True), [])  # it scoops, but slowly
        self.assertTrue(ship._latest_raw_compass_snap.active)
        self.assertEqual(ship.be(1.38, scoops=True), ['Good scooping speed, press X'])
        self.assertFalse(ship._latest_raw_compass_snap.active)  # the ship is where it should be
        self.assertEqual(ship.be(1.37, scoops=True), [])
        ship.known.fuel = 16.0
        self.assertEqual(ship.be(1.36, scoops=True), [])  # another monitor says that the tank is full
        self.assertIsNone(getattr(ship, '_tracked_object', None))

    def test_heat_ends_it_and_enter_stops_it(self):
        self.ship._toggle_scoop_guidance()
        self.ship.heat = 68.0
        self.ship.be(1.25, scoops=True)
        self.assertIsNone(self.ship._tracked_object)
        ship = _Scooper(star())
        ship._toggle_scoop_guidance()
        self.assertTrue(ship._toggle_scoop_guidance().startswith('Tracking stopped'))
        self.assertIsNone(getattr(ship, '_tracked_object', None))

    def test_home_stops_it_although_something_was_chosen_before(self):
        ship = self.ship
        ship._handle_object_hotkey('object_next')
        self.assertIsNotNone(ship._object_list.chosen)
        ship._toggle_scoop_guidance()
        ship._handle_object_hotkey('object_track')
        self.assertTrue(ship.spoken[-1].startswith('Tracking stopped'), ship.spoken[-1])
        self.assertIsNone(ship._tracked_object)

    def test_too_close_the_beacon_speaks_up_and_after_leaving_the_zone_the_line_comes_again(self):
        ship = self.ship
        ship._toggle_scoop_guidance()
        ship.be(1.38, scoops=True)
        ship._scoop_good_said = False
        self.assertEqual(ship.be(1.12, scoops=True), [])  # not the place to stop
        self.assertTrue(ship._latest_raw_compass_snap.active)
        self.assertGreater(ship._latest_raw_compass_snap.off_axis_deg, 170.0)
        ship.be(1.6)
        self.assertEqual(ship.be(1.38, scoops=True), ['Good scooping speed, press X'])


    def test_the_warnings_rest_only_while_the_beacon_leads_to_this_star(self):
        ship = self.ship
        ahead, aside = SimpleNamespace(x=0.0, y=0.0, z=2.0), SimpleNamespace(x=2.0, y=0.0, z=0.0)
        self.assertFalse(ship._scoops_or_nears(ahead))
        ship._toggle_scoop_guidance()
        ship.be(1.9)
        self.assertEqual((ship._scoops_or_nears(ahead), ship._scoops_or_nears(aside), ship._scoops_or_nears(None)), (True, False, False))
        for name, change, back in (('switched to the destination', lambda: setattr(ship, '_beacon_choice', object()), lambda: setattr(ship, '_beacon_choice', None)),
                                   ('beacon off', lambda: setattr(ship.spatial_beacon, 'enabled', False), lambda: setattr(ship.spatial_beacon, 'enabled', True)),
                                   ('interdiction', lambda: ship.states.update({'warning.interdicted': True}), lambda: ship.states.pop('warning.interdicted'))):
            with self.subTest(name):
                change()
                self.assertIsNone(ship._star_to_scoop())
                self.assertFalse(ship._scoops_or_nears(ahead))
                back()
                self.assertIsNotNone(ship._star_to_scoop())

    def test_an_end_that_nothing_else_explains_is_said(self):
        self.ship._toggle_scoop_guidance()
        self.ship.heat = 69.0
        self.assertEqual(self.ship.be(1.7), ['Ship too hot, beacon off the scooping zone'])
        with mock.patch.object(scooping.time, 'monotonic', lambda: self.now):
            self.now = 100.0
            ship = _Scooper(star())
            ship._toggle_scoop_guidance()
            ship.heat = None
            ship._poll_scooping()
            self.assertIsNotNone(ship._tracked_object)
            self.now = 102.5
            ship._poll_scooping()
            self.assertEqual(ship.spoken[-1:], ['Heat not known, beacon off the scooping zone'])
            self.assertIsNone(ship._tracked_object)


class OtherStarsTests(unittest.TestCase):
    def test_only_the_star_to_scoop_is_left_alone(self):
        def ball(x, z, hazard=False):
            far = math.hypot(x, z)
            return SimpleNamespace(x=x, y=0.0, z=z, distance_norm=far, radius=0.4 * far, is_hazard=hazard)

        turned = math.sin(math.radians(40.0)), math.cos(math.radians(40.0))
        way = SimpleNamespace(active=True, source='tracked', vector=(0.0, 1.0, 0.0), target_name='zone', in_front=True, elevation_deg=0.0,
                              azimuth_deg=0.0, off_axis_deg=0.0, aligned=True)
        for other, detour in ((None, False), (ball(0.0, 1.0, hazard=True), True)):
            with self.subTest(other=other):
                wanted = ball(*turned)
                balls = (wanted,) if other is None else (other, wanted)
                router = EnhancedBeaconRouter()
                for step in range(5):
                    solution = router.evaluate(way, radar_snap=SimpleNamespace(visible=True, spheres=balls, primary_body=balls[0]), supercruise=True,
                                               scooping=True, heat_pct=45.0, scoop_star=(turned[0], turned[1], 0.0), now_mono=100.0 + step * 0.2)
                self.assertEqual(bool(router.leading_around), detour, solution)


class DashboardTests(unittest.TestCase):
    def test_a_broken_line_leaves_the_others(self):
        dashboard = ShipDashboard(mock.Mock(), scoop_guidance_getter=mock.Mock(side_effect=RuntimeError), on_toggle_scoop_guidance=mock.Mock())
        items = dashboard._build_category_items('navigation', by_id={})
        self.assertIsNone(items[0].action_name)
        self.assertEqual(items[1].id, 'nav.destination')

    def test_enter_starts_it_and_closes_the_dashboard(self):
        with use_language('en'):
            engine = mock.Mock()
            line, start = mock.Mock(return_value=('off, RBS 742', True)), mock.Mock(return_value='Beacon to the scooping zone, RBS 742')
            dashboard = ShipDashboard(engine, scoop_guidance_getter=line, on_toggle_scoop_guidance=start)
            item = dashboard._build_category_items('navigation', by_id={})[0]
            self.assertEqual((item.label, item.value_text), ('Fuel scoop guidance', 'off, RBS 742'))
            said = []
            with mock.patch.object(dashboard, '_current_item', return_value=([item], 0, item)), \
                    mock.patch.object(dashboard, '_msg', side_effect=lambda text, *_: said.append(text)):
                dashboard._open = True
                self.assertIs(dashboard.handle_command('activate').opened, False)
                self.assertEqual(said, ['Beacon to the scooping zone, RBS 742'])
                line.return_value = ('not available, fuel tank full', False)
                blocked = dashboard._build_category_items('navigation', by_id={})[0]
                self.assertIsNone(blocked.action_name)
