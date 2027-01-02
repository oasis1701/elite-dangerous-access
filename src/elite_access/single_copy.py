"""Only one copy of the mod runs, with the launcher window or without it, and a new copy can take over from the old one."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as W
import os
import time
from typing import Callable, Sequence


WINDOW_TITLE_KO = 'Elite Dangerous 접근성 실행기'
WINDOW_TITLE_EN = 'Elite Dangerous Accessibility Launcher'
WINDOW_TITLES: tuple[str, ...] = (WINDOW_TITLE_KO, WINDOW_TITLE_EN)
SINGLE_INSTANCE_MUTEX = 'Local\\EliteDangerousAccessLauncherMutex'
STOP_EVENT = 'Local\\EliteDangerousAccessWindowlessStop'
_ERROR_ALREADY_EXISTS = 183
_EVENT_MODIFY_STATE = 0x0002
_WM_CLOSE = 0x0010


def _kernel32():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [W.LPVOID, W.BOOL, W.LPCWSTR]
    kernel.CreateMutexW.restype = W.HANDLE
    kernel.CreateEventW.argtypes = [W.LPVOID, W.BOOL, W.BOOL, W.LPCWSTR]
    kernel.CreateEventW.restype = W.HANDLE
    kernel.OpenEventW.argtypes = [W.DWORD, W.BOOL, W.LPCWSTR]
    kernel.OpenEventW.restype = W.HANDLE
    kernel.SetEvent.argtypes = [W.HANDLE]
    kernel.SetEvent.restype = W.BOOL
    kernel.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    kernel.WaitForSingleObject.restype = W.DWORD
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.CloseHandle.restype = W.BOOL
    return kernel


class SingleInstanceMutex:
    """A named Windows mutex that only one copy of the mod can hold."""

    def __init__(self, name: str = SINGLE_INSTANCE_MUTEX) -> None:
        self._name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        if os.name != 'nt':
            return True
        kernel = _kernel32()
        handle = kernel.CreateMutexW(None, False, self._name)
        err = ctypes.get_last_error()
        if not handle:
            return True
        self._handle = handle
        if err == _ERROR_ALREADY_EXISTS:
            self.release()
            return False
        return True

    def release(self) -> None:
        if self._handle is not None:
            _kernel32().CloseHandle(self._handle)
            self._handle = None


class StopSignal:
    """The copy without a window listens to this, because nobody can press Alt+F4 there."""

    def __init__(self, name: str = STOP_EVENT) -> None:
        self._kernel = _kernel32()
        self._handle = self._kernel.CreateEventW(None, True, False, name)
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def wait(self, seconds: float) -> bool:
        return self._kernel.WaitForSingleObject(self._handle, int(seconds * 1000)) == 0


def ask_windowless_to_stop(name: str = STOP_EVENT) -> bool:
    """Tell the copy without a window to end. False when there is none."""
    kernel = _kernel32()
    handle = kernel.OpenEventW(_EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(kernel.SetEvent(handle))
    finally:
        kernel.CloseHandle(handle)


def find_launcher_window(titles: Sequence[str] = WINDOW_TITLES) -> int | None:
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
    user.FindWindowW.restype = W.HWND
    for title in titles:
        hwnd = user.FindWindowW(None, title)
        if hwnd:
            return hwnd
    return None


def close_launcher_window() -> bool:
    """Close the launcher window the way Alt+F4 does. False when none is open."""
    hwnd = find_launcher_window()
    if not hwnd:
        return False
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    user.PostMessageW.restype = W.BOOL
    return bool(user.PostMessageW(hwnd, _WM_CLOSE, 0, 0))


def take_over(mutex: SingleInstanceMutex, *ask: Callable[[], bool], timeout: float = 15.0) -> bool:
    """Get the mutex, asking a running copy to end first. False when it is still running after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while not mutex.acquire():
        if time.monotonic() >= deadline:
            return False
        for request in ask:
            request()
        time.sleep(0.2)
    return True
