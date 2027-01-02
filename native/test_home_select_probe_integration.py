"""Research opt-in integration; synthetic sessions and no process access."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from native import current_home_select_predicate as helper
from native import registered_ui_probe as module
from native import test_registered_ui_probe as fixtures
from native import registered_ui_acquisition as acquisition
from native.test_ui_scheduler_registry import Session


def pending(packet_id=7):
    return {'kind': 'current_home_select_predicate_link_research', 'build_id': module.BUILD_ID,
            'native_packet_id': packet_id, 'state': 'pending_caller_packet_validation',
            'product_eligible': False, 'actual_invocation_verified': False,
            'property_lookup_verified': False, 'enabled': None, 'activation_available': None,
            'method_predicate_result': None, 'source_bound_selectable_value': True}


def options():
    return dict(details=True, focus_only=True, focus_input_scope=True, focus_named_original=True,
                input_method_link=True, home_select_predicate=True,
                focus_original_selectors=[dict(module.HOME_SELECT_INTERFACE_SELECTOR)])


class HomePredicateAttachTests(unittest.TestCase):
    def candidate(self):
        candidate = fixtures.InputMethodLinkCompositionTests().fixture()
        candidate['details']['input_method_link'] = {'kind': 'fixture_pending_input_link'}
        return candidate

    def test_exact_local_producer_objects_phase_bounds_and_unknowns_are_preserved(self):
        candidate = self.candidate()
        reader = SimpleNamespace(phase='discovery', session=SimpleNamespace(packet_id=7))
        def read(current, **kwargs):
            self.assertIs(current, reader)
            self.assertEqual(current.phase, 'current_home_select_predicate')
            self.assertIs(kwargs['candidate'], candidate)
            for argument, key in (('focus_scope', 'focus_input_scope'),
                                  ('named_original', 'focus_original_methods'),
                                  ('input_method_link', 'input_method_link')):
                self.assertIs(kwargs[argument], candidate['details'][key])
            self.assertEqual((kwargs['max_reads'], kwargs['max_seconds']), (3000, 3))
            return pending()
        with patch.object(helper, 'read_current_home_select_predicate', side_effect=read):
            module.attach_home_select_predicate(reader, candidate)
        self.assertEqual(reader.phase, 'discovery')
        observed = candidate['details']['home_select_predicate']
        self.assertTrue(observed['source_bound_selectable_value'])
        self.assertIsNone(observed['enabled'])
        self.assertIsNone(observed['activation_available'])
        self.assertFalse(observed['actual_invocation_verified'])

    def test_foreign_candidate_or_missing_input_link_never_reaches_helper(self):
        for mismatch in ('candidate_root', 'named_root', 'scope', 'original', 'chain', 'missing_link'):
            candidate = self.candidate(); detail = candidate['details']
            if mismatch == 'candidate_root': candidate['root']['owner_slot'] = '0x80000'
            elif mismatch == 'named_root': detail['named_focus']['current_focus']['root']['traits'] = '0x80000'
            elif mismatch == 'scope': detail['focus_input_scope']['current_focus']['as3'] = '0x80000'
            elif mismatch == 'original': detail['focus_original_methods']['item']['display'] = '0x80000'
            elif mismatch == 'chain': detail['input_route']['chain']['resource'] = '0x80000'
            else: del detail['input_method_link']
            reader = SimpleNamespace(phase='discovery', session=SimpleNamespace(packet_id=7))
            with self.subTest(mismatch=mismatch), patch.object(helper,
                    'read_current_home_select_predicate') as read, self.assertRaises((ValueError, KeyError)):
                module.attach_home_select_predicate(reader, candidate)
            read.assert_not_called()
            self.assertEqual(reader.phase, 'discovery')

    def test_helper_failure_or_changed_packet_restores_phase_without_attaching(self):
        for failure in ('helper', 'packet'):
            candidate = self.candidate()
            reader = SimpleNamespace(phase='discovery', session=SimpleNamespace(packet_id=7))
            def read(*_args, **_kwargs):
                if failure == 'helper': raise ValueError('fixture_changed')
                reader.session.packet_id = 8
                return pending()
            with self.subTest(failure=failure), patch.object(helper,
                    'read_current_home_select_predicate', side_effect=read), self.assertRaises(ValueError):
                module.attach_home_select_predicate(reader, candidate)
            self.assertEqual(reader.phase, 'discovery')
            self.assertNotIn('home_select_predicate', candidate['details'])

    def test_a_helper_result_cannot_promote_unknowns_or_product_eligibility(self):
        for key, value in (('enabled', True), ('activation_available', False),
                           ('method_predicate_result', True), ('actual_invocation_verified', True),
                           ('property_lookup_verified', True), ('product_eligible', True)):
            result = pending(); result[key] = value
            candidate = self.candidate()
            reader = SimpleNamespace(phase='discovery', session=SimpleNamespace(packet_id=7))
            with self.subTest(key=key), patch.object(helper, 'read_current_home_select_predicate',
                    return_value=result), self.assertRaisesRegex(ValueError, 'result_unverified'):
                module.attach_home_select_predicate(reader, candidate)
            self.assertNotIn('home_select_predicate', candidate['details'])


class HomePredicateProbeTests(unittest.TestCase):
    def test_incompatible_options_and_wrong_selector_fail_before_opening_packet(self):
        changes = ({'details': False}, {'focus_only': False}, {'focus_input_scope': False},
                   {'focus_named_original': False}, {'input_method_link': False},
                   {'home_select_predicate': 1}, {'focus_path': ['_skin']}, {'root_path': ['content']},
                   {'read_fence_sink': lambda _: None}, {'focus_method_containers': 2},
                   {'focus_original_selectors': []})
        for change in changes:
            settings = options(); settings.update(change); session = Session()
            with self.subTest(change=change), self.assertRaises(ValueError):
                fixtures.RegisteredProbeTests().run_probe(session, **settings)
            self.assertEqual(session.calls, [])
            self.assertIsNone(session.packet_id)
        for key, value in (('name', 'enabled'), ('namespace_uri', ''), ('storage_kind', 12)):
            selector = dict(module.HOME_SELECT_INTERFACE_SELECTOR); selector[key] = value
            settings = options(); settings['focus_original_selectors'] = [selector]
            session = Session()
            with self.subTest(selector=selector), self.assertRaisesRegex(ValueError, 'exact_interface_selector'):
                fixtures.RegisteredProbeTests().run_probe(session, **settings)
            self.assertEqual(session.calls, [])

    def test_global_read_and_time_limits_are_not_increased_for_opt_in(self):
        for limits in (module.Limits(max_requests=12001, max_seconds=20),
                       module.Limits(max_requests=12000, max_seconds=20.01)):
            session = Session()
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                fixtures.RegisteredProbeTests().run_probe(session, limits=limits, **options())
            self.assertEqual(session.calls, [])

    def test_default_capture_never_calls_new_research_attach(self):
        with patch.object(module, 'attach_home_select_predicate') as attach:
            result, *_ = fixtures.RegisteredProbeTests().run_probe(details=True)
        self.assertTrue(result['complete'])
        attach.assert_not_called()
        self.assertNotIn('home_select_predicate', result['candidates'][0]['details'])

    def run_opt_in(self, *, failure=None):
        session = Session()
        session.end_failure, session.end_pending = failure == 'end', failure == 'pending'
        order = []
        def link(reader, candidate):
            order.append('input_method_link')
            candidate['details']['input_method_link'] = {'fixture_current': True}
        def predicate(reader, candidate):
            self.assertEqual(order, ['scope', 'route', 'input_method_link'])
            self.assertTrue(candidate['details']['input_method_link']['fixture_current'])
            order.append('home_select_predicate')
            key = (session.component, 8, session.owner, session.component, 0x158)
            reader.read(*key)
            if failure == 'bytes': session.pack(session.component, '<Q', 0x12345678)
            if failure == 'helper': raise ValueError('fixture_predicate_changed')
            candidate['details']['home_select_predicate'] = pending(1)
        with patch.object(module, 'attach_focus_input_scope', side_effect=lambda *_: order.append('scope')), \
                patch.object(module, 'attach_input_route_gate', side_effect=lambda *_: order.append('route')), \
                patch.object(module, 'attach_input_method_link', side_effect=link), \
                patch.object(module, 'attach_home_select_predicate', side_effect=predicate):
            result, *_ = fixtures.RegisteredProbeTests().run_probe(session,
                chain_change=failure == 'chain', **options())
        return result, order

    def test_opt_in_runs_immediately_after_input_link_and_remains_pending_research(self):
        result, order = self.run_opt_in()
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(order, ['scope', 'route', 'input_method_link', 'home_select_predicate'])
        observed = result['candidates'][0]['details']['home_select_predicate']
        self.assertFalse(result['product_eligible'])
        self.assertEqual(observed['state'], 'pending_caller_packet_validation')
        self.assertIsNone(observed['activation_available'])

    def test_helper_bytes_chain_or_native_end_failure_discards_the_whole_result(self):
        for failure in ('helper', 'bytes', 'chain', 'end', 'pending'):
            with self.subTest(failure=failure):
                result, order = self.run_opt_in(failure=failure)
                self.assertIn('home_select_predicate', order)
                self.assertFalse(result['complete'])
                for key in ('registry', 'button_groups', 'candidates', 'candidate_count'):
                    self.assertNotIn(key, result)


class HomePredicateCliAndClosureTests(unittest.TestCase):
    def test_initial_source_failure_records_invalidation_without_opening_collector(self):
        session = Session()
        state = {'game': session.game, 'session_id': 'invented'}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); selector = root / 'selector.json'; output = root / 'capture'
            selector.write_text(json.dumps([module.HOME_SELECT_INTERFACE_SELECTOR]), encoding='utf-8')
            with patch.object(module, 'require_current_state', return_value=(state, None, {})), \
                    patch.object(module, 'ModuleWatchSession') as collector, \
                    patch.object(module, '_home_select_source_closure', side_effect=OSError('source_unreadable')), \
                    patch.object(module, 'probe_registered_ui') as probe, redirect_stdout(io.StringIO()):
                code = module.main(['--state', str(root/'state.json'), '--collector', str(root/'unused.exe'),
                    '--output', str(output), '--home-select-predicate', '--input-method-link',
                    '--focus-input-scope', '--focus-only', '--focus-named-original',
                    '--focus-original-selectors', str(selector)])
            self.assertEqual(code, 2)
            collector.assert_not_called(); probe.assert_not_called()
            saved = json.loads((output/'summary.json').read_text(encoding='utf-8'))
            self.assertFalse(saved['complete']); self.assertFalse(saved['product_eligible'])
            self.assertEqual(saved['error'], {'type': 'OSError', 'message': 'source_unreadable'})
            self.assertNotIn('candidates', saved)
            self.assertEqual((output/'requests.jsonl').read_bytes(), b'')

    def test_cli_passes_explicit_flag_and_records_new_helper_hash_without_a_process(self):
        session = Session(); session.digest = 'fixture_only'
        state = {'game': session.game, 'session_id': 'invented'}
        context = MagicMock(); context.__enter__.return_value = session
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); selector = root / 'selector.json'
            selector.write_text(json.dumps([module.HOME_SELECT_INTERFACE_SELECTOR]), encoding='utf-8')
            output = root / 'capture'
            with patch.object(module, 'require_current_state', return_value=(state, None, {})), \
                    patch.object(module, 'state_key', return_value='fixture'), \
                    patch.object(module, 'ModuleWatchSession', return_value=context), \
                    patch.object(module, 'probe_registered_ui', return_value={'complete': True,
                        'product_eligible': False}) as probe, redirect_stdout(io.StringIO()):
                code = module.main(['--state', str(root/'state.json'), '--collector', str(root/'unused.exe'),
                    '--output', str(output), '--home-select-predicate', '--input-method-link',
                    '--focus-input-scope', '--focus-only', '--focus-named-original',
                    '--focus-original-selectors', str(selector)])
            self.assertEqual(code, 0)
            self.assertIs(probe.call_args.kwargs['home_select_predicate'], True)
            self.assertTrue(probe.call_args.kwargs['details'])
            saved = json.loads((output/'summary.json').read_text(encoding='utf-8'))
            self.assertEqual(saved['provenance']['source_sha256']['current_home_select_predicate.py'],
                             hashlib.sha256(Path(helper.__file__).read_bytes()).hexdigest())
            before = saved['provenance']['home_select_source_closure_before']
            self.assertEqual(before, saved['provenance']['home_select_source_closure_after'])
            self.assertIn('native/current_home_select_predicate.py', before)
            self.assertEqual(saved['provenance']['home_select_source_closure_scope'],
                             'observed_research_equality_not_release_enrollment')

    def test_opt_in_source_closure_change_after_native_capture_discards_result(self):
        session = Session(); session.digest = 'fixture_only'
        state = {'game': session.game, 'session_id': 'invented'}
        context = MagicMock(); context.__enter__.return_value = session
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); selector = root/'selector.json'; output = root/'capture'
            selector.write_text(json.dumps([module.HOME_SELECT_INTERFACE_SELECTOR]), encoding='utf-8')
            with patch.object(module, 'require_current_state', return_value=(state, None, {})), \
                    patch.object(module, 'state_key', return_value='fixture'), \
                    patch.object(module, 'ModuleWatchSession', return_value=context), \
                    patch.object(module, '_home_select_source_closure', side_effect=[
                        {'native/current_home_select_predicate.py': 'a'*64},
                        {'native/current_home_select_predicate.py': 'b'*64}]), \
                    patch.object(module, 'probe_registered_ui', return_value={'complete': True,
                        'product_eligible': False, 'candidates': [{'fixture_pending': True}], 'candidate_count': 1}), \
                    redirect_stdout(io.StringIO()):
                code = module.main(['--state', str(root/'state.json'), '--collector', str(root/'unused.exe'),
                    '--output', str(output), '--home-select-predicate', '--input-method-link',
                    '--focus-input-scope', '--focus-only', '--focus-named-original',
                    '--focus-original-selectors', str(selector)])
            self.assertEqual(code, 2)
            saved = json.loads((output/'summary.json').read_text(encoding='utf-8'))
            self.assertFalse(saved['complete'])
            self.assertIn('source_closure_changed', saved['error']['message'])
            self.assertNotIn('candidates', saved)
            self.assertNotIn('candidate_count', saved)

    def test_default_cli_does_not_snapshot_or_require_new_helper_provenance(self):
        session = Session(); session.digest = 'fixture_only'
        state = {'game': session.game, 'session_id': 'invented'}
        context = MagicMock(); context.__enter__.return_value = session
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); output = root/'capture'
            with patch.object(module, 'require_current_state', return_value=(state, None, {})), \
                    patch.object(module, 'state_key', return_value='fixture'), \
                    patch.object(module, 'ModuleWatchSession', return_value=context), \
                    patch.object(module, '_home_select_source_closure') as closure, \
                    patch.object(module, 'probe_registered_ui', return_value={'complete': True,
                        'product_eligible': False}) as probe, redirect_stdout(io.StringIO()):
                code = module.main(['--state', str(root/'state.json'), '--collector', str(root/'unused.exe'),
                                    '--output', str(output)])
            self.assertEqual(code, 0)
            closure.assert_not_called()
            self.assertIs(probe.call_args.kwargs['home_select_predicate'], False)
            saved = json.loads((output/'summary.json').read_text(encoding='utf-8'))
            self.assertNotIn('current_home_select_predicate.py', saved['provenance']['source_sha256'])
            self.assertNotIn('home_select_source_closure_before', saved['provenance'])

    def test_invalid_cli_stops_before_coordinator_or_output_creation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); output = root/'capture'
            with patch.object(module, 'require_current_state') as state, \
                    patch.object(module, 'ModuleWatchSession') as session, \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                module.main(['--state', str(root/'state.json'), '--collector', str(root/'unused.exe'),
                             '--output', str(output), '--home-select-predicate'])
            state.assert_not_called(); session.assert_not_called()
            self.assertFalse(output.exists())

    def test_static_source_closure_includes_opt_in_helper_and_its_existing_dependencies(self):
        paths = acquisition.required_source_paths(module.ROOT)
        for path in ('native/current_home_select_predicate.py', 'native/current_input_method_link.py',
                     'native/current_named_original_method.py', 'native/abc_original_body.py'):
            self.assertIn(path, paths)
        self.assertFalse(any(path.startswith('runtime/') or '/test_' in path for path in paths))


if __name__ == '__main__':
    unittest.main()
