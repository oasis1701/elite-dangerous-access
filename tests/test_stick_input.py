"""The mod does not steer while the pilot moves a stick or a controller."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from elite_access.compass_align_assist import CompassAlignAssist
from elite_access.runtime.assists import AssistsMixin
from elite_access.dashboard_input import DashboardKeyGate
from elite_access.launcher_settings import LauncherSettings, load_launcher_settings, save_launcher_settings
from elite_access.stick_input import SEARCH_AGAIN_S, Axis, SteeringSticks, StickKeys, device_ids, steering_axes, stick_keys

BINDS = b'''<?xml version="1.0" encoding="UTF-8" ?>
<Root PresetName="Mine" MajorVersion="4" MinorVersion="2">
 <YawAxisRaw><Binding Device="231D0201" Key="Joy_RZAxis" /><Inverted Value="1" /><Deadzone Value="0.00000000" /></YawAxisRaw>
 <YawAxis_Landing><Binding Device="{NoDevice}" Key="" /><Deadzone Value="0.0" /></YawAxis_Landing>
 <RollAxisRaw><Binding Device="231D0201" Key="Joy_XAxis" /><Deadzone Value="0.20000000" /></RollAxisRaw>
 <PitchAxisRaw><Binding Device="GamePad" Key="Pad_LStickY" /><Deadzone Value="0.0" /></PitchAxisRaw>
 <ThrottleAxis><Binding Device="231D0201" Key="Joy_ZAxis" /></ThrottleAxis>
</Root>'''
MAPPINGS = b'''<Root><T16000M><PID>B10A</PID><VID>044F</VID></T16000M>
<T-Rudder><PID>B679</PID><VID>044F</VID><Alternative><PID>b687</PID><VID>044f</VID></Alternative></T-Rudder></Root>'''
REST = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0)  # the throttle lever rests at its end


class _Devices:
    def __init__(self, sticks=None, pads=None):
        self.connected, self.positions, self.thumbs, self.searches = sticks or {}, {}, pads or {}, 0

    def sticks(self):
        self.searches += 1
        return dict(self.connected)

    def pads(self):
        return list(self.thumbs)

    def stick(self, slot):
        return self.positions.get(slot, REST) if slot in self.connected else None

    def pad(self, slot):
        return self.thumbs.get(slot)


class _Buttons:
    def __init__(self):
        self.connected, self.held = {0: (0x231D, 0x0201)}, 0

    def sticks(self):
        return dict(self.connected)

    def buttons(self, slot):
        return self.held if slot in self.connected else None


class StickKeyTests(unittest.TestCase):
    """Buttons of a stick that do what a Left Alt key of the mod does."""

    def setUp(self):
        self.devices, self.pressed, self.now = _Buttons(), [], 0.0
        self.keys = StickKeys({'231D0201:4': 't', '231D0201:7': 'r'}, self.pressed.append, open_devices=lambda: self.devices, clock=lambda: self.now)
        self.keys.look()

    def hold(self, *buttons):
        self.devices.held = sum(1 << b - 1 for b in buttons)
        self.keys.look()
        return ''.join(self.pressed)

    def test_a_press_counts_once_however_long_it_is_held(self):
        self.assertEqual(self.hold(4), 't')
        self.assertEqual(self.hold(4), 't')
        self.assertEqual(self.hold(), 't')
        self.assertEqual(self.hold(4), 'tt')

    def test_other_buttons_do_nothing_and_do_not_get_in_the_way(self):
        self.assertEqual(self.hold(1, 2), '')  # the trigger
        self.assertEqual(self.hold(1, 2, 4), 't')
        self.assertEqual(self.hold(1, 4, 7), 'tr')

    def test_a_button_held_at_the_start_does_not_count(self):
        self.devices.held, pressed = 1 << 3, []
        keys = StickKeys({'231D0201:4': 't'}, pressed.append, open_devices=lambda: self.devices)
        keys.look()
        keys.look()
        self.assertEqual(pressed, [])

    def test_a_stick_that_was_unplugged_is_found_again(self):
        stick = self.devices.connected.pop(0)
        self.keys.look()
        self.devices.connected[3] = stick
        self.assertEqual(self.hold(4), '')
        self.now = SEARCH_AGAIN_S
        self.hold()
        self.assertEqual(self.hold(4), 't')

    def test_the_thread_starts_and_ends(self):
        keys = StickKeys({'231D0201:4': 't'}, self.pressed.append, open_devices=lambda: self.devices)
        keys.start()
        keys.close()
        self.assertFalse(keys._thread.is_alive())

    def test_only_a_sensible_setting_is_taken(self):
        self.assertEqual(stick_keys({'231d0201:4': 'T', '231D0201:33': 'r', '231D0201:0': 'r', 'x:1': 'r', '231D0201:5': 'tt', '231D0201:6': 4}), {'231D0201:4': 't'})
        for nonsense in (None, [], 'x', {}):
            self.assertEqual(stick_keys(nonsense), {})
        with TemporaryDirectory() as folder:
            save_launcher_settings(Path(folder), LauncherSettings(stick_keys={'231D0201:4': 't'}))
            self.assertEqual(load_launcher_settings(Path(folder)).stick_keys, {'231D0201:4': 't'})

    def test_it_does_the_same_as_the_key_and_keeps_quiet_where_the_key_does(self):
        gate = DashboardKeyGate()
        self.assertTrue(gate.press_mod_key('t'))
        self.assertEqual(gate.commands.get_nowait(), 'hud:combat_status')
        self.assertFalse(gate.press_mod_key('z'))  # no key of the mod
        for blocked in ({'in_game_blocked': True}, {'text_input_blocked': True}):
            gate = DashboardKeyGate()
            gate.configure(**blocked)
            self.assertFalse(gate.press_mod_key('t'))

    def test_the_worker_listens_only_while_the_game_is_in_front(self):
        gate, front = DashboardKeyGate(), [False]
        worker = SimpleNamespace(_stick_key_settings={'231D0201:4': 't'}, dashboard_gate=gate, _is_game_foreground=lambda: front[0], stick_keys=None)
        with patch('elite_access.runtime.assists.StickKeys') as keys:
            AssistsMixin._start_stick_keys(worker)
            press = keys.call_args.args[1]
        press('t')
        self.assertTrue(gate.commands.empty())
        front[0] = True
        press('t')
        self.assertEqual(gate.commands.get_nowait(), 'hud:combat_status')


class StickInputTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_000_000_000
        self.devices = _Devices({2: (0x231D, 0x0201), 0: (0x1111, 0x2222)})

    def _sticks(self, axes=None):
        return SteeringSticks(
            steering_axes(BINDS) if axes is None else axes, MAPPINGS, devices=self.devices, clock_ns=lambda: self.now)

    def test_only_the_axes_that_turn_the_ship_are_taken(self):
        self.assertEqual(steering_axes(BINDS), (
            Axis('231D0201', 'Joy_RZAxis'), Axis('GamePad', 'Pad_LStickY'), Axis('231D0201', 'Joy_XAxis', 0.2)))

    def test_names_become_devices(self):
        self.assertEqual(device_ids('231D0201', None), {(0x231D, 0x0201)})
        self.assertEqual(device_ids('T16000M', MAPPINGS), {(0x044F, 0xB10A)})
        self.assertEqual(device_ids('T-Rudder', MAPPINGS), {(0x044F, 0xB679), (0x044F, 0xB687)})
        self.assertEqual(device_ids('Unheard Of', MAPPINGS), frozenset())

    def test_steering_counts_and_the_throttle_or_another_stick_do_not(self):
        sticks = self._sticks()
        self.assertEqual(sticks.state(), (False, 0))
        self.devices.positions[0] = (1.0, 1.0, 1.0, 1.0, 0.0, 0.0)  # a stick that the game does not use to steer
        self.assertFalse(sticks.state()[0])
        self.devices.positions[2] = (0.15, 0.0, -1.0, 0.05, 0.0, 0.0)  # within the dead zones
        self.assertFalse(sticks.state()[0])
        self.devices.positions[2] = (0.0, 0.0, 1.0, -0.3, 0.0, 0.0)  # the twist
        self.assertEqual(sticks.state(), (True, self.now))
        let_go = self.now
        self.now += 50_000_000
        self.devices.positions[2] = REST
        self.assertEqual(sticks.state(), (False, let_go))

    def test_a_controller_is_noticed(self):
        self.devices.thumbs[1] = (0.0, 0.9, 0.0, 0.0)
        self.assertTrue(self._sticks().state()[0])
        self.devices.thumbs[1] = (0.9, 0.2, 0.9, 0.9)  # up and down is the only bound direction, and it rests
        self.assertFalse(self._sticks().state()[0])

    def test_a_stick_plugged_in_later_is_found(self):
        self.devices.connected.clear()
        sticks = self._sticks([Axis('T16000M', 'Joy_YAxis')])
        self.assertFalse(sticks.state()[0])
        self.devices.connected[3], self.devices.positions[3] = (0x044F, 0xB10A), (0.0, -1.0, 0, 0, 0, 0)
        self.now += 5_000_000_000
        self.assertFalse(sticks.state()[0])
        self.assertEqual(self.devices.searches, 1)
        self.now += 6_000_000_000
        self.assertTrue(sticks.state()[0])
        del self.devices.connected[3]  # pulled out again
        self.assertFalse(sticks.state()[0])

    def test_trouble_with_the_devices_leaves_the_keyboard(self):
        def broken():
            raise OSError('no joystick functions')
        sticks = SteeringSticks(steering_axes(BINDS), open_devices=broken, clock_ns=lambda: self.now)
        self.assertEqual(sticks.state(), (False, 0))
        for bindings in (None, {}, {'presets': ['Gone'], 'files': []}):
            self.assertEqual(SteeringSticks.from_bindings(bindings, None).state(), (False, 0))

    def test_the_help_waits_for_the_stick(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'Mine.4.2.binds'
            path.write_bytes(BINDS)
            worker = AssistsMixin()
            worker.bindings = {'presets': ['Other', 'Mine', 'Other', 'Other'], 'files': [{'path': str(path), 'preset': 'Mine'}]}
            worker.install = {'executable': str(Path(folder) / 'game.exe')}
            worker.input_observer = SimpleNamespace(gate=SimpleNamespace(
                clock_ns=lambda: self.now, human_input_state=lambda: (False, 0)))
            keys = []
            assist = CompassAlignAssist(key_sender=lambda key, *_a: keys.append(key) or True,
                                        human_input_probe=worker._steering_probe, clock_ns=lambda: self.now)
            assist._ensure_thread_locked = lambda: None
            assist.set_escape_vector_mode(True)
            snap = SimpleNamespace(active=True, in_front=True, off_axis_deg=40.0, azimuth_deg=40.0, elevation_deg=0.0)
            with patch('elite_access.stick_input.WindowsDevices', lambda: self.devices), \
                    patch.object(SteeringSticks.__init__, '__kwdefaults__',
                                 {**SteeringSticks.__init__.__kwdefaults__, 'open_devices': lambda: self.devices}):
                for position, pressed in ((-0.5, 0), (0.0, 0), (0.0, 1)):
                    self.devices.positions[2] = (0.0, 0.0, 1.0, position, 0.0, 0.0)
                    assist.update_compass(snap)
                    assist.step_once()
                    self.assertEqual(len(keys), pressed, position)
                    self.now += 150_000_000  # the help waits 0.22 seconds after the last movement
            self.assertIsInstance(worker._steering_sticks[1]._lock, type(threading.Lock()))


if __name__ == '__main__':
    unittest.main()
