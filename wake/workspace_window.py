"""Open My Workspace and apply the browser's F11 fullscreen mode."""

import ctypes
from ctypes import wintypes
import logging
import os
from threading import Lock, Thread
import time

from floating_panel import MonitorInfo
from windows_actions import app_windows

WORKSPACE_URL = "http://127.0.0.1:17654/"
WORKSPACE_TITLE = "JARVIS \u00b7 My Workspace"
BROWSERS = frozenset({"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe",
                     "opera_gx.exe", "vivaldi.exe", "chromium.exe", "arc.exe", "waterfox.exe"})
VK_F11 = 0x7A
logger = logging.getLogger("hey-jarvis")
fullscreen_lock = Lock()


def workspace_title(title):
    return title.startswith(WORKSPACE_TITLE)


def user32():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user.IsIconic.argtypes = (wintypes.HWND,)
    user.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user.MonitorFromWindow.restype = wintypes.HMONITOR
    user.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MonitorInfo))
    user.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
    user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user.PostMessageW.restype = wintypes.BOOL
    return user


def window_title(user, handle):
    title = ctypes.create_unicode_buffer(512)
    user.GetWindowTextW(handle, title, len(title))
    return title.value


def fills_monitor(user, handle):
    rect = wintypes.RECT()
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    previous = user.SetThreadDpiAwarenessContext(-4)
    try:
        monitor = user.MonitorFromWindow(handle, 2)
        if not monitor or not user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False
        if not user.GetWindowRect(handle, ctypes.byref(rect)):
            return False
        return bytes(rect) == bytes(info.monitor)
    finally:
        if previous:
            user.SetThreadDpiAwarenessContext(previous)


def workspace_windows():
    return [handle for handle, title, _, processes in app_windows()
            if workspace_title(title) and processes & BROWSERS]


def fullscreen_workspace(handle):
    user = user32()
    with fullscreen_lock:
        if not workspace_title(window_title(user, handle)):
            return False
        if user.IsIconic(handle):
            user.ShowWindow(handle, 9)
        if fills_monitor(user, handle):
            return True

        # Address F11 to this browser window, even if focus has moved elsewhere.
        scan_code = user.MapVirtualKeyW(VK_F11, 0) << 16
        if not workspace_title(window_title(user, handle)):
            return False
        if not user.PostMessageW(handle, 0x0100, VK_F11, scan_code | 1):
            return False
        user.PostMessageW(handle, 0x0101, VK_F11, scan_code | 0xC0000001)
        for _ in range(15):
            if fills_monitor(user, handle):
                return True
            if not workspace_title(window_title(user, handle)):
                return False
            time.sleep(0.06)
    return False


def finish_opening(previous):
    user = user32()
    until = time.monotonic() + 12
    while time.monotonic() < until:
        windows = workspace_windows()
        active = user.GetForegroundWindow()
        handle = active if active in windows else next((h for h in windows if h not in previous), None)
        if handle:
            if not fullscreen_workspace(handle):
                logger.warning("My Workspace opened but the browser did not enter fullscreen.")
            return
        time.sleep(0.15)
    logger.warning("No My Workspace browser window appeared after opening its address.")


def open_workspace(url=WORKSPACE_URL, *, wait=False):
    user = user32()
    windows = workspace_windows()
    if url == WORKSPACE_URL and windows:
        active = user.GetForegroundWindow()
        match = active if active in windows else windows[0]
        if user.IsIconic(match):
            user.ShowWindow(match, 9)
        if active == match or user.SetForegroundWindow(match):
            if wait:
                fullscreen_workspace(match)
            else:
                Thread(target=fullscreen_workspace, args=(match,), name="workspace-fullscreen", daemon=True).start()
            return

    os.startfile(url)
    if wait:
        finish_opening(windows)
    else:
        Thread(target=finish_opening, args=(windows,), name="workspace-fullscreen", daemon=True).start()
