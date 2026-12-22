from __future__ import annotations

import ast
import asyncio
import ctypes
from ctypes import wintypes
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import functools
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import re
import sqlite3
import subprocess
import threading
import time

import numpy as np
import sounddevice as sd

from daily_routines import DailyRoutines
from external_audio import watch_external_audio
from floating_panel import FloatingPanel, WorkspacePresence
from focus_alarm import FocusAlarm, alarm_stop_request
from focus_cleanup import cleanup_request, run_cleanup
from gmail_connection import CHECK_GMAIL, GmailConnection
from notebook import Notebook
from rain_player import RainPlayer, rain_request, video_request
from flexible_voice import interpret
from spotify_controls import control as spotify_control, control_request
from spotify_search import music_query, search_play
from spotify_playback import open_and_resume, spotify_request
from study_answers import MODEL, capture_window, question_mode, stream_answer
from screen_tutor import DISMISS
from student_plan import (
    CANCEL_WORDS, FOCUS_QUESTION, FOCUS_STOP, LOG_STUDY, STUDY_PROGRESS_COMMANDS, STUDY_REQUEST,
    TASK_COMPLETE_REQUEST, StudentPlan, URL, college_deadline_request, focus_minutes, focus_start_request, portal_request,
    serve, task_creation_title, task_maintenance, task_request, task_title, workspace_request,
)
import updates
import windows_actions
from workspace_window import open_workspace

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / ".runtime"
MODELS = RUNTIME / "models" / "voice"
WORKSPACE = RUNTIME / "workspace"
NOTE_REQUEST = re.compile(r"^(?:take a note|make a note|write a note)[\s,:-]+(.+)$", re.I)
MEDITATION_START = re.compile(r"(?:start (?:a )?meditation(?: timer)?|meditate)(?: (?:for )?(?P<duration>.+))?")
MEDITATION_STOP = {"stop meditation", "stop the meditation", "end meditation", "stop the meditation timer"}
ADHAN_STOP = {"stop adhan", "stop the adhan", "stop azan", "stop the call to prayer"}
CHAIN_JOIN = re.compile(
    r"[, ]*(?P<join>\band(?:[\s,]+then)?\b|\bthen\b|;)[\s,]*"
    r"(?=(?:(?:please|can you|could you|would you)[, ]+)*(?:"
    r"(?:open|launch|go|start|begin|set|stop|end|cancel|clear|close|quit|exit|shut|"
    r"add|create|make|edit|rename|remove|delete|complete|mark|track|log|record|meditate|"
    r"check|read|show|play|pause|resume|skip|next|previous|back|louder|quieter|softer|mute|unmute|lower|raise|increase|decrease|volume|put|turn|take|write|what|when|how|why|tell|deadline|explain|solve|calculate)\b|(?:open|launch|show)(?-i:[A-Z])))",
    re.I,
)
QUOTED_TEXT = re.compile(r'"[^"]*"|“[^”]*”|(?<!\w)\'[^\']*\'(?!\w)')
RATE = 16000
BLOCK = 1280
WAKE_SCORE = 0.5
ADHAN_STOP_MIN_LOGPROB = -0.85
COMMAND_CONFIRMATIONS = {"yes", "yes please", "yes sir", "correct", "that's right", "that is right", "go ahead"}
WAKE_PREFIX = re.compile(r"^\s*(?:hey[\s,]+)?(?:jarvis|jarvice|jervis)\b[\s,.:;!?-]*", re.I)
logger = logging.getLogger("hey-jarvis")


def normalized(text):
    return " ".join(text.casefold().strip(" .!?").split())


def inline_command(transcript):
    match = WAKE_PREFIX.match(transcript)
    return transcript[match.end():].strip() if match else ""


@functools.lru_cache(maxsize=1)
def start_apps():
    program = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = "[Console]::OutputEncoding = New-Object Text.UTF8Encoding; Get-StartApps | ConvertTo-Json -Compress"
    try:
        result = subprocess.run(
            [str(program), "-NoProfile", "-NonInteractive", "-Command", command],
            encoding="utf-8-sig", errors="replace", capture_output=True, check=True,
            timeout=12, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        import json
        entries = json.loads(result.stdout)
        if isinstance(entries, dict):
            entries = [entries]
        return {normalized(app["Name"]): app["AppID"] for app in entries}
    except (OSError, ValueError, subprocess.SubprocessError):
        logger.warning("Could not load the list of installed Windows apps.")
        return {}


def quick_action(text, directory=WORKSPACE):
    command = normalized(text)
    if request := control_request(text):
        return spotify_control(request, start_apps)
    if query := music_query(text):
        return search_play(*query) or "I couldn't match that on Spotify. Try the title and artist."
    if spotify_request(text):
        logger.info("Spotify playback voice command recognized.")
        return open_and_resume(start_apps())
    if command in {"what time is it", "tell me the time", "what is the time"}:
        return time.strftime("It is %I:%M %p.").replace("It is 0", "It is ")
    match = NOTE_REQUEST.fullmatch(text.strip())
    if match:
        with (directory / "Jarvis notes.txt").open("a", encoding="utf-8") as notes:
            notes.write(match[1].strip() + "\n")
        return "I saved the note in your Jarvis workspace."
    return None


def is_chain_command(text):
    command = normalized(text)
    return bool(
        workspace_request(text) or portal_request(text) or college_deadline_request(text)
        or command in STUDY_PROGRESS_COMMANDS
        or command in MEDITATION_STOP or command in ADHAN_STOP or MEDITATION_START.fullmatch(command)
        or cleanup_request(text) or rain_request(text) or video_request(text) or spotify_request(text) or music_query(text) or control_request(text)
        or task_request(text) is not None or task_maintenance(text) is not None
        or TASK_COMPLETE_REQUEST.fullmatch(text.strip(" .!?"))
        or focus_start_request(text) or FOCUS_STOP.fullmatch(command)
        or CHECK_GMAIL.fullmatch(command) or NOTE_REQUEST.fullmatch(text)
        or STUDY_REQUEST.fullmatch(command) or LOG_STUDY.fullmatch(command)
        or windows_actions.parse(text) or question_mode(text)
        or re.match(r"^(?:add|track) (?:a )?(?:college|application)\b", command)
    )


def has_free_text(text):
    task = task_request(text)
    if task is not None:
        return bool(task["title"])
    maintenance = task_maintenance(text)
    if maintenance is not None:
        return bool(maintenance["title"])
    command = normalized(text)
    study = STUDY_REQUEST.fullmatch(command) or LOG_STUDY.fullmatch(command)
    return bool(NOTE_REQUEST.fullmatch(text) or TASK_COMPLETE_REQUEST.fullmatch(text.strip(" .!?"))
                or (study and study["subject"]))


def split_voice_commands(text):
    quoted = [match.span() for match in QUOTED_TEXT.finditer(text)]
    joins = [
        match for match in CHAIN_JOIN.finditer(text)
        if not any(start <= match.start("join") < end for start, end in quoted)
    ]
    commands = []
    start = 0
    for index, match in enumerate(joins):
        left = text[start:match.start()].strip(" ,;")
        end = joins[index + 1].start() if index + 1 < len(joins) else len(text)
        right = text[match.end():end].strip(" ,;")
        if (spotify_request(text[start:end].strip(" ,;"))
                or (music_query(text[start:end].strip(" ,;")) and not music_query(left)
                    and re.match(r"^(?:play|put on|start playing)\b",right,re.I))):
            continue
        if not is_chain_command(left) or not is_chain_command(right):
            continue
        if match["join"].casefold() == "and" and (
            has_free_text(left) or (
                question_mode(left) and question_mode(right)
                and not (college_deadline_request(left) and college_deadline_request(right))
            )
        ):
            continue
        commands.append(left)
        start = match.end()
    commands.append(text[start:].strip(" ,;"))
    return commands


class HandsFree:
    def __init__(self):
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.panel_hidden = threading.Event()
        self.tutor = None
        self.workspace_presence = WorkspacePresence()
        self.frames = queue.Queue(maxsize=160)
        self.alarm_frames = queue.Queue(maxsize=36)
        self.ollama = None
        self.icon = None
        self.dashboard_status = "starting"
        self.last_action_ms = None
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        self.plan = StudentPlan(RUNTIME / "student.sqlite3")
        self.notebook = Notebook(self.plan)
        self.focus_alarm = FocusAlarm(self.plan)
        self.rain = RainPlayer(RUNTIME / "rain")
        self.routines = DailyRoutines(self.plan, self.rain, ROOT / "assets" / "default-adhan.ogg")
        self.gmail = GmailConnection(RUNTIME / "gmail.dpapi")
        self.transcription = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-transcription")
        self.model_lock = threading.Lock()
        self.speech_lock = threading.Lock()
        self.playback_lock = threading.Lock()


    def initialize_audio(self):
        from faster_whisper import WhisperModel
        from openwakeword.model import Model
        from openwakeword.vad import VAD
        from piper import PiperVoice


        logger.info('Loading the wake, speech and audio models')
        self.detector = Model(
            wakeword_models=[str(MODELS / "hey_jarvis_v0.1.onnx")],
            inference_framework="onnx",
            melspec_model_path=str(MODELS / "melspectrogram.onnx"),
            embedding_model_path=str(MODELS / "embedding_model.onnx"),
        )
        self.vad = VAD(model_path=str(MODELS / "silero_vad.onnx"))
        self.alarm_vad = VAD(model_path=str(MODELS / "silero_vad.onnx"))
        self.stt = WhisperModel(str(MODELS / "whisper-base"), device="cpu", compute_type="int8",
                                cpu_threads=2, local_files_only=True)
        self.voice = PiperVoice.load(str(MODELS / "en_GB-alan-medium.onnx"))
        self.greeting = self.render("Yes, sir.")
        self.render("What's the task name?")
        self.render(FOCUS_QUESTION)
        logger.info('Voice models ready')

    def status(self, text):
        self.dashboard_status = text
        if self.icon is not None:
            self.icon.title = "Hey Jarvis · " + text
        logger.info(text)

    def voice_alert(self):
        playback = self.routines.adhan.playback_token()
        if playback is not None:
            return ("adhan", playback)
        deadline = self.focus_alarm.ringing
        return ("focus", deadline) if deadline else None

    def feed(self, frames, _count, _time, _status):
        try:
            alarm = self.voice_alert()
            audio = frames[:, 0].copy()
            if alarm:
                self.alarm_frames.put_nowait((alarm, audio))
            else:
                self.frames.put_nowait(audio)
        except queue.Full:
            pass

    def clear(self):
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                break

    def frame(self, deadline=None, *, alarm=None):
        while not (self.stop.is_set() or self.paused.is_set()) and self.voice_alert() == alarm:
            if deadline is not None and time.monotonic() >= deadline:
                break
            try:
                if not alarm:
                    return self.frames.get(timeout=0.1)
                captured_for, audio = self.alarm_frames.get(timeout=0.1)
                if captured_for == alarm:
                    return audio
            except queue.Empty:
                pass
        return None

    def capture(self, initial=(), *, followup=False, wait=5, silence_blocks=None, alarm=None, max_seconds=8):
        if silence_blocks is None:
            silence_blocks = 6 if followup else 4
        frames = list(initial)
        preroll = deque(maxlen=3)
        started = not followup
        silence = 0
        vad = self.alarm_vad if alarm else self.vad
        deadline = time.monotonic() + (wait if followup else max_seconds)
        if followup:
            vad.reset_states()
        while (audio := self.frame(deadline, alarm=alarm)) is not None:
            active = vad.predict(audio, frame_size=640) >= 0.46
            if not started:
                preroll.append(audio)
                if not active:
                    continue
                started = True
                frames.extend(preroll)
                deadline = time.monotonic() + max_seconds
                continue
            frames.append(audio)
            silence = 0 if active else silence + 1
            if silence >= silence_blocks:
                break
        if (not started or not frames or self.paused.is_set() or self.stop.is_set()
                or self.voice_alert() != alarm):
            return None
        return np.concatenate(frames)

    def transcribe(self, audio, *, dictating=False, hotwords=None, min_logprob=None):
        if audio is None or self.paused.is_set() or self.stop.is_set():
            return ""
        samples = audio.astype(np.float32) / 32768
        if hotwords is None and not dictating:
            hotwords = (
                "Hey Jarvis, add a task, add a new task, create a task, My Workspace, study progress, "
                "start a focus timer, stop the focus timer, "
                "solve this, help me with part of my screen, "
                "start meditation for five minutes, stop meditation, stop the adhan, "
                "clear distractions, open my workspace and, start a timer, check my Gmail, log study time, "
                "Spotify, play something by, open Spotify and play, pause, resume, skip, next, back, previous, mute, unmute, louder, quieter, volume up, volume down, "
                "play rain sounds, pause rain sounds, play background video, stop background video, "
                "open ChatGPT, open Instagram, "
                "college application deadline, open the college portal, "
                "website, dot com, Notepad, Calculator, Chrome, Excel"
            )
        segments, _ = self.stt.transcribe(
            samples, language="en", beam_size=1, without_timestamps=True,
            condition_on_previous_text=False,
            hotwords=hotwords,
        )
        words = []
        for segment in segments:
            if min_logprob is not None and segment.avg_logprob < min_logprob:
                return ""
            words.append(segment.text.strip())
        return " ".join(words).strip()

    @functools.lru_cache(maxsize=12)
    def render(self, text):
        with self.speech_lock:
            parts = list(self.voice.synthesize(text))
        return np.concatenate([part.audio_int16_array for part in parts]), parts[0].sample_rate

    def play(self, audio, *, automatic=False):
        with self.playback_lock:
            if self.stop.is_set() or (self.paused.is_set() and not automatic):
                return
            sd.play(*audio, blocking=True)
        self.clear()

    def speak(self, text):
        if text:
            self.play(self.render(text[:480]))

    def speak_meditation(self, text):
        if self.stop.is_set() or not hasattr(self, "voice"):
            return False
        try:
            self.play(self.render(text), automatic=True)
            return True
        except (OSError, RuntimeError, ValueError, sd.PortAudioError):
            logger.warning("Could not speak the meditation completion message.", exc_info=True)
            return False

    def approve(self, prompt):
        try:
            arguments = ast.literal_eval(prompt.split(" with args ", 1)[1].removesuffix("?"))
            command = arguments["command"]
        except (SyntaxError, ValueError, KeyError, IndexError, TypeError):
            return False
        if not isinstance(command, str) or len(command) > 220:
            self.speak("Please use the interactive voice shortcut for that command.")
            return False
        self.speak(f"Proposed Windows command: {command}. Say confirm command to run it, or cancel.")
        return normalized(self.transcribe(self.capture(followup=True))) == "confirm command"

    def engine(self):
        from openjarvis.engine.ollama import OllamaEngine

        model = MODEL
        primary = OllamaEngine(host="http://127.0.0.1:11434", timeout=45)
        if primary.health() and model in primary.list_models():
            return primary
        endpoint = "http://127.0.0.1:11436"
        engine = OllamaEngine(host=endpoint, timeout=45)
        with self.model_lock:
            if not engine.health() and (self.ollama is None or self.ollama.poll() is not None):
                ollama = os.environ.get("JARVIS_OLLAMA_EXE")
                if not ollama:
                    raise FileNotFoundError("Set up Ollama with Setup-Jarvis.ps1.")
                self.ollama = subprocess.Popen(
                    [ollama, "serve"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    env={**os.environ, "OLLAMA_HOST": endpoint, "OLLAMA_CONTEXT_LENGTH": "4096",
                         "OLLAMA_KEEP_ALIVE": "30m"},
                )
        deadline = time.monotonic() + 40
        while not self.stop.is_set() and time.monotonic() < deadline:
            if engine.health() and model in engine.list_models():
                return engine
            self.stop.wait(0.45)
        raise RuntimeError("The local language model is starting. Try again in a moment.")

    def prepare(self):
        # Populate the Windows app index and start the local engine before the first request.
        threading.Thread(target=start_apps, name="installed-app-index", daemon=True).start()
        try:
            engine = self.engine()
            try:
                engine.generate([], model=MODEL, max_tokens=1, num_ctx=4096)
            finally:
                engine.close()
            logger.info("Local OpenJarvis model is ready")
        except Exception:
            logger.warning("Local OpenJarvis model is not ready yet", exc_info=True)

    def direct_action(self, text):
        started = time.perf_counter()
        command = normalized(text)
        if DISMISS.fullmatch(command):
            result = "Closed." if self.tutor and self.tutor.dismiss() else "No explanation is open."
        elif command in MEDITATION_STOP:
            result = self.routines.stop_meditation()
        elif command in ADHAN_STOP:
            result = "Adhan stopped." if self.routines.adhan.stop() else "The adhan has ended."
        elif meditation := MEDITATION_START.fullmatch(command):
            try:
                duration = meditation["duration"]
                result = self.routines.start_meditation(focus_minutes(duration) if duration else 5)
                open_workspace()
            except ValueError as error:
                result = str(error)
        elif cleanup_request(text):
            result = run_cleanup()
        elif media_command := rain_request(text) or video_request(text):
            try:
                kind = "audio" if rain_request(text) else "video"
                result = self.rain.control(media_command, kind=kind)
            except ValueError as error:
                result = str(error)
        else:
            result = self.gmail.voice(normalized(text), URL) or self.plan.voice(text) or quick_action(text)
        if result is None and windows_actions.parse(text):
            result = windows_actions.run(text, start_apps(), WORKSPACE)
        if result is not None:
            self.last_action_ms = max(1, round((time.perf_counter() - started) * 1000))
            logger.info("Direct action handled in %d ms", self.last_action_ms)
        return result

    def answer_study_question(self, text, mode):
        if mode == "tutor":
            if self.tutor:
                try:
                    self.tutor.teach(text)
                    return
                except ValueError as error:
                    self.speak(str(error))
                    return
                except Exception:
                    logger.exception("Screen tutor unavailable.")
                    self.speak("I couldn't show the steps. Please bring the question to the front and try again.")
                    return
            mode = "screen"
        self.status("reading screen" if mode == "screen" else "answering")
        started = time.perf_counter()

        def speak_answer(part):
            if self.dashboard_status != "speaking":
                self.last_action_ms = max(1, round((time.perf_counter() - started) * 1000))
                self.status("speaking")
            self.speak(part)

        def cancelled():
            return self.stop.is_set() or self.paused.is_set()

        async def answer():
            image = capture_window() if mode == "screen" else None
            engine = self.engine()
            try:
                return await stream_answer(engine, text, image, speak_answer, cancelled)
            finally:
                engine.close()

        try:
            if not asyncio.run(answer()) and not cancelled():
                self.speak("I didn't get an answer. Try asking a shorter question.")
        except ValueError as error:
            self.speak(str(error))
        except Exception:
            logger.warning("Local study answer failed.", exc_info=True)
            self.speak("I couldn't get an answer from the local model. Try again in a moment.")

    def delegate(self, text):
        from openjarvis.agents.orchestrator import OrchestratorAgent
        from openjarvis.core.config import load_config
        from openjarvis.core.events import EventBus
        from openjarvis.security import setup_security
        from openjarvis.security.runtime import agent_security_kwargs, wire_agent_security
        from openjarvis.tools.file_read import FileReadTool
        from openjarvis.tools.file_write import FileWriteTool
        from openjarvis.tools.shell_exec import ShellExecTool

        config = load_config()
        config.security.allowed_dirs = [str(WORKSPACE)]
        bus = EventBus(record_history=False)
        security = setup_security(config, self.engine(), bus)
        agent = OrchestratorAgent(
            security.engine, MODEL, bus=bus,
            tools=[FileReadTool(allowed_dirs=[str(WORKSPACE)]),
                   FileWriteTool(allowed_dirs=[str(WORKSPACE)]), ShellExecTool()],
            system_prompt=config.agent.default_system_prompt,
            max_turns=3, max_tokens=96, temperature=0.2, parallel_tools=False,
            interactive=True, confirm_callback=self.approve,
            **agent_security_kwargs(OrchestratorAgent, capability_policy=security.capability_policy,
                                    rate_limiter=security.rate_limiter, agent_id="orchestrator"),
        )
        wire_agent_security(agent, bus=bus, capability_policy=security.capability_policy,
                            rate_limiter=security.rate_limiter, agent_id="orchestrator")
        agent._engine_options = {"num_ctx": 4096}
        return agent.run(text).content

    def followup_reply(self, prompt, *, status="waiting for task name", silence_blocks=None,
                       wait=12, dictating=True):
        self.status(status)
        self.speak(prompt)
        reply = self.transcribe(
            self.capture(followup=True, wait=wait, silence_blocks=silence_blocks), dictating=dictating
        )
        if self.stop.is_set() or self.paused.is_set():
            return None
        return inline_command(reply) if WAKE_PREFIX.match(reply) else reply

    def collect_focus_duration(self):
        prompt = FOCUS_QUESTION
        for _ in range(2):
            reply = self.followup_reply(prompt, status="waiting for focus duration", silence_blocks=9)
            if reply is None:
                return None
            if not reply:
                return "I didn't hear a duration. Say start a focus timer to try again."
            command = normalized(reply)
            if command in CANCEL_WORDS:
                return "Focus timer setup cancelled."
            if FOCUS_STOP.fullmatch(command):
                return self.direct_action(command)
            repeated = focus_start_request(reply)
            duration = repeated["duration"] if repeated else reply
            if not duration:
                continue
            try:
                return self.plan.start_focus(duration)
            except ValueError as error:
                prompt = str(error)
        return "Say start a focus timer and give me a duration from 1 minute to 3 hours."

    def collect_task_name(self, request):
        prompt = "What's the task name?"
        for _ in range(2):
            reply = self.followup_reply(prompt, wait=9, silence_blocks=8)
            if reply is None:
                return None
            if normalized(reply) in CANCEL_WORDS:
                return "Task cancelled."
            repeated = task_request(reply)
            name = repeated["title"] if repeated is not None else task_creation_title(reply)
            if name:
                started = time.perf_counter()
                self.plan.save_task({**request, "title": name})
                self.last_action_ms = max(1, round((time.perf_counter() - started) * 1000))
                logger.info("Task saved after spoken follow-up")
                return f"Added {name} to your tasks."
            prompt = "What should I call the task?"
        return "I didn't catch the task name. Say add a task to try again."

    def change_named_task(self, request):
        action, title = request["action"], request["title"]
        if not title:
            reply = self.followup_reply(f"Which task would you like to {action}?")
            if reply is None:
                return None
            if normalized(reply) in CANCEL_WORDS:
                return "Cancelled."
            title = task_title(reply)
            if not title:
                return "I didn't catch the task name."
        task, message = self.plan.find_task(title)
        if task is None:
            return message
        current_title = task["title"]
        if action == "remove":
            changed = self.plan.remove_task(task)
            success = f"Removed {current_title}."
        else:
            new_title = request["new_title"]
            if not new_title:
                reply = self.followup_reply("What's the new task name?")
                if reply is None:
                    return None
                if normalized(reply) in CANCEL_WORDS:
                    return "Edit cancelled."
                new_title = task_title(reply)
                if not new_title:
                    return "I didn't catch the new task name."
            changed = self.plan.rename_task(task, new_title)
            success = f"Renamed {current_title} to {new_title}."
        return success if changed else "That task changed. Please try again."

    def exchange(self, initial):
        self.status("activated")
        same_breath = self.capture(initial, silence_blocks=8)
        pending = self.transcription.submit(self.transcribe, same_breath)
        self.play(self.greeting)
        heard = pending.result()
        text = inline_command(heard)
        if not text and (question_mode(heard) == "tutor" or DISMISS.fullmatch(normalized(heard))
                         or task_request(heard) is not None or rain_request(heard) or video_request(heard) or spotify_request(heard) or music_query(heard) or control_request(heard)
                         or MEDITATION_START.fullmatch(normalized(heard)) or normalized(heard) in MEDITATION_STOP | ADHAN_STOP):
            text = heard
        if not text:
            self.status("waiting for command")
            reply = self.transcribe(self.capture(followup=True, silence_blocks=8))
            text = inline_command(reply) if WAKE_PREFIX.match(reply) else reply
        if not text or self.stop.is_set() or self.paused.is_set():
            return
        self.run_voice_commands(text)

    def run_voice_commands(self, text, *, allow_confirmation=True):
        if normalized(text) in CANCEL_WORDS:
            return
        commands = split_voice_commands(text)
        for index, command in enumerate(commands):
            if self.stop.is_set() or self.paused.is_set():
                break
            # Clear distractions already preserves or opens the workspace.
            if (workspace_request(command) and index + 1 < len(commands)
                    and cleanup_request(commands[index + 1])):
                continue
            self.execute_voice_command(command, allow_confirmation=allow_confirmation)

    def play_music(self, query):
        result = search_play(*query)
        if result:
            self.speak(result)
            return
        reply = self.followup_reply("I couldn't match that on Spotify. Which song or artist?",
                                    status="waiting for music", wait=9, silence_blocks=9)
        if not reply or normalized(reply) in CANCEL_WORDS | {"no", "stop", "never mind"}:
            return
        retry = music_query(reply) or music_query("play " + reply)
        if retry and not retry[0] and query[0] and re.match(r"^(by|from) ",reply,re.I):
            retry = (query[0], retry[1])
        self.speak((search_play(*retry) if retry else None) or "I couldn't find a match. Check Spotify.")

    def clarify_command(self, text):
        suggestion = interpret(text)
        if suggestion and normalized(suggestion) != normalized(text):
            reply = self.followup_reply(f"Did you want me to {suggestion}?",
                                        status="confirming request", wait=8, dictating=False)
            if not reply:
                return
            answer = normalized(reply)
            if answer in COMMAND_CONFIRMATIONS:
                self.execute_voice_command(suggestion, allow_confirmation=False)
            elif answer not in CANCEL_WORDS | {"no", "no thanks", "no thank you"}:
                self.run_voice_commands(reply, allow_confirmation=False)
            return
        heard = text[:240].rstrip(" .!?")
        reply = self.followup_reply(
            f"Did you say {heard}? Say yes to continue, or repeat your command.",
            status="confirming command", wait=8, silence_blocks=8, dictating=False,
        )
        if reply is None:
            return
        answer = normalized(reply.replace(",", " "))
        if answer in COMMAND_CONFIRMATIONS:
            self.speak("Working on it.")
            self.speak(self.delegate(text) or "I could not finish that request.")
        elif answer in CANCEL_WORDS or answer in {"no", "no thanks", "no thank you"}:
            self.speak("Cancelled.")
        elif answer:
            self.run_voice_commands(reply, allow_confirmation=False)
        else:
            self.speak("I didn't hear a reply. Please try again.")

    def execute_voice_command(self, text, *, allow_confirmation=True):
        self.status("working")
        try:
            if request := control_request(text):
                self.speak(spotify_control(request, start_apps))
                return
            query = music_query(text)
            if query and not (rain_request(text) or video_request(text)):
                self.play_music(query)
                return
            focus = focus_start_request(text)
            if focus and not focus["duration"]:
                self.speak(self.collect_focus_duration())
                return
            task = task_request(text)
            maintenance = task_maintenance(text)
            if task is not None and not task["title"]:
                result = self.collect_task_name(task)
                if result:
                    self.speak(result)
                return
            if maintenance is not None:
                result = self.change_named_task(maintenance)
                if result:
                    self.speak(result)
                return
            result = self.direct_action(text)
            if result is None:
                mode = question_mode(text)
                if mode and not re.match(r"^(?:do you mind|is it possible|how about playing)\b",text,re.I):
                    self.answer_study_question(text, mode)
                    return
                if allow_confirmation:
                    self.clarify_command(text)
                else:
                    self.speak("I didn't recognize that command. Please try again.")
                return
            self.speak(result)
        except FileNotFoundError:
            self.speak("Windows couldn't find that app. Try its name in the Start menu.")
        except PermissionError:
            self.speak("Windows denied access for that action.")
        except Exception:
            logger.warning("A voice action did not complete.", exc_info=True)
            self.speak("I could not complete that request.")

    def listen_for_alarm_stop(self):
        previous_alarm = None
        tail = None
        while not self.stop.is_set():
            alarm = self.voice_alert()
            if alarm != previous_alarm or self.paused.is_set():
                previous_alarm, tail = alarm, None
            if not alarm or self.paused.is_set():
                self.stop.wait(0.12)
                continue
            kind, playback = alarm
            try:
                audio = self.capture(followup=True, wait=3, silence_blocks=5, alarm=alarm,
                                     max_seconds=1.6 if kind == "adhan" else 2.4)
                if audio is None:
                    tail = None
                    continue
                if kind == "adhan":
                    # Overlap short windows so the recitation cannot split a spoken Stop at a window boundary.
                    samples = np.concatenate((tail, audio)) if tail is not None else audio
                    tail = audio[-5 * BLOCK:]
                    heard = self.transcribe(samples, hotwords="Stop. Stop the adhan.",
                                            min_logprob=ADHAN_STOP_MIN_LOGPROB)
                else:
                    heard = self.transcribe(audio, hotwords="Stop. Stop the alarm.")
                if self.paused.is_set() or self.stop.is_set() or self.voice_alert() != alarm:
                    continue
                command = inline_command(heard) or heard
                if kind == "adhan":
                    words = normalized(command.replace(",", " ")).removeprefix("please ").removesuffix(" please")
                    requested = words in ADHAN_STOP or words in {"stop", "stop it"}
                    if requested and self.routines.adhan.stop(playback=playback):
                        logger.info("Adhan stopped by voice.")
                elif alarm_stop_request(command) and self.focus_alarm.dismiss(playback):
                    logger.info("Focus alarm stopped by voice.")
            except Exception:
                logger.warning("Could not listen for alert dismissal.", exc_info=True)
                self.stop.wait(0.5)

    def listen(self):
        try:
            self.initialize_audio()
            threading.Thread(target=self.listen_for_alarm_stop, name="jarvis-alarm-voice", daemon=True).start()
            while not self.stop.is_set():
                if self.paused.is_set():
                    self.status("paused")
                    while self.paused.is_set() and not self.stop.wait(0.1):
                        pass
                    continue
                self.clear()
                self.detector.reset()
                self.vad.reset_states()
                recent = deque(maxlen=22)
                with sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1,
                                    dtype="int16", callback=self.feed):
                    self.status("listening for Hey Jarvis")
                    while not self.stop.is_set() and not self.paused.is_set():
                        audio = self.frame()
                        if self.voice_alert():
                            self.clear()
                            self.detector.reset()
                            recent.clear()
                            while self.voice_alert() and not self.paused.is_set() and not self.stop.wait(0.1):
                                pass
                            continue
                        if audio is None:
                            continue
                        recent.append(audio)
                        scores = self.detector.predict(audio)
                        if max(scores.values(), default=0) < WAKE_SCORE:
                            continue
                        self.vad.reset_states()
                        self.exchange(tuple(recent))
                        self.clear()
                        self.detector.reset()
                        recent.clear()
                        self.status("listening for Hey Jarvis")
        except Exception:
            self.status("microphone or audio error")
            logger.exception("Hands-free audio stopped.")
        finally:
            self.stop_ollama()

    def remind_about_study(self):
        while not self.stop.is_set():
            try:
                if self.icon.visible:
                    streak = self.plan.claim_study_reminder()
                    if streak:
                        self.icon.notify(f"Log study time today to keep your {streak}-day streak.", "Jarvis study streak")
            except OSError:
                logger.warning("Could not show the study streak reminder.", exc_info=True)
            except sqlite3.Error:
                logger.warning("Could not check the study streak reminder.", exc_info=True)
            self.stop.wait(30)

    def stop_ollama(self):
        if self.ollama is not None and self.ollama.poll() is None:
            try:
                self.ollama.terminate()
            except OSError:
                pass

    def toggle_pause(self, icon, _item):
        if self.paused.is_set():
            self.paused.clear()
        else:
            self.paused.set()
        if icon is not None:
            icon.update_menu()

    def toggle_panel(self, icon, _item):
        if self.panel_hidden.is_set():
            self.panel_hidden.clear()
        else:
            self.panel_hidden.set()
        if icon is not None:
            icon.update_menu()

    def open_dashboard(self, _icon=None, _item=None):
        open_workspace()

    def quit(self, icon, _item):
        self.stop.set()
        icon.stop()


def main():
    import pystray
    from PIL import Image, ImageDraw, ImageFont

    RUNTIME.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[RotatingFileHandler(RUNTIME / "handsfree.log", maxBytes=240000,
                                      backupCount=1, encoding="utf-8")],
    )
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    mutex = kernel.CreateMutexW(None, False, "Local\\OpenJarvisHandsFree")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(mutex)
        return

    try:
        app = HandsFree()
        icon = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(icon)
        draw.ellipse((3, 3, 60, 60), fill="#161616", outline="#d9d9d9", width=3)
        draw.text((32, 31), "J", font=ImageFont.load_default(size=32), fill="white", anchor="mm")
        app.icon = pystray.Icon(
            "hey-jarvis", icon, "Jarvis Student Assistant · starting",
            menu=pystray.Menu(
                pystray.MenuItem("Open My Workspace", app.open_dashboard, default=True),
                pystray.MenuItem(lambda _item: "Show floating panel" if app.panel_hidden.is_set()
                                 else "Hide floating panel", app.toggle_panel),
                pystray.MenuItem(lambda _item: "Resume listening" if app.paused.is_set()
                                 else "Pause listening", app.toggle_pause),
                pystray.MenuItem("Stop adhan", lambda *_: app.routines.adhan.stop()),
                pystray.MenuItem("Check for updates", lambda *_: threading.Thread(
                    target=updates.check, args=(app,), daemon=True).start()),
                pystray.MenuItem("Quit Hey Jarvis", app.quit),
            ),
        )
        dashboard = serve(app.plan, app, gmail=app.gmail, presence=app.workspace_presence,
                          rain=app.rain, routines=app.routines, notebook=app.notebook)
        logger.info("My Workspace ready at %s", URL)
        worker = threading.Thread(target=app.listen, daemon=True)
        worker.start()
        threading.Thread(target=updates.schedule, args=(app,), daemon=True).start()
        threading.Thread(target=app.focus_alarm.run, args=(app.stop,),
                         name="jarvis-focus-alarm", daemon=True).start()
        threading.Thread(target=app.prepare, name="jarvis-model-preparation", daemon=True).start()
        threading.Thread(target=app.remind_about_study, name="jarvis-study-reminder", daemon=True).start()
        routine_worker = threading.Thread(target=app.routines.run, args=(app.stop, app.icon.notify, app.speak_meditation),
                                          name="jarvis-daily-routines", daemon=True)
        routine_worker.start()
        audio_monitor = threading.Thread(target=watch_external_audio, args=(app.stop, app.rain.set_external_audio),
                                         name="jarvis-external-audio", daemon=True)
        audio_monitor.start()
        try:
            try:
                panel = FloatingPanel(app)
            except Exception:
                logger.exception("The floating panel couldn't start.")
                app.icon.run()
            else:
                app.icon.run_detached()
                panel.run()
        finally:
            app.stop.set()
            app.icon.stop()
            worker.join(timeout=2)
            routine_worker.join(timeout=2)
            audio_monitor.join(timeout=2)
            dashboard.shutdown()
            dashboard.server_close()
            app.transcription.shutdown(wait=False, cancel_futures=True)
            app.rain.close()
            app.stop_ollama()
    except Exception:
        logger.exception("Hands-free Jarvis could not start.")
        raise
    finally:
        kernel.CloseHandle(mutex)


if __name__ == "__main__":
    main()
