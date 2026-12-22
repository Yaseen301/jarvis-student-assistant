"""Spotify-only transport and Windows per-app volume controls."""
import asyncio
import re
import comtypes
from external_audio import app_name, media_manager, AudioUtilities
from spotify_playback import APP, logger, open_and_resume
from student_plan import NUMBERS

PLAYER = rf"(?:{APP}(?:['’]s)?|it|(?:the |my )?(?:music|song|track|playback))"
SONG = r"(?:song|track|one|son)"
TRANSPORT = {
    "pause": rf"pause(?: {PLAYER})?",
    "resume": rf"(?:resume|unpause|continue)(?: {PLAYER})?|play (?:it|{APP})(?: again)?",
    "next": rf"(?:skip(?: (?:it|this|that|{APP}|(?:(?:a|the|this|that|current) )?{SONG}))?|(?:skip to |play |go to )?(?:the )?next(?: {SONG})?)",
    "previous": rf"(?:go back|skip back|(?:go back to |go to |play |skip (?:back )?to )?(?:the )?previous(?: {SONG})?|go back (?:a|one) {SONG})",
    "mute": rf"mute {PLAYER}",
    "unmute": rf"unmute {PLAYER}",
}
LEVEL = rf"(?:(?:the )?volume(?: (?:of|for) {PLAYER})?|{PLAYER}(?: volume)?)"


def percent(value):
    value = re.sub(r"\s*(?:%|per ?cent)$", "", value).strip()
    if value in {"one hundred", "a hundred", "hundred", "full", "max", "maximum"}:
        return 100
    if value in {"half", "halfway"}:
        return 50
    if re.fullmatch(r"[0-9]{1,3}", value):
        return int(value) if int(value) <= 100 else None
    words = value.replace("-", " ").split()
    if len(words) == 1:
        return NUMBERS.get(words[0])
    if len(words) == 2 and NUMBERS.get(words[0], 0) >= 20 and 0 < NUMBERS.get(words[1], 0) < 10:
        return NUMBERS[words[0]] + NUMBERS[words[1]]


def control_request(text):
    s = " ".join(re.sub(r"[,!?]+", " ", text.casefold().strip(" .!?")).split())
    s = re.sub(r"^(?:(?:hey jarvis|jarvis|please|can you|could you|would you|will you) )+", "", s)
    s = re.sub(r"(?: (?:please|for me|now))+$", "", s)
    s = re.sub(rf" (?:on|in) {APP}$", "", s)
    s = re.sub(rf"^{APP} (?=pause|resume|skip|previous|next|mute|unmute)", "", s)
    if s in {"mute", "unmute", "un mute", "un-mute"}:
        return ("mute" if s == "mute" else "unmute"), None
    if s in {"volume", "volume level"}:
        return "level", None
    s = {"play": "resume", "back": "previous", "softer": "volume down",
         "louder": "volume up", "quieter": "volume down", "turn it up": "volume up",
         "turn it down": "volume down", "skip this one": "skip", "un mute spotify": "unmute spotify"}.get(s, s)
    for action, pattern in TRANSPORT.items():
        if re.fullmatch(pattern, s):
            return action, None
    if re.fullmatch(rf"(?:what(?:'s| is) (?:the )?|check ){LEVEL}", s) and "volume" in s:
        return "level", None
    if s.startswith(("play ", "put on ")):
        return None
    s = re.sub(rf"^turn (up|down) ({LEVEL})(?= |$)", r"turn \2 \1", s)
    change = re.fullmatch(
        rf"(?:(?:turn |make )?{LEVEL} (up|down|louder|quieter|softer)|"
        rf"(increase|raise|decrease|reduce|lower) {LEVEL})(?: (?:(by|to) )?(.+))?", s)
    if change:
        direction, verb, mode, value = change.groups()
        amount = percent(value) if value else 10
        if amount is None:
            return "invalid", None
        if mode == "to":
            return "set", amount
        sign = 1 if (direction or verb) in {"up", "louder", "increase", "raise"} else -1
        return "adjust", sign * amount
    absolute = re.fullmatch(rf"(?:(?:set|turn|put|change) )?{LEVEL} (?:to |at )?(.+)", s)
    if absolute:
        amount = percent(absolute[1])
        if amount is not None and ("volume" in s or " to " in s or "%" in s or "percent" in s):
            return "set", amount
        if "volume" in s:
            return "invalid", None


def adjust_mixer(action, amount, mixer):
    if action in {"mute", "unmute"}:
        mixer.SetMute(action == "mute", None)
        return "Spotify muted." if mixer.GetMute() else "Spotify unmuted."
    current = round(100 * mixer.GetMasterVolume())
    if action != "level":
        target = amount if action == "set" else current + amount
        mixer.SetMasterVolume(max(0, min(100, target)) / 100, None)
    level = round(100 * mixer.GetMasterVolume())
    suffix = " and muted" if mixer.GetMute() else ""
    return f"Spotify volume is {level} percent{suffix}."


def volume(action, amount):
    for session in AudioUtilities.GetAllSessions():
        try:
            process = session.Process
            if process and process.name().casefold() == "spotify.exe":
                return adjust_mixer(action, amount, session.SimpleAudioVolume)
        except (OSError, comtypes.COMError):
            continue
    return "Play a song on Spotify first so I can control its volume."


async def transport(session, action):
    info = session.get_playback_info()
    state = info.playback_status.name
    if action == "pause" and state == "PAUSED":
        return "Spotify is already paused."
    if action == "resume" and state == "PLAYING":
        return "Spotify is already playing."
    method, reply = {
        "pause": ("pause", "Paused."),
        "resume": ("play", "Resumed."),
        "next": ("skip_next", "Next song."),
        "previous": ("skip_previous", "Previous song."),
    }[action]
    if action in {"next", "previous"} and not getattr(info.controls, f"is_{action}_enabled"):
        return "Spotify isn't allowing that skip right now."
    # Spotify can rewind the current track on the first previous request.
    before = None
    if action == "previous":
        timeline = session.get_timeline_properties()
        if timeline and timeline.position.total_seconds() > 3:
            before = await session.try_get_media_properties_async()
    if not await getattr(session, f"try_{method}_async")():
        return "Spotify couldn't do that right now."
    if before:
        await asyncio.sleep(.55)
        timeline = session.get_timeline_properties()
        after = await session.try_get_media_properties_async()
        if (timeline and timeline.position.total_seconds() < 2 and after
                and (before.title, before.artist) == (after.title, after.artist)
                and session.get_playback_info().controls.is_previous_enabled):
            if not await session.try_skip_previous_async():
                return "Spotify restarted this song."
    return reply


async def send(action):
    manager = await media_manager()
    if manager:
        for session in manager.get_sessions():
            if app_name(session.source_app_user_model_id) == "spotify":
                return await transport(session, action)


def control(request, installed):
    action, amount = request
    if action == "invalid":
        return "Say a Spotify volume between zero and one hundred percent."
    comtypes.CoInitialize()
    try:
        if action in {"level", "set", "adjust", "mute", "unmute"}:
            return volume(action, amount)
        reply = asyncio.run(asyncio.wait_for(send(action), timeout=5))
        if reply:
            return reply
        if action == "resume":
            return open_and_resume(installed())
        return "Start a song in Spotify first."
    except Exception:
        logger.warning("Spotify control unavailable", exc_info=True)
        return "I couldn't reach Spotify's controls."
    finally:
        comtypes.CoUninitialize()
