"""Synthetic owner, ABC and short lookup ABI fixture; no game or runtime files."""
from contextlib import redirect_stderr
import io
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native import current_enabled_contract as contract, current_enabled_local_value as local, registered_ui_probe as probe
from native.dropdown_expansion import _hash_namespace
from native.focus_manager_domain import VT
from native.module_watch import ModuleWatchReads
from native.test_abc_original_body import ABCMemory, enc
from native.test_registered_ui_probe import RegisteredProbeTests
from native.test_ui_scheduler_registry import Session

BASE_ABI = {(3598108, 56): '00e236001ee2360034e236004ae236009de23600c2e23600e6e236000ae3360032e3360079e33600dae3360002e43600bee6360002e43600',
 (3600990, 26): '488b4f28e8396106008d4b01448bc149c1e0054c034008458b08',
 (3602156, 56): '70f03600fcf036002df13600c0f13600d6f13600e6f13600e6f13600f5f1360008f236001ff236004af636001ff236005ef236005ef23600'}

LOOKUP_ABI = {(3596744, 56): '8b014c8bf28b5104498bf1c1e015498bf8c1f81bffc84863da83f80d0f87110500004c8d050f1ec9ff4898418b8c801ce736004903c8ffe1',
 (3596957, 37): '8bc341c60601420fb60c088b07884dc083e0e10f1045c083c80189070f114710e93d040000',
 (3597314, 59): '498b4928e8956f06008bd34533c048c1e20548035008448b0a418bc983e11f80f9067517488b00488945d8c745c0070000004c8945c8895dd0eb66',
 (3597475, 86): '488b4628488d55c0c6442438014c8bcf44884424304c89442428488b98980000008b4608488bcbffc04c8945e825ffffff8f448945208946084c8d45e0488d4520c745e00c0000004889442420488975f0e857270200',
 (3610384, 315): '48896c241848897424204154415641574883ec304c8bf948897c24584883c1284d8bf1498bf04c8be233ede8302606004885c00f84b800000048895c24508b1849891e4885db781f498b5728483bda7216498b47388bcb482bca48c1e1064c8d48104c03c9eb0f498b4f30488bd3e8fd3906004c8bc84d8b4108488b562848c1e23c48c1fa3c498b482848c1e13c48c1f93c3bca751e83ea01744e83fa02740a488b463849394038eb03493bf00f94c084c07535498b4728483bd87311498b4f30488bd3e887380600488bd8eb10482bd8498b473848c1e306488b5c03084885db0f8959ffffffeb03498be9488b5c2450488b4c2470488b7c24584885c974234183bf90000000177519488b014c8bce4d8bc44c89742420488bd5ff90b8000000eb03488bc5488b6c2460488b7424684883c430415f415e415cc3',
 (3610784, 134): '4c8bdc49895310554883ec70488b4110498d481049895b20498bd849897be84d8d43184d8963e0488bfa488b00498d53084d8973d04d8bf149894318ff4018e82c1cfeff33ed4038280f84aa0100008b03488d9424900000002403448be53c017724488b8424a00000004d8bce4c8b4308488bcf4889442420e8f2fdffff488be8e973010000',
 (3703640, 298): '4c8b7f28418b87900000008944246083f80b0f842501000083c0ee83f8010f861901000084d2746d4d85c074584d3bf87553488b556f4883ea01781f498b4728483bd072168bca482bc8498b47384883c01048c1e1064803c1eb09498b4f30e8c4cd04004c8b45bf488d555f4c8bcf488bc8e8e15dfeff440fb66d5f4c8b7d47e9060200004d85c9740b4d3bf97506488b557feba1488b4d474c8d4c24684c8d458f4c89742468498bd748897c2420e89494feff4c8bd04885c0746e440fb6455f4180f8027d478b558f8bca80e10380f901743ac1ea02f6c20175328b442468ffc0410fbed04584c0741583fa01751e488b554f8bc84c897af048894af8eb0e488b554f8bc84c897ae048894ae84c8b45bf488d555f4c8bcf498bcae8375dfeff4c8b7d47e95d010000',
 (3728907, 28): '4585c00f85e5000000498b01443940207533488b89d801000048890a',
 (4013424, 191): '48895c2408574883ec204c8b024d85c0740441ff40184c8b514033ff4d85d2746e498b5a08458b581c4c23db498bd34d8d4b014f8d0c4b4b833ccafe4f8d0cca744d498b41088b481c4823cb493bcb753e498b49088b411c4823c3493bc37505493bc87417498b114883faff74214c8d4a014e8d0c4a4f8d0ccaebd54885d2780e488d4201488d0440498d0cc2eb03488bcf4885c9488d5908480f44df4d85c0740f41834018ff7508498bc8e86f0deeff488bc3488b5c24304883c4205fc3',
 (4018272, 31): '483b117309488b4908483b1172f7482b11488b411048c1e206488b440208c3',
 (4018560, 57): '4883ec284885d278224c8b09493bd1721a488b4110448bc24883c0104d2bc149c1e0064903c04883c428c3488b4908e8ccffffff4883c428c3',
 (4019104, 27): '48895c2418564883ec204883b9b800000000488bf10f8589000000',
 (4019268, 18): '488b81b8000000488b5c24404883c4205ec3'}


class BaseMemory(ABCMemory):
    def __init__(self):
        super().__init__()
        self.item = dict(as3=self.s, owner_slot=self.slot, traits=self.t, display=self.d)
        # Invented serialized records, but real owned reads, slot parser,
        # method dispatch, OriginalABC validation, and constant-pool resolution.
        public = self.default_ns
        enabled = self.text('enabled')
        protected = self.alloc(64)
        self.pack(protected, '<Q', self.base + VT['namespace'])
        self.pack(protected + 0x28, '<I', 1)
        uri = 'components:DialogButton'
        self.pack(protected + 0x38, '<Q', self.text(uri))
        field_node = self.text('_enabled')
        for i, (node, kind, offset, namespace) in enumerate((
            (enabled, 12, 3, public), (enabled, 14, 3, public), (field_node, 5, 0xf0, protected),
        )):
            address = self.rows + 64*i
            self.pack(address, '<QqIiQQQ', node, -1, kind << 6, offset, namespace, 0, self.file)
        self.pack(self.s + 0xf0, '<B', 1)

        text_record = self.source + 0x228
        uri_record = self.source + 0x268
        self.put(text_record, b'\x08_enabled')
        self.put(uri_record, uri.encode())
        self.pack(self.strings + 5*8, '<Q', text_record)
        self.pack(self.multinames + 16, '<4I', 1, 0xffffffff, 5, 0)
        self.pack(self.namespaces + 24, '<IIQQ', 1, 0, uri_record, len(uri))
        self.pack(self.string_cache + 5*8, '<Q', field_node)
        namespace_hash = self.alloc(56)
        self.pack(self.file + 0x38, '<Q', namespace_hash)
        self.pack(namespace_hash, '<2Qq4Q', 1, 0, -1, 0, 1, (1 << 64)-1, protected)

        self.code = {}
        for i, (raw, method_id, max_stack, locals_) in enumerate((
            (bytes.fromhex('d030d0660148'), 5, 1, 1),
            (bytes.fromhex('d030d0d1610147'), 6, 2, 2),
        )):
            name = ('focusOn', 'focusOff')[i]
            record = self.records[name]
            header = b''.join(map(enc, (method_id, max_stack, locals_, 10, 11, len(raw))))
            body = header + raw + b'\0\0'
            self.put(record, body)
            self.pack(self.bodies + 80*i + 8, '<Q', record + len(body))
            self.code[method_id] = record + len(header), raw
        self.module_data = {key: bytes.fromhex(value) for key, value in BASE_ABI.items()}
        self.module_calls = []
        self.view = contract._EnabledReads(self.read, self.module, self.base, current=lambda: None)

    def put(self, address, data):
        self.data[address:address+len(data)] = data

    def module(self, *key):
        self.module_calls.append(key)
        return self.module_data[key]

    def collect(self):
        return contract._collect(self.view, self.item)


class Memory(BaseMemory):
    def __init__(self, value=True):
        super().__init__()
        self.pack(self.s+0xf0, '<B', value)
        self.pack(self.t+0x90, '<I', 0x21)
        self.table_slot = self.t+0x68
        self.hash = self.alloc(16+4*24)
        self.pack(self.table_slot, '<Q', self.hash)
        self.pack(self.hash, '<2Q', 2, 3)
        for bucket in range(4):
            self.pack(self.entry(bucket), '<q2Q', -2, 0, 0)
        self.public_name, = struct.unpack_from('<Q', self.data, self.rows)
        self.protected_name, = struct.unpack_from('<Q', self.data, self.rows+128)
        self.pack(self.public_name+0x1c, '<I', 1)
        self.pack(self.protected_name+0x1c, '<I', 3)
        self.pack(self.entry(1), '<q2Q', -1, self.public_name, 3)
        self.pack(self.entry(3), '<q2Q', -1, self.protected_name, 4)
        self.pack(self.rows+64+8, '<q', 2)
        self.module_data.update({key: bytes.fromhex(value) for key, value in LOOKUP_ABI.items()})

    def entry(self, bucket):
        return self.hash+16+24*bucket

    def namespace(self, uri, *, kind=0, uri_node=None):
        namespace = self.alloc(64)
        self.pack(namespace, '<Q', self.base + VT['namespace'])
        self.pack(namespace+0x28, '<I', kind)
        self.pack(namespace+0x38, '<Q', uri_node if uri_node is not None else self.text(uri))
        return namespace

    def run_local(self):
        return contract._collect(self.view, self.item, local_value=True)['local_enabled_evidence']


class LocalEnabledTests(unittest.TestCase):
    def namespace_count_fixture(self, *, count_policy=True, overlap=False):
        memory = Memory()
        namespace = struct.unpack_from('<Q', memory.data, memory.rows + 128 + 24)[0]
        mask = 1023
        table = memory.alloc(16 + 40 * (mask + 1))
        slot = memory.file + 0x38
        memory.pack(slot, '<Q', table)
        bucket = _hash_namespace(1) & mask
        tail = (bucket + 1) & mask
        memory.pack(table, '<2Q', 600, mask)
        memory.pack(table + 16 + 40 * bucket, '<q4Q', tail, bucket, 9, (1 << 64) - 1, namespace)
        memory.pack(table + 16 + 40 * tail, '<q4Q', -1, bucket, 1, (1 << 64) - 1, namespace)
        session = SimpleNamespace(packet_id=12, module_base=memory.base, module_size=0x5000000,
                                  build_id=contract.BUILD_ID, read=memory.read, module_read=memory.module)
        events = []
        reader = ModuleWatchReads(session, probe.DEFAULT_LIMITS, events.append)
        header = table, 16, slot, table, 16
        reader.read(*header)
        if overlap:
            reader.read(table + 4, 4, slot, table, 16)
        reader.phase = 'current_enabled_contract'
        memory.view = contract._EnabledReads(reader.read, reader.module_read, memory.base, current=lambda: None,
                                             namespace_io=reader if count_policy else None)
        return memory, reader, header, table + 16 + 40 * tail, events

    def test_typed_namespace_count_change_keeps_exact_lookup_and_packet_end_recheck(self):
        for compact in (False, True):
            with self.subTest(compact=compact):
                memory, reader, header, _entry, events = self.namespace_count_fixture()
                memory.pack(header[0], '<Q', 604)
                result = contract._collect(memory.view, memory.item, local_value=True)
                self.assertIs(result['local_enabled_evidence']['local_enabled'], True)
                lookup = result['getter_direct_field']['qname']['namespace_lookup']
                self.assertEqual((lookup['used'], lookup['mask'], len(lookup['entries'])), (600, 1023, 2))
                memory.pack(header[0], '<Q', 605)
                memory.view.finish()
                memory.pack(header[0], '<Q', 603)
                reader.recheck(_owned_snapshot=compact)
                self.assertEqual(reader.saved[header], struct.pack('<2Q', 600, 1023))
                self.assertEqual(memory.calls.count(header), 4)
                attempts = [event for event in events if event['event'] == 'attempt']
                completed = [event for event in events if event['event'] == 'completed']
                self.assertEqual(reader.count, len(attempts))
                self.assertEqual(len(attempts), len(completed))
                self.assertEqual([event['phase'] for event in attempts if event['request'] == list(header)],
                    ['discovery', 'current_enabled_contract', 'current_enabled_contract',
                     'snapshot_end_recheck' if compact else 'end_recheck'])

    def test_typed_namespace_count_keeps_bounds_entries_and_exact_aliases(self):
        for kind, failure in (('small_before_chain', 'abc_namespace_count_below_walked_chain'),
                ('small_after_chain', 'packet_value_changed'), ('beyond_capacity', 'packet_value_changed'),
                ('mask', 'packet_value_changed'), ('chain', 'packet_value_changed'),
                ('exact_alias', 'abc_namespace_count_exact_overlap'), ('other_consumer', 'packet_value_changed')):
            with self.subTest(kind=kind):
                memory, reader, header, entry, _events = self.namespace_count_fixture(
                    count_policy=kind != 'other_consumer', overlap=kind == 'exact_alias')
                if kind == 'small_before_chain':
                    memory.pack(header[0], '<Q', 1)
                else:
                    memory.pack(header[0], '<Q', 604)
                with self.assertRaisesRegex(ValueError, failure):
                    memory.run_local()
                    memory.view.finish()
                    if kind == 'small_after_chain':
                        memory.pack(header[0], '<Q', 1)
                    elif kind == 'beyond_capacity':
                        memory.pack(header[0], '<Q', 1025)
                    elif kind == 'mask':
                        memory.pack(header[0] + 8, '<Q', 2047)
                    elif kind == 'chain':
                        memory.pack(entry + 16, '<Q', 99)
                    reader.recheck()

    def test_batched_local_enabled_rechecks_preserve_order_and_reject_mutation(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                memory = Memory()
                batches = []

                def recheck(keys, checked, remaining, deadline):
                    batches.append(keys)
                    self.assertGreaterEqual(remaining(), len(keys))
                    for key in keys:
                        deadline()
                        checked(key)

                memory.view = contract._EnabledReads(memory.read, memory.module, memory.base,
                    current=lambda: None, batch_recheck=recheck)
                self.assertTrue(memory.run_local()['local_enabled'])
                expected = tuple(reversed(memory.view.dependencies))
                self.assertGreater(len(expected), 16)
                self.assertEqual(batches, [])
                first_heap_call = len(memory.calls)
                first_module_call = len(memory.module_calls)
                if changed:
                    memory.pack(memory.s + 0xf0, '<B', 0)
                    with self.assertRaisesRegex(ValueError, 'focus_domain_bytes_changed'):
                        memory.view.finish()
                    observed = memory.calls[first_heap_call:]
                    self.assertEqual(observed, list(expected[:len(observed)]))
                    self.assertEqual(memory.module_calls[first_module_call:], [])
                else:
                    memory.view.finish()
                    self.assertEqual(memory.calls[first_heap_call:], list(expected))
                    self.assertEqual(memory.module_calls[first_module_call:],
                                     list(reversed(memory.view.module_dependencies)))
                self.assertEqual(batches, [expected])

    def test_exact_public_getter_and_protected_bool_both_values(self):
        for expected in (True, False):
            with self.subTest(expected=expected):
                m = Memory(expected)
                result = m.run_local()
                self.assertIs(result['local_enabled'], expected)
                self.assertEqual(result['public_lookup']['selected_row_index'], 3)
                self.assertEqual(result['protected_lookup']['selected_row_index'], 4)
                self.assertFalse(result['actual_invocation_verified'])
                self.assertIsNone(result['activation_available'])
                self.assertIn((m.table_slot, 8, m.s+0x28, m.t, 0xf0), m.calls)
                self.assertIn((m.entry(3), 24, m.table_slot, m.hash, 112), m.calls)
                m.view.finish()

    def test_public_compares_uri_node_instead_of_namespace_or_text(self):
        for same_uri_node in (True, False):
            with self.subTest(same_uri_node=same_uri_node):
                m = Memory()
                uri_node, = struct.unpack_from('<Q', m.data, m.default_ns+0x38)
                variant = m.namespace('', uri_node=uri_node if same_uri_node else None)
                for i in (0, 1):
                    m.pack(m.rows+64*i+24, '<Q', variant)
                if same_uri_node:
                    self.assertTrue(m.run_local()['local_enabled'])
                else:
                    with self.assertRaisesRegex(ValueError, 'slot_chain_no_match_or_cycle'):
                        m.run_local()

    def test_protected_different_namespace_same_kind_shadows_exact_pair(self):
        m = Memory()
        shadow = m.namespace('unrelated:Derived', kind=1)
        m.pack(m.rows+3*64, '<QqIi5Q', m.protected_name, 4, 5<<6, 0xf1, shadow, 0, m.file, 0, 0)
        m.pack(m.s+0xf1, '<B', 0)
        m.pack(m.entry(3)+16, '<I', 5)
        self.assertTrue(m.collect()['getter_direct_field']['raw_value'])
        with self.assertRaisesRegex(ValueError, 'protected_lookup_different_field'):
            m.run_local()

    def test_hash_collision_follows_pointer_and_rejects_cycle(self):
        for cycle in (False, True):
            with self.subTest(cycle=cycle):
                m = Memory()
                different_node = m.text('enabled')
                m.pack(different_node+0x1c, '<I', 1)
                m.pack(m.entry(1), '<q2Q', 1 if cycle else 0, different_node, 4)
                m.pack(m.entry(0), '<q2Q', -1, m.public_name, 3)
                if cycle:
                    with self.assertRaisesRegex(ValueError, 'name_table_chain_bounds_or_cycle'):
                        m.run_local()
                else:
                    entries = m.run_local()['public_lookup']['name_lookup']['entries']
                    self.assertEqual([entry['index'] for entry in entries], [1, 0])

    def test_name_head_not_replaced_with_existing_candidates(self):
        for payload, reason in ((4, 'slot_chain_wrong_name'), (800, 'slot_index_outside_current_ancestry')):
            with self.subTest(payload=payload):
                m = Memory()
                m.pack(m.entry(1)+16, '<I', payload)
                with self.assertRaisesRegex(ValueError, reason):
                    m.run_local()

    def test_slot_chain_walks_nonmatching_namespace_to_parent(self):
        m = Memory()
        child = m.namespace('non-public', kind=0)
        m.pack(m.rows+3*64, '<QqIi5Q', m.public_name, 1, 5<<6, 0xf1, child, 0, m.file, 0, 0)
        m.pack(m.entry(1)+16, '<I', 5)
        parent, = struct.unpack_from('<Q', m.data, m.t+0x30)
        parent_rows, = struct.unpack_from('<Q', m.data, parent+16)
        m.pack(parent_rows+64, '<QqIi5Q', m.public_name, 3, 5<<6, 0xf1, child, 0, m.file, 0, 0)
        result = m.run_local()['public_lookup']
        self.assertEqual([row['row']['index'] for row in result['slot_chain']], [5, 1, 3])

    def test_special_categories_have_no_declared_boolean(self):
        for category in (0xb, 0x12, 0x13, 0x17):
            with self.subTest(category=category):
                m = Memory()
                m.pack(m.t+0x90, '<I', category)
                with self.assertRaisesRegex(ValueError, 'receiver_category_outside_ordinary_lookup'):
                    m.run_local()

    def test_raw_recheck_covers_hash_head_namespace_value_and_lookup_abi(self):
        for what in ('head', 'namespace', 'value', 'module'):
            with self.subTest(what=what):
                m = Memory()
                m.run_local()
                if what == 'head':
                    m.pack(m.entry(1)+16, '<I', 2)
                elif what == 'namespace':
                    m.pack(m.default_ns+0x38, '<Q', m.text(''))
                elif what == 'value':
                    m.pack(m.s+0xf0, '<B', 0)
                else:
                    key = (0x3d3d70, 191)
                    m.module_data[key] = bytes(key[1])
                with self.assertRaisesRegex(ValueError, 'focus_domain_bytes_changed|module_read_changed|fixture_owner_changed'):
                    m.view.finish()

    def test_current_lookup_code_change_and_option_fail_closed(self):
        m = Memory()
        m.module_data[0x371710, 315] = bytes(315)
        with self.assertRaisesRegex(ValueError, 'lookup_or_read_abi_disagrees'):
            m.run_local()
        with self.assertRaisesRegex(ValueError, 'local_enabled_options_invalid'):
            probe.probe_registered_ui(None, game={}, session_id='fixture', enabled_local_value=True)
        with (patch.object(probe, 'require_current_state') as state, redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit)):
            probe.main(['--state','x','--collector','x','--output','x','--enabled-local-value'])
        state.assert_not_called()

    def test_probe_keeps_pending_local_value_research_only_and_needs_native_end(self):
        for bad_end, promoted in ((False, False), (True, False), (False, True)):
            with self.subTest(bad_end=bad_end, promoted=promoted):
                session = Session()
                session.end_failure = bad_end
                calls = []

                def observe(reader, *, candidate, local_value):
                    self.assertTrue(local_value)
                    self.assertIs(reader.session, session)
                    self.assertEqual(reader.phase, 'current_enabled_contract')
                    calls.append(reader.session.packet_id)
                    return {'native_packet_id': reader.session.packet_id, 'build_id': contract.BUILD_ID,
                        'kind': 'current_enabled_contract_research', 'state': 'pending_caller_packet_validation',
                        'all_helper_callback_dependencies_rechecked': True, 'actual_invocation_verified': False,
                        'property_lookup_verified': False, 'product_eligible': False, 'enabled': None,
                        'activation_available': None, 'local_enabled_evidence': {
                            'kind': 'current_declared_local_enabled_research', 'state': 'pending_caller_packet_validation',
                            'lookup_scope': 'ordinary_single_qname_declared_slots', 'declared_slot_lookup_verified': True,
                            'local_enabled': False, 'actual_invocation_verified': False,
                            'product_eligible': promoted, 'activation_available': None}}

                with (patch.object(probe,'attach_focus_input_scope'),
                      patch.object(probe,'attach_input_route_gate'),
                      patch.object(contract,'read_current_enabled_contract',side_effect=observe)):
                    result, *_ = RegisteredProbeTests().run_probe(session, details=True, focus_only=True,
                        focus_input_scope=True, enabled_contract=True, enabled_local_value=True)
                self.assertEqual(len(calls), 1)
                self.assertEqual(result['complete'], not (bad_end or promoted), result.get('error'))
                self.assertEqual('candidates' in result, result['complete'])


if __name__ == "__main__":
    unittest.main()
