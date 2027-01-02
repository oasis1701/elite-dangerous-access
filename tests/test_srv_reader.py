"""Reading where the SRV is and the grids of the ground, on made-up memory laid out as on 4.5.0.2."""
from __future__ import annotations

import struct
import unittest
from unittest import mock

from native.solid_things import Solid, without_ground
from native.srv_reader import BUILD, KNOWN_SRV_PLACES_BY_BUILD, SrvReader
from test_surroundings import BASE, Memory

RECIPE = KNOWN_SRV_PLACES_BY_BUILD[BUILD]
SHIP, SRV, OTHER_SRV = 0x910000, 0x920000, 0x930000
VEHICLES, TERRAINS, SCANNERS, TABLE, POINTS = 0x300000, 0x310000, 0x320000, 0x400000, 0x1000000
GUNS, MOUNTS, SHIP_GUN, SRV_GUN = 0x330000, 0x340000, 0x940000, 0x950000
PLACE = (10.0, 5.0, 20.0)
ROWS = ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0))  # the x, y and z of the grids in the coordinates of the position
POSITION = (80.0, 205.0, 310.0)
SIZE = 81 * 81 * 12


class SrvMemory(Memory):
    def __init__(self, vehicles=(SRV,), terrains=(SHIP, SRV)):
        super().__init__()
        self.sizes = []
        self.components(RECIPE['vehicle'], VEHICLES, vehicles)
        self.components(RECIPE['terrain'], TERRAINS, terrains)
        self.components(RECIPE['scanner'], SCANNERS, [SRV])
        self.components(RECIPE['guns'], GUNS, [SHIP_GUN, SRV_GUN])
        self.components(RECIPE['mounts'], MOUNTS, [SRV_GUN, SHIP_GUN])
        for i, (way, place) in enumerate((((1.0, 0.0, 0.0), (80.0, 205.6, 310.0)), ((0.0, 0.6, 0.8), (90.0, 205.0, 310.0)))):
            self.put(MOUNTS + 0x80 + i * RECIPE['mounts'][1] + RECIPE['mount'], '<3f', *place)
            self.put(GUNS + 0x80 + (1 - i) * RECIPE['guns'][1] + RECIPE['gun'], '<3f', *way)
        self.terrains = terrains
        for i, _owner in enumerate(vehicles):
            at = VEHICLES + 0x80 + i * RECIPE['vehicle'][1]
            self.put(at + RECIPE['right'], '<3f', 1.0, 0.0, 0.0)
            self.put(at + RECIPE['roof'], '<3f', 0.0, 1.0, 0.0)
            self.put(at + RECIPE['nose'], '<3f', 0.0, 0.0, 1.0)
            self.put(at + RECIPE['velocity'], '<3f', 0.5, 0.25, 7.0 + i)
        for owner in terrains:
            at = self.terrain(owner)
            for i, row in enumerate(ROWS):
                self.put(at + RECIPE['turn'][i], '<3f', *row)
            self.stand(owner)

    def stand(self, owner=SRV, place=PLACE):
        """Put it at a place of the grids. The position is the same point, a quarter turn about y and a shift away."""
        at, shift = self.terrain(owner), (100.0, 200.0, 300.0)
        self.put(at + RECIPE['shift'], '<3f', *shift)
        self.put(at + RECIPE['place'], '<3f', *place)
        self.put(at + RECIPE['position'], '<3f', *(s + sum(p * row[i] for p, row in zip(place, ROWS)) for i, s in enumerate(shift)))

    def terrain(self, owner=SRV):
        return TERRAINS + 0x80 + self.terrains.index(owner) * RECIPE['terrain'][1]

    def grids(self, middles):
        """The table of grids, each 200 meters wide around its middle."""
        number, at = RECIPE['fine']
        each, points_at = RECIPE['grid_entry']
        self.add(TABLE, each * max(1, len(middles)))
        self.put(self.terrain() + number, '<QQ', len(middles), TABLE)
        assert at == number + 8
        for i, middle in enumerate(middles):
            self.grid(i, middle, POINTS + i * 0x20000)
            self.put(TABLE + i * each + points_at, '<Q', POINTS + i * 0x20000)

    def grid(self, _i, middle, at):
        self.add(at, SIZE)
        self.put(at, '<3f', middle[0] - 100, 1.0, middle[1] - 100)
        self.put(at + SIZE - 12, '<3f', middle[0] + 100, 2.0, middle[1] + 100)

    def read(self, at, size, slot, owner, span):
        self.sizes.append(size)
        return super().read(at, size, slot, owner, span)


def take(reader, memory, times):
    pose = reader.read_pose(memory, BUILD)
    return [None if g is None else (g.address - POINTS) // 0x20000 for g in (reader.next_grid(memory, BUILD, pose) for _ in range(times))]


class PoseTests(unittest.TestCase):
    def test_pose_comes_from_the_entry_of_the_srv(self):
        pose = SrvReader().read_pose(SrvMemory(), BUILD)
        self.assertEqual((pose.entity, pose.position, pose.place), (SRV, POSITION, PLACE))
        self.assertEqual((pose.nose, pose.up, pose.forward_ms), ((0, 0, 1), (0, 1, 0), 7.0))
        self.assertEqual((pose.right, pose.roof), ((1, 0, 0), (0, 1, 0)))
        self.assertEqual(pose.turn.point(pose.position), PLACE)
        self.assertEqual(pose.turn.direction(pose.nose), (1.0, 0.0, 0.0))

    def test_the_gun_is_the_one_that_is_mounted_on_the_srv(self):
        memory, reader = SrvMemory(), SrvReader()
        where, way = reader.read_pose(memory, BUILD).gun
        self.assertEqual(way, (1.0, 0.0, 0.0))
        self.assertAlmostEqual(where[1], POSITION[1] + 1.2)
        memory.put(GUNS + 0x80 + RECIPE['guns'][1] + RECIPE['gun'], '<3f', 0.0, 1.0, 0.0)
        self.assertEqual(reader.read_pose(memory, BUILD).gun[1], (0.0, 1.0, 0.0))
        memory.put(GUNS + 0x80 + RECIPE['guns'][1] + RECIPE['gun'], '<3f', 0.0, 0.0, 0.0)
        self.assertIsNone(reader.read_pose(memory, BUILD).gun)

    def test_solid_things_come_now_and_then(self):
        rock, tile, hall = Solid(5, (0.0, 0.0, 0.0), (3.0, 3.0, 3.0)), Solid(6, (0.0, 0.0, 0.0), (900.0, 50.0, 900.0)), Solid(7, (0.0, 0.0, 0.0), (300.0, 50.0, 90.0))
        reader = SrvReader()
        with mock.patch('native.srv_reader.read_solids', return_value=[rock, tile, hall, Solid(SRV, (0.0, 0.0, 0.0), (4.0, 2.0, 4.0))]), \
                mock.patch('native.srv_reader.read_part_entities', return_value={7}), mock.patch('native.srv_reader.read_special', return_value=({}, set())):
            self.assertEqual(reader.read_pose(SrvMemory(), BUILD).solids, (rock, hall._replace(kind='wall')))  # without the ground and the SRV itself
            self.assertIsNone(reader.read_pose(SrvMemory(), BUILD).solids)  # the next ones have none, because it takes longer

    def test_when_a_part_of_it_fails_the_old_list_stays(self):
        rock = Solid(5, (0.0, 0.0, 0.0), (3.0, 3.0, 3.0))
        for parts, special in ((None, ({}, set())), ({5}, None)):
            with mock.patch('native.srv_reader.read_solids', return_value=[rock]), mock.patch('native.srv_reader.read_part_entities', return_value=parts), \
                    mock.patch('native.srv_reader.read_special', return_value=special):
                self.assertIsNone(SrvReader().read_pose(SrvMemory(), BUILD).solids)

    def test_a_huge_boulder_does_not_take_the_other_rocks_with_it(self):
        boulder, rock, tiles = Solid(5, (0.0, 0.0, 0.0), (200.0, 200.0, 200.0)), Solid(5, (0.0, 0.0, 0.0), (3.0, 3.0, 3.0)), [Solid(6, (0.0, 0.0, 0.0), (900.0, 50.0, 900.0))] * 3
        self.assertEqual(without_ground([boulder, rock, rock, *tiles], SRV, 250.0), [rock, rock])

    def test_a_turn_that_does_not_fit_the_two_points_is_left_out(self):
        memory = SrvMemory()
        memory.put(memory.terrain() + RECIPE['place'], '<3f', 0.0, 0.0, 0.0)
        pose = SrvReader().read_pose(memory, BUILD)
        self.assertEqual((pose.position, pose.turn), (POSITION, None))

    def test_one_failed_reading_does_not_end_the_drive(self):
        reader, memory = SrvReader(), SrvMemory()
        reader.read_pose(memory, BUILD)
        self.assertEqual(reader.driver_nose(), (0, 0, 1))
        self.assertIsNone(reader.read_pose(SrvMemory(vehicles=()), BUILD))
        self.assertEqual(reader.driver_nose(), (0, 0, 1))

    def test_no_vehicle_gives_none(self):
        self.assertIsNone(SrvReader().read_pose(SrvMemory(vehicles=()), BUILD))

    def test_the_own_srv_is_the_one_with_the_wave_scanner(self):
        memory = SrvMemory(vehicles=(OTHER_SRV, SRV), terrains=(OTHER_SRV, SHIP, SRV))
        self.assertEqual(SrvReader().read_pose(memory, BUILD).entity, SRV)
        memory = SrvMemory(vehicles=(OTHER_SRV, SHIP), terrains=(OTHER_SRV, SHIP))
        self.assertIsNone(SrvReader().read_pose(memory, BUILD))

    def test_other_build_reads_nothing(self):
        memory = SrvMemory()
        reader = SrvReader()
        self.assertIsNone(reader.read_pose(memory, 'ed5a8f8c'))
        self.assertEqual(memory.calls, 0)

    def test_broken_numbers_give_none(self):
        for at, values in ((VEHICLES + 0x80 + RECIPE['nose'], (0.0, 0.5, 0.5)), (VEHICLES + 0x80 + RECIPE['velocity'], (0, 0, float('nan'))),
                           (None, (0.0, 1.1, 0.0))):
            memory = SrvMemory()
            memory.put(at or memory.terrain() + RECIPE['turn'][1], '<3f', *values)
            self.assertIsNone(SrvReader().read_pose(memory, BUILD))


class GridTests(unittest.TestCase):
    def test_each_grid_is_read_once_until_told_again(self):
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0), (200, 0), (400, 0)])
        self.assertEqual(take(reader, memory, 4), [0, 1, 2, None])
        reader.read_again()
        self.assertEqual(sorted(take(reader, memory, 3)), [0, 1, 2])

    def test_a_grid_says_how_many_are_left(self):
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0), (200, 0), (400, 0)])
        pose = reader.read_pose(memory, BUILD)
        self.assertEqual([reader.next_grid(memory, BUILD, pose).left for _ in range(3)], [2, 1, 0])

    def test_the_points_arrive_whole(self):
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0)])
        memory.put(POINTS + 65532, '<3f', 7.0, 8.0, 9.0)  # across the border of the two reads
        grid = reader.next_grid(memory, BUILD, reader.read_pose(memory, BUILD))
        self.assertEqual(len(grid.points), 3 * 81 * 81)
        self.assertEqual(list(grid.points[:3]), [-100, 1, -100])
        self.assertEqual(list(grid.points[65532 // 4:65532 // 4 + 3]), [7, 8, 9])

    def test_no_single_read_is_over_the_limit(self):
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0)])
        take(reader, memory, 1)
        self.assertLessEqual(max(memory.sizes), 65536)

    def test_the_grid_ahead_comes_first(self):
        """The SRV stands between two grids and faces the x of the grids, which is the z of its position."""
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(PLACE[0] - 110, PLACE[2]), (PLACE[0] + 110, PLACE[2])])
        self.assertEqual(take(reader, memory, 2), [1, 0])
        memory.put(VEHICLES + 0x80 + RECIPE['nose'], '<3f', 0.0, 0.0, -1.0)
        reader.read_again()
        self.assertEqual(take(reader, memory, 2), [0, 1])

    def test_a_grid_at_another_address_or_with_other_ground_is_read(self):
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0), (200, 0)])
        take(reader, memory, 2)
        memory.grid(5, (0, 0), POINTS + 5 * 0x20000)
        memory.put(TABLE + RECIPE['grid_entry'][1], '<Q', POINTS + 5 * 0x20000)
        self.assertEqual(take(reader, memory, 2), [5, None])
        memory.grid(1, (0, 200), POINTS + 0x20000)
        self.assertEqual(take(reader, memory, 2), [1, None])

    def test_nothing_is_read_while_the_origin_moves(self):
        """The grids belong to a new origin already, and the pose to the old one."""
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0)])
        pose = reader.read_pose(memory, BUILD)
        memory.stand(place=(900.0, 0.0, 0.0))
        self.assertIsNone(reader.next_grid(memory, BUILD, pose))
        self.assertIsNotNone(reader.next_grid(memory, BUILD, reader.read_pose(memory, BUILD)))

    def test_a_table_that_makes_no_sense_gives_none(self):
        memory, reader = SrvMemory(), SrvReader()
        memory.grids([(0, 0)])
        memory.put(memory.terrain() + RECIPE['fine'][0], '<Q', 1 << 40)
        self.assertEqual(take(reader, memory, 1), [None])


if __name__ == '__main__':
    unittest.main()
