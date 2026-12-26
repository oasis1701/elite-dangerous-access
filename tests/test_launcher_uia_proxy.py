"""Offline unit tests for LauncherUiaProxy and integrated EliteLauncherTabs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import wx

from elite_access import i18n
from elite_access.launcher_event_monitor import (
    ClientLogSnapshot,
    LauncherEventMonitor,
    parse_client_log_text,
    resolve_versions_from_skus,
)
from elite_access.launcher_tabs import EliteLauncherTabs, match_selected_version_index
from elite_access.launcher_uia_proxy import (
    ALLOWLISTED_OPTION_IDS,
    LauncherLanguageItem,
    LauncherPrimaryButton,
    LauncherUiState,
    LauncherUiaProxy,
    format_launcher_state_summary,
    is_allowlisted_primary_action_label,
    option_display_label,
    parse_launcher_state,
)


def _extract_mnemonic(label: str) -> str | None:
    match = re.search(r'(?<!&)&([A-Za-z0-9])', label)
    return match.group(1).upper() if match else None


SAMPLE_FRONT_PAYLOAD = {
    'page': 'front',
    'server_status': 'SERVER STATUS: OK',
    'launcher_version': 'LAUNCHER VERSION: 1.7.7038.1',
    'selected_product': 'ELITE DANGEROUS: ODYSSEY',
    'registered_name': 'Commander',
    'arx_balance': '4,200',
    'download_text': '',
    'login_required': False,
    'primary_button': {
        'label': 'PLAY',
        'enabled': True,
        'visible': True,
    },
    'versions': [
        'ELITE DANGEROUS: ODYSSEY',
        'ELITE DANGEROUS: HORIZONS',
        'LEGACY HORIZONS',
    ],
    'options': [
        {
            'id': 'PART_MultiThreadDownloadCB',
            'label': 'Enable Multi-Threaded Download',
            'checked': True,
            'enabled': True,
            'visible': True,
        },
        {
            'id': 'PART_CacheCheckCB',
            'label': 'Enable Cache Check',
            'checked': False,
            'enabled': True,
            'visible': True,
        },
        {
            'id': 'PART_VirtualCacheCB',
            'label': 'Enable Virtual Cache',
            'checked': True,
            'enabled': True,
            'visible': True,
        },
        {
            'id': 'PART_CheckForXInputCB',
            'label': 'Check for XInput',
            'checked': False,
            'enabled': True,
            'visible': True,
        },
    ],
    'languages': [
        {'label': 'English', 'selected': True, 'enabled': True},
        {'label': 'Deutsch', 'selected': False, 'enabled': True},
        {'label': 'Français', 'selected': False, 'enabled': True},
    ],
    'news': [
        {
            'section': 'GALNET',
            'title': 'Thargoid Spire Survey Complete',
            'date': '07 DEC 3312',
            'body': 'Aegis scientists published their final report.',
        },
        {
            'section': 'COMMUNITY',
            'title': 'Trade Community Goal Active',
            'date': '06 DEC 3312',
            'body': 'Deliver commodities to earn rewards.',
        },
    ],
}


class LauncherUiaProxyTests(unittest.TestCase):
    def setUp(self):
        self._prev_lang = i18n.get_language_setting()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.project = Path(self.td.name)
        self.helper = self.project / 'build' / 'runner' / 'desktop-helper.exe'
        self.helper.parent.mkdir(parents=True, exist_ok=True)
        self.helper.write_bytes(b'stub')

    def test_parse_launcher_state_populates_all_fields(self):
        state = parse_launcher_state(SAMPLE_FRONT_PAYLOAD)
        self.assertEqual(state.page, 'front')
        self.assertEqual(state.server_status, 'SERVER STATUS: OK')
        self.assertEqual(state.selected_product, 'ELITE DANGEROUS: ODYSSEY')
        self.assertFalse(state.login_required)
        self.assertEqual(state.primary_button, LauncherPrimaryButton(label='PLAY', enabled=True, visible=True))
        self.assertEqual(len(state.versions), 3)
        self.assertEqual(len(state.options), 4)
        self.assertEqual(state.options[0].id, 'PART_MultiThreadDownloadCB')
        self.assertTrue(state.options[0].checked)
        self.assertEqual(len(state.languages), 3)
        self.assertEqual(state.languages[0], LauncherLanguageItem(label='English', selected=True, enabled=True))
        self.assertEqual(len(state.news), 2)
        self.assertEqual(state.news[0].title, 'Thargoid Spire Survey Complete')

    def test_format_summary_and_option_labels_ko_and_en(self):
        state = parse_launcher_state(SAMPLE_FRONT_PAYLOAD)
        ko_summary = format_launcher_state_summary(state, game_running=True, lang='ko')
        self.assertIn('런처 화면: 메인 화면', ko_summary)
        self.assertIn('선택된 버전: ELITE DANGEROUS: ODYSSEY', ko_summary)
        self.assertIn('기본 버튼: PLAY (사용 가능)', ko_summary)
        self.assertIn('EliteDangerous64.exe가 이미 실행 중입니다.', ko_summary)

        en_summary = format_launcher_state_summary(state, game_running=True, lang='en')
        self.assertIn('Launcher Page: Main Page', en_summary)
        self.assertIn('Selected Version: ELITE DANGEROUS: ODYSSEY', en_summary)
        self.assertIn('Primary Action: PLAY (Ready)', en_summary)
        self.assertIn('EliteDangerous64.exe is already running.', en_summary)

        not_running_ko = format_launcher_state_summary(LauncherUiState(page='not_running'), lang='ko')
        not_running_en = format_launcher_state_summary(LauncherUiState(page='not_running'), lang='en')
        self.assertIn('실행 중이 아닙니다', not_running_ko)
        self.assertIn('엘리트 런처 열기 - Steam', not_running_ko)
        self.assertNotIn('새로고침', not_running_ko)
        self.assertIn('is not running', not_running_en)
        self.assertIn('Open Elite Launcher - Steam', not_running_en)
        self.assertNotIn('Refresh', not_running_en)

        login_state = LauncherUiState(page='front', login_required=True)
        login_ko = format_launcher_state_summary(login_state, lang='ko')
        login_en = format_launcher_state_summary(login_state, lang='en')
        self.assertIn('런처 창 직접 열기 - 로그인용', login_ko)
        self.assertIn('Open Launcher Window (Login)', login_en)

        for pid in ALLOWLISTED_OPTION_IDS:
            self.assertTrue(option_display_label(pid, lang='ko'))
            self.assertTrue(option_display_label(pid, lang='en'))
        self.assertEqual(option_display_label('UNKNOWN_ID', 'Fallback Label', lang='en'), 'Fallback Label')

    def test_proxy_read_state_returns_not_running_when_launcher_absent(self):
        proxy = LauncherUiaProxy(self.project, process_lister=lambda _exe: [])
        state = proxy.read_state()
        self.assertEqual(state.page, 'not_running')
        self.assertFalse(proxy.is_game_running())

    def test_proxy_enforces_allowlist_and_nonempty_arguments(self):
        fake_proc = [{'pid': 4242, 'creation': 999999, 'path': r'C:\Games\EDLaunch.exe'}]
        proxy = LauncherUiaProxy(self.project, process_lister=lambda exe: fake_proc if exe == 'EDLaunch.exe' else [])
        with self.assertRaises(ValueError):
            proxy.toggle_option('PART_UninstallBtn')
        with self.assertRaises(ValueError):
            proxy.toggle_option('PART_LogOutMenuItem')
        with self.assertRaises(ValueError):
            proxy.select_version('   ')
        with self.assertRaises(ValueError):
            proxy.select_language('')

    def test_proxy_invokes_desktop_helper_with_verified_identity(self):
        fake_proc = [{'pid': 4242, 'creation': 999999, 'path': r'C:\Games\EDLaunch.exe'}]
        proxy = LauncherUiaProxy(self.project, process_lister=lambda exe: fake_proc if exe == 'EDLaunch.exe' else [])
        completed = Mock(returncode=0, stdout=json.dumps(SAMPLE_FRONT_PAYLOAD), stderr='')
        with patch('elite_access.launcher_uia_proxy.subprocess.run', return_value=completed) as run_mock:
            state = proxy.read_state()
        self.assertEqual(state.page, 'front')
        cmd = run_mock.call_args.args[0]
        self.assertEqual(cmd[1:5], ['launcher-state', '4242', '999999', r'C:\Games\EDLaunch.exe'])

        toggle_resp = Mock(returncode=0, stdout=json.dumps({'ok': True, 'checked': True}), stderr='')
        with patch('elite_access.launcher_uia_proxy.subprocess.run', return_value=toggle_resp) as run_mock:
            checked = proxy.toggle_option('PART_CacheCheckCB')
        self.assertTrue(checked)
        cmd = run_mock.call_args.args[0]
        self.assertEqual(cmd[1], 'launcher-action')
        self.assertEqual(cmd[5:], ['toggle-option', 'PART_CacheCheckCB'])


class EliteLauncherTabsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = wx.App.Get() or wx.App(False)

    def setUp(self):
        self._prev_lang = i18n.get_language_setting()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.project = Path(self.td.name)
        # The real helpers show the test frame and take keyboard focus from whatever is running.
        for name in ('_force_foreground_hwnd', '_lock_foreground_window'):
            stub = patch(f'elite_access.launcher_tabs.{name}', return_value=True)
            stub.start()
            self.addCleanup(stub.stop)

    def _assert_unique_mnemonics(self, controls: list[wx.Control], scope: str) -> None:
        seen: dict[str, str] = {}
        for ctrl in controls:
            label = ctrl.GetLabel()
            mnemonic = _extract_mnemonic(label)
            self.assertIsNotNone(mnemonic, f'Missing mnemonic in {scope} label: {label!r}')
            assert mnemonic is not None
            self.assertNotIn(
                mnemonic,
                seen,
                f'Duplicate mnemonic &{mnemonic} in {scope}: {label!r} conflicts with {seen.get(mnemonic)!r}',
            )
            seen[mnemonic] = label

    def test_integrated_tabs_render_and_switch_language_cleanly_in_ko_and_en(self):
        for lang in ('ko', 'en'):
            with i18n.use_language(lang):
                frame = wx.Frame(None)
                try:
                    nb = wx.Notebook(frame)
                    fake_proxy = MagicMock(spec=LauncherUiaProxy)
                    fake_proxy.is_game_running.return_value = False
                    steam_opened = []
                    tabs = EliteLauncherTabs(
                        nb,
                        self.project,
                        proxy=fake_proxy,
                        on_open_via_steam=lambda: steam_opened.append(True),
                        auto_sync=False,
                    )
                    self.assertEqual(nb.GetPageCount(), 3)
                    self.assertFalse(hasattr(tabs, 'btn_open_steam'))
                    self._assert_unique_mnemonics(
                        [
                            tabs.btn_primary,
                            tabs.btn_check_updates,
                            tabs.btn_validate,
                            tabs.btn_focus_login,
                        ],
                        f'controls-{lang}',
                    )
                    self._assert_unique_mnemonics([tabs.btn_apply_lang], f'settings-{lang}')

                    # Unified gate starts in open_steam mode when launcher is not running
                    self.assertEqual(tabs._primary_gate_mode, 'open_steam')
                    self.assertTrue(tabs.btn_primary.IsEnabled())
                    with patch.object(tabs._fg_hook, 'start', return_value=True) as hook_start, \
                         patch.object(tabs._fg_hook, 'stop') as hook_stop, \
                         patch('elite_access.launcher_tabs._lock_foreground_window') as lock_mock, \
                         patch('elite_access.launcher_tabs._get_foreground_pid', return_value=None):
                        tabs._on_primary_gate(wx.CommandEvent(wx.wxEVT_BUTTON))
                        self.assertEqual(steam_opened, [True])
                        hook_start.assert_called_once()
                        lock_mock.assert_any_call(True)
                        tabs.disarm_focus_guard(allow_launcher_focus=True)
                        hook_stop.assert_called_once()
                        lock_mock.assert_any_call(False)

                    # Controller launching_game puts unified gate into preparing (disabled)
                    tabs.sync_controller_snapshot(phase='launching_game', game_detected=False)
                    self.assertEqual(tabs._primary_gate_mode, 'preparing')
                    self.assertFalse(tabs.btn_primary.IsEnabled())
                    tabs.sync_controller_snapshot(phase='waiting_for_game', game_detected=False)

                    state = parse_launcher_state(SAMPLE_FRONT_PAYLOAD)
                    tabs._apply_state(state)
                    self.assertEqual(tabs._primary_gate_mode, 'play')
                    self.assertTrue(tabs.btn_primary.IsEnabled())
                    self.assertIn('ELITE DANGEROUS: ODYSSEY', tabs.txt_status.GetValue())
                    # Versions auto-populated with active product pre-selected (no Apply button needed)
                    self.assertEqual(tabs.choice_version.GetCount(), 3)
                    self.assertEqual(tabs.choice_version.GetSelection(), 0)
                    self.assertFalse(hasattr(tabs, 'btn_apply_version'))
                    self.assertEqual(tabs.list_news.GetItemCount(), 2)
                    self.assertIn('Thargoid Spire Survey Complete', tabs.txt_news_body.GetValue())
                    self.assertEqual(tabs.choice_launcher_lang.GetCount(), 3)
                    self.assertEqual(tabs.choice_launcher_lang.GetSelection(), 0)
                    self.assertTrue(tabs._option_checkboxes['PART_MultiThreadDownloadCB'].GetValue())
                    self.assertFalse(tabs._option_checkboxes['PART_CacheCheckCB'].GetValue())

                    # Localized allowlisted primary labels enable play mode and preserve &P
                    for action_label in ('PLAY', 'UPDATE', 'INSTALL', 'SPIELEN', 'JOUER', 'MISE À JOUR', 'ИГРАТЬ'):
                        alt_state = parse_launcher_state({
                            **SAMPLE_FRONT_PAYLOAD,
                            'primary_button': {'label': action_label, 'enabled': True, 'visible': True},
                        })
                        tabs._apply_state(alt_state)
                        self.assertEqual(tabs._primary_gate_mode, 'play')
                        self.assertTrue(tabs.btn_primary.IsEnabled())
                        self.assertEqual(_extract_mnemonic(tabs.btn_primary.GetLabel()), 'P')
                        self._assert_unique_mnemonics(
                            [
                                tabs.btn_primary,
                                tabs.btn_check_updates,
                                tabs.btn_validate,
                                tabs.btn_focus_login,
                            ],
                            f'controls-{lang}-{action_label}',
                        )

                    # Non-allowlisted labels (UPGRADE, BUY, CANCEL) disable primary button cleanly
                    for blocked_label in ('UPGRADE', 'BUY', 'CANCEL'):
                        blocked_state = parse_launcher_state({
                            **SAMPLE_FRONT_PAYLOAD,
                            'primary_button': {'label': blocked_label, 'enabled': True, 'visible': True},
                        })
                        tabs._apply_state(blocked_state)
                        self.assertEqual(tabs._primary_gate_mode, 'unsupported_action')
                        self.assertFalse(tabs.btn_primary.IsEnabled())
                        self.assertEqual(_extract_mnemonic(tabs.btn_primary.GetLabel()), 'P')

                    # Login required switches unified gate to login mode (enabled to focus EDLaunch for sign-in)
                    login_state = LauncherUiState(
                        page='front',
                        login_required=True,
                        primary_button=LauncherPrimaryButton(label='PLAY', enabled=True, visible=True),
                    )
                    tabs._apply_state(login_state)
                    self.assertEqual(tabs._primary_gate_mode, 'login')
                    self.assertTrue(tabs.btn_primary.IsEnabled())

                    # Game running disables unified gate cleanly
                    tabs.sync_controller_snapshot(phase='connected', game_detected=True)
                    self.assertEqual(tabs._primary_gate_mode, 'game_running')
                    self.assertFalse(tabs.btn_primary.IsEnabled())
                finally:
                    tabs.mark_closing()
                    frame.Destroy()
                    self._app.ProcessPendingEvents()

    def test_match_selected_version_strips_sku_suffix(self):
        versions = (
            'Elite Dangerous: Odyssey',
            'Elite Dangerous: Horizons',
            'Legacy Horizons',
        )
        self.assertEqual(
            match_selected_version_index('Elite Dangerous: Horizons (FORC-FDEV-DO-38-IN-40)', versions),
            1,
        )
        self.assertEqual(match_selected_version_index('Elite Dangerous: Odyssey', versions), 0)
        self.assertEqual(match_selected_version_index('', versions), 0)
        self.assertEqual(match_selected_version_index('Anything', ()), wx.NOT_FOUND)

    def test_client_log_parser_and_sku_version_resolution(self):
        sample_log = '\n'.join([
            '20261207-123054: { "action" : "LogStarted", "date" : "20261207", "time" : "123054" } ;',
            '20261207-123059: { "action" : "Authenticated", "user" : "Cmdr Test", "date" : "20261207", "time" : "123059" } ;',
            '20261207-123102: { "action" : "AvailableProjects", "user" : "", "projects" : "[FORC-FDEV-D-1010, COMBAT_TUTORIAL_DEMO, FORC-FDEV-D-1012, FORC-FDEV-D-1013, FORC-FDEV-DO-1000, FORC-FDEV-DO-38-IN-40]", "date" : "20261207", "time" : "123102" } ;',
            '20261207-123109: { "action" : "AvailableProjects", "user" : "", "projects" : "[FORC-FDEV-D-1010, COMBAT_TUTORIAL_DEMO, FORC-FDEV-D-1012, FORC-FDEV-D-1013, FORC-FDEV-DO-1000, FORC-FDEV-DO-38-IN-40]", "date" : "20261207", "time" : "123109" } ;',
        ])
        snap = parse_client_log_text(sample_log)
        self.assertEqual(snap.last_action, 'AvailableProjects')
        self.assertEqual(snap.available_projects_count, 2)
        self.assertFalse(snap.has_unknown_sku)
        self.assertEqual(
            snap.versions,
            (
                'Elite Dangerous: Odyssey',
                'Elite Dangerous: Horizons',
                'Legacy Horizons',
                'Legacy Elite Dangerous',
                'Elite Dangerous: Arena',
                'Single Player Combat Training',
            ),
        )

        # Unknown SKU sets has_unknown_sku=True so caller triggers one-time UIA fallback
        known_names, has_unknown = resolve_versions_from_skus(['FORC-FDEV-DO-1000', 'FORC-FDEV-NEW-9999'])
        self.assertEqual(known_names, ('Elite Dangerous: Odyssey',))
        self.assertTrue(has_unknown)

    def test_focus_guard_only_reclaims_from_edlaunch_pid_and_never_other_apps(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            fake_proxy.find_launcher.return_value = {'pid': 51648, 'creation': 123, 'path': r'C:\EDLaunch.exe'}
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            with patch.object(tabs._fg_hook, 'start', return_value=True), \
                 patch('elite_access.launcher_tabs._get_foreground_pid', return_value=None):
                tabs.arm_focus_guard(5.0, target=tabs.btn_primary)

            with patch.object(tabs, '_restore_window_focus') as restore_mock:
                tabs._on_foreground_pid_changed(99999)
                self._app.ProcessPendingEvents()
                restore_mock.assert_not_called()

            # Deferred reclaim restores focus when EDLaunch.exe holds foreground
            with patch('elite_access.launcher_tabs._get_foreground_pid', return_value=51648), \
                 patch.object(tabs, '_restore_window_focus', return_value=True) as restore_mock:
                tabs._on_foreground_pid_changed(51648)
                self._app.ProcessPendingEvents()
                restore_mock.assert_called_once_with(tabs.btn_primary)

            # When EDLaunch.exe is momentarily busy (restore returns False), schedules bounded CallLater retry
            with patch('elite_access.launcher_tabs._get_foreground_pid', return_value=51648), \
                 patch.object(tabs, '_restore_window_focus', return_value=False) as restore_mock, \
                 patch('elite_access.launcher_focus_guard.wx.CallLater') as later_mock:
                tabs._reclaim_focus_deferred(retries_left=3)
                restore_mock.assert_called_once_with(tabs.btn_primary)
                later_mock.assert_called_once_with(250, tabs._focus_guard.reclaim_focus_deferred, 2)
                tabs._focus_guard.reclaim_pending = False

            # During select_version/open_settings (needs_launcher_input=True), guard does NOT fight mid-click
            tabs._focus_guard.action_needs_launcher_input = True
            with patch('elite_access.launcher_tabs._get_foreground_pid', return_value=51648), \
                 patch.object(tabs, '_restore_window_focus') as restore_mock:
                tabs._on_foreground_pid_changed(51648)
                self._app.ProcessPendingEvents()
                restore_mock.assert_not_called()
            tabs._focus_guard.action_needs_launcher_input = False

            # Once game is running, focus guard immediately disarms and unhooks
            fake_proxy.is_game_running.return_value = True
            with patch.object(tabs._fg_hook, 'stop') as stop_mock, \
                 patch.object(tabs, '_restore_window_focus') as restore_mock:
                tabs._on_foreground_pid_changed(51648)
                self._app.ProcessPendingEvents()
                restore_mock.assert_not_called()
                stop_mock.assert_called_once()
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_event_driven_state_sync_instant_versions_and_play_focus(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)

            # 1. Monitor absent callback sets not_running and enables unified open_steam gate
            tabs._handle_monitor_absent()
            self.assertEqual(tabs._state.page, 'not_running')
            self.assertEqual(tabs._primary_gate_mode, 'open_steam')
            self.assertTrue(tabs.btn_primary.IsEnabled())

            # 2. Monitor state with Client.log versions populates combobox immediately (ZERO UIA fetch_versions)
            front_no_uia_versions = LauncherUiState(
                page='front',
                selected_product='Elite Dangerous: Horizons (FORC-FDEV-DO-38-IN-40)',
                primary_button=LauncherPrimaryButton(label='play', enabled=True, visible=True),
            )
            log_snap = ClientLogSnapshot(
                last_action='AvailableProjects',
                available_projects_count=2,
                versions=('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons', 'Legacy Horizons'),
                has_unknown_sku=False,
            )
            tabs.expect_launcher_ready_focus()
            with patch.object(tabs, '_fetch_versions_fallback_async') as fallback_mock, \
                 patch.object(tabs, '_restore_window_focus') as focus_mock:
                tabs._handle_monitor_state(front_no_uia_versions, (51648, 777), log_snap)
                fallback_mock.assert_not_called()
                self.assertEqual(tabs.choice_version.GetCount(), 3)
                self.assertEqual(tabs.choice_version.GetSelection(), 1)
                focus_mock.assert_called_once_with(tabs.btn_primary)

                # Subsequent update for same launcher does NOT yank focus back to Play
                focus_mock.reset_mock()
                tabs._handle_monitor_state(front_no_uia_versions, (51648, 777), log_snap)
                focus_mock.assert_not_called()

            # 3. Unknown SKU triggers one-time UIA fallback and waits until versions arrive before Play focus
            unknown_snap = ClientLogSnapshot(
                last_action='AvailableProjects',
                versions=('Elite Dangerous: Odyssey',),
                has_unknown_sku=True,
            )
            tabs.expect_launcher_ready_focus()
            with patch.object(tabs, '_fetch_versions_fallback_async') as fallback_mock:
                tabs._handle_monitor_state(front_no_uia_versions, (51648, 999), unknown_snap)
                fallback_mock.assert_called_once()

            # 4. Switching to Launcher Settings tab auto-loads settings; leaving returns launcher to front
            tabs.SETTINGS_OPEN_DEBOUNCE_MS = 0
            with patch.object(tabs, '_load_settings_async') as load_settings_mock:
                tabs.on_tab_selected(tabs.settings_page_index)
                load_settings_mock.assert_called_once_with((51648, 999))
            tabs._edlaunch_on_settings = True
            with patch.object(tabs, '_return_front_async') as return_mock:
                tabs.on_tab_selected(tabs.controls_page_index)
                return_mock.assert_called_once_with()

            # 5. Moving choice_version via arrow keys NEVER touches EDLaunch.exe; switch runs only on Play/Update/Validate
            tabs._apply_state(
                parse_launcher_state(SAMPLE_FRONT_PAYLOAD),
                versions=('ELITE DANGEROUS: ODYSSEY', 'ELITE DANGEROUS: HORIZONS', 'LEGACY HORIZONS'),
            )
            fake_proxy.select_version.reset_mock()
            fake_proxy.play_current.reset_mock()
            tabs.choice_version.SetSelection(1)
            tabs._on_version_choice_changed(wx.CommandEvent(wx.wxEVT_CHOICE))
            self.assertEqual(tabs._selected_version_override, 'ELITE DANGEROUS: HORIZONS')
            fake_proxy.select_version.assert_not_called()

            # Background monitor state refresh preserves user's local combobox selection
            tabs._apply_state(parse_launcher_state(SAMPLE_FRONT_PAYLOAD), update_feedback=False)
            self.assertEqual(tabs.choice_version.GetSelection(), 1)

            # Pressing Play executes select_version(chosen) followed by play_current()
            fake_proxy.select_version.return_value = {'selected': True, 'enabled': True}
            captured_tasks = []
            with patch.object(tabs, '_run_async', side_effect=lambda _lbl, fn, _done, **_kw: captured_tasks.append(fn)):
                tabs._on_play_primary(wx.CommandEvent(wx.wxEVT_BUTTON))
            self.assertEqual(len(captured_tasks), 1)
            captured_tasks[0]()
            fake_proxy.select_version.assert_called_once_with('ELITE DANGEROUS: HORIZONS')
            fake_proxy.play_current.assert_called_once_with()

            # When selection already matches launcher product, Play skips select_version completely
            fake_proxy.select_version.reset_mock()
            fake_proxy.play_current.reset_mock()
            captured_tasks.clear()
            tabs.choice_version.SetSelection(0)
            tabs._on_version_choice_changed(wx.CommandEvent(wx.wxEVT_CHOICE))
            self.assertIsNone(tabs._selected_version_override)
            with patch.object(tabs, '_run_async', side_effect=lambda _lbl, fn, _done, **_kw: captured_tasks.append(fn)):
                tabs._on_play_primary(wx.CommandEvent(wx.wxEVT_BUTTON))
            captured_tasks[0]()
            fake_proxy.select_version.assert_not_called()
            fake_proxy.play_current.assert_called_once_with()
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_revisiting_settings_tab_reloads_and_guards_unready_states(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            ident = (4242, 777)
            tabs._launcher_identity = ident

            # Guard: initializing / steam_confirm / login_required must NOT open settings
            for blocked_state in (
                LauncherUiState(page='initializing'),
                LauncherUiState(page='steam_confirm', login_required=True),
                LauncherUiState(page='login_required', login_required=True),
            ):
                tabs._apply_state(blocked_state, update_feedback=False)
                with patch.object(tabs, '_load_settings_async') as load_mock:
                    tabs.on_tab_selected(tabs.settings_page_index)
                    load_mock.assert_not_called()

            # Ready on front: 1st visit loads settings -> leave resets _settings_loaded_for -> 2nd visit reloads
            tabs.SETTINGS_OPEN_DEBOUNCE_MS = 0
            tabs._apply_state(parse_launcher_state(SAMPLE_FRONT_PAYLOAD), update_feedback=False)
            tabs._last_page_index = tabs.controls_page_index
            with patch.object(tabs, '_load_settings_async') as load_mock:
                tabs.on_tab_selected(tabs.settings_page_index)
                load_mock.assert_called_once_with(ident)
            tabs._settings_loaded_for = ident
            tabs._edlaunch_on_settings = True

            with patch.object(tabs, '_return_front_async', wraps=tabs._return_front_async) as ret_spy, \
                 patch.object(tabs, '_run_async'):
                tabs.on_tab_selected(tabs.controls_page_index)
                ret_spy.assert_called_once()
            self.assertIsNone(tabs._settings_loaded_for)

            # Second visit to Launcher Settings reloads settings cleanly
            with patch.object(tabs, '_load_settings_async') as load_mock:
                tabs.on_tab_selected(tabs.settings_page_index)
                load_mock.assert_called_once_with(ident)

            # Applying language invalidates _settings_loaded_for upon completion
            tabs._settings_loaded_for = ident
            captured_done = []
            with patch.object(tabs, '_run_async', side_effect=lambda _l, _fn, done, **_kw: captured_done.append(done)):
                tabs._on_apply_language(wx.CommandEvent(wx.wxEVT_BUTTON))
            self.assertEqual(len(captured_done), 1)
            captured_done[0]({'ok': True})
            self.assertIsNone(tabs._settings_loaded_for)
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_deferred_version_switch_waits_for_transient_disabled_primary_button(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            fake_proxy.select_version.return_value = {'selected': True, 'enabled': False}
            disabled_front = LauncherUiState(
                page='front',
                primary_button=LauncherPrimaryButton(label='PLAY', enabled=False, visible=True),
            )
            enabled_front = LauncherUiState(
                page='front',
                primary_button=LauncherPrimaryButton(label='SPIELEN', enabled=True, visible=True),
            )
            fake_proxy.read_state.side_effect = [disabled_front, disabled_front, enabled_front]
            fake_proxy.play_current.return_value = {'ok': True, 'label': 'SPIELEN'}

            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            tabs.POST_SWITCH_READY_POLL_S = 0.0
            tabs._apply_state(
                parse_launcher_state(SAMPLE_FRONT_PAYLOAD),
                versions=('ELITE DANGEROUS: ODYSSEY', 'ELITE DANGEROUS: HORIZONS'),
            )
            tabs.choice_version.SetSelection(1)

            captured_tasks = []
            with patch.object(tabs, '_run_async', side_effect=lambda _l, fn, _d, **_kw: captured_tasks.append(fn)):
                tabs._on_play_primary(wx.CommandEvent(wx.wxEVT_BUTTON))
            res = captured_tasks[0]()
            self.assertEqual(res, {'ok': True, 'label': 'SPIELEN'})
            fake_proxy.select_version.assert_called_once_with('ELITE DANGEROUS: HORIZONS')
            self.assertEqual(fake_proxy.read_state.call_count, 3)
            fake_proxy.play_current.assert_called_once_with()
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_maybe_focus_primary_when_ready_guards_against_closing_frame(self):
        frame = wx.Frame(None)
        nb = wx.Notebook(frame)
        fake_proxy = MagicMock(spec=LauncherUiaProxy)
        fake_proxy.is_game_running.return_value = False
        tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
        tabs._apply_state(parse_launcher_state(SAMPLE_FRONT_PAYLOAD), update_feedback=False)
        tabs.mark_closing()
        frame.Destroy()
        self._app.ProcessPendingEvents()
        # Must return silently without touching destroyed wx controls
        tabs._maybe_focus_primary_when_ready()

    def test_allowlisted_primary_action_labels_cover_frontier_locales_and_block_store_actions(self):
        for ok_label in (
            'PLAY', 'update', 'Install',
            'Spielen', 'Aktualisieren', 'Installieren',
            'Jouer', 'Mise à jour', 'Mettre à jour', 'Installer',
            'Jugar', 'Actualizar', 'Instalar',
            'Jogar', 'Atualizar',
            'Играть', 'Обновить', 'Установить',
        ):
            self.assertTrue(is_allowlisted_primary_action_label(ok_label), f'Expected allowlisted: {ok_label!r}')
        for blocked in ('', 'UPGRADE', 'BUY', 'PURCHASE', 'CANCEL', 'UNINSTALL', 'KAUFEN', 'ACHETER'):
            self.assertFalse(is_allowlisted_primary_action_label(blocked), f'Expected blocked: {blocked!r}')

    def test_client_log_cache_invalidates_when_file_size_grows_with_identical_mtime(self):
        launcher_dir = self.project / 'edlaunch'
        logs_dir = launcher_dir / 'Logs'
        logs_dir.mkdir(parents=True, exist_ok=True)
        launcher_exe = launcher_dir / 'EDLaunch.exe'
        launcher_exe.write_bytes(b'stub')
        log_file = logs_dir / 'Client.log'
        log_file.write_text(
            '20261207-123054: { "action" : "LogStarted", "date" : "20261207", "time" : "123054" } ;\n',
            encoding='utf-8',
        )
        orig_stat = log_file.stat()
        monitor = LauncherEventMonitor(
            MagicMock(spec=LauncherUiaProxy),
            on_state=lambda *_a: None,
            on_launcher_absent=lambda: None,
        )
        snap1 = monitor._read_log_for(str(launcher_exe))
        self.assertEqual(snap1.versions, ())

        # Append AvailableProjects while preserving exact mtime_ns (simulating Windows coarse timestamp tick)
        with log_file.open('a', encoding='utf-8') as fh:
            fh.write(
                '20261207-123102: { "action" : "AvailableProjects", "projects" : "[FORC-FDEV-DO-1000, FORC-FDEV-DO-38-IN-40]" } ;\n',
            )
        os.utime(log_file, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

        snap2 = monitor._read_log_for(str(launcher_exe))
        self.assertEqual(snap2.versions, ('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons'))

    def test_toggle_option_reverts_checkbox_when_busy_or_closing(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            tabs._apply_state(parse_launcher_state(SAMPLE_FRONT_PAYLOAD), update_feedback=False)
            cb = tabs._option_checkboxes['PART_CacheCheckCB']
            self.assertFalse(cb.GetValue())

            # Simulate user clicking checkbox while an async launcher operation is already in flight
            tabs._busy = True
            cb.SetValue(True)
            tabs._on_toggle_option('PART_CacheCheckCB', wx.CommandEvent(wx.wxEVT_CHECKBOX))
            self.assertFalse(cb.GetValue())
            fake_proxy.toggle_option.assert_not_called()
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_play_primary_skips_play_current_if_closed_during_version_switch(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            tabs.POST_SWITCH_READY_POLL_S = 0.0
            tabs._apply_state(
                parse_launcher_state(SAMPLE_FRONT_PAYLOAD),
                versions=('ELITE DANGEROUS: ODYSSEY', 'ELITE DANGEROUS: HORIZONS'),
            )
            tabs.choice_version.SetSelection(1)

            def _select_and_close(_ver: str) -> dict:
                tabs._closing = True
                return {'selected': True, 'enabled': False}

            fake_proxy.select_version.side_effect = _select_and_close
            captured_tasks = []
            with patch.object(tabs, '_run_async', side_effect=lambda _l, fn, _d, **_kw: captured_tasks.append(fn)):
                tabs._on_play_primary(wx.CommandEvent(wx.wxEVT_BUTTON))
            result = captured_tasks[0]()
            self.assertEqual(result, {})
            fake_proxy.select_version.assert_called_once_with('ELITE DANGEROUS: HORIZONS')
            fake_proxy.play_current.assert_not_called()
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_non_versions_states_never_overwrite_choice_version(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            ident = (51648, 888)
            log_snap = ClientLogSnapshot(
                last_action='AvailableProjects',
                versions=('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons', 'Legacy Horizons'),
                has_unknown_sku=False,
            )
            front = LauncherUiState(
                page='front',
                selected_product='Elite Dangerous: Odyssey',
                primary_button=LauncherPrimaryButton(label='PLAY', enabled=True, visible=True),
            )
            tabs._handle_monitor_state(front, ident, log_snap)
            self.assertEqual(
                tabs._versions,
                ('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons', 'Legacy Horizons'),
            )

            # Settings/Manage/initializing snapshots with non-version UI text must NOT corrupt choice_version
            unknown_snap = ClientLogSnapshot(has_unknown_sku=True)
            for page in ('settings', 'manage', 'initializing', 'login_required', 'steam_confirm'):
                bad_state = LauncherUiState(
                    page=page,
                    versions=('Options', 'Language', 'Enable Cache Check'),
                )
                tabs._handle_monitor_state(bad_state, ident, unknown_snap)
                self.assertEqual(
                    tabs._versions,
                    ('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons', 'Legacy Horizons'),
                )
                self.assertEqual(tabs.choice_version.GetCount(), 3)

            # Genuine versions page snapshot DOES update choice_version
            ver_state = LauncherUiState(
                page='versions',
                versions=('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons'),
            )
            tabs._handle_monitor_state(ver_state, ident, unknown_snap)
            self.assertEqual(tabs._versions, ('Elite Dangerous: Odyssey', 'Elite Dangerous: Horizons'))
            self.assertEqual(tabs.choice_version.GetCount(), 2)
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_ctrl_tab_debounce_and_busy_reconciliation_prevents_stranded_settings(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            ident = (51648, 700)
            tabs._launcher_identity = ident
            tabs._apply_state(parse_launcher_state(SAMPLE_FRONT_PAYLOAD), update_feedback=False)

            # 1. Rapid Ctrl+Tab past Launcher Settings cancels debounce timer before opening EDLaunch settings
            fake_timer = MagicMock()
            with patch('elite_access.launcher_tabs.wx.CallLater', return_value=fake_timer) as later_mock, \
                 patch.object(tabs, '_load_settings_async') as load_mock, \
                 patch.object(tabs, '_return_front_async') as return_mock:
                nb.SetSelection(tabs.settings_page_index)
                tabs.on_tab_selected(tabs.settings_page_index)
                later_mock.assert_called_once_with(
                    tabs.SETTINGS_OPEN_DEBOUNCE_MS,
                    tabs._on_settings_debounce_fire,
                    ident,
                )
                load_mock.assert_not_called()

                nb.SetSelection(tabs.news_page_index)
                tabs.on_tab_selected(tabs.news_page_index)
                fake_timer.Stop.assert_called_once()
                load_mock.assert_not_called()
                return_mock.assert_not_called()

            # 2. Staying on Launcher Settings when debounce fires loads settings cleanly
            nb.SetSelection(tabs.settings_page_index)
            with patch.object(tabs, '_load_settings_async') as load_mock:
                tabs._on_settings_debounce_fire(ident)
                load_mock.assert_called_once_with(ident)

            # 3. Leaving Settings while _load_settings_async is in flight reconciles to front in _finish_async
            tabs._busy = True
            nb.SetSelection(tabs.controls_page_index)
            tabs.on_tab_selected(tabs.controls_page_index)  # Dropped while busy
            with patch.object(tabs, '_return_front_async') as return_mock, \
                 patch.object(tabs, '_restore_window_focus'), \
                 patch.object(tabs, 'arm_focus_guard'):
                def _settings_done(_pair):
                    tabs._settings_loaded_for = ident
                    tabs._edlaunch_on_settings = True
                tabs._finish_async(((), ()), None, _settings_done, None, None, True, False)
                return_mock.assert_called_once_with()

            # 4. Entering Settings while _return_front_async is in flight reconciles to settings in _finish_async
            tabs._busy = True
            tabs._settings_loaded_for = None
            tabs._edlaunch_on_settings = True
            nb.SetSelection(tabs.settings_page_index)
            tabs.on_tab_selected(tabs.settings_page_index)  # Dropped while busy
            with patch.object(tabs, '_load_settings_async') as load_mock, \
                 patch.object(tabs, '_restore_window_focus'), \
                 patch.object(tabs, 'arm_focus_guard'):
                def _front_done(_res):
                    tabs._edlaunch_on_settings = False
                tabs._finish_async({'ok': True}, None, _front_done, None, None, True, False)
                load_mock.assert_called_once_with(ident)
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_live_language_switch_updates_default_feedback_labels(self):
        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            with i18n.use_language('ko'):
                tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
                self.assertEqual(tabs.lbl_feedback.GetLabel(), '이벤트 기반 동기화 활성')
                self.assertIn('자동 로드', tabs.lbl_settings_feedback.GetLabel())

            with i18n.use_language('en'):
                tabs.refresh_language()
                self.assertEqual(tabs.lbl_feedback.GetLabel(), 'Event-driven sync active')
                self.assertIn('Settings load automatically', tabs.lbl_settings_feedback.GetLabel())

            # Custom action feedback is preserved across language switches
            tabs._set_feedback('Custom action status')
            with i18n.use_language('ko'):
                tabs.refresh_language()
                self.assertEqual(tabs.lbl_feedback.GetLabel(), 'Custom action status')
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_unmatched_selected_product_and_closing_maintenance_guards(self):
        versions = ('ELITE DANGEROUS: ODYSSEY', 'ELITE DANGEROUS: HORIZONS')
        self.assertEqual(match_selected_version_index('', versions, default_index=wx.NOT_FOUND), wx.NOT_FOUND)
        self.assertEqual(match_selected_version_index('Unknown', versions, default_index=wx.NOT_FOUND), wx.NOT_FOUND)

        frame = wx.Frame(None)
        try:
            nb = wx.Notebook(frame)
            fake_proxy = MagicMock(spec=LauncherUiaProxy)
            fake_proxy.is_game_running.return_value = False
            tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
            tabs._apply_state(
                LauncherUiState(
                    page='front',
                    selected_product='',
                    primary_button=LauncherPrimaryButton(label='PLAY', enabled=True, visible=True),
                ),
                versions=versions,
            )
            tabs.choice_version.SetSelection(0)
            # Empty/unrecognized selected_product must NOT assume index 0 is already selected
            self.assertEqual(tabs._version_needing_switch(), 'ELITE DANGEROUS: ODYSSEY')

            # Maintenance actions skip check_for_updates / validate_files if closed mid-switch
            for handler, proxy_method in (
                (tabs._on_check_updates, fake_proxy.check_for_updates),
                (tabs._on_validate_files, fake_proxy.validate_files),
            ):
                tabs._closing = False
                fake_proxy.select_version.reset_mock()
                proxy_method.reset_mock()

                def _close_on_select(_ver: str) -> dict:
                    tabs._closing = True
                    return {'selected': True}

                fake_proxy.select_version.side_effect = _close_on_select
                captured = []
                with patch.object(tabs, '_run_async', side_effect=lambda _l, fn, _d, **_kw: captured.append(fn)):
                    handler(wx.CommandEvent(wx.wxEVT_BUTTON))
                self.assertEqual(captured[0](), {})
                fake_proxy.select_version.assert_called_once_with('ELITE DANGEROUS: ODYSSEY')
                proxy_method.assert_not_called()
        finally:
            tabs.mark_closing()
            frame.Destroy()
            self._app.ProcessPendingEvents()

    def test_manage_page_after_maintenance_keeps_primary_play_actionable_and_reconciles_ko_and_en(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), i18n.use_language(lang):
                frame = wx.Frame(None)
                try:
                    nb = wx.Notebook(frame)
                    fake_proxy = MagicMock(spec=LauncherUiaProxy)
                    fake_proxy.is_game_running.return_value = False
                    fake_proxy.check_for_updates.return_value = {'ok': True, 'returned_front': False}
                    fake_proxy.validate_files.return_value = {'ok': True, 'returned_front': False}
                    fake_proxy.play_current.return_value = {'ok': True, 'label': 'PLAY'}
                    tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
                    ident = (51648, 1001)
                    tabs._launcher_identity = ident
                    nb.SetSelection(tabs.controls_page_index)
                    tabs._apply_state(parse_launcher_state(SAMPLE_FRONT_PAYLOAD), update_feedback=False)

                    manage_idle = LauncherUiState(
                        page='manage',
                        selected_product='ELITE DANGEROUS: ODYSSEY',
                        primary_button=LauncherPrimaryButton(label='', enabled=False, visible=False),
                    )
                    for handler, proxy_method in (
                        (tabs._on_check_updates, fake_proxy.check_for_updates),
                        (tabs._on_validate_files, fake_proxy.validate_files),
                    ):
                        proxy_method.reset_mock()
                        captured: list[tuple] = []
                        with patch.object(
                            tabs,
                            '_run_async',
                            side_effect=lambda _l, fn, done, **_kw: captured.append((fn, done)),
                        ):
                            handler(wx.CommandEvent(wx.wxEVT_BUTTON))
                        self.assertEqual(len(captured), 1)
                        res = captured[0][0]()
                        proxy_method.assert_called_once_with()

                        # EDLaunch stayed on manage with empty hidden primary_button
                        tabs._apply_state(manage_idle, update_feedback=False)
                        self.assertEqual(tabs._primary_gate_mode, 'play')
                        self.assertTrue(tabs.btn_primary.IsEnabled())
                        self.assertEqual(_extract_mnemonic(tabs.btn_primary.GetLabel()), 'P')
                        self._assert_unique_mnemonics(
                            [
                                tabs.btn_primary,
                                tabs.btn_check_updates,
                                tabs.btn_validate,
                                tabs.btn_focus_login,
                            ],
                            f'manage-{lang}',
                        )

                        # Finishing maintenance on manage reconciles back to front once
                        with patch.object(tabs, '_return_front_async') as return_mock, \
                             patch.object(tabs, '_restore_window_focus'), \
                             patch.object(tabs, 'arm_focus_guard'):
                            tabs._finish_async(res, None, captured[0][1], None, None, True, True)
                            return_mock.assert_called_once_with()

                    # Clicking Play while on manage dispatches play_current(), clears manage/settings flags,
                    # skips _return_front_async and focus guard re-arm, and preserves Play confirmation feedback
                    fake_proxy.play_current.reset_mock()
                    tabs._apply_state(manage_idle, update_feedback=False)
                    self.assertTrue(tabs._edlaunch_on_manage)
                    play_calls: list[tuple] = []
                    with patch.object(
                        tabs,
                        '_run_async',
                        side_effect=lambda _l, fn, done, **kw: play_calls.append((fn, done, kw)),
                    ):
                        tabs._on_primary_gate(wx.CommandEvent(wx.wxEVT_BUTTON))
                    self.assertEqual(len(play_calls), 1)
                    play_fn, play_done, play_kw = play_calls[0]
                    self.assertFalse(play_kw.get('guard_focus', True))
                    play_res = play_fn()
                    fake_proxy.play_current.assert_called_once_with()
                    with patch.object(tabs, '_return_front_async') as return_mock, \
                         patch.object(tabs, 'arm_focus_guard') as guard_mock, \
                         patch.object(tabs, '_restore_window_focus') as restore_mock:
                        tabs._finish_async(play_res, None, play_done, None, None, play_kw.get('guard_focus', True), True)
                        return_mock.assert_not_called()
                        guard_mock.assert_not_called()
                        restore_mock.assert_not_called()
                    self.assertFalse(tabs._edlaunch_on_manage)
                    self.assertFalse(tabs._edlaunch_on_settings)
                    expected_play_msg = '요청 완료: PLAY' if lang == 'ko' else 'Requested: PLAY'
                    self.assertIn(expected_play_msg, tabs.lbl_feedback.GetLabel())

                    # Active download/validation text on manage disables Play until cleared
                    manage_downloading = LauncherUiState(
                        page='manage',
                        download_text='Validating files... 42%',
                        primary_button=LauncherPrimaryButton(label='', enabled=False, visible=False),
                    )
                    tabs._apply_state(manage_downloading, update_feedback=False)
                    self.assertEqual(tabs._primary_gate_mode, 'preparing')
                    self.assertFalse(tabs.btn_primary.IsEnabled())
                    self.assertEqual(_extract_mnemonic(tabs.btn_primary.GetLabel()), 'P')

                    # Non-allowlisted offscreen primary label on manage remains blocked
                    manage_upgrade = LauncherUiState(
                        page='manage',
                        primary_button=LauncherPrimaryButton(label='UPGRADE', enabled=False, visible=False),
                    )
                    tabs._apply_state(manage_upgrade, update_feedback=False)
                    self.assertEqual(tabs._primary_gate_mode, 'unsupported_action')
                    self.assertFalse(tabs.btn_primary.IsEnabled())

                    # Re-entering Elite Launcher tab while on idle manage triggers _return_front_async
                    tabs._apply_state(manage_idle, update_feedback=False)
                    with patch.object(tabs, '_return_front_async') as return_mock:
                        tabs.on_tab_selected(tabs.controls_page_index)
                        return_mock.assert_called_once_with()

                    # When helper already returned to front, maintenance finish skips redundant return_to_front
                    tabs._apply_state(manage_idle, update_feedback=False)
                    captured_done = []
                    with patch.object(
                        tabs,
                        '_run_async',
                        side_effect=lambda _l, _fn, done, **_kw: captured_done.append(done),
                    ):
                        tabs._on_check_updates(wx.CommandEvent(wx.wxEVT_BUTTON))
                    with patch.object(tabs, '_return_front_async') as return_mock, \
                         patch.object(tabs, '_restore_window_focus'), \
                         patch.object(tabs, 'arm_focus_guard'):
                        tabs._finish_async(
                            {'ok': True, 'returned_front': True},
                            None,
                            captured_done[0],
                            None,
                            None,
                            True,
                            True,
                        )
                        return_mock.assert_not_called()
                finally:
                    tabs.mark_closing()
                    frame.Destroy()
                    self._app.ProcessPendingEvents()

    def test_busy_play_and_maintenance_clicks_preserve_version_override_and_notify_ko_and_en(self):
        for lang in ('ko', 'en'):
            with self.subTest(lang=lang), i18n.use_language(lang):
                frame = wx.Frame(None)
                try:
                    nb = wx.Notebook(frame)
                    fake_proxy = MagicMock(spec=LauncherUiaProxy)
                    fake_proxy.is_game_running.return_value = False
                    tabs = EliteLauncherTabs(nb, self.project, proxy=fake_proxy, auto_sync=False)
                    front = parse_launcher_state(SAMPLE_FRONT_PAYLOAD)
                    tabs._apply_state(front, update_feedback=False)

                    # User chooses a different version locally before a background sync runs
                    tabs.choice_version.SetSelection(1)
                    tabs._on_version_choice_changed(wx.CommandEvent(wx.wxEVT_CHOICE))
                    self.assertEqual(tabs._selected_version_override, 'ELITE DANGEROUS: HORIZONS')

                    # Simulate background disable_controls=False UIA sync (_return_front_async) in flight
                    tabs._busy = True
                    expected_busy = '동기화가 진행 중' if lang == 'ko' else 'sync is in progress'
                    for handler in (tabs._on_play_primary, tabs._on_check_updates, tabs._on_validate_files):
                        tabs._set_feedback('')
                        with patch.object(tabs, '_run_async') as run_mock:
                            handler(wx.CommandEvent(wx.wxEVT_BUTTON))
                            run_mock.assert_not_called()
                        self.assertEqual(tabs._selected_version_override, 'ELITE DANGEROUS: HORIZONS')
                        self.assertIn(expected_busy, tabs.lbl_feedback.GetLabel())

                    fake_proxy.select_version.assert_not_called()
                    fake_proxy.play_current.assert_not_called()
                    fake_proxy.check_for_updates.assert_not_called()
                    fake_proxy.validate_files.assert_not_called()

                    # Once background sync settles, incoming front snapshot preserves chosen version
                    tabs._busy = False
                    tabs._apply_state(front, update_feedback=False)
                    self.assertEqual(tabs.choice_version.GetSelection(), 1)
                    self.assertEqual(tabs._selected_version_override, 'ELITE DANGEROUS: HORIZONS')

                    # Closing guard also preserves state without launching async work
                    tabs._closing = True
                    with patch.object(tabs, '_run_async') as run_mock:
                        tabs._on_play_primary(wx.CommandEvent(wx.wxEVT_BUTTON))
                        tabs._on_check_updates(wx.CommandEvent(wx.wxEVT_BUTTON))
                        tabs._on_validate_files(wx.CommandEvent(wx.wxEVT_BUTTON))
                        run_mock.assert_not_called()
                    self.assertEqual(tabs._selected_version_override, 'ELITE DANGEROUS: HORIZONS')
                finally:
                    tabs.mark_closing()
                    frame.Destroy()
                    self._app.ProcessPendingEvents()


if __name__ == '__main__':
    unittest.main()
