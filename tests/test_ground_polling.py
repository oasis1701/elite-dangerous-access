"""The provider reads the ground beside the menus, and nothing while it is switched off."""
from __future__ import annotations

from array import array
from pathlib import Path
import threading
import time
import unittest

from elite_access.menu_acquisition import HostContextProof
from elite_access.product_provider import ProviderStopProof
from elite_access.ground_map import Grid, Pose
from elite_access.ui import UIProvider
from elite_access.ui.reader import _DefaultScaleformReader
from native.ship_state import ShipStateHub
from native.srv_reader import BUILD
from test_srv_reader import SRV, SrvMemory
from test_ui_provider import CONTEXT

POSE = Pose(1, (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 1, 0), 5.0, (0, 0, 0), None)
GRIDS = (Grid(1, array('f')),)


class _Reader:
    def __init__(self):
        self.reads, self.again, self.sources = 0, 0, set()

    def read_focus(self, context, *, gui_focus=None, should_abort=None):
        return None

    def read_ground(self, context, source):
        self.sources.add(source)
        self.reads += 1
        return POSE, GRIDS

    def read_ground_again(self, source):
        self.again += 1

    def close(self):
        return ProviderStopProof(no_attach_verified=True, recovery_required=False, detail='closed')


class GroundPollingTests(unittest.TestCase):
    def setUp(self):
        self.reader = _Reader()
        self.provider = UIProvider(Path('C:/synthetic'), host_check=lambda ctx, _h: HostContextProof(ctx, 'tok', True, True),
                                   _reader_factory=lambda _project: self.reader)
        self.stop = threading.Event()
        self.provider.start(CONTEXT, owned_handle=object(), stop=self.stop)

    def tearDown(self):
        self.stop.set()
        self.assertTrue(self.provider.stop().complete)

    def wait_for(self, what):
        end = time.monotonic() + 2.0
        while time.monotonic() < end and not what():
            time.sleep(0.01)
        self.assertTrue(what())

    def test_the_callback_gets_pose_and_grids_and_can_ask_for_all_grids_again(self):
        got = []

        def take(pose, grids):
            got.append((pose, grids))
            return len(got) == 1
        self.provider.set_ground_monitoring('srv', take, interval_s=0.05)
        self.wait_for(lambda: len(got) >= 3)
        self.assertEqual(got[0], (POSE, GRIDS))
        self.assertEqual(self.reader.again, 1)

    def test_switching_one_source_off_leaves_the_other(self):
        self.provider.set_ground_monitoring('srv', lambda *_: False, interval_s=0.05)
        self.provider.set_ground_monitoring('ship', lambda *_: False, interval_s=0.05)
        self.provider.set_ground_monitoring('srv')
        self.reader.sources.clear()
        self.wait_for(lambda: self.reader.sources)
        self.assertEqual(self.reader.sources, {'ship'})

    def test_off_reads_nothing(self):
        self.provider.set_ground_monitoring('srv', lambda *_: False, interval_s=0.05)
        self.wait_for(lambda: self.reader.reads)
        self.provider.set_ground_monitoring('srv')
        time.sleep(0.1)
        reads = self.reader.reads
        time.sleep(0.3)
        self.assertEqual(self.reader.reads, reads)


class HubTests(unittest.TestCase):
    def test_the_hub_gives_the_pose_and_a_few_grids(self):
        memory = SrvMemory()
        memory.build_id = BUILD
        memory.grids([(200 * i, 0) for i in range(5)])
        hub = ShipStateHub()

        def count():
            pose, grids = hub.read_ground('srv', memory, {'build_id': BUILD})
            self.assertEqual(pose.entity, SRV)
            return len(grids)
        self.assertEqual([count() for _ in range(3)], [3, 2, 0])
        hub.srv.read_again()
        self.assertEqual(count(), 3)
        hub.invalidate()
        self.assertEqual(count(), 3)

    def test_without_an_srv_there_is_nothing(self):
        memory = SrvMemory(vehicles=())
        memory.build_id = BUILD
        self.assertEqual(ShipStateHub().read_ground('srv', memory, {'build_id': BUILD}), (None, ()))

    def test_the_reader_has_both_calls(self):
        reader = _DefaultScaleformReader(Path('C:/synthetic'))
        reader.read_ground_again('srv')  # nothing was read yet
        self.assertTrue(callable(reader.read_ground))


if __name__ == '__main__':
    unittest.main()
