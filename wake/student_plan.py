"""Local student records and the companion interface for hands-free OpenJarvis."""

from contextlib import closing
from datetime import date, datetime, time as day_time, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import unicodedata
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from playlist_files import VIDEO_TYPES
from study_history import (
    DEFAULT_REMINDER_TIME, calendar_totals, reminder_settings, streak_stats, weekly_progress, week_start,
)
from workspace_window import WORKSPACE_URL, open_workspace

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "student"
PORT = 17654
URL = WORKSPACE_URL
STAGES = ("Planning", "Researching", "Preparing", "Submitted", "Decided")
CLOSED_APPLICATIONS = {"Submitted", "Decided"}
COLLEGE_COLUMNS = {
    "portal": "",
    "deadline_source": "",
    "deadline_zone": "",
    "deadline_note": "",
    "rounds": "[]",
}
PRIORITIES = ("High", "Normal", "Low")
CATEGORIES = ("Study", "General", "College")
logger = logging.getLogger("hey-jarvis")
TASK_NOUN = r"tasks?|to[ -]?do(?: item)?"
TASK_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you|would you|i want you to|i want to|help me)[,\s]+)*"
    r"(?:(?P<verb>add|create|make|ad|at|had|and)\s+(?:(?:a|an|one|the|my|me)\s+)?(?:new\s+)?|new\s+)"
    rf"(?:(?P<category>study|college)\s+)?(?P<noun>{TASK_NOUN}|tacks?|tax|tests?|desk)\b(?P<tail>.*)$",
    re.I,
)
TASK_LOCATION = (
    r"(?:to|in|on|into|for)\s+(?:(?:my|the)\s+)?"
    r"(?:student dashboard|dashboard|(?:student )?work[ -]?space|task list|tasks|to[ -]?do list)"
)
TASK_CONTEXT = rf"(?:{TASK_LOCATION}|for me|please|now)"
TASK_NAME_PREFIX = re.compile(
    r"^(?:called|named|titled|with (?:the )?title|to)(?:[ ,:]+|$)", re.I,
)
TASK_NAME_PLACEHOLDER = re.compile(
    rf"(?:(?:an?|the|my) )?(?:new )?(?:{TASK_NOUN}|task name|name|title)"
    r"|a|an|the|my|called|named|titled|please|for me|"
    r"(?:add|create|make)(?: (?:an?|one|new))?",
    re.I,
)
TASK_MAINTENANCE = re.compile(
    r"^(?:(?:please|can you|could you|would you)\s+)*(edit|rename|remove|delete)\s+"
    r"(?:(?:the|a|my)\s+)?(?:task|to[ -]?do(?: item)?)\b(.*)$", re.I
)
CANCEL_WORDS = {"cancel", "cancel that", "never mind", "nevermind", "forget it"}
WORKSPACE_COMMANDS = {
    "open dashboard", "open student dashboard", "show my dashboard", "open my work space",
    "open student workspace", "open my workspace", "show my workspace", "open the workspace",
    "launch my workspace", "show my tasks", "show my applications",
}
STUDY_PROGRESS_COMMANDS = {
    "study progress", "show study progress", "show my study progress", "track my study progress",
    "study summary", "my study progress", "how much did i study",
}
TASK_COMPLETE_REQUEST = re.compile(
    r"(?:complete (?:the )?(?:task )?(.+)|mark (?:the )?(?:task )?(.+?) (?:done|complete))", re.I,
)
PORTAL_LABEL = r"(?:(?:application|admissions?)\s+)?portal"
PORTAL_REQUEST = re.compile(
    r"(?:(?:please|can you|could you|would you)[,\s]+)*(?:(?:open|launch|show)(?:\s+|(?=(?-i:[A-Z])))|go to\s+)"
    rf"(?:(?:the\s+)?(?:college\s+)?{PORTAL_LABEL}\s+(?:for|of|to)\s+(?P<after>.+?)|"
    rf"(?P<before>.+?)\s+{PORTAL_LABEL})"
    r"(?:[,\s]+(?:for me|please|now))*",
    re.I,
)
DEADLINE_LABEL = r"(?:(?:next|upcoming|application|admissions?)\s+)*deadline"
DEADLINE_ASK = r"(?:what(?:['’]s|\s+is)|when(?:['’]s|\s+is)|tell me|check|show me)"
DEADLINE_TIME_ASK = (r"(?:how long(?:\s+(?:is left|do i have))?"
                     r"|how (?:much time|many days)(?:\s+(?:(?:is|are)\s+)?(?:left|remaining)|\s+do i have)?)")
DEADLINE_REQUEST = re.compile(
    r"(?:(?:please|can you|could you|would you)[,\s]+)*"
    rf"(?:(?:{DEADLINE_ASK}\s+)?(?:the\s+)?{DEADLINE_LABEL}\s+(?:for|of)\s+(?P<after>.+?)|"
    rf"(?:{DEADLINE_ASK}|{DEADLINE_TIME_ASK}\s+(?:until|before))\s+(?P<before>.+?)\s+{DEADLINE_LABEL}|"
    rf"{DEADLINE_TIME_ASK}\s+(?:to apply (?:to|for)|for)\s+(?P<apply>.+?))"
    r"(?:[,\s]+(?:for me|please|now))*",
    re.I,
)
FOCUS_LIMIT = 180
FOCUS_QUESTION = "How long should I set the focus timer for?"
FOCUS_POLITE = r"(?:(?:please|can you|could you|would you)[, ]+)*"
FOCUS_START = re.compile(
    FOCUS_POLITE + r"(?:start|begin|set) (?:(?:a|the|my) )?(?:focus(?: (?:session|timer))?|timer)"
    r"(?: (?:for )?(?P<duration>.+))?"
)
FOCUS_STOP = re.compile(
    FOCUS_POLITE + r"(stop|end|cancel|turn off) (?:(?:the|my|a) )?"
    r"(?:focus(?: (?:session|timer))?|timer)(?:[, ]+(?:please|for me))*"
)
FOCUS_DURATION = re.compile(
    r"(?:(?P<hours>.+?)\s*(?:hours?|hrs?|h)(?=$|[\s,])(?:\s*,?\s*(?:and\s+)?)?)?"
    r"(?:(?P<minutes>.+?)\s*(?:minutes?|mins?|m))?"
)
STUDY_REQUEST = re.compile(
    r"^(?:i )?studied(?: (?P<subject>.*?))? for (?P<duration>.+?) (?P<unit>minutes?|mins?|hours?|hrs?)$",
    re.I,
)
LOG_STUDY = re.compile(
    r"^(?:log|record) (?P<duration>.+?) (?P<unit>minutes?|mins?|hours?|hrs?)"
    r"(?: (?:of|for) (?P<subject>.+))?$", re.I,
)
NUMBERS = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
    range(20),
))
NUMBERS.update(dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10))))


def task_request(text):
    command = text.strip()
    match = TASK_REQUEST.fullmatch(command)
    if not match:
        if re.fullmatch(r"(?:a\s+)?tasks?[ .?!]*", command, re.I):
            return {"title": "", "category": "Study"}
        return None
    tail = match["tail"].strip(" ,:.-!?")
    tail = re.sub(rf"^(?:{TASK_CONTEXT}(?:[ ,:]+|$))+", "", tail, flags=re.I)
    tail = re.sub(rf"(?:(?:[ ,:]+|^){TASK_CONTEXT})+$", "", tail, flags=re.I)
    title = task_creation_title(tail)
    verb = (match["verb"] or "").casefold()
    if title and (verb in {"ad", "at", "had", "and"} or not re.fullmatch(TASK_NOUN, match["noun"], re.I)):
        return None
    return {"title": title, "category": (match["category"] or "study").title()}


def task_maintenance(text):
    match = TASK_MAINTENANCE.fullmatch(text.strip())
    if not match:
        return None
    verb = match[1].casefold()
    remainder = match[2].strip(" ,:.-!?")
    remainder = re.sub(r"^(?:called|named)(?:[ ,:]+|$)", "", remainder, flags=re.I)
    remainder = re.sub(r"\s+(?:please|for me)$", "", remainder, flags=re.I)
    if verb in {"remove", "delete"}:
        return {"action": "remove", "title": task_title(remainder)}
    name, new_name = remainder, ""
    if verb == "rename":
        names = re.split(r"\s+to\s+", remainder, maxsplit=1, flags=re.I)
        if len(names) == 2:
            name, new_name = names
    return {"action": "edit", "title": task_title(name), "new_title": task_title(new_name)}


def task_title(reply):
    title = re.sub(r"^(?:(?:it\s+is|it's)\s+(?:called|named)|(?:the |my )?task (?:name )?is|call it|name it)[ ,:]+",
                   "", reply.strip(), flags=re.I)
    return title.strip(" .?!,:\"'“”")[:160]


def task_creation_title(reply):
    title = task_title(TASK_NAME_PREFIX.sub("", reply.strip()))
    if TASK_NAME_PLACEHOLDER.fullmatch(" ".join(title.split())):
        return ""
    repeated = TASK_REQUEST.fullmatch(title)
    return "" if repeated and not repeated["tail"].strip(" ,:.-!?") else title


def duration_amount(value):
    if value in {"a", "an"}:
        value = "1"
    elif value in {"half an", "half a", "half"}:
        value = "0.5"
    try:
        return float(value)
    except ValueError:
        words = value.replace("-", " ").split()
        if not words or len(words) > 2 or any(word not in NUMBERS for word in words):
            raise ValueError("Say a duration such as 45 minutes.") from None
        return sum(NUMBERS[word] for word in words)


def study_minutes(value, unit):
    minutes = duration_amount(value) * (60 if unit.startswith(("hour", "hr")) else 1)
    if not 1 <= minutes <= 720:
        raise ValueError("A study session can be from 1 to 720 minutes.")
    return round(minutes)


def portal_request(text):
    match = PORTAL_REQUEST.fullmatch(text.strip(" .!?,"))
    if not match:
        return None
    name = match["after"] or match["before"]
    if match["before"]:
        name = re.sub(r"['’]s$", "", name, flags=re.I)
    return name.strip(" \"'“”")


def college_deadline_request(text):
    match = DEADLINE_REQUEST.fullmatch(text.strip(" .!?,"))
    if not match:
        return None
    name = match["after"] or match["before"] or match["apply"]
    if match["before"]:
        name = re.sub(r"['’]s$", "", name, flags=re.I)
    return name.strip(" \"'“”")


def college_name_parts(value):
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    words = re.findall(r"[^\W_]+", value)
    if words and words[0] in {"the", "my"}:
        words = words[1:]
    return words


def college_name_key(value):
    return "".join(college_name_parts(value))


def workspace_request(text):
    command = " ".join(text.casefold().strip(".!?, ").split())
    command = re.sub(rf"^{FOCUS_POLITE}", "", command)
    command = re.sub(r"(?:[, ]+(?:please|for me|now))+$", "", command)
    return command in WORKSPACE_COMMANDS


def focus_start_request(text):
    command = " ".join(text.casefold().replace(",", " ").strip(" .!?").split())
    command = re.sub(r"(?:[, ]+(?:please|for me))+$", "", command)
    return FOCUS_START.fullmatch(command)


def focus_minutes(duration):
    duration = " ".join(duration.casefold().strip(" .!?,").split())
    duration = re.sub(r"^(?:make it|set it for|for) ", "", duration).removesuffix(" please")
    if duration in {"hour and a half", "an hour and a half", "one hour and a half", "1 hour and a half"}:
        return 90

    parts = FOCUS_DURATION.fullmatch(duration)
    hours, minutes = parts.groups() if parts else (None, duration)
    fraction = re.fullmatch(r"(.+) and (?:a |one )?half", hours or "")
    error = "Say a duration from 1 minute to 3 hours, such as 45 minutes or 1 hour."
    try:
        hour_count = duration_amount(fraction[1]) + 0.5 if fraction else duration_amount(hours or "0")
        minute_count = duration_amount(minutes or "0")
    except ValueError:
        raise ValueError(error) from None

    total = hour_count * 60 + minute_count
    if not (hour_count >= 0 and minute_count >= 0 and 1 <= total <= FOCUS_LIMIT):
        raise ValueError(error)
    return round(total)


def duration_text(seconds):
    if 0 < seconds < 60:
        return f"{seconds} seconds"
    hours, minutes = divmod(seconds // 60, 60)
    parts = []
    if hours:
        parts.append(f"{hours} " + ("hour" if hours == 1 else "hours"))
    if minutes or not parts:
        parts.append(f"{minutes} " + ("minute" if minutes == 1 else "minutes"))
    return " and ".join(parts)


def college_deadlines(item):
    zone = ZoneInfo(item["deadline_zone"]) if item["deadline_zone"] else None
    rounds = item["rounds"]
    if not rounds and item["due"]:
        rounds = [{"label": "Application", "date": item["due"], "time": ""}]
    deadlines = []
    for entry in rounds:
        day = date.fromisoformat(entry["date"])
        cutoff = datetime.combine(day, day_time.fromisoformat(entry["time"]) if entry["time"] else day_time.min, zone)
        if not entry["time"]:
            cutoff += timedelta(days=1)
        deadlines.append({**entry, "ends_at": int(cutoff.timestamp())})
    return sorted(deadlines, key=lambda entry: entry["ends_at"])


def next_college_deadline(item, now):
    return next((entry for entry in item["deadlines"] if entry["ends_at"] > now), None)


def deadline_date_text(value):
    day = date.fromisoformat(value)
    return f"{day:%B} {day.day}, {day.year}"


def deadline_time_left(seconds):
    if seconds < 60:
        return "Less than a minute remains"
    days, minutes = divmod(int(seconds // 60), 1440)
    hours, minutes = divmod(minutes, 60)
    parts = [f"{count} {unit if count == 1 else unit + 's'}"
             for count, unit in ((days, "day"), (hours, "hour"), (minutes, "minute"))]
    return f"You have {parts[0]}, {parts[1]}, and {parts[2]} left"


class StudentPlan:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
                    due TEXT NOT NULL, priority TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS colleges (
                    id INTEGER PRIMARY KEY, school TEXT NOT NULL, program TEXT NOT NULL,
                    due TEXT NOT NULL, stage TEXT NOT NULL, notes TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS study_sessions (
                    id INTEGER PRIMARY KEY, subject TEXT NOT NULL, seconds INTEGER NOT NULL,
                    ended_at INTEGER NOT NULL, source TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS study_session_date ON study_sessions(ended_at);
            """)
            db.execute("BEGIN IMMEDIATE")
            if "completed_at" not in {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}:
                db.execute("ALTER TABLE tasks ADD COLUMN completed_at INTEGER")
            if "focus_key" not in {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}:
                db.execute("ALTER TABLE tasks ADD COLUMN focus_key TEXT")
                db.execute("UPDATE tasks SET focus_key=hex(randomblob(16))")
            db.execute("""CREATE TRIGGER IF NOT EXISTS assign_focus_key AFTER INSERT ON tasks
                BEGIN UPDATE tasks SET focus_key=hex(randomblob(16)) WHERE id=NEW.id; END""")
            if "task_key" not in {row["name"] for row in db.execute("PRAGMA table_info(study_sessions)")}:
                db.execute("ALTER TABLE study_sessions ADD COLUMN task_key TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS focus_target (task_key TEXT PRIMARY KEY, title TEXT NOT NULL)")
            college_columns = {row["name"] for row in db.execute("PRAGMA table_info(colleges)")}
            for column, default in COLLEGE_COLUMNS.items():
                if column not in college_columns:
                    db.execute(f"ALTER TABLE colleges ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        return db

    def focus_deadline(self):
        with closing(self.connect()) as db:
            row = db.execute("SELECT value FROM settings WHERE key='focus_end'").fetchone()
            return row["value"] if row else 0

    def snapshot(self):
        self.finish_due_focus()
        with closing(self.connect()) as db:
            tasks = [dict(row) for row in db.execute(
                """SELECT * FROM tasks ORDER BY done, CASE priority WHEN 'High' THEN 0 WHEN 'Normal' THEN 1
                   ELSE 2 END, due = '', due, id DESC""")]
            colleges = [dict(row) for row in db.execute("SELECT * FROM colleges ORDER BY id DESC")]
            for item in colleges:
                item["rounds"] = json.loads(item["rounds"])
                item["deadlines"] = college_deadlines(item)
            now = time.time()
            def college_priority(item):
                upcoming = next_college_deadline(item, now)
                return (item["stage"] in CLOSED_APPLICATIONS,
                        upcoming["ends_at"] if upcoming else float("inf"))
            colleges.sort(key=college_priority)
            settings = {row["key"]: row["value"] for row in db.execute("SELECT * FROM settings")}
            target = db.execute("SELECT * FROM focus_target").fetchone()
            study = self.study_progress(db)
            last_session = db.execute("SELECT COALESCE(MAX(id), 0) FROM study_sessions").fetchone()[0]
        return {"tasks": tasks, "colleges": colleges, "focus_end": settings.get("focus_end", 0),
                "focus_target": dict(target) if target else None,
                "focus_minutes": settings.get("focus_minutes", 25),
                "focus_alarm_end": settings.get("focus_alarm_end", 0), "study": study,
                "study_revision": [last_session, reminder_settings(settings)]}

    study_progress = staticmethod(weekly_progress)

    def study_archive(self, year=None, week=None):
        today = date.today()
        try:
            year = int(year) if year is not None else today.year
            monday = week_start(date.fromisoformat(week)) if week else week_start(today)
            if not 1970 <= year <= today.year or monday.year < 1970 or monday > today:
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Choose a valid study year and week.") from None

        self.finish_due_focus()
        with closing(self.connect()) as db:
            totals = calendar_totals(db, today)
            settings = dict(db.execute("SELECT key, value FROM settings"))
            weekly = weekly_progress(db, monday)
        return {"today": today.isoformat(), "current_week": week_start(today).isoformat(),
                "year": year, "years": sorted({today.year, year, *(day.year for day in totals)}, reverse=True),
                "days": {day.isoformat(): seconds for day, seconds in totals.items() if day.year == year},
                "weekly": weekly, "streak": streak_stats(totals, today), "reminder": reminder_settings(settings)}

    def set_study_reminder(self, enabled, hour_minute):
        if type(enabled) is not bool or not isinstance(hour_minute, str) or not re.fullmatch(
            r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", hour_minute
        ):
            raise ValueError("Choose a valid reminder time.")
        hour, minute = map(int, hour_minute.split(":"))
        with closing(self.connect()) as db, db:
            db.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                           (("study_reminder_enabled", int(enabled)), ("study_reminder_minutes", hour * 60 + minute)))

    def claim_study_reminder(self, now=None):
        now = now or datetime.now()
        today = now.date()
        self.finish_due_focus()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            settings = dict(db.execute("SELECT key, value FROM settings"))
            if (not settings.get("study_reminder_enabled", 1)
                    or now.hour * 60 + now.minute < settings.get("study_reminder_minutes", DEFAULT_REMINDER_TIME)
                    or settings.get("study_reminder_sent") == today.toordinal()
                    or (settings.get("focus_started", 0) and settings.get("focus_end", 0) > now.timestamp())):
                return 0
            totals = calendar_totals(db, today)
            streak = streak_stats(totals, today)
            if streak["studied_today"] or not streak["current"]:
                return 0
            db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('study_reminder_sent',?)", (today.toordinal(),))
            return streak["current"]

    def log_study(self, minutes, subject=""):
        if type(minutes) is not int or not 1 <= minutes <= 720:
            raise ValueError("A study session can be from 1 to 720 minutes.")
        subject = self.as_text({"subject": subject}, "subject", 100) or "General study"
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO study_sessions(subject,seconds,ended_at,source) VALUES(?,?,?,?)",
                       (subject, minutes * 60, int(time.time()), "manual"))

    @staticmethod
    def save_timer(db, started, ended):
        elapsed = ended - started
        target = db.execute("SELECT * FROM focus_target").fetchone()
        if elapsed < (1 if target else 60):
            return 0
        db.execute("INSERT INTO study_sessions(subject,seconds,ended_at,source,task_key) VALUES(?,?,?,?,?)",
                   (target["title"] if target else "Focus session", elapsed, ended, "timer",
                    target["task_key"] if target else None))
        return elapsed

    def finish_focus_timer(self, db, started, ended):
        elapsed = self.save_timer(db, started, ended)
        db.execute("DELETE FROM focus_target")
        db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('focus_alarm_end',?)", (ended,))
        return elapsed

    def finish_due_focus(self):
        with closing(self.connect()) as db, db:
            now = int(time.time())
            timer = db.execute("""
                SELECT started.value AS started, ended.value AS ended
                FROM settings started JOIN settings ended
                WHERE started.key='focus_started' AND ended.key='focus_end'
                AND started.value>0 AND ended.value>0 AND ended.value<=?
            """, (now,)).fetchone()
            if timer is not None:
                # Claim the exact timer so competing polls cannot log it or arm the alarm twice.
                claimed = db.execute("""
                    UPDATE settings SET value=0 WHERE key='focus_started' AND value=?
                    AND (SELECT value FROM settings WHERE key='focus_end')=?
                """, (timer["started"], timer["ended"]))
                if claimed.rowcount == 1:
                    self.finish_focus_timer(db, timer["started"], timer["ended"])
            alarm = db.execute("SELECT value FROM settings WHERE key='focus_alarm_end'").fetchone()
            return alarm["value"] if alarm is not None else 0

    def dismiss_focus_alarm(self, deadline):
        if type(deadline) is not int or deadline <= 0:
            raise ValueError("Choose the active focus alarm.")
        with closing(self.connect()) as db, db:
            dismissed = db.execute("DELETE FROM settings WHERE key='focus_alarm_end' AND value=?", (deadline,))
            return dismissed.rowcount == 1

    @staticmethod
    def as_text(data, name, limit, *, required=False):
        value = data.get(name, "")
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise ValueError(f"Check the {name} field.")
        return value.strip()

    @classmethod
    def due_date(cls, data):
        due = cls.as_text(data, "due", 10)
        return date.fromisoformat(due).isoformat() if due else ""

    def save_task(self, data):
        with closing(self.connect()) as db, db:
            return self.write_task(db, data)

    def write_task(self, db, data):
        title = self.as_text(data, "title", 160, required=True)
        category, priority = data.get("category", "General"), data.get("priority", "Normal")
        if category not in CATEGORIES or priority not in PRIORITIES:
            raise ValueError("Pick a valid category and priority.")
        values = (title, category, self.due_date(data), priority)
        if data.get("id") is None:
            cursor = db.execute("INSERT INTO tasks(title,category,due,priority) VALUES(?,?,?,?)", values)
            return cursor.lastrowid
        db.execute("UPDATE tasks SET title=?,category=?,due=?,priority=? WHERE id=?", (*values, int(data["id"])))

    def find_task(self, title):
        key = " ".join(title.casefold().split())
        with closing(self.connect()) as db:
            matches = [
                dict(row) for row in db.execute("SELECT * FROM tasks")
                if " ".join(row["title"].casefold().split()) == key
            ]
        if len(matches) == 1:
            return matches[0], ""
        if matches:
            return None, "More than one task has that name. Choose the right one in the dashboard."
        return None, f"I couldn't find a task called {title}."

    def rename_task(self, task, new_title):
        title = self.as_text({"title": new_title}, "title", 160, required=True)
        with closing(self.connect()) as db, db:
            changed = db.execute("UPDATE tasks SET title=? WHERE id=? AND title=?",
                                 (title, task["id"], task["title"]))
            return changed.rowcount == 1

    def remove_task(self, task):
        with closing(self.connect()) as db, db:
            changed = db.execute("DELETE FROM tasks WHERE id=? AND title=?", (task["id"], task["title"]))
            return changed.rowcount == 1

    @classmethod
    def college_url(cls, data, name):
        value = cls.as_text(data, name, 1500)
        if value:
            url = urlsplit(value)
            if (url.scheme != "https" or not url.hostname or url.username is not None
                    or any(char.isspace() or char == "\\" for char in value)):
                raise ValueError(f"Enter an HTTPS address for {name.replace('_', ' ')}.")
        return value

    @classmethod
    def application_rounds(cls, rounds):
        if not isinstance(rounds, list) or len(rounds) > 12:
            raise ValueError("Enter up to 12 application deadlines.")
        dates = []
        for entry in rounds:
            if not isinstance(entry, dict):
                raise ValueError("Check the application rounds.")
            label = cls.as_text(entry, "label", 60, required=True)
            day = date.fromisoformat(cls.as_text(entry, "date", 10, required=True)).isoformat()
            cutoff = cls.as_text(entry, "time", 5)
            if cutoff:
                cutoff = day_time.fromisoformat(cutoff).isoformat(timespec="minutes")
            dates.append({"label": label, "date": day, "time": cutoff})
        return sorted(dates, key=lambda entry: (entry["date"], entry["time"] or "24:00"))

    def save_college(self, data):
        stage = data.get("stage", "Researching")
        if stage not in STAGES:
            raise ValueError("Pick a valid application stage.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record_id = data.get("id")
            previous = {}
            if record_id is not None:
                record_id = int(record_id)
                row = db.execute("SELECT * FROM colleges WHERE id=?", (record_id,)).fetchone()
                if row is None:
                    raise ValueError("This application is no longer in My Workspace.")
                previous = dict(row)
            merged = {**previous, **data}
            rounds = self.application_rounds(data.get("rounds", json.loads(previous.get("rounds", "[]"))))
            zone = self.as_text(merged, "deadline_zone", 64)
            if zone:
                try:
                    ZoneInfo(zone)
                except (ValueError, ZoneInfoNotFoundError):
                    raise ValueError("Enter a valid time zone, such as UTC.") from None
            due = rounds[-1]["date"] if rounds else self.due_date(merged)
            values = (self.as_text(merged, "school", 130, required=True), self.as_text(merged, "program", 140),
                      due, stage, self.as_text(merged, "notes", 3000), self.college_url(merged, "portal"),
                      self.college_url(merged, "deadline_source"), zone,
                      self.as_text(merged, "deadline_note", 280), json.dumps(rounds, ensure_ascii=False))
            if record_id is None:
                cursor = db.execute("""
                    INSERT INTO colleges(school,program,due,stage,notes,portal,deadline_source,
                                         deadline_zone,deadline_note,rounds)
                    VALUES(?,?,?,?,?,?,?,?,?,?)
                """, values)
                return cursor.lastrowid
            db.execute("""
                UPDATE colleges SET school=?,program=?,due=?,stage=?,notes=?,portal=?,deadline_source=?,
                                    deadline_zone=?,deadline_note=?,rounds=? WHERE id=?
            """, (*values, record_id))

    def change(self, action, record_id):
        statements = {
            "task_toggle": ("UPDATE tasks SET completed_at=CASE WHEN done=0 THEN ? ELSE NULL END, "
                            "done=1-done WHERE id=?"),
            "task_delete": "DELETE FROM tasks WHERE id=?",
            "college_delete": "DELETE FROM colleges WHERE id=?",
        }
        with closing(self.connect()) as db, db:
            values = (int(time.time()), int(record_id)) if action == "task_toggle" else (int(record_id),)
            db.execute(statements[action], values)

    def set_panel_task(self, key, done):
        """Commit a checkmark and any linked timer together, even after a concurrent edit."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            changed = db.execute("UPDATE tasks SET done=?,completed_at=? WHERE focus_key=? AND done<>?",
                                 (done, now if done else None, key, done))
            if not changed.rowcount or not done or not db.execute(
                    "SELECT 1 FROM focus_target WHERE task_key=?", (key,)).fetchone():
                return
            settings = dict(db.execute("SELECT key,value FROM settings"))
            start, end = settings.get("focus_started",0), settings.get("focus_end",0)
            if start and end:
                if end <= now:
                    self.finish_focus_timer(db, start, end)
                else:
                    self.save_timer(db, start, now)
                db.execute("UPDATE settings SET value=0 WHERE key IN ('focus_started','focus_end')")
            db.execute("DELETE FROM focus_target")

    def focus(self, minutes, *, log_elapsed=True, task_key=None, expected_end=None):
        if type(minutes) is not int or not 0 <= minutes <= FOCUS_LIMIT:
            raise ValueError(f"Choose a focus duration from 1 to {FOCUS_LIMIT} minutes.")
        now = int(time.time())
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            settings = {row["key"]: row["value"] for row in db.execute("SELECT * FROM settings")}
            started, ended = settings.get("focus_started", 0), settings.get("focus_end", 0)
            if expected_end is not None and (ended != expected_end or settings.get("focus_alarm_end")
                    or (minutes and started and ended > now)):
                raise ValueError("Timer changed. Check the current session.")
            elapsed = 0
            if started and ended:
                if ended <= now:
                    elapsed = self.finish_focus_timer(db, started, ended)
                elif log_elapsed:
                    elapsed = self.save_timer(db, started, now)
            db.execute("DELETE FROM focus_target")
            if minutes and task_key is not None:
                if not isinstance(task_key, str) or not db.execute(
                    "INSERT INTO focus_target SELECT focus_key,title FROM tasks WHERE focus_key=? AND done=0",
                    (task_key,)).rowcount:
                    raise ValueError("Choose an open task before starting focus.")
            values = [("focus_end", now + minutes * 60 if minutes else 0),
                      ("focus_started", now if minutes else 0)]
            if minutes:
                values.append(("focus_minutes", minutes))
            db.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", values)
            return elapsed

    def start_focus(self, duration):
        match = re.fullmatch(r"(?:on )?(.+?) for (.+)", duration or "")
        if match:
            title, length = match.groups()
            minutes = focus_minutes(length)
            def normalized(value):
                return " ".join(re.findall(r"\w+", value.casefold()))
            name = normalized(title)
            tasks = [task for task in self.snapshot()["tasks"] if not task["done"]]
            matches = [t for t in tasks if normalized(t["title"]) == name]
            if not matches and name:
                matches = [t for t in tasks if f" {name} " in f" {normalized(t['title'])} "]
            if len(matches) != 1:
                raise ValueError("Please use the exact name of one open task, or choose it in Focus.")
            task = matches[0]
            self.focus(minutes, task_key=task["focus_key"])
            return f"Focusing on {task['title']} for {duration_text(minutes * 60)}."
        minutes = focus_minutes(duration) if duration else 25
        self.focus(minutes)
        return f"Starting a focus timer for {duration_text(minutes * 60)}."

    def resolve_college(self, name):
        query = college_name_key(name)
        with closing(self.connect()) as db:
            colleges = db.execute("SELECT school, portal, due, rounds, deadline_zone FROM colleges").fetchall()
        matches = [row for row in colleges if college_name_key(row["school"]) == query]
        if not matches:
            for row in colleges:
                school = row["school"]
                full_name = re.sub(r"\s*\([^()]+\)", "", school)
                names = [full_name, *re.findall(r"\(([^()]+)\)", school)]
                words = college_name_parts(full_name)
                initials = "".join(word[0] for word in words if word not in {"of", "the", "and", "at"})
                if query and (query in {college_name_key(name) for name in names}
                              or (len(initials) > 1 and initials == query)):
                    matches.append(row)
        if not matches:
            return None, f"I couldn't find {name} under Applications in My Workspace."
        if len(matches) > 1:
            return None, f"More than one college matches {name}. Say the school's full name."
        return dict(matches[0]), ""

    def open_college_portal(self, name):
        school, message = self.resolve_college(name)
        if school is None:
            return message
        portal = self.college_url(school, "portal")
        if not portal:
            return f"The application portal for {school['school']} is blank in My Workspace."
        os.startfile(portal)
        return f"Opening the application portal for {school['school']}."

    def speak_college_deadline(self, name, *, now=None):
        school, message = self.resolve_college(name)
        if school is None:
            return message
        school["rounds"] = json.loads(school["rounds"])
        school["deadlines"] = college_deadlines(school)
        title = school["school"]
        if not school["deadlines"]:
            return f"{title} is in My Workspace. Add an application deadline to start its countdown."

        now = time.time() if now is None else now
        upcoming = next_college_deadline(school, now)
        if not upcoming:
            last = school["deadlines"][-1]
            return f"{title}'s last tracked deadline was {deadline_date_text(last['date'])}. The {last['label'].lower()} deadline has passed."

        remaining = deadline_time_left(upcoming["ends_at"] - now)
        if not upcoming["time"]:
            remaining += ", using the estimated end-of-day cutoff"
        return (f"{title}'s {upcoming['label'].lower()} deadline is {deadline_date_text(upcoming['date'])}. "
                f"{remaining}.")

    def complete_task(self, title):
        key = " ".join(title.casefold().split())
        with closing(self.connect()) as db, db:
            hits = [
                row for row in db.execute("SELECT id, title FROM tasks WHERE done=0")
                if " ".join(row["title"].casefold().split()) == key
            ]
            if len(hits) != 1:
                return ("I found more than one task with that name. Pick one in the dashboard."
                        if hits else "I couldn't find an open task with that name.")
            db.execute("UPDATE tasks SET done=1, completed_at=? WHERE id=?",
                       (int(time.time()), hits[0]["id"]))
            return f"Marked {hits[0]['title']} complete."

    def voice(self, text):
        command = " ".join(text.casefold().strip(".!? ").split())
        if workspace_request(text):
            open_workspace()
            return "Opening My Workspace."
        college = portal_request(text)
        if college:
            return self.open_college_portal(college)
        college = college_deadline_request(text)
        if college:
            return self.speak_college_deadline(college)
        stop = FOCUS_STOP.fullmatch(command)
        if stop:
            elapsed = self.focus(0, log_elapsed=stop[1] != "cancel")
            return (f"Focus ended. I logged {duration_text(elapsed)}."
                    if elapsed else "Focus timer stopped.")
        focus = focus_start_request(text)
        if focus:
            try:
                return self.start_focus(focus["duration"])
            except ValueError as error:
                return str(error)
        task = task_request(text)
        if task is not None:
            if not task["title"]:
                return "What's the task name?"
            self.save_task(task)
            return f"Added {task['title']} to your tasks."
        completed = TASK_COMPLETE_REQUEST.fullmatch(text.strip(" .!?"))
        if completed:
            return self.complete_task(task_title(completed[1] or completed[2]))
        study = STUDY_REQUEST.fullmatch(command) or LOG_STUDY.fullmatch(command)
        if study:
            try:
                minutes = study_minutes(study["duration"], study["unit"])
            except ValueError as error:
                return str(error)
            subject = (study["subject"] or "").removeprefix("studying ").strip()[:100]
            self.log_study(minutes, subject)
            return f"Logged {duration_text(minutes * 60)}" + (f" of {subject}." if subject else " of study.")
        if (command in STUDY_PROGRESS_COMMANDS
                or re.fullmatch(r"how much (?:did i|have i|time did i) stud(?:y|ied)(?: this week)?", command)):
            progress = self.snapshot()["study"]
            count = progress["sessions"]
            return (f"This week, you've logged {duration_text(progress['seconds'])} across {count} "
                    + ("study session." if count == 1 else "study sessions."))
        college = re.match(r"^(?:add|track) (?:a )?(?:college|application)(?:\s+for)?[\s,:]+(.+)$", text.strip(), re.I)
        if college:
            self.save_college({"school": college[1].strip(" .")[:130]})
            return "Added to your college applications."
        if command in {"what should i do next", "what is my next task", "what's my next task"}:
            snapshot = self.snapshot()
            open_tasks = [task for task in snapshot["tasks"] if not task["done"]]
            dated = [(task["due"], task["title"]) for task in open_tasks if task["due"]]
            now = time.time()
            dated += [(upcoming["date"], f"application for {item['school']}")
                      for item in snapshot["colleges"] if item["stage"] not in CLOSED_APPLICATIONS
                      if (upcoming := next_college_deadline(item, now))]
            if dated:
                due, title = min(dated)
                return f"Your nearest deadline is {title}, due {date.fromisoformat(due).strftime('%B %d')}."
            if open_tasks:
                return f"Start with {open_tasks[0]['title']}."
            return "Your task list is clear."
        return None


def serve(plan, assistant, port=PORT, *, autostart=True, gmail=None, presence=None, rain=None, routines=None, notebook=None):
    token = secrets.token_urlsafe(32)
    host = f"127.0.0.1:{port}"
    origin = "http://" + host
    assets = {"/": ("index.html", "text/html"), "/ui.css": ("ui.css", "text/css"),
              "/ui.js": ("ui.js", "text/javascript"),
              "/solver.js": ("solver.js", "text/javascript"),
              "/solver.css": ("solver.css", "text/css"),
              "/study-history.js": ("study-history.js", "text/javascript"),
              "/daily-routines.js": ("daily-routines.js", "text/javascript"),
              "/daily-routines.css": ("daily-routines.css", "text/css"),
              "/notebook.js": ("notebook.js", "text/javascript"),
              "/notebook.css": ("notebook.css", "text/css")}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def permitted(self):
            return self.headers.get("Host") == host

        def send_data(self, status, data, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                             "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, status, data):
            self.send_data(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

        def send_video(self, request, *, head_only=False):
            if self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
                self.send_error(403)
                return
            track_id = parse_qs(request.query).get("track", [""])[0]
            path = rain.video_path(track_id) if rain else None
            if path is None:
                self.send_error(404)
                return
            try:
                media = path.open("rb")
            except OSError:
                self.send_error(404)
                return
            with media:
                size = os.fstat(media.fileno()).st_size
                start, end = 0, size - 1
                requested = self.headers.get("Range")
                if requested is not None:
                    match = re.fullmatch(r"bytes=([0-9]{0,19})-([0-9]{0,19})", requested)
                    if match and (match[1] or match[2]):
                        if match[1]:
                            start = int(match[1])
                            end = min(end, int(match[2])) if match[2] else end
                        else:
                            start = max(0, size - int(match[2]))
                    else:
                        start = size
                    if start > end:
                        self.send_response(416)
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return

                count = end - start + 1
                self.send_response(206 if requested is not None else 200)
                self.send_header("Content-Type", VIDEO_TYPES[path.suffix.casefold()])
                self.send_header("Content-Length", str(count))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("X-Content-Type-Options", "nosniff")
                if requested is not None:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.end_headers()
                if head_only:
                    return
                try:
                    media.seek(start)
                    while count and (chunk := media.read(min(count, 192 * 1024))):
                        self.wfile.write(chunk)
                        count -= len(chunk)
                except OSError:
                    return

        def do_HEAD(self):
            request = urlsplit(self.path)
            if not self.permitted():
                self.send_error(403)
            elif request.path == "/media/playlist":
                self.send_video(request, head_only=True)
            else:
                self.send_error(404)

        def do_GET(self):
            if not self.permitted():
                return self.send_json(403, {"error": "Use the local dashboard address."})
            request = urlsplit(self.path)
            path = request.path
            if path == "/media/playlist":
                return self.send_video(request)
            if path == "/api/playlist" and rain:
                return self.send_json(200, rain.snapshot())
            if path == "/api/notebook" and notebook:
                if not secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), token):
                    return self.send_json(403, {"error": "Reload My Workspace to open your notebook."})
                try:
                    return self.send_json(200, notebook.history(parse_qs(request.query).get("before", [None])[0]))
                except ValueError as error:
                    return self.send_json(400, {"error": str(error)})
            if path == "/api/prayer" and routines:
                try:
                    return self.send_json(200, routines.prayer_day(parse_qs(request.query).get("day", [None])[0]))
                except ValueError as error:
                    return self.send_json(400, {"error": str(error)})
            if path in assets:
                name, kind = assets[path]
                return self.send_data(200, (WEB / name).read_bytes(), kind)
            if path == "/api/study":
                query = parse_qs(request.query)
                try:
                    return self.send_json(200, plan.study_archive(query.get("year", [None])[0],
                                                                  query.get("week", [None])[0]))
                except ValueError as error:
                    return self.send_json(400, {"error": str(error)})
            if path == "/api/voice":
                return self.send_json(200, {"voice": assistant.dashboard_status})
            if path == "/api/state":
                return self.send_json(200, {**plan.snapshot(), "voice": assistant.dashboard_status,
                                            "token": token, "last_action_ms": assistant.last_action_ms,
                                            "gmail": gmail.status() if gmail else None,
                                            "routines": routines.snapshot() if routines else None,
                                            "rain": rain.snapshot() if rain else None})
            self.send_json(404, {"error": "Page not found."})

        def do_POST(self):
            if (not self.permitted() or self.headers.get("Origin") != origin or
                    not secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), token)):
                return self.send_json(403, {"error": "Reload the local dashboard and try again."})
            if self.path not in {"/api/action", "/api/presence", "/api/solver"}:
                return self.send_json(404, {"error": "Action not found."})
            try:
                length = int(self.headers.get("Content-Length", 0))
                limit = 5 * 1024 * 1024 if self.path == "/api/solver" else 26000
                if not 0 < length <= limit:
                    raise ValueError("Request is too large or empty.")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Invalid request.")
                if self.path == "/api/solver":
                    from workspace_solver import solve
                    return self.send_json(200, solve(assistant, data))
                if self.path == "/api/presence":
                    if presence is not None:
                        presence.report(data)
                    return self.send_json(200, {})
                action = data.get("action")
                message = "Saved."
                reply = {}
                if action == "gmail_connect" and gmail:
                    password = data.get("app_password")
                    if not isinstance(password, str) or len(password) > 32:
                        raise ValueError("Enter the app password generated by Google.")
                    email = data.get("email")
                    if not isinstance(email, str) or len(email) > 254:
                        raise ValueError("Enter a valid Google email address.")
                    gmail.connect(email, password)
                    message = "Gmail connected."
                elif action == "gmail_disconnect" and gmail:
                    gmail.disconnect()
                    message = "Gmail disconnected."
                elif action == "task_save":
                    plan.save_task(data)
                elif action == "college_save":
                    plan.save_college(data)
                elif action == "task_delete" and "title" in data:
                    title = plan.as_text(data, "title", 160, required=True)
                    if not plan.remove_task({"id": int(data.get("id")), "title": title}):
                        raise ValueError("That task changed. Find it in your list before removing it.")
                    message = "Task removed."
                elif action in {"task_toggle", "task_delete", "college_delete"}:
                    plan.change(action, data.get("id"))
                elif action == "study_reminder":
                    plan.set_study_reminder(data.get("enabled"), data.get("time"))
                    message = "Study reminder saved."
                elif action == "study_log":
                    plan.log_study(data.get("minutes"), data.get("subject", ""))
                    message = "Study session logged."
                elif action == "focus":
                    minutes = data.get("minutes")
                    elapsed = plan.focus(minutes, task_key=data.get("task_key"))
                    message = ("Focus started." if minutes else
                               f"Focus ended. Logged {duration_text(elapsed)}." if elapsed else "Focus stopped.")
                elif action == "focus_alarm_dismiss":
                    dismissed = assistant.focus_alarm.dismiss(data.get("deadline"))
                    message = "Focus alarm silenced." if dismissed else "That focus alarm has ended."
                elif action == "notebook_save" and notebook:
                    reply["entry"] = notebook.save(data.get("body"), data.get("request_id"),
                                                   data.get("update_tasks"), assistant.engine)
                    message = "Journal entry saved."
                elif action == "meditation_start" and routines:
                    message = routines.start_meditation(data.get("minutes"))
                elif action == "meditation_stop" and routines:
                    message = routines.stop_meditation(data.get("session"))
                elif action == "prayer_settings" and routines:
                    message = routines.set_prayer_settings(data.get("enabled"), data.get("city"))
                elif action == "prayer_log" and routines:
                    message = routines.log_prayer(data.get("day"), data.get("prayer"), data.get("status"))
                elif action == "adhan_preview" and routines:
                    message = routines.preview()
                elif action == "adhan_stop" and routines:
                    message = "Adhan stopped." if routines.adhan.stop() else "The adhan has ended."
                elif action == "playlist_add" and rain:
                    message = rain.add_media()
                elif action == "rain" and rain:
                    message = rain.control(data.get("command"), track=data.get("track"),
                                           position=data.get("position"), volume=data.get("volume"))
                elif action == "toggle_voice":
                    assistant.toggle_pause(assistant.icon, None)
                    message = "Microphone paused." if assistant.paused.is_set() else "Voice listening resumed."
                elif action == "command":
                    command = plan.as_text(data, "command", 300, required=True)
                    task = task_request(command)
                    maintenance = task_maintenance(command)
                    if task is not None and not task["title"]:
                        reply["editor"] = "task"
                        reply["category"] = task["category"]
                        message = "What's the task name?"
                    elif maintenance is not None:
                        message, options = self.task_command(maintenance)
                        reply.update(options)
                    else:
                        message = assistant.direct_action(command)
                    if message is None:
                        raise ValueError("Try a dashboard command such as open Chrome, add a task, or start focus.")
                else:
                    raise ValueError("Unknown dashboard action.")
                self.send_json(200, {"message": message, **reply})
            except (ValueError, TypeError, OSError) as exc:
                self.send_json(400, {"error": str(exc)})
            except Exception:
                logger.exception("My Workspace action failed")
                self.send_json(500, {"error": "The action couldn't finish. Please try again."})

        @staticmethod
        def task_command(request):
            action, title = request["action"], request["title"]
            if not title:
                return f"Choose the task you want to {action}.", {"view": "tasks"}
            task, message = plan.find_task(title)
            if task is None:
                return message, {}
            if action == "remove":
                return f"Remove {task['title']}?", {"remove_task": task}
            new_title = request["new_title"]
            if new_title:
                if not plan.rename_task(task, new_title):
                    return "That task changed. Find it in your list before editing it.", {}
                return f"Renamed {task['title']} to {new_title}.", {}
            return f"Editing {task['title']}.", {"editor": "task", "record": task}

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    if autostart:
        import threading
        threading.Thread(target=server.serve_forever, name="student-dashboard", daemon=True).start()
    return server
