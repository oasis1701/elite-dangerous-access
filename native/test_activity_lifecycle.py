"""Invented byte fixtures only. No subprocesses, process APIs or live sources."""
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import native.activity_lifecycle as pure
from native.activity_lifecycle import ACTIVITY_TYPES, BUILD_ID, PARENT_VTABLES, descriptor_bucket
from native.current_menu_probe import Limits, PacketReads


class LifecycleMemory:
    module_base = 0x140000000
    digest = 'f' * 64

    def __init__(self, *, unknown=True, count=3, buckets=5):
        self.data, self.cursor = bytearray(0x100000), 0x10000
        self.command_id, self.packet_id, self.read_counts = 0, None, {}
        self.requests, self.on_read, self.on_object = [], None, None
        self.game = {'pid': 2468, 'creation': 1357911,
                     'path': str(Path(__file__).resolve().with_name('invented-fixture.exe'))}
        self.build_id = BUILD_ID
        self.parent = self.alloc(0xd0)
        self.buckets, self.bucket_count = self.alloc(buckets * 8), buckets
        self.members, self.keys, self.nodes = [], [], []
        for offset, rva in PARENT_VTABLES.items():
            self.pack(self.parent + offset, '<Q', self.module_base + rva)
        for offset in (0x58, 0x70, 0xc0):
            self.pack(self.parent + offset, '<2Q', self.parent + offset, self.parent + offset)
        self.pack(self.parent + 0x90, '<2Q', self.buckets, buckets)
        self.pack(self.parent + 0xa8, '<Q', count)
        groups = [[] for _ in range(buckets)]
        for index in range(max(count, 1)):
            member, key, node = self.alloc(0x20), self.alloc(0x20), self.alloc(0x18)
            vt = (0x05615010, 0x0560e3b0, 0x0528dcb8)[index % 3]
            if unknown and index == 2:
                vt = 0x05a00000
            self.pack(member, '<3Q', self.module_base + vt, self.parent, key)
            self.pack(member + 0x1c, '<B', 7 if unknown and index == 2 else int(index != 1))
            self.members.append(member); self.keys.append(key); self.nodes.append(node)
            if index < count:
                groups[descriptor_bucket(key, buckets)].append(index)
        self.activity, self.vtable = self.members[0], 0x05615010
        for bucket, indices in enumerate(groups):
            sentinel = self.buckets + 8 * bucket
            self.pack(sentinel, '<Q', self.nodes[indices[0]] if indices else sentinel)
            for position, index in enumerate(indices):
                tail = self.nodes[indices[position + 1]] if position + 1 < len(indices) else sentinel
                self.pack(self.nodes[index], '<3Q', tail, self.keys[index], self.members[index])

    def alloc(self, size):
        address = self.cursor
        self.cursor += (size + 15) & ~15
        return address

    def pack(self, address, fmt, *values):
        struct.pack_into(fmt, self.data, address, *values)

    def q(self, address):
        return struct.unpack_from('<Q', self.data, address)[0]

    def identity(self):
        return {'pid': self.game['pid'], 'creation_filetime': str(self.game['creation']),
                'build_id': self.build_id}

    def begin(self, max_commands, max_elapsed_ms):
        self.command_id += 1; self.packet_id = self.command_id
        return {**self.identity(), 'packet_id': self.packet_id, 'pending': True, 'validated': False,
                'mapping_validation': 'packet_observed_pages_ranges_end_pending_v3'}

    def read(self, address, size, slot, owner, span):
        self.command_id += 1
        self.requests.append((address, size, slot, owner, span))
        self.read_counts[address] = self.read_counts.get(address, 0) + 1
        if self.on_read:
            self.on_read(address, size, self.read_counts[address])
        if self.q(slot) != owner:
            raise ValueError('fixture_owner_anchor_mismatch')
        if address < owner or address + size > owner + span:
            raise AssertionError('unbounded_read')
        if not 0 < address < len(self.data) or address + size > len(self.data):
            raise ValueError('fixture_unreadable_mapping')
        return bytes(self.data[address:address + size])

    def object_fields(self, address, vtable, fields):
        self.command_id += 1
        if self.on_object:
            self.on_object(address, vtable, fields)
        if self.q(address) != self.module_base + vtable:
            raise ValueError('fixture_object_vtable_mismatch')
        return {(offset, size): bytes(self.data[address + offset:address + offset + size])
                for offset, size in fields}

    def end(self):
        result = {**self.identity(), 'packet_id': self.packet_id, 'pending': False, 'validated': True,
                  'commands': self.command_id - self.packet_id,
                  'first_command_id': self.packet_id + 1, 'last_command_id': self.command_id,
                  'mapping_validation': 'packet_observed_pages_initial_ranges_and_end_v3',
                  'anchor_validation': 'per_request_and_end', 'identity_and_file_verified_at_end': True,
                  'atomic_snapshot': False, 'aba_excluded': False}
        self.command_id += 1; self.packet_id = None
        return result

    def capture(self, **kwargs):
        """Read once and hand back the candidate, or the error in place of it."""
        limits = kwargs.pop('limits', Limits(max_requests=2048, max_seconds=3))
        args = {'activity': self.activity, 'activity_vtable': self.vtable, 'max_buckets': 512, 'max_entries': 256}
        args.update(kwargs)
        self.begin(limits.max_requests, int(limits.max_seconds * 1000))
        reads = PacketReads(self, limits)
        try:
            candidate = pure.read_activity_lifecycle(reads.read, object_fields=reads.object_fields,
                build_id=self.build_id, module_base=self.module_base,
                max_reads=limits.max_requests, max_seconds=limits.max_seconds, **args)
        except ValueError as error:
            return {'complete': False, 'candidate': None, 'error': str(error)}
        return {'complete': True, 'candidate': candidate}


class LifecycleTests(unittest.TestCase):
    def rejected(self, result, message=None):
        self.assertFalse(result['complete'])
        self.assertIsNone(result['candidate'])
        if message:
            self.assertIn(message, result['error'])

    def test_raw_complete_preserves_unknown_type_and_noncanonical_raw_flag(self):
        memory = LifecycleMemory()
        result = memory.capture()
        self.assertTrue(result['complete'], result.get('error'))
        candidate = result['candidate']
        self.assertEqual(candidate['entry_count'], 3)
        self.assertEqual(candidate['unknown_type_count'], 1)
        self.assertFalse(result['candidate']['all_activity_types_verified'])
        unknown = next(row for row in candidate['entries'] if row['type_status'] == 'unknown_type')
        self.assertEqual(unknown['raw_fields']['offset_1c'], 7)
        self.assertIsNone(unknown['started_flag'])
        self.assertIsNone(unknown['native_type_name'])
        self.assertIsNone(unknown['lifecycle_candidate'])
        self.assertTrue(candidate['seed_in_hash'])
        self.assertTrue(candidate['read_dependencies_rechecked'])
        for key in ('product_eligible', 'started_activities_verified', 'topmost_verified',
                    'input_receiver_verified', 'modal_order_verified', 'aba_excluded', 'atomic_snapshot'):
            self.assertFalse(candidate[key])

    def test_all_known_types_keep_started_false_and_true_separate(self):
        result = LifecycleMemory(unknown=False).capture()
        self.assertTrue(result['complete'], result.get('error'))
        self.assertTrue(result['candidate']['all_activity_types_verified'])
        rows = {row['native_type_name']: row for row in result['candidate']['entries']}
        self.assertTrue(rows['MainMenuActivity']['started_flag'])
        self.assertFalse(rows['ControlOptionsActivity']['started_flag'])
        self.assertTrue(rows['ResyncVistedStarsCache']['started_flag'])

    def test_empty_self_sentinels_are_valid_raw_not_seed_membership(self):
        result = LifecycleMemory(count=0).capture()
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(result['candidate']['entries'], [])
        self.assertFalse(result['candidate']['seed_in_hash'])

    def test_each_supported_seed_can_acquire_the_same_container(self):
        for vtable, name in ACTIVITY_TYPES.items():
            with self.subTest(vtable=hex(vtable)):
                memory = LifecycleMemory(unknown=False)
                memory.pack(memory.activity, '<Q', memory.module_base + vtable)
                result = memory.capture(activity_vtable=vtable)
                self.assertTrue(result['complete'], result.get('error'))
                self.assertEqual(result['candidate']['parent'], hex(memory.parent))
                self.assertEqual(result['candidate']['seed_native_type_name'], name)
                self.assertTrue(result['candidate']['seed_in_hash'])

    def test_expanded_exact_types_support_only_lifecycle_flags(self):
        memory = LifecycleMemory(unknown=False, count=len(ACTIVITY_TYPES))
        expected = {}
        for index, (vtable, name) in enumerate(ACTIVITY_TYPES.items()):
            member = memory.members[index]
            flag = index % 2
            memory.pack(member, '<Q', memory.module_base + vtable)
            memory.pack(member + 0x1c, '<B', flag)
            expected[hex(member)] = (name, bool(flag))
        result = memory.capture()
        self.assertTrue(result['complete'], result.get('error'))
        self.assertTrue(result['candidate']['all_activity_types_verified'])
        candidate = result['candidate']
        self.assertEqual(candidate['unknown_type_count'], 0)
        for row in candidate['entries']:
            name, flag = expected[row['object']]
            self.assertEqual(row['native_type_name'], name)
            self.assertIs(row['started_flag'], flag)
            self.assertEqual(row['lifecycle_candidate'],
                             'hash_member_started' if flag else 'hash_member_not_started')
        for key in ('product_eligible', 'started_activities_verified', 'topmost_verified',
                    'input_receiver_verified', 'modal_order_verified', 'aba_excluded', 'atomic_snapshot'):
            self.assertFalse(candidate[key])
        self.assertEqual(candidate['object_lifetime'], 'unproven')

    def test_each_exact_catalog_type_rejects_noncanonical_member_flag(self):
        for vtable in ACTIVITY_TYPES:
            with self.subTest(vtable=hex(vtable)):
                memory = LifecycleMemory(unknown=False)
                memory.pack(memory.members[1], '<Q', memory.module_base + vtable)
                memory.pack(memory.members[1] + 0x1c, '<B', 2)
                self.rejected(memory.capture(), 'activity_started_flag_noncanonical')

    def test_neighbor_vtable_does_not_inherit_catalog_type_or_flag_semantics(self):
        for vtable in ACTIVITY_TYPES:
            with self.subTest(vtable=hex(vtable)):
                neighbor = vtable + 8
                self.assertNotIn(neighbor, ACTIVITY_TYPES)
                memory = LifecycleMemory(unknown=False)
                memory.pack(memory.members[1], '<Q', memory.module_base + neighbor)
                memory.pack(memory.members[1] + 0x1c, '<B', 7)
                result = memory.capture()
                self.assertTrue(result['complete'], result.get('error'))
                self.assertFalse(result['candidate']['all_activity_types_verified'])
                row = next(row for row in result['candidate']['entries']
                           if row['object'] == hex(memory.members[1]))
                self.assertEqual(row['type_status'], 'unknown_type')
                self.assertEqual(row['raw_fields']['offset_1c'], 7)
                self.assertIsNone(row['started_flag'])
                self.assertIsNone(row['native_type_name'])
                self.assertIsNone(row['lifecycle_candidate'])
                self.rejected(LifecycleMemory(unknown=False).capture(activity_vtable=neighbor),
                              'seed_activity_type_unsupported')

    def test_parent_reads_never_extend_past_constructor_size(self):
        memory = LifecycleMemory()
        result = memory.capture()
        self.assertTrue(result['complete'], result.get('error'))
        parent_requests = [request for request in memory.requests if request[3] == memory.parent]
        self.assertTrue(parent_requests)
        self.assertTrue(all(address + size <= memory.parent + 0xd0 and span == 0xd0
                            for address, size, slot, owner, span in parent_requests))

    def test_exact_seed_and_parent_subobject_vtables_are_required(self):
        memory = LifecycleMemory()
        self.rejected(memory.capture(activity_vtable=0x05a00000), 'seed_activity_type_unsupported')
        for offset in PARENT_VTABLES:
            memory = LifecycleMemory(); memory.pack(memory.parent + offset, '<Q', 0)
            self.rejected(memory.capture(), 'parent_vtable_mismatch')
        memory = LifecycleMemory(); memory.pack(memory.activity, '<Q', memory.module_base + 0x1234)
        self.rejected(memory.capture(), 'object_vtable_mismatch')

    def test_parent_and_descriptor_equalities_reject_foreign_members(self):
        for offset in (8, 0x10):
            memory = LifecycleMemory(); memory.pack(memory.members[1] + offset, '<Q', memory.activity)
            self.rejected(memory.capture(), 'raw_parent_or_descriptor_mismatch')

    def test_counts_limits_and_bucket_hash_are_checked(self):
        for offset, value in ((0x98, 0), (0x98, 513), (0xa8, 257)):
            memory = LifecycleMemory(); memory.pack(memory.parent + offset, '<Q', value)
            self.rejected(memory.capture(), 'hash_dimensions_invalid')
        for count in (2, 4):
            memory = LifecycleMemory(); memory.pack(memory.parent + 0xa8, '<Q', count)
            self.rejected(memory.capture(), 'hash_count_')
        memory = LifecycleMemory(count=1)
        index = descriptor_bucket(memory.keys[0], memory.bucket_count)
        wrong = (index + 1) % memory.bucket_count
        memory.pack(memory.buckets + index * 8, '<Q', memory.buckets + index * 8)
        memory.pack(memory.buckets + wrong * 8, '<Q', memory.nodes[0])
        memory.pack(memory.nodes[0], '<Q', memory.buckets + wrong * 8)
        self.rejected(memory.capture(), 'descriptor_bucket_mismatch')

    def test_foreign_bucket_null_chain_and_cycle_are_not_termination(self):
        for kind in ('foreign', 'null', 'cycle'):
            memory = LifecycleMemory(count=1)
            index = descriptor_bucket(memory.keys[0], memory.bucket_count)
            value = {'foreign': memory.buckets + 8 * ((index + 1) % memory.bucket_count),
                     'null': 0, 'cycle': memory.nodes[0]}[kind]
            memory.pack(memory.nodes[0], '<Q', value)
            self.rejected(memory.capture())

    def test_duplicate_nodes_descriptors_and_objects_are_rejected(self):
        for field in ('node', 'descriptor', 'object'):
            memory = LifecycleMemory(count=2, buckets=1)
            if field == 'node':
                memory.pack(memory.nodes[1], '<Q', memory.nodes[0])
            elif field == 'descriptor':
                memory.pack(memory.nodes[1] + 8, '<Q', memory.keys[0])
            else:
                memory.pack(memory.nodes[1] + 0x10, '<Q', memory.members[0])
            self.rejected(memory.capture())

    def test_invalid_pointer_dangling_vptr_known_flag_and_seed_flag_fail(self):
        for offset, value in ((0, 0), (0, 0x7fff00000000), (0, 0x140000003)):
            memory = LifecycleMemory(); memory.pack(memory.members[1] + offset, '<Q', value)
            self.rejected(memory.capture(), 'dangling_or_foreign_vtable')
        for index in (0, 1):
            memory = LifecycleMemory(); memory.pack(memory.members[index] + 0x1c, '<B', 2)
            self.rejected(memory.capture(), 'flag_noncanonical')
        memory = LifecycleMemory(); memory.pack(memory.parent + 0x90, '<Q', (1 << 47) - 8)
        self.rejected(memory.capture(), 'read_range_invalid')

    def test_used_bytes_change_at_recheck_discards_whole_result(self):
        for target in ('member', 'node', 'table', 'parent'):
            memory = LifecycleMemory()
            address = {'member': memory.members[1], 'node': memory.nodes[0],
                       'table': memory.buckets, 'parent': memory.parent}[target]
            def change(where, size, count):
                if where == address and count == 2:
                    memory.data[where + size - 1] ^= 1
            memory.on_read = change
            self.rejected(memory.capture(), 'changed')

    def test_owner_anchor_change_and_final_seed_change_discard_result(self):
        memory = LifecycleMemory()
        def owner_changed(address, size, count):
            if address == memory.parent and count == 2:
                memory.pack(memory.activity + 8, '<Q', memory.parent + 8)
        memory.on_read = owner_changed
        self.rejected(memory.capture(), 'owner_anchor_mismatch')
        memory = LifecycleMemory(); count = [0]
        def seed_changed(address, vt, fields):
            count[0] += 1
            if count[0] == 2:
                memory.pack(memory.activity + 0x1c, '<B', 0)
        memory.on_object = seed_changed
        self.rejected(memory.capture(), 'changed')

    def test_read_deadline_never_keeps_candidate(self):
        memory = LifecycleMemory(); clock = [0.0]
        memory.on_read = lambda *args: clock.__setitem__(0, 4.0)
        with patch.object(pure.time, 'monotonic', side_effect=lambda: clock[0]):
            self.rejected(memory.capture(), 'time_budget_exceeded_after_request')

    def test_wrong_build_and_budget_are_rejected(self):
        memory = LifecycleMemory(); memory.build_id = 'x'
        self.rejected(memory.capture())
        memory = LifecycleMemory(count=20)
        self.rejected(memory.capture(limits=Limits(max_requests=64, max_seconds=3)), 'budget')

    def test_pure_parser_rejects_invalid_contract_before_any_read(self):
        for changed in ({'build_id': 'x'}, {'activity': True}, {'activity': 3},
                        {'module_base': (1 << 47) - 0x10000}, {'max_seconds': float('nan')},
                        {'max_reads': True}, {'max_buckets': 513}, {'max_entries': 257}):
            memory = LifecycleMemory()
            args = {'build_id': BUILD_ID, 'module_base': memory.module_base,
                    'activity': memory.activity, 'activity_vtable': memory.vtable}
            args.update(changed)
            with self.assertRaises(ValueError):
                pure.read_activity_lifecycle(memory.read, object_fields=memory.object_fields, **args)
            self.assertEqual(memory.command_id, 0)

    def test_short_reads_and_nonbytes_seed_fields_do_not_publish_partial_data(self):
        memory = LifecycleMemory(); original = memory.read
        memory.read = lambda *args: original(*args)[:-1]
        self.rejected(memory.capture(), 'short_read')
        memory = LifecycleMemory(); original = memory.object_fields
        def wrong_seed(*args):
            values = original(*args)
            values[(8, 8)] = bytearray(values[(8, 8)])
            return values
        memory.object_fields = wrong_seed
        self.rejected(memory.capture(), 'seed_field_shape_invalid')


if __name__ == '__main__':
    unittest.main()
