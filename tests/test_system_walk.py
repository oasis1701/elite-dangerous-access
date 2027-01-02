"""Walking the System Map, on Owaha and AY Indi as they were on 2026-12-30."""
from __future__ import annotations

from dataclasses import replace
import unittest

from elite_access.i18n import use_language
from elite_access.system_walk import SystemWalk, rows
from native.data_flow.models import MapPlace, SystemMapSnapshot

keys = iter(range(1, 10_000))


def place(kind: str, name: str | None = None, *children: MapPlace, ground=(), count: int = 0, number: int = 0, inside=(), type: str = '') -> MapPlace:
    return MapPlace(key=next(keys), kind=kind, name=name, count=count, children=children, ground=ground, number=number, inside=inside, type=type)


def map_of(top: MapPlace, system: int = 1, **more) -> SystemMapSnapshot:
    return SystemMapSnapshot(captured_mono=0.0, system=system, name=top.name or '', top=top, pointer=(0.0, 0.0), **more)


def owaha() -> SystemMapSnapshot:
    return map_of(place(
        'star', 'Owaha', place('carriers', count=14),
        place('planet', 'Owaha 1', place('station', 'Stephan Depot'), place('installation', 'Stephan Reach'), place('carrier'), place('carriers', count=10),
              ground=(place('port', 'Grushevsky Expedition'), place('settlement', 'Stephen Works'))),
        place('planet', 'Owaha 2', place('station', 'Stephens Terminal'), place('moon', 'Owaha 2 a', place('carrier')),
              ground=(place('settlement', 'Bloom Biological Institution'), place('settlement'), place('settlement'))),
        place('planet', 'Owaha 3'), place('planet', 'Owaha 4', place('station', 'Stevenson Landing'), place('moon', 'Owaha 4 a')),
        place('planet', 'Owaha 5'), place('planet', 'Owaha 6')))


def ay_indi() -> SystemMapSnapshot:
    return map_of(place(
        'centre', 'AY Indi AB',
        place('star', 'AY Indi A', place('belt', 'AY Indi A A Belt'), place('carrier'), place('planet', 'AY Indi A 1', place('carriers', count=3)),
              place('carriers', count=5), place('planet', 'AY Indi A 2', place('carriers', count=14), place('station', 'Farkas Dock')), place('belt', 'AY Indi A B Belt')),
        place('star', 'AY Indi B', place('carrier')), place('planet', 'AY Indi AB 1', place('installation'))), system=2)


class SystemWalkTests(unittest.TestCase):
    def setUp(self) -> None:
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)
        self.walk = SystemWalk()

    def go(self, *ways: str) -> str:
        said = ''
        for way in ways:
            said = self.walk.move(way)
        return said

    def test_opening_names_the_system_and_counts_its_places(self) -> None:
        self.walk.see(owaha())
        self.assertEqual(self.walk.opened(), 'System Map, Owaha, 22 places')

    def test_opening_says_when_it_is_the_orrery(self) -> None:
        self.walk.see(map_of(place('star', 'S'), view='orrery'))
        self.assertEqual(self.walk.opened(), 'Orrery View, S, 1 place')

    def test_owaha_4_a_is_seven_presses_away(self) -> None:
        self.walk.see(owaha())
        self.assertEqual(self.go('out'), '14 fleet carriers at Owaha')  # so that it is clear whether they circle the star or a planet
        self.go('out', 'out', 'out', 'out')
        self.assertEqual(self.go('down'), 'Stevenson Landing, station')
        self.assertEqual(self.go('down'), 'Owaha 4 a, moon, last')

    def test_farkas_dock(self) -> None:
        self.walk.see(ay_indi())
        self.assertEqual(self.walk.at.name, 'AY Indi A')
        self.go('out', 'out', 'out', 'out')
        self.assertEqual(self.go('out'), 'AY Indi A 2, planet, 14 fleet carriers and Farkas Dock')
        self.assertEqual(self.go('down'), '14 fleet carriers at AY Indi A 2')
        self.assertEqual(self.go('down'), 'Farkas Dock, station, last')

    def test_what_stands_on_the_ground_is_named_as_far_as_it_is_known(self) -> None:
        self.walk.see(owaha())
        self.go('out', 'out')
        self.assertEqual(self.go('out'), 'Owaha 2, planet, Stephens Terminal, Owaha 2 a, Bloom Biological Institution and 2 more settlements on the ground')
        self.go('down', 'down', 'down')
        self.assertEqual(self.go('down'), 'Bloom Biological Institution, settlement on Owaha 2')
        self.assertEqual(self.go('down'), 'Settlement on Owaha 2, name not known')

    def test_many_places_on_the_ground_are_counted_and_named_one_by_one(self) -> None:
        ground = (place('settlement', 'Hub'), place('port', 'Soper Hub'), place('settlement', 'Stewart'), place('settlement', 'Silo'), place('settlement', 'Rigs'))
        self.walk.see(map_of(place('star', 'S', place('planet', 'P', ground=ground))))
        self.assertEqual(self.go('out'), 'P, planet, 1 port on the ground and 4 settlements on the ground, last')
        self.assertEqual(self.go('down', 'down'), 'Soper Hub, planetary port on P')
        self.assertEqual({r.name for r in rows(map_of(place('star', 'S', place('planet', 'P', ground=ground)))) if 'P' in (r.kind or '')}, {'Hub', 'Soper Hub', 'Stewart', 'Silo', 'Rigs'})

    def test_a_carrier_with_a_name(self) -> None:
        self.walk.see(map_of(place('star', 'S', place('planet', 'P', place('squadron', 'RPAC'), place('carrier', 'VHM-30X')))))
        self.assertEqual(self.go('out'), 'P, planet, squadron carrier RPAC and fleet carrier VHM-30X, last')
        self.assertEqual(self.go('down'), 'RPAC, squadron carrier')

    def test_a_group_of_carriers_names_them_after_everything_else(self) -> None:
        group = place('carriers', count=3, inside=(place('carrier', 'H4X-7TB'), place('carrier'), place('carrier', 'TLW-06Z')))
        self.walk.see(shown := map_of(place('star', 'S', place('planet', 'P', group, place('station', 'Dock')))))
        self.assertEqual(self.go('out'), 'P, planet, 3 fleet carriers and Dock, last')
        self.assertEqual(self.go('down'), '3 fleet carriers at P, H4X-7TB, TLW-06Z and 1 more')
        self.assertEqual(self.go('down', 'down', 'up'), '3 fleet carriers at P, H4X-7TB, TLW-06Z and 1 more')
        self.assertEqual({r.name: r.kind for r in rows(shown)}['TLW-06Z'], 'fleet carrier, P')
        self.go('up')
        self.assertTrue(self.walk.go_to(group.inside[2].key))  # the search goes to the group, because the map draws it as one
        self.assertIs(self.walk.at, group)

    def test_squadron_carriers_in_a_group(self) -> None:
        self.walk.see(map_of(place('star', 'S', place('squadrons', count=2, inside=(place('squadron', 'RPAC'), place('squadron', 'GCI2'))))))
        self.assertEqual(self.go('out'), '2 squadron carriers at S, last, RPAC and GCI2')

    def test_an_unknown_place_is_said(self) -> None:
        self.walk.see(map_of(place('star', 'S', place('planet', 'P', place('unknown', type='0x1'), place('unknown', 'Odd', type='0x2')))))
        self.assertEqual(self.go('out'), 'P, planet, an unknown place and Odd, last')
        self.assertEqual(self.go('down'), 'Unknown place at P')
        self.assertEqual(self.go('down'), 'Odd, unknown place, last')
        self.assertEqual(self.walk.unknown(), ['0x1', '0x2'])

    def test_anything_can_stand_on_the_ground(self) -> None:
        self.walk.see(map_of(place('star', 'S', place('planet', 'P', ground=(place('unknown', type='0x1'), place('slot', 'P Slot 4'))))))
        self.assertEqual(self.go('out'), 'P, planet, P Slot 4 and 1 unknown place on the ground, last')
        self.assertEqual(self.go('down'), 'Unknown place on P')
        self.assertTrue(self.walk.stop.on_ground)
        self.assertEqual(self.go('down'), 'P Slot 4, free slot on P, last')

    def test_stars_below_an_unknown_place_keep_their_lines(self) -> None:
        self.walk.see(map_of(place('centre', 'S AB', place('unknown', None, place('star', 'S A', place('planet', 'S A 1')), place('star', 'S B'), type='0x1'))))
        self.assertEqual([self.walk.at.name, self.go('next_star'), self.go('next_star')], ['S A', 'S B, star', 'Unknown place'])

    def test_a_name_that_comes_later_does_not_move_the_walk(self) -> None:
        planet = place('planet', 'P', place('carrier'))
        self.walk.see(map_of(star := place('star', 'S', planet)))
        self.go('out', 'down')
        named = replace(planet, children=(replace(planet.children[0], name='VHM-30X'),))
        self.walk.see(map_of(replace(star, children=(named,))))
        self.assertEqual(self.walk.at.name, 'VHM-30X')
        self.walk.see(map_of(replace(star, children=(planet,))))
        self.assertEqual(self.walk.at.kind, 'carrier')

    def test_megaships_and_the_others_say_what_they_are(self) -> None:
        self.walk.see(map_of(place('star', 'S', place('megaship', 'Bright Sentinel'), place('titan', 'Cocijo'), place('colony_ship', 'Skvortsov Landing'),
                                   place('construction', 'Orbital Construction Site: New Hope'), place('planet', 'P', place('megaship')))))
        self.assertEqual([self.go('out') for _ in range(5)], [
            'Bright Sentinel, megaship', 'Cocijo, Thargoid Titan', 'Skvortsov Landing, system colonisation ship',
            'Orbital Construction Site: New Hope, construction site', 'P, planet, a megaship, last'])

    def test_free_slots_are_counted_in_the_line_of_their_planet(self) -> None:
        self.walk.see(map_of(place('star', 'S', place('planet', 'P', place('slot', 'P Slot 1'), place('slot', 'P Slot 2'), ground=(place('depot', 'Site'), place('settlement', 'Hub'))))))
        self.assertEqual(self.go('out'), 'P, planet, 2 free slots, Site and Hub, last')
        self.assertEqual(self.go('down'), 'P Slot 1, free slot')
        self.assertEqual(self.go('down', 'down'), 'Site, construction site on P')

    def test_the_things_of_a_moon_follow_the_moon(self) -> None:
        self.walk.see(owaha())
        self.go('out', 'out', 'out', 'down', 'down')
        self.assertEqual(self.go('down'), 'Fleet carrier at Owaha 2 a')

    def test_the_way_back_and_the_ends(self) -> None:
        self.walk.see(owaha())
        self.assertEqual(self.go('in'), 'Owaha, star, first')
        self.go('out', 'out', 'down', 'down')
        self.assertEqual(self.go('up', 'up'), 'Owaha 1, planet, Stephan Depot, Stephan Reach, a fleet carrier, 10 fleet carriers, '
                                              'Grushevsky Expedition and Stephen Works')
        self.assertTrue(self.go('up').endswith(', first'))
        self.go('down')
        self.assertEqual(self.go('out').split(',')[0], 'Owaha 2')  # from below, it goes on along the star's line
        self.assertEqual(self.go(*['out'] * 9), 'Owaha 6, planet, last')

    def test_from_star_to_star(self) -> None:
        self.walk.see(owaha())
        self.assertEqual(self.go('next_star'), 'No other star')
        self.walk.see(ay_indi())
        self.assertEqual(self.go('next_star'), 'AY Indi B, star')
        self.assertEqual(self.go('next_star'), 'AY Indi AB, centre of the stars')
        self.assertEqual(self.go('out'), 'AY Indi AB 1, planet, an installation, last')
        self.assertEqual(self.go('next_star'), 'No further star')
        self.assertEqual(self.go('previous_star'), 'AY Indi B, star')

    def test_another_system_starts_at_its_first_star_and_a_new_reading_keeps_the_place(self) -> None:
        first = owaha()
        self.walk.see(first)
        self.go('out', 'out')
        self.walk.see(SystemMapSnapshot(**{**first.__dict__, 'pointer': (1.0, 1.0)}))
        self.assertEqual(self.walk.at.name, 'Owaha 1')
        self.walk.see(ay_indi())
        self.assertEqual(self.walk.at.name, 'AY Indi A')

    def test_a_place_that_went_away_gives_the_first_star(self) -> None:
        self.walk.see(owaha())
        self.go('out', 'out')
        self.walk.see(owaha())  # the same system with new keys, as after the map was closed
        self.assertEqual(self.walk.at.name, 'Owaha 1')  # found again by its name
        self.walk.see(map_of(place('star', 'Owaha')))
        self.assertEqual(self.walk.at.name, 'Owaha')

    def test_a_lone_star(self) -> None:
        self.walk.see(map_of(place('star', 'Lonely')))
        self.assertEqual([self.go(w) for w in ('out', 'in', 'down', 'up')], ['Lonely, star, last', 'Lonely, star, first', 'Lonely, star, last', 'Lonely, star, first'])

    def test_the_search_gets_every_place_with_a_name(self) -> None:
        found = {row.name: row for row in rows(owaha())}
        self.assertEqual(found['Stephens Terminal'].kind, 'station, Owaha 2')
        self.assertEqual(found['Bloom Biological Institution'].kind, 'settlement, Owaha 2')
        self.assertNotIn('', found)
        self.walk.see(owaha())
        self.walk.see(m := owaha())
        self.walk.go_to(next(r.id for r in rows(m) if r.name == 'Stevenson Landing'))
        self.assertEqual(self.walk.where(), 'Stevenson Landing, station, at Owaha 4')


if __name__ == '__main__':
    unittest.main()
