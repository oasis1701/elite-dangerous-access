import hashlib
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native import current_enabled_contract as contract
from native import registered_ui_probe as probe
from native import test_registered_ui_probe as fixtures
from native.abc_input_instructions import decode_input_instructions
from native.focus_manager_domain import VT
from native.test_ui_scheduler_registry import Session


def slot(kind=14, index=3, *, container=0x20000, namespace=0x40000, file=0x70000):
    raw = bytearray(64)
    struct.pack_into('<Q', raw, 0, 0x31000)
    struct.pack_into('<IiQQQ', raw, 16, kind << 6, index, namespace, 0, file)
    return {'storage_kind': kind, 'offset_or_index': index, 'name_node': '0x31000',
            'namespace_pointer': hex(namespace), 'slot_container': hex(container),
            'raw_hex': raw.hex(), 'relative_index': 0, 'row_address': '0x30000'}


class SetterFixture:
    def __init__(self):
        self.base = 0x10000
        self.binding = slot()
        self.chain = [{'address': 0x20000, 'rows': 0x30000, 'count': 1}]
        self.table = {'address': '0x50000', 'values': '0x51000', 'count': 5}
        self.getter = {'method_id': 29, 'declaration': {'traits': '0x60000', 'abc_file': '0x70000',
            'class': {'namespace': 'core.components', 'name': 'UIComponent'}}}
        self.row_key = (0x30000, 64, 0x20010, 0x30000, 64)
        self.value_key = (0x51080, 32, 0x50008, 0x51000, 160)
        self.heap = {self.row_key: bytes.fromhex(self.binding['raw_hex']),
                     self.value_key: struct.pack('<IIQIIQ', 6, 0, 0, 30, 0, 0x60000)}
        for obj, slot_address, span, kind in ((0x60000, 0x51098, 0xf0, 'instance_traits'),
                (0x61000, 0x600e8, 0x30, 'class'), (0x62000, 0x61028, 0x108, 'class_object_traits'),
                (0x70000, 0x62100, 0x148, 'file')):
            self.heap[(obj, 8, slot_address, obj, span)] = struct.pack('<Q', self.base + VT[kind])
        self.heap.update({(0x600e8, 8, 0x51098, 0x60000, 0xf0): struct.pack('<Q', 0x61000),
            (0x61028, 8, 0x600e8, 0x61000, 0x30): struct.pack('<Q', 0x62000),
            (0x62100, 8, 0x61028, 0x62000, 0x108): struct.pack('<Q', 0x70000)})
        targets = [0] * 14
        targets[12] = targets[13] = contract._WRITE_BRANCH_RVA
        self.modules = {(contract._WRITE_TABLE_RVA, 56): struct.pack('<14I', *targets),
            (contract._WRITE_BRANCH_RVA, len(contract._WRITE_BRANCH)): contract._WRITE_BRANCH}
        self.requests = []
        self.view = contract._EnabledReads(self.read, self.module, self.base, current=lambda: None)

    def read(self, *key):
        self.requests.append(('heap', key))
        return self.heap[key]

    def module(self, *key):
        self.requests.append(('module', key))
        return self.modules[key]

    def dispatch(self):
        return contract._setter_dispatch(self.view, self.chain, self.table, self.getter, self.binding)


def method(*, setter=False, name='_enabled'):
    code = bytes.fromhex('d030d0d1610747' if setter else 'd030d0660748')
    rows = decode_input_instructions(code)
    rows[4 if setter else 3]['multiname'] = {'kind': 0, 'auxiliary': 0xffffffff, 'string': {'text': name},
        'original_namespace': {'native_kind': 1, 'uri_text': 'core.components:UIComponent'}}
    return {'dispatch': {'declaration': {'class': {'namespace': 'core.components', 'name': 'UIComponent'}}},
        'original_body': {'code_hex': code.hex(), 'code_sha256': hashlib.sha256(code).hexdigest(),
            'exceptions': [], 'trait_count': 0, 'original_runtime_cursor_verified': True,
            'header': {'code_length': len(code), 'local_count': 2 if setter else 1,
                'max_stack': 2 if setter else 1, 'init_scope_depth': 10, 'max_scope_depth': 11}},
        'instruction_symbols': {'instructions': rows}}


class EnabledContractTests(unittest.TestCase):
    def test_exact_read_alias_retains_original_write_side_row(self):
        first, second = slot(12), slot(14)
        getters, setter = contract._accessor_shape([first, second])
        self.assertEqual(getters, [first, second])
        self.assertIs(setter, second)
        self.assertEqual(setter['offset_or_index'], 3)
        self.assertIsNone(contract._accessor_shape([first])[1])

    def test_same_name_different_namespace_container_index_or_file_is_ambiguous(self):
        for other in (slot(14, namespace=0x41000), slot(14, container=0x21000), slot(14, index=4),
                      slot(14, file=0x71000), slot(12), slot(5)):
            with self.subTest(other=other), self.assertRaises(ValueError):
                contract._accessor_shape([slot(12), other])
        with self.assertRaises(ValueError):
            contract._accessor_shape([slot(13)])

    def test_setter_uses_owned_unchanged_row_and_current_module_abi(self):
        fixture = SetterFixture()
        dispatch = fixture.dispatch()
        self.assertEqual(dispatch['method_id'], 30)
        self.assertEqual(dispatch['selected_value_index'], 4)
        self.assertIs(dispatch['base_binding'], fixture.binding)
        self.assertEqual(fixture.binding['offset_or_index'], 3)
        self.assertEqual(fixture.requests[0], ('heap', fixture.row_key))
        self.assertEqual([k for kind, k in fixture.requests if kind == 'module'], list(fixture.modules))
        self.assertIn(('heap', fixture.value_key), fixture.requests)
        first = len(fixture.requests)
        fixture.view.finish()
        self.assertEqual(fixture.requests[-2:], [('module', key) for key in reversed(fixture.modules)])
        self.assertGreater(len(fixture.requests), first)

    def test_manipulated_binding_index_is_rejected_without_reading_adjacent_value(self):
        fixture = SetterFixture()
        fixture.binding['offset_or_index'] = 2
        with self.assertRaisesRegex(ValueError, 'setter_original_row_disagrees'):
            fixture.dispatch()
        self.assertEqual(fixture.requests, [('heap', fixture.row_key)])

    def test_write_branch_mutation_rejects_before_value_read(self):
        fixture = SetterFixture()
        branch = next(key for key in fixture.modules if key[0] == contract._WRITE_BRANCH_RVA)
        fixture.modules[branch] = bytes(branch[1])
        with self.assertRaisesRegex(ValueError, 'setter_write_abi_disagrees'):
            fixture.dispatch()
        self.assertNotIn(('heap', fixture.value_key), fixture.requests)

    def test_late_module_change_fails_uncached_recheck(self):
        fixture = SetterFixture()
        fixture.dispatch()
        branch = next(key for key in fixture.modules if key[0] == contract._WRITE_BRANCH_RVA)
        fixture.modules[branch] = bytes(branch[1])
        with self.assertRaisesRegex(ValueError, 'module_read_changed'):
            fixture.view.finish()

    def test_wrong_declaring_value_is_not_a_setter_body(self):
        fixture = SetterFixture()
        fixture.heap[fixture.value_key] = struct.pack('<IIQIIQ', 6, 0, 0, 30, 0, 0x63000)
        with self.assertRaisesRegex(ValueError, 'enabled_setter_declaration_disagrees'):
            fixture.dispatch()

    def test_fileless_write_row_requires_current_value_and_verified_file_link(self):
        fixture = SetterFixture()
        fixture.binding = slot(file=0)
        fixture.heap[fixture.row_key] = bytes.fromhex(fixture.binding['raw_hex'])
        result = fixture.dispatch()
        self.assertEqual(result['row_file_relationship'], 'fileless_row_current_write_value_same_verified_ancestor_and_abc')
        fixture = SetterFixture()
        fixture.binding = slot(file=0x71000)
        fixture.heap[fixture.row_key] = bytes.fromhex(fixture.binding['raw_hex'])
        with self.assertRaisesRegex(ValueError, 'enabled_setter_file_disagrees'):
            fixture.dispatch()

    def test_out_of_bounds_or_native_value_is_not_a_setter_body(self):
        fixture = SetterFixture()
        fixture.table['count'] = 4
        with self.assertRaisesRegex(ValueError, 'setter_dispatch_index_out_of_bounds'):
            fixture.dispatch()
        fixture = SetterFixture()
        fixture.heap[fixture.value_key] = struct.pack('<IIQIIQ', 5, 0, 0, 30, 0, 0x60000)
        with self.assertRaisesRegex(ValueError, 'setter_dispatch_is_not_script_kind6'):
            fixture.dispatch()

    def test_direct_property_profiles_are_source_bound(self):
        self.assertEqual(contract._direct_property(method())[1], 'core.components:UIComponent')
        self.assertEqual(contract._direct_property(method(setter=True), setter=True)[1], 'core.components:UIComponent')
        self.assertIsNone(contract._direct_property(method(name='_selectable')))
        self.assertIsNone(contract._direct_property(method(setter=True)))
        altered = method()
        altered['instruction_symbols']['instructions'][3]['operands'] = [8]
        with self.assertRaisesRegex(ValueError, 'original_instruction_disagrees'):
            contract._direct_property(altered)

    def test_direct_field_requires_exact_qname_and_canonical_byte_under_same_owner(self):
        source = method()
        source['dispatch']['declaration']['abc_file'] = '0x70000'
        binding = slot(5, index=0xb9)
        row_key = (0x30000, 64, 0x20010, 0x30000, 64)
        field_key = (0x800b9, 1, 0x81000, 0x80000, 0xba)
        fields = {row_key: bytes.fromhex(binding['raw_hex']), field_key: b'\x01'}
        view = SimpleNamespace(read=lambda *key: fields[key])
        chain = [{'address': 0x20000, 'rows': 0x30000, 'count': 1, 'base_index': 0}]
        item = {'as3': '0x80000', 'owner_slot': '0x81000', 'traits': '0x60000', 'display': '0x82000'}
        qname = {'interned_name': {'node': '0x31000'}, 'namespace': {'address': '0x40000'}}
        with patch.object(contract, '_resolve', return_value={'_enabled': qname}):
            field = contract._direct_field(view, chain, item, source)
            self.assertTrue(field['raw_value'])
            self.assertEqual(field['field']['owner_slot'], item['owner_slot'])
            self.assertEqual(field['field']['expected_owner'], item['as3'])
            fields[field_key] = b'\x02'
            with self.assertRaisesRegex(ValueError, 'noncanonical_boolean'):
                contract._direct_field(view, chain, item, source)

    def test_opt_in_rejects_product_sink_and_external_paths_before_io(self):
        for options in ({'read_fence_sink': lambda _: None}, {'focus_path': ('_skin',)},
                        {'root_path': ('parent',)}, {'focus_fields': ('_enabled',)},
                        {'home_select_predicate': True}):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'enabled_contract_options_invalid'):
                probe.probe_registered_ui(None, game={}, session_id='fixture', enabled_contract=True,
                    details=True, focus_only=True, focus_input_scope=True, **options)

    def test_pending_handoff_refuses_promoted_or_different_packet_results(self):
        for changed in ({'enabled': True}, {'product_eligible': True}, {'native_packet_id': 2},
                        {'property_lookup_verified': True}, {'actual_invocation_verified': True}):
            observed = {'native_packet_id': 1, 'build_id': contract.BUILD_ID,
                'kind': 'current_enabled_contract_research', 'state': 'pending_caller_packet_validation',
                'all_helper_callback_dependencies_rechecked': True, 'actual_invocation_verified': False,
                'property_lookup_verified': False, 'product_eligible': False, 'enabled': None,
                'activation_available': None, **changed}
            io = SimpleNamespace(session=SimpleNamespace(packet_id=1), phase='discovery')
            with self.subTest(changed=changed), patch.object(contract, 'read_current_enabled_contract', return_value=observed):
                with self.assertRaisesRegex(ValueError, 'enabled_contract_result_unverified'):
                    probe.attach_enabled_contract(io, {'details': {}})
            self.assertEqual(io.phase, 'discovery')

    def test_new_research_runs_before_native_end_and_drops_invalid_result(self):
        for bad_end in (False, True):
            session = Session()
            session.end_failure = bad_end
            order = []

            def observe(reader, *, candidate):
                self.assertIs(reader.session, session)
                self.assertEqual(reader.phase, 'current_enabled_contract')
                self.assertEqual(order, ['scope', 'route'])
                order.append('enabled')
                reader.read(session.component, 8, session.owner, session.component, 0x158)
                return {'native_packet_id': reader.session.packet_id, 'build_id': contract.BUILD_ID,
                    'kind': 'current_enabled_contract_research', 'state': 'pending_caller_packet_validation',
                    'all_helper_callback_dependencies_rechecked': True, 'actual_invocation_verified': False,
                    'property_lookup_verified': False, 'product_eligible': False, 'enabled': None,
                    'activation_available': None}

            with self.subTest(bad_end=bad_end), \
                 patch.object(probe, 'attach_focus_input_scope', side_effect=lambda *_: order.append('scope')), \
                 patch.object(probe, 'attach_input_route_gate', side_effect=lambda *_: order.append('route')), \
                 patch.object(contract, 'read_current_enabled_contract', side_effect=observe):
                result, *_ = fixtures.RegisteredProbeTests().run_probe(session, details=True,
                    focus_only=True, focus_input_scope=True, enabled_contract=True)
            self.assertEqual(order, ['scope', 'route', 'enabled'])
            self.assertEqual(result['complete'], not bad_end, result.get('error'))
            if bad_end:
                self.assertNotIn('candidates', result)
            else:
                self.assertIsNone(result['candidates'][0]['details']['enabled_contract']['enabled'])


if __name__ == '__main__':
    unittest.main()
