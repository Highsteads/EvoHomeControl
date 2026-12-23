#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    page_record.py
# Description: What the Heating page of Dashboards can say about the heating beyond what a
#              radiator reports of itself: why each radiator was last sent the setting it
#              has and which rule stands behind that, which rooms a timed boost warms, when
#              the summer shut-off runs, and when the En Suite's morning and its floor
#              heating are next due. plugin.py writes it to heating_page.json after every
#              heating check. It only reports: nothing here decides, or is read back by, the
#              heating. No Indigo in here, so every function can be tested with plain values.
# Author:      CliveS & Claude Opus 5.6
# Date:        23-12-2026
# Version:     1.1 (since when a radiator has been asked for a setting it does not show)

from datetime import datetime, timedelta

FILE_NAME = "heating_page.json"
VERSION   = 1

# The reason behind each message code that process_room_temperature() records, in one word
# or two that the page puts into a sentence of its own. A code that is not here is the
# room's plan at work and has no reason to give.
WHY = {
    1: "window", 2: "window",
    3: "door",
    4: "window and door",
    20: "conservatory window", 21: "conservatory door",     # the Dining Room, which has neither
    5: "sliding door",
    7: "mild",
    8: "away", 15: "away",
    12: "boost",
    13: "both out",
    16: "warm", 17: "warm", 23: "warm",
    18: "limit",
    22: "morning",
    25: "drying",
}
CANCELLED = "boost cancelled"
SUMMER    = "summer"
HAND      = "hand"
REFUSED   = "refused"
DOOR_SHUT = "sliding door"

# The Dining Room has no window or outside door of its own: it goes by the conservatory's.
# With Away on, or on a mild day, it is turned off like the conservatory itself, and the
# message code is then the plain one.
_NEXT_DOOR = {"window": "conservatory window", "door": "conservatory door",
              "window and door": "conservatory window and door"}


def _number(value):
    """value as a float, or None. A bool is not a number."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) < 1000 else None


def rule_behind(away=False, mild=False, door_shut=False, both_out=False):
    """The rule that decides a radiator once whatever passes has passed: an open window, a
    room over its plan, a change made by hand, a boost, a cancelled boost, the En Suite's
    morning. "" when that is the room's plan. In the order in which
    process_room_temperature() lets one rule beat another: a mild day beats Away, Away beats
    the Conservatory's shut sliding door, and that door beats a mild day."""
    if away:
        return "mild" if mild else "away"
    if door_shut:
        return DOOR_SHUT
    if mild:
        return "mild"
    return "both out" if both_out else ""


def rooms(plans, last_setpoints, last_messages, by_hand=(), cancelled=None, faults=(), refused=(),
          guests=None, open_rooms=(), door_shut=(), modes=None, cancelled_temp=12.0):
    """[{"id", "room", "why", "temp", "rule", ...}] for every radiator at its last check.

    plans: (device id, room, plan) in the order of the page. temp is what was last asked
    for, so a reader can tell whether the radiator still has it. why is the reason for that
    setting, and rule the one that stands behind it (rule_behind). Then, where they are so:

      "firm"    a change made by hand is put back at the next check
      "until"   when the hold after Cancel Timed Boost ends, in seconds since the epoch
      "guest"   what the room's guest plan has for this hour. The timetable in the
                radiators' own controller is the ordinary plan, so it is not in use

    by_hand: device ids as text of the rooms held by hand: why is "hand", and temp what
    this plugin last asked for, which is not what the radiator has. cancelled: the holds
    after Cancel Timed Boost, {device id as text: when it ends}. An open window beats one,
    and process_room_temperature() leaves the message code as it was while a room is held,
    so the contacts say which it is (open_rooms: room names). refused: device ids whose last
    setting was not taken, so the radiator has an older one, and the reason for that may be
    over: why is "refused". guests: {room: that figure}. door_shut: the rooms that a shut
    sliding door holds. modes: Away, both out and a mild day, as rule_behind() takes them.
    Left out: a room that could not be checked (faults: room names) and one that has not
    been set yet."""
    out = []
    for dev_id, room, _plan in plans:
        key, temp = str(int(dev_id)), _number(last_setpoints.get(room))
        if room in faults:
            continue
        shut  = room in door_shut
        entry = {"id": int(dev_id), "room": room, "rule": rule_behind(door_shut=shut, **(modes or {}))}
        if key in by_hand:
            entry["why"] = HAND
        elif int(dev_id) in refused:
            entry["why"] = REFUSED
        elif key in (cancelled or {}) and room not in open_rooms:
            entry.update(why=CANCELLED, until=int(cancelled[key]))
            temp = float(cancelled_temp)
        else:
            entry["why"] = WHY.get(last_messages.get(room), "")
            if room == "Dining Room":
                entry["why"] = _NEXT_DOOR.get(entry["why"], entry["why"])
        if temp is None:
            continue
        entry["temp"] = round(temp, 1)
        if shut:
            entry["firm"] = True
        guest = _number((guests or {}).get(room))
        if guest is not None:
            entry["guest"] = round(guest, 1)
        out.append(entry)
    return out


def summer_rooms(plans, off_temp, by_hand=(), drying=None, door_shut=()):
    """The same list during the summer shut-off: every radiator at off_temp, but for one
    set by hand, and the one with a drying run: drying is (device id, temperature)."""
    out = []
    for dev_id, room, _plan in plans:
        entry = {"id": int(dev_id), "room": room, "why": SUMMER, "temp": float(off_temp), "rule": SUMMER}
        if str(int(dev_id)) in by_hand:
            entry["why"] = HAND
        elif drying and int(drying[0]) == int(dev_id):
            entry.update(why="drying", temp=float(drying[1]))
        if room in door_shut:
            entry["firm"] = True
        out.append(entry)
    return out


def unanswered(entries, shown, before, now):
    """entries, with "asked" on each one whose radiator does not show its setting yet: since
    when it has been asked for that setting, in seconds since the epoch. A radiator takes
    half a minute or so to answer, and until then what it shows and the reason given here
    do not go together.

    shown: {device id: the setting the radiator shows now}; one that is left out is not
    judged. before: the entries of the last record, so the time stays that of the first
    asking for as long as the same setting is asked for. Not judged either: a room set by
    hand, and one whose last setting was refused, because temp is an older one there."""
    since = {e["id"]: (e["temp"], e["asked"]) for e in before or () if "asked" in e}
    out = []
    for entry in entries:
        entry, has = dict(entry), _number(shown.get(entry["id"]))
        if entry["why"] not in (HAND, REFUSED) and has is not None and abs(has - entry["temp"]) >= 0.25:
            temp, asked = since.get(entry["id"], (None, None))
            entry["asked"] = asked if temp == entry["temp"] else int(now)
        out.append(entry)
    return out


def boost(plans, names, targets):
    """[{"id", "room", "temp"}]: the rooms a timed boost warms, and to what."""
    return [{"id": int(dev_id), "room": room, "temp": float(targets[room])}
            for dev_id, room, _plan in plans if room in names and room in targets]


def daily_run(now, start_hour, end_hour, on, done_today, allowed):
    """The run between two hours of every day that is on now or comes next:
    {"from", "until"} in seconds since the epoch, "on", and "waits" when its time has come
    and it has not started, because its window is open say. None when neither today nor
    tomorrow has one.

    now: an aware datetime on the house's clock. done_today: today's was ended early.
    allowed(begins): False where the run that begins then will not come, one in the summer
    shut-off say."""
    for day in (now.date(), now.date() + timedelta(days=1)):
        begins = datetime(day.year, day.month, day.day, start_hour, tzinfo=now.tzinfo)
        ends   = datetime(day.year, day.month, day.day, end_hour, tzinfo=now.tzinfo)
        today  = day == now.date()
        if now >= ends or (today and done_today and not on) or not allowed(begins):
            continue
        began = now >= begins
        return {"from": int(begins.timestamp()), "until": int(ends.timestamp()),
                "on": bool(on and began), "waits": bool(began and not on)}
    return None


def summer(enabled, active, forced, window, now=None, forced_until=None):
    """The summer shut-off: whether there is one, whether it is in force now, and its two
    dates as [month, day]: the first day, and the day the heating is due back. With now, an
    aware datetime on the house's clock, "off" is when it next takes hold, which is the end
    of Force Heating On (forced_until) while that runs, and "on" when the season ends and
    the heating comes back, both in seconds since the epoch or None."""
    start_month, start_day, back_month, back_day = window
    out = {"enabled": bool(enabled), "season": bool(active), "now": bool(active and not forced),
           "first": [int(start_month), int(start_day)], "back": [int(back_month), int(back_day)],
           "off": None, "on": None}
    if now is None or not enabled or (start_month, start_day) == (back_month, back_day):
        return out
    ends = _next_midnight(now, back_month, back_day)
    if not active:
        out["off"] = _next_midnight(now, start_month, start_day)
        return out
    out["on"] = ends
    # Force Heating On past the end of the season: nothing is shut off when it ends.
    if forced and forced_until is not None and forced_until.timestamp() < ends:
        out["off"] = int(forced_until.timestamp())
    return out


def _next_midnight(now, month, day):
    """The next time after now that this date begins, in seconds since the epoch. A date
    that its month has not (30 February) begins with the month after it, as
    is_within_summer_off() counts it."""
    for year in (now.year, now.year + 1):
        begins = datetime(year, int(month), 1, tzinfo=now.tzinfo) + timedelta(days=int(day) - 1)
        if begins.month != int(month):
            begins = begins.replace(day=1)
        if begins > now:
            break
    return int(begins.timestamp())
