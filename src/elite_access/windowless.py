"""Run the mod without a window. ``StartMod.bat`` starts this.

A copy that is already running, with or without the launcher window, is closed first. Starting it again is therefore also how to
load changed code. The game stays open. The program ends by itself when the game and Frontier's launcher are both closed, after
Ctrl+Alt+F12, after an error, or with ``--stop``.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import time
from typing import Callable, Sequence

from . import i18n
from .companion import start_companion
from .launcher_controller import LauncherController
from .single_copy import (
    SingleInstanceMutex,
    StopSignal,
    ask_windowless_to_stop,
    close_launcher_window,
    take_over,
)
from .windows import processes

# Our own choice. Long enough for Frontier's launcher to come back after the game has closed.
END_AFTER_GAME_S = 10.0


def _frontier_launcher_open(find: Callable[[str], list]) -> bool:
    try:
        return bool(find('EDLaunch.exe'))
    except OSError:
        return True  # Not known, so go on.


def run(controller: LauncherController, wait_for_stop: Callable[[float], bool], *,
        find: Callable[[str], list] = processes, clock: Callable[[], float] = time.monotonic) -> None:
    """Keep the mod running until it is no longer needed. The window's log is missing here, so waiting and errors are spoken."""
    if not controller.snapshot().game_detected:
        controller._speak_notice(i18n.pick('Elite Dangerous Access가 게임을 기다리고 있습니다.',
                                           'Elite Dangerous Access is waiting for the game.'))
    controller.start_or_resume()
    controller.start()
    played, told, closed_since = False, None, None
    while not wait_for_stop(0.5):
        snap = controller.snapshot()
        if snap.last_error and snap.last_error != told:
            controller._speak_notice(i18n.t('Elite Dangerous Access 오류: {error}', 'Elite Dangerous Access error: {error}',
                                            error=snap.last_error))
        told = snap.last_error
        if snap.phase == 'paused':
            return
        played = played or snap.phase in {'connecting', 'connected'}
        if not played or snap.phase != 'waiting_for_game' or _frontier_launcher_open(find):
            closed_since = None
        elif closed_since is None:
            closed_since = clock()
        elif clock() - closed_since >= END_AFTER_GAME_S:
            return


def start_windowless(project: Path, install_root: str | None = None) -> subprocess.Popen:
    """Go on without a window after the launcher window has closed, unless another copy was faster."""
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    argv = [str(pythonw if pythonw.is_file() else sys.executable), '-m', 'elite_access.windowless',
            '--project', str(project), '--if-free']
    if install_root:
        argv.extend(['--install-root', install_root])
    return subprocess.Popen(argv, cwd=str(project), stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def say_still_running(project: Path) -> None:
    LauncherController(project)._speak_notice(i18n.pick(
        '실행 중인 Elite Dangerous Access를 닫지 못했습니다.',
        'The running copy of Elite Dangerous Access did not close.',
    ))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='access-windowless', description='Run Elite Dangerous Access without a window.')
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--install-root')
    parser.add_argument('--if-free', action='store_true', help='do nothing when a copy of the mod is already running')
    parser.add_argument('--stop', action='store_true', help='close the running copy and do not start a new one')
    args = parser.parse_args(argv)
    project = args.project.resolve()
    if str(project) not in sys.path:
        sys.path.insert(0, str(project))

    mutex = SingleInstanceMutex()
    if args.if_free:
        if not mutex.acquire():
            return 0
    elif not take_over(mutex, ask_windowless_to_stop, close_launcher_window):
        say_still_running(project)
        return 1
    if args.stop:
        mutex.release()
        return 0
    # The mutex is never released here. Windows does it when the process is gone, and only then are the hotkeys free as well.
    signal = StopSignal()
    start_companion(project)
    controller = LauncherController(project, install_root=args.install_root)
    try:
        run(controller, signal.wait)
    finally:
        controller.shutdown(timeout=10.0)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
