"""What works in the SRV. The game calls the pilot landed there, although only the ship is."""
from __future__ import annotations

from dataclasses import replace
import inspect
import math
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.i18n import use_language
from elite_access.dashboard_input import DashboardKeyGate
from elite_access.runtime.dashboard_tactical_sync import DashboardTacticalSyncMixin
from elite_access.ui import UIProvider
from native.surroundings import SpaceObject
import test_beacon_switch
from test_beacon_switch import COMPASS, _Ship

TURRET = SpaceObject(('contact', 1), 'unknown', 240.0, (0.0, 0.0, 1.0), name='Defence Turret', is_target=True)
SHIP = SpaceObject(('contact', 2), 'ship', 90.0, (1.0, 0.0, 0.0), model='Sidewinder')


class _Driver(_Ship):
    """In the SRV, with everything as the game reports it there."""

    def __init__(self, *objects, vehicle='srv', **more):
        super().__init__(*objects, **{'context.vehicle': vehicle, 'vehicle.landed': True, 'vehicle.docked': False, **more})
        self.dashboard_gate = DashboardKeyGate()

    def keys(self):
        self._sync_object_keys()
        return self.dashboard_gate.status()['object_keys_active']


class ListAndBeaconTests(unittest.TestCase):
    def setUp(self):
        for cleanup in (use_language('en'), mock.patch('elite_access.runtime.beacon_switch.current_destination', test_beacon_switch.BeaconSwitchTests.find),
                        mock.patch('elite_access.runtime.beacon_line.current_destination', test_beacon_switch.BeaconSwitchTests.find)):
            cleanup.__enter__()
            self.addCleanup(cleanup.__exit__, None, None, None)

    def test_object_keys_work_in_the_srv(self):
        self.assertTrue(_Driver(SHIP).keys())
        self.assertFalse(_Driver(SHIP, vehicle='ship').keys())
        self.assertTrue(_Driver(SHIP, vehicle='on_foot').keys())

    def track(self, driver):
        driver._toggle_tracking(SHIP, (SHIP,))
        driver._refresh_flight_flags_cache()

    def test_tracking_survives_the_landed_flag_in_the_srv(self):
        driver = _Driver(SHIP)
        self.track(driver)
        self.assertEqual(driver.poll(), 'tracked')
        self.assertIsNotNone(driver._tracked_object)

    def test_tracking_still_ends_when_the_ship_lands(self):
        driver = _Driver(SHIP, vehicle='ship')
        self.track(driver)
        driver.poll()
        self.assertIsNone(driver._tracked_object)
        self.assertEqual(driver.spoken[-1][:16], 'Tracking stopped')

    def test_a_target_takes_the_beacon_in_the_srv(self):
        self.assertEqual(_Driver(TURRET).source(), 'radar_target')
        self.assertEqual(_Driver(TURRET, vehicle='ship').source(), 'compass')

    def test_beacon_line_and_switch_in_the_srv(self):
        driver = _Driver(TURRET)
        now = time.monotonic()
        for i in range(60):
            driver._latest_raw_compass_snap = driver._resolve_live_compass_snapshot(COMPASS)
            driver._latest_scoop_reference = (driver._latest_raw_compass_snap, now + i / 10)
            driver._poll_beacon_line(now + i / 10)
        self.assertEqual(driver.spoken, ['Beacon on target'])
        self.assertEqual(driver.press(), 'Beacon on destination, Mawson Dock')
        self.assertEqual(driver.press(), 'Beacon on target, Defence Turret')
        self.assertIn('until you take off', _Driver(TURRET, vehicle='ship').press())

    def test_no_combat_tones_in_the_srv(self):
        driver = _Driver(TURRET, **{'controls.hardpoints': True, 'warning.danger': True})
        driver.combat_audio = mock.Mock(enabled=True)
        driver._push_effective_compass_to_assists(driver._resolve_live_compass_snapshot(COMPASS))
        self.assertFalse(driver._last_beacon_mode_decision.is_combat)
        driver.combat_audio.update_crosshair.assert_called_with(None)
        driver.combat_audio.update_hostiles.assert_called_with(())
        driver.spatial_beacon.update_compass.assert_called()
        driver.compass_align.update_compass.assert_called_with(None)


class _Provider(UIProvider):
    def __init__(self):
        self.on = {}
        super().__init__('C:/synthetic', host_check=None)

    def __getattribute__(self, name):
        if name == 'set_ground_monitoring':
            return lambda source, callback=None, **_more: self.on.__setitem__(source, callback is not None)
        if name.startswith('set_') and name.endswith('_monitoring'):
            return lambda enabled, **_more: self.on.__setitem__(name[4:-11], enabled)
        return super().__getattribute__(name)


class _Sync(DashboardTacticalSyncMixin):
    def __init__(self):
        self.provider, self.state, self.engine = _Provider(), {}, SimpleNamespace()
        self.dashboard_gate = mock.MagicMock()
        self._scoop_auto_beacon_active = self._manual_beacon_enabled = False

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        if name.startswith('_') or name.endswith(('_beacon', '_soundscape', '_audio', '_align', '_avoidance')):
            return None
        return mock.MagicMock()

    def record(self, *_args):
        pass

    def _drain_queue(self, _queue):
        pass

    def _resolve_boost_guard_target(self):
        return None, False

    def _resolve_flight_axis_vks(self):
        return frozenset()

    def _is_managed_ui_provider(self, _provider):
        return False


def monitors(vehicle):
    sync = _Sync()
    name = next(n for n, _f in inspect.getmembers(DashboardTacticalSyncMixin, inspect.isfunction) if 'vehicle_ctx' in inspect.signature(_f).parameters)
    call = getattr(sync, name)
    wanted = {p: False for p in inspect.signature(call).parameters}
    for p in ('gui_focus', 'rev'):
        wanted[p] = None
    wanted.update(vehicle_ctx=vehicle, in_game=True, is_fg=True, landed_now=vehicle == 'srv', gui_focus=0, rev=None)
    for p, value in wanted.items():
        if p.startswith('_'):
            wanted[p] = lambda *_a: False
    call(**wanted)
    return {k for k, on in sync.provider.on.items() if on}


class MonitorTests(unittest.TestCase):
    def test_scanner_and_warnings_are_read_in_the_srv(self):
        self.assertLessEqual({'radar', 'combat_survival'}, monitors('srv'))

    def test_obstacles_and_docking_stay_with_the_ship(self):
        self.assertFalse({'collision', 'docking'} & monitors('srv'))
        self.assertLessEqual({'radar', 'combat_survival', 'collision'}, monitors('ship'))

    def test_nothing_of_it_on_foot(self):
        self.assertFalse({'radar', 'combat_survival', 'collision', 'docking'} & monitors('on_foot'))


class SpaceBeaconTests(unittest.TestCase):
    """The scanner's monitor leads ships through space. In the SRV it must leave the beacon and the voice alone."""

    def turn(self, vehicle):
        from native.radar_bridge import RadarSnapshot
        from test_planet_guidance_runtime import _worker
        worker, calls = _worker()
        worker.vals.update({'context.vehicle': vehicle, 'flight.supercruise': False})
        worker._cached_flight_flags = {'srv': vehicle == 'srv'}
        base, now = time.monotonic(), [0.0]
        with use_language('en'), mock.patch('time.monotonic', lambda: base + now[0]):
            for step in range(60):
                now[0] = step * 0.12
                angle = max(10.0, 100.0 - 2.0 * step)
                compass = replace(COMPASS, source='tracked', azimuth_deg=angle, off_axis_deg=angle, in_front=angle < 90,
                                  vector=(math.sin(math.radians(angle)), math.cos(math.radians(angle)), 0.0))
                worker._latest_raw_compass_snap, worker._latest_radar_snap = compass, RadarSnapshot(visible=True)
                worker._latest_radar_snap_mono = time.monotonic()
                worker._radar_samples.put(worker._latest_radar_snap)
                worker._poll_radar_monitor()
                worker._drain_enhanced_speech()
        return worker, calls

    def test_no_turn_angles_and_no_flight_sounds_while_driving(self):
        worker, calls = self.turn('srv')
        self.assertEqual((worker.said, calls), ([], []))
        self.assertIsNone(worker._latest_enhanced_solution)
        worker, calls = self.turn('ship')
        self.assertTrue(worker.said and calls)  # the same readings do speak in the ship


if __name__ == '__main__':
    unittest.main()
