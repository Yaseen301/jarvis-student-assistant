"""Open the dashboard from Start, starting the local listener when needed."""

import ctypes
from pathlib import Path
import os
import subprocess
import time
from urllib.request import urlopen

from workspace_window import WORKSPACE_URL as URL, open_workspace

ROOT = Path(__file__).resolve().parents[1]


def ready():
    try:
        with urlopen(URL + "api/state", timeout=1) as response:
            return response.status == 200 and "application/json" in response.headers.get("Content-Type", "")
    except OSError:
        return False


def main():
    if not ready():
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        subprocess.Popen([str(powershell), "-NoProfile", "-ExecutionPolicy", "RemoteSigned",
                          "-WindowStyle", "Hidden", "-File", str(ROOT / "Start-Jarvis.ps1")],
                         creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 55
        while not ready() and time.monotonic() < deadline:
            time.sleep(0.5)
    if ready():
        open_workspace(wait=True)
    else:
        ctypes.windll.user32.MessageBoxW(None, "Start Hey Jarvis and try again.", "My Workspace", 0x10)


if __name__ == "__main__":
    main()
