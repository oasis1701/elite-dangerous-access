"""Same-owner synthetic Signal and serialized ABC. No live transport."""
from contextlib import redirect_stderr
import io
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch


from native import current_enabled_contract as contract, registered_ui_probe as probe
from native.dropdown_expansion import _hash_namespace
from native.focus_manager_domain import VT
from native.test_abc_original_body import ABCMemory, enc
from native.test_current_enabled_contract import EnabledContractTests
from native.test_registered_ui_probe import RegisteredProbeTests
from native.test_ui_scheduler_registry import Session


class SignalMemory(ABCMemory):
    setter_code = bytes.fromhex('d030d06601d11401000047d0d16801d06602d04f030147')

    def __init__(self, kind=3):
        super().__init__()
        self.item = dict(as3=self.s, owner_slot=self.slot, traits=self.t, display=self.d)
        uri = 'core.components:UIComponent'
        self.protected = self.alloc(64)
        self.pack(self.protected, '<Q', self.base + VT['namespace'])
        self.pack(self.protected+0x28, '<I', 1)
        self.pack(self.protected+0x38, '<Q', self.text(uri))
        self.pack(self.t+0xd8, '<2Q', self.namespace_object('core.components'), self.text('UIComponent'))
        public = self.default_ns
        self.state_node, self.dispatch_node, enabled, stored = (
            self.text(name) for name in ('_stateChanged', 'dispatch', 'enabled', '_enabled'))
        for index, (node, storage, value, namespace) in enumerate((
                (enabled, 12, 3, public), (enabled, 14, 3, public), (stored, 5, 0xf0, self.protected),
                (self.state_node, kind, 0xf8, self.protected), (0, 0, 0, 0))):
            self.pack(self.rows+64*index, '<QqIi5Q', node, -1, storage<<6, value, namespace, 0, self.file, 0, 0)
        self.pack(self.s+0xf0, '<B', 1)
        self.field = self.s+0xf8
        self.receiver, self.receiver_traits, self.receiver_row = self.alloc(0x30), self.alloc(0xf0), self.alloc(128)
        self.pack(self.field, '<Q', self.receiver)
        self.pack(self.receiver, '<Q', self.base + contract.GENERIC_INSTANCE_VTABLE)
        self.pack(self.receiver+0x28, '<Q', self.receiver_traits)
        self.pack(self.receiver_traits, '<Q', self.base + VT['instance_traits'])
        self.pack(self.receiver_traits+0x28, '<4Q', 0, 0, self.receiver_row, 1)
        self.pack(self.receiver_traits+0xd8, '<3Q', self.namespace_object('fixture'), self.text('Notice'), self.c)
        table, self.receiver_values = self.alloc(24), self.alloc(64)
        self.pack(self.receiver_traits+0xb8, '<Q', table)
        self.pack(table, '<3Q', self.receiver_traits, self.receiver_values, 2)
        self.pack(self.receiver_values+32, '<IIQIIQ', 6, 0, 0, 7, 0, self.receiver_traits)
        self.pack(self.receiver_row, '<QqIi5Q', self.dispatch_node, -1, 11<<6, 1, public, 0, self.file, 0, 0)
        uri_record = self.source+0x28+0x300
        self.put(uri_record, uri.encode())
        namespaces = self.alloc(72)
        self.pack(self.abc+0x118, '<3Q', namespaces, 3, 3)
        self.pack(namespaces+24, '<IIQQ', 1, 0, uri_record, len(uri))
        self.pack(namespaces+48, '<IIQQ', 0, 0, uri_record, 0)
        for index, (name, node, namespace) in enumerate((
                ('_enabled', stored, 1), ('_stateChanged', self.state_node, 1), ('dispatch', self.dispatch_node, 2)), 1):
            raw = name.encode()
            record = self.source+0x28+0x330+32*index
            self.put(record, enc(len(raw))+raw)
            self.pack(self.strings+8*index, '<Q', record)
            self.pack(self.string_cache+8*index, '<Q', node)
            self.pack(self.multinames+16*index, '<4I', namespace, 0xffffffff, index, 0)
        cache = self.alloc(16+4*40)
        self.pack(self.file+0x38, '<Q', cache)
        self.pack(cache, '<2Q', 2, 3)
        buckets = set()
        for namespace, pointer in ((1, self.protected), (2, public)):
            bucket = _hash_namespace(namespace) & 3
            assert bucket not in buckets
            buckets.add(bucket)
            self.pack(cache+16+40*bucket, '<q4Q', -1, bucket, namespace, (1<<64)-1, pointer)
        originals, runtime = self.alloc(24), self.alloc(240)
        self.pack(self.abc+0x90, '<3Q', originals, 3, 3)
        self.pack(self.file+0x130, '<3Q', runtime, 3, 3)
        self.pack(self.mapping+5*4, '<3I', 0, 1, 2)
        self.codes = {}
        for body_index, (method_id, code, stack, locals_) in enumerate((
                (5, bytes.fromhex('d030d0660148'), 1, 1), (6, self.setter_code, 2, 2),
                (7, bytes.fromhex('d03047'), 1, 2))):
            record = self.source+0x28+0x500+body_index*0x100+3
            header = b''.join(map(enc, (method_id, stack, locals_, 10, 11, len(code))))
            body = header+code+b'\0\0'
            self.put(record, body)
            self.pack(originals+8*body_index, '<Q', record)
            self.pack(runtime+80*body_index+8, '<Q', record+len(body))
            self.codes[method_id] = record+len(header)
        read_targets, write_targets = [0]*14, [0]*14
        read_targets[2], read_targets[3] = 0x36e234, 0x36e24a
        write_targets[12] = write_targets[13] = contract._WRITE_BRANCH_RVA
        self.modules = {
            (contract._READ_TABLE_RVA, 56): struct.pack('<14I', *read_targets),
            (contract._WRITE_TABLE_RVA, 56): struct.pack('<14I', *write_targets),
        }
        for rva, raw in (*contract._SIGNAL_REFERENCE_BRANCHES.values(),
                         (contract._READ_ENTRY_RVA, contract._READ_ENTRY),
                         (contract._SIGNAL_KIND3_CONSUMER_RVA, contract._SIGNAL_KIND3_CONSUMER),
                         (contract._WRITE_BRANCH_RVA, contract._WRITE_BRANCH)):
            self.modules[(rva, len(raw))] = raw
        self.view = contract._EnabledReads(self.read, lambda *key: self.modules[key], self.base, current=lambda: None)

    def namespace_object(self, name):
        result = self.alloc(64)
        self.pack(result+0x38, '<Q', self.text(name))
        return result

    def put(self, address, data):
        self.data[address:address+len(data)] = data

    def collect(self, *, state_signal=True):
        return contract._collect(self.view, self.item, state_signal=state_signal)


class StateSignalTests(unittest.TestCase):
    def test_real_parsers_tie_both_supported_fields_to_current_dispatch(self):
        for storage in (3, 4):
            with self.subTest(storage=storage):
                m = SignalMemory(storage)
                result = m.collect()
                s = result['state_signal']
                self.assertEqual(s['state'], 'dispatch_original_observed')
                self.assertEqual(s['receiver_class']['qualified_name'], 'fixture::Notice')
                self.assertEqual(s['dispatch']['original_body']['method_id'], 7)
                self.assertEqual(s['dispatch']['original_body']['code_hex'], 'd03047')
                self.assertEqual(s['state_binding']['name_node'], hex(m.state_node))
                self.assertEqual(s['dispatch_binding']['name_node'], hex(m.dispatch_node))
                self.assertEqual(s['field']['address'], hex(m.field))
                self.assertEqual(s['field']['owner_slot'], hex(m.slot))
                self.assertEqual(s['receiver_header']['owner_slot'], hex(m.field))
                self.assertIn((m.receiver, 8, m.field, m.receiver, 0x30), m.calls)
                self.assertFalse(s['function_executed'])
                self.assertIsNone(s['enabled'])
                self.assertIsNone(result['setter_direct_field'])
                m.view.finish()

    def test_opt_out_reads_neither_field_nor_receiver(self):
        m = SignalMemory()
        self.assertNotIn('state_signal', m.collect(state_signal=False))
        self.assertFalse(any(k[0] in (m.field, m.receiver) for k in m.calls))

    def test_null_tagged_and_unsupported_storage_stop_before_target(self):
        for storage, reference, reason in (
                (3, 0, 'reference_null'), (3, 0x30002, 'reference_representation_unsupported'),
                (4, 0x30001, 'reference_representation_unsupported'), (2, 0x30000, 'field_storage_unsupported')):
            with self.subTest(storage=storage, reference=reference):
                m = SignalMemory(storage)
                m.pack(m.field, '<Q', reference)
                result = m.collect()['state_signal']
                self.assertEqual(result['state'], reason)
                self.assertNotIn('dispatch', result)
                self.assertFalse(any(k[2] == m.field for k in m.calls))
                m.view.finish()

    def test_unknown_instance_or_traits_layout_stops_before_dispatch(self):
        for role in ('receiver', 'receiver_traits'):
            with self.subTest(role=role):
                m = SignalMemory()
                m.pack(getattr(m, role), '<Q', 0)
                self.assertNotIn('dispatch', m.collect()['state_signal'])
                self.assertFalse(any(k[0] == m.receiver_values+32 for k in m.calls))

    def test_same_name_different_current_dispatch_qname_cannot_select_value(self):
        for mismatch in ('name', 'namespace', 'duplicate'):
            with self.subTest(mismatch=mismatch):
                m = SignalMemory()
                if mismatch == 'duplicate':
                    m.put(m.receiver_row+64, bytes(m.data[m.receiver_row:m.receiver_row+64]))
                    m.pack(m.receiver_traits+0x40, '<Q', 2)
                else:
                    m.pack(m.receiver_row+(24 if mismatch == 'namespace' else 0), '<Q',
                           m.namespace_object('') if mismatch == 'namespace' else m.text('dispatch'))
                with self.assertRaisesRegex(ValueError, 'exact_dispatch_ambiguous'):
                    m.collect()
                self.assertFalse(any(k[0] == m.receiver_values+32 for k in m.calls))

    def test_state_row_declaring_file_and_receiver_value_remain_strict(self):
        for failure in ('state_file', 'declaring', 'native_value'):
            with self.subTest(failure=failure):
                m = SignalMemory()
                if failure == 'state_file':
                    m.pack(m.rows+3*64+40, '<Q', m.file+8)
                elif failure == 'declaring':
                    m.pack(m.receiver_values+32+24, '<Q', m.t)
                else:
                    m.pack(m.receiver_values+32, '<I', 5)
                with self.assertRaisesRegex(ValueError, 'declaring_file_disagrees|declaring_traits_not_current_ancestor|current_script_method_required'):
                    m.collect()

    def test_other_valid_branch_does_not_authorize_state_reference(self):
        m = SignalMemory()
        m.put(m.codes[6]+7, b'\x00')  # Same boundaries, now ifne lands on returnvoid.
        self.assertEqual(m.collect()['state_signal']['state'], 'setter_profile_unsupported')
        self.assertFalse(any(k[0] == m.field for k in m.calls))

    def test_original_code_and_current_reference_changes_fail_uncached_finish(self):
        for dependency in ('field', 'body', 'abi'):
            with self.subTest(dependency=dependency):
                m = SignalMemory()
                m.collect()
                if dependency == 'abi':
                    rva, raw = contract._SIGNAL_REFERENCE_BRANCHES[3]
                    m.modules[rva, len(raw)] = bytes(len(raw))
                elif dependency == 'field':
                    m.pack(m.field, '<Q', 0)
                else:
                    m.put(m.codes[7]+2, b'\x48')
                with self.assertRaisesRegex(ValueError, 'focus_domain_bytes_changed|module_read_changed|fixture_owner_changed'):
                    m.view.finish()

    def test_three_bodies_share_original_code_budget(self):
        with patch.object(contract, 'MAX_CODE_BYTES', len(SignalMemory.setter_code)+6+2):
            with self.assertRaisesRegex(ValueError, 'method_body_header_bounds_invalid'):
                SignalMemory().collect()

    def test_cli_and_probe_require_existing_opt_in_before_io(self):
        for value in (1, True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'state_signal_options_invalid'):
                probe.probe_registered_ui(None, game={}, session_id='fixture', enabled_state_signal=value)
        with self.assertRaisesRegex(ValueError, 'enabled_contract_options_invalid'):
            probe.probe_registered_ui(None, game={}, session_id='fixture', enabled_contract=True,
                enabled_state_signal=True, details=True, focus_only=True, focus_input_scope=True,
                read_fence_sink=lambda _: None)
        with (patch.object(probe, 'require_current_state') as state, redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit)):
            probe.main(['--state', 'fixture.json', '--collector', 'fixture.exe',
                        '--output', 'fixture-output', '--enabled-state-signal'])
        state.assert_not_called()

    def test_actual_attachment_drops_promoted_result_or_failed_native_end(self):
        for promoted, bad_end in ((False, False), (False, True), (True, False)):
            with self.subTest(promoted=promoted, bad_end=bad_end):
                session = Session()
                session.end_failure = bad_end
                seen = []

                def observe(reader, *, candidate, state_signal):
                    self.assertTrue(state_signal)
                    self.assertIs(reader.session, session)
                    self.assertEqual(reader.phase, 'current_enabled_contract')
                    reader.read(session.component, 8, session.owner, session.component, 0x158)
                    seen.append(reader.session.packet_id)
                    return {'native_packet_id': reader.session.packet_id, 'build_id': contract.BUILD_ID,
                        'kind': 'current_enabled_contract_research', 'state': 'pending_caller_packet_validation',
                        'all_helper_callback_dependencies_rechecked': True, 'actual_invocation_verified': False,
                        'property_lookup_verified': False, 'product_eligible': False, 'enabled': None,
                        'activation_available': None, 'state_signal': {
                            'kind': 'current_enabled_state_signal_research', 'state': 'reference_null',
                            'function_executed': promoted, 'property_lookup_verified': False,
                            'notification_delivery_verified': False, 'product_eligible': False,
                            'enabled': None, 'activation_available': None}}

                with (patch.object(probe, 'attach_focus_input_scope'),
                      patch.object(probe, 'attach_input_route_gate'),
                      patch.object(contract, 'read_current_enabled_contract', side_effect=observe)):
                    result, *_ = RegisteredProbeTests().run_probe(session, details=True,
                        focus_only=True, focus_input_scope=True, enabled_contract=True, enabled_state_signal=True)
                self.assertEqual(len(seen), 1)
                self.assertEqual(result['complete'], not (promoted or bad_end), result.get('error'))
                self.assertEqual('candidates' in result, result['complete'])


    def test_combined_lookup_and_signal_keep_both_validation_boundaries(self):
        for invalid in (None, 'signal', 'local', 'end'):
            with self.subTest(invalid=invalid):
                session = Session()
                session.end_failure = invalid == 'end'

                def observe(reader, *, candidate, state_signal, local_value):
                    self.assertIs(state_signal, True)
                    self.assertIs(local_value, True)
                    self.assertIs(reader.session, session)
                    reader.read(session.component, 8, session.owner, session.component, 0x158)
                    return {'native_packet_id': reader.session.packet_id, 'build_id': contract.BUILD_ID,
                        'kind': 'current_enabled_contract_research', 'state': 'pending_caller_packet_validation',
                        'all_helper_callback_dependencies_rechecked': True, 'actual_invocation_verified': False,
                        'property_lookup_verified': False, 'product_eligible': False, 'enabled': None,
                        'activation_available': None, 'state_signal': {
                            'kind': 'current_enabled_state_signal_research', 'state': 'reference_null',
                            'function_executed': invalid == 'signal', 'property_lookup_verified': False,
                            'notification_delivery_verified': False, 'product_eligible': False,
                            'enabled': None, 'activation_available': None},
                        'local_enabled_evidence': {
                            'kind': 'current_declared_local_enabled_research',
                            'state': 'pending_caller_packet_validation',
                            'lookup_scope': 'ordinary_single_qname_declared_slots',
                            'declared_slot_lookup_verified': True, 'local_enabled': False,
                            'actual_invocation_verified': False, 'product_eligible': invalid == 'local',
                            'activation_available': None}}

                with (patch.object(probe, 'attach_focus_input_scope'),
                      patch.object(probe, 'attach_input_route_gate'),
                      patch.object(contract, 'read_current_enabled_contract', side_effect=observe) as call):
                    result, *_ = RegisteredProbeTests().run_probe(session, details=True,
                        focus_only=True, focus_input_scope=True, enabled_contract=True,
                        enabled_state_signal=True, enabled_local_value=True)
                self.assertEqual(call.call_count, 1)
                self.assertEqual(result['complete'], invalid is None, result.get('error'))
                if invalid is None:
                    evidence = result['candidates'][0]['details']['enabled_contract']
                    self.assertFalse(evidence['local_enabled_evidence']['local_enabled'])
                    self.assertIsNone(evidence['enabled'])
                    self.assertIsNone(evidence['activation_available'])
                else:
                    self.assertNotIn('candidates', result)


if __name__ == '__main__':
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(case)
                               for case in (StateSignalTests, EnabledContractTests))
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
