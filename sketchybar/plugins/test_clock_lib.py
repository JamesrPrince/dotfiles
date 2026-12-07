#!/usr/bin/env python3
"""Tests for clock_lib.py. Run: python3 plugins/test_clock_lib.py"""
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clock_lib as C

U = timezone.utc


def u(y, mo, d, h, mi=0, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=U)


class Sessions(unittest.TestCase):
    def test_winter_overlap(self):
        s = C.forex_sessions(u(2026, 12, 9, 14, 0))     # Wednesday, London GMT, New York EST
        self.assertEqual(s["active"], ["London", "New York"])
        self.assertTrue(s["overlap"])
        self.assertEqual(s["next"], {"kind": "close", "session": "London", "minutes": 180})

    def test_winter_no_overlap_before_ny(self):
        s = C.forex_sessions(u(2026, 12, 9, 12, 30))    # New York opens 13:00 UTC in winter
        self.assertEqual(s["active"], ["London"])
        self.assertFalse(s["overlap"])
        self.assertEqual(s["next"], {"kind": "open", "session": "New York", "minutes": 30})

    def test_summer_new_york_opens_an_hour_earlier(self):
        s = C.forex_sessions(u(2026, 7, 8, 12, 0))      # New York 08:00 EDT, London 13:00 BST
        self.assertEqual(s["active"], ["London", "New York"])
        self.assertTrue(s["overlap"])

    def test_us_and_uk_change_clocks_on_different_dates(self):
        # 18 March 2026: New York is on EDT (since 8 March), London still on GMT (until 29 March)
        s = C.forex_sessions(u(2026, 3, 18, 12, 0))
        self.assertEqual(s["active"], ["London", "New York"])
        s = C.forex_sessions(u(2026, 3, 18, 11, 59))
        self.assertEqual(s["active"], ["London"])
        # 5 Nov 2026: the US is back on EST (changed 1 Nov), so New York opens 13:00 UTC
        s = C.forex_sessions(u(2026, 11, 5, 12, 30))
        self.assertEqual(s["active"], ["London"])

    def test_sydney_summer_tokyo_overnight(self):
        s = C.forex_sessions(u(2026, 12, 9, 6, 0))      # Sydney 17:00 AEDT (closed), Tokyo 15:00 JST
        self.assertEqual(s["active"], ["Tokyo"])
        s = C.forex_sessions(u(2026, 12, 9, 1, 0))      # Sydney 12:00 AEDT, Tokyo 10:00 JST
        self.assertEqual(s["active"], ["Sydney", "Tokyo"])

    def test_handover_in_winter_sydney(self):
        s = C.forex_sessions(u(2026, 6, 10, 21, 0))      # Sydney winter AEST 07:00; New York closed at 21:00 UTC
        self.assertEqual(s["active"], ["Sydney"])
        s = C.forex_sessions(u(2026, 6, 10, 20, 59))
        self.assertEqual(s["active"], ["New York"])

    def test_weekend_closed_boundaries(self):
        self.assertFalse(C.forex_sessions(u(2026, 12, 4, 21, 59))["closed"])
        for t in (u(2026, 12, 4, 22, 0), u(2026, 12, 5, 12, 0), u(2026, 12, 6, 21, 59)):
            s = C.forex_sessions(t)
            self.assertTrue(s["closed"], t)
            self.assertEqual(s["active"], [], t)
            self.assertEqual(s["tag"], "Market closed")
        s = C.forex_sessions(u(2026, 12, 6, 22, 0))
        self.assertFalse(s["closed"])
        self.assertEqual(s["active"], ["Sydney"])       # Sydney's Monday 07:00 starts before the reopen, clipped

    def test_weekend_next_open_minutes(self):
        s = C.forex_sessions(u(2026, 12, 5, 22, 0))     # Saturday 22:00 UTC, reopen Sunday 22:00
        self.assertEqual(s["next"], {"kind": "open", "session": "Sydney", "minutes": 1440})
        self.assertEqual(s["text"], "Market closed, opens in 1d")

    def test_friday_close_in_summer_is_ny_17_local(self):
        s = C.forex_sessions(u(2026, 7, 10, 20, 59))    # Friday, New York closes 17:00 EDT = 21:00 UTC
        self.assertEqual(s["active"], ["New York"])
        s = C.forex_sessions(u(2026, 7, 10, 21, 0))
        self.assertEqual(s["active"], [])

    def test_text_is_sentence_case(self):
        t = C.forex_sessions(u(2026, 12, 9, 14, 0))["text"]
        self.assertEqual(t, "London and New York overlap, London closes in 3h")
        self.assertNotEqual(t, t.upper())


class Progress(unittest.TestCase):
    def at(self, h, m=0, day=9):                         # 9 Dec 2026 is a Wednesday
        return datetime(2026, 12, day, h, m)

    def test_before(self):
        p = C.workday_progress(self.at(6, 30))
        self.assertEqual((p["state"], p["fraction"], p["text"]), ("before", 0.0, "Workday starts in 1h 30m"))

    def test_during(self):
        p = C.workday_progress(self.at(12, 30))
        self.assertEqual(p["state"], "during")
        self.assertAlmostEqual(p["fraction"], 0.5)
        self.assertEqual((p["percent"], p["text"]), (50, "Workday 50%"))

    def test_edges(self):
        self.assertEqual(C.workday_progress(self.at(8, 0))["state"], "during")
        self.assertEqual(C.workday_progress(self.at(8, 0))["percent"], 0)
        a = C.workday_progress(self.at(17, 0))
        self.assertEqual((a["state"], a["fraction"], a["percent"]), ("after", 1.0, 100))

    def test_configurable(self):
        p = C.workday_progress(self.at(10, 0), "09:00", "11:00")
        self.assertEqual(p["percent"], 50)

    def test_weekend_off(self):
        self.assertEqual(C.workday_progress(self.at(12, day=12))["state"], "off")
        self.assertEqual(C.workday_progress(self.at(12, day=12), days="1234567")["state"], "during")


class Grid(unittest.TestCase):
    def test_december_2026(self):
        g = C.month_grid(date(2026, 12, 7))
        self.assertEqual(g["title"], "December 2026")
        self.assertTrue(g["header"].strip().startswith("Mo"))
        self.assertEqual(len(g["rows"]), 5)
        self.assertEqual(g["today_row"], 1)
        self.assertIn("[ 7]", g["rows"][1])
        self.assertEqual(g["rows"][0].split(), ["1", "2", "3", "4", "5", "6"])   # 1 Dec is a Tuesday
        self.assertTrue(g["rows"][0].startswith(" " * C.CELL))                  # Monday cell empty
        self.assertTrue(all(len(r) == 7 * C.CELL for r in g["rows"][:4]))

    def test_sunday_first_of_month_and_six_weeks(self):
        g = C.month_grid(date(2026, 11, 30))             # 1 Nov 2026 is a Sunday: six rows
        self.assertEqual(len(g["rows"]), 6)
        self.assertEqual(g["rows"][0].split(), ["1"])
        self.assertEqual(g["today_row"], 5)


class PreMeeting(unittest.TestCase):
    TZ = timezone(timedelta(hours=2))

    def now(self, h, m, s=0):
        return datetime(2026, 12, 7, h, m, s, tzinfo=self.TZ)

    CACHE = ["06:00\tMeditate", "all day\tHoliday", "", "14:00\tPlanning", "16:00\tReport"]

    def test_in_8m(self):
        p = C.premeeting(self.CACHE, self.now(13, 52))
        self.assertEqual((p["state"], p["minutes"], p["text"], p["title"]), ("pre", 8, "in 8m", "Planning"))

    def test_window_edges(self):
        self.assertEqual(C.premeeting(self.CACHE, self.now(13, 50))["state"], "pre")     # 10m
        self.assertEqual(C.premeeting(self.CACHE, self.now(13, 50, 30))["state"], "pre")  # 9.5 min rounds up to 10
        self.assertEqual(C.premeeting(self.CACHE, self.now(13, 49, 30))["state"], "none")  # 10.5 min rounds up to 11
        self.assertEqual(C.premeeting(self.CACHE, self.now(13, 49), window=15)["state"], "pre")

    def test_started_then_gone(self):
        self.assertEqual(C.premeeting(self.CACHE, self.now(14, 0))["text"], "now")
        self.assertEqual(C.premeeting(self.CACHE, self.now(14, 0, 30))["state"], "now")
        p = C.premeeting(self.CACHE, self.now(14, 2))      # Planning is over: next is 16:00
        self.assertEqual(p["state"], "none")

    def test_empty_cache(self):
        self.assertEqual(C.premeeting([], self.now(9, 0))["state"], "none")


class BarFields(unittest.TestCase):
    CONF = {"WORK_START": "08:00", "WORK_END": "17:00", "WORK_DAYS": "12345", "PREMEET_MIN": "10"}

    def test_flat_normal_overlap(self):
        now = datetime(2026, 12, 7, 16, 10, tzinfo=timezone(timedelta(hours=2)))   # Monday, 14:10 UTC
        f = C.bar_fields(now, "flat", self.CONF, [])
        self.assertEqual((f["weekday"], f["time"], f["label"]), ("Monday", "16:10", "Monday 16:10"))
        self.assertEqual((f["london_open"], f["ny_open"], f["overlap"]), ("1", "1", "1"))
        self.assertEqual(f["work_state"], "during")
        self.assertEqual(f["work_fraction"], "0.9074")      # 8h10m of 9h
        self.assertEqual(f["meet_state"], "none")

    def test_centre_short_date_and_popup_fields(self):
        now = datetime(2026, 12, 7, 14, 32, tzinfo=timezone(timedelta(hours=2)))
        f = C.bar_fields(now, "centre", self.CONF, ["14:40\tWeekly sync"])
        self.assertEqual((f["weekday"], f["label"]), ("Mon 07. Dec", "14:32"))
        self.assertEqual((f["day"], f["dayname"], f["subtitle"]), ("7", "Monday", "December 2026, week 50"))
        self.assertEqual((f["london_open"], f["ny_open"]), ("1", "0"))   # 12:32 UTC, New York opens 13:00
        self.assertEqual((f["meet_state"], f["meet"]), ("pre", "in 8m"))

    def test_weekend_all_off(self):
        now = datetime(2026, 12, 12, 11, 0, tzinfo=timezone(timedelta(hours=2)))   # Saturday
        f = C.bar_fields(now, "flat", self.CONF, [])
        self.assertEqual((f["london_open"], f["ny_open"], f["work_state"]), ("0", "0", "off"))


if __name__ == "__main__":
    unittest.main()
