"""Play the local playlist audio through Jarvis's Windows audio output."""

from contextlib import closing
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
from threading import Condition, Lock, Thread
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

import sounddevice as sd

from playlist_files import MEDIA_EXTENSIONS, VIDEO_TYPES, pick_media_files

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
    has_audio: bool

    def summary(self, key):
        return {"id": key, "title": self.path.stem, "duration": self.duration, "kind": self.kind}


def track_key(path):
    return "linked-" + uuid5(NAMESPACE_URL, path.as_uri().casefold()).hex


def file_identity(path):
    try:
        stat = path.stat()
        return (stat.st_dev, stat.st_ino) if stat.st_ino else path
    except OSError:
        return path


class RainPlayer:
    def __init__(self, directory):
        self.directory = directory
        self.drive_root = Path(directory.resolve().anchor)
        self.catalog = directory.parent / "playlist.json"
        self.linked_paths = []
        self.picker_lock = Lock()
        self.condition = Condition()
        self.tracks = {}
        self.selected = None
        self.position = 0.0
        self.volume = 35
        self.quiet_reasons = set()
        self.playing = False
        self.external_audio = False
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
            playing = self.playback_active
            return {
                "tracks": [track.summary(key) for key, track in self.tracks.items()],
                "selected": self.selected,
                "position": self.position,
                "volume": self.volume,
                "playing": playing,
                "paused_for_audio": self.playing and self.external_audio,
                "buffering": playing and self.audio_revision != self.revision,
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

    def add_media(self):
        if not self.picker_lock.acquire(blocking=False):
            raise ValueError("The Windows media picker is already open.")
        try:
            files = pick_media_files(self.drive_root)
            if not files:
                return ""
            return self.link_media(files)
        finally:
            self.picker_lock.release()

    def link_media(self, files):
        import av

        with self.condition:
            if not self.ready or self.closed:
                raise ValueError("The playlist is still loading. Try Add media again.")
            existing = tuple(self.tracks.values())
        identities = {file_identity(track.path) for track in existing}
        added = {}
        unavailable = 0
        duplicates = 0
        for file in files:
            try:
                path = self.media_path(file)
                identity = file_identity(path)
                if identity in identities:
                    duplicates += 1
                    continue
                track = self.read_track(av, path)
            except (ValueError, OSError, av.FFmpegError):
                unavailable += 1
                continue
            identities.add(identity)
            added[track_key(path)] = track

        if added:
            linked_paths = list(dict.fromkeys([*self.linked_paths, *(item.path for item in added.values())]))
            try:
                self.catalog.parent.mkdir(parents=True, exist_ok=True)
                draft = self.catalog.with_suffix(".tmp")
                draft.write_text(json.dumps([str(path) for path in linked_paths], ensure_ascii=False), encoding="utf-8")
                draft.replace(self.catalog)
            except OSError as exc:
                raise ValueError("Could not save the playlist. Check that the drive is writable.") from exc
            with self.condition:
                self.linked_paths = linked_paths
                self.tracks.update(added)
                if self.selected is None:
                    self.selected = next(iter(added))

        messages = []
        if added:
            messages.append(f"Added {len(added)} {'file' if len(added) == 1 else 'files'}.")
        if duplicates:
            messages.append(f"Already in the playlist: {duplicates}.")
        if unavailable:
            drive = self.drive_root.drive or str(self.drive_root)
            message = f"Choose supported media files on {drive}."
            if not added and not duplicates:
                raise ValueError(message)
            messages.append(f"Skipped {unavailable}. {message}")
        return " ".join(messages)

    def media_path(self, file):
        path = Path(file)
        if not path.is_absolute():
            raise ValueError("Choose a local media file.")
        path = path.resolve(strict=True)
        if Path(path.anchor) != self.drive_root or path.suffix.casefold() not in MEDIA_EXTENSIONS or not path.is_file():
            raise ValueError("Choose a supported media file on the workspace drive.")
        return path

    def control(self, command, *, track=None, position=None, volume=None, kind=None):
        with self.condition:
            if not self.ready:
                self.condition.wait_for(lambda: self.ready or self.closed, timeout=2)
            if self.closed or not self.ready:
                raise ValueError("The playlist is still loading.")
            if not self.tracks:
                raise ValueError("Add a local track to the playlist first.")
            if kind == "audio" and track is None and command == "play":
                current = self.tracks[self.selected]
                if current.kind != "audio" or "rain" not in current.path.stem.casefold():
                    track = next((key for key, item in self.tracks.items()
                                  if item.kind == "audio" and "rain" in item.path.stem.casefold()), None)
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
                if self.external_audio:
                    message = "The playlist will play when the other audio stops."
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

    @property
    def playback_active(self):
        return self.playing and not self.external_audio

    def set_external_audio(self, active):
        with self.condition:
            if self.external_audio == active:
                return
            if active and self.playing:
                if self.tracks[self.selected].has_audio and self.audio_revision == self.revision:
                    # Resume from the last audible frame. The output buffer is discarded on interruption.
                    self.position = max(0.0, self.position - self.output_latency)
                self.revision += 1
                self.audio_revision = None
            self.external_audio = active
            self.condition.notify_all()

    def quiet(self, reason, enabled):
        with self.condition:
            if enabled:
                self.quiet_reasons.add(reason)
            else:
                self.quiet_reasons.discard(reason)

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.worker.join(timeout=2)

    def run(self):
        try:
            import av
        except ImportError:
            logger.exception("Could not load local media support.")
            return
        try:
            tracks = self.read_playlist(av)
        except OSError:
            logger.exception("Could not load the local playlist.")
            tracks = {}
        with self.condition:
            self.tracks = tracks
            self.selected = next(iter(tracks), None)
            self.ready = True
            self.condition.notify_all()
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.closed or self.playback_active)
                if self.closed:
                    return
                track, position, revision = self.tracks[self.selected], self.position, self.revision
            try:
                finished = (self.stream_track(av, track, position, revision) if track.has_audio
                            else self.run_silent_video(track, revision))
            except (av.FFmpegError, sd.PortAudioError, OSError, ValueError):
                logger.exception("Could not play the local track.")
                with self.condition:
                    if self.revision == revision:
                        self.playing = False
                        self.error = "Could not play this file. Check that it is still available and try again."
                continue
            if finished:
                with self.condition:
                    if self.revision == revision:
                        self.position = track.duration
                        self.playing = False

    def read_playlist(self, av):
        tracks = {}
        try:
            saved = json.loads(self.catalog.read_text(encoding="utf-8"))
            if isinstance(saved, list):
                self.linked_paths = [Path(item) for item in saved if isinstance(item, str)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            logger.warning("Could not open the saved playlist.", exc_info=True)

        managed = sorted(self.directory.iterdir(), key=lambda file: (file.suffix.casefold() in VIDEO_TYPES,
                                                                    file.name.casefold())) if self.directory.is_dir() else []
        identities = set()
        for original, linked in [(path, False) for path in managed] + [(path, True) for path in self.linked_paths]:
            if original.suffix.casefold() not in MEDIA_EXTENSIONS:
                continue
            try:
                path = self.media_path(original)
                identity = file_identity(path)
                if identity in identities:
                    continue
                track = self.read_track(av, path)
            except (OSError, ValueError, av.FFmpegError):
                logger.info("A playlist file is unavailable.")
                continue
            tracks[track_key(path) if linked else original.name] = track
            identities.add(identity)
        return tracks

    @staticmethod
    def read_track(av, path):
        kind = "video" if path.suffix.casefold() in VIDEO_TYPES else "audio"
        with av.open(str(path)) as source:
            audio = next(iter(source.streams.audio), None)
            video = next(iter(source.streams.video), None)
            if (kind == "video" and video is None) or (kind == "audio" and audio is None):
                raise ValueError("No playable streams in this file.")
            stream = audio if audio is not None else video
            duration = (float(stream.duration * stream.time_base) if stream.duration and stream.time_base
                        else (source.duration or 0) / av.time_base)
            if duration <= 0:
                raise ValueError("The file has no playable duration.")
            return Track(path, duration, kind, audio is not None)

    def run_silent_video(self, track, revision):
        with self.condition:
            while self.revision == revision and not self.closed:
                if not self.playback_active:
                    self.condition.wait()
                    continue
                self.audio_revision = revision
                self.output_latency = 0.0
                started = monotonic()
                self.condition.wait(timeout=0.05)
                if self.revision == revision and self.playback_active:
                    self.position = min(track.duration, self.position + monotonic() - started)
                    if self.position >= track.duration:
                        return True
        return False

    def stream_track(self, av, track, position, revision):
        output = None
        with closing(audio_chunks(av, track.path, position)) as chunks:
            try:
                while True:
                    with self.condition:
                        if self.closed or self.revision != revision:
                            return False
                        playing = self.playback_active
                        volume = 0 if self.quiet_reasons else self.volume
                    if not playing:
                        if output is not None:
                            output.abort()
                            output.close()
                            output = None
                        with self.condition:
                            self.condition.wait_for(lambda: self.closed or self.revision != revision or self.playback_active)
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
                            if self.playback_active:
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
