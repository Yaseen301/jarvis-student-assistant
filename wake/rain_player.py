"""Play the local playlist audio through Jarvis's Windows audio output."""

from contextlib import closing
from dataclasses import dataclass
import logging
from pathlib import Path
import re
from threading import Condition, Thread
from time import monotonic

import sounddevice as sd

logger = logging.getLogger("hey-jarvis")
SAMPLE_RATE = 48000
RAIN_COMMAND = re.compile(
    r"(?:(?:please|can you|could you|would you) )*"
    r"(?:(?P<action>start|play|resume|pause|stop|put on|turn on|turn off)(?: playing)? )?"
    r"(?:(?:the|some|my) )?(?:rain(?:ing|['’]?s)?|reign|brain)"
    r"(?:[- ]+(?:sounds?|songs?|audio|noise|video)){0,2}"
    r"(?: (?:in the background|for me|please|now))*"
)


VIDEO_COMMAND = re.compile(
    r"(?:(?:please|can you|could you|would you) )*"
    r"(?P<action>start|play|resume|pause|stop|put on|turn on|turn off) "
    r"(?:(?:the|my) )?(?:background video)(?: (?:please|now|for me))*"
)


def media_command(pattern, text):
    command = " ".join(text.casefold().strip(" .!?,").replace(",", " ").split())
    match = pattern.fullmatch(command)
    if match:
        return {"pause": "pause", "stop": "stop", "turn off": "stop"}.get(match["action"], "play")
    return None


def rain_request(text):
    return media_command(RAIN_COMMAND, text)


def video_request(text):
    return media_command(VIDEO_COMMAND, text)


@dataclass(frozen=True)
class Track:
    path: Path
    duration: float
    kind: str

    def summary(self):
        return {"id": self.path.name, "title": self.path.stem, "duration": self.duration, "kind": self.kind}


class RainPlayer:
    def __init__(self, directory):
        self.directory = directory
        self.condition = Condition()
        self.tracks = {}
        self.selected = None
        self.position = 0.0
        self.volume = 35
        self.playing = False
        self.revision = 0
        self.audio_revision = None
        self.output_latency = 0.0
        self.ready = False
        self.closed = False
        self.error = ""
        self.worker = Thread(target=self.run, daemon=True, name="jarvis-rain-player")
        self.worker.start()

    def snapshot(self):
        with self.condition:
            return {
                "tracks": [track.summary() for track in self.tracks.values()],
                "selected": self.selected,
                "position": self.position,
                "volume": self.volume,
                "playing": self.playing,
                "buffering": self.playing and self.audio_revision != self.revision,
                "revision": self.revision,
                "output_latency": self.output_latency,
                "sampled_at": monotonic(),
                "ready": self.ready,
                "error": self.error,
            }

    def video_path(self, track_id):
        with self.condition:
            track = self.tracks.get(track_id)
            return track.path if track and track.kind == "video" else None

    def control(self, command, *, track=None, position=None, volume=None, kind=None):
        with self.condition:
            if not self.ready:
                self.condition.wait_for(lambda: self.ready or self.closed, timeout=2)
            if self.closed or not self.ready:
                raise ValueError("The playlist is still loading.")
            if not self.tracks:
                raise ValueError("Add a local track to the playlist first.")
            if kind and track is None and self.tracks[self.selected].kind != kind:
                if command != "play":
                    return "That playlist item is idle."
                track = next((key for key, item in self.tracks.items() if item.kind == kind), None)
                if track is None:
                    raise ValueError("That media type is unavailable in the playlist.")
            if command == "play":
                target = self.selected if track is None else track
                if not isinstance(target, str) or target not in self.tracks:
                    raise ValueError("Choose a track from the playlist.")
                if target != self.selected or self.position >= self.tracks[target].duration:
                    self.selected, self.position = target, 0.0
                    self.revision += 1
                self.error = ""
                self.playing = True
                message = "Playing the background video." if self.tracks[target].kind == "video" else "Playing rain sounds."
            elif command == "pause":
                self.playing = False
                self.audio_revision = None
                message = "Background video paused." if self.tracks[self.selected].kind == "video" else "Rain sounds paused."
            elif command == "stop":
                self.playing, self.position = False, 0.0
                self.revision += 1
                message = "Background video stopped." if self.tracks[self.selected].kind == "video" else "Rain sounds stopped."
            elif command == "seek":
                duration = self.tracks[self.selected].duration
                if type(position) not in (int, float) or not 0 <= position <= duration:
                    raise ValueError("Choose a position within the track.")
                self.position = float(position)
                self.revision += 1
                if self.position == duration:
                    self.playing = False
                message = "Position updated."
            elif command == "volume":
                if type(volume) is not int or not 0 <= volume <= 100:
                    raise ValueError("Choose a volume from 0 to 100.")
                self.volume = volume
                message = "Volume updated."
            else:
                raise ValueError("Choose a playlist control.")
            self.condition.notify_all()
            return message

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.worker.join(timeout=2)

    def run(self):
        try:
            import av

            tracks = self.read_playlist(av)
        except (ImportError, OSError):
            logger.exception("Could not load the local playlist.")
            tracks = {}
        with self.condition:
            self.tracks = tracks
            self.selected = next(iter(tracks), None)
            self.ready = True
            self.condition.notify_all()
        if not tracks:
            return

        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.closed or self.playing)
                if self.closed:
                    return
                track, position, revision = self.tracks[self.selected], self.position, self.revision
            try:
                finished = self.stream_track(av, track, position, revision)
            except (av.FFmpegError, sd.PortAudioError, OSError, ValueError):
                logger.exception("Could not play the local track.")
                with self.condition:
                    if self.revision == revision:
                        self.playing = False
                        self.error = "Could not play this item. Check the Windows audio output and try again."
                continue
            if finished:
                with self.condition:
                    if self.revision == revision:
                        self.position = track.duration
                        self.playing = False

    def read_playlist(self, av):
        tracks = {}
        if not self.directory.is_dir():
            return tracks
        paths = sorted(self.directory.iterdir(), key=lambda file: (file.suffix.casefold() != ".mp3", file.name.casefold()))
        for path in paths:
            suffix = path.suffix.casefold()
            if not path.is_file() or suffix not in {".mp3", ".mp4"}:
                continue
            try:
                with av.open(str(path)) as source:
                    audio = source.streams.audio[0]
                    duration = float(audio.duration * audio.time_base) if audio.duration else 0.0
                    kind = "video" if suffix == ".mp4" else "audio"
                    if duration > 0 and (kind == "audio" or source.streams.video):
                        tracks[path.name] = Track(path, duration, kind)
            except (av.FFmpegError, OSError, IndexError):
                logger.warning("Could not read local track %s", path.name, exc_info=True)
        return tracks

    def stream_track(self, av, track, position, revision):
        output = None
        with closing(audio_chunks(av, track.path, position)) as chunks:
            try:
                while True:
                    with self.condition:
                        if self.closed or self.revision != revision:
                            return False
                        playing, volume = self.playing, self.volume
                    if not playing:
                        if output is not None:
                            output.abort()
                            output.close()
                            output = None
                        with self.condition:
                            self.condition.wait_for(lambda: self.closed or self.revision != revision or self.playing)
                        continue

                    pcm = next(chunks, None)
                    if pcm is None:
                        if output is not None:
                            output.stop()
                        return True
                    if output is None:
                        output = sd.OutputStream(samplerate=SAMPLE_RATE, channels=2, dtype="float32", latency="low")
                        output.start()
                    output.write(pcm * (volume / 100))
                    with self.condition:
                        if self.revision == revision:
                            self.position = min(track.duration, self.position + len(pcm) / SAMPLE_RATE)
                            if self.playing:
                                self.audio_revision = revision
                                self.output_latency = output.latency
            finally:
                if output is not None:
                    output.close()


def audio_chunks(av, path, start):
    """Decode only the audio stream and keep a small PCM buffer."""
    with av.open(str(path)) as source:
        audio = source.streams.audio[0]
        origin = audio.start_time or 0
        if start:
            source.flags |= av.container.Flags.fast_seek.value
            source.seek(origin + int(start / audio.time_base), stream=audio)
        origin_seconds = float(origin * audio.time_base)
        resampler = av.AudioResampler(format="flt", layout="stereo", rate=SAMPLE_RATE)
        for frame in source.decode(audio):
            for chunk in resampler.resample(frame):
                offset = 0 if chunk.time is None else max(0, round((start - (chunk.time - origin_seconds)) * SAMPLE_RATE))
                if offset < chunk.samples:
                    yield chunk.to_ndarray().reshape(-1, 2)[offset:]
        for chunk in resampler.resample(None):
            yield chunk.to_ndarray().reshape(-1, 2)
