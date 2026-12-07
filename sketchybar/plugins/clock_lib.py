#!/usr/bin/env python3
"""Clock engine for the bar: forex sessions, workday progress, month grid, pre-meeting
state, and the minute ticker. Pure functions that take `now`, so the tests need no clock.

Command line (what the shell plugins call, one process per run):
  clock_lib.py bar flat|centre  key=value lines for plugins/calendar.sh and the popup
  clock_lib.py grid           the month grid, one row per line
  clock_lib.py tick           long-lived: fires `sketchybar --trigger calendar_tick` at each :00
"""
import calendar
import math
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(os.path.dirname(HERE), "clock.conf")

# --- Forex sessions (T1) -----------------------------------------------------------------------
# Local opening hours in each city's own zone, so daylight saving moves them. Trading days are
# the local Monday to Friday; the whole market is closed from Friday 22:00 UTC to Sunday 22:00 UTC.
SESSIONS = [
    ("Sydney", "Australia/Sydney", 7, 16),
    ("Tokyo", "Asia/Tokyo", 9, 18),
    ("London", "Europe/London", 8, 17),
    ("New York", "America/New_York", 8, 17),
]
MARKET_CLOSE = (4, 22)   # (weekday Friday, hour UTC)
MARKET_OPEN = (6, 22)    # Sunday


def _aware(now):
    return now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)


def market_open(now):
    """True while the forex market trades: not Fri 22:00 UTC to Sun 22:00 UTC."""
    n = _aware(now)
    if n.weekday() == 5:
        return False
    if n.weekday() == 4 and n.hour >= MARKET_CLOSE[1]:
        return False
    if n.weekday() == 6 and n.hour < MARKET_OPEN[1]:
        return False
    return True


def _market_windows(now):
    """Market open windows (UTC) from the week before to the week after `now`."""
    n = _aware(now)
    monday = (n - timedelta(days=n.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for w in (-1, 0, 1):
        sun = monday + timedelta(days=7 * w - 1, hours=MARKET_OPEN[1])
        fri = monday + timedelta(days=7 * w + 4, hours=MARKET_CLOSE[1])
        out.append((sun, fri))
    return out


def session_windows(now):
    """[(name, open_utc, close_utc)] around `now`, clipped to the market windows."""
    n = _aware(now)
    wins = _market_windows(n)
    out = []
    for name, tz, h0, h1 in SESSIONS:
        z = ZoneInfo(tz)
        local = n.astimezone(z).date()
        for d in range(-2, 3):
            day = local + timedelta(days=d)
            if day.weekday() > 4:
                continue
            o = datetime(day.year, day.month, day.day, h0, tzinfo=z).astimezone(UTC)
            c = datetime(day.year, day.month, day.day, h1, tzinfo=z).astimezone(UTC)
            for ws, we in wins:
                lo, hi = max(o, ws), min(c, we)
                if lo < hi:
                    out.append((name, lo, hi))
    return out


def _fmt_span(minutes):
    if minutes >= 1440:
        d, rest = divmod(minutes, 1440)
        h = rest // 60
        return f"{d}d {h}h" if h else f"{d}d"
    if minutes >= 60:
        h, m = divmod(minutes, 60)
        return f"{h}h {m:02d}m" if m else f"{h}h"
    return f"{minutes}m"


def forex_sessions(now):
    """Forex session state at `now` (a datetime; naive means UTC).

    Returns a dict:
      active   list of open session names, in SESSIONS order
      overlap  True when London and New York are both open
      closed   True at the weekend close
      next     {"kind": "open"|"close", "session": name, "minutes": int} for the nearest change
      tag      "London", "London and New York overlap", "Between sessions" or "Market closed"
      text     tag plus the next change, sentence case
    """
    n = _aware(now)
    wins = session_windows(n)
    active = [s[0] for s in SESSIONS if any(w[0] == s[0] and w[1] <= n < w[2] for w in wins)]
    overlap = "London" in active and "New York" in active
    events = []
    for name, o, c in wins:
        if o > n:
            events.append((o, "open", name))
        if c > n:
            events.append((c, "close", name))
    events.sort(key=lambda e: (e[0], e[1] != "close"))
    nxt = None
    if events:
        t, kind, name = events[0]
        nxt = {"kind": kind, "session": name, "minutes": max(0, math.ceil((t - n).total_seconds() / 60))}
    closed = not market_open(n)
    if closed:
        tag = "Market closed"
    elif overlap:
        tag = "London and New York overlap"
    elif active:
        tag = " and ".join(active)
    else:
        tag = "Between sessions"
    if nxt:
        verb = "opens" if nxt["kind"] == "open" else "closes"
        who = nxt["session"] + " " if (not closed or nxt["kind"] != "open") else ""
        text = f"{tag}, {who}{verb} in {_fmt_span(nxt['minutes'])}".replace("Market closed, Sydney opens", "Market closed, opens")
    else:
        text = tag
    return {"active": active, "overlap": overlap, "closed": closed, "next": nxt, "tag": tag, "text": text}


# --- Workday progress (T3) ---------------------------------------------------------------------
def _hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def workday_progress(now, start="08:00", end="17:00", days="12345"):
    """Where `now` (local, naive or aware) sits in the working day.

    Returns {"state": "off"|"before"|"during"|"after", "fraction": 0..1, "percent": int,
             "text": str}. "off" is a day not in `days` (Monday=1). Fraction is 0 before the
    start and 1 after the end.
    """
    s, e = _hm(start), _hm(end)
    m = now.hour * 60 + now.minute + now.second / 60
    if str(now.isoweekday()) not in days or e <= s:
        return {"state": "off", "fraction": 0.0, "percent": 0, "text": "No workday"}
    if m < s:
        left = math.ceil(s - m)
        return {"state": "before", "fraction": 0.0, "percent": 0, "text": f"Workday starts in {_fmt_span(left)}"}
    if m >= e:
        return {"state": "after", "fraction": 1.0, "percent": 100, "text": "Workday done"}
    f = (m - s) / (e - s)
    p = int(f * 100)
    return {"state": "during", "fraction": f, "percent": p, "text": f"Workday {p}%"}


# --- Month grid (T4) ---------------------------------------------------------------------------
CELL = 4   # characters per day, so a bracketed today keeps the columns aligned


def month_grid(today):
    """Text rows for `today`'s month, Monday first, today in brackets.

    Returns {"title", "header", "rows", "today_row"}; every row is 7 * CELL characters wide.
    """
    cal = calendar.Calendar(firstweekday=0)
    header = "".join(f" {d} " for d in ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"))
    rows, today_row = [], None
    for i, week in enumerate(cal.monthdayscalendar(today.year, today.month)):
        cells = []
        for d in week:
            if d == 0:
                cells.append(" " * CELL)
            elif d == today.day:
                cells.append(f"[{d:2d}]")
                today_row = i
            else:
                cells.append(f" {d:2d} ")
        rows.append("".join(cells))
    return {"title": today.strftime("%B %Y"), "header": header, "rows": rows, "today_row": today_row}


# --- Pre-meeting state (T5) --------------------------------------------------------------------
def next_meeting(cache_lines, now, today=None):
    """Next timed meeting from the helper cache ("HH:MM<TAB>title" lines, today only).

    Mirrors plugins/next_event.sh: a meeting stays "next" for 60 s after its start.
    Returns None or {"title", "minutes"} (minutes rounded up, 0 or less means started).
    """
    d = today or now.date()
    for line in cache_lines:
        when, _, title = line.rstrip("\n").partition("\t")
        try:
            hh, mm = int(when[:2]), int(when[3:5])
            if len(when) != 5 or when[2] != ":":
                continue
            t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=now.tzinfo)
        except ValueError:
            continue
        secs = (t - now).total_seconds()
        if secs < -60:
            continue
        return {"title": title, "minutes": math.ceil(secs / 60)}
    return None


def premeeting(cache_lines, now, window=10):
    """Pre-meeting state: {"state": "none"|"pre"|"now", "minutes", "text", "title"}.

    "pre" within `window` minutes before the start ("in 8m"), "now" from the start to one
    minute after ("now"), otherwise "none" with empty text.
    """
    m = next_meeting(cache_lines, now)
    if m is None or m["minutes"] > window:
        return {"state": "none", "minutes": None, "text": "", "title": ""}
    if m["minutes"] <= 0:
        return {"state": "now", "minutes": 0, "text": "now", "title": m["title"]}
    return {"state": "pre", "minutes": m["minutes"], "text": f"in {m['minutes']}m", "title": m["title"]}


# --- Config and CLI ----------------------------------------------------------------------------
def load_conf(path=CONF):
    c = {"WORK_START": "08:00", "WORK_END": "17:00", "WORK_DAYS": "12345", "PREMEET_MIN": "10"}
    try:
        with open(path) as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    c[k.strip()] = v.strip()
    except OSError:
        pass
    return c


def read_cache():
    p = os.path.join(os.environ.get("TMPDIR", "/tmp"), "sketchybar_next")
    try:
        with open(p) as f:
            return f.read().splitlines()
    except OSError:
        return []


def bar_fields(now, style, conf, cache_lines):
    """Everything the bar and the popup need, as an ordered dict of strings.

    label is the whole clock text (the old shape); weekday and time are its two halves, which the
    flat bar draws as the icon and the label so the workday line can sit under the time only.
    """
    short = style != "flat"
    out = {
        "label": now.strftime("%H:%M") if short else now.strftime("%A %H:%M"),
        "icon": now.strftime("%a %d. %b"),
        "weekday": now.strftime("%a %d. %b") if short else now.strftime("%A"),
        "time": now.strftime("%H:%M"),
        "day": str(now.day),
        "dayname": now.strftime("%A"),
        "subtitle": f"{now.strftime('%B %Y')}, week {now.isocalendar()[1]}",
    }
    s = forex_sessions(now)
    out["session"] = s["text"]
    out["session_tag"] = s["tag"]
    out["overlap"] = "1" if s["overlap"] else "0"
    out["london_open"] = "1" if "London" in s["active"] else "0"
    out["ny_open"] = "1" if "New York" in s["active"] else "0"
    w = workday_progress(now, conf["WORK_START"], conf["WORK_END"], conf["WORK_DAYS"])
    out["work_state"] = w["state"]
    out["work_percent"] = str(w["percent"])
    out["work_fraction"] = f"{w['fraction']:.4f}"
    out["work"] = w["text"]
    p = premeeting(cache_lines, now, int(conf["PREMEET_MIN"]))
    out["meet_state"] = p["state"]
    out["meet"] = p["text"]
    return out


def cmd_bar(style):
    now = datetime.now().astimezone()
    for k, v in bar_fields(now, style, load_conf(), read_cache()).items():
        print(f"{k}={v}")


def cmd_grid():
    g = month_grid(date.today())
    print(g["title"])
    print(g["header"])
    for r in g["rows"]:
        print(r)


def cmd_tick():
    """Sleep to each minute boundary, then trigger the bar. One sleeping process, no polling.

    An exclusive lock on a file in $TMPDIR makes this the only ticker: a second one started in the same
    moment (two calendar.sh runs on a reload) cannot take the lock and exits at once. It writes the
    pidfile only once it holds the lock. It exits when the bar is gone (three failed triggers in a row)."""
    import fcntl
    tmp = os.environ.get("TMPDIR", "/tmp")
    lock = open(os.path.join(tmp, "sketchybar_clock_tick.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    env = dict(os.environ, PATH="/usr/local/bin:" + os.environ.get("PATH", ""))
    with open(os.path.join(tmp, "sketchybar_clock_tick.pid"), "w") as f:
        f.write(str(os.getpid()))
    # Sleep in steps of at most 5 s, re-reading the wall clock each time: after the Mac sleeps, one long
    # sleep would resume with its old remainder and miss the first minute after wake.
    last = int(time.time() // 60)
    failed = 0
    while True:
        t = time.time()
        time.sleep(min(5.0, 60 - (t % 60) + 0.005))
        m = int(time.time() // 60)
        if m != last:
            last = m
            r = subprocess.run(["sketchybar", "--trigger", "calendar_tick"], env=env, check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            failed = failed + 1 if r.returncode != 0 else 0
            if failed >= 3:
                return


if __name__ == "__main__":
    a = sys.argv[1:] or ["bar"]
    if a[0] == "bar":
        cmd_bar(a[1] if len(a) > 1 else "centre")
    elif a[0] == "grid":
        cmd_grid()
    elif a[0] == "tick":
        cmd_tick()
    else:
        sys.exit("usage: clock_lib.py bar [flat|centre] | grid | tick")
