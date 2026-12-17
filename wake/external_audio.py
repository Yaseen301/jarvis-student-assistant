"""Read Windows audio playback so the local playlist can yield to other apps."""

import asyncio
from dataclasses import dataclass
import logging
import os
from pathlib import PureWindowsPath
from time import monotonic

import comtypes
import psutil
from pycaw.pycaw import (
    AudioUtilities, DEVICE_STATE, EDataFlow, IAudioMeterInformation, IAudioSessionControl2, ISimpleAudioVolume,
)


logger = logging.getLogger("hey-jarvis")
AUDIO_POLL = 0.15
AUDIBLE_PEAK = 0.0008
QUIET_GRACE = 1.5
STOPPED_GRACE = 0.4
# Audio forwarding sessions can carry a second copy of Jarvis's own signal.
OUTPUT_BRIDGES = {"fxsound", "audiodg", "nahimicservice", "nahimicsvc64", "nahimicsvc32"}
MEDIA_IDENTIFIERS = {
    "chrome": ("chrome", "googlechrome"),
    "msedge": ("msedge", "microsoft.microsoftedge"),
    "firefox": ("firefox", "mozillafirefox"),
    "brave": ("brave",),
    "opera": ("opera",),
    "vivaldi": ("vivaldi",),
    "spotify": ("spotify", "spotifyab.spotify"),
}


def app_name(identifier):
    name = PureWindowsPath(identifier).name.casefold().removesuffix(".exe")
    for family, prefixes in MEDIA_IDENTIFIERS.items():
        if name.startswith(prefixes):
            return family
    return name


@dataclass(frozen=True)
class AudioReading:
    app: str
    peak: float


class ExternalPlayback:
    def __init__(self):
        self.last_heard = {}

    def update(self, readings, media, now):
        for key, reading in readings.items():
            if reading.peak >= AUDIBLE_PEAK:
                self.last_heard[key] = (reading.app, now)

        for key, (app, heard_at) in tuple(self.last_heard.items()):
            if key in readings and media.get(app) is True:
                continue
            grace = STOPPED_GRACE if key not in readings or media.get(app) is False else QUIET_GRACE
            if now - heard_at >= grace:
                del self.last_heard[key]
        return bool(self.last_heard)


class WindowsAudioSessions:
    def __init__(self, own_pid):
        self.own_pid = own_pid
        self.endpoints = []
        self.process_names = {}
        self.next_discovery = 0

    def discover(self):
        self.endpoints = []
        self.process_names.clear()
        for device in AudioUtilities.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value):
            try:
                self.endpoints.append((device.id, device.AudioSessionManager))
            except comtypes.COMError:
                continue

    def process_name(self, pid):
        if pid not in self.process_names:
            try:
                self.process_names[pid] = app_name(psutil.Process(pid).name())
            except psutil.NoSuchProcess:
                return None
            except psutil.AccessDenied:
                self.process_names[pid] = str(pid)
        return self.process_names[pid]

    def sample(self, now):
        if now >= self.next_discovery:
            self.next_discovery = now + 2
            self.discover()
        readings = {}
        for endpoint, manager in self.endpoints:
            try:
                sessions = manager.GetSessionEnumerator()
                count = sessions.GetCount()
            except comtypes.COMError:
                continue
            for index in range(count):
                try:
                    session = sessions.GetSession(index).QueryInterface(IAudioSessionControl2)
                    if session.GetState() != 1:  # AudioSessionStateActive
                        continue
                    pid = session.GetProcessId()
                    if pid in {0, self.own_pid}:
                        continue
                    app = self.process_name(pid)
                    if not app or app in OUTPUT_BRIDGES:
                        continue
                    volume = session.QueryInterface(ISimpleAudioVolume)
                    if volume.GetMute() or volume.GetMasterVolume() <= 0:
                        continue
                    meter = session.QueryInterface(IAudioMeterInformation)
                    key = (endpoint, session.GetSessionInstanceIdentifier())
                    readings[key] = AudioReading(app, meter.GetPeakValue())
                except comtypes.COMError:
                    continue  # The app or device can disappear between calls.
        return readings


async def media_manager():
    try:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager

        return await asyncio.wait_for(GlobalSystemMediaTransportControlsSessionManager.request_async(), timeout=3)
    except (ImportError, OSError, RuntimeError, TimeoutError):
        logger.info("Windows media transport status is unavailable. Using audio activity.")
        return None


def media_status(manager):
    status = {}
    if manager is None:
        return status
    try:
        sessions = manager.get_sessions()
        for session in sessions:
            try:
                info = session.get_playback_info()
                if info is not None:
                    app = app_name(session.source_app_user_model_id)
                    if info.playback_status.name == "PLAYING":
                        status[app] = True
                    elif info.playback_status.name in {"PAUSED", "STOPPED", "CLOSED"}:
                        status.setdefault(app, False)
            except (OSError, RuntimeError):
                continue
    except (OSError, RuntimeError):
        pass
    return status


async def monitor(stop, on_change):
    meter = WindowsAudioSessions(os.getpid())
    state = ExternalPlayback()
    manager = await media_manager()
    logger.info("External audio monitoring is ready.")
    paused = False
    while not stop.is_set():
        now = monotonic()
        try:
            readings = meter.sample(now)
        except (comtypes.COMError, OSError):
            readings = {}
        active = state.update(readings, media_status(manager) if readings else {}, now)
        if active != paused:
            on_change(active)
            paused = active
        await asyncio.sleep(AUDIO_POLL)


def watch_external_audio(stop, on_change):
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    try:
        asyncio.run(monitor(stop, on_change))
    except Exception:
        logger.warning("Could not monitor external playback.", exc_info=True)
    finally:
        if not stop.is_set():
            on_change(False)
        comtypes.CoUninitialize()
