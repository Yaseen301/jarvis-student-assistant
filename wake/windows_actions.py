"""Direct Windows actions shared by hands-free Jarvis and the student dashboard."""

import ctypes
from ctypes import wintypes
import difflib
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

import psutil

SYSTEM = Path(os.environ["SystemRoot"])
FRIENDLY = {
    "chrome": "google chrome", "edge": "microsoft edge", "browser": "google chrome",
    "ms word": "word", "microsoft word": "word", "microsoft excel": "excel",
    "microsoft powerpoint": "powerpoint", "power point": "powerpoint",
    "vs code": "visual studio code", "v s code": "visual studio code",
    "code": "visual studio code", "explorer": "file explorer",
    "windows explorer": "file explorer", "note pad": "notepad", "no pad": "notepad",
    "note ad": "notepad", "notad": "notepad", "calculation": "calculator",
    "chat gpt": "chatgpt", "chat g p t": "chatgpt",
    "chatgbt": "chatgpt", "chat gbt": "chatgpt", "chat g b t": "chatgpt",
}
EXECUTABLES = {
    "notepad": ("notepad.exe",), "calculator": ("calculatorapp.exe", "calculator.exe", "calc.exe"),
    "file explorer": ("explorer.exe",), "paint": ("mspaint.exe", "paintapp.exe"),
    "settings": ("systemsettings.exe",), "google chrome": ("chrome.exe",),
    "microsoft edge": ("msedge.exe",), "firefox": ("firefox.exe",),
    "word": ("winword.exe",), "excel": ("excel.exe",), "powerpoint": ("powerpnt.exe",),
    "visual studio code": ("code.exe", "code - insiders.exe"), "discord": ("discord.exe",),
    "spotify": ("spotify.exe",), "clock": ("time.exe",), "teams": ("ms-teams.exe", "teams.exe"),
}
SYSTEM_LAUNCHERS = {
    "notepad": SYSTEM / "System32/notepad.exe",
    "calculator": SYSTEM / "System32/calc.exe",
    "file explorer": SYSTEM / "explorer.exe",
    "paint": SYSTEM / "System32/mspaint.exe",
    "settings": "ms-settings:",
}
WEBSITES = {
    "instagram": ("Instagram", "https://www.instagram.com/"),
    "facebook": ("Facebook", "https://www.facebook.com/"),
    "tiktok": ("TikTok", "https://www.tiktok.com/"),
    "reddit": ("Reddit", "https://www.reddit.com/"),
    "wikipedia": ("Wikipedia", "https://www.wikipedia.org/"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com/"),
    "youtube": ("YouTube", "https://www.youtube.com/"),
}
DOMAIN = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
    re.I | re.ASCII,
)
DISPLAY = {
    "notepad": "Notepad", "calculator": "Calculator", "google chrome": "Chrome",
    "microsoft edge": "Edge", "visual studio code": "Visual Studio Code",
    "powerpoint": "PowerPoint", "file explorer": "File Explorer", "chatgpt": "ChatGPT",
}
ACTION = re.compile(r"^(?:(?:please|can you|could you|would you)\s+)*(open|launch|start|close|quit|exit|shut down)\s+(?:the\s+|my\s+)?(.+?)$", re.I)


def clean(value):
    return " ".join(value.casefold().strip(" .!?\"'").split())


def app_name(value):
    name = clean(value)
    name = re.sub(r"(?:[\s,]+(?:for me|please|now))+$", "", name)
    return clean(re.sub(r"\s+(?:app|application)$", "", name))


def parse(text, *, original_target=False):
    match = ACTION.fullmatch(text.strip())
    if not match:
        return None
    action = "close" if match[1].lower() in {"close", "quit", "exit", "shut down"} else "open"
    return action, match[2] if original_target else app_name(match[2])


def website_target(value, name, installed):
    shortcut = name.removesuffix(" website")
    if shortcut in WEBSITES and (shortcut != name or shortcut not in installed):
        return WEBSITES[shortcut]

    address = re.sub(
        r"(?:[\s,]+(?:for me|please|now|website))+[.!?,]*$",
        "", value.strip(), flags=re.I,
    ).strip(" \"'")
    if not re.match(r"https?://", address, re.I):
        address = address.rstrip(" .,!?'\"")
        address = re.sub(r"\s+dot\s+|\s*\.\s+|\s+\.", ".", address, flags=re.I)
        address = "https://" + address
    if any(char.isspace() or ord(char) < 32 or char == "\\" for char in address):
        return None
    try:
        parts = urlsplit(address)
        host = (parts.hostname or "").encode("idna").decode("ascii")
        port = parts.port
    except (ValueError, UnicodeError):
        return None
    if parts.username is not None or not DOMAIN.fullmatch(host):
        return None
    if port == 0:
        return None
    return host.removeprefix("www."), address


def identify(name, installed):
    name = FRIENDLY.get(name, name)
    if name in installed or name in EXECUTABLES:
        return name
    # Limit automatic speech corrections to known apps and unambiguous near-matches.
    guesses = difflib.get_close_matches(name, installed.keys() | EXECUTABLES.keys(), n=2, cutoff=0.88)
    return guesses[0] if len(guesses) == 1 else None


def open_app(name, installed):
    path = SYSTEM_LAUNCHERS.get(name)
    if path is not None and (isinstance(path, str) or path.is_file()):
        os.startfile(str(path))
        return
    app_id = installed.get(name)
    if app_id:
        try:
            os.startfile("shell:AppsFolder" + chr(92) + app_id)
        except OSError:
            # Explorer also resolves AUMIDs for classic Win32 apps registered in Start.
            import subprocess
            subprocess.Popen([str(SYSTEM / "explorer.exe"), "shell:AppsFolder" + chr(92) + app_id])
        return
    raise FileNotFoundError(name)


def app_windows():
    user = ctypes.WinDLL("user32", use_last_error=True)
    hwnd = wintypes.HWND
    visit_type = ctypes.WINFUNCTYPE(wintypes.BOOL, hwnd, wintypes.LPARAM)
    user.EnumWindows.argtypes = (visit_type, wintypes.LPARAM)
    user.EnumChildWindows.argtypes = (hwnd, visit_type, wintypes.LPARAM)
    user.IsWindowVisible.argtypes = (hwnd,)
    user.GetWindowTextW.argtypes = (hwnd, wintypes.LPWSTR, ctypes.c_int)
    user.GetClassNameW.argtypes = (hwnd, wintypes.LPWSTR, ctypes.c_int)
    user.GetWindowThreadProcessId.argtypes = (hwnd, ctypes.POINTER(wintypes.DWORD))
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    results = []
    processes = {}

    def process(handle):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value not in processes:
            try:
                processes[pid.value] = psutil.Process(pid.value).name().casefold()
            except psutil.Error:
                processes[pid.value] = ""
        return processes[pid.value]

    @visit_type
    def visit(handle, _):
        if not user.IsWindowVisible(handle):
            return True
        title, kind = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(128)
        user.GetWindowTextW(handle, title, len(title))
        user.GetClassNameW(handle, kind, len(kind))
        if not title.value or kind.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
            return True
        owners = {process(handle)}
        if "applicationframehost.exe" in owners:
            @visit_type
            def child(window, _):
                owners.add(process(window))
                return True
            user.EnumChildWindows(handle, child, 0)
        results.append((handle, title.value, kind.value, owners))
        return True

    user.EnumWindows(visit, 0)
    return results


def close_app(name, installed):
    expected = set(EXECUTABLES.get(name, ()))
    app_id = installed.get(name, "").casefold()
    expected.update(re.findall(r"[\w-]+\.exe\b", app_id))
    windows = app_windows()
    matches = [handle for handle, _, kind, owners in windows
               if owners & expected and (name != "file explorer" or kind in {"CabinetWClass", "ExploreWClass"})]
    if not matches and not expected:
        titled = [(handle, owners) for handle, title, _, owners in windows
                  if clean(title) == name or clean(title).endswith(" - " + name)]
        if len({frozenset(owners) for _, owners in titled}) == 1:
            matches = [handle for handle, _ in titled]
    if not matches:
        return "missing"
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user.PostMessageW.restype = wintypes.BOOL
    user.IsWindow.argtypes = (wintypes.HWND,)
    sent = [handle for handle in matches if user.PostMessageW(handle, 0x0010, 0, 0)]
    if not sent:
        return "denied"
    time.sleep(0.18)
    if any(user.IsWindow(handle) for handle in sent):
        return "requested"
    return "closed"


def run(text, installed, workspace):
    request = parse(text, original_target=True)
    if not request:
        return None
    action, value = request
    name = app_name(value)
    folders = {"workspace": workspace, "documents": Path.home() / "Documents",
               "downloads": workspace.parent / "downloads"}
    drive = re.fullmatch(r"([a-z]) drive", name)
    if action == "open" and drive:
        os.startfile(f"{drive[1].upper()}:\\")
        return f"Opening the {drive[1].upper()} drive."
    if action == "open" and name in folders:
        os.startfile(str(folders[name]))
        return f"Opening {name}."
    if action == "open" and (website := website_target(value, name, installed)):
        label, address = website
        os.startfile(address)
        return f"Opening {label}."
    target = identify(name, installed)
    if not target:
        return (f"I couldn't find {name}. Try its Windows app name or say the website address."
                if action == "open" else f"I couldn't find {name}. Try its name in the Windows Start menu.")
    label = DISPLAY.get(target, target.title())
    if action == "open":
        open_app(target, installed)
        return f"Opening {label}."
    outcome = close_app(target, installed)
    return {
        "closed": f"Closed {label}.", "requested": f"Sent the close request to {label}.",
        "missing": f"I don't see an open {label} window.",
        "denied": f"Windows couldn't send the close request to {label}.",
    }[outcome]
