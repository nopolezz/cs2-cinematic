"""Best-effort focus handoff for one windowed CS2 launch. No hooks or simulated input."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as w
from pathlib import Path


class Desktop:
    """Only inspect the foreground window and the two handles involved in the handoff."""

    def __init__(self):
        user = ct.WinDLL("user32", use_last_error=True)
        kernel = ct.WinDLL("kernel32", use_last_error=True)

        def bind(lib, name, result, *args):
            fn = getattr(lib, name)
            fn.argtypes, fn.restype = args, result
            return fn

        self.front = bind(user, "GetForegroundWindow", w.HWND)
        self.owner = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, ct.POINTER(w.DWORD))
        self.visible = bind(user, "IsWindowVisible", w.BOOL, w.HWND)
        self.minimized = bind(user, "IsIconic", w.BOOL, w.HWND)
        self.rect = bind(user, "GetClientRect", w.BOOL, w.HWND, ct.POINTER(w.RECT))
        self.activate = bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
        self.position = bind(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND,
                             ct.c_int, ct.c_int, ct.c_int, ct.c_int, w.UINT)
        self.open = bind(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self.image = bind(kernel, "QueryFullProcessImageNameW", w.BOOL,
                          w.HANDLE, w.DWORD, w.LPWSTR, ct.POINTER(w.DWORD))
        self.close = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)

    def identity(self, hwnd):
        if not hwnd or not self.visible(hwnd) or self.minimized(hwnd):
            return None
        pid = w.DWORD()
        thread = self.owner(hwnd, ct.byref(pid))
        if thread and pid.value:
            return hwnd, pid.value, thread
        return None

    def is_game(self, window, exe):
        hwnd, pid, _ = window
        rect = w.RECT()
        if not self.rect(hwnd, ct.byref(rect)) or rect.right - rect.left <= 600:
            return False
        handle = self.open(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            buf = ct.create_unicode_buffer(1024)
            length = w.DWORD(len(buf))
            return bool(self.image(handle, 0, buf, ct.byref(length)) and Path(buf.value) == exe)
        finally:
            self.close(handle)

    def lower(self, hwnd):
        # HWND_BOTTOM, asynchronous, no activation, resize or movement.
        return bool(self.position(hwnd, 1, 0, 0, 0, 0, 0x4000 | 0x10 | 0x02 | 0x01))


class StartupWindow:
    """Remember focus before HLAE starts. Stop managing it after the first handoff."""

    def __init__(self, exe):
        self.exe = exe
        self.attempts = 0
        self.game = None
        self.lowered = False
        self.status = "unavailable"
        try:
            self.desktop = Desktop()
            self.original = self.desktop.identity(self.desktop.front())
            if self.original:
                self.status = "waiting"
        except (AttributeError, OSError, ct.ArgumentError):
            pass  # No interactive desktop. Keep the regular capture and recovery path.

    def poll(self, elapsed):
        if self.status != "waiting":
            return
        try:
            self._poll(elapsed)
        except (AttributeError, OSError, ct.ArgumentError):
            self.status = "unavailable"

    def _poll(self, elapsed):
        d = self.desktop
        current = d.identity(d.front())
        if elapsed >= 20:
            self.status = "unconfirmed" if self.game else "not_observed"
            return
        if d.identity(self.original[0]) != self.original:
            self.status = "original_gone"
            return
        if self.game is None:
            if current is None or current == self.original:
                return
            if not d.is_game(current, self.exe):
                self.status = "other_window"
                return
            self.game = current
            self.next_try = elapsed + .9
        if current != self.game:
            self.status = "returned" if current == self.original else "other_window"
            return
        if elapsed < self.next_try:
            return
        if self.attempts >= 10 or not d.is_game(current, self.exe):
            self.status = "unconfirmed"
            return
        if d.identity(d.front()) != self.game or d.identity(self.original[0]) != self.original:
            self.status = "other_window"
            return
        self.attempts += 1
        self.next_try = elapsed + .75
        if d.activate(self.original[0]) and d.identity(self.game[0]) == self.game:
            self.lowered = d.lower(self.game[0])

    def summary(self):
        # No titles, paths, PIDs, or window handles in the take report.
        status = "unconfirmed" if self.status == "waiting" else self.status
        return dict(status=status, attempts=self.attempts, lower_requested=self.lowered)
