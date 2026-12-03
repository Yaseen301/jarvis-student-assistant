"""Open the Spotify desktop app and resume its current track."""

import logging
from pathlib import Path
import re
import subprocess
import time

from windows_actions import SYSTEM, app_windows, open_app

logger = logging.getLogger("hey-jarvis")
# Accept the short forms the speech model can produce for the app and track names.
SPOTIFY = r"(?:spotify|spot(?:[ -]?(?:a|i|uh))?[ -]?(?:fy|fi|fie|fai|five|fly|fire|fine|fight)|spot if i|spotty)"
APP = rf"(?:the )?{SPOTIFY}(?: app(?:lication)?)?"
TRACK_NOUN = r"(?:songs?|son|sun|sung|sound|tracks?|tunes?)"
TRACK = (
    rf"(?:(?:the |my )?(?:last|previous|current)(?: played)? {TRACK_NOUN}(?: (?:i |you )?played)?"
    rf"|(?:a |some |my |the )?(?:{TRACK_NOUN}|music))"
)
POLITE = r"(?:(?:please|can you|could you|would you) )*"
PLAY = r"(?:play(?: back)?|resume|continue|start playing|put on)"
PLAYBACK = re.compile(
    rf"{POLITE}(?:"
    rf"(?:open(?: up)?|launch|start) {APP}(?: and(?: then)?| then)? {POLITE}{PLAY}"
    rf"(?: {TRACK}| a| the)?(?: (?:on|in) {APP})?"
    rf"|{PLAY}(?: {TRACK})? (?:on|in) {APP}"
    rf"|{PLAY} {APP}(?: playback| music)?"
    rf"|{APP}"
    rf")(?: (?:please|for me|now))*"
)


def spotify_request(text):
    command = " ".join(re.sub(r"[,.:!?]+", " ", text.casefold()).split())
    return PLAYBACK.fullmatch(command) is not None


def resume_media_session(app_id):
    program = SYSTEM / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).with_name("resume_spotify.ps1")
    try:
        result = subprocess.run(
            [str(program), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
             "-File", str(script), "-AppId", app_id],
            encoding="utf-8", errors="replace", capture_output=True, timeout=7, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        logger.info("Windows could not resume the Spotify media session.", exc_info=True)
        return None


def resume_player_controls():
    # Spotify can show a retained track before publishing its Windows media session.
    from comtypes import COMError
    from comtypes.client import CreateObject, GetModule

    uia = GetModule("UIAutomationCore.dll")
    automation = CreateObject(uia.CUIAutomation8, interface=uia.IUIAutomation2)
    automation.ConnectionTimeout = 1500
    automation.TransactionTimeout = 1500
    condition = automation.CreatePropertyCondition
    bar_name = condition(uia.UIA_NamePropertyId, "Now playing bar")
    controls_name = condition(uia.UIA_NamePropertyId, "Player controls")
    button = condition(uia.UIA_ControlTypePropertyId, uia.UIA_ButtonControlTypeId)
    play_button = automation.CreateAndCondition(button, condition(uia.UIA_NamePropertyId, "Play"))
    pause_button = automation.CreateAndCondition(button, condition(uia.UIA_NamePropertyId, "Pause"))
    descendants = uia.TreeScope_Descendants
    deadline = time.monotonic() + 4
    requested = False

    while time.monotonic() < deadline:
        for handle, _, _, owners in app_windows():
            if "spotify.exe" not in owners:
                continue
            try:
                window = automation.ElementFromHandle(handle)
                bar = window.FindFirst(descendants, bar_name)
                controls = bar.FindFirst(descendants, controls_name) if bar else None
                if not controls:
                    continue
                if controls.FindFirst(descendants, pause_button):
                    return "resumed" if requested else "already-playing"
                play = controls.FindFirst(descendants, play_button)
                if not requested and play and play.CurrentIsEnabled:
                    pattern = play.GetCurrentPattern(uia.UIA_InvokePatternId)
                    if pattern and play.CurrentName == "Play":
                        pattern.QueryInterface(uia.IUIAutomationInvokePattern).Invoke()
                        requested = True
            except COMError:
                continue
        time.sleep(0.18)
    return None


def open_and_resume(installed):
    open_app("spotify", installed)
    result = resume_media_session(installed["spotify"])
    if result not in {"resumed", "already-playing"}:
        try:
            result = resume_player_controls()
        except Exception:
            logger.warning("Could not access Spotify's player controls.", exc_info=True)
    return {
        "resumed": "Resuming your last track on Spotify.",
        "already-playing": "Spotify is already playing.",
    }.get(result, "Spotify is open. I couldn't resume your last track.")
