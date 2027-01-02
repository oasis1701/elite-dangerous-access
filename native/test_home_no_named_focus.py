"""Home no-focus route tests. All process bytes come from existing fixtures."""
import unittest
from unittest.mock import Mock, patch

from native import registered_ui_probe as probe, test_registered_ui_probe as registered_fixture
from native.menu_watch_probe import WatchReads
from native.test_home_discovery import HomeMemory
from native.test_ui_scheduler_registry import Session


class VerifiedEndSession(Session):
    def end(self):
        return {**super().end(), 'packet_id': 1, 'commands': self.command_id - 1,
                'identity_and_file_verified_at_end': True,
                'mapping_validation': 'packet_observed_pages_initial_ranges_and_end_v3'}


class HomeNoNamedFocusTests(unittest.TestCase):
    @staticmethod
    def collect(*, allow=True, named_complete=True, nav=(False, False), raw='00' * 8):
        memory = HomeMemory(1)
        memory.pack(int(memory.nav_info['as3'], 0) + 0x2a0, '<2B', *nav)
        io = WatchReads(memory, probe.Limits(max_requests=3000, max_seconds=15))
        packet = probe.HomeDiscoveryPacket(io, memory.module_base)
        chain = packet.menu.chain(memory.activity)
        registered = {'chain': chain, 'callback_registry': {'methods': {'OnInputButton': {'callbacks': [
            {'target': {'method': {'abc_file': '0x1000', 'abc_file_owner_slot': '0x2000'}}}]}}}}
        focus = {'state': 'current_focus_null', 'current_focus': None,
                 'all_dependencies_rechecked': named_complete, 'reference': {'raw_hex': raw}}
        route = Mock()
        route.collect.return_value = registered
        with (patch.object(probe, 'RegisteredInputPacket', return_value=route),
              patch.object(probe, 'read_focus_manager_current', return_value=focus)):
            return probe.current_details(io, memory.module_base, chain, 'MainMenuApp', _home_no_named_focus=allow)

    def test_exact_null_and_inactive_home_navigation_produce_no_control(self):
        details = self.collect()
        self.assertEqual(details['menu_state'], 'home_no_named_focus')
        self.assertIs(details['named_and_content_focus_agree'], False)
        self.assertIsNone(details['menu']['focused_candidate'])
        self.assertEqual(details['menu']['navigation_focus']['values'], {'_isFocused': False, '_isChildFocused': False})
        self.assertNotIn('native_end_verified', details['menu'])

    def test_no_fallback_for_unrechecked_or_nonzero_named_slot_or_focused_navigation(self):
        for options in ({'allow': False}, {'named_complete': False}, {'raw': '01' + '00' * 7}, {'nav': (True, False)}):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'does_not_have_child_focus'):
                self.collect(**options)

    def run_registered(self, *, second=False, fail_end=False, change_dependency=False):
        session = VerifiedEndSession()
        session.end_pending = fail_end
        fence, cold = Mock(), Mock()
        rows = [{'resource': hex(0x20000 + i * 0x1000), 'node': hex(0x30000 + i * 0x100),
                 'target_mask_set': True, 'passes_resource_dispatch_gate': True}
                for i in range(2 if second else 1)]
        details = [self.collect()]
        if second:
            details.append({'menu_state': 'fixture_other_candidate'})
        if change_dependency:
            key = ('read', (session.component, 8, session.owner, session.component, 0x158))
            def change(memory, found, result):
                if found == key and memory.counts[key] == 1:
                    memory.pack(memory.component, '<Q', 0xaabb)
                return result
            session.after_call = change
        with patch.object(probe, 'attach_focus_input_scope') as scope, patch.object(probe, 'attach_input_route_gate'):
            result, _, _, _ = registered_fixture.RegisteredProbeTests().run_probe(session, rows=rows, details=True,
                detail_callback=details, focus_input_scope=True, _current_home_focused_text=True,
                _current_home_no_named_focus=True, read_fence_sink=fence, _current_projection_cold_sink=cold)
            self.assertEqual(scope.call_count, int(second))
        fence.assert_not_called()
        cold.assert_not_called()
        return result

    def test_complete_verified_packet_preserves_other_candidates_without_a_product_fence(self):
        for second in (False, True):
            with self.subTest(second=second):
                result = self.run_registered(second=second)
                self.assertTrue(result['complete'], result.get('error'))
                self.assertEqual(result['candidate_count'], 1 + second)
                expected = 'registered_target_roots_observed' if second else 'registered_home_no_named_focus'
                self.assertEqual(result['state'], expected)
                self.assertTrue(result['candidates'][0]['details']['menu']['native_end_verified'])
                self.assertFalse(result['global_uniqueness_verified'])
                if second:
                    self.assertEqual(result['candidates'][1]['details']['menu_state'], 'fixture_other_candidate')

    def test_dependency_change_and_unverified_packet_end_discard_provisional_result(self):
        for options in ({'fail_end': True}, {'change_dependency': True}):
            with self.subTest(options=options):
                result = self.run_registered(**options)
                self.assertFalse(result['complete'])
                self.assertEqual(result['state'], 'invalidated')
                self.assertNotIn('candidates', result)
