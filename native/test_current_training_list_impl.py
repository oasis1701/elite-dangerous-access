"""Invented current VList and non-display implementation, with real ABC readers."""
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native import current_training_list_impl as module
from native import registered_ui_probe, session_panel_semantics
from native.test_dropdown_expansion import ExpansionMemory
from native.test_session_panel_semantics import SessionPanelMemory, finish_texts
from native import test_registered_ui_probe as probe_tests
from native.test_ui_scheduler_registry import Session


class Memory(ExpansionMemory):
    def __init__(self):
        super().__init__()
        self.base = self.module_base
        self.session = SimpleNamespace(build_id=module.BUILD_ID, module_base=self.base, packet_id=3)
        self.phase = 'discovery'
        self.io = self
        self.vlist = {k: int(self.skin[k], 0) for k in ('as3', 'owner_slot', 'traits', 'display')}
        self.s = self.vlist['as3']
        self.rename(self.skin_parent, 'core.components.abstract', 'ListBase')
        self.rename(self.skin_t, 'core.components', 'VList')
        self.private_ns = self.namespace('', 3)
        self.impl_name, self.setter_name, self.storage_name = map(
            self.string, ('_listImpl', 'setSelectedIndex', '_selectedIndex'))
        for i, name, kind, offset, ns in (
                (0, self.impl_name, 3, 0x110, self.private_ns),
                (1, self.setter_name, 11, 1, self.public_ns)):
            row = self.skin_rows + i * 64
            self.pack(row, '<QqIiQ', name, -1, kind << 6, offset, ns)
        self.impl_slot = self.s + 0x110
        self.impl = self.alloc(0x180)
        self.impl_traits = self.make_traits('fixture::ConcreteList', [
            ('setSelectedIndex', 11, 1), ('getSelectedIndex', 11, 2), ('_selectedIndex', 6, 0x50)])
        self.impl_rows = struct.unpack_from('<Q', self.data, self.impl_traits + 0x38)[0]
        self.pack(self.impl_rows, '<Q', self.setter_name)
        self.pack(self.impl_rows + 128, '<Q', self.storage_name)
        for i in range(3):
            self.pack(self.impl_rows + i * 64 + 24, '<Q', self.public_ns)
            self.pack(self.impl_rows + i * 64 + 40, '<Q', self.file)
        self.pack(self.impl_slot, '<Q', self.impl)
        self.pack(self.impl, '<Q', self.base + 0x04df8910)
        self.pack(self.impl + 0x28, '<Q', self.impl_traits)
        self.pack(self.impl + 0x50, '<i', -1)
        glob = struct.unpack_from('<Q', self.data, self.skin_parent + 0xe8)[0]
        self.pack(self.impl_traits + 0xe8, '<Q', glob)
        table, values = self.alloc(24), self.alloc(96)
        self.pack(self.impl_traits + 0xb8, '<Q', table)
        self.pack(table, '<3Q', self.impl_traits, values, 3)
        for index, method in ((1, 2), (2, 3)):
            self.pack(values + index * 32, '<I12xIIQ', 6, method, 0, self.impl_traits)

        pool, strings, cache = self.alloc(2800*16), self.alloc(32), self.alloc(32)
        self.pack(self.abc + 0x148, '<3Q', pool, 2800, 2800)
        self.pack(self.abc + 0x100, '<3Q', strings, 4, 4)
        self.pack(self.file + 0x58, '<3Q', cache, 4, 4)
        self.cache = cache
        self.pack(self.namespaces + 24, '<IIQQ', 3, 0, self.source + 0x28, 0)
        self.pack(self.ns_entries[1] + 32, '<Q', self.private_ns)
        for i, operand, ns, text, node in (
                (1, 2798, 1, '_listImpl', self.impl_name),
                (2, 385, 2, 'setSelectedIndex', self.setter_name),
                (3, 3, 2, '_selectedIndex', self.storage_name)):
            raw = text.encode()
            record = self.source + 0x28 + i * 64
            self.data[record:record+1+len(raw)] = bytes((len(raw),)) + raw
            self.pack(strings + 8*i, '<Q', record)
            self.pack(cache + 8*i, '<Q', node)
            self.pack(pool + 16*operand, '<4I', ns, 0xffffffff, i, 0)

        original, mapping, runtime = self.alloc(24), self.alloc(16), self.alloc(240)
        self.pack(self.abc + 0x90, '<3Q', original, 3, 3)
        self.pack(self.abc + 0xa8, '<2Q', mapping, 4)
        self.pack(self.file + 0x130, '<3Q', runtime, 3, 3)
        for method, stack, local, scope, code in (
                (1, 2, 2, 12, module.VLIST_SETTER),
                (2, 2, 2, 0, bytes.fromhex('d030d0d1610347')),
                (3, 1, 1, 0, bytes.fromhex('d030d0660348'))):
            index = method - 1
            body = bytes((method, stack, local, scope, scope+1, len(code))) + code + b'\0\0'
            record = self.source + 0x28 + 0x500 + 64 * index
            self.data[record:record+len(body)] = body
            self.pack(original + 8 * index, '<Q', record)
            self.pack(mapping + 4 * method, '<I', index)
            self.pack(runtime + 80 * index + 8, '<Q', record + len(body))
            if method == 1:
                self.wrapper_code = record + 6

    def rename(self, traits, uri, name):
        ns = struct.unpack_from('<Q', self.data, traits + 0xd8)[0]
        self.pack(ns + 0x38, '<Q', self.string(uri))
        self.pack(traits + 0xe0, '<Q', self.string(name))

    def class_name(self, _item):
        return module.LIST_CLASS

    def describe(self, item):
        return {**item, 'class': self.class_name(item)}

    def collect(self):
        return module.read_training_list_impl(self, self.vlist)


class TrainingListImplTests(unittest.TestCase):
    def test_real_owned_class_dispatch_original_and_index_bytes(self):
        m = Memory()
        result = m.collect()
        self.assertEqual(result['implementation']['class']['qualified_name'], 'fixture::ConcreteList')
        self.assertEqual(result['implementation']['owner_slot'], m.impl_slot)
        self.assertEqual(result['vlist_setter']['original_body']['code_hex'], module.VLIST_SETTER.hex())
        for name in ('setSelectedIndex', 'getSelectedIndex'):
            method = result['methods'][name]
            self.assertEqual(method['state'], 'current_original_observed')
            self.assertEqual(method['direct_index']['read_tuple'], [m.impl+0x50, 4, m.impl_slot, m.impl, 0x54])
            self.assertEqual(method['direct_index']['integer_candidate'], -1)
        self.assertIsNone(result['selected'])
        self.assertFalse(result['native_end_verified'])
        self.assertEqual(m.phase, 'discovery')

    def test_old_method_body_and_actual_namespace_identity_are_required(self):
        for change in ('code', 'name'):
            with self.subTest(change=change):
                m = Memory()
                if change == 'code':
                    m.data[m.wrapper_code + 6] = 0xd2
                else:
                    m.pack(m.cache+8, '<Q', m.string('_listImpl'))
                with self.assertRaisesRegex(ValueError, 'vlist_delegate_body_unsupported|exact_dispatch_ambiguous'):
                    m.collect()

    def test_null_tagged_and_foreign_implementation(self):
        m = Memory()
        m.pack(m.impl_slot, '<Q', 0)
        self.assertEqual(m.collect()['state'], 'null')
        for change in ('tag', 'type'):
            with self.subTest(change=change):
                m = Memory()
                if change == 'tag':
                    m.pack(m.impl_slot, '<Q', m.impl | 1)
                else:
                    m.pack(m.impl, '<Q', m.base + 0x04e15b00)
                with self.assertRaisesRegex(ValueError, 'object_reference_not_strong|object_instance_type_unverified'):
                    m.collect()

    def test_two_exact_setter_rows_are_kept_without_choosing_one(self):
        m = Memory()
        m.data[m.impl_rows+64:m.impl_rows+128] = m.data[m.impl_rows:m.impl_rows+64]
        result = m.collect()
        setter = result['methods']['setSelectedIndex']
        self.assertEqual(setter['state'], 'ambiguous')
        self.assertEqual(len(setter['bindings']), 2)
        self.assertNotIn('method', setter)

    def test_final_index_change_and_packet_swap_reject(self):
        for change in ('index', 'packet'):
            with self.subTest(change=change):
                m = Memory()
                original = m.read
                reads = []

                def drift(address, size, *anchor):
                    if address == m.impl + 0x50:
                        reads.append(address)
                        if change == 'packet':
                            m.session.packet_id += 1
                        elif len(reads) == 2:
                            m.pack(address, '<i', 3)
                    return original(address, size, *anchor)

                m.read = drift
                with self.assertRaisesRegex(ValueError, 'focus_domain_bytes_changed|packet_changed'):
                    m.collect()
                self.assertEqual(m.phase, 'discovery')

    def test_full_panel_keeps_actual_focused_row_toggles_and_preview_separate(self):
        memory = SessionPanelMemory()
        traits = memory.make_traits(session_panel_semantics.SESSION_ROW, [
            ('_isFocused', 5, 0x234), ('_skin', 3, 0x258), ('_parentFocusElement', 3, 0x270),
            ('_toggled', 5, 0x1c1)])
        for i, row in enumerate(memory.rows):
            memory.set_traits(row, traits)
            memory.pack(int(row['as3'], 0) + 0x1c1, '<B', int(i == 0))
        observed = {}
        original = session_panel_semantics.read_session_list

        def attach(packet, item, *, _visible_rows):
            self.assertEqual(packet.class_name(item), session_panel_semantics.SESSION_LIST)
            self.assertEqual(item['owner_slot'], int(memory.panel_info['as3'], 0) + 0x288)
            self.assertEqual(packet.io.session.packet_id, memory.packet_id)
            self.assertEqual(len(_visible_rows[0]), _visible_rows[1]['count'])
            observed.update(selected=None, packet=memory.packet_id)
            return observed

        def opted(packet, chain, named):
            return original(packet, chain, named, training_list_impl=True)

        with (patch('native.test_session_panel_semantics.read_session_list', side_effect=opted),
              patch.object(module, 'read_training_list_impl', side_effect=attach)):
            result, reads = memory.collect(index=1)
        finish_texts(memory, reads)
        self.assertEqual([row['fields']['_toggled']['value'] for row in result['controls']], [True, False])
        self.assertEqual(result['focused_candidate']['label'], 'Second session')
        self.assertEqual(result['preview_title']['title'], 'Pilot Assessment (Tutorial)\r')
        self.assertIs(result['training_list_impl_research'], observed)
        self.assertIsNone(result['preview_title']['selected'])

    def test_probe_rejects_non_boolean_missing_scope_and_product_sinks_before_reads(self):
        base = {'details': True, 'focus_input_scope': True, 'training_list_impl': True}
        for overrides in ({'training_list_impl': 1}, {'focus_input_scope': False}, {'focus_only': True},
                          {'world_activity': True}, {'read_fence_sink': lambda _fence: None}):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(ValueError, 'training_list_impl_options_invalid'):
                registered_ui_probe.probe_registered_ui(None, game={}, session_id='fixture', **(base | overrides))

    def test_training_observation_is_removed_if_same_native_end_does_not_finish(self):
        for end_packet in (1, 2):
            with self.subTest(end_packet=end_packet):
                session = Session()
                end = session.end

                def finish():
                    return {**end(), 'packet_id': end_packet, 'commands': session.command_id-1,
                            'identity_and_file_verified_at_end': True,
                            'mapping_validation': 'packet_observed_pages_initial_ranges_and_end_v3'}

                session.end = finish
                observation = {'kind': 'current_training_list_impl_research', 'product_eligible': False,
                               'native_end_verified': False, 'all_dependencies_rechecked': True,
                               'native_packet_id': 1}
                menu = {'training_list_impl_research': observation}

                def details(*_args, **kwargs):
                    self.assertIs(kwargs['training_list_impl'], True)
                    return {'menu_state': 'supported_session_list', 'menu': menu}

                with (patch.object(registered_ui_probe, 'attach_focus_input_scope'),
                      patch.object(registered_ui_probe, 'attach_input_route_gate')):
                    result, *_ = probe_tests.RegisteredProbeTests().run_probe(
                        session, details=True, focus_input_scope=True, training_list_impl=True,
                        detail_callback=details)
                self.assertIs(result['complete'], end_packet == 1)
                self.assertIs(observation['native_end_verified'], end_packet == 1)
                self.assertEqual('candidates' in result, end_packet == 1)
