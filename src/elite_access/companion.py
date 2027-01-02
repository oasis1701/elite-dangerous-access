"""Start one program of the user's own together with the launcher.

``runtime/companion.json`` names it, for example ``{"command": ["tools/my_tool.exe", "--launcher", "{pid}"]}``. The file is
local and does not exist by default. A relative program path counts from the project folder, and ``{pid}`` becomes the launcher's
process number. The program runs without a window and on its own, so it can neither hold up nor end the launcher.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess


def start_companion(project: Path) -> subprocess.Popen | None:
    try:
        command = json.loads((project / 'runtime' / 'companion.json').read_text(encoding='utf-8-sig'))['command']
        if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
            return None
        program, *rest = (part.replace('{pid}', str(os.getpid())) for part in command)
        return subprocess.Popen(
            [str(project / program), *rest], cwd=str(project), close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None  # The launcher has to start without it.
