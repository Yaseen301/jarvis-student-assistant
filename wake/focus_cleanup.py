"""Close distraction windows and tabs while preserving My Workspace."""

import ctypes
from ctypes import wintypes
import json
import logging
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
import time

from windows_actions import app_windows
from workspace_window import BROWSERS, WORKSPACE_URL, fullscreen_workspace, open_workspace, workspace_title

logger = logging.getLogger("hey-jarvis")
cleanup_lock = Lock()
SYSTEM_PROCESSES = frozenset({"dwm.exe", "lockapp.exe", "searchhost.exe", "searchapp.exe",
                              "shellexperiencehost.exe", "startmenuexperiencehost.exe",
                              "textinputhost.exe", "widgets.exe", "widgetservice.exe"})
TAB_CLASSES = frozenset({"Tab", "EdgeTab", "ChromeTab"})
TAB_CONTAINERS = frozenset({"TabStrip", "TabContainer", "TabContainerImpl", "EdgeTabStrip",
                            "EdgeTabContainer", "EdgeTabContainerImpl", "VerticalTabStrip"})
CLOSE_COMMAND = re.compile(
    r"(?:(?:please|can you|could you|would you) )*"
    r"(?:clear (?:(?:my|the) )?distractions?|close (?:everything|all(?: the)? "
    r"(?:apps|applications|windows) and (?:browser )?tabs) except (?:for )?(?:my |the )?work ?space)"
    r"(?: (?:for me|please|now|so i can focus|in order for me to focus))*"
)


def cleanup_request(text):
    words = " ".join(text.casefold().replace(",", " ").strip(" .!?").split())
    return CLOSE_COMMAND.fullmatch(words) is not None


class WindowCloser:
    def __init__(self):
        user = self.user = ctypes.windll.user32
        user.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        user.GetWindow.restype = wintypes.HWND
        user.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user.GetWindowLongW.restype = wintypes.LONG
        user.IsWindow.argtypes = (wintypes.HWND,)
        user.IsWindowVisible.argtypes = (wintypes.HWND,)
        user.IsIconic.argtypes = (wintypes.HWND,)
        user.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        user.SetForegroundWindow.argtypes = (wintypes.HWND,)
        user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user.PostMessageW.restype = wintypes.BOOL
        user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        dwm = self.dwm = ctypes.windll.dwmapi.DwmGetWindowAttribute
        dwm.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)

    def candidates(self, windows):
        for handle, title, kind, processes in windows:
            if (title == "Jarvis floating panel" or kind in {"#32768", "Shell_SecondaryTrayWnd"}
                    or processes & SYSTEM_PROCESSES or not any(processes)):
                continue
            style = self.user.GetWindowLongW(handle, -20)
            if style & 0x80 or (self.user.GetWindow(handle, 4) and not style & 0x40000):
                continue
            cloaked = wintypes.DWORD()
            if self.dwm(handle, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
                continue
            yield handle, title, processes

    def title(self, handle):
        title = ctypes.create_unicode_buffer(512)
        self.user.GetWindowTextW(handle, title, len(title))
        return title.value

    def close(self, handle):
        # System close requests allow each application to handle unsaved work.
        return self.user.PostMessageW(handle, 0x0010, 0, 0)

    def remaining(self, handle):
        return self.user.IsWindow(handle) and self.user.IsWindowVisible(handle)

    def show(self, handle):
        if self.user.IsIconic(handle):
            self.user.ShowWindow(handle, 9)
        self.user.SetForegroundWindow(handle)


class BrowserTabs:
    def __init__(self):
        from comtypes import COMError
        from comtypes.client import CreateObject, GetModule

        self.com_error = COMError
        self.uia = GetModule("UIAutomationCore.dll")
        self.auto = CreateObject(self.uia.CUIAutomation8, interface=self.uia.IUIAutomation2)
        self.auto.ConnectionTimeout = 2500
        self.auto.TransactionTimeout = 2500
        prop = self.auto.CreatePropertyCondition
        self.tab_type = prop(self.uia.UIA_ControlTypePropertyId, self.uia.UIA_TabItemControlTypeId)
        self.button_type = prop(self.uia.UIA_ControlTypePropertyId, self.uia.UIA_ButtonControlTypeId)
        self.app_frame = prop(self.uia.UIA_ClassNamePropertyId, "WebAppFrameToolbarView")
        self.app_icon = prop(self.uia.UIA_ClassNamePropertyId, "TabIconView")

    def tabs(self, handle):
        for _ in range(4):
            try:
                return self.read_tab_strip(handle)
            except self.com_error:
                # Chromium can replace accessibility elements as tabs close.
                time.sleep(0.09)
        return None

    def read_tab_strip(self, handle):
        root = self.auto.ElementFromHandle(handle)
        found = root.FindAll(self.uia.TreeScope_Descendants, self.tab_type)
        tabs = []
        for index in range(found.Length):
            item = found.GetElement(index)
            if item.CurrentClassName not in TAB_CLASSES:
                continue
            parent = self.auto.RawViewWalker.GetParentElement(item)
            if parent and parent.CurrentClassName in TAB_CONTAINERS:
                tabs.append(item)
        if tabs or root.FindFirst(self.uia.TreeScope_Descendants, self.app_frame):
            return tabs
        icon = root.FindFirst(self.uia.TreeScope_Descendants, self.app_icon)
        if icon:
            parent = self.auto.RawViewWalker.GetParentElement(icon)
            if parent and parent.CurrentClassName == "BrowserFrameViewWin":
                return []
        return None

    def select(self, tab):
        pattern = tab.GetCurrentPattern(self.uia.UIA_SelectionItemPatternId)
        if pattern:
            pattern.QueryInterface(self.uia.IUIAutomationSelectionItemPattern).Select()

    def close_tab(self, tab):
        def close_button():
            buttons = tab.FindAll(self.uia.TreeScope_Descendants, self.button_type)
            for index in range(buttons.Length):
                button = buttons.GetElement(index)
                if button.CurrentName.casefold() in {"close", "close tab"}:
                    if button.CurrentIsEnabled and not button.CurrentIsOffscreen:
                        pattern = button.GetCurrentPattern(self.uia.UIA_InvokePatternId)
                        if pattern:
                            return pattern.QueryInterface(self.uia.IUIAutomationInvokePattern)
            return None

        if workspace_title(tab.CurrentName):
            return False
        button = close_button()
        if not button:
            self.select(tab)
            button = close_button()
        if not button or workspace_title(tab.CurrentName):
            return False
        button.Invoke()
        return True

    def keep_workspace(self, handle, tabs, deadline):
        closed = 0
        while tabs is not None and time.monotonic() < deadline:
            workspaces = [tab for tab in tabs if workspace_title(tab.CurrentName)]
            if not workspaces:
                break
            other = [tab for tab in tabs if not workspace_title(tab.CurrentName)]
            if not other:
                if len(workspaces) > 1:
                    self.select(workspaces[0])
                return closed, True
            if not self.close_tab(other[-1]):
                break
            previous_count = len(tabs)
            for _ in range(8):
                time.sleep(0.1)
                tabs = self.tabs(handle)
                if tabs is not None and len(tabs) < previous_count:
                    break
            if tabs is None or len(tabs) >= previous_count:
                break
            closed += 1
        return closed, False


def close_distractions(windows=None, url=WORKSPACE_URL):
    closer = WindowCloser()
    deadline = time.monotonic() + 19
    workspace = None
    requested = []
    tabs_closed = 0
    skipped = 0
    browser = None
    targets = list(closer.candidates(app_windows() if windows is None else windows))

    # Keep the browser provider isolated from other applications' close prompts.
    for handle, title, processes in targets:
        if processes & BROWSERS:
            continue
        if workspace_title(title):
            workspace = handle
        elif closer.close(handle):
            requested.append(handle)
        else:
            skipped += 1

    for handle, title, processes in targets:
        if not processes & BROWSERS:
            continue
        if workspace_title(title):
            workspace = handle
        if time.monotonic() >= deadline:
            skipped += 1
            continue
        try:
            if browser is None:
                browser = BrowserTabs()
            tabs = browser.tabs(handle)
            if tabs is None:
                skipped += 1
                continue
            if any(workspace_title(tab.CurrentName) for tab in tabs):
                workspace = handle
                closer.show(handle)
                count, complete = browser.keep_workspace(handle, tabs, deadline)
                tabs_closed += count
                skipped += not complete
            elif workspace_title(title) or workspace_title(closer.title(handle)):
                workspace = handle
                skipped += bool(tabs)
            elif closer.close(handle):
                requested.append(handle)
            else:
                skipped += 1
        except (OSError, ValueError):
            skipped += 1
        except Exception:
            logger.info("Could not verify a browser window for focus cleanup.", exc_info=True)
            skipped += 1

    if requested:
        time.sleep(0.35)
    waiting = sum(bool(closer.remaining(handle)) for handle in requested)
    if workspace is None or not closer.remaining(workspace):
        open_workspace(url, wait=True)
    else:
        closer.show(workspace)
        fullscreen_workspace(workspace)
    return {"windows_closed": len(requested) - waiting, "tabs_closed": tabs_closed,
            "pending": waiting, "skipped": skipped}


def run_cleanup():
    if not cleanup_lock.acquire(blocking=False):
        return "I'm already clearing distractions."
    try:
        try:
            python = Path(sys.executable).with_name("python.exe")
            result = subprocess.run(
                [str(python), str(Path(__file__).resolve()), "--focus-cleanup"],
                capture_output=True, timeout=28, check=True, encoding="utf-8",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            counts = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            logger.warning("Focus cleanup could not finish.", exc_info=True)
            try:
                open_workspace(wait=True)
            except OSError:
                return "Some apps may still be open. Check your screen for any save or close prompts."
            return "Opening My Workspace. Some other windows may still be open."
    finally:
        cleanup_lock.release()
    windows, tabs = counts["windows_closed"], counts["tabs_closed"]
    if counts["pending"] or counts["skipped"]:
        return "My Workspace is ready. Some windows or tabs stayed open. Check for save or close prompts."
    if windows or tabs:
        return "I closed the other apps and tabs. My Workspace is ready."
    return "My Workspace is ready. Your screen is clear."


if __name__ == "__main__" and sys.argv[1:] == ["--focus-cleanup"]:
    print(json.dumps(close_distractions()))
