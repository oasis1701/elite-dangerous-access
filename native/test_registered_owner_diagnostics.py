"""Research-only dispatcher composition and CLI gates using fake native I/O."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from native import registered_ui_probe as probe
from native import current_button_dispatch as button
from native import current_world_activity as world
from native import test_registered_ui_probe as fixtures
from native.test_ui_scheduler_registry import Session
from native.ui_scheduler_registry import REGISTRY_RVA


class EndSession(Session):
    def end(self):
        packet_id = self.packet_id
        result = super().end()
        return {**result, 'packet_id': packet_id, 'commands': self.command_id - packet_id,
            'identity_and_file_verified_at_end': True,
            'mapping_validation': 'packet_observed_pages_initial_ranges_and_end_v3'}


def pending(io, *, is_world):
    io.module_read(REGISTRY_RVA + 0x30, 16)
    return {'kind': ('current_owned_world_activity_research' if is_world
                    else 'current_registered_button_dispatch_research'),
        'state': 'fixture_pending', 'build_id': probe.BUILD_ID, 'native_packet_id': io.session.packet_id,
        'read_count': 1, 'all_dependencies_rechecked': True, 'product_eligible': False,
        'caller_native_end_required': True, 'caller_coordinator_recheck_required': True}


class CompositionTests(unittest.TestCase):
    def run_probe(self, **kwargs):
        kwargs.setdefault('session', EndSession())
        return fixtures.RegisteredProbeTests.run_probe(self, **kwargs)

    def world_result(self, io, *, chain):
        self.assertEqual(io.phase, world.PHASE)
        self.assertEqual(chain['resource'], '0x20000')
        self.assertEqual(chain['resource_owner_slot'], '0x30010')
        return {**pending(io, is_world=True), 'current_world': None, 'actual_writer_execution_verified': False}

    def button_result(self, io):
        self.assertEqual(io.phase, button.PHASE)
        chain = {'resource': '0x20000', 'resource_owner_slot': '0x30010', 'manager': '0x2400000',
                 'root': '0x50000', 'root_owner_slot': '0x60000'}
        self.assertEqual(int(chain['manager'], 0), io.session.manager)
        return {**pending(io, is_world=False), 'actual_event_delivery': None, 'modal_order': None,
                'gated_route_count': 1, 'route': {'chain': chain}}

    def test_opt_in_world_uses_current_registered_chain_and_same_native_end(self):
        with patch.object(world, 'read_current_world_activity', side_effect=self.world_result) as read:
            result, session, *_ = self.run_probe(world_activity=True)
        self.assertTrue(result['complete'], result.get('error'))
        actual = result['world_activity_research']
        self.assertIs(read.call_args.kwargs['chain'], result['candidates'][0]['chain'])
        self.assertEqual(actual['native_packet_id'], result['packet_end']['packet_id'])
        self.assertEqual(result['packet_end']['commands'], result['request_count'])
        self.assertIsNone(actual['current_world'])
        self.assertFalse(actual['actual_writer_execution_verified'])
        self.assertFalse(actual['product_eligible'])
        self.assertIsNone(session.packet_id)

    def test_world_ambiguous_or_absent_roots_record_unknown_without_traversal(self):
        passing = [{'resource': hex(0x20000+i*0x1000), 'node': hex(0x30000+i*0x1000),
                    'target_mask_set': True, 'passes_resource_dispatch_gate': True} for i in range(2)]
        for rows in ([], passing):
            with self.subTest(count=len(rows)), patch.object(world, 'read_current_world_activity') as read:
                result, *_ = self.run_probe(world_activity=True, rows=rows)
                self.assertTrue(result['complete'], result.get('error'))
                self.assertEqual(result['world_activity_research']['state'], 'registered_target_not_unique')
                self.assertIsNone(result['world_activity_research']['current_world'])
                read.assert_not_called()

    def test_unsupported_type_is_partial_only_after_outer_recheck_and_end(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                def read(io, *, chain):
                    pending(io, is_world=True)
                    if changed:
                        io.session.pack(io.session.g + 0x30, '<Q', 99)
                    raise ValueError('current_world_activity_published_activity_type_not_supported')
                with patch.object(world, 'read_current_world_activity', side_effect=read):
                    result, *_ = self.run_probe(world_activity=True)
                if changed:
                    self.assertFalse(result['complete'])
                    self.assertNotIn('world_activity_research', result)
                    self.assertIn('module_packet_value_changed', result['error']['message'])
                else:
                    self.assertTrue(result['complete'], result.get('error'))
                    self.assertEqual(result['world_activity_research']['state'],
                                     'published_activity_type_not_supported')
                    self.assertIsNone(result['world_activity_research']['current_world'])

    def test_button_requires_current_outer_route_and_does_not_claim_delivery(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                def read(io):
                    actual = self.button_result(io)
                    if changed:
                        actual['route']['chain']['root'] = '0xdead0'
                    return actual
                with patch.object(button, 'read_current_button_dispatch', side_effect=read):
                    result, *_ = self.run_probe(button_dispatch=True)
                if changed:
                    self.assertFalse(result['complete'])
                    self.assertNotIn('button_dispatch_research', result)
                    self.assertIn('route_disagrees', result['error']['message'])
                else:
                    self.assertTrue(result['complete'], result.get('error'))
                    self.assertIsNone(result['button_dispatch_research']['actual_event_delivery'])
                    self.assertIsNone(result['button_dispatch_research']['modal_order'])

    def test_forged_result_changed_packet_and_bad_end_never_publish(self):
        for variant in ('authority', 'packet', 'end_id', 'count', 'unverified_end', 'chain'):
            with self.subTest(variant=variant):
                session = EndSession()
                end = session.end
                def read(io, *, chain):
                    result = self.world_result(io, chain=chain)
                    if variant == 'authority':
                        result['current_world'] = True
                    elif variant == 'packet':
                        result['native_packet_id'] = True
                    return result
                def altered_end():
                    result = end()
                    if variant == 'end_id':
                        result['packet_id'] += 1
                    if variant == 'count':
                        result['commands'] += 1
                    if variant == 'unverified_end':
                        result['identity_and_file_verified_at_end'] = False
                    return result
                session.end = altered_end
                with patch.object(world, 'read_current_world_activity', side_effect=read):
                    result, *_ = self.run_probe(world_activity=True, session=session,
                                                 chain_change=variant == 'chain')
                self.assertFalse(result['complete'])
                self.assertNotIn('world_activity_research', result)
                self.assertNotIn('candidates', result)

    def test_default_unchanged_and_no_combination_with_product_or_diagnostic_options(self):
        with patch.object(world, 'read_current_world_activity') as read_world, \
             patch.object(button, 'read_current_button_dispatch') as read_button:
            result, *_ = self.run_probe()
            self.assertTrue(result['complete'])
            self.assertNotIn('world_activity_research', result)
            self.assertNotIn('button_dispatch_research', result)
            read_world.assert_not_called()
            read_button.assert_not_called()
        for kwargs in ({'world_activity': 1}, {'button_dispatch': None},
                       {'world_activity': True, 'button_dispatch': True},
                       {'world_activity': True, 'read_fence_sink': lambda _: None},
                       {'button_dispatch': True, 'details': True},
                       {'world_activity': True, '_current_group_expansion': True},
                       {'button_dispatch': True, 'activity_owners': True}):
            with self.subTest(kwargs=kwargs):
                session = EndSession()
                with self.assertRaisesRegex(ValueError, 'owner_diagnostic_options_invalid'):
                    self.run_probe(session=session, **kwargs)
                self.assertEqual(session.command_id, 0)


class CliTests(unittest.TestCase):
    def state(self, mode='research'):
        identity = {'pid': 4, 'creation': 5, 'path': 'C:/invented/game.exe'}
        return {'mode': mode, 'session_id': 'invented', 'launch_token': 'a'*32, 'build_id': probe.BUILD_ID,
                'runner': identity, 'game': identity}

    def argv(self, output):
        return ['--state', 'state.json', '--collector', 'collector.exe', '--output', str(output)]

    def test_exclusive_cli_flags_and_product_mode_refuse_before_collector(self):
        with patch.object(probe, 'ModuleWatchSession') as collector, \
             patch.object(probe, 'require_current_state', return_value=(self.state('product'), None, {})) as state:
            for options in (['--world-activity', '--button-dispatch'], ['--world-activity', '--details'],
                            ['--button-dispatch', '--focus-original-selectors', 'unread.json'],
                            ['--world-activity']):
                with self.subTest(options=options), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    probe.main(self.argv('unused') + options)
            self.assertEqual(state.call_count, 1)
            collector.assert_not_called()

    def test_cli_checks_source_and_mode_before_committing_diagnostic(self):
        with TemporaryDirectory() as directory:
            for variant in ('success', 'source', 'coordinator', 'mode'):
                with self.subTest(variant=variant):
                    output = Path(directory)/variant
                    state = self.state()
                    latest = dict(state)
                    if variant == 'coordinator':
                        latest['launch_token'] = 'b'*32
                    if variant == 'mode':
                        latest['mode'] = 'product'
                    opened = MagicMock()
                    opened.__enter__.return_value.digest = 'a'*64
                    diagnostic = {'complete': True, 'product_eligible': False,
                                  'world_activity_research': {'current_world': None}}
                    closures = [{'path': 'before'}, {'path': 'after' if variant == 'source' else 'before'}]
                    with patch.object(probe, 'ROOT', Path(__file__).resolve().parents[1]), \
                         patch.object(probe, 'require_current_state', side_effect=[
                             (r, None, {}) for r in (state, state, state, latest)]), \
                         patch.object(probe, '_owner_diagnostic_source_closure', side_effect=closures), \
                         patch.object(probe, 'ModuleWatchSession', return_value=opened), \
                         patch.object(probe, 'probe_registered_ui', return_value=diagnostic) as run, \
                         redirect_stdout(StringIO()):
                        code = probe.main(self.argv(output) + ['--world-activity'])
                    self.assertTrue(run.call_args.kwargs['world_activity'])
                    opened.__exit__.assert_called_once()
                    saved = json.loads((output/'summary.json').read_text(encoding='utf8'))
                    self.assertEqual(code, 0 if variant == 'success' else 2)
                    self.assertEqual('world_activity_research' in saved, variant == 'success')
                    self.assertFalse(saved['product_eligible'])
