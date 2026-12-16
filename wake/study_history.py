"""Study totals, weekly sessions, calendar days, and streaks."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta

DAY = timedelta(days=1)
WEEK = timedelta(days=7)
DEFAULT_REMINDER_TIME = 20 * 60


def week_start(day):
    return day - timedelta(days=day.weekday())


def midnight(day):
    return int(datetime.combine(day, time.min).timestamp())


def session_days(row):
    ended = row["ended_at"]
    if row["source"] != "timer":
        yield date.fromtimestamp(ended), row["seconds"]
        return
    cursor = ended - row["seconds"]
    while cursor < ended:
        day = date.fromtimestamp(cursor)
        boundary = min(midnight(day + DAY), ended)
        yield day, boundary - cursor
        cursor = boundary


def weekly_progress(db, monday=None):
    monday = monday or week_start(date.today())
    next_week = monday + WEEK
    start, finish = midnight(monday), midnight(next_week)
    daily = {monday + DAY * index: 0 for index in range(7)}
    sessions = []
    rows = db.execute(
        """SELECT * FROM study_sessions WHERE ended_at >= ?
           AND (ended_at < ? OR (source='timer' AND ended_at - seconds < ?))
           ORDER BY ended_at DESC, id DESC""",
        (start, finish, finish),
    )
    for row in rows:
        portions = [(day, seconds) for day, seconds in session_days(row) if day in daily]
        if not portions:
            continue
        for day, seconds in portions:
            daily[day] += seconds
        sessions.append({**dict(row), "day": portions[-1][0].isoformat(),
                         "seconds": sum(seconds for _, seconds in portions)})
    completed = db.execute(
        """SELECT COUNT(*) FROM tasks WHERE category='Study' AND done=1
           AND completed_at >= ? AND completed_at < ?""", (start, finish)
    ).fetchone()[0]
    return {"week": monday.isoformat(), "seconds": sum(daily.values()), "sessions": len(sessions),
            "study_tasks": completed, "daily": [{"day": day.isoformat(), "seconds": seconds}
                                               for day, seconds in daily.items()], "recent": sessions}


def calendar_totals(db, today):
    totals = defaultdict(int)
    for row in db.execute("SELECT seconds, ended_at, source FROM study_sessions WHERE ended_at < ?", (midnight(today + DAY),)):
        for day, seconds in session_days(row):
            if day <= today and seconds > 0:
                totals[day] += seconds
    return totals


def streak_stats(dates, today):
    run, longest = 0, 0
    previous = None
    for day in sorted(dates):
        run = run + 1 if previous is not None and previous + DAY == day else 1
        longest = max(longest, run)
        previous = day
    current = run if previous in {today, today - DAY} else 0
    return {"current": current, "longest": longest, "studied_today": today in dates}


def reminder_settings(settings):
    minutes = settings.get("study_reminder_minutes", DEFAULT_REMINDER_TIME)
    return {"enabled": bool(settings.get("study_reminder_enabled", 1)),
            "time": f"{minutes // 60:02d}:{minutes % 60:02d}"}
