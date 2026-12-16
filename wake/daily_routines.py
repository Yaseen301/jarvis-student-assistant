"""Track meditation and run optional prayer reminders while Jarvis is open."""

from contextlib import closing
from datetime import date, datetime, timedelta
import logging
from random import choice
import sqlite3
from threading import Event, Lock, Thread
import time
import winsound

import av
import sounddevice as sd

from focus_alarm import alarm_tone
from prayer_times import CAIRO_ZONE, CITIES, PRAYERS, prayer_times
from rain_player import SAMPLE_RATE, audio_chunks
from study_history import streak_stats

logger = logging.getLogger("hey-jarvis")
PRAYER_STATUSES = ("prayed", "later", "missed")
REMINDER_MINUTES = 20
ALERT_WINDOW = 90
MEDITATION_FINISH_LINES = (
    "Meditation complete. Pick one task and give it your first five minutes.",
    "Your quiet time is done. Bring that same attention to the first thing on your list.",
    "You made room to think. Open the task that matters most and take the first step.",
    "Meditation is done. Start with one page, one problem, or one sentence.",
    "Session complete. Carry that steady breath into five minutes of real work.",
    "Your timer is done. You don’t need the whole plan yet. Choose one task and begin.",
)


class Adhan:
    def __init__(self, path, rain):
        self.path = path
        self.rain = rain
        self.lock = Lock()
        self.key = None
        self.cancel = None

    def current(self):
        with self.lock:
            return self.key

    def playback_token(self):
        with self.lock:
            return self.cancel

    def start(self, key):
        if not self.path.is_file():
            raise ValueError("The adhan recording is unavailable.")
        with self.lock:
            if self.cancel:
                self.cancel.set()
            signal = Event()
            self.cancel = signal
            self.key = key
            self.rain.quiet("adhan", True)
            Thread(target=self.play, args=(signal,), name="jarvis-adhan", daemon=True).start()

    def stop(self, key=None, *, playback=None):
        with self.lock:
            if (self.cancel is None or (key is not None and key != self.key)
                    or (playback is not None and playback is not self.cancel)):
                return False
            self.cancel.set()
            self.cancel = None
            self.key = None
            self.rain.quiet("adhan", False)
            return True

    def play(self, signal):
        try:
            with closing(audio_chunks(av, self.path, 0)) as chunks:
                with sd.OutputStream(samplerate=SAMPLE_RATE, channels=2, dtype="float32", latency="low") as output:
                    for chunk in chunks:
                        if signal.is_set():
                            output.abort()
                            break
                        output.write(chunk * 0.55)
        except (av.FFmpegError, sd.PortAudioError, OSError, RuntimeError, ValueError):
            logger.warning("The prayer recording could not play.", exc_info=True)
        finally:
            with self.lock:
                if signal is self.cancel:
                    self.cancel = None
                    self.key = None
                    self.rain.quiet("adhan", False)


class DailyRoutines:
    def __init__(self, plan, rain, audio_path):
        self.plan = plan
        self.rain = rain
        self.adhan = Adhan(audio_path, rain)
        self.prayer_lock = Lock()
        self.meditation_lock = Lock()
        self.chime = alarm_tone()
        self.last_meditation_line = None
        with closing(plan.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS meditation_sessions (
                    id INTEGER PRIMARY KEY, started_at INTEGER NOT NULL, ends_at INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('running','completed','stopped'))
                );
                CREATE UNIQUE INDEX IF NOT EXISTS meditation_running
                    ON meditation_sessions(status) WHERE status='running';
                CREATE TABLE IF NOT EXISTS prayer_log (
                    day TEXT NOT NULL, prayer TEXT NOT NULL, status TEXT NOT NULL,
                    logged_at INTEGER NOT NULL, PRIMARY KEY(day, prayer)
                );
                CREATE TABLE IF NOT EXISTS prayer_alerts (
                    day TEXT NOT NULL, prayer TEXT NOT NULL, phase TEXT NOT NULL,
                    fired_at INTEGER NOT NULL, PRIMARY KEY(day, prayer, phase)
                );
            """)

    def start_meditation(self, minutes):
        if type(minutes) is not int or not 1 <= minutes <= 120:
            raise ValueError("Choose a meditation duration from 1 to 120 minutes.")
        now = int(time.time())
        with self.meditation_lock, closing(self.plan.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.finish_meditation(db, now)
            running = db.execute("SELECT 1 FROM meditation_sessions WHERE status='running'").fetchone()
            if running:
                raise ValueError("A meditation is already running.")
            db.execute("INSERT INTO meditation_sessions(started_at, ends_at, status) VALUES(?,?,'running')",
                       (now, now + minutes * 60))
            self.rain.quiet("meditation", True)
        return f"{minutes}-minute meditation started."

    def stop_meditation(self, session_id=None):
        now = int(time.time())
        with self.meditation_lock, closing(self.plan.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.finish_meditation(db, now)
            stopped = db.execute("""UPDATE meditation_sessions SET status='stopped' WHERE status='running'
                                  AND (? IS NULL OR id=?)""", (session_id, session_id)).rowcount
            running = db.execute("SELECT 1 FROM meditation_sessions WHERE status='running'").fetchone()
            self.rain.quiet("meditation", bool(running))
        return "Meditation stopped." if stopped else "That meditation has ended."

    @staticmethod
    def finish_meditation(db, now):
        return db.execute("""UPDATE meditation_sessions SET status='completed'
                          WHERE status='running' AND ends_at<=? RETURNING ends_at""", (now,)).fetchone()

    @staticmethod
    def prayer_settings(db):
        prefs = dict(db.execute("SELECT key, value FROM settings WHERE key IN ('prayer_enabled','prayer_city')"))
        city = prefs.get("prayer_city", "Cairo")
        return bool(prefs.get("prayer_enabled", 0)), city if city in CITIES else "Cairo"

    def set_prayer_settings(self, enabled, city):
        if type(enabled) is not bool or not isinstance(city, str) or city not in CITIES:
            raise ValueError("Choose a supported city and whether prayer reminders are on.")
        with self.prayer_lock:
            with closing(self.plan.connect()) as db, db:
                db.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                               (("prayer_enabled", int(enabled)), ("prayer_city", city)))
            if not enabled:
                self.adhan.stop()
        return "Prayer reminders are on." if enabled else "Prayer reminders are off."

    def prayer_day(self, day):
        now = int(time.time())
        today = datetime.fromtimestamp(now, CAIRO_ZONE).date()
        try:
            day = date.fromisoformat(day) if day else today
        except (ValueError, TypeError):
            raise ValueError("Choose a valid prayer date.") from None
        if day > today or day.year < 1900:
            raise ValueError("Choose today or an earlier date.")
        with closing(self.plan.connect()) as db:
            enabled, city = self.prayer_settings(db)
            return self.day_state(db, day, city, now) if enabled else None

    @staticmethod
    def day_state(db, day, city, now):
        day_key = day.isoformat()
        states = dict(db.execute("SELECT prayer,status FROM prayer_log WHERE day=?", (day_key,)))
        return {"date": day_key, "prayers": [
            {"name": name, "at": when, "status": states.get(name), "due": when <= now}
            for name, when in prayer_times(day, city)
        ]}

    def log_prayer(self, day, name, status):
        if name not in PRAYERS or status not in (*PRAYER_STATUSES, "unlogged"):
            raise ValueError("Choose a prayer and its status.")
        with self.prayer_lock:
            schedule = self.prayer_day(day)
            if schedule is None:
                raise ValueError("Turn on prayer tracking first.")
            if not next(prayer["due"] for prayer in schedule["prayers"] if prayer["name"] == name):
                raise ValueError("You can log this prayer once its time begins.")
            day = schedule["date"]
            with closing(self.plan.connect()) as db, db:
                if status == "unlogged":
                    db.execute("DELETE FROM prayer_log WHERE day=? AND prayer=?", (day, name))
                else:
                    db.execute("INSERT OR REPLACE INTO prayer_log(day,prayer,status,logged_at) VALUES(?,?,?,?)",
                               (day, name, status, int(time.time())))
            self.adhan.stop((day, name))
        return "Prayer log updated."

    def preview(self):
        with self.prayer_lock, closing(self.plan.connect()) as db:
            if not self.prayer_settings(db)[0]:
                raise ValueError("Turn on prayer reminders first.")
            if self.adhan.current() is None:
                self.adhan.start(("", "Preview"))
        return "Playing the adhan."

    def snapshot(self):
        now = int(time.time())
        today = datetime.fromtimestamp(now, CAIRO_ZONE).date()
        with closing(self.plan.connect()) as db:
            running = db.execute("SELECT * FROM meditation_sessions WHERE status='running'").fetchone()
            last = db.execute("SELECT * FROM meditation_sessions ORDER BY id DESC LIMIT 1").fetchone()
            days = {date.fromtimestamp(row[0]) for row in db.execute(
                "SELECT ends_at FROM meditation_sessions WHERE status='completed'")}
            streak = streak_stats(days, date.today())
            enabled, city = self.prayer_settings(db)
            prayer = {"enabled": enabled, "city": city, "cities": list(CITIES), "zone": CAIRO_ZONE.key,
                      "today": today.isoformat(), "notice": None, "audio": None}
            if enabled:
                prayer["day"] = self.day_state(db, today, city, now)
                prayer["counts"] = dict(db.execute("""SELECT status,COUNT(*) FROM prayer_log
                    WHERE day BETWEEN ? AND ? GROUP BY status""",
                    ((today - timedelta(days=6)).isoformat(), today.isoformat())))
                prayer["next"] = next({"name": name, "at": when} for day in (today, today + timedelta(days=1))
                                      for name, when in prayer_times(day, city) if when > now)
                notice = db.execute("""SELECT a.day,a.prayer FROM prayer_alerts a
                    WHERE a.phase='adhan' AND a.fired_at BETWEEN ? AND ? AND NOT EXISTS (
                    SELECT 1 FROM prayer_log l WHERE l.day=a.day AND l.prayer=a.prayer)
                    ORDER BY a.fired_at DESC LIMIT 1""", (now - 30 * 60, now)).fetchone()
                prayer["notice"] = dict(notice) if notice else None
                prayer["audio"] = self.adhan.current()
        return {"meditation": {"active": dict(running) if running else None,
                               "last": dict(last) if last else None, "streak": streak, "days": len(days)},
                "prayer": prayer}

    def dispatch_prayers(self, now, notify):
        today = datetime.fromtimestamp(now, CAIRO_ZONE).date()
        with self.prayer_lock, closing(self.plan.connect()) as db:
            enabled, city = self.prayer_settings(db)
            if not enabled:
                return
            for name, when in prayer_times(today, city):
                for phase, due in (("reminder", when - REMINDER_MINUTES * 60), ("adhan", when)):
                    if not 0 <= now - due < ALERT_WINDOW:
                        continue
                    day = today.isoformat()
                    with db:
                        claimed = db.execute("INSERT OR IGNORE INTO prayer_alerts VALUES(?,?,?,?)",
                                             (day, name, phase, now)).rowcount
                    if not claimed:
                        continue
                    if phase == "adhan":
                        try:
                            self.adhan.start((day, name))
                        except ValueError:
                            logger.warning("The adhan file is missing.")
                        notify(f"It's time for {name}. Open My Workspace to log your prayer.", "Jarvis prayer reminder")
                    else:
                        notify(f"{name} begins in {REMINDER_MINUTES} minutes.", "Jarvis prayer reminder")

    def announce_meditation(self, speak):
        line = choice(tuple(line for line in MEDITATION_FINISH_LINES if line != self.last_meditation_line))
        self.last_meditation_line = line
        self.rain.quiet("meditation-announcement", True)
        try:
            if speak is None or not speak(line):
                winsound.PlaySound(self.chime, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        finally:
            self.rain.quiet("meditation-announcement", False)

    def run(self, stop, notify, speak_meditation=None):
        announcement_pending = False
        try:
            while not stop.is_set():
                now = int(time.time())
                try:
                    with self.meditation_lock, closing(self.plan.connect()) as db, db:
                        running = db.execute("SELECT ends_at FROM meditation_sessions WHERE status='running'").fetchone()
                        completed = self.finish_meditation(db, now) if running and running[0] <= now else None
                        self.rain.quiet("meditation", bool(running and not completed))
                    self.dispatch_prayers(now, notify)
                    if completed and now - completed[0] < 10:
                        announcement_pending = True
                    if announcement_pending and not (running and not completed) and self.adhan.current() is None:
                        announcement_pending = False
                        self.announce_meditation(speak_meditation)
                except (sqlite3.Error, OSError, RuntimeError):
                    logger.warning("Could not check Jarvis meditation or prayer reminders.", exc_info=True)
                stop.wait(1)
        finally:
            self.adhan.stop()
            self.rain.quiet("meditation", False)
