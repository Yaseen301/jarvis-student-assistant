"""Keep a completed focus timer audible until the user dismisses it."""

from array import array
from io import BytesIO
import logging
from math import pi, sin
import re
import sqlite3
from threading import Lock
import time
import wave
import winsound

logger = logging.getLogger("hey-jarvis")
STOP_REQUEST = re.compile(
    r"(?:please )?(?:stop(?: (?:it|(?:the )?(?:alarm|(?:focus )?timer)))?"
    r"|(?:dismiss|silence|turn off) (?:the )?alarm)(?: please)?"
)


def alarm_stop_request(text):
    command = " ".join(re.sub(r"[,.:!?]+", " ", text.casefold()).split())
    return STOP_REQUEST.fullmatch(command) is not None


def alarm_tone():
    rate = 16000
    samples = array("h")
    for frequency in (659, 880):
        length = int(rate * 0.18)
        fade = rate * 0.02
        samples.extend(
            int(9500 * min(1, index / fade, (length - 1 - index) / fade) * sin(2 * pi * frequency * index / rate))
            for index in range(length)
        )
        samples.extend([0] * int(rate * 0.045))

    stream = BytesIO()
    with wave.open(stream, "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(samples.tobytes())
    return stream.getvalue()


class FocusAlarm:
    def __init__(self, plan):
        self.plan = plan
        self.ringing = 0
        self.lock = Lock()

    def dismiss(self, deadline):
        with self.lock:
            if not self.plan.dismiss_focus_alarm(deadline):
                return False
            if self.ringing == deadline:
                self.ringing = 0
        logger.info("Focus alarm dismissed.")
        return True

    def run(self, stop):
        tone = alarm_tone()
        next_tone = 0
        audio_failed = False
        while not stop.is_set():
            try:
                with self.lock:
                    deadline = self.plan.finish_due_focus()
                    if deadline != self.ringing:
                        self.ringing = deadline
                        next_tone = 0
                        if deadline:
                            logger.info("Focus alarm ringing.")
                if deadline and self.ringing == deadline and time.monotonic() >= next_tone:
                    next_tone = time.monotonic() + 2.5
                    try:
                        winsound.PlaySound(tone, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
                    except RuntimeError:
                        if not audio_failed:
                            logger.warning("Focus alarm audio could not play.", exc_info=True)
                            audio_failed = True
            except sqlite3.Error:
                logger.warning("Could not check the focus alarm.", exc_info=True)
            stop.wait(0.2)
