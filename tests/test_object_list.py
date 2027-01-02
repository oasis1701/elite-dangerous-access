"""The list of what is around the ship: order, categories, range, wording, keys, and tracking with the beacon."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import math
import time
import unittest

from elite_access.dashboard_input import DashboardKeyGate
from elite_access.i18n import use_language
from elite_access.object_list import SORT_AGAIN_S, ObjectList, describe, distance_text, label
from elite_access.runtime.beacon_line import BeaconLineMixin
from elite_access.runtime.object_tracking import LOST_S, ObjectTrackingMixin, tracked_name
from elite_access.runtime.radar_compass import RadarCompassMixin
from native.collision_bridge import CollisionSpatialSnapshot
from native.scaleform.models import CompassSnapshot
from native.surroundings import SpaceObject

AHEAD = (0.0, 0.0, 1.0)
DESTINATION = CompassSnapshot(
    active=True, in_front=True, prev_dir=1, raw_x=0, raw_y=0, vector=(-1.0, 0.0, 0.0), azimuth_deg=-90.0,
    elevation_deg=0.0, off_axis_deg=90.0, aligned=False, validated=True, source='compass')


def thing(kind, number, distance, way=AHEAD, **more):
    return SpaceObject((kind, number), kind, distance, way, **more)


EAGLE = thing('ship', 1, 1400.0, (0.6, 0.6, 0.5), model='Eagle')
PIRATE = thing('ship', 2, 2500.0, (0.0, 0.0, -1.0), model='Viper Mk III', affiliation='hostile_red')
ROCK = thing('rock', 3, 800.0, size_m=400.0)
FAR_ROCK = thing('rock', 4, 4000.0, size_m=60.0)
AROUND = (ROCK, EAGLE, PIRATE, FAR_ROCK)


class English(unittest.TestCase):
    def run(self, result=None):
        with use_language('en'):
            return super().run(result)


class Fights(English):
    POLICE = thing('ship', 5, 2000.0, model='Vulture', police=True)
    COBRA = thing('ship', 6, 2400.0, model='Cobra Mk III')
    US = thing('ship', 0, 0.0, own=True)

    def test_whom_a_ship_fights_is_said_in_that_category_only(self):
        cobra = replace(self.COBRA, fighting=True, hit_by=self.POLICE, attacks=self.POLICE)
        police = replace(self.POLICE, fighting=True, attacks=self.COBRA)
        around, moves = (police, cobra, EAGLE), ObjectList()
        said = [moves.change_category(around, 1, float(n)) for n in range(3)]
        self.assertEqual(said, ['Ships in combat, 2. Cobra Mk III, hit by police, 2.4 km, ahead',
                                'Other ships, 3. Eagle, 1.4 km, ahead, right and above', 'Everything, 3. Eagle, 1.4 km, ahead, right and above'])
        moves.change_category(around, 1, 20.0)
        self.assertEqual(moves.step(around, 1, 21.0), 'Police Vulture, attacking Cobra Mk III, 2.0 km, ahead, 2 of 2')

    def test_ships_hit_by_police_come_first_there(self):
        near = replace(EAGLE, fighting=True, hit_by=PIRATE)
        far = replace(self.COBRA, key=('ship', 8), distance_m=5000.0, fighting=True, hit_by=self.POLICE)
        cobra = replace(self.COBRA, fighting=True, hit_by=self.POLICE)
        around, moves = (near, cobra, far), ObjectList()
        said = [moves.change_category(around, 1, 1.0)] + [moves.step(around, 1, 2.0) for _ in range(2)]
        self.assertEqual([s.split(' km')[0] for s in said], ['Ships in combat, 3. Cobra Mk III, hit by police, 2.4', 'Cobra Mk III, hit by police, 5.0',
                                                             'Eagle, hit by Hostile Viper Mk III, 1.4'])
        self.assertTrue(moves.change_category(around, 1, 3.0).startswith('Other ships, 3. Eagle, 1.4 km'))

    def test_the_other_words(self):
        for more, said in (({'attacks': self.US, 'hit_by': self.POLICE}, 'attacking you'), ({'hit_by': self.US}, 'hit by you'),
                           ({'hit_by': EAGLE}, 'hit by Eagle'), ({'hit_by': PIRATE}, 'hit by Hostile Viper Mk III'), ({}, 'under fire')):
            self.assertEqual(describe(replace(self.COBRA, fighting=True, **more), fight=True), f'Cobra Mk III, {said}, 2.4 km, ahead')


class Wording(English):
    def test_name_distance_and_rough_direction(self):
        self.assertEqual(describe(EAGLE), 'Eagle, 1.4 km, ahead, right and above')
        self.assertEqual(describe(PIRATE), 'Hostile Viper Mk III, 2.5 km, behind')
        self.assertEqual(describe(ROCK, tracked=True), 'Large rock, 800 m, ahead, tracked')

    def test_an_empty_rock_says_so_first(self):
        self.assertEqual(describe(replace(ROCK, depleted=True)), 'Depleted large rock, 800 m, ahead')
        self.assertEqual(describe(replace(FAR_ROCK, size_m=None, depleted=True)), 'Depleted rock, 4.0 km, ahead')
        self.assertEqual(tracked_name(replace(ROCK, depleted=True)), 'depleted large rock')

    def test_a_ship_the_scanner_has_not_identified_keeps_its_type_to_itself(self):
        self.assertEqual(describe(thing('ship', 9, 6000.0, model='Eagle', affiliation='unresolved')), 'Unidentified ship, 6.0 km, ahead')

    def test_police_is_said(self):
        self.assertEqual(describe(thing('ship', 9, 2000.0, model='Eagle', police=True)), 'Police Eagle, 2.0 km, ahead')

    def test_things_have_the_words_of_the_game(self):
        for o, said in (
                (thing('wake', 1, 1.0, model='high'), 'High Energy FSD Wake'), (thing('wake', 1, 1.0, model='low'), 'Low Energy FSD Wake'),
                (thing('wake', 1, 1.0, model='high', name="Joe O'Byrne"), "High Wake: Joe O'Byrne"),
                (thing('wake', 1, 1.0, model='low', name='Kaz'), 'Low Wake: Kaz'),
                (thing('wake', 1, 1.0), 'Wake'), (thing('limpet', 1, 1.0, model='collector'), 'Collector Limpet'), (thing('limpet', 1, 1.0), 'Limpet'),
                (thing('cargo', 1, 1.0, name='Gold'), 'Canister (Gold)'), (thing('cargo', 1, 1.0), 'Canister'),
                (thing('cargo', 1, 1.0, name='Occupied Escape Pod', own_name=True), 'Occupied Escape Pod'), (thing('material', 1, 1.0), 'Material'),
                (thing('material', 1, 1.0, name='Focus Crystals'), 'Material (Focus Crystals)'),
                (thing('chunk', 1, 1.0, model='Lepidolite, Gold'), 'Mining Fragment, Lepidolite, Gold'),
                (thing('unknown', 1, 1.0, name='Nav Beacon'), 'Nav Beacon'), (thing('station', 1, 1.0, name='Medical Installation'), 'Medical Installation')):
            with self.subTest(said=said):
                self.assertEqual(label(o), said)

    def test_the_parts_of_a_settlement(self):
        for o, said in (
                (thing('terminal', 1, 1.0, name='Hub Access Terminal'), 'Hub Access Terminal'), (thing('terminal', 1, 1.0), 'Terminal'),
                (thing('building', 1, 1.0), 'Building'), (thing('structure', 1, 1.0, model='generator'), 'Generator'),
                (thing('structure', 1, 1.0, model='shield'), 'Generator shield'), (thing('structure', 1, 1.0, model='hatch'), 'Hatch'),
                (thing('structure', 1, 1.0, model='canister'), 'Canister'), (thing('structure', 1, 1.0, model='silos'), 'Silos'),
                (thing('structure', 1, 1.0, model='crates'), 'Crates'), (thing('structure', 1, 1.0, model='generator', name='Settlement Power Grid'), 'Settlement Power Grid')):
            with self.subTest(said=said):
                self.assertEqual(label(o), said)
        self.assertEqual([tracked_name(thing(kind, 1, 1.0, model=model)) for kind, model in (('building', None), ('structure', 'hatch'))], ['building', 'hatch'])
        self.assertEqual(tracked_name(thing('terminal', 1, 1.0, name='Hub Access Terminal')), 'Hub Access Terminal')

    def test_the_own_ship(self):
        mine = thing('ship', 1, 90.0, model='Sidewinder', own=True, human=True, pilot='ALERIONE')
        self.assertEqual(describe(mine), 'Your ship, 90 m, ahead')
        self.assertEqual(tracked_name(mine), 'your ship')

    def test_the_settlement_is_a_category_of_its_own(self):
        around, parts = ObjectList(), (EAGLE, thing('terminal', 5, 104.0), thing('building', 6, 60.0), thing('structure', 7, 80.0, model='hatch'))
        said = around.change_category(parts, 1, 0.0)
        while not said.startswith(('Settlement', 'Everything')):
            said = around.change_category(parts, 1, 0.0)
        self.assertEqual(said, 'Settlement, 3. Building, 60 m, ahead')

    def test_a_name_inside_a_sentence(self):
        for o, said in ((ROCK, 'large rock'), (EAGLE, 'Eagle'), (thing('wake', 1, 1.0, model='high'), 'High Energy FSD Wake'),
                        (thing('unknown', 1, 1.0, name='Nav Beacon'), 'Nav Beacon'), (thing('unknown', 1, 1.0), 'unknown object')):
            with self.subTest(said=said):
                self.assertEqual(tracked_name(o), said)

    def test_something_nobody_taught_the_mod_is_still_listed(self):
        self.assertEqual(describe(thing('unknown', 9, 300.0, None)), 'Unknown object, 300 m')


class Moving(English):
    def setUp(self):
        self.list = ObjectList()

    def test_nearest_first_and_stays_at_the_ends(self):
        said = [self.list.step(AROUND, 1, 10.0 + i) for i in range(5)]
        self.assertEqual([s.split(',')[0] for s in said], ['Large rock', 'Eagle', 'Hostile Viper Mk III', 'Small rock', 'Small rock'])
        self.assertTrue(said[1].endswith('2 of 4'))
        self.assertTrue(self.list.step(AROUND, -1, 15.0).startswith('Hostile Viper'))

    def test_the_order_holds_while_stepping_and_is_new_after_a_pause(self):
        self.list.step(AROUND, 1, 10.0)
        closer = (ROCK, thing('ship', 2, 100.0, model='Viper Mk III'), EAGLE, FAR_ROCK)
        self.assertTrue(self.list.step(closer, 1, 11.0).startswith('Eagle'))
        self.assertTrue(self.list.step(closer, -1, 12.0 + SORT_AGAIN_S).startswith('Large rock'))
        self.assertTrue(self.list.step(closer, -1, 13.0 + SORT_AGAIN_S).startswith('Viper'))

    def test_what_is_gone_is_passed_over(self):
        self.list.step(AROUND, 1, 10.0)
        self.assertEqual(self.list.step((ROCK, PIRATE, FAR_ROCK), 1, 11.0), 'Hostile Viper Mk III, 2.5 km, behind, 2 of 3')
        self.assertEqual(self.list.step((), 1, 12.0), 'Nothing around')

    def test_empty_categories_are_skipped(self):
        said = [self.list.change_category(AROUND, 1, 10.0) for _ in range(4)]
        self.assertEqual([s.split(',')[0] for s in said], ['Hostile ships', 'Other ships', 'Rocks', 'Everything'])
        self.assertEqual(said[2], 'Rocks, 2. Large rock, 800 m, ahead')

    def test_beacons_and_wrecks_are_other_objects(self):
        self.assertEqual(self.list.change_category((thing('unknown', 1, 300.0, name='Nav Beacon'),), 1, 10.0), 'Other objects, 1. Nav Beacon, 300 m, ahead')

    def test_range_says_how_many_and_what_is_farther(self):
        self.assertEqual(self.list.change_range(AROUND, -1, 10.0), 'Range 10 km, 4 objects')
        self.assertEqual(self.list.change_range(AROUND, -1, 10.0), 'Range 3 km, 3 objects')
        self.assertEqual(self.list.change_range((PIRATE, FAR_ROCK), -1, 10.0), 'Range 1 km. Nothing within 1 km, 2 farther away')
        self.assertEqual(self.list.change_range((PIRATE,), 3, 10.0), 'All in range, 1 object')


class Keys(unittest.TestCase):
    def press(self, gate, vk, **held):
        used = gate.handle_key(vk, True, live_modifiers=(held.get('alt', False), held.get('ctrl', False), held.get('shift', False)))
        gate.handle_key(vk, False)
        return gate.commands.get_nowait() if used else None

    def test_claimed_only_while_there_is_something_to_read(self):
        gate = DashboardKeyGate()
        self.assertIsNone(self.press(gate, 0x22))
        gate.configure(object_keys_active=True)
        self.assertEqual([self.press(gate, 0x22), self.press(gate, 0x21, ctrl=True), self.press(gate, 0x21, shift=True), self.press(gate, 0x24),
                          self.press(gate, 0x23)],
                         ['hud:object_next', 'hud:object_category_previous', 'hud:object_range_up', 'hud:object_track', 'hud:object_where'])
        for held in ({'alt': True}, {'ctrl': True, 'shift': True}):
            self.assertIsNone(self.press(gate, 0x22, **held))
        gate.configure(in_game_blocked=True)
        self.assertIsNone(self.press(gate, 0x22))

    def test_a_held_key_counts_once(self):
        gate = DashboardKeyGate()
        gate.configure(object_keys_active=True)
        self.assertTrue(all(gate.handle_key(0x22, True) for _ in range(5)))
        gate.commands.get_nowait()
        self.assertTrue(gate.commands.empty())


class _Ship(ObjectTrackingMixin, BeaconLineMixin, RadarCompassMixin):
    def __init__(self, objects=AROUND):
        self.states = {'context.vehicle': 'ship', 'navigation.gui_focus': 0}
        self.engine = SimpleNamespace(make_message=lambda text, priority, key, scope: text)
        self.provider, self.spoken, self.dashboard_gate = None, [], DashboardKeyGate()
        self.spatial_beacon = SimpleNamespace(enabled=True)
        self._manual_beacon_enabled, self._last_compass_snap, self._cached_flight_flags = True, DESTINATION, {}
        self.see(objects)

    def see(self, objects):
        self._latest_radar_snap = SimpleNamespace(visible=True, blips=(), surroundings=objects)
        self._latest_radar_snap_mono = time.monotonic()

    def _read_valid_state(self, state_id):
        return self.states.get(state_id)

    def _is_in_game_cockpit(self):
        return True

    def _is_game_foreground(self):
        return True

    def _destination_subject(self, now):
        from elite_access.runtime.beacon_line import BeaconSubject
        return BeaconSubject(('destination', 'coelho'), 'Coelho Station')

    def deliver(self, messages):
        self.spoken += messages

    def record(self, *_args):
        pass

    def press(self, *topics):
        self.spoken = []
        for topic in topics:
            self._handle_object_hotkey(topic)
        return self.spoken[-1]

    def beacon(self):
        return self._resolve_live_compass_snapshot(DESTINATION)

    def poll(self, later=0.0):
        self.spoken = []
        self._poll_tracking(time.monotonic() + later)
        return self.spoken


def with_target(o):
    return tuple(SpaceObject(**{**x.__dict__, 'is_target': x.key == o.key}) for x in AROUND)


class PilotNames(English):
    """The game shows the pilot of a ship only after a scan to the end, and so does the list."""

    SCAN = {'TargetLocked': True, 'Ship': 'viper_mkiv', 'ScanStage': 3, 'PilotName': "$npc_name_decorate:#name=Joe O'Byrne;", 'PilotName_Localised': "Joe O'Byrne"}
    JOE = thing('ship', 1, 1400.0, model='Viper Mk IV', pilot="Joe O'Byrne", affiliation='neutral_orange')
    KAZ = thing('ship', 2, 1500.0, model='Eagle', pilot='Kaz', affiliation='neutral_orange')

    def said(self, ship):
        ship.press('object_category_next', 'object_category_previous')
        return ship.spoken[-1]

    def test_named_after_the_scan_and_only_the_scanned_one(self):
        ship = _Ship((self.JOE, self.KAZ))
        self.assertIn('Viper Mk IV, 1.4 km', self.said(ship))
        ship._note_scanned_pilot('ShipTargeted', {**self.SCAN, 'ScanStage': 2, 'PilotName': None})
        self.assertNotIn('Joe', self.said(ship))
        ship._note_scanned_pilot('ShipTargeted', self.SCAN)
        self.assertIn("Viper Mk IV, Joe O'Byrne, 1.4 km", self.said(ship))
        ship.press('object_next')
        self.assertIn('Eagle, 1.5 km', ship.spoken[-1])

    def test_forgotten_after_leaving(self):
        ship = _Ship((self.JOE,))
        ship._note_scanned_pilot('ShipTargeted', self.SCAN)
        ship._note_scanned_pilot('SupercruiseEntry', {})
        self.assertNotIn('Joe', self.said(ship))

    def test_a_player_is_called_so_without_a_scan(self):
        player = replace(self.KAZ, human=True)
        ship = _Ship((player,))
        self.assertIn('Eagle, player, 1.5 km', self.said(ship))
        self.assertNotIn('Kaz', ship.spoken[-1])
        self.assertNotIn('player', describe(replace(player, affiliation='unresolved')))

    def test_a_ship_the_scanner_lost_is_not_named(self):
        self.assertNotIn('Joe', describe(replace(self.JOE, affiliation='unresolved')))


class Supercruise(English):
    LS = 299_792_458.0
    COBRA = thing('ship', 1, 1.6 * LS, (0.0, 0.0, -1.0), model='Cobra Mk III')
    NEAR = thing('ship', 2, 12.9e6, model='Sidewinder')
    FAR = thing('ship', 3, 634.4 * LS, model='Anaconda')

    def ship(self):
        ship = _Ship((self.NEAR, self.COBRA, self.FAR))
        ship.states['flight.supercruise'] = True
        return ship

    def test_distances_have_the_units_of_the_game(self):
        self.assertEqual([describe(o) for o in (self.NEAR, self.COBRA, self.FAR)],
                         ['Sidewinder, 12.9 megameters, ahead', 'Cobra Mk III, 1.6 light seconds, behind', 'Anaconda, 634 light seconds, ahead'])
        self.assertEqual([distance_text(d) for d in (990_000.0, 0.25 * self.LS, 1989 * self.LS)], ['990 km', '0.25 light seconds', '1,989 light seconds'])

    def test_it_has_its_own_ranges_and_both_are_remembered(self):
        ship = self.ship()
        self.assertEqual([ship.press('object_range_down') for _ in range(3)],
                         ['Range 1,000 light seconds, 3 objects', 'Range 100 light seconds, 2 objects', 'Range 10 light seconds, 2 objects'])
        ship.states['flight.supercruise'] = False
        ship.see(AROUND)
        self.assertEqual(ship.press('object_range_down'), 'Range 10 km, 4 objects')
        ship.states['flight.supercruise'] = None  # unreadable for a moment
        self.assertEqual(ship.press('object_range_down'), 'Range 3 km, 3 objects')
        ship.states['flight.supercruise'] = True
        ship.see((self.FAR,))
        self.assertEqual(ship.press('object_next'), 'Nothing within 10 light seconds, 1 farther away')

    def test_home_moves_the_beacon_until_the_drop(self):
        ship = self.ship()
        self.assertEqual(ship.press('object_next', 'object_next', 'object_track'), 'Beacon on tracked Cobra Mk III')
        self.assertEqual((ship.beacon().source, ship.beacon().target_distance), ('tracked', '1.6 light seconds'))
        self.assertEqual(ship.press('object_where'), '1.6 light seconds, behind, tracked Cobra Mk III')
        ship._cached_flight_flags['supercruise'] = True
        self.assertEqual(ship.poll(), [])
        ship.states['flight.supercruise'] = False
        self.assertEqual(ship.poll(), ['Tracking stopped, beacon on Coelho Station'])

    STAR = thing('star', 1, 679 * LS, name='Sharur A')
    PLANET = thing('planet', 2, 634 * LS, name='Sharur A 4')
    MOON = thing('moon', 3, 6.1e6, name='Sharur A 3 a')

    def bodies(self, event=None):
        ship = _Ship((self.STAR, self.PLANET, self.MOON, self.COBRA))
        ship.states['flight.supercruise'] = True
        ship._note_scanned_pilot(*(event or ('FSDJump', {'Population': 6000})))
        return ship

    def test_stars_and_planets_have_a_category_and_the_beacon(self):
        ship = self.bodies()
        ship.press('object_category_next')
        self.assertEqual(ship.press('object_category_next'), 'Stars and planets, 3. Sharur A 3 a, moon, 6.1 megameters, ahead')
        self.assertEqual(ship.press('object_next'), 'Sharur A 4, planet, 634 light seconds, ahead, 2 of 3')
        self.assertEqual(ship.press('object_track'), 'Beacon on tracked Sharur A 4')
        self.assertEqual(ship.beacon().target_name, 'Sharur A 4')

    def test_a_name_nobody_may_know_yet_is_left_out(self):
        ship = self.bodies(('FSDJump', {'Population': 0}))
        self.assertEqual(ship.press('object_next'), 'Moon, 6.1 megameters, ahead, 1 of 4')
        self.assertEqual(ship.press('object_track'), 'Beacon on tracked moon')
        ship._note_scanned_pilot('Scan', {'BodyName': 'Sharur A 4'})
        self.assertIn('Sharur A 4, planet', ship.press('object_next', 'object_next'))
        self.assertIn('Star, 679 light seconds', ship.press('object_next'))
        ship._note_scanned_pilot('Location', {'StarSystem': 'Sharur'})  # without a population it says nothing new
        ship._note_scanned_pilot('FSSAllBodiesFound', {})
        self.assertIn('Sharur A 4, planet', ship.press('object_previous'))

    def test_an_interdiction_takes_the_beacon_for_as_long_as_it_lasts(self):
        ship = self.ship()
        ship.press('object_next', 'object_track')
        ship._cached_flight_flags['interdicted'] = True
        self.assertEqual(ship.beacon().source, 'compass')
        ship._cached_flight_flags['interdicted'] = False
        self.assertEqual(ship.beacon().source, 'tracked')


class Tracking(English):
    def tracking_the_eagle(self, objects=AROUND):
        ship = _Ship(objects)
        self.assertEqual(ship.press('object_next', 'object_next', 'object_track'), 'Beacon on tracked Eagle')
        return ship

    def test_the_beacon_goes_to_the_object_and_back(self):
        ship = self.tracking_the_eagle()
        self.assertEqual(ship.beacon().source, 'tracked')
        self.assertAlmostEqual(ship.beacon().azimuth_deg, 50.19, places=1)
        self.assertEqual(ship._resolve_live_compass_snapshot(DESTINATION, for_destination=True).source, 'compass')
        self.assertEqual(ship.press('object_track'), 'Tracking stopped, beacon on Coelho Station')
        self.assertEqual(ship.beacon().source, 'compass')

    def scooping(self, *cargo, place=(0.0, -1.73, -6.6), out=True):
        ship = _Ship(cargo)
        ship.states['controls.cargo_scoop'] = out
        ship._latest_radar_snap.scoop_place = place
        ship.press('object_next', 'object_track')
        return ship.beacon()

    def test_with_the_scoop_out_the_beacon_leads_the_scoop_to_the_cargo(self):
        # 2027-01-01: the owner flew straight at an escape pod, and the nose pushed it away.
        dead_ahead = self.scooping(thing('cargo', 7, 20.0))
        self.assertGreater(dead_ahead.elevation_deg, 3.0)  # the nose has to come up, so that the pod passes below
        self.assertAlmostEqual(dead_ahead.azimuth_deg, 0.0)
        below = math.hypot(20.0, 1.73)
        good = self.scooping(thing('cargo', 7, below, (0.0, -1.73 / below, 20.0 / below)))
        self.assertAlmostEqual(good.elevation_deg, 0.0, places=1)
        self.assertLess(good.scoop_path_error, 0.05)
        aside = self.scooping(thing('material', 7, 20.0, (0.3, 0.0, math.sqrt(1 - 0.09))))
        self.assertGreater(aside.scoop_path_error, 1.0)

    def test_otherwise_the_beacon_leads_the_nose(self):
        pod = thing('cargo', 7, 20.0)
        for beacon in (self.scooping(pod, out=False), self.scooping(pod, place=None), self.scooping(thing('ship', 7, 20.0, model='Eagle'))):
            self.assertEqual((beacon.elevation_deg, beacon.scoop_path_error), (0.0, None))

    def test_it_follows_the_object_as_it_moves(self):
        ship = self.tracking_the_eagle()
        ship.see((thing('ship', 1, 900.0, (-1.0, 0.0, 0.0), model='Eagle'),))
        self.assertAlmostEqual(ship.beacon().azimuth_deg, -90.0)

    def test_moving_through_the_list_does_not_move_the_beacon(self):
        ship = self.tracking_the_eagle()
        ship.press('object_next')
        self.assertEqual(ship._tracked_object.key, EAGLE.key)

    def test_targeting_something_afterwards_takes_the_beacon(self):
        ship = self.tracking_the_eagle()
        ship.see(with_target(PIRATE))
        self.assertEqual(ship.poll(), [])  # "Beacon on target" is the beacon's own line
        self.assertIsNone(ship._tracked_object)

    def test_so_does_targeting_the_tracked_object_itself(self):
        ship = self.tracking_the_eagle()
        ship.see(with_target(EAGLE))
        ship.poll()
        self.assertIsNone(ship._tracked_object)

    def test_a_target_from_before_does_not_end_it(self):
        ship = self.tracking_the_eagle(with_target(PIRATE))
        ship.poll()
        self.assertIsNotNone(ship._tracked_object)
        ship.see(AROUND)  # the pilot drops the old target and picks it again
        ship.poll()
        ship.see(with_target(PIRATE))
        ship.poll()
        self.assertIsNone(ship._tracked_object)

    def test_a_lost_object_is_said_after_a_moment(self):
        ship = self.tracking_the_eagle()
        ship.see((ROCK,))
        self.assertEqual(ship.poll(), [])
        self.assertEqual(ship.poll(LOST_S + 0.1), ['Tracked Eagle lost, beacon on Coelho Station'])

    def test_without_any_reading_nothing_is_called_lost(self):
        ship = self.tracking_the_eagle()
        ship.see((ROCK,))
        ship.poll()
        ship.see(None)  # another window is in front
        ship._last_surroundings = None
        self.assertEqual(ship.poll(LOST_S + 60), [])
        ship.see(AROUND)
        self.assertEqual(ship.poll(LOST_S + 61), [])
        self.assertIsNotNone(ship._tracked_object)

    def test_an_unreadable_scanner_silences_the_beacon_and_is_said_once(self):
        ship = self.tracking_the_eagle()
        ship.see(None)
        ship._last_surroundings = None
        beacon = ship.beacon()  # it must neither keep the old direction nor swing to the destination
        self.assertEqual((beacon.source, beacon.active), ('tracked', False))
        self.assertEqual(ship.poll(), [])
        paused = ['No scanner reading, beacon for the tracked Eagle paused']
        self.assertEqual(ship.poll(LOST_S + 0.1), paused)
        self.assertEqual(ship.poll(LOST_S + 60), [])
        ship.see(AROUND)
        self.assertEqual(ship.poll(LOST_S + 61), [])
        self.assertTrue(ship.beacon().active)
        self.assertIsNone(ship._beacon_line_monitor().said)  # so "Beacon on tracked Eagle" comes again

    def test_after_a_long_gap_a_missing_object_does_not_bring_its_old_direction_back(self):
        ship = self.tracking_the_eagle()
        ship._tracked_seen = (ship._tracked_seen[0], time.monotonic() - 60.0)
        ship.see((ROCK,))
        self.assertFalse(ship.beacon().active)
        ship.see(AROUND)
        self.assertTrue(ship.beacon().active)

    def test_an_object_that_loses_its_direction_keeps_the_last_one_for_a_moment(self):
        """The scanner lists a ship without a direction when its place can't be read. That stopped the whole mod in a fight (2026-12-28)."""
        ship = self.tracking_the_eagle()
        before = ship.beacon()
        ship.see((replace(EAGLE, unit_ruf=None),))
        self.assertEqual(ship.poll(), [])
        self.assertEqual((ship.beacon().active, ship.beacon().azimuth_deg), (True, before.azimuth_deg))
        ship._tracked_seen = (ship._tracked_seen[0], time.monotonic() - LOST_S - 1)
        self.assertEqual(ship.poll(), [])
        self.assertEqual((ship.beacon().source, ship.beacon().active), ('tracked', False))
        ship.see(AROUND)
        ship.poll()
        self.assertTrue(ship.beacon().active)
        self.assertIsNotNone(ship._tracked_object)

    def test_the_direction_key_says_that_the_scanner_is_not_readable(self):
        from elite_access.enhanced_beacon import format_turn_directive
        ship = self.tracking_the_eagle()
        ship.see(None)
        ship._last_surroundings = None
        self.assertEqual(format_turn_directive(ship.beacon(), destination_name='Eagle, 1.4 km'), 'No scanner reading')

    def test_switched_on_later_the_beacon_still_says_why_it_is_quiet(self):
        ship = self.tracking_the_eagle()
        ship.see(None)
        ship._last_surroundings = None
        ship.spatial_beacon.enabled = False
        self.assertEqual(ship.poll() + ship.poll(LOST_S + 1), [])
        ship.spatial_beacon.enabled = True
        self.assertEqual(len(ship.poll(LOST_S + 2)), 1)

    def test_an_unreadable_scanner_is_normal_behind_a_panel_or_another_window(self):
        for in_front, panel in ((False, 0), (True, 1)):
            with self.subTest(in_front=in_front):
                ship = self.tracking_the_eagle()
                ship._is_game_foreground = lambda: in_front
                ship.states['navigation.gui_focus'] = panel
                ship.see(None)
                ship._last_surroundings = None
                self.assertEqual(ship.poll() + ship.poll(LOST_S + 1), [])

    def test_the_end_key_says_how_far_it_is(self):
        ship = self.tracking_the_eagle()
        ship.see((thing('ship', 1, 720.0, (0.7, 0.0, 0.7), model='Eagle'),))
        self.assertEqual(ship.press('object_where'), '720 m, ahead, right, tracked Eagle')
        ship.see((ROCK,))
        self.assertEqual(ship.press('object_where'), 'Tracked Eagle, not in sight right now')
        self.assertEqual(_Ship().press('object_where'), 'Nothing tracked')

    def test_leaving_ends_it(self):
        for flag in ('fsd_charging', 'docked'):
            with self.subTest(flag=flag):
                ship = self.tracking_the_eagle()
                ship._cached_flight_flags[flag] = True
                self.assertTrue(ship.poll()[0].startswith('Tracking stopped'))

    def test_going_into_supercruise_ends_it_and_an_unreadable_state_does_not(self):
        ship = self.tracking_the_eagle()
        self.assertEqual(ship.poll(), [])  # nobody knows whether this is supercruise
        ship.states['flight.supercruise'] = True
        self.assertTrue(ship.poll()[0].startswith('Tracking stopped'))

    def test_a_rock_is_named_inside_the_sentence(self):
        ship = _Ship()
        self.assertEqual(ship.press('object_next', 'object_track'), 'Beacon on tracked large rock')

    def test_the_beacon_does_not_lead_around_the_tracked_rock_but_around_another(self):
        ship = _Ship()
        ship.press('object_next', 'object_track')  # a rock 1,200 m ahead with a surface at 800 m
        def hit(*place):
            return replace(CollisionSpatialSnapshot(
                ship_position=(0.0,) * 3, ship_right=(1.0, 0.0, 0.0), ship_up=(0.0, 1.0, 0.0), ship_forward=(0.0, 0.0, 1.0),
                impact_state=1, proximity_state=0, obstruction_duration_s=0.0, sweep_length_m=0.0, sweep_hit_count=1), impact_local_ruf=place)
        self.assertEqual(ship._without_tracked_obstacle(hit(30.0, 0.0, 760.0)).impact_state, 0)
        self.assertEqual(ship._without_tracked_obstacle(hit(0.0, 0.0, 200.0)).impact_state, 1)
        near = replace(hit(0.0, 0.0, 1.0), impact_state=0, proximity_state=2, impact_local_ruf=None)
        self.assertEqual(ship._without_tracked_obstacle(near).proximity_state, 2)
        ship.see((replace(ROCK, distance_m=20.0),))  # the ship touches the rock, so what is near is the rock
        self.assertEqual(ship._without_tracked_obstacle(near).proximity_state, 0)
        ship.see(AROUND)
        ship.press('object_track')
        self.assertEqual(ship._without_tracked_obstacle(hit(30.0, 0.0, 760.0)).impact_state, 1)

    def test_one_missed_reading_keeps_the_keys(self):
        ship = _Ship()
        ship._sync_object_keys()
        ship.see(None)
        for seen in (time.monotonic(), time.monotonic() - 60):  # also right after coming back from another window
            ship._last_surroundings = (AROUND, seen)
            ship._sync_object_keys()
            self.assertTrue(ship.dashboard_gate.status()['object_keys_active'])

    def test_with_the_beacon_off_it_says_so(self):
        ship = _Ship()
        ship.spatial_beacon.enabled = False
        self.assertEqual(ship.press('object_next', 'object_track'), 'Tracking large rock. The beacon is off')

    def test_nothing_chosen_and_no_reading(self):
        ship = _Ship()
        self.assertTrue(ship.press('object_track').startswith('Nothing selected'))
        ship.see(None)
        ship._last_surroundings = None
        self.assertEqual(ship.press('object_next'), 'No scanner reading')

    def test_keys_are_free_in_panels_and_when_docked(self):
        ship = _Ship()
        for state, value, claimed in ((None, None, True), ('navigation.gui_focus', 2, False), ('navigation.gui_focus', 0, True), ('vehicle.docked', True, False)):
            if state:
                ship.states[state] = value
            ship._sync_object_keys()
            self.assertEqual(ship.dashboard_gate.status()['object_keys_active'], claimed)


if __name__ == '__main__':
    unittest.main()
