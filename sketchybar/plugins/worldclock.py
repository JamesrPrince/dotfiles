#!/usr/bin/python3
"""World clock popup for SketchyBar, after Omarchy 4.5's Elsewhen (shell/plugins/panels/elsewhen).

Ported from Elsewhen's Model.js: the first-run seed (home plus four well-known cities, each at
least three hours from home and from each other, sorted eastward), the offset labels (+2h, or
UTC+2 after a click), the date and day labels, the WMO weather glyphs, and Open-Meteo for the
weather (no key, cached 20 minutes, fetched only when the popup opens).

Run by plugins/worldclock.sh, which exports the theme colours. State (cities and settings) is
~/.config/sketchybar/.worldclock.json, git-ignored; edit "cities" there to change the list.
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

STATE = os.environ.get("WORLDCLOCK_STATE") or os.path.expanduser("~/.config/sketchybar/.worldclock.json")
CACHE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "sketchybar_worldclock_weather.json")
WEATHER_TTL = 20 * 60
ITEM = "worldclock"
SB = "/usr/local/bin/sketchybar"
if not os.path.exists(SB):
    SB = "/opt/homebrew/bin/sketchybar"

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Elsewhen's SEED_CANDIDATES: (label, zone, rank), rank 1 best known
SEED_CANDIDATES = [
    ("Honolulu", "Pacific/Honolulu", 3), ("Anchorage", "America/Anchorage", 3),
    ("Los Angeles", "America/Los_Angeles", 2), ("Vancouver", "America/Vancouver", 3),
    ("Mexico City", "America/Mexico_City", 3), ("Chicago", "America/Chicago", 3),
    ("New York", "America/New_York", 1), ("Sao Paulo", "America/Sao_Paulo", 2),
    ("Buenos Aires", "America/Argentina/Buenos_Aires", 3), ("Reykjavik", "Atlantic/Reykjavik", 3),
    ("London", "Europe/London", 1), ("Lisbon", "Europe/Lisbon", 3), ("Paris", "Europe/Paris", 1),
    ("Berlin", "Europe/Berlin", 3), ("Madrid", "Europe/Madrid", 3), ("Rome", "Europe/Rome", 3),
    ("Cairo", "Africa/Cairo", 3), ("Johannesburg", "Africa/Johannesburg", 3),
    ("Istanbul", "Europe/Istanbul", 3), ("Moscow", "Europe/Moscow", 3),
    ("Nairobi", "Africa/Nairobi", 3), ("Dubai", "Asia/Dubai", 2), ("Karachi", "Asia/Karachi", 3),
    ("Delhi", "Asia/Kolkata", 2), ("Bangkok", "Asia/Bangkok", 3), ("Jakarta", "Asia/Jakarta", 3),
    ("Singapore", "Asia/Singapore", 2), ("Hong Kong", "Asia/Hong_Kong", 2),
    ("Shanghai", "Asia/Shanghai", 2), ("Perth", "Australia/Perth", 3), ("Seoul", "Asia/Seoul", 3),
    ("Tokyo", "Asia/Tokyo", 1), ("Sydney", "Australia/Sydney", 2), ("Auckland", "Pacific/Auckland", 3),
]
DAY_MIN = 1440

# Elsewhen's weather glyphs (Material Design Icons): sunny is white-balance-sunny on purpose
GLYPHS = {"sunny": "\U000F05A8", "partly": "\U000F0595", "cloudy": "\U000F0590",
          "rain": "\U000F0597", "snow": "\U000F0598"}

ENV = os.environ
WHITE = ENV.get("WHITE", "0xffffffff")
GREY = ENV.get("GREY", "0xff888888")
DIM = "0xb3" + WHITE[4:]            # secondary text
FAINT = "0x80" + WHITE[4:]          # tertiary text
FLAT = ENV.get("BAR_STYLE") == "flat"
TEXT_FONT = ENV.get("TEXT_FONT", "Nunito")
NF = "Maple Mono NF"
STRIP_CELLS = 40                    # the day strip, 36 minutes a cell, aligned to home time
CELL_MIN = DAY_MIN // STRIP_CELLS
WORK_DEFAULT = (9, 17)              # local working hours; "workHours": [9, 17] in state overrides, per city too
WORK_DAYS = (0, 1, 2, 3, 4)         # Monday to Friday
SHIFT_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "sketchybar_worldclock_shift")
SIG_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "sketchybar_worldclock_groups")
SHIFT_STEP = 30                     # minutes per scroll step
SHIFT_MAX = 48 * 60
SCROLL_GAP = 0.12                   # seconds between steps, so one swipe is a few steps, not dozens
MAX_CITIES = 8
SUN = ENV.get("YELLOW", "0xffe0af68")
if ENV.get("THEME") == "matteblack":
    SUN = ENV.get("GREEN", SUN)     # Matte Black's yellow slot is a red: its amber sits in the green slot


# ---- state -------------------------------------------------------------------------------------

def home_zone():
    try:
        p = os.path.realpath("/etc/localtime")
        return p.split("zoneinfo/", 1)[1]
    except Exception:
        return "UTC"


def offset_min(zone, now=None):
    now = now or datetime.now(timezone.utc)
    return int(now.astimezone(ZoneInfo(zone)).utcoffset().total_seconds() // 60)


def seed(home):
    """Elsewhen's pickSeedZones: four cities, gap 3h, relaxing to 2h then 1h, sorted eastward."""
    home_label = home.split("/")[-1].replace("_", " ")
    h = offset_min(home)

    def dial(a, b):
        d = abs(a - b) % DAY_MIN
        return min(d, DAY_MIN - d)

    picked = []
    for gap in (180, 120, 60):
        picked = []
        for rank in (1, 2, 3):
            for label, zone, r in SEED_CANDIDATES:
                if r != rank or len(picked) >= 4 or zone == home or label.lower() == home_label.lower():
                    continue
                east = (offset_min(zone) - h) % DAY_MIN
                if min(east, DAY_MIN - east) < gap or any(dial(p[2], east) < gap for p in picked):
                    continue
                picked.append((label, zone, east))
        if len(picked) >= 4:
            break
    picked.sort(key=lambda p: p[2])
    return [{"name": home_label, "zone": home}] + [{"name": l, "zone": z} for l, z, _ in picked]


def load_state():
    try:
        with open(STATE) as f:
            st = json.load(f)
    except Exception:
        st = {}
    if not st.get("cities"):
        st["cities"] = seed(home_zone())
        st.setdefault("hour24", True)          # the bar's own clock is 24-hour
        st.setdefault("offsetMode", "home")
        st.setdefault("units", "F" if ENV.get("APPLE_LOCALE", "").endswith("_US") else "C")
        save_state(st)
    return st


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=2, ensure_ascii=False)
    os.replace(tmp, STATE)


# ---- weather (Open-Meteo, no key) ----------------------------------------------------------------

def fetch_json(url):
    import urllib.request              # lazy: it costs 0.25 s to import, and a tick or scroll never fetches
    req = urllib.request.Request(url, headers={"User-Agent": "sketchybar-worldclock"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search?"


def pick_place(results, query):
    """The best geocoder result for a typed name: only results with coordinates and a real zone;
    an exact name match (ignoring case) beats a partial one; otherwise the API's own order, which
    is by relevance and population. Returns {name, zone, lat, lon, country} or None."""
    good = []
    for r in results or []:
        try:
            ZoneInfo(r["timezone"])
            good.append({"name": r["name"], "zone": r["timezone"], "country": r.get("country", ""),
                         "lat": round(r["latitude"], 5), "lon": round(r["longitude"], 5)})
        except Exception:
            continue
    exact = [g for g in good if g["name"].casefold() == (query or "").strip().casefold()]
    return (exact or good or [None])[0]


def search_place(query):
    """('ok', place), ('nomatch', None) or ('network', None)."""
    q = urllib.parse.urlencode({"name": query.strip(), "count": 10, "format": "json"})
    try:
        res = fetch_json(GEOCODE_URL + q).get("results") or []
    except Exception:
        return "network", None
    place = pick_place(res, query)
    return ("ok", place) if place else ("nomatch", None)


def geocode(city):
    """By the city's name, preferring a match on the same zone (Elsewhen geocodes by label)."""
    q = urllib.parse.urlencode({"name": city["name"], "count": 10, "format": "json"})
    res = fetch_json(GEOCODE_URL + q).get("results") or []
    same = [r for r in res if r.get("timezone") == city["zone"]]
    pick = (same or res or [None])[0]
    if pick:
        city["lat"], city["lon"] = round(pick["latitude"], 5), round(pick["longitude"], 5)


def refresh_weather(st, force=False):
    cache = read_cache()
    if not force and time.time() - cache.get("t", 0) < WEATHER_TTL and \
            all(key(c) in cache.get("data", {}) for c in st["cities"]):
        return False
    changed = False
    for c in st["cities"]:
        if "lat" not in c:
            try:
                geocode(c)
                changed = True
            except Exception:
                pass
    if changed:
        save_state(st)
    placed = [c for c in st["cities"] if "lat" in c]
    if not placed:
        return False
    q = urllib.parse.urlencode({
        "latitude": ",".join(str(c["lat"]) for c in placed),
        "longitude": ",".join(str(c["lon"]) for c in placed),
        "current": "temperature_2m,weather_code",
        "daily": "sunrise,sunset", "timezone": "auto", "forecast_days": 1,
    })
    try:
        out = fetch_json("https://api.open-meteo.com/v1/forecast?" + q)
    except Exception:
        return False                       # keep the previous reading
    out = out if isinstance(out, list) else [out]
    data = cache.get("data", {})
    for c, o in zip(placed, out):
        cur, daily = o.get("current") or {}, o.get("daily") or {}
        data[key(c)] = {"c": cur.get("temperature_2m"), "w": cur.get("weather_code"),
                        "sunrise": (daily.get("sunrise") or [None])[0],
                        "sunset": (daily.get("sunset") or [None])[0]}
    with open(CACHE, "w") as f:
        json.dump({"t": time.time(), "data": data}, f)
    return True


def read_cache():
    try:
        with open(CACHE) as f:
            return json.load(f)
    except Exception:
        return {}


def key(c):
    return c["name"] + "|" + c["zone"]


def weather_kind(code):
    """Elsewhen's weatherKind: WMO codes to five glyphs. A missing code is not 0 (clear)."""
    if code is None or code == "":
        return ""
    c = int(code)
    if c <= 1: return "sunny"
    if c == 2: return "partly"
    if c in (3, 45, 48): return "cloudy"
    if 71 <= c <= 77 or c in (85, 86): return "snow"
    if 51 <= c <= 67 or 80 <= c <= 82 or 95 <= c <= 99: return "rain"
    return ""


def temp_label(fact, units):
    if not fact or fact.get("c") is None:
        return ""
    c = fact["c"]
    return f"{round(c)}°C" if units == "C" else f"{round(c * 9 / 5 + 32)}°F"


# ---- rows ----------------------------------------------------------------------------------------

def utc_label(m):
    if m == 0:
        return "UTC"
    h, mm = divmod(abs(m), 60)
    return "UTC" + ("-" if m < 0 else "+") + str(h) + (f":{mm:02d}" if mm else "")


def relative_label(m, home_m):
    d = m - home_m
    if d == 0:
        return ""
    hours = round(d / 60, 1)
    hours = int(hours) if hours == int(hours) else hours
    return ("+" if d > 0 else "") + f"{hours}h"


def day_label(delta):
    if delta == 0: return ""
    if delta == 1: return "Tomorrow"
    if delta == -1: return "Yesterday"
    n = abs(delta)
    return ("+" if delta > 0 else "-") + f"{n} day" + ("" if n == 1 else "s")


def fmt_time(t, hour24):
    if hour24:
        return t.strftime("%H:%M")
    return f"{t.hour % 12 or 12}:{t.minute:02d} " + ("AM" if t.hour < 12 else "PM")


def frac(iso):
    """'2026-11-17T05:32' -> fraction of the day, in that city's own clock."""
    try:
        hh, mm = iso.split("T")[1].split(":")[:2]
        return (int(hh) * 60 + int(mm)) / DAY_MIN
    except Exception:
        return None


def is_lit(progress, fact):
    """Daylight at the city, as Elsewhen's day phase: now between its sunrise and sunset (read in the
    city's own clock). Elsewhen's 6 to 18 band stands in until the city is placed."""
    sr = frac((fact or {}).get("sunrise") or "")
    ss = frac((fact or {}).get("sunset") or "")
    if sr is None or ss is None:
        sr, ss = 6 / 24, 18 / 24
    return sr <= progress <= ss if sr <= ss else (progress >= sr or progress <= ss)


# ---- engine: shift, strip, model (no drawing, no sketchybar calls; see test_worldclock.py) ---------

def read_shift():
    """The scroll shift in minutes, 0 when none."""
    try:
        with open(SHIFT_FILE) as f:
            return int(json.load(f).get("shift", 0))
    except Exception:
        return 0


def write_shift(minutes, last=None):
    try:
        with open(SHIFT_FILE) as f:
            old = json.load(f).get("last", 0)
    except Exception:
        old = 0
    with open(SHIFT_FILE, "w") as f:
        json.dump({"shift": int(minutes), "last": old if last is None else last}, f)


def reset_shift():
    try:
        os.remove(SHIFT_FILE)
    except OSError:
        pass


def scroll_step(shift, delta):
    """One scroll step: delta < 0 (scroll down, as in keys.py) moves every clock 30 minutes later,
    delta > 0 earlier. Clamped to two days either way."""
    if not delta:
        return shift
    return max(-SHIFT_MAX, min(SHIFT_MAX, shift + (SHIFT_STEP if delta < 0 else -SHIFT_STEP)))


def scroll_delta(env):
    raw = env.get("SCROLL_DELTA", "")
    if not raw:
        try:
            raw = json.loads(env.get("INFO", "{}")).get("delta", 0)
        except ValueError:
            raw = 0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def shift_label(shift):
    if not shift:
        return ""
    h, m = divmod(abs(shift), 60)
    return ("+" if shift > 0 else "-") + (f"{h}h" if h else "") + (f" {m}m" if m and h else f"{m}m" if m else "")


def work_hours(st, city=None):
    """(start, end) in local hours: the city's own, else the state's, else 9 to 17. Bad values fall back."""
    for src in (city or {}, st or {}):
        w = src.get("workHours")
        try:
            a, b = float(w[0]), float(w[1])
            if 0 <= a <= 24 and 0 <= b <= 24 and a != b:
                return a, b
        except (TypeError, ValueError, IndexError, KeyError):
            pass
    return WORK_DEFAULT


def is_work(local, hours, days=WORK_DAYS):
    """Whether a local datetime is inside working hours on a working day (a window may wrap midnight)."""
    if local.weekday() not in days:
        return False
    m = local.hour * 60 + local.minute
    a, b = hours[0] * 60, hours[1] * 60
    return a <= m < b if a < b else (m >= a or m < b)


def strip_cells(zone, eff, home, hours, fact=None, days=WORK_DAYS):
    """The 24-hour strip for one city: STRIP_CELLS dicts {work, day, now}. Cell i covers home-local
    time [i*36, (i+1)*36) minutes after home midnight of the (shifted) day, so every city's strip lines up
    vertically; work and day are read in the city's own clock at the cell's middle. `now` marks the one
    cell holding the shifted time."""
    home_t = eff.astimezone(ZoneInfo(home))
    start = home_t.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    tz = ZoneInfo(zone)
    now_i = max(0, min(STRIP_CELLS - 1, int((eff - start).total_seconds() // 60 // CELL_MIN)))
    cells = []
    for i in range(STRIP_CELLS):
        local = (start + timedelta(minutes=i * CELL_MIN + CELL_MIN // 2)).astimezone(tz)
        cells.append({"work": is_work(local, hours, days),
                      "day": is_lit((local.hour * 60 + local.minute) / DAY_MIN, fact),
                      "now": i == now_i})
    return cells


RUN_MIN = 10                        # the rails' resolution: 144 samples a day, about 2 px


def work_runs(zone, eff, home, hours, days=WORK_DAYS):
    """Working time on the home day axis as runs [(a, b)] of day fractions (0 is home midnight of the
    shifted day). Read in the city's own clock every RUN_MIN minutes, so a window that wraps midnight in
    its own zone can give two runs. Exact to RUN_MIN."""
    home_t = eff.astimezone(ZoneInfo(home))
    start = home_t.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    tz = ZoneInfo(zone)
    n = DAY_MIN // RUN_MIN
    runs, open_at = [], None
    for i in range(n):
        on = is_work((start + timedelta(minutes=i * RUN_MIN + RUN_MIN // 2)).astimezone(tz), hours, days)
        if on and open_at is None:
            open_at = i
        elif not on and open_at is not None:
            runs.append((open_at / n, i / n))
            open_at = None
    if open_at is not None:
        runs.append((open_at / n, 1.0))
    return runs


def intersect_runs(a, b):
    out = []
    for x0, x1 in a:
        for y0, y1 in b:
            lo, hi = max(x0, y0), min(x1, y1)
            if hi > lo:
                out.append((lo, hi))
    return sorted(out)


def desk_state(t, hours, days=WORK_DAYS):
    """(working, minutes, event): at their desk or not at the local moment t, the minutes until that
    changes, and the local datetime when it does. Looks up to 9 days ahead; (working, None, None) when
    it never changes (cannot happen with a work day, but a bad state file must not hang the popup)."""
    now_on = is_work(t, hours, days)
    midnight = t.replace(hour=0, minute=0, second=0, microsecond=0)
    t_utc = t.astimezone(timezone.utc)
    marks = []
    for d in range(-1, 10):
        for h in hours:
            marks.append(midnight + timedelta(days=d, minutes=int(round(h * 60))))
    for ev in sorted(marks, key=lambda x: x.astimezone(timezone.utc)):
        m = (ev.astimezone(timezone.utc) - t_utc).total_seconds() / 60
        if m <= 0:
            continue
        # the state just after the mark, in the city's own clock
        if is_work(ev, hours, days) != now_on or is_work(ev + timedelta(minutes=1), hours, days) != now_on:
            return now_on, int(round(m)), ev
    return now_on, None, None


def fmt_in(m):
    if m is None:
        return ""
    if m < 60:
        return f"{m}m"
    if m < DAY_MIN:
        h, mm = divmod(m, 60)
        return f"{h}h {mm}m" if mm else f"{h}h"
    d, rest = divmod(m, DAY_MIN)
    h = rest // 60
    return f"{d}d {h}h" if h else f"{d}d"


def desk_line(working, minutes, event, t, hour24):
    """'Closes 17:00, in 4h 28m' or 'Opens Tue 09:00, in 15h 58m' (the weekday when it is not today)."""
    if minutes is None:
        return "No set hours"
    day = "" if event.date() == t.date() else WEEKDAYS[event.weekday()] + " "
    return f"{'Closes' if working else 'Opens'} {day}{fmt_time(event, hour24)}, in {fmt_in(minutes)}"


def groups_of(cities):
    """Indices of the cities that are not home, split into At their desk and Away, in list order."""
    rest = [c for c in cities if not c["is_home"]]
    return {"desk": [c["i"] for c in rest if c["desk"]], "away": [c["i"] for c in rest if not c["desk"]]}


def clock_model(st, now=None, shift=0, facts=None, home=None):
    """Everything a render needs, for the shifted moment. Returns
    {home: {name, zone, time, date, frac, temp, kind, lit}, shift, shift_label, shifted, groups, cities: [...]}
    where each city is {i, name, zone, time, date, offset, day_delta, lit, working, temp, kind,
    is_home, desk, desk_min, desk_line, runs, shared, strip: [{work, day, now}]}. runs and shared are
    fractions of the home day: the city's working time, and the part of it that is home's working time too."""
    now = (now or datetime.now(timezone.utc)) + timedelta(minutes=shift)
    home = home or home_zone()
    hour24, units, mode = st.get("hour24", True), st.get("units", "C"), st.get("offsetMode", "home")
    facts = read_cache().get("data", {}) if facts is None else facts
    home_t = now.astimezone(ZoneInfo(home))
    home_m = offset_min(home, now)
    home_c = next((c for c in st["cities"] if c["zone"] == home), None)
    here = home_c["name"] if home_c else home.split("/")[-1].replace("_", " ")
    home_runs = work_runs(home, now, home, work_hours(st, home_c))
    cities = []
    for i, c in enumerate(st["cities"]):
        try:
            tz = ZoneInfo(c["zone"])
        except Exception:
            continue
        t = now.astimezone(tz)
        m = int(t.utcoffset().total_seconds() // 60)
        delta = (t.date() - home_t.date()).days
        fact = facts.get(key(c))
        dl = day_label(delta)
        rel = relative_label(m, home_m)
        hours = work_hours(st, c)
        desk, desk_min, ev = desk_state(t, hours)
        runs = work_runs(c["zone"], now, home, hours)
        cities.append({
            "i": i, "name": c["name"], "zone": c["zone"], "time": fmt_time(t, hour24), "hour24": hour24,
            "date": f"{WEEKDAYS[t.weekday()]} {MONTHS[t.month - 1]} {t.day}" + (" · " + dl if dl else ""),
            "offset": (t.tzname() + (" " + rel if rel else "")) if mode == "home" else utc_label(m),
            "day_delta": delta, "day_label": dl, "lit": is_lit((t.hour * 60 + t.minute) / DAY_MIN, fact),
            "working": is_work(t, hours), "temp": temp_label(fact, units),
            "kind": weather_kind((fact or {}).get("w")),
            "is_home": c["zone"] == home, "desk": desk, "desk_min": desk_min,
            "desk_line": desk_line(desk, desk_min, ev, t, hour24),
            "runs": runs, "shared": intersect_runs(runs, home_runs),
            "strip": strip_cells(c["zone"], now, home, hours, fact)})
    hf = facts.get(key(home_c)) if home_c else None
    frac_now = (home_t.hour * 60 + home_t.minute) / DAY_MIN
    return {"home": {"name": here, "zone": home, "time": fmt_time(home_t, hour24), "hour24": hour24,
                     "date": f"{WEEKDAYS[home_t.weekday()]} {home_t.day:02d} {MONTHS[home_t.month - 1]}, {home_t.tzname()}",
                     "frac": frac_now, "lit": is_lit(frac_now, hf), "temp": temp_label(hf, units),
                     "kind": weather_kind((hf or {}).get("w"))},
            "shift": shift, "shift_label": shift_label(shift), "shifted": bool(shift),
            "groups": groups_of(cities), "cities": cities}


# ---- engine: adding and removing cities -----------------------------------------------------------

def add_city(st, place):
    """Appends a geocoded place to the state. Returns 'added', 'duplicate' or 'full'."""
    if any(c["name"].casefold() == place["name"].casefold() and c["zone"] == place["zone"] for c in st["cities"]):
        return "duplicate"
    if len(st["cities"]) >= MAX_CITIES:
        return "full"
    st["cities"].append({k: place[k] for k in ("name", "zone", "lat", "lon")})
    return "added"


def remove_city(st, index):
    """Removes one city. Returns 'removed', 'last' (the list may not go empty) or 'missing'."""
    if not 0 <= index < len(st["cities"]):
        return "missing"
    if len(st["cities"]) == 1:
        return "last"
    del st["cities"][index]
    return "removed"


def add_flow(st, ask, search, say, save):
    """The Add a city story with its seams passed in. ask(prompt) -> text or None (cancel);
    search(name) -> (status, place); say(message); save(st). Returns the outcome word."""
    name = ask("Type a city name, for example Nairobi.")
    if name is None:
        return "cancel"
    name = name.strip()
    if not name:
        say("Type a city name to add it.")
        return "empty"
    status, place = search(name)
    if status == "network":
        say("Could not reach the place lookup. Check the connection and try again.")
        return "network"
    if status == "nomatch":
        say(f"No city called {name}. Check the spelling, or try a larger city nearby.")
        return "nomatch"
    out = add_city(st, place)
    if out == "duplicate":
        say(f"{place['name']} is already in the list.")
    elif out == "full":
        say(f"The list is full at {MAX_CITIES} cities. Remove one first.")
    else:
        save(st)
    return out


def remove_flow(st, index, confirm, say, save):
    if not 0 <= index < len(st["cities"]):
        return "missing"
    name = st["cities"][index]["name"]
    if len(st["cities"]) == 1:
        say("The last city cannot be removed.")
        return "last"
    if not confirm(f"Remove {name} from the world clock?"):
        return "cancel"
    remove_city(st, index)
    save(st)
    return "removed"


# ---- dialogs (osascript, no System Events; the pattern of wifi_join.sh) ---------------------------

ASK_OSA = '''on run argv
  tell current application to activate
  set r to display dialog (item 1 of argv) with title "Add a city" default answer "" buttons {"Cancel", "Add city"} default button "Add city" with icon note giving up after 120
  if gave up of r then error number -128
  return text returned of r
end run'''
SAY_OSA = '''on run argv
  tell current application to activate
  display dialog (item 1 of argv) with title "World clock" buttons {"OK"} default button "OK" with icon caution giving up after 30
end run'''
CONFIRM_OSA = '''on run argv
  tell current application to activate
  set r to display dialog (item 1 of argv) with title "World clock" buttons {"Cancel", "Remove"} default button "Cancel" with icon caution giving up after 60
  if gave up of r then error number -128
end run'''


def osa(script, arg):
    r = subprocess.run(["/usr/bin/osascript", "-", arg], input=script, capture_output=True, text=True)
    return r.returncode, r.stdout.rstrip("\n")


def ask(prompt):
    if "WORLDCLOCK_ANSWER" in ENV:                     # test hook: no dialog, no focus taken
        return None if ENV["WORLDCLOCK_ANSWER"] == "<cancel>" else ENV["WORLDCLOCK_ANSWER"]
    rc, out = osa(ASK_OSA, prompt)
    return out if rc == 0 else None


def say(message):
    if "WORLDCLOCK_ANSWER" in ENV:
        print(message)
        return
    osa(SAY_OSA, message)


def confirm(message):
    if "WORLDCLOCK_ANSWER" in ENV:
        print(message)
        return ENV.get("WORLDCLOCK_CONFIRM") == "yes"
    return osa(CONFIRM_OSA, message)[0] == 0


# ---- drawing -------------------------------------------------------------------------------------
# Direction C, Desk. The popup is a stack of rows (SketchyBar stacks popup items and clips each to its
# own row), no cards: a big home time, then the cities grouped At their desk and Away. A city is a name
# and time row, a desk line ("Closes 17:00, in 4h 28m") and a thin rail of three rows under one shared
# hour ruler: the now marker (a 2 px bar), the working band (8 px) and the hours shared with home.
# Every bar is an item background placed by item padding_left and width, so it lands at an exact x. No label or icon backgrounds, no offsets, no borders, no radius: SketchyBar 2.24.1 died on those.

W = 320                              # the popup's width
PAD_X = 16                           # text and rails inset
SW = W - 2 * PAD_X                   # the rail's width: one home day
CLEAR = "0x00000000"
H_HERO, H_META, H_RULER, H_SEC, H_NAME, H_DESK = 46, 18, 14, 22, 26, 16
H_TICK, H_BAND, H_TINT, H_GAP = 6, 8, 4, 8
MAPLE_CHAR = 5.4                     # Maple Mono NF Regular 9: one cell, for the ruler's spaces
MOON = "\U000F0594"
ACCENT = ENV.get("ACCENT", WHITE)


def alpha(color, aa):
    return "0x" + aa + color[4:]


RULE = alpha(WHITE, "26")
BAND_DESK, BAND_AWAY = alpha(WHITE, "5c"), alpha(WHITE, "30")
TINT = alpha(ACCENT, "d0")


def sb(*args):
    subprocess.run([SB, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def popup_open():
    try:
        out = subprocess.run([SB, "--query", ITEM], capture_output=True, text=True).stdout
        return json.loads(out)["popup"]["drawing"] == "on"
    except Exception:
        return False


def weather_text(c):
    glyph = GLYPHS.get(c["kind"], "") if c["kind"] else ""
    if glyph and c["kind"] == "sunny" and not c["lit"]:
        glyph = MOON
    return (c["temp"] + (" " + glyph if glyph else "")).strip()


def span(runs):
    """The run to draw as one bar: the longest. (A window that wraps midnight in its own zone has two
    runs; the shorter one is not drawn, the ruler and the marker still say where now is.)"""
    return max(runs, key=lambda r: r[1] - r[0]) if runs else None


def bar(run, color, minimum=2):
    """An exact bar for a run of day fractions: item width is the bar's width, item padding_left is its
    x and padding_right the rest of the row (so the row stays W wide). Setting background.padding_left
    would set the same item padding, and a bar must not widen the popup. No run: a 1 px clear bar."""
    if not run:
        return ["width=1", "padding_left=0", f"padding_right={W - 1}", f"background.color={CLEAR}"]
    x0 = PAD_X + int(round(run[0] * SW))
    x1 = max(x0 + minimum, PAD_X + int(round(run[1] * SW)))
    return [f"width={x1 - x0}", f"padding_left={x0}", f"padding_right={max(0, W - x1)}", f"background.color={color}"]


def marker_run(frac):
    x = max(0.0, min(1.0 - 3 / SW, frac - 1.5 / SW))
    return (x, x + 3 / SW)


def ruler_text():
    cols = [round(k * SW / 4 / MAPLE_CHAR) for k in range(4)]
    out = ""
    for k, col in enumerate(cols):
        out += " " * (col - len(out)) + f"{k * 6:02d}"
    return out


def sig_of(model):
    return json.dumps(model["groups"])


def read_sig():
    try:
        with open(SIG_FILE) as f:
            return f.read()
    except OSError:
        return ""


def write_sig(model):
    with open(SIG_FILE, "w") as f:
        f.write(sig_of(model))


def hero_props(model):
    """What changes in the hero when the clocks are shifted: the time and the second line turn amber
    (SUN) and the right side becomes the Back to now action."""
    h, shifted = model["home"], model["shifted"]
    plugin = os.path.expanduser("~/.config/sketchybar/plugins/worldclock.sh")
    return {
        "hero": ["--set", "worldclock.hero", "icon=" + h["time"], "icon.color=" + (SUN if shifted else WHITE)],
        "meta": ["--set", "worldclock.meta",
                 "icon=" + (f"Shifted by {model['shift_label']}" if shifted else h["date"]),
                 "icon.color=" + (SUN if shifted else DIM),
                 "label=" + ("\U000F0450 Back to now" if shifted else weather_text(h)),
                 "label.color=" + (SUN if shifted else DIM),
                 f"label.font={NF}:{'Bold' if shifted else 'Regular'}:11.0",
                 "click_script=" + (f"{plugin} reset" if shifted else f"{plugin} toggle units")]}


def city_props(c, model):
    n = f"worldclock.c{c['i']}"
    desk = c["desk"]
    return ["--set", n + ".n", "label=" + c["time"],
            "icon=" + c["name"] + (", " + c["day_label"].lower() if c["day_label"] else ""),
            "--set", n + ".d", "icon=" + c["desk_line"],
            "label=" + weather_text(c),
            "--set", n + ".t", *bar(marker_run(model["home"]["frac"]), WHITE),
            "--set", n + ".b", *bar(span(c["runs"]), BAND_AWAY if not desk else BAND_DESK),
            "--set", n + ".u", *bar(span(c["shared"]), TINT)]


def update(model):
    """The cheap tick: --set on the rows render() made. A rebuild only when a city changed group."""
    if sig_of(model) != read_sig():
        render(load_state(), model["shift"], model)
        return
    hp = hero_props(model)
    a = hp["hero"] + hp["meta"]
    for c in model["cities"]:
        if not c["is_home"]:
            a += city_props(c, model)
    sb(*a)


FACE = TEXT_FONT


def render(st, shift=0, model=None):
    """The popup. popup.height must stay positive (-1 crashes SketchyBar 2.24.1 in popup_draw), and the
    popup is aligned right under the globe, whatever else reset it."""
    model = model or clock_model(st, shift=shift)
    plugin = os.path.expanduser("~/.config/sketchybar/plugins/worldclock.sh")

    def row(name, height, **kw):
        """One popup row: fixed height, transparent, listening for the scroll wheel."""
        p = ["--add", "item", name, "popup." + ITEM, "--set", name, f"width={W}", f"script={plugin}",
             "padding_left=0", "padding_right=0", "background.drawing=on", f"background.height={height}",
             f"background.corner_radius={kw.pop('radius', 0)}", f"background.color={CLEAR}",
             f"icon.padding_left={PAD_X}", "icon.padding_right=0", "label.padding_left=0", f"label.padding_right={PAD_X}"]
        for k, v in kw.items():
            p.append(f"{k.replace('__', '.')}={v}")
        p += ["--subscribe", name, "mouse.scrolled"]
        return p

    def bar_row(name, height, run, color, radius=0):
        p = row(name, height, radius=radius, **{"icon__drawing": "off", "label__drawing": "off"})
        return p + ["--set", name, *bar(run, color)]

    def text(side, value, font, style, size, color, width, align):
        return {f"{side}": value, f"{side}__font": f"{font}:{style}:{size}",
                f"{side}__color": color, f"{side}__width": width, f"{side}__align": align}

    def off(side):
        return {f"{side}__drawing": "off"}

    h, shifted = model["home"], model["shifted"]
    a = ["--set", ITEM, "popup.height=2", "popup.align=right", "--remove", "/worldclock\\..*/"]
    a += row("worldclock.top", 8, **off("icon"), **off("label"))
    a += row("worldclock.hero", H_HERO, click_script=f"{plugin} toggle hour24",
             **text("icon", h["time"], FACE, "Bold", 34.0, SUN if shifted else WHITE, 190, "left"),
             **text("label", h["name"], FACE, "Bold", 13.0, WHITE, W - 190 - 2 * PAD_X, "right"))
    a += row("worldclock.meta", H_META,
             **text("icon", "", NF, "Regular", 11.0, DIM, 190, "left"),
             **text("label", "", NF, "Regular", 11.0, DIM, W - 190 - 2 * PAD_X, "right"))
    a += row("worldclock.ruler", H_RULER, **off("icon"),
             **text("label", ruler_text(), NF, "Regular", 9.0, FAINT, SW, "left"))
    a += ["--set", "worldclock.ruler", f"label.padding_left={PAD_X}"]

    def section(name, title):
        out = bar_row(name + ".rule", 1, (0, 1), RULE)
        out += row(name, H_SEC, **off("label"),
                   **text("icon", title, NF, "Bold", 11.0, DIM, SW, "left"))
        return out

    def city(c, away):
        n = f"worldclock.c{c['i']}"
        face_col = DIM if away else WHITE
        out = row(n + ".n", H_NAME, click_script=f"{plugin} city {c['i']}",
                  **text("icon", c["name"] + (", " + c["day_label"].lower() if c["day_label"] else ""), FACE, "Bold", 13.0, face_col, 190, "left"),
                  **text("label", c["time"], FACE, "Bold", 17.0, face_col, W - 190 - 2 * PAD_X, "right"))
        out += row(n + ".d", H_DESK, click_script=f"{plugin} toggle units",
                   **text("icon", c["desk_line"], NF, "Regular", 11.0, DIM if not away else FAINT, 210, "left"),
                   **text("label", weather_text(c),
                          NF, "Regular", 11.0, DIM if not away else FAINT, W - 210 - 2 * PAD_X, "right"))
        out += bar_row(n + ".t", H_TICK, marker_run(h["frac"]), WHITE)
        out += bar_row(n + ".b", H_BAND, span(c["runs"]), BAND_AWAY if away else BAND_DESK, radius=4)
        out += bar_row(n + ".u", H_TINT, span(c["shared"]), TINT, radius=2)
        out += row(n + ".g", H_GAP, **off("icon"), **off("label"))
        return out

    byi = {c["i"]: c for c in model["cities"]}
    for key_, title, away in (("desk", "At their desk", False), ("away", "Away", True)):
        idx = model["groups"][key_]
        if idx:
            a += section(f"worldclock.s{key_}", title)
            for i in idx:
                a += city(byi[i], away)
    a += bar_row("worldclock.addrule", 1, (0, 1), RULE)
    a += row("worldclock.add", 30, click_script=f"{plugin} add",
             **text("icon", "\U000F0415 Add a city", NF, "Regular", 11.0, DIM, 150, "left"),
             **text("label", "Scroll to shift", NF, "Regular", 11.0, FAINT, W - 150 - 2 * PAD_X, "right"))
    a += row("worldclock.end", 8, **off("icon"), **off("label"))
    sb(*a)
    hp = hero_props(model)
    sb(*(hp["meta"]))
    write_sig(model)


# ---- entry ---------------------------------------------------------------------------------------

def refresh_in_background(force=False):
    subprocess.Popen([sys.executable, "-I", __file__, "--weather"] + (["force"] if force else []),
                     env=dict(ENV), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def popup_script():
    return os.path.expanduser("~/.config/sketchybar/plugins/popup.sh")


def close_popup():
    reset_shift()
    subprocess.run([popup_script(), ITEM, "off"])


def open_popup(st):
    reset_shift()
    render(st)
    subprocess.run([popup_script(), ITEM, "on"])
    refresh_in_background()


def scroll(now=None):
    """mouse.scrolled on an open popup: rate-limited steps of 30 minutes, then the cheap update."""
    now = time.time() if now is None else now
    delta = scroll_delta(ENV)
    if delta == 0:
        return None
    try:
        with open(SHIFT_FILE) as f:
            last = json.load(f).get("last", 0)
    except Exception:
        last = 0
    if now - last < SCROLL_GAP:
        return None
    shift = scroll_step(read_shift(), delta)
    write_shift(shift, last=now)
    update(clock_model(load_state(), shift=shift))
    return shift


def after_change(st):
    """A city was added or removed: redraw, bring the popup back."""
    open_popup(st)


def do_toggle(st, what):
    if ENV.get("MODIFIER") == "shift" or what == "units":
        st["units"] = "F" if st.get("units", "C") == "C" else "C"
    elif what == "offset":
        st["offsetMode"] = "utc" if st.get("offsetMode", "home") == "home" else "home"
    else:
        st["hour24"] = not st.get("hour24", True)
    save_state(st)
    render(st, shift=read_shift())


def main():
    argv = sys.argv[1:]
    st = load_state()
    sender = ENV.get("SENDER", "")
    if argv[:1] == ["--weather"]:
        if refresh_weather(st, force="force" in argv) and popup_open():
            render(st, shift=read_shift())
        return
    if argv[:1] == ["toggle"]:
        do_toggle(st, argv[1] if len(argv) > 1 else "")
        return
    if argv[:1] == ["city"]:                       # a city row's first line: option-click removes
        i = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else -1
        if ENV.get("MODIFIER") in ("alt", "option"):
            close_popup()
            if remove_flow(st, i, confirm, say, save_state) == "removed":
                after_change(st)
            return
        do_toggle(st, "hour24")
        return
    if argv[:1] == ["add"]:
        close_popup()
        if add_flow(st, ask, search_place, say, save_state) in ("added", "duplicate", "full", "nomatch", "network", "empty"):
            after_change(load_state())
        return
    if argv[:1] == ["reset"]:
        reset_shift()
        update(clock_model(st))
        return
    if argv[:1] == ["close"]:
        close_popup()
        return
    if sender == "mouse.scrolled":
        scroll()
        return
    if sender in ("routine", "forced"):
        if popup_open():
            update(clock_model(st, shift=read_shift()))
        return
    if sender != "mouse.clicked":
        return
    if ENV.get("BUTTON") in ("right", "middle"):
        refresh_in_background(force=True)
        return
    if popup_open():
        close_popup()
        return
    open_popup(st)


if __name__ == "__main__":
    main()
