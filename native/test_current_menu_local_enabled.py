"""Owned in-memory fixtures for the full-details and plain-fence paths."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from elite_access.current_menu_provider import focus_text
from elite_access.observation_context import CurrentContent, _digest
from native import current_enabled_contract as contract, late_text_probe, registered_ui_probe as probe
from native.current_menu_content import CurrentMenuUnsupported, prepare_current_menu
from native.current_read_fence import CurrentReadFence
from native import test_current_menu_reader as reader_fixture
from native.test_current_menu_content import BASE, CONTEXT, Fixture
from native.test_current_read_fence import make as fence_fixture
from native import test_registered_ui_probe as registered_fixture
from native.test_ui_scheduler_registry import Session

_TESTS = str(Path(__file__).resolve().parents[1] / 'tests')
if _TESTS not in sys.path:
    sys.path.insert(0, _TESTS)
import test_current_menu_provider as provider_fixture
import test_input_provider as input_fixture


def _focus(item):
    return (*contract._same_item(item), item['class']['qualified_name'])


def _local(field, *, value=False):
    return {'kind': 'current_declared_local_enabled_research',
        'state': 'pending_caller_packet_validation', 'lookup_scope': 'ordinary_single_qname_declared_slots',
        'declared_slot_lookup_verified': True, 'local_enabled': value, 'current_field': field,
        'actual_invocation_verified': False, 'product_eligible': False, 'activation_available': None}


class FullResearchTests(unittest.TestCase):
    def collect(self, scope, *, end_failure=False, pending=False, wrong_late_row=False, wrong_end_id=False,
                wrong_focus=False, chain_change=False, empty=False, private=False):
        fixture = Fixture(scope)
        details = fixture.details
        selected = (details['menu']['focused_candidate'] if scope == 'supported_home' else
                    details['artifacts']['renderer-summary.json']['controls'][details['menu']['focused_index_zero_based']])
        if wrong_focus:
            details['named_focus']['current_focus']['as3'] = hex(0x880000)
        session = Session()
        session.end_failure, session.end_pending = end_failure, pending
        original_end = session.end
        order = []

        def end():
            order.append('native_end')
            return {'packet_id': 2 if wrong_end_id else 1, **original_end()}

        session.end = end

        def discover(io, *_args, **_kwargs):
            io.pending_late_texts.append((None, None, deepcopy(selected) if wrong_late_row else selected, 'label'))
            return details

        def lookup(io, *, candidate, full_menu, local_value, **kwargs):
            self.assertIs(io.session, session)
            self.assertEqual(session.packet_id, 1)
            self.assertEqual(io.phase, 'current_enabled_contract')
            self.assertIs(candidate['details'], details)
            self.assertTrue(full_menu and local_value)
            order.append('lookup')
            io.read(session.component, 8, session.owner, session.component, 0x158)
            return {'kind': 'current_enabled_contract_research', 'native_packet_id': 1,
                'build_id': contract.BUILD_ID, 'state': 'pending_caller_packet_validation',
                'all_helper_callback_dependencies_rechecked': True, 'actual_invocation_verified': False,
                'property_lookup_verified': False, 'product_eligible': False, 'enabled': None,
                'activation_available': None, 'local_enabled_evidence': _local({})}

        def late(fields, *, io):
            self.assertEqual(session.packet_id, 1)
            self.assertIs(io.session, session)
            self.assertEqual(fields, [(None, None)])
            order.append('late_label')
            return [{'text': '' if empty else 'current label', 'dependency_rechecks_complete': True}]

        plans = []
        options = {'_current_local_enabled': True, 'read_fence_sink': plans.append} if private else {
            'enabled_contract': True, 'enabled_local_value': True}
        with patch.object(probe, 'attach_focus_input_scope'), patch.object(probe, 'attach_input_route_gate'), \
                patch.object(contract, 'read_current_enabled_contract', side_effect=lookup), \
                patch.object(late_text_probe, 'read_late_text_batch', side_effect=late), \
                patch.object(probe, '_compile_text_refresh', return_value=None):
            result, *_ = registered_fixture.RegisteredProbeTests().run_probe(session, details=True,
                focus_input_scope=True, detail_callback=discover, chain_change=chain_change, **options)
        return result, order, selected, plans

    def test_full_supported_scopes_attach_to_selected_label_before_one_end(self):
        for scope in contract.FULL_MENU_SCOPES:
            with self.subTest(scope=scope):
                result, order, selected, plans = self.collect(scope)
                self.assertTrue(result['complete'], result.get('error'))
                self.assertEqual(order, ['lookup', 'late_label', 'native_end'])
                self.assertEqual(selected['label'], 'current label')
                evidence = result['candidates'][0]['details']['enabled_contract']
                self.assertIs(evidence['local_enabled_evidence']['local_enabled'], False)
                self.assertIsNone(evidence['enabled'])
                self.assertIsNone(evidence['activation_available'])
                self.assertIs(evidence['actual_invocation_verified'], False)
                self.assertEqual(plans, [])

    def test_wrong_row_label_or_focus_and_invalid_native_end_invalidate_report(self):
        for changes in ({'wrong_late_row': True}, {'wrong_focus': True}, {'empty': True},
                        {'chain_change': True}, {'end_failure': True}, {'pending': True}, {'wrong_end_id': True}):
            with self.subTest(changes=changes):
                result, order, _, _ = self.collect('supported_home', **changes)
                self.assertFalse(result['complete'])
                self.assertNotIn('candidates', result)
                if changes.get('wrong_late_row') or changes.get('wrong_focus'):
                    self.assertEqual(order, [])

    def test_private_help_keeps_old_path_and_never_attaches_cold_local_value(self):
        result, order, _, plans = self.collect('supported_help', private=True)
        self.assertTrue(result['complete'], result.get('error'))
        self.assertEqual(order, ['late_label', 'native_end'])
        self.assertNotIn('enabled_contract', result['candidates'][0]['details'])
        self.assertEqual(len(plans), 1)

    def test_report_dict_without_private_proof_cannot_enroll_fence(self):
        result, order, _, plans = self.collect('supported_home', private=True)
        self.assertEqual(order, ['lookup'])
        self.assertFalse(result['complete'])
        self.assertEqual(result['error']['message'], 'registered_ui_local_enabled_private_proof_missing')
        self.assertEqual(plans, [])

    def test_full_opt_in_rejects_other_diagnostic_modes_before_io(self):
        for change in ({'enabled_local_value': False}, {'enabled_state_signal': True},
                       {'focus_input_scope': False}, {'details': False}, {'activity_owners': True},
                       {'read_fence_sink': lambda _: None}, {'_current_local_enabled': 1}):
            options = {'details': True, 'focus_input_scope': True, 'enabled_contract': True,
                       'enabled_local_value': True, **change}
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'options_invalid'):
                probe.probe_registered_ui(None, game={}, session_id='fixture', **options)

    def test_full_cli_parses_only_explicit_local_lookup(self):
        base = ['--state', 'unused-state', '--collector', 'unused-collector', '--output', 'unused-fixture',
                '--details', '--focus-input-scope', '--enabled-contract']
        with patch.object(probe, 'require_current_state', side_effect=RuntimeError('fixture_parsed')) as state:
            with patch('sys.stderr'):
                with self.assertRaises(SystemExit):
                    probe.main(base)
                with self.assertRaises(SystemExit):
                    probe.main([*base, '--enabled-local-value', '--enabled-state-signal'])
            state.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, 'fixture_parsed'):
                probe.main([*base, '--enabled-local-value'])
            state.assert_called_once()


class PrivateProofTests(unittest.TestCase):
    def make(self, *, scope='supported_home', raw=b'\0', issued=True):
        fixture = Fixture(scope)
        session, io, result = fence_fixture()
        session.game = fixture.report['game']
        session.module_base = BASE
        report = fixture.report
        io.count = report['request_count']
        end = report['packet_end']
        field_focus = fixture.details['named_focus']['current_focus']
        s, owner, _, _, _ = _focus(field_focus)
        field = (s+0x90, 1, owner, s, 0x91)
        io.saved[field] = session.heap[field] = raw
        proof = None
        if issued:
            # Invoke the actual producer/current view/recheck, with only the
            # expensive earlier root and accessor decoders replaced by fakes.
            session.packet_id = end['packet_id']
            io.phase = 'current_enabled_contract'
            io.read = session.read
            io.module_read = session.module_read
            proofs = []
            field_report = dict(zip(('address', 'size', 'owner_slot', 'expected_owner', 'span'),
                field, strict=True))
            def lookup(view, leaf, **_options):
                self.assertIs(leaf, field_focus)
                value = view.read(*field)
                return {'local_enabled_evidence': _local(field_report, value=value == b'\1')}
            with patch.object(contract, '_collect', side_effect=lookup), \
                    patch.object(contract, '_current_leaf'), patch.object(contract, 'RegisteredResourceChain') as chain, \
                    patch.object(contract, 'HelpPacket') as graph:
                chain.return_value.chain.return_value = fixture.chain
                graph.return_value.instance.side_effect = [
                    {'display': int(item['display'], 0), 'as3': int(item['as3'], 0)}
                    for item in (field_focus, fixture.candidate['root'])]
                chain_keys = []
                for item in (field_focus, fixture.candidate['root']):
                    display, as3 = (int(item[k], 0) for k in ('display', 'as3'))
                    key = (display+0x20, 8, as3+0x88, display, 0xe8)
                    io.saved[key] = session.heap[key] = int(fixture.chain['script_root'], 0).to_bytes(8, 'little')
                    chain_keys.append(key)
                observed = contract.read_current_enabled_contract(io, candidate=fixture.candidate,
                    local_value=True, full_menu=True, _local_proof_sink=proofs.append)
            self.assertEqual(len(proofs), 1)
            self.assertGreaterEqual(session.calls.count(('read', *field)), 2)
            self.assertTrue(all(session.calls.count(('read', *key)) >= 2 for key in chain_keys))
            proof = proofs[0]
            session.packet_id = None
            fixture.details['enabled_contract'] = observed
        return fixture, session, io, report, field, proof

    def test_same_cold_fresh_fence_keeps_local_boolean_distinct_and_silent(self):
        for scope in contract.PLAIN_MENU_SCOPES:
            for raw in (b'\0', b'\1'):
                with self.subTest(scope=scope, raw=raw):
                    fixture, session, io, report, field, proof = self.make(scope=scope, raw=raw)
                    fence = CurrentReadFence(io, report, _local_proof=proof)
                    prepared = prepare_current_menu(report, context=CONTEXT, expected_module_base=BASE,
                                                    _local_fence=fence)
                    baseline = fixture.prepare()
                    self.assertEqual(prepared.content.label, baseline.content.label)
                    self.assertIs(prepared.content.local_enabled, raw == b'\1')
                    self.assertIsNone(prepared.content.enabled)
                    self.assertEqual(focus_text(prepared), focus_text(baseline))
                    self.assertEqual(prepared.binding_fingerprint, baseline.binding_fingerprint)
                    self.assertNotEqual(_digest(prepared.content), _digest(baseline.content))
                    self.assertIsNone(prepare_current_menu(report, context=CONTEXT, expected_module_base=BASE,
                                                           _local_fence=fence).content.local_enabled)
                    self.assertTrue(fence.check(session)['complete'])
                    self.assertIn(('read', *field), session.calls)
                    session.heap[field] = b'\1' if raw == b'\0' else b'\0'
                    self.assertFalse(fence.check(session)['complete'])
                    self.assertTrue(fence.retired)

    def test_json_false_true_copy_wrong_row_and_wrong_packet_cannot_rebind(self):
        fixture, session, io, report, field, proof = self.make()
        clone = deepcopy(report)
        clone['candidates'][0]['details']['enabled_contract']['local_enabled_evidence']['local_enabled'] = True
        self.assertIsNone(prepare_current_menu(clone, context=CONTEXT,
                                               expected_module_base=BASE).content.local_enabled)
        fence = CurrentReadFence(io, report, _local_proof=proof)
        for wrong in (clone, {**report}):
            with self.assertRaises(CurrentMenuUnsupported):
                prepare_current_menu(wrong, context=CONTEXT, expected_module_base=BASE, _local_fence=fence)
        with self.assertRaisesRegex(ValueError, 'focus_mismatch'):
            fence._take_local_enabled_for(report, fixture.scope, (1, 2, 3, 4, 'other-row'))
        for wrong in (replace(proof, session=Mock()), replace(proof, reads=Mock()),
                      replace(proof, packet_id=2), report['candidates'][0]['details']['enabled_contract']):
            with self.subTest(wrong=type(wrong).__name__), self.assertRaisesRegex(ValueError, 'source_mismatch'):
                CurrentReadFence(io, report, _local_proof=wrong)
        # Diagnostic substitution in the same report does not affect the raw proof.
        fixture.details['enabled_contract']['local_enabled_evidence']['local_enabled'] = True
        self.assertIs(prepare_current_menu(report, context=CONTEXT, expected_module_base=BASE,
                                           _local_fence=fence).content.local_enabled, False)

    def test_bad_end_missing_field_and_retired_plan_are_fail_closed(self):
        fixture, session, io, report, field, proof = self.make()
        old = report['packet_end']['validated']
        report['packet_end']['validated'] = False
        with self.assertRaisesRegex(ValueError, 'completed_current_capture_required'):
            CurrentReadFence(io, report, _local_proof=proof)
        report['packet_end']['validated'] = old
        del io.saved[field]
        with self.assertRaisesRegex(ValueError, 'source_mismatch'):
            CurrentReadFence(io, report, _local_proof=proof)
        io.saved[field] = proof.raw
        fence = CurrentReadFence(io, report, _local_proof=proof)
        fence.retire()
        with self.assertRaises(CurrentMenuUnsupported):
            prepare_current_menu(report, context=CONTEXT, expected_module_base=BASE, _local_fence=fence)

    def test_native_reconnect_or_failed_fresh_end_discards_local_pair(self):
        for mode in ('different_session', 'failed_fresh_end'):
            with self.subTest(mode=mode):
                fixture, session, io, report, field, proof = self.make()
                fence = CurrentReadFence(io, report, _local_proof=proof)
                prepared = prepare_current_menu(report, context=CONTEXT, expected_module_base=BASE,
                                                _local_fence=fence)
                self.assertIs(prepared.content.local_enabled, False)
                session.bad_end = True
                active = deepcopy(session) if mode == 'different_session' else session
                result = fence.check(active)
                self.assertFalse(result['complete'])
                self.assertTrue(fence.retired)
                expected = ('reader_or_process_context_changed' if mode == 'different_session'
                            else 'native_end_unvalidated')
                self.assertIn(expected, result['error']['message'])

    def test_unknown_keeps_original_record_and_boolean_is_strict(self):
        content = CurrentContent('screen', 'control')
        self.assertNotIn('local_enabled', content.to_record())
        with self.assertRaisesRegex(ValueError, 'local_enabled_invalid'):
            replace(content, local_enabled=1)
        self.assertIs(replace(content, local_enabled=False).to_record()['local_enabled'], False)


class ReaderPairTests(unittest.TestCase):
    def fixture(self):
        setup = reader_fixture.ReaderTests()
        setup.setUp()
        self.addCleanup(setup.doCleanups)
        reader = setup.reader
        reader._menu_local_enabled = True
        reader.prepared_value.content = replace(reader.prepared_value.content, local_enabled=False)
        convert = reader._convert
        reader._convert = Mock(side_effect=lambda result, *, _local_fence, **kwargs: convert(result, **kwargs))
        return setup

    def test_local_pair_is_certified_only_by_active_request_after_fresh_check(self):
        setup = self.fixture()
        prepared = setup.prepare()
        self.assertIsNone(setup.observation.current())
        result = setup.verify()
        self.assertTrue(result.accepted)
        self.assertIs(result.current.content, prepared.content)
        self.assertIs(result.current.content.local_enabled, False)
        self.assertEqual(setup.reader.plans[0].checks, 1)

    def test_pair_replacement_new_reader_or_post_read_source_failure_cannot_certify(self):
        for mode in ('equal_prepared_clone', 'guard_swap', 'pin_failure'):
            with self.subTest(mode=mode):
                setup = self.fixture()
                prepared = setup.prepare()
                if mode == 'equal_prepared_clone':
                    setup.reader.prepared = SimpleNamespace(**vars(prepared))
                elif mode == 'guard_swap':
                    setup.reader.guarded = Mock()
                else:
                    setup.reader.after_pins = lambda count: (
                        self.fail_pins() if count == 4 else None)
                self.assertFalse(setup.verify().accepted)
                self.assertIsNone(setup.observation.current())
                self.assertTrue(setup.reader.plans[0].retired)

    @staticmethod
    def fail_pins():
        raise reader_fixture.AcquisitionNotReady('fixture_source_changed')


class InputPublicationTests(unittest.TestCase):
    def test_local_enabled_does_not_bypass_input_cutoff_or_change_spoken_availability(self):
        # Real provider/observation/epoch code, with the existing owned fake reader.
        fixture = input_fixture.InputProviderTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.start()
        old = provider_fixture.prepared(label='Open Play', control='A')
        old = replace(old, content=replace(old.content, local_enabled=False))
        step = fixture.send(old, hold=True)
        fixture.input()
        step.release.set()
        self.assertTrue(step.returned.wait(1))
        fixture.wait_for(lambda: fixture.provider._observations.current() is not None)
        self.assertEqual(fixture.provider.poll_messages(), [])
        self.assertEqual(fixture.provider.repeat_messages(), [])
        new = provider_fixture.prepared(label='Solo', control='B')
        new = replace(new, content=replace(new.content, local_enabled=False))
        message = fixture.accept(new)
        self.assertEqual(message.text, 'Solo')
        self.assertTrue(fixture.provider.message_is_current(message))
