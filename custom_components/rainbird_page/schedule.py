"""Rain Bird schedule helpers: turn calendar events into programs and a 7-day list, with your zone names.

Two kinds of controller report their programs differently and both are understood:
- ESP-Me style: one calendar event per program, the zones listed in the description ("Zone 3: 20 min").
- ST8x style: one calendar event per zone, titled "PGM A: Zone 2", empty description, length = end - start.
Pure functions with no Home Assistant imports, so they can be tested on their own.
"""
import datetime as dt
import re

ZONE_LINE = re.compile(r"Zone\s+(\d+):\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*min)?", re.I)
DAYS = 7
WEEK = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
WEEKDAY = {d: n for d, n in zip(WEEK, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])}


def event_zones(ev):
    """(zone, minutes) for each zone run in a calendar event, in order. Two shapes exist:
    - ESP-Me style: one event per program, the zones listed in the description ("Zone 3: 20 min").
    - ST8x style: one event per zone, titled "PGM A: Zone 2", empty description, length = end - start."""
    found = [(int(z), int(h or 0) * 60 + int(m or 0)) for z, h, m in ZONE_LINE.findall(ev.get("description") or "")]
    if found:
        return found
    m = re.search(r"Zone\s+(\d+)", ev.get("summary") or "", re.I)
    try:
        start = dt.datetime.fromisoformat(ev["start"]["dateTime"])
        end = dt.datetime.fromisoformat(ev["end"]["dateTime"])
    except (KeyError, ValueError):
        return []
    return [(int(m.group(1)), int((end - start).total_seconds() // 60))] if m else []


def program_name(ev):
    """'PGM A: Zone 2' or 'PGM A' -> 'A'."""
    return (ev.get("summary") or "").split(":")[0].replace("PGM ", "").strip()


def clock(t):
    return "%d:%02d %s" % ((t.hour % 12) or 12, t.minute, "am" if t.hour < 12 else "pm")


def length(minutes):
    h, m = divmod(int(minutes), 60)
    return ("%d h %02d min" % (h, m) if m else "%d h" % h) if h else "%d min" % m


def days_text(rrule, first_day):
    """The repeat rule in words, e.g. 'Tue, Thu, Sat' or 'Every 2 days (next 11 Dec)'."""
    if not rrule:
        return "Once, " + first_day.strftime("%a ") + str(first_day.day) + first_day.strftime(" %b")
    parts = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
    freq, interval = parts.get("FREQ", ""), int(parts.get("INTERVAL", 1))
    if freq == "WEEKLY" and "BYDAY" in parts:
        days = [d for d in WEEK if d in parts["BYDAY"].split(",")]
        base = "Every day" if len(days) == 7 else ", ".join(WEEKDAY[d] for d in days)
        return base if interval == 1 else "%s, every %d weeks" % (base, interval)
    if freq == "DAILY":
        if interval == 1:
            return "Every day"
        return "Every %d days (next %d %s)" % (interval, first_day.day, first_day.strftime("%b"))
    return rrule


def program_rows(events, names, now, tz):
    """The programs themselves: one row per zone run in a program, with its days, start time and length."""
    now = now.astimezone(tz)
    rows = {}
    for ev in sorted((e for e in events if "dateTime" in e.get("start", {})), key=lambda e: e["start"]["dateTime"]):
        start = dt.datetime.fromisoformat(ev["start"]["dateTime"]).astimezone(tz)
        offset = 0
        for z, minutes in event_zones(ev):
            at = start + dt.timedelta(minutes=offset)
            key = (program_name(ev), z, at.hour, at.minute, ev.get("rrule") or "")
            upcoming = at + dt.timedelta(minutes=minutes) > now
            have = rows.get(key)
            # keep the first occurrence, but prefer the next one still to come (for "next <date>")
            if have is None or (upcoming and have[0] + dt.timedelta(minutes=minutes) <= now):
                rows[key] = (at, names.get(z, "Zone %d" % z), minutes, program_name(ev))
            offset += minutes
    out = []
    for key, (at, zone, minutes, prog) in sorted(rows.items(), key=lambda kv: (kv[1][3], kv[1][0].time())):
        out.append({"zone": zone, "days": days_text(key[4], at.date()), "start": clock(at),
                    "run": length(minutes), "program": prog})
    return out


def runs_from_events(events, names, tz):
    """One entry per zone run: (start, zone name, minutes). A program with several zones runs them in turn."""
    runs = []
    for ev in events:
        if "dateTime" not in ev.get("start", {}):
            continue                # all-day entries
        start = dt.datetime.fromisoformat(ev["start"]["dateTime"]).astimezone(tz)
        offset = 0
        for z, minutes in event_zones(ev):
            runs.append((start + dt.timedelta(minutes=offset), names.get(z, "Zone %d" % z), minutes))
            offset += minutes
    return sorted(runs)


def schedule_days(runs, now, tz):
    """The runs due in the next 7 days, grouped by day."""
    now = now.astimezone(tz)
    today = now.date()
    by_day = {}
    for start, zone, minutes in runs:
        by_day.setdefault(start.date(), []).append((start, zone, minutes))
    out = []
    for i in range(DAYS):
        day = today + dt.timedelta(days=i)
        title = day.strftime("%a ") + str(day.day) + day.strftime(" %b")
        items = [{"time": clock(s), "zone": z, "len": length(m), "done": s + dt.timedelta(minutes=m) <= now}
                 for s, z, m in by_day.get(day, [])]
        out.append({"day": ("Today, " if i == 0 else "Tomorrow, " if i == 1 else "") + title, "items": items})
    return out


def next_run(runs, now, tz):
    for start, zone, minutes in runs:
        if start + dt.timedelta(minutes=minutes) > now:
            return "%s %s" % (zone, start.astimezone(tz).strftime("%a %H:%M"))
    return "none in the next %d days" % DAYS


def zone_name(friendly_name, zone):
    """'Rain Bird Back Lawn Sprinkler' -> 'Back Lawn'."""
    name = re.sub(r"^Rain Bird\s+", "", friendly_name or "")
    return re.sub(r"\s+Sprinkler$", "", name) or "Zone %s" % zone


def is_unused(name):
    """The Rain Bird app labels a station nobody wired 'Zone 7 (Unused)'; the page leaves those out."""
    return bool(re.search(r"\(unused\)\s*$", name or "", re.I))


def overlay(out, data, now, tz):
    """Put what the calendar says into the page data. A calendar with nothing in it (some controllers expose
    none) shows no schedule instead of seven empty days."""
    if data and data["programs"]:
        out["programs"] = data["programs"]
    if data and data["runs"]:
        out["upcoming"] = schedule_days(data["runs"], now, tz)
    return out


def read(events, names, now, tz):
    """Everything derived from the calendar events, as plain data."""
    runs = runs_from_events(events, names, tz)
    return {"runs": runs, "next": next_run(runs, now, tz), "programs": program_rows(events, names, now, tz)}
