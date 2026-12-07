#!/usr/bin/python3
"""Tests for the world clock engine: strip, shift, geocode pick, add and remove flows.
Run: /usr/bin/python3 -I plugins/test_worldclock.py   (no network, no sketchybar)"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["WORLDCLOCK_STATE"] = os.path.join(tempfile.mkdtemp(), "state.json")
import worldclock as w  # noqa: E402

w.SHIFT_FILE = os.path.join(tempfile.mkdtemp(), "shift")
UTC = timezone.utc
HOME = "Africa/Johannesburg"                                   # UTC+2, no DST


class Strip(unittest.TestCase):
    def test_forty_cells_and_one_now(self):
        eff = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)   # Monday 12:00 Johannesburg
        cells = w.strip_cells(HOME, eff, HOME, (9, 17))
        self.assertEqual(len(cells), 40)
        self.assertEqual([i for i, c in enumerate(cells) if c["now"]], [20])   # 12:00 / 36 min = 20

    def test_work_cells_for_home(self):
        eff = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
        cells = w.strip_cells(HOME, eff, HOME, (9, 17))
        # 09:00 is 540 min = cell 15; 17:00 is 1020 min = cell 28.33; cell 28 mid 17:00-ish is 1026 min: out
        work = [i for i, c in enumerate(cells) if c["work"]]
        self.assertEqual((work[0], work[-1]), (15, 27))

    def test_aligned_to_home_across_zones(self):
        eff = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
        ny = w.strip_cells("America/New_York", eff, HOME, (9, 17))   # NY is 7h behind Johannesburg
        work = [i for i, c in enumerate(ny) if c["work"]]
        # NY 09:00 = Johannesburg 16:00 = cell 26 ; NY 17:00 = Johannesburg 24:00 = end of strip
        self.assertEqual((work[0], work[-1]), (27, 39))   # cell 26 mid is 08:54 NY
        self.assertEqual([i for i, c in enumerate(ny) if c["now"]], [20])    # same cell for every city

    def test_weekend_is_not_work(self):
        eff = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)                       # Saturday
        self.assertFalse(any(c["work"] for c in w.strip_cells(HOME, eff, HOME, (9, 17))))

    def test_daylight_from_sunrise_sunset(self):
        fact = {"sunrise": "2026-12-07T05:30", "sunset": "2026-12-07T18:30"}
        cells = w.strip_cells(HOME, datetime(2026, 12, 7, 10, 0, tzinfo=UTC), HOME, (9, 17), fact)
        day = [i for i, c in enumerate(cells) if c["day"]]
        self.assertEqual((day[0], day[-1]), (9, 30))      # 05:30 is 330 min: cell 9 mid 05:48 in; 18:30 is 1110: cell 30 mid 18:18 in

    def test_shift_moves_now(self):
        eff = datetime(2026, 12, 7, 10, 0, tzinfo=UTC) + w.timedelta(minutes=90)
        cells = w.strip_cells(HOME, eff, HOME, (9, 17))
        self.assertEqual([i for i, c in enumerate(cells) if c["now"]], [22])  # 13:30 Johannesburg -> 810/36

    def test_work_hours_wrap_and_bad_values(self):
        self.assertEqual(w.work_hours({"workHours": [8, 16]}), (8, 16))
        self.assertEqual(w.work_hours({"workHours": "x"}), (9, 17))
        self.assertEqual(w.work_hours({"workHours": [8, 16]}, {"workHours": [10, 14]}), (10, 14))
        night = datetime(2026, 12, 7, 23, 0)
        self.assertTrue(w.is_work(night, (22, 6)))


class Shift(unittest.TestCase):
    def test_steps_and_direction(self):
        self.assertEqual(w.scroll_step(0, -1), 30)
        self.assertEqual(w.scroll_step(30, 1), 0)
        self.assertEqual(w.scroll_step(0, 0), 0)
        self.assertEqual(w.scroll_step(w.SHIFT_MAX, -1), w.SHIFT_MAX)

    def test_delta_parse(self):
        self.assertEqual(w.scroll_delta({"INFO": '{"delta": -2}'}), -2.0)
        self.assertEqual(w.scroll_delta({"SCROLL_DELTA": "3"}), 3.0)
        self.assertEqual(w.scroll_delta({"INFO": "garbage"}), 0.0)

    def test_labels(self):
        self.assertEqual([w.shift_label(m) for m in (0, 30, -30, 90, -120, 600)], ["", "+30m", "-30m", "+1h 30m", "-2h", "+10h"])

    def test_file_roundtrip_and_reset(self):
        w.reset_shift()
        self.assertEqual(w.read_shift(), 0)
        w.write_shift(-60)
        self.assertEqual(w.read_shift(), -60)
        w.reset_shift()
        self.assertEqual(w.read_shift(), 0)

    def test_scroll_rate_limit(self):
        w.reset_shift()
        w.update = lambda m: None
        w.ENV = {"INFO": '{"delta": -1}'}
        self.assertEqual(w.scroll(now=1000.0), 30)
        self.assertIsNone(w.scroll(now=1000.05))          # same swipe, too soon
        self.assertEqual(w.scroll(now=1000.5), 60)
        w.reset_shift()


class Model(unittest.TestCase):
    def test_model_shifted(self):
        st = {"cities": [{"name": "Johannesburg", "zone": HOME}, {"name": "London", "zone": "Europe/London"}], "hour24": True}
        now = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
        m = w.clock_model(st, now=now, shift=90, facts={}, home=HOME)
        self.assertEqual(m["home"]["time"], "13:30")
        self.assertEqual(m["cities"][1]["time"], "11:30")
        self.assertEqual(m["shift_label"], "+1h 30m")
        self.assertTrue(m["cities"][1]["working"])
        self.assertEqual(len(m["cities"][0]["strip"]), 40)


class Geocode(unittest.TestCase):
    R = [{"name": "Nairobi Hill", "latitude": 1.0, "longitude": 2.0, "timezone": "Africa/Nairobi"},
         {"name": "Nairobi", "latitude": -1.28333, "longitude": 36.81667, "timezone": "Africa/Nairobi", "country": "Kenya"},
         {"name": "Nairobi", "latitude": 7.3, "longitude": -7.6, "timezone": "Africa/Abidjan"}]

    def test_exact_name_first(self):
        p = w.pick_place(self.R, "nairobi")
        self.assertEqual((p["name"], p["zone"], p["lat"]), ("Nairobi", "Africa/Nairobi", -1.28333))

    def test_skips_bad_zone_and_missing_fields(self):
        r = [{"name": "X", "latitude": 1, "longitude": 1, "timezone": "Not/AZone"}, {"name": "Y"},
             {"name": "Z", "latitude": 1, "longitude": 1, "timezone": "Europe/Paris"}]
        self.assertEqual(w.pick_place(r, "x")["name"], "Z")

    def test_none(self):
        self.assertIsNone(w.pick_place([], "x"))
        self.assertIsNone(w.pick_place(None, "x"))


class Flows(unittest.TestCase):
    def setUp(self):
        self.said, self.saved = [], []
        self.st = {"cities": [{"name": "Johannesburg", "zone": HOME, "lat": 1, "lon": 1}]}
        self.place = {"name": "Nairobi", "zone": "Africa/Nairobi", "lat": -1.28, "lon": 36.82, "country": "Kenya"}

    def run_add(self, answer, found):
        return w.add_flow(self.st, lambda p: answer, lambda n: found, self.said.append, lambda s: self.saved.append(1))

    def test_added(self):
        self.assertEqual(self.run_add("Nairobi", ("ok", self.place)), "added")
        self.assertEqual([c["name"] for c in self.st["cities"]], ["Johannesburg", "Nairobi"])
        self.assertEqual(self.saved, [1])

    def test_cancel(self):
        self.assertEqual(self.run_add(None, None), "cancel")
        self.assertEqual(self.said, [])

    def test_empty(self):
        self.assertEqual(self.run_add("  ", None), "empty")
        self.assertEqual(len(self.said), 1)

    def test_no_match_and_network(self):
        self.assertEqual(self.run_add("Zzzz", ("nomatch", None)), "nomatch")
        self.assertIn("Zzzz", self.said[-1])
        self.assertEqual(self.run_add("Zzzz", ("network", None)), "network")
        self.assertIn("connection", self.said[-1])
        self.assertEqual(self.saved, [])

    def test_duplicate(self):
        self.st["cities"].append(dict(self.place))
        self.assertEqual(self.run_add("nairobi", ("ok", self.place)), "duplicate")
        self.assertIn("already", self.said[-1])
        self.assertEqual(self.saved, [])

    def test_remove_confirm_cancel_and_last(self):
        self.st["cities"].append(dict(self.place))
        self.assertEqual(w.remove_flow(self.st, 1, lambda m: False, self.said.append, lambda s: 0), "cancel")
        self.assertEqual(len(self.st["cities"]), 2)
        self.assertEqual(w.remove_flow(self.st, 1, lambda m: True, self.said.append, lambda s: self.saved.append(1)), "removed")
        self.assertEqual(w.remove_flow(self.st, 0, lambda m: True, self.said.append, lambda s: 0), "last")
        self.assertEqual(w.remove_flow(self.st, 5, lambda m: True, self.said.append, lambda s: 0), "missing")


STATE4 = {"cities": [{"name": "Johannesburg", "zone": HOME}, {"name": "Nairobi", "zone": "Africa/Nairobi"},
                     {"name": "London", "zone": "Europe/London"}, {"name": "New York", "zone": "America/New_York"}],
          "hour24": True}
MON_1232 = datetime(2026, 12, 7, 10, 32, tzinfo=UTC)     # Monday 12:32 Johannesburg, the mockup's frozen instant (14:32 there)


class Desk(unittest.TestCase):
    def test_fmt_in(self):
        self.assertEqual([w.fmt_in(m) for m in (7, 60, 88, 268, 1440, 1620, None)],
                         ["7m", "1h", "1h 28m", "4h 28m", "1d", "1d 3h", ""])

    def test_open_and_close_lines(self):
        m = w.clock_model(STATE4, now=MON_1232, facts={}, home=HOME)
        lines = {c["name"]: c["desk_line"] for c in m["cities"]}
        self.assertEqual(lines["Johannesburg"], "Closes 17:00, in 4h 28m")
        self.assertEqual(lines["London"], "Closes 17:00, in 6h 28m")
        self.assertEqual(lines["New York"], "Opens 09:00, in 3h 28m")   # 05:32 there

    def test_weekend_names_the_day(self):
        sat = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
        c = w.clock_model(STATE4, now=sat, facts={}, home=HOME)["cities"][2]
        self.assertFalse(c["desk"])
        self.assertEqual(c["desk_line"], "Opens Mon 09:00, in 47h".replace("47h", "1d 23h"))

    def test_friday_close_goes_to_monday(self):
        fri = datetime(2026, 12, 4, 16, 30, tzinfo=UTC)          # London 16:30 Friday
        working, mins, ev = w.desk_state(fri.astimezone(w.ZoneInfo("Europe/London")), (9, 17))
        self.assertEqual((working, mins), (True, 30))
        self.assertEqual(ev.hour, 17)

    def test_wrapping_window(self):
        t = datetime(2026, 12, 7, 23, 0, tzinfo=w.ZoneInfo("Europe/London"))
        working, mins, ev = w.desk_state(t, (22, 6))
        self.assertEqual((working, mins), (True, 7 * 60))

    def test_groups_exclude_home_and_flip_with_shift(self):
        m = w.clock_model(STATE4, now=MON_1232, facts={}, home=HOME)
        self.assertEqual(m["groups"], {"desk": [1, 2], "away": [3]})
        later = w.clock_model(STATE4, now=MON_1232, shift=210, facts={}, home=HOME)    # New York 09:02
        self.assertEqual(later["groups"], {"desk": [2, 3], "away": [1]})

    def test_runs_and_shared(self):
        m = w.clock_model(STATE4, now=MON_1232, facts={}, home=HOME)
        home, ny = m["cities"][0], m["cities"][3]
        self.assertEqual(len(home["runs"]), 1)
        self.assertAlmostEqual(home["runs"][0][0], 9 / 24, places=2)
        self.assertAlmostEqual(home["runs"][0][1], 17 / 24, places=2)
        self.assertAlmostEqual(ny["runs"][0][0], 16 / 24, places=2)          # 09:00 New York is 16:00 Johannesburg
        self.assertAlmostEqual(ny["shared"][0][0], 16 / 24, places=2)
        self.assertAlmostEqual(ny["shared"][0][1], 17 / 24, places=2)

    def test_far_city_wraps_to_two_runs(self):
        hawaii = w.work_runs("Pacific/Honolulu", datetime(2026, 12, 8, 10, 32, tzinfo=UTC), HOME, (9, 17))
        self.assertEqual(len(hawaii), 2)
        self.assertEqual(w.span(hawaii), max(hawaii, key=lambda r: r[1] - r[0]))

    def test_home_hero_fields(self):
        h = w.clock_model(STATE4, now=MON_1232, facts={}, home=HOME)["home"]
        self.assertEqual((h["time"], h["date"]), ("12:32", "Mon 07 Dec, SAST"))
        self.assertAlmostEqual(h["frac"], (12 * 60 + 32) / 1440)


class Draw(unittest.TestCase):
    def test_bar_is_exact_and_in_bounds(self):
        out = w.bar((0.5, 0.75), "0xff112233")
        x0, x1 = w.PAD_X + round(0.5 * w.SW), w.PAD_X + round(0.75 * w.SW)
        self.assertEqual(out[:3], [f"width={x1 - x0}", f"padding_left={x0}", f"padding_right={w.W - x1}"])
        self.assertEqual(x0 + (x1 - x0) + (w.W - x1), w.W)                       # the row stays W wide
        self.assertIn("padding_right=%d" % (w.W - 1), w.bar(None, "0x1")[2])

    def test_ruler_marks_four_quarters(self):
        t = w.ruler_text()
        self.assertTrue(t.startswith("00") and t.rstrip().endswith("18"))
        self.assertLess(len(t), w.SW / w.MAPLE_CHAR)

    def test_forbidden_properties_never_drawn(self):
        calls = []
        w.sb = lambda *a: calls.append(a)
        w.write_sig = lambda m: None
        m = w.clock_model(STATE4, now=MON_1232, facts={}, home=HOME)
        w.render(STATE4, model=m)
        flat = " ".join(" ".join(c) for c in calls)
        for bad in ("x_offset", "border_width", "border_color", "label.background", "icon.background"):
            self.assertNotIn(bad, flat)
        self.assertIn("popup.align=right", flat)
        self.assertIn("popup.height=2", flat)

    def test_update_rebuilds_only_when_groups_change(self):
        seen = {"render": 0, "sb": 0}
        w.sb = lambda *a: seen.__setitem__("sb", seen["sb"] + 1)
        w.render = lambda st, shift=0, model=None: seen.__setitem__("render", seen["render"] + 1)
        w.load_state = lambda: STATE4
        a = w.clock_model(STATE4, now=MON_1232, facts={}, home=HOME)
        b = w.clock_model(STATE4, now=MON_1232, shift=210, facts={}, home=HOME)
        w.read_sig = lambda: w.sig_of(a)
        w.update(a)
        self.assertEqual((seen["render"], seen["sb"]), (0, 1))
        w.update(b)
        self.assertEqual(seen["render"], 1)

    def test_shifted_hero_offers_back_to_now(self):
        b = w.clock_model(STATE4, now=MON_1232, shift=90, facts={}, home=HOME)
        meta = " ".join(w.hero_props(b)["meta"])
        self.assertIn("Shifted by +1h 30m", meta)
        self.assertIn("Back to now", meta)
        self.assertIn("reset", meta)

    def test_dialog_wording(self):
        self.assertIn('"Add city"', w.ASK_OSA)
        asked = []
        w.add_flow({"cities": []}, lambda p: asked.append(p), lambda n: (None, None), print, lambda s: 0)
        self.assertEqual(asked, ["Type a city name, for example Nairobi."])


if __name__ == "__main__":
    unittest.main(verbosity=1)
