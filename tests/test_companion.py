"""The program that starts together with the launcher."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from elite_access.companion import start_companion


class Companion(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        (self.project / 'runtime').mkdir()

    def write(self, text: str) -> None:
        (self.project / 'runtime' / 'companion.json').write_text(text, encoding='utf-8')

    def test_nothing_starts_without_a_good_file(self) -> None:
        self.assertIsNone(start_companion(self.project))
        for text in ('', '{', '[]', '{"command": []}', '{"command": "x"}', '{"command": [1]}', '{"command": ["missing.exe"]}'):
            with self.subTest(text):
                self.write(text)
                self.assertIsNone(start_companion(self.project))

    def test_it_runs_in_the_project_and_knows_the_launcher(self) -> None:
        code = "import pathlib, sys; pathlib.Path('told.txt').write_text(sys.argv[1])"
        self.write(json.dumps({'command': [sys.executable, '-c', code, '{pid}']}))
        started = start_companion(self.project)
        self.assertIsNotNone(started)
        self.assertEqual(started.wait(20), 0)
        self.assertEqual((self.project / 'told.txt').read_text(), str(os.getpid()))


if __name__ == '__main__':
    unittest.main()
