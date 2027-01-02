"""A fault in the part for the SRV or for landing must not silence the rest of the mod."""
import unittest

from elite_access.runtime.poll_loop import MAY_BREAK, PollLoopMixin


class _Worker(PollLoopMixin):
    def __init__(self):
        self.logged = []

    def record(self, *args):
        self.logged.append(args)


class BrokenPartTests(unittest.TestCase):
    def test_each_fault_is_written_down_once(self):
        worker = _Worker()
        for text in ('one', 'two'):
            try:
                raise AttributeError(text)
            except AttributeError as exc:
                worker._note_broken_part('_poll_srv_drive', exc)
        (_system, kind, what), = worker.logged
        self.assertEqual((kind, what['part']), ('part_failed', '_poll_srv_drive'))
        self.assertIn('test_broken_part.py', what['where'])

    def test_only_these_may_break(self):
        self.assertEqual(MAY_BREAK, ('_poll_srv_drive', '_poll_landing', '_poll_scooping', '_poll_on_foot'))


if __name__ == '__main__':
    unittest.main()
