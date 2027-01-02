"""Composition failures and candidate boundaries; no real process or game."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from native import registered_ui_probe as module
from native.test_ui_scheduler_registry import Session
from native.ui_scheduler_registry import REGISTRY_RVA


class MainMenuFocusJoinTests(unittest.TestCase):
    def setUp(self):
        self.row = {'as3': '0x20000', 'traits': '0x30000', 'display': '0x40000',
                    'class': {'qualified_name': 'fixture::Button'}}
        self.named = {'current_focus': dict(self.row)}

    def test_home_requires_all_current_identity_fields_and_exact_class(self):
        menu = {'status': 'supported_home', 'focused_candidate': self.row}
        self.assertTrue(module.require_main_menu_focus_agreement(self.named, menu, {}))
        for key in ('as3', 'traits', 'display', 'class'):
            different = dict(self.row)
            different[key] = {'qualified_name': 'fixture::Other'} if key == 'class' else '0x50000'
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'named_content_focus_disagrees'):
                module.require_main_menu_focus_agreement({'current_focus': different}, menu, {})

    def test_cards_use_current_logical_vector_and_never_display_order(self):
        menu = {'status': 'supported_options', 'focused_index_zero_based': 0}
        artifact = {'controls': [self.row], 'logical_renderer_vector': {},
                    'focused_leaf_candidate': self.row['as3']}
        self.assertTrue(module.require_main_menu_focus_agreement(self.named, menu, {'rows': artifact}))
        with self.assertRaisesRegex(ValueError, 'vector_ambiguous'):
            module.require_main_menu_focus_agreement(self.named, menu, {'a': artifact, 'b': artifact})
        artifact['focused_leaf_candidate'] = '0x80000'
        with self.assertRaisesRegex(ValueError, 'leaf_disagrees'):
            module.require_main_menu_focus_agreement(self.named, menu, {'rows': artifact})

    def test_supported_missing_focus_rejects_and_unsupported_never_asserts_agreement(self):
        with self.assertRaisesRegex(ValueError, 'named_content_focus_disagrees'):
            module.require_main_menu_focus_agreement({'current_focus': None},
                {'status': 'supported_home', 'focused_candidate': self.row}, {})
        self.assertFalse(module.require_main_menu_focus_agreement(self.named, {'status': 'unsupported_view'}, {}))


class InputMethodLinkCompositionTests(unittest.TestCase):
    def fixture(self):
        root = {'as3': '0x10000', 'owner_slot': '0x12000', 'traits': '0x14000', 'display': '0x16000'}
        item = {'as3': '0x20000', 'owner_slot': '0x22000', 'traits': '0x24000', 'display': '0x26000'}
        chain = {'root': root['display'], 'resource': '0x30000'}
        return {'chain': chain, 'root': dict(root), 'details': {
            'input_route': {'chain': dict(chain)},
            'named_focus': {'current_focus': {**item, 'root': root}},
            'focus_input_scope': {'current_focus': dict(item), 'root': dict(root)},
            'focus_original_methods': {'item': dict(item)}}}

    def test_same_candidate_local_objects_and_uncached_phase_only(self):
        from native import current_input_method_link
        candidate = self.fixture()
        reader = Mock(); reader.phase = 'discovery'
        def read(io, *, focus_scope, named_original):
            self.assertIs(io, reader)
            self.assertEqual(io.phase, 'current_input_method_link')
            self.assertIs(focus_scope, candidate['details']['focus_input_scope'])
            self.assertIs(named_original, candidate['details']['focus_original_methods'])
            return {'product_eligible': False}
        with patch.object(current_input_method_link, 'read_current_input_method_link', side_effect=read):
            module.attach_input_method_link(reader, candidate)
        self.assertEqual(reader.phase, 'discovery')
        self.assertFalse(candidate['details']['input_method_link']['product_eligible'])

    def test_foreign_root_focus_slot_or_resource_never_reaches_helper(self):
        from native import current_input_method_link
        for target in ('root_display', 'root_instance', 'candidate_root', 'focus', 'original', 'resource'):
            candidate = deepcopy(self.fixture()); d = candidate['details']
            if target == 'root_display': d['focus_input_scope']['root']['display'] = '0x80000'
            elif target == 'root_instance': d['focus_input_scope']['root']['as3'] = '0x80000'
            elif target == 'candidate_root': candidate['root']['owner_slot'] = '0x80000'
            elif target == 'focus': d['focus_input_scope']['current_focus']['owner_slot'] = '0x80000'
            elif target == 'original': d['focus_original_methods']['item']['as3'] = '0x80000'
            else: d['input_route']['chain']['resource'] = '0x80000'
            reader = Mock(); reader.phase = 'discovery'
            with self.subTest(target=target), patch.object(current_input_method_link,
                    'read_current_input_method_link') as helper, self.assertRaisesRegex(ValueError, 'candidate_disagrees'):
                module.attach_input_method_link(reader, candidate)
            helper.assert_not_called()
            self.assertEqual(reader.phase, 'discovery')

    def test_helper_failure_restores_phase_without_result(self):
        from native import current_input_method_link
        candidate = self.fixture(); reader = Mock(); reader.phase = 'discovery'
        with patch.object(current_input_method_link, 'read_current_input_method_link',
                side_effect=ValueError('fixture_current_changed')), self.assertRaises(ValueError):
            module.attach_input_method_link(reader, candidate)
        self.assertEqual(reader.phase, 'discovery')
        self.assertNotIn('input_method_link', candidate['details'])


class RegisteredProbeTests(unittest.TestCase):
    def run_probe(self, session=None, *, rows=None, settled=True, details=False,
                  chain_change=False, detail_error=False, duplicate_group=False, game=None,
                  detail_callback=None, final_chain_read=None, **probe_options):
        session = session or Session()
        chain = {'resource': '0x20000', 'resource_owner_slot': '0x30010', 'manager': '0x2400000',
                 'root': '0x50000', 'root_owner_slot': '0x60000'}
        if rows is None:
            rows = [{'resource': '0x20000', 'node': '0x30000', 'target_mask_set': True,
                     'passes_resource_dispatch_gate': True}]
        def registry(read, module_read, **_):
            nonlocal heap_read
            heap_read = read
            module_read(REGISTRY_RVA + 0x30, 16)
            read(session.component, 8, session.owner, session.component, 0x158)
            return {'components': [{}, {}] if duplicate_group else [{}]}
        heap_read = None
        chain_reader = Mock()
        def read_chain(resource, slot, manager):
            if final_chain_read is not None and chain_reader.chain.call_count > 1:
                heap_read(*final_chain_read)
            return {**chain, 'resource': hex(resource), 'resource_owner_slot': hex(slot), 'manager': hex(manager)}
        chain_reader.chain.side_effect = read_chain
        if chain_change:
            chain_reader.chain.side_effect = [chain, {**chain, 'root': '0x50008'}]
        graph = Mock()
        graph.class_name.return_value = 'MainMenuApp'
        graph.describe.return_value = {'display': '0x50000', 'class': 'MainMenuApp'}
        with patch.object(module, 'read_ui_scheduler_components', side_effect=registry), \
             patch.object(module, 'read_registered_buttons', return_value={
                 'settled': settled, 'manager': hex(session.manager), 'resources': rows}), \
             patch.object(module, 'RegisteredResourceChain', return_value=chain_reader), \
             patch.object(module, 'DiscoveryPacket', return_value=graph), \
             patch.object(module, 'current_details', side_effect=ValueError('fixture_detail_failure')
                          if detail_error else detail_callback, return_value={'menu_state': 'fixture'}) as detail:
            result = module.probe_registered_ui(session, game=game or session.game,
                                                session_id='invented', details=details, **probe_options)
        return result, session, chain_reader, detail

    def test_two_passing_targets_are_retained_without_choosing_global_focus(self):
        rows = [{'resource': hex(0x20000 + i * 0x1000), 'node': hex(0x30000 + i * 0x100),
                 'target_mask_set': True, 'passes_resource_dispatch_gate': True} for i in range(2)]
        result, session, _, _ = self.run_probe(rows=rows)
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(result['candidate_count'], 2)
        for key in ('global_uniqueness_verified', 'active_input_owner_verified', 'product_eligible'):
            self.assertFalse(result[key])
        self.assertGreaterEqual(session.counts[('module', (REGISTRY_RVA + 0x30, 16))], 3)

    def test_completed_empty_registry_does_not_compile_or_publish_a_fence(self):
        fence_sink, cold_sink = Mock(), Mock()
        result, session, *_ = self.run_probe(rows=[], details=True, focus_input_scope=True, read_fence_sink=fence_sink,
            _current_projection_cold_sink=cold_sink)
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(result['state'], 'no_registered_target_root')
        self.assertEqual(result['candidate_count'], 0)
        self.assertEqual(result['candidates'], [])
        self.assertTrue(result['packet_end']['validated'])
        self.assertIsNone(session.packet_id)
        fence_sink.assert_not_called()
        cold_sink.assert_not_called()

    def test_activity_owners_use_only_current_settled_gated_group_anchors(self):
        from native import current_activity_owners
        seen = []
        def collect(reader, *, build_id, module_base, chain):
            self.assertEqual(reader.phase, 'current_activity_owners')
            self.assertIsNotNone(reader.session.packet_id)
            self.assertEqual(module_base, reader.session.module_base)
            self.assertEqual(chain['resource'], '0x21000')
            self.assertEqual(chain['resource_owner_slot'], '0x30110')
            seen.append(chain)
            return {'product_eligible': False, 'caller_native_end_required': True}
        rows = [{'resource': '0x20000', 'node': '0x30000', 'target_mask_set': False,
                 'passes_resource_dispatch_gate': True},
                {'resource': '0x21000', 'node': '0x30100', 'target_mask_set': True,
                 'passes_resource_dispatch_gate': True}]
        with patch.object(current_activity_owners, 'read_current_activity_owners', side_effect=collect):
            result, *_ = self.run_probe(rows=rows, activity_owners=True)
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0], result['candidates'][0]['chain'])
        self.assertFalse(result['product_eligible'])
        self.assertFalse(result['candidates'][0]['activity_owners']['product_eligible'])

    def test_activity_owners_never_run_by_default_or_from_unsettled_group(self):
        from native import current_activity_owners
        with patch.object(current_activity_owners, 'read_current_activity_owners') as collect:
            result, *_ = self.run_probe()
            self.assertTrue(result['complete'])
            self.assertNotIn('activity_owners', result['candidates'][0])
            result, *_ = self.run_probe(settled=False, activity_owners=True)
            self.assertFalse(result['complete'])
            collect.assert_not_called()

    def test_activity_owner_diagnostics_cannot_survive_helper_or_end_failure(self):
        from native import current_activity_owners
        for failure in ('helper', 'end', 'pending', 'chain'):
            with self.subTest(failure=failure):
                session = Session()
                session.end_failure, session.end_pending = failure == 'end', failure == 'pending'
                with patch.object(current_activity_owners, 'read_current_activity_owners',
                        side_effect=ValueError('fixture_owner_changed') if failure == 'helper' else None,
                        return_value={'product_eligible': False}):
                    result, *_ = self.run_probe(session, activity_owners=True, chain_change=failure == 'chain')
                self.assertFalse(result['complete'])
                self.assertNotIn('candidates', result)

    def test_activity_owner_research_cannot_enroll_product_fence(self):
        session = Session()
        with self.assertRaisesRegex(ValueError, 'limits_invalid'):
            self.run_probe(session, activity_owners=True, read_fence_sink=lambda _: None)
        self.assertIsNone(session.packet_id)
        self.assertEqual(session.calls, [])

    def test_named_original_requires_one_current_selector_and_research_only(self):
        selector = {'name': 'handleInput', 'namespace_kind_low4': 0,
                    'namespace_uri': 'core.focus:IFocusElement', 'storage_kind': 11}
        for options in ({'focus_original_selectors': []}, {'focus_original_selectors': None},
                        {'focus_original_selectors': [selector] * 2}, {'focus_method_containers': 1},
                        {'read_fence_sink': lambda _: None}, {'focus_only': False}):
            session = Session()
            invalid = dict(focus_named_original=True, focus_only=True, focus_original_selectors=[selector])
            invalid.update(options)
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.run_probe(session, details=True, **invalid)
            self.assertIsNone(session.packet_id)
        result, _, _, detail = self.run_probe(details=True, focus_only=True,
            focus_named_original=True, focus_original_selectors=[selector])
        self.assertTrue(result['complete'])
        self.assertTrue(detail.call_args.kwargs['focus_named_original'])
        self.assertEqual(detail.call_args.kwargs['focus_original_selectors'], [selector])

    def test_named_method_ancestry_must_survive_outer_uncached_recheck(self):
        # A helper's provisional result cannot exempt its earlier ancestry
        # reads from the composition's final consistency checks.
        session = Session()
        def collect(reader, *_args, **_kwargs):
            reader.read(session.component, 8, session.owner, session.component, 0x158)
            session.pack(session.component, '<Q', 0x12345678)
            return {'focus_original_methods': {'caller_uncached_recheck_required': True}}
        result, *_ = self.run_probe(session, details=True, detail_callback=collect)
        self.assertFalse(result['complete'])
        self.assertNotIn('candidates', result)

    def test_input_method_link_requires_local_named_focus_scope_and_no_fence(self):
        selector = {'name': 'handleInput', 'namespace_kind_low4': 0,
                    'namespace_uri': 'core.focus:IFocusElement', 'storage_kind': 11}
        for change in ({'focus_input_scope': False}, {'focus_named_original': False},
                       {'focus_path': ['_skin']}, {'root_path': ['content']},
                       {'read_fence_sink': lambda _: None}):
            options = dict(details=True, focus_only=True, focus_input_scope=True,
                           focus_named_original=True, input_method_link=True, focus_original_selectors=[selector])
            options.update(change); session = Session()
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_probe(session, **options)
            self.assertIsNone(session.packet_id)

    def test_mask_gate_and_empty_list_never_fall_back_to_first_resource(self):
        for rows in ([], [{'resource': '0x20000', 'node': '0x30000', 'target_mask_set': False,
                           'passes_resource_dispatch_gate': True}],
                     [{'resource': '0x20000', 'node': '0x30000', 'target_mask_set': True,
                       'passes_resource_dispatch_gate': False}]):
            result, _, chain, details = self.run_probe(rows=rows, details=True)
            self.assertTrue(result['complete'], result.get('error'))
            self.assertEqual(result['candidates'], [])
            chain.chain.assert_not_called()
            details.assert_not_called()

    def test_any_late_failure_removes_all_nested_diagnostics(self):
        for failure in ('pending', 'end', 'chain', 'details', 'dirty', 'duplicate'):
            with self.subTest(failure=failure):
                session = Session()
                session.end_pending, session.end_failure = failure == 'pending', failure == 'end'
                result, *_ = self.run_probe(session, settled=failure != 'dirty',
                    details=True, chain_change=failure == 'chain', detail_error=failure == 'details',
                    duplicate_group=failure == 'duplicate')
                self.assertFalse(result['complete'])
                for key in ('registry', 'button_groups', 'candidates'):
                    self.assertNotIn(key, result)

    def test_module_change_during_heap_recheck_invalidates_candidate(self):
        session = Session()
        def changed(memory, key, raw):
            if key[0] == 'read' and memory.counts[key] == 2:
                memory.pack(memory.g + 0x30, '<Q', 4)
            return raw
        session.after_call = changed
        result, *_ = self.run_probe(session)
        self.assertFalse(result['complete'])
        self.assertIn('module_packet_value_changed', result['error']['message'])
        self.assertNotIn('candidates', result)

    def test_identity_mismatch_is_rejected_before_packet_and_reads(self):
        session = Session()
        result, *_ = self.run_probe(session, game={**session.game, 'creation': 93})
        self.assertFalse(result['complete'])
        self.assertIsNone(session.packet_id)
        self.assertEqual(session.calls, [])

    def test_coordinator_invalidation_clears_successful_nested_results(self):
        result, *_ = self.run_probe()
        self.assertTrue(result['complete'])
        module.invalidate(result)
        self.assertFalse(result['complete'])
        for key in ('registry', 'button_groups', 'candidates'):
            self.assertNotIn(key, result)
        self.assertNotIn('candidate_count', result)
        self.assertEqual(result['state'], 'invalidated')

    def test_cli_coordinator_after_failure_cannot_leave_success_count(self):
        result, session, *_ = self.run_probe()
        session.digest = 'fixture-only'
        state = {'game': session.game, 'session_id': 'invented'}
        context = MagicMock()
        context.__enter__.return_value = session
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'capture'
            with patch.object(module, 'require_current_state', side_effect=[
                    (state, None, {}), (state, None, {}), ValueError('fixture_coordinator_changed')]), \
                 patch.object(module, 'state_key', return_value='invented'), \
                 patch.object(module, 'ModuleWatchSession', return_value=context), \
                 patch.object(module, 'probe_registered_ui', return_value=result), redirect_stdout(io.StringIO()) as printed:
                code = module.main(['--state', str(Path(temporary) / 'state.json'),
                                    '--collector', str(Path(temporary) / 'collector.exe'), '--output', str(output)])
            self.assertEqual(code, 2)
            saved = json.loads((output / 'summary.json').read_text(encoding='utf-8'))
            self.assertFalse(saved['complete'])
            self.assertEqual(saved['state'], 'invalidated')
            for key in ('registry', 'button_groups', 'candidates', 'candidate_count'):
                self.assertNotIn(key, saved)
            self.assertIsNone(json.loads(printed.getvalue())['candidate_count'])

    def test_late_text_failure_and_native_end_failure_discard_values(self):
        from native import late_text_probe
        for failure in ('text_changed', 'unrechecked', 'end', 'pending'):
            with self.subTest(failure=failure):
                session = Session()
                session.end_failure, session.end_pending = failure == 'end', failure == 'pending'
                def collect(reader, *_args, **_kwargs):
                    target = {'value': None}
                    reader.pending_late_texts.append((Mock(), {}, target, 'value'))
                    return target
                with patch.object(late_text_probe, 'read_late_text_batch',
                        side_effect=ValueError('late_text_dependency_changed') if failure == 'text_changed' else None,
                        return_value=[{'text': 'fixture value',
                                      'dependency_rechecks_complete': failure != 'unrechecked'}]):
                    result, *_ = self.run_probe(session, details=True, detail_callback=collect)
                self.assertFalse(result['complete'])
                for key in ('registry', 'button_groups', 'candidates', 'candidate_count'):
                    self.assertNotIn(key, result)

    def test_late_text_is_not_read_until_saved_metadata_has_been_rechecked(self):
        from native import late_text_probe
        session = Session()
        def collect(reader, *_args, **_kwargs):
            target = {'value': None}
            reader.pending_late_texts.append((Mock(), {}, target, 'value'))
            return target
        def read_late(items, *, io):
            self.assertEqual(len(items), 1)
            self.assertEqual(io.phase, 'end_recheck')
            self.assertTrue(io.saved)
            self.assertEqual(io.session.packet_id, 1)
            self.assertGreaterEqual(session.counts[('read',
                (session.component, 8, session.owner, session.component, 0x158))], 2)
            return [{'text': 'fixture value', 'dependency_rechecks_complete': True,
                    'state': 'pending_native_packet_end'}]
        with patch.object(late_text_probe, 'read_late_text_batch', side_effect=read_late) as late:
            result, *_ = self.run_probe(session, details=True, detail_callback=collect)
        self.assertTrue(result['complete'], result.get('error'))
        late.assert_called_once()
        self.assertEqual(result['candidates'][0]['details']['value'], 'fixture value')
        self.assertFalse(result['product_eligible'])
        self.assertIsNone(session.packet_id)

    def test_incomplete_late_batch_discards_all_candidates(self):
        from native import late_text_probe
        def collect(reader, *_args, **_kwargs):
            target = {'value': None}
            reader.pending_late_texts.append((Mock(), {}, target, 'value'))
            return target
        with patch.object(late_text_probe, 'read_late_text_batch', return_value=[]):
            result, *_ = self.run_probe(details=True, detail_callback=collect)
        self.assertFalse(result['complete'])
        self.assertEqual(result['error']['message'], 'registered_ui_late_text_batch_incomplete')
        self.assertNotIn('candidates', result)

    def test_method_scope_is_diagnostic_only_and_bounded_before_reads(self):
        for options in ({'focus_method_containers': True}, {'focus_method_containers': 5},
                        {'focus_method_containers': 2},
                        {'focus_method_containers': 2, 'focus_only': True, 'focus_text': True,
                         'focus_path': ['textField']}):
            session = Session()
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'limits_invalid'):
                module.probe_registered_ui(session, game=session.game, session_id='invented',
                                           details=True, **options)
            self.assertEqual(session.calls, [])
            self.assertIsNone(session.packet_id)
        result, _, _, details = self.run_probe(details=True, focus_only=True,
                                               focus_method_containers=2)
        self.assertTrue(result['complete'])
        self.assertEqual(details.call_args.kwargs['focus_method_containers'], 2)

    def test_text_validator_runs_after_late_reads_and_failure_discards_every_candidate(self):
        from native import late_text_probe
        for fail in (False, True):
            session = Session()
            calls = []
            def collect(reader, *_args, **_kwargs):
                target = {'title': None}
                reader.pending_late_texts.append((Mock(), {}, target, 'title'))
                def validate():
                    self.assertEqual(target['title'], 'fixture dialog title')
                    self.assertEqual(target['title_state'], 'observed_text_pending_native_end')
                    self.assertIsNotNone(session.packet_id)
                    calls.append('validate')
                    if fail:
                        raise ValueError('fixture_dialog_text_owner_changed')
                reader.pending_text_validators.append(validate)
                return target
            with patch.object(late_text_probe, 'read_late_text_batch', return_value=[{
                    'text': 'fixture dialog title', 'dependency_rechecks_complete': True}]):
                result, *_ = self.run_probe(session, details=True, detail_callback=collect)
            self.assertEqual(calls, ['validate'])
            self.assertIs(result['complete'], not fail)
            self.assertFalse(result['product_eligible'])
            if fail:
                self.assertNotIn('candidates', result)
                self.assertIn('text_owner_changed', result['error']['message'])

    def test_detached_diagnostic_is_opt_in_focus_only_without_text_or_product_promotion(self):
        for options in ({'focus_dropdown_detached':True},{'focus_only':True,'focus_dropdown_detached':1},
                        {'focus_only':True,'focus_dropdown_detached':True,'focus_text':True,'focus_path':['_skin']}):
            session=Session()
            with self.subTest(options=options),self.assertRaisesRegex(ValueError,'limits_invalid'):
                module.probe_registered_ui(session,game=session.game,session_id='invented',details=True,**options)
            self.assertEqual(session.calls,[])
        result,_,_,details=self.run_probe(details=True,focus_only=True,focus_dropdown_detached=True)
        self.assertTrue(result['complete']);self.assertFalse(result['product_eligible'])
        self.assertIs(details.call_args.kwargs['focus_dropdown_detached'],True)

    def test_original_selectors_require_diagnostic_method_scope_before_reads(self):
        selector = {'name': 'currValue', 'namespace_kind_low4': 0, 'namespace_uri': '', 'storage_kind': 12}
        for options in ({'focus_original_selectors': [selector]},
                        {'focus_only': True, 'focus_original_selectors': [selector]},
                        {'focus_only': True, 'focus_method_containers': 3,
                         'focus_original_selectors': [{**selector, 'method_id': 12}]},
                        {'focus_only': True, 'focus_method_containers': 3,
                         'focus_original_selectors': [selector] * 5}):
            session = Session()
            with self.subTest(options=options), self.assertRaises(ValueError):
                module.probe_registered_ui(session, game=session.game, session_id='invented', details=True, **options)
            self.assertEqual(session.calls, [])
        result, _, _, details = self.run_probe(details=True, focus_only=True, focus_method_containers=3,
                                              focus_original_selectors=[selector])
        self.assertTrue(result['complete'])
        self.assertEqual(details.call_args.kwargs['focus_original_selectors'], [selector])
        self.assertFalse(result['product_eligible'])

    def test_named_raw_fields_are_bounded_diagnostics_only(self):
        for options in ({'focus_fields': ['_currValue']},
                        {'focus_only': True, 'focus_fields': ['_currValue'] * 2},
                        {'focus_only': True, 'focus_fields': [None]},
                        {'focus_only': True, 'focus_fields': ['']},
                        {'focus_only': True, 'focus_fields': [str(i) for i in range(13)]}):
            session = Session()
            with self.subTest(options=options), self.assertRaises(ValueError):
                module.probe_registered_ui(session, game=session.game, session_id='invented', details=True, **options)
            self.assertEqual(session.calls, [])
        result, _, _, details = self.run_probe(details=True, focus_only=True,
                                              focus_fields=['_currValue', '_minValue'])
        self.assertTrue(result['complete'])
        self.assertEqual(details.call_args.kwargs['focus_fields'], ['_currValue', '_minValue'])
        self.assertFalse(result['product_eligible'])

    def test_root_paths_and_reference_headers_are_only_bounded_explicit_diagnostics(self):
        for options in ({'root_path': ['content']},
                        {'focus_only': True, 'root_path': ['content'], 'focus_path': ['_skin']},
                        {'focus_only': True, 'root_path': ['content'] * 9},
                        {'focus_only': True, 'root_path': [None]},
                        {'focus_reference_headers': ['_dataProvider']},
                        {'focus_only': True, 'focus_reference_headers': ['_dataProvider'] * 2},
                        {'focus_only': True, 'focus_reference_headers': [str(i) for i in range(5)]},
                        {'focus_only': True, 'focus_reference_headers': ['_dataProvider'],
                         'focus_text': True, 'root_path': ['content']}):
            session = Session()
            with self.subTest(options=options), self.assertRaises(ValueError):
                module.probe_registered_ui(session, game=session.game, session_id='invented', details=True, **options)
            self.assertEqual(session.calls, [])
        result, _, _, detail = self.run_probe(details=True, focus_only=True,
            root_path=['content', 'dialogBox'], focus_reference_headers=['_dataProvider'])
        self.assertTrue(result['complete']); self.assertFalse(result['product_eligible'])
        self.assertEqual(detail.call_args.kwargs['root_path'], ['content', 'dialogBox'])
        self.assertEqual(detail.call_args.kwargs['focus_reference_headers'], ['_dataProvider'])


class InputScopeCompositionTests(unittest.TestCase):
    def test_text_refresh_receives_all_actual_late_results_and_exact_read_roles_after_end(self):
        from native import current_read_fence, current_text_fence, late_text_probe

        session = Session()
        original_end = session.end
        session.end = lambda: {**original_end(), 'packet_id': 1}
        discovery_key = (session.component + 8, 8, session.owner, session.component, 0x158)
        late_key = (session.component + 0x10, 8, session.owner, session.component, 0x158)
        final_key = (session.component + 0x18, 8, session.owner, session.component, 0x158)
        session.object_fields = Mock(return_value={(0x20, 4): b'\x01' * 4})
        observations = [{'text': value, 'dependency_rechecks_complete': True} for value in ('first', 'second')]
        target, events, plans = {}, [], []

        def collect(reader, *_args, **_kwargs):
            self.assertEqual(reader.read(*discovery_key), reader.read(*discovery_key))
            reader.object_fields(session.component, 0x800, ((0x20, 4),))
            reader.pending_late_texts.extend((None, i, target, field)
                for i, field in enumerate(('label', 'description')))
            return target

        def read_late(_packet, index, *, io):
            io.phase = 'late_text_collection'
            io.read(*late_key)
            io.phase = 'late_text_recheck'
            io.read(*late_key)
            io.phase = 'end_recheck'
            return observations[index]

        refresh = object()

        def compile_text(saved, *, exact_read_keys, late_observations, baseline_packet_id, other_exact_ranges):
            self.assertIsNone(session.packet_id)
            self.assertEqual(baseline_packet_id, 1)
            self.assertEqual(set(saved), {discovery_key, late_key, final_key,
                                         (session.component, 8, session.owner, session.component, 0x158)})
            self.assertEqual(exact_read_keys, set(saved) - {late_key})
            self.assertEqual(len(late_observations), 2)
            for actual, expected in zip(late_observations, observations):
                self.assertIs(actual, expected)
            module_address = session.module_base + REGISTRY_RVA + 0x30
            self.assertCountEqual(other_exact_ranges, [
                (module_address, module_address + 16), (session.component, session.component + 8),
                (session.component + 0x20, session.component + 0x24)])
            return refresh

        with patch.object(current_text_fence, 'compile_current_text_fence', side_effect=compile_text) as compile_, \
                patch.object(current_read_fence, 'CurrentReadFence') as fence, \
                patch.object(late_text_probe, 'read_late_text_batch',
                             side_effect=lambda items, **kw: [read_late(*pair, **kw) for pair in items]):
            result, *_ = RegisteredProbeTests().run_probe(session, details=True, detail_callback=collect,
                final_chain_read=final_key, emit=events.append, read_fence_sink=plans.append)
        self.assertTrue(result['complete'], result.get('error'))
        compile_.assert_called_once()
        fence.assert_called_once()
        self.assertEqual(fence.call_args.kwargs, {'text_refresh': refresh})
        self.assertEqual(plans, [fence.return_value])
        discovery = [row for row in events if row['phase'] == 'discovery' and row['event'] == 'completed'
                     and row['kind'] == 'read' and tuple(row['request']) == discovery_key]
        self.assertEqual(len(discovery), 1)

    def test_text_refresh_is_not_compiled_after_failed_end(self):
        from native import current_read_fence, current_text_fence, late_text_probe

        session = Session()
        session.end_pending = True

        def collect(reader, *_args, **_kwargs):
            reader.pending_late_texts.append((None, None, {}, 'label'))
            return {}

        sink = Mock()
        with patch.object(current_text_fence, 'compile_current_text_fence') as compile_, \
                patch.object(current_read_fence, 'CurrentReadFence') as fence, \
                patch.object(late_text_probe, 'read_late_text_batch', return_value=[{
                    'text': 'fixture', 'dependency_rechecks_complete': True}]):
            result, *_ = RegisteredProbeTests().run_probe(session, details=True, detail_callback=collect,
                                                           read_fence_sink=sink)
        self.assertFalse(result['complete'])
        self.assertNotIn('candidates', result)
        compile_.assert_not_called()
        fence.assert_not_called()
        sink.assert_not_called()

    def test_failed_fence_publication_revokes_already_delivered_plan(self):
        retained = []
        def sink(plan):
            retained.append(plan)
            raise ValueError('fixture_host_publication_failed')
        result, session, *_ = RegisteredProbeTests().run_probe(details=True, read_fence_sink=sink)
        self.assertFalse(result['complete'])
        self.assertNotIn('candidates', result)
        self.assertEqual(len(retained), 1)
        self.assertTrue(retained[0].retired)
        with self.assertRaisesRegex(ValueError, 'plan_retired'):
            retained[0].check(session)

    def test_opt_in_requires_details_before_opening_or_reading(self):
        for value, details in ((True, False), (1, True), ('yes', True)):
            session = Session()
            with self.subTest(value=value, details=details), self.assertRaisesRegex(ValueError, 'limits_invalid'):
                module.probe_registered_ui(session, game=session.game, session_id='invented',
                    details=details, focus_input_scope=value)
            self.assertEqual(session.calls, [])
            self.assertIsNone(session.packet_id)

    def test_same_packet_named_focus_and_owned_dialog_menu_are_bound_uncached(self):
        from native import focus_input_scope
        from native import button_focus_scope
        reader = Mock(phase='discovery')
        named, owned = {'current': 'fixture'}, {'as3': '0x70000'}
        chain = {'root': 'fixture'}
        details = {'named_focus': named, 'menu_state': 'local_settings_dialog', 'menu': {'menu': owned},
                   'input_route': {'chain': chain}}
        scope = {'state': 'pending_caller_packet_validation', 'product_eligible': False,
            'all_helper_callback_dependencies_rechecked': True,
            'get_focus_field_representation_verified': True, 'bubble_original_control_flow_verified': True}
        def collect(io, **kwargs):
            self.assertIs(io, reader)
            self.assertEqual(io.phase, 'focus_input_scope')
            self.assertIs(kwargs['current_result'], named)
            self.assertIs(kwargs['expected_scope_item'], owned)
            return scope
        with patch.object(focus_input_scope, 'read_focus_input_scope', side_effect=collect), \
                patch.object(button_focus_scope, 'read_button_scope_relation', return_value={
                    'interface_qname_identity_verified': True,
                    'logical_propagation_boundary_verified': True}) as relation:
            module.attach_focus_input_scope(reader, 0x100000, details)
        relation.assert_called_once_with(reader, 0x100000, chain, scope, owned)
        self.assertTrue(scope['logical_propagation_chain_verified'])
        self.assertEqual(reader.phase, 'discovery')
        self.assertIs(details['focus_input_scope'], scope)
        self.assertFalse(scope['product_eligible'])

    def test_failure_restores_phase_and_does_not_attach_partial_scope(self):
        from native import focus_input_scope
        for result, error in (({}, None), (None, ValueError('changed_focus'))):
            reader = Mock(phase='discovery')
            details = {'named_focus': {}, 'menu_state': 'supported_home'}
            with patch.object(focus_input_scope, 'read_focus_input_scope', return_value=result, side_effect=error), \
                    self.assertRaises(ValueError):
                module.attach_focus_input_scope(reader, 0x100000, details)
            self.assertEqual(reader.phase, 'discovery')
            self.assertNotIn('focus_input_scope', details)

    def test_scope_failure_and_native_end_failure_discard_whole_candidate(self):
        harness = RegisteredProbeTests()
        for failure in ('scope', 'route', 'end'):
            session = Session()
            session.end_failure = failure == 'end'
            with self.subTest(failure=failure), patch.object(module, 'attach_focus_input_scope',
                    side_effect=ValueError('scope_changed') if failure == 'scope' else None) as scope, \
                    patch.object(module, 'attach_input_route_gate',
                        side_effect=ValueError('receiver_changed') if failure == 'route' else None) as route:
                result, *_ = harness.run_probe(session, details=True, focus_input_scope=True)
            scope.assert_called_once()
            self.assertEqual(route.call_count, int(failure != 'scope'))
            self.assertFalse(result['complete'])
            self.assertNotIn('candidates', result)
            self.assertNotIn('candidate_count', result)

    def test_conditional_route_uses_uncached_reads_and_same_open_packet(self):
        from native import input_route_gate
        session = Session()
        session.object_fields = Mock(side_effect=AssertionError('fixture_has_no_object_reads'))
        original_end = session.end
        def end():
            packet_id = session.packet_id
            return {**original_end(), 'packet_id': packet_id}
        session.end = end
        events, plans = [], []
        details = {'input_route': {'chain': {}}, 'focus_input_scope': {}}
        observed = {'current_conditional_route_qualified': False,
            'unqualified_reasons': ['current_listener_storage_nonnull'], 'product_eligible': False}
        module_request = (REGISTRY_RVA + 0x30, 16)
        dispatch_request = (input_route_gate.DISPATCH_THUNK, 16)
        session.write(session.module_base + dispatch_request[0], bytes(16))
        def collect(reader, *, input_route, focus_scope, **_):
            self.assertIs(reader.session, session)
            self.assertIsNotNone(session.packet_id)
            self.assertEqual(reader.phase, 'input_route_gate')
            self.assertIs(input_route, details['input_route'])
            self.assertIs(focus_scope, details['focus_input_scope'])
            reader.module_read(*module_request)
            reader.module_read(*dispatch_request)
            return observed
        with patch.object(input_route_gate, 'read_input_route_gate', side_effect=collect), \
                patch.object(module, 'attach_focus_input_scope'):
            result, *_ = RegisteredProbeTests().run_probe(session, details=True, focus_input_scope=True,
                detail_callback=lambda *a, **k: details, emit=events.append, read_fence_sink=plans.append)
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(details['input_route_gate'], {**observed,
            'native_packet_id': result['packet_end']['packet_id']})
        self.assertNotIn('native_packet_id', observed)
        self.assertFalse(result['active_input_owner_verified'])
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].baseline_packet_id, details['input_route_gate']['native_packet_id'])
        attempts = [event['phase'] for event in events if event['event'] == 'attempt'
                    and event['kind'] == 'module' and tuple(event['request']) == module_request]
        self.assertEqual(attempts, ['registry_collection', 'input_route_gate', 'end_recheck', 'end_recheck'])
        self.assertEqual(session.counts[('module', dispatch_request)], 3)
        session.write(session.module_base + dispatch_request[0], b'\xff')
        rejected = plans[0].check(session)
        self.assertFalse(rejected['complete'])
        self.assertTrue(rejected['plan_retired'])
        self.assertIn('dependency_bytes_changed', rejected['error']['message'])

    def test_conditional_route_never_attaches_after_packet_changed(self):
        from native import input_route_gate
        reader = Mock(phase='discovery')
        reader.session.packet_id = 7
        details = {'input_route': {}, 'focus_input_scope': {}}
        def changed_packet(*args, **kwargs):
            reader.session.packet_id = 8
            return {}
        with patch.object(input_route_gate, 'read_input_route_gate', side_effect=changed_packet), \
                self.assertRaisesRegex(ValueError, 'input_route_packet_changed'):
            module.attach_input_route_gate(reader, 0x100000, details)
        self.assertEqual(reader.phase, 'discovery')
        self.assertNotIn('input_route_gate', details)


class SettingsDialogCompositionTests(unittest.TestCase):
    def test_exact_core_button_uses_owned_dialog_and_defers_text_validation(self):
        from native import settings_dialog_semantics as dialog_module
        chain = {'root': '0x50000', 'root_owner_slot': '0x50008'}
        named = {'class': {'qualified_name': 'core.components::Button'}}
        route = {'chain': chain, 'callback_registry': {'methods': {'OnInputButton': {'callbacks': [{
            'target': {'method': {'abc_file': '0x70000', 'abc_file_owner_slot': '0x70008'}}}]}}}}
        packet, reader = Mock(), Mock()
        reader.pending_late_texts, reader.pending_text_validators = [], []
        dialog = {'title': None, 'product_eligible': False}
        pending = [(packet, {}, dialog, 'title')]
        with patch.object(module, 'RegisteredInputPacket') as route_type, \
                patch.object(module, 'read_focus_manager_current', return_value={'current_focus': named}), \
                patch.object(module, 'ControlOptionsPacket', return_value=packet), \
                patch.object(module, 'read_focused_dropdown') as dropdown, \
                patch.object(dialog_module, 'read_settings_dialog', return_value=(dialog, pending)) as read, \
                patch.object(dialog_module, 'validate_settings_dialog_text') as validate:
            route_type.return_value.collect.return_value = route
            result = module.current_details(reader, 0x100000, chain, 'OptionScreen2App')
            read.assert_called_once_with(packet, chain, named)
            dropdown.assert_not_called()
            packet.collect_current_chain.assert_not_called()
            validate.assert_not_called()
            self.assertEqual(reader.pending_late_texts, pending)
            self.assertEqual(len(reader.pending_text_validators), 1)
            reader.pending_text_validators[0]()
            validate.assert_called_once_with(dialog)
        self.assertEqual(result['menu_state'], 'local_settings_dialog')
        self.assertIs(result['menu'], dialog)
        self.assertFalse(result['global_current_focus_verified'])


class DropdownCompositionTests(unittest.TestCase):
    def collect(self, predicate):
        from native import dropdown_expansion
        chain={'root':'0x50000','root_owner_slot':'0x50008'}
        named={'as3':'0x60000','owner_slot':'0x60008','class':{'qualified_name':module.BUTTON_CLASS}}
        route={'chain':chain,'callback_registry':{'methods':{'OnInputButton':{'callbacks':[{
            'target':{'method':{'abc_file':'0x70000','abc_file_owner_slot':'0x70008'}}}]}}}}
        skin,menu,text={'as3':0x80000},{'as3':0x90000},{'as3':0xa0000}
        packet=Mock();packet.class_name.return_value=module.MENU_CLASS
        packet.instances={0x80000:skin,0x90000:menu,0xa0000:text}
        candidate={'combo_skin':{'as3':'0x80000'},'menu':{'as3':'0x90000'},
            'displayed_value_source':{'text_field':{'as3':'0xa0000'}},'expanded':None}
        reader=Mock();reader.pending_late_texts=[]
        with patch.object(module,'RegisteredInputPacket') as route_type, \
                patch.object(module,'read_focus_manager_current',return_value={'current_focus':named}), \
                patch.object(module,'ControlOptionsPacket',return_value=packet), \
                patch.object(module,'read_focused_dropdown',return_value=candidate), \
                patch.object(dropdown_expansion,'read_dropdown_expansion',return_value=predicate) as expansion:
            route_type.return_value.collect.return_value=route
            result=module.current_details(reader,0x100000,chain,'OptionScreen2App')
        self.assertIs(expansion.call_args.kwargs['skin'],skin)
        self.assertIs(expansion.call_args.kwargs['menu'],menu)
        self.assertIs(reader.pending_late_texts[0][1],text)
        return result

    def test_open_predicate_uses_current_packet_instances_and_keeps_outer_gates_pending(self):
        result=self.collect({'expanded':True,'expanded_semantics_verified':True,
            'state':'pending_caller_packet_validation','product_eligible':False})
        self.assertTrue(result['menu']['expanded'])
        self.assertEqual(result['menu']['expanded_state'],'observed_open_condition_pending_packet_end')
        self.assertFalse(result['global_current_focus_verified'])
        self.assertFalse(result['menu']['expanded_evidence']['product_eligible'])

    def test_unverified_predicate_cannot_fill_expanded_from_visible_rows(self):
        for predicate in ({'expanded':True},{'expanded':None,'expanded_semantics_verified':True},
                          {'expanded':1,'expanded_semantics_verified':True}):
            with self.subTest(predicate=predicate),self.assertRaisesRegex(ValueError,'open_condition_unverified'):
                self.collect(predicate)


class ClosedDropdownCompositionTests(unittest.TestCase):
    def collect(self, predicate=None, error=None):
        from native import dropdown_closed_state, dropdown_expansion
        chain = {'root': '0x50000', 'root_owner_slot': '0x50008'}
        leaf = {'as3': '0x60000', 'traits': '0x61000', 'display': '0x62000',
                'class': {'qualified_name': module.COMBO}}
        route = {'chain': chain, 'callback_registry': {'methods': {'OnInputButton': {'callbacks': [{
            'target': {'method': {'abc_file': '0x70000', 'abc_file_owner_slot': '0x70008'}}}]}}}}
        choice, skin, menu = {'as3': 0x60000}, {'as3': 0x80000}, {'as3': 0x90000}
        packet = Mock()
        packet.instances = {0x60000: choice}
        packet.reference.side_effect = [skin, menu]
        packet.collect_current_chain.return_value = {'focused_leaf_candidate': leaf}
        reader = Mock()
        summary = {'expanded': None, 'expanded_state': 'unknown'}
        with patch.object(module, 'RegisteredInputPacket') as route_type, \
                patch.object(module, 'read_focus_manager_current', return_value={'current_focus': leaf}), \
                patch.object(module, 'ControlOptionsPacket', return_value=packet), \
                patch.object(module, 'read_focused_control', return_value=summary), \
                patch.object(dropdown_closed_state, 'read_closed_dropdown', return_value=predicate,
                             side_effect=error) as closed, \
                patch.object(dropdown_expansion, 'read_dropdown_expansion') as opened:
            route_type.return_value.collect.return_value = route
            try:
                result = module.current_details(reader, 0x100000, chain, 'OptionScreen2App')
            finally:
                opened.assert_not_called()
        self.assertIs(closed.call_args.kwargs['skin'], skin)
        self.assertIs(closed.call_args.kwargs['menu'], menu)
        return result

    def test_closed_condition_uses_current_owned_menu_and_keeps_outer_gates(self):
        result = self.collect({'expanded': False, 'expanded_semantics_verified': True,
            'state': 'pending_caller_packet_validation', 'product_eligible': False})
        summary = result['menu']['focused_summary']
        self.assertIs(summary['expanded'], False)
        self.assertEqual(summary['expanded_state'], 'observed_closed_condition_pending_packet_end')
        self.assertFalse(summary['expanded_evidence']['product_eligible'])
        self.assertFalse(result['global_current_focus_verified'])

    def test_unknown_or_failed_condition_never_becomes_closed(self):
        for predicate in ({'expanded': False}, {'expanded': 0, 'expanded_semantics_verified': True},
                          {'expanded': None, 'expanded_semantics_verified': True},
                          {'expanded': True, 'expanded_semantics_verified': True}):
            with self.subTest(predicate=predicate), self.assertRaisesRegex(ValueError, 'closed_condition_unverified'):
                self.collect(predicate)
        with self.assertRaisesRegex(ValueError, 'native_parent_changed'):
            self.collect(error=ValueError('native_parent_changed'))


class SliderCompositionTests(unittest.TestCase):
    def collect(self, evidence=None, error=None):
        from native import slider_value_semantics
        chain = {'root': '0x50000', 'root_owner_slot': '0x50008'}
        leaf = {'as3': '0x60000', 'traits': '0x61000', 'display': '0x62000',
                'class': {'qualified_name': module.SLIDER}}
        route = {'chain': chain, 'callback_registry': {'methods': {'OnInputButton': {'callbacks': [{
            'target': {'method': {'abc_file': '0x70000', 'abc_file_owner_slot': '0x70008'}}}]}}}}
        slider = {'as3': 0x60000}
        packet = Mock(); packet.instances = {0x60000: slider}
        packet.collect_current_chain.return_value = {'focused_leaf_candidate': leaf}
        reader = Mock(); reader.phase = 'discovery'
        def read(current_packet, current_chain, current_slider):
            self.assertIs(current_packet, packet); self.assertIs(current_slider, slider)
            self.assertEqual(current_chain, chain)
            self.assertEqual(reader.phase, 'slider_value_semantics')
            if error: raise error
            return evidence
        with patch.object(module, 'RegisteredInputPacket') as route_type, \
                patch.object(module, 'read_focus_manager_current', return_value={'current_focus': leaf}), \
                patch.object(module, 'ControlOptionsPacket', return_value=packet), \
                patch.object(module, 'read_focused_control', return_value={'value': None}), \
                patch.object(slider_value_semantics, 'read_slider_value_semantics', side_effect=read):
            route_type.return_value.collect.return_value = route
            try:
                return module.current_details(reader, 0x100000, chain, 'OptionScreen2App')
            finally:
                self.assertEqual(reader.phase, 'discovery')

    def evidence(self):
        return {'supported_getter_field_representation_verified': True,
                'all_helper_callback_dependencies_rechecked': True,
                'state': 'pending_caller_packet_validation', 'product_eligible': False,
                'values': {'current_value': .34, 'minimum': 0., 'maximum': 1., 'increment': .1}}

    def test_numeric_value_stays_unitless_pending_outer_validation(self):
        result = self.collect(self.evidence())
        summary = result['menu']['focused_summary']
        self.assertEqual(summary['value'], .34)
        self.assertIsNone(summary['value_unit'])
        self.assertEqual(summary['value_state'], 'observed_numeric_getter_pending_packet_end')
        self.assertFalse(summary['value_evidence']['product_eligible'])
        self.assertFalse(result['global_current_focus_verified'])

    def test_incomplete_or_failed_numeric_proof_cannot_reuse_caption_value(self):
        for key in ('supported_getter_field_representation_verified',
                    'all_helper_callback_dependencies_rechecked', 'state'):
            evidence = self.evidence(); evidence.pop(key)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'slider_value_unverified'):
                self.collect(evidence)
        with self.assertRaisesRegex(ValueError, 'fixture_changed'):
            self.collect(error=ValueError('fixture_changed'))


if __name__ == '__main__':
    unittest.main()
