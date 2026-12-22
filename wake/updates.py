"""Opt-in installation of verified application files from stable GitHub releases."""
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
import zipfile

import psutil

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.3.0"
REPO = "Yaseen301/jarvis-student-assistant"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download/"
LOCK = threading.Lock()


def version(tag):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        raise ValueError("Unexpected version")
    return tuple(map(int, tag.lstrip("v").split(".")))


def download(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "JarvisStudent/" + VERSION})
    with urllib.request.urlopen(request, timeout=18) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Unexpected download size")
    return data


def latest():
    release = json.loads(download(LATEST, 1000000))
    tag = release["tag_name"]
    if release["prerelease"] or release["draft"] or version(tag) <= version(VERSION):
        return None
    return release


def verify(data, digest):
    if digest != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError("Download verification failed")


def prepare(data, folder):
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 64_000_000:
            raise ValueError("Archive too large")
        for item in archive.infolist():
            name = item.filename
            if item.is_dir():
                continue
            if not re.fullmatch(r"(?:wake|student|scripts|assets)/[A-Za-z0-9_-]+\.(?:py|ps1|js|html|css|ogg)|[A-Za-z0-9_-]+\.ps1|requirements\.txt|INSTALL\.md|LICENSE|OpenJarvis\.toml", name):
                raise ValueError("Unexpected file")
            if name == "OpenJarvis.toml":
                continue
            content = archive.read(item)
            if name.endswith(".py"):
                compile(content, name, "exec")
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            files[name] = path
    for name in ("wake/handsfree.py", "wake/updates.py", "student/index.html", "requirements.txt",
                 "Start-Jarvis.ps1", "scripts/fetch_models.py"):
        if name not in files:
            raise ValueError("Incomplete update")
    return files


def apply(root, files, backup):
    changed = []
    try:
        for name, source in files.items():
            target = root / name
            if target.resolve() != target or not target.is_relative_to(root):
                raise ValueError("Unexpected installation path")
            old = None
            if target.exists():
                if target.read_bytes() == source.read_bytes():
                    continue
                old = backup / name
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, old)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
            changed.append((target, old))
    except Exception:
        for target, old in reversed(changed):
            if old:
                shutil.copy2(old, target)
            else:
                target.unlink(missing_ok=True)
        raise


def dialog(message, flags=0):
    return ctypes.windll.user32.MessageBoxW(None, message, "Jarvis updates", flags | 0x10000)


def check(app, automatic=False):
    if not LOCK.acquire(False):
        return
    try:
        if (ROOT/".git").exists():
            if not automatic:
                dialog("This is a developer checkout. Use Git to update it.")
            return
        release = latest()
        if not release:
            if not automatic:
                dialog(f"You're up to date. Jarvis {VERSION} is installed.")
            return
        tag = release["tag_name"]
        if automatic:
            app.icon.notify("Right-click Jarvis and select Check for updates.", f"Jarvis {tag} is available")
            return
        asset = next((a for a in release["assets"] if a["name"] == "JarvisUpdate.zip"), None)
        if not asset or not asset.get("digest"):
            webbrowser.open(f"https://github.com/{REPO}/releases/latest")
            return
        if dialog(f"Update Jarvis {VERSION} to {tag} and restart?\n\nSave open work first. Your workspace records, settings and models stay on this PC.", 0x24) != 6:
            return
        data = download(DOWNLOAD + tag + "/JarvisUpdate.zip", 32_000_000)
        verify(data, asset["digest"])
        runtime = ROOT / ".runtime"
        with tempfile.TemporaryDirectory(dir=runtime) as directory:
            files = prepare(data, Path(directory))
            for name in ("requirements.txt", "scripts/fetch_models.py"):
                if files[name].read_text(encoding="utf-8-sig") != (ROOT/name).read_text(encoding="utf-8-sig"):
                    dialog("This release needs new dependencies. Quit Jarvis and run the latest installer in the same folder.")
                    webbrowser.open(f"https://github.com/{REPO}/releases/latest")
                    return
            if app.stop.is_set():
                return
            apply(ROOT, files, runtime / "updates" / (VERSION + "-" + str(time.time_ns())))
        subprocess.Popen([sys.executable, str(ROOT/"wake/updates.py"), "--restart", str(os.getpid())],
                         cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
        app.quit(app.icon, None)
    except Exception:
        if not automatic:
            dialog("Could not complete the update. Check your connection and try again. You can also use the latest installer.", 0x30)
    finally:
        LOCK.release()


def schedule(app):
    while not app.stop.wait(45):
        if (ROOT / ".runtime/disable-update-checks").exists():
            return
        stamp = ROOT / ".runtime/update-check"
        if not stamp.exists() or time.time() - stamp.stat().st_mtime >= 86400:
            stamp.touch()
            check(app, automatic=True)
        if app.stop.wait(3600):
            return


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--restart":
    try:
        psutil.Process(int(sys.argv[2])).wait(timeout=35)
    except psutil.NoSuchProcess:
        pass
    except psutil.TimeoutExpired:
        dialog("Jarvis is still closing. Restart it from the desktop shortcut when ready.")
        sys.exit(1)
    subprocess.Popen([sys.executable, str(ROOT/"wake/handsfree.py")],
                     cwd=ROOT/".runtime/workspace", creationflags=subprocess.CREATE_NO_WINDOW)
