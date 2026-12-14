"""Schedule maths, no Home Assistant needed."""

import datetime as dt
from zoneinfo import ZoneInfo

from custom_components.rainbird_page import schedule as s

TZ = ZoneInfo("Australia/Adelaide")
NOW = dt.datetime(2026, 12, 14, 0, 0, tzinfo=dt.timezone.utc)  # Mon 14 Dec 10:30 in Adelaide
NAMES = {1: "Front Lawn", 2: "Back Lawn", 3: "Pots"}


def event(summary, start, desc, rrule=None, end=None):
    return {"summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end or start},
            "description": desc, "rrule": rrule}


ESP = [
    event("PGM A", "2026-12-14T06:00:00+10:30", "Zone 1: 20 min\nZone 2: 1 h 10 min", "FREQ=WEEKLY;BYDAY=MO,WE,FR"),
    event("PGM B", "2026-12-15T18:00:00+10:30", "Zone 3: 5 min", "FREQ=DAILY;INTERVAL=2"),
]


def test_zones_run_in_turn():
    runs = s.runs_from_events(ESP, NAMES, TZ)
    assert [(r[0].strftime("%H:%M"), r[1], r[2]) for r in runs] == [
        ("06:00", "Front Lawn", 20), ("06:20", "Back Lawn", 70), ("18:00", "Pots", 5)]


def test_programs_table():
    by_zone = {r["zone"]: r for r in s.program_rows(ESP, NAMES, NOW, TZ)}
    assert by_zone["Front Lawn"]["days"] == "Mon, Wed, Fri"
    assert by_zone["Back Lawn"]["start"] == "6:20 am"
    assert by_zone["Back Lawn"]["run"] == "1 h 10 min"
    assert by_zone["Pots"]["days"].startswith("Every 2 days")


def test_week_view():
    runs = s.runs_from_events(ESP, NAMES, TZ)
    days = s.schedule_days(runs, NOW, TZ)
    assert len(days) == 7
    assert days[0]["day"].startswith("Today, Mon 14 Dec")
    assert days[0]["items"][0]["done"]
    assert s.next_run(runs, NOW, TZ) == "Pots Tue 18:00"


def test_st8x_one_event_per_zone():
    def ev(day, start, end, zone):
        return {"summary": "PGM A: Zone %d" % zone, "description": "", "rrule": "FREQ=DAILY",
                "start": {"dateTime": "2026-12-%02dT%s:00+10:30" % (day, start)},
                "end": {"dateTime": "2026-12-%02dT%s:00+10:30" % (day, end)}}
    names = {1: "Back Lawn", 2: "Road Side", 8: "Herb Garden"}
    events = [ev(13, "04:00", "05:00", 2), ev(13, "10:00", "10:30", 1), ev(13, "14:00", "14:10", 8),
              ev(14, "04:00", "05:00", 2), ev(14, "10:00", "10:30", 1), ev(14, "14:00", "14:10", 8)]
    got = [(r["zone"], r["days"], r["start"], r["run"], r["program"]) for r in s.program_rows(events, names, NOW, TZ)]
    assert got == [("Road Side", "Every day", "4:00 am", "1 h", "A"),
                   ("Back Lawn", "Every day", "10:00 am", "30 min", "A"),
                   ("Herb Garden", "Every day", "2:00 pm", "10 min", "A")]
    assert len(s.runs_from_events(events, names, TZ)) == 6


def test_empty_calendar_shows_no_schedule():
    out = s.overlay({"programs": [], "upcoming": []}, {"runs": [], "programs": []}, NOW, TZ)
    assert out == {"programs": [], "upcoming": []}
    assert s.overlay({"programs": [], "upcoming": []}, None, NOW, TZ) == {"programs": [], "upcoming": []}


def test_zone_name():
    assert s.zone_name("Rain Bird Back Lawn Sprinkler", 2) == "Back Lawn"
    assert s.zone_name("", 4) == "Zone 4"


def test_is_unused():
    assert s.is_unused("Zone 7 (Unused)")
    assert s.is_unused("zone 8 (unused) ")
    assert not s.is_unused("Herb Garden")
    assert not s.is_unused("")
