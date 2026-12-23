#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    heating_logic.py
# Description: Core heating logic — room processing, overheat detection, special rules
#              Ported from EvoHome_Radiator_Update.py v8.14
# Author:      CliveS & Claude Sonnet 4.6; Codex GPT-6 (1.8); Claude Opus 5.5 (1.14)
# Date:        10-12-2026 09:20 UK
# Version:     1.14

import logging
import re
import time
from datetime import datetime as dt
from zoneinfo import ZoneInfo

import indigo  # noqa — available in plugin context

from log_stamp import stamp as _stamp, now_stamp as _now_stamp

import schedules

# indigo.server.log()'s level= wants a Python logging int; a STRING is silently
# ignored and the line logs as Info. Translate string levels at the choke points.
_LOG_LEVELS = {
    "INFO":     logging.INFO,
    "WARNING":  logging.WARNING,
    "ERROR":    logging.ERROR,
    "DEBUG":    logging.DEBUG,
    "CRITICAL": logging.CRITICAL,
}


def _to_level(level):
    if isinstance(level, str):
        return _LOG_LEVELS.get(level.upper(), logging.INFO)
    return level

# ---------------------------------------------------------------------------
# DEVICE IDs — contact sensors and radiators (RAMSES ESP zones)
# ---------------------------------------------------------------------------

# Windows / Doors / Floor heating
# Was 470834502, a device that no longer existed, so the Bathroom never saw its window
# open (found 09-10-2026). validate_configuration() now checks every contact below.
DEV_BATHROOM_WINDOW_ID     = 528094753   # "Bathroom Window Contact Sensor" (z2m)
DEV_BEDROOM_1_WINDOW_ID    = 398804951
DEV_BEDROOM_2_WINDOW_ID    = 431560729
DEV_BEDROOM_3_WINDOW_ID    = 980886156
DEV_EN_SUITE_WINDOW_ID     = 566450110   # contact state: False = open
# The switch only POWERS the floor thermostat (1.21.0): the floor is turned on and off
# through the thermostat, and the switch is turned on when the floor is wanted, never off.
DEV_EN_SUITE_FLOOR_HEAT_ID       = 69786879    # "En Suite Floor Heating Switch"
DEV_EN_SUITE_FLOOR_THERMOSTAT_ID = 152351167   # "En Suite Floor Heating Thermostat" (Z-Wave TF021)
DEV_GARDEN_WINDOW_L_ID     = 682946229
DEV_GARDEN_WINDOW_R_ID     = 495298132
DEV_GARDEN_DOOR_ID         = 1901554452
DEV_SLIDE_DOOR_ID          = 837399077
DEV_LIVING_ROOM_R_WIN_ID   = 988734901
DEV_LIVING_ROOM_L_WIN_ID   = 1085940495
DEV_UTILITY_WINDOW_ID      = 181963388
DEV_UTILITY_DOOR_ID        = 1627038252

# Every contact a room's heating reacts to, with a name for the startup check and the
# 30-second change watch (1.22.0). The sliding door is internal but drives the
# Conservatory's own rule, so it is watched too.
WATCHED_CONTACTS = (
    (DEV_BATHROOM_WINDOW_ID,   "Bathroom window"),
    (DEV_BEDROOM_1_WINDOW_ID,  "Bedroom 1 window"),
    (DEV_BEDROOM_2_WINDOW_ID,  "Bedroom 2 window"),
    (DEV_BEDROOM_3_WINDOW_ID,  "Bedroom 3 window"),
    (DEV_EN_SUITE_WINDOW_ID,   "En Suite window"),
    (DEV_GARDEN_WINDOW_L_ID,   "Conservatory left window"),
    (DEV_GARDEN_WINDOW_R_ID,   "Conservatory right window"),
    (DEV_GARDEN_DOOR_ID,       "Conservatory outside door"),
    (DEV_SLIDE_DOOR_ID,        "Conservatory sliding door"),
    (DEV_LIVING_ROOM_R_WIN_ID, "Living Room right window"),
    (DEV_LIVING_ROOM_L_WIN_ID, "Living Room left window"),
    (DEV_UTILITY_WINDOW_ID,    "Utility Room window"),
    (DEV_UTILITY_DOOR_ID,      "Utility Room door"),
)

# Each room's windows and outside doors, (windows, doors), as the heating cycle reads them.
# plugin._process_all_rooms passes the same lists, and a test keeps the two the same. The
# Heating page uses it so a room whose window is open is not shown as held by hand
# (review 07-12-2026, finding 31).
ROOM_CONTACTS = {
    "Bathroom":          ((DEV_BATHROOM_WINDOW_ID,), ()),
    "Bedroom 1":         ((DEV_BEDROOM_1_WINDOW_ID,), ()),
    "Bedroom 2":         ((DEV_BEDROOM_2_WINDOW_ID,), ()),
    "Bedroom 3":         ((DEV_BEDROOM_3_WINDOW_ID,), ()),
    "En Suite":          ((DEV_EN_SUITE_WINDOW_ID,), ()),
    "Conservatory":      ((DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID), (DEV_GARDEN_DOOR_ID,)),
    "Dining Room":       ((DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID), (DEV_GARDEN_DOOR_ID,)),
    "Hall Bedroom":      ((), ()),
    "Hall Kitchen":      ((), ()),
    "Living Room Front": ((DEV_LIVING_ROOM_L_WIN_ID, DEV_LIVING_ROOM_R_WIN_ID), ()),
    "Living Room Door":  ((DEV_LIVING_ROOM_L_WIN_ID, DEV_LIVING_ROOM_R_WIN_ID), ()),
    "Utility Room":      ((DEV_UTILITY_WINDOW_ID,), (DEV_UTILITY_DOOR_ID,)),
}

# A window or door sensor not heard from for this long is not trusted (review 07-12-2026,
# findings 7 and 116). 13 hours is the limit the house's own scripts already use for a
# silent sensor. The slowest contact sensors here, the Tuya SNTZ007s, check in about every
# 4 hours 8 minutes when nothing moves, so 13 hours allows three missed check-ins. (An Aqara
# MCCGQ14LM checks in far more often: on the Living Room left window, 29-11 to 04-12-2026,
# the longest gap was 2.6 hours.) Six hours, the first choice, would have called a healthy
# SNTZ007 silent after one missed check-in. Past the limit the reading is unknown: never
# open, so a dead sensor cannot park a room at 8 for ever, and never a positive shut, so it
# cannot drive the Conservatory's shut-door rule. The age comes from zigbee2mqtt's
# last_seen (the lastSeen state); a sensor without one is judged on its other states.
CONTACT_SILENT_HOURS = 13.0

# Radiators — RAMSES ESP thermostat devices (zone index in comment)
DEV_BATHROOM_ID            = 1886011292  # Zone  5
DEV_BEDROOM_1_ID           = 545736860   # Zone  1
DEV_BEDROOM_2_ID           = 72187173    # Zone  4
DEV_BEDROOM_3_ID           = 1006487156  # Zone  7
DEV_CONSERVATORY_ID        = 430908914   # Zone  2
DEV_DINING_ROOM_ID         = 82851831    # Zone  9
DEV_EN_SUITE_ID            = 766064835   # Zone  6
DEV_HALL_BEDROOM_ID        = 228383134   # Zone 10
DEV_HALL_KITCHEN_ID        = 1138438804  # Zone  3
DEV_LIVING_ROOM_DOOR_ID    = 963505712   # Zone  0
DEV_LIVING_ROOM_FRONT_ID   = 110516814   # Zone 11
DEV_UTILITY_ROOM_ID        = 1376483274  # Zone  8

# Every RAMSES TRV device ID — used by the whole-house summer shut-off to force
# each radiator to RADIATORS_OFF_TEMP. Kept in sync with the device list in
# validate_configuration() below.
ALL_RADIATOR_IDS = (
    DEV_BATHROOM_ID, DEV_BEDROOM_1_ID, DEV_BEDROOM_2_ID, DEV_BEDROOM_3_ID,
    DEV_CONSERVATORY_ID, DEV_DINING_ROOM_ID, DEV_EN_SUITE_ID,
    DEV_HALL_BEDROOM_ID, DEV_HALL_KITCHEN_ID,
    DEV_LIVING_ROOM_DOOR_ID, DEV_LIVING_ROOM_FRONT_ID, DEV_UTILITY_ROOM_ID,
)

# ---------------------------------------------------------------------------
# Indigo variable IDs
# ---------------------------------------------------------------------------
VAR_BOTH_OUT_ID            = 901855906
VAR_GUEST_2_ID             = 127473296
VAR_GUEST_3_ID             = 785954068
# Referenced by NAME (not id) so recreating the variable can't break the link.
# get_variable_value / update_variable both accept a name or an id.
VAR_AV_OUT_TEMP_HI_ID      = "Average_Outside_Temp_Highest"
VAR_AV_OUT_TEMP_HI_TIME_ID = "Average_Outside_Temp_Highest_Time"
VAR_AV_OUT_TEMP_LO_ID      = "Average_Outside_Temp_Lowest"
VAR_AV_OUT_TEMP_LO_TIME_ID = "Average_Outside_Temp_Lowest_Time"
VAR_TEMP_OFFSET_ID         = 1079983379
VAR_HOME_AWAY_ID           = 437369347
VAR_BOOST_ID               = 1067614282

# ---------------------------------------------------------------------------
# TEMPERATURE CONSTANTS
# ---------------------------------------------------------------------------
RADIATORS_OFF_TEMP          =  8.0
OUTDOOR_TEMP_TRIGGER        = 14.0
WARM_WEATHER_TRIGGER        =  9.0
WARM_WEATHER_REDUCTION      =  2.0
WARM_WEATHER_TRIGGER_LOW    =  8.0
WARM_WEATHER_REDUCTION_LOW  =  1.0
AWAY_TEMP                   = 14.0
# The En Suite under Away (1.35.9, CliveS 08-12-2026): 16 whatever the weather, where
# every other room gets AWAY_TEMP, or AWAY_TEMP + 2 below 3 degrees outside. A day above
# OUTDOOR_TEMP_TRIGGER outside still takes it down to 8, as for every room.
EN_SUITE_AWAY_TEMP          = 16.0
BOTH_OUT_OFFSET             = -4
MAX_ROOM_TEMP               = 30.0
TEMP_CHANGE_TOLERANCE       =  0.1
# The Conservatory with its sliding door shut (conservatory_special_rules, message 5).
CONSERVATORY_DOOR_SHUT_TEMP = 12.0

# A zone RAMSES has not heard from for this long is not trusted. MEASURED 28-09-2026
# over 14 days: the zone's lastSeen state updated at least every 6 minutes 99% of
# the time, and the longest gap was 72 minutes, once, on all 12 zones together (a
# gateway blip). When the gateway wedged from 26 to 31 May 2026 every zone kept its
# last temperature for five days and the plugin went on acting on them.
# trvLastSeen is NOT used for this: an idle valve can go 8 hours without a message of
# its own while the controller keeps reporting the zone. It only decides whether a stale
# zone is logged as INFO (valve still heard) or WARNING (1.35.9, valve_heard_recently).
#
# 1.18.0: the age is of the TEMPERATURE, from RAMSES ESP 1.16.0's temperatureSeen.
# lastSeen also moves on the controller's setpoint and mode reports, so a zone whose
# temperature had stopped kept looking fresh while its setpoints still arrived.
# MEASURED 02-10-2026: the controller sends its 30C9 temperatures for all 12 zones in
# the same burst as its 2309 setpoints, so the 45 minutes holds for the new state.
ZONE_STALE_MINUTES          = 45

# ---------------------------------------------------------------------------
# OVERHEAT PREVENTION CONSTANTS
# ---------------------------------------------------------------------------
OVERHEAT_TRIGGER_THRESHOLD  =  0.25
OVERHEAT_RATE_THRESHOLD     =  0.15  # degC per 15 min (normalised)
OVERHEAT_BACKOFF            =  6.0
OVERHEAT_MIN_SETPOINT       = 12.0
OVERHEAT_MIN_OFF_MINUTES    = 45     # min time valve must be off before reopen, by the clock
OVERHEAT_REOPEN_FLOOR       =  0.3
OVERHEAT_SANITY_FLOOR       =  1.0   # this far below target a closed valve reopens at once (1.25.0)
OVERHEAT_PREDICTIVE_MARGIN  =  0.1
OVERHEAT_COAST_MARGIN       =  0.5
# Still above target with its radiator turned down this long: the warmth is the sun or the
# rest of the house (message 23), not the radiator.
OVERHEAT_PASSIVE_MINUTES    = 15

# Every overheat wait is measured by the clock from the moment it began (review
# 07-12-2026, findings 5, 129 and 42): the gentle rule's 30 minutes, the 45-minute
# valve-off, the passive-warmth test and the rate of rise. They used to be counted in
# heating checks, and every extra check a window, a door, a boost or a settings save asks
# for counted as five minutes, so a busy door could halve them. Every room in a cycle is
# judged at one moment: the start of the 30-second tick that ran the cycle (plugin.py's
# store["cycle_started"], process_room_temperature's cycle_epoch), not the moment the
# cycle was due. A cycle that runs on time follows the last one by at least the heating
# interval on that clock; one asked for by a window or a boost can follow it sooner, and
# its reading counts for the time that really passed. The rate of rise keeps only
# readings at least RATE_SPACING of a heating interval apart: a reading taken a minute
# after the last says nothing about how fast the room is warming.
RATE_SPACING                =  0.75

# Per-room coast margins
ROOM_COAST_MARGINS = {
    "Bathroom":          0.0,
    "En Suite":          0.0,
    "Conservatory":      0.8,
    "Bedroom 2":         0.8,
    "Hall Bedroom":      0.7,
    "Hall Kitchen":      0.6,
    "Living Room Front": 0.7,
    "Living Room Door":  0.7,
    "Utility Room":      0.6,
}

# Per-room rate thresholds (degC per 15 min)
ROOM_SPECIFIC_RATE_THRESHOLDS = {
    "En Suite":          0.20,
    "Bathroom":          0.20,
    "Conservatory":      0.05,
    "Bedroom 2":         0.01,
    "Bedroom 3":         0.01,
    "Hall Bedroom":      0.03,
    "Hall Kitchen":      0.01,
    "Living Room Front": 0.01,
    "Utility Room":      0.01,
}

# Rooms excluded from complex overheat logic (stateless threshold check only)
OVERHEAT_EXCLUDED_ROOMS = {"Bedroom 3"}

# ---------------------------------------------------------------------------
# THE GENTLE RULE, ON TRIAL (1.34.0, CliveS 26-11-2026: "Yes, trial it")
# ---------------------------------------------------------------------------
# He asked for "a better way to keep the temperature stable instead of reducing to
# 12/14c for 45 minutes". MEASURED 12 to 26-11-2026 from the SQL Logger history of the
# twelve radiators: about 500 cuts of 6 degrees in 14 days (an upper figure; a plan step
# of that size is counted too), nine rooms in a cut at once at 12:53 on 26-11, and a
# usual low of 0.4 to 2.3 below target before the valve was let open again. The valve
# closes by itself at its setting, so the cut cannot cool a room faster; what it adds is
# the wait. That is reasoned from the rule, and this trial is the proof or otherwise.
#
# A room named here gets its target and is left alone. Only when it has stayed more than
# GENTLE_TRIGGER above target for GENTLE_SUSTAIN_MINUTES is its setting lowered, by
# GENTLE_BACKOFF, and it goes back the moment the room is within GENTLE_RELEASE of
# target: no coast, no early closing, no fixed wait. Compare these two rooms' swing with
# Notes/Overheat-rule-options-2026-11-26.md before widening or dropping it.
GENTLE_OVERHEAT_ROOMS  = {"Dining Room", "Living Room Door"}
GENTLE_TRIGGER         = 1.5
GENTLE_SUSTAIN_MINUTES = 30
GENTLE_BACKOFF         = 1.0
GENTLE_RELEASE         = 0.5

# Message codes that trigger an immediate event-log entry on non-hourly runs
# 1=window open  2=both windows  3=door open  4=door+window  5=slide door closed
# 17=overheat (radiator contributing)  19=window/door closed  20=window open (reduced)
# 21=door open (reduced)  22=En Suite morning schedule
# 23=above target (passive warmth — solar/internal gain, still above target with the
#    radiator turned down for OVERHEAT_PASSIVE_MINUTES)
# 25=En Suite drying run (radiator held warm to dry the room out)
# 16 (above a target of 12 or less, with nothing lower to set: audit of batch A2, L1) is
# not one: nothing is held for it, and it shows in the hourly lines.
ALERT_LOG_MESSAGES = {1, 2, 3, 4, 5, 17, 19, 20, 21, 22, 23, 25}

# En Suite morning schedule temperature, 06:00-09:59 every day for the morning shower.
# 1.20.0 (CliveS, 09-10-2026): "I would like the EnSuite to be 20 each day for the
# morning shower". Was 22, and skipped whenever it was 10 degC or more outside at 6am
# (message 24) - which left the room at 16 on a 14.5 degC morning. The skip is gone,
# and the morning is exempt from the mild-weather cut-off (OUTDOOR_TEMP_TRIGGER) as the
# drying run is. Its message code 24 is retired; do not reuse it.
#
# 1.33.0 (CliveS, 26-11-2026): 22 again, and the morning is exempt from the overheat
# hold. MEASURED that morning, the first with the boiler at 60 degC flow: the room
# reached 20.1 at 08:21 for the first time in ten mornings, the overheat rule then set
# the radiator to 14 from 08:25 to 09:10 (target less OVERHEAT_BACKOFF, held for
# OVERHEAT_MIN_OFF_MINUTES), and the room was back at 19.1 by 09:30. The valve shuts
# by itself at its setting, as for a boost, so nothing is lost by leaving it alone.
EN_SUITE_MORNING_TEMP = 22.0

# ---------------------------------------------------------------------------
# EN SUITE DRYING RUN
# ---------------------------------------------------------------------------
# A daily warm-through to dry the room out. Wet towels keep the En Suite humid,
# and it sits above the humidity sensor's own comfort ceiling of 60% (measured
# 70.9% at 13:54 on 12-09-2026, from a sensor with under four hours of history,
# so nothing is claimed here about the usual MORNING figure - the run logs its
# own start and end readings precisely so that a threshold can be chosen from
# real mornings later).
#
# Deliberately separate from the morning schedule above, and RADIATOR ONLY: the
# En Suite floor heating is CliveS's to switch by hand and this run must never
# touch it (his instruction, 12-09-2026).
#
# It is exempt from the summer shut-off, from the warm-morning skip and from the
# OUTDOOR_TEMP_TRIGGER cut-off, because a warm damp morning still leaves wet
# towels. Away mode still wins - an empty house has no wet towels - and an open
# window still closes the valve.
EN_SUITE_DRYING_TEMP       = 22.0
# Only dry the room on a cold morning. MEASURED on the Ecowitt outdoor sensor
# (device 889210700) on 15-09-2026: 16.9 degC at 06:00, falling to 14.7 by 08:00 —
# a mild September morning on which the radiator ran for three and a half hours.
# 12 is CliveS's figure, set that evening. It is a pref; this is only its default.
EN_SUITE_DRYING_MAX_OUTDOOR = 12.0
# ...or on a morning when the room itself is cold, whatever it is doing outside.
# MEASURED 13 to 30-09-2026 on the En Suite sensor at 05:00: on 30-09 the room was
# 17.8 degC with 17.1 outside, no run started, and the room was cold; on 15-09 it was
# already 21.2 with 16.9 outside and a run was not wanted. Same weather, opposite
# answer - the room is what tells them apart. 19 sits between the two. A pref.
EN_SUITE_DRYING_ROOM_BELOW = 19.0
EN_SUITE_DRYING_START_HOUR = 5
EN_SUITE_DRYING_END_HOUR   = 10

# ---------------------------------------------------------------------------
# HOW LONG A SETPOINT HOLDS (timed overrides, 1.13.0)
# ---------------------------------------------------------------------------
# A setpoint is sent as a TEMPORARY override that Evohome ends by itself, so if
# Indigo, this plugin or RAMSES ESP stops, each room goes back to the Evohome
# timetable instead of holding its last setting indefinitely (CliveS, 28-09-2026).
# The cycle renews it once less than OVERRIDE_RENEW_MINUTES is left, so each room
# is sent about once an hour rather than every five minutes. PROVEN LIVE 28-09-2026:
# RAMSES ESP 1.12.0's mode 04 was honoured by the controller and, when it ran out,
# the zone went back to its timetable (Bedroom 3: 16 degC at 19:21).
#
# The summer 8 degC hold stays PERMANENT: a stopped Indigo in summer must not hand
# the house back to a timetable that heats. The module default is 0 (permanent),
# the old behaviour; the plugin sets the length from its settings at startup.
RAMSES_PLUGIN_ID       = "uk.co.clives.ramses.esp"
OVERRIDE_RENEW_MINUTES = 60
_OVERRIDE = {"minutes": 0}
# {needs text: True} for the warnings already given that settings go out permanent because
# the installed RAMSES ESP is too old for timed ones. Cleared when a timed setting is
# accepted and when the settings are saved, so a later fallback is reported again.
_OVERRIDE_WARNED = {}
# {version text: True} for RAMSES ESP version texts that could not be read, said once each.
_VERSION_WARNED = {}


def set_override_minutes(minutes):
    """Set how long each setpoint holds; 0 means permanent. Also forgets the fallback
    warnings already given, so a fallback after this is reported again (1.25.1)."""
    try:
        minutes = int(minutes)
    except (ValueError, TypeError):
        minutes = 0
    _OVERRIDE["minutes"] = max(0, minutes)
    _OVERRIDE_WARNED.clear()


def override_renew_minutes():
    """How close to its end a timed setting is renewed: OVERRIDE_RENEW_MINUTES, or
    half the chosen length when that is shorter. With the 1-hour setting a fixed
    60 minutes was always "nearly over", so every room was resent every cycle."""
    return min(OVERRIDE_RENEW_MINUTES, _OVERRIDE["minutes"] / 2.0)


# The RAMSES ESP versions that added the timed action and its end time ("until"), and
# what the fallback warning says each kind needs (1.25.8).
RAMSES_TIMED_VERSION = (1, 12, 0)
RAMSES_UNTIL_VERSION = (1, 15, 0)
TIMED_NEEDS = "timed settings need RAMSES ESP 1.12.0 or later"
UNTIL_NEEDS = "settings with an end time need RAMSES ESP 1.15.0 or later"


def _ramses_version():
    """The installed RAMSES ESP version as (major, minor, patch), or None when it cannot
    be read. Only the leading digits of each part count, so "1.20.0-beta" is (1, 20, 0)
    and "1.20" is (1, 20, 0). A version text that cannot be read is said once: any error
    here used to make every hold permanent with no word (review 07-12-2026, finding 148)."""
    try:
        text = str(getattr(indigo.server.getPlugin(RAMSES_PLUGIN_ID), "pluginVersion", "") or "")
    except Exception:
        return None
    text  = text.strip()
    parts = []
    for piece in text.split(".")[:3]:
        digits = re.match(r"\s*(\d+)", piece)
        if digits is None:
            parts = []
            break
        parts.append(int(digits.group(1)))
    if parts:
        return tuple((parts + [0, 0])[:3])
    if text and not _VERSION_WARNED.get(text):
        _VERSION_WARNED[text] = True
        shown = text[:30].encode("ascii", "replace").decode("ascii")
        _log(f"Could not read the RAMSES ESP version ('{shown}'), so settings are sent "
             f"timed, as for a version new enough. Timed settings need RAMSES ESP 1.12.0 "
             f"or later, and settings with an end time 1.15.0 or later.", level="WARNING")
    return None


def _ramses_older_than(needed):
    """True only when the installed RAMSES ESP is known to be older than `needed`. An
    unknown version is not old: a timed setting is preferred when unsure."""
    version = _ramses_version()
    return version is not None and version < needed


def _timed_overrides_on(permanent=False):
    """True when a setting should be sent timed: a hold length is set, the caller does
    not want a permanent one, and RAMSES ESP is not known to be too old for the timed
    action. Until 07-12-2026 an exception from that action also made every setting
    permanent for 15 minutes; it is now a refusal for that cycle (review finding 108)."""
    return ((not permanent) and _OVERRIDE["minutes"] > 0
            and not _ramses_older_than(RAMSES_TIMED_VERSION))


def _old_ramses_warning(needs):
    """Say once per outage that settings go out permanent because RAMSES ESP is too old."""
    if _OVERRIDE_WARNED.get(needs):
        return
    _OVERRIDE_WARNED[needs] = True
    version = _ramses_version()
    shown = ".".join(str(n) for n in version) if version else "installed"
    _log(f"RAMSES ESP {shown} is too old for this kind of setting, so it is sent permanent "
         f"instead. {needs[0].upper()}{needs[1:]}. A permanent setting does not lapse to "
         f"the Evohome timetable if Indigo stops.", level="WARNING")


def _timed_send_worked():
    """A timed setting was accepted: if a fallback to permanent ones was reported, say it
    has ended. Called only once RAMSES ESP's reply has been read and accepted (review
    07-12-2026, finding 145: it used to be said before a refusal was read)."""
    if _OVERRIDE_WARNED:
        _OVERRIDE_WARNED.clear()
        _log("Timed setpoints are reaching RAMSES ESP again.")


def _ramses_takes_until():
    """True unless the installed RAMSES ESP is known to be older than the end time
    (1.15.0). An older one would ignore it and send its two-hour default, which the next
    cycle would see as wrong and send again - every five minutes, for every room. An
    unreadable version prefers the timed setting (review 07-12-2026, finding 148)."""
    return not _ramses_older_than(RAMSES_UNTIL_VERSION)


def _override_end_epoch(dev, now_epoch=None):
    """Seconds since the epoch at which the zone's timed override ends, or None when
    zoneOverrideUntil cannot be read.

    RAMSES ESP counts the end in real seconds from the send and writes it as house
    wall-clock text, so on the night the clocks go back a text in the repeated hour
    means two moments an hour apart (review 07-12-2026, findings 111 and 118: read
    against the Mac's naive clock, every timed room was resent every cycle for about
    two hours). The one nearest this plugin's last send to the zone plus the hold
    length is taken; with no send on record, the earlier one, so the override is
    renewed early rather than left to lapse."""
    try:
        end = dt.strptime(str(dev.states.get("zoneOverrideUntil", ""))[:16], "%Y-%m-%d %H:%M")
    except (ValueError, TypeError, AttributeError):
        return None
    candidates = sorted({end.replace(tzinfo=HOUSE_TZ, fold=f).timestamp() for f in (0, 1)})
    if len(candidates) == 1:
        return candidates[0]
    try:
        sent = _SENT.get(int(dev.id))
    except (TypeError, ValueError, AttributeError):
        sent = None
    if sent is not None and len(sent) > 2 and sent[2]:
        expected = float(sent[2]) + _OVERRIDE["minutes"] * 60
        return min(candidates, key=lambda c: abs(c - expected))
    return candidates[0]


def needs_override_refresh(dev, permanent=False, now=None, until=None):
    """True when the zone is not in the kind of override wanted, or a timed one ends
    within override_renew_minutes(). An end time that cannot be read counts as ending.
    With `until` ("YYYY-MM-DD HH:MM") the zone should hold exactly that end time.

    Time left is counted in real seconds (see _override_end_epoch). `now` (for tests)
    is a datetime: aware as it stands, naive as house time."""
    mode = dev.states.get("zoneMode", "")
    if until is not None and _timed_overrides_on() and _ramses_takes_until():
        return not (mode == "temporary override"
                    and str(dev.states.get("zoneOverrideUntil", ""))[:16] == until)
    if until is not None:
        permanent = True
    if not _timed_overrides_on(permanent):
        return mode != "permanent override"
    if mode != "temporary override":
        return True
    now_epoch = _now_epoch(now)
    end_epoch = _override_end_epoch(dev, now_epoch)
    if end_epoch is None:
        return True
    return end_epoch - now_epoch < override_renew_minutes() * 60


# {device id: {"mode", "until", "minutes", "epoch"}}: the kind of the last setting each zone
# was sent, so a recovery after a refusal can check the controller shows that override
# itself, not just its temperature (review 07-12-2026, finding 113).
_LAST_KIND = {}


# The spell of refused settings (audit of 07-12-2026 batch A2, N3): since when every
# setting this plugin has tried to send has been refused, for any reason (RAMSES ESP off,
# not running, raising or refusing), and the last reason given. One accepted setting ends
# it. A timed setting that keeps being refused sends nothing at all, by design, so the
# rooms lapse to the Evohome controller's own timetable within two hours; plugin.py sends
# one Pushover when a spell reaches REFUSAL_ALERT_SECS and one when it ends. The start is
# saved with the plugin's state, so a restart neither forgets it nor sends it again.
# "latest" is the moment of the spell's latest refusal (audit of batch A3, N3): a spell
# whose alert has not gone lapses quietly once nothing has been refused for
# REFUSAL_LAPSE_SECS, the renewal period and half an hour more. In summer one refused
# setting to a zone that then needed nothing more left the spell open, and two hours later
# a Pushover said the radiators could not be reached. In season the hourly renewals keep a
# real outage's spell going, so its alert still goes at two hours.
REFUSAL_ALERT_SECS = 2 * 3600
REFUSAL_LAPSE_SECS = OVERRIDE_RENEW_MINUTES * 60 + 30 * 60
_REFUSAL_SPELL = {"since": None, "reason": None, "latest": None}


def refusal_spell():
    """(since, reason) for the spell of refused settings, or (None, None) when the last
    setting sent was accepted. since is seconds since the epoch."""
    return _REFUSAL_SPELL["since"], _REFUSAL_SPELL["reason"]


def refusal_latest():
    """Seconds since the epoch of the spell's latest refusal, or None with no spell."""
    return _REFUSAL_SPELL["latest"]


def end_refusal_spell():
    """End the spell without an accepted setting: it lapsed (see REFUSAL_LAPSE_SECS)."""
    _REFUSAL_SPELL.update({"since": None, "reason": None, "latest": None})


def restore_refusal_spell(since, reason=None, latest=None):
    """Bring back a spell saved before a restart. Anything that is not a moment in the
    past is ignored. A state saved before the latest refusal was kept has none: the
    spell's start stands in for it, as does a latest that is unreadable, in the future
    or before the start."""
    now = time.time()
    if not _is_epoch(since) or since <= 0 or since > now:
        return
    if not _is_epoch(latest) or latest < since or latest > now:
        latest = since
    _REFUSAL_SPELL["since"]  = float(since)
    _REFUSAL_SPELL["reason"] = str(reason) if reason else None
    _REFUSAL_SPELL["latest"] = float(latest)


def _note_send_outcome(dev, sent, now=None):
    """Keep the spell above: an accepted setting ends it, a refused one starts it or
    moves its latest refusal on."""
    if sent:
        end_refusal_spell()
        return
    moment = time.time() if now is None else float(now)
    if _REFUSAL_SPELL["since"] is None:
        _REFUSAL_SPELL["since"] = moment
    _REFUSAL_SPELL["latest"] = moment
    _REFUSAL_SPELL["reason"] = last_refusal(dev) or _REFUSAL_SPELL["reason"]


def send_setpoint(dev, value, permanent=False, until=None):
    """Send a setpoint (see _send_setpoint) and keep the spell of refused settings."""
    sent = _send_setpoint(dev, value, permanent, until)
    _note_send_outcome(dev, sent)
    return sent


def _send_setpoint(dev, value, permanent=False, until=None):
    """Send a setpoint: timed through RAMSES ESP's Set Temperature for a While action,
    or permanent through Indigo's own thermostat command.

    With `until` ("YYYY-MM-DD HH:MM") the setting ends at that time instead (1.16.0:
    the summer hold ends on the day heating is due back, so a stopped Indigo cannot
    keep the house cold into the winter). Needs RAMSES ESP 1.15.0; permanent before.

    Returns True when the command was handed on, False when it was not (1.25.0, review
    finding 3). Only a command handed on is recorded as sent; last_refusal() gives the
    reason for a False, and the caller tries again next cycle.

    A RAMSES ESP known to be older than the timed action (or its end time) gets a
    permanent setting, said once. Anything else that stops a timed setting - a refusal
    in its reply, or an exception from the action - is a refusal for this cycle, not a
    reason to send permanent settings (review 07-12-2026, findings 108 and 148)."""
    # Every radiator is a RAMSES ESP device, so Indigo's own thermostat command reaches it
    # only through that plugin too. With RAMSES ESP not running, nothing can be sent at all:
    # report a refusal rather than "sending" a permanent setting that goes nowhere and
    # recording it as sent (1.25.2, review finding 3). The caller says so and tries again.
    if not _ramses_running():
        _refuse(dev, "the RAMSES ESP plugin is not running")
        return False
    if until is not None and _OVERRIDE["minutes"] > 0:
        needed, needs = RAMSES_UNTIL_VERSION, UNTIL_NEEDS
        props = {"setpoint": f"{float(value):.2f}", "until": until}
    elif until is None and not permanent and _OVERRIDE["minutes"] > 0:
        needed, needs = RAMSES_TIMED_VERSION, TIMED_NEEDS
        props = {"setpoint": f"{float(value):.2f}", "minutes": str(_OVERRIDE["minutes"])}
    else:
        return _send_permanent(dev, value)
    if _ramses_older_than(needed):
        _old_ramses_warning(needs)
        return _send_permanent(dev, value)
    try:
        reply = indigo.server.getPlugin(RAMSES_PLUGIN_ID).executeAction(
            "setTemporarySetpoint", deviceId=dev.id, props=props)
    except Exception as e:
        # A refusal for this cycle, with the real exception: logged once per kind of
        # fault by the caller (_report_refusal), and tried again next cycle. The latch is
        # the exception's type, not its text, which can name the zone (audit of batch A2,
        # N2): one text per room alternated, and the warning came back for every room at
        # every cycle.
        _refuse(dev, f"RAMSES ESP raised {type(e).__name__} on a timed setting ({e})",
                key=f"RAMSES ESP raised {type(e).__name__} on a timed setting")
        return False
    if not _accepted(dev, value, reply):
        return False
    _record_kind(dev, "temporary override", until, _OVERRIDE["minutes"])
    _timed_send_worked()
    return True


def _record_kind(dev, mode, until, minutes):
    """Keep the kind of the send just noted: in _LAST_KIND, and on its entry in
    _SENT_RECENT, so a late echo of it can be checked against its mode and end time
    (audit of batch A1, N3)."""
    try:
        dev_id = int(dev.id)
        kind = {"mode": mode, "until": until, "minutes": minutes, "epoch": _SENT[dev_id][2]}
        _LAST_KIND[dev_id] = kind
        recent = _SENT_RECENT.get(dev_id)
        if recent and recent[-1][1] == kind["epoch"]:
            recent[-1] = tuple(recent[-1][:3]) + (dict(kind),)
    except (TypeError, ValueError, AttributeError, KeyError, IndexError):
        pass


def _refuse(dev, reason, key=None):
    """Record why a command for this zone was not sent. `key` is what the warning is
    latched on, when the reason's text can change from room to room; the reason itself
    by default."""
    try:
        _REFUSED[int(dev.id)]      = reason
        _REFUSAL_KEYS[int(dev.id)] = key or reason
    except (TypeError, ValueError, AttributeError):
        pass


def _send_permanent(dev, value):
    """Indigo's own thermostat command, which RAMSES ESP sends as a permanent setting."""
    indigo.thermostat.setHeatSetpoint(dev, value=value)
    try:
        _REFUSED.pop(int(dev.id), None)
        _REFUSAL_KEYS.pop(int(dev.id), None)
    except (TypeError, ValueError, AttributeError):
        pass
    note_sent(dev, value, mode="permanent override")
    _record_kind(dev, "permanent override", None, 0)
    return True


def _ramses_running():
    """False when Indigo says the RAMSES ESP plugin is missing, not enabled, or enabled but
    not running - crashed, or still starting (review 07-12-2026, finding 114: a timed send
    then failed and a permanent one was recorded as sent when nothing reached the radio).
    When that cannot be asked (an error from getPlugin itself), carry on and send as
    before: a failed check must not stop the heating."""
    try:
        ramses = indigo.server.getPlugin(RAMSES_PLUGIN_ID)
    except Exception:
        return True
    try:
        if ramses is None or not ramses.isEnabled():
            return False
        is_running = getattr(ramses, "isRunning", None)
        return bool(is_running()) if callable(is_running) else True
    except Exception:
        return True


# {device id: reason} for the last command RAMSES ESP refused, until one is accepted, and
# {device id: key} for the text the warning is latched on (the reason, unless _refuse was
# given a key).
_REFUSED      = {}
_REFUSAL_KEYS = {}

# RAMSES ESP 1.18.0 and later answer Set Temporary Setpoint with {"accepted", "reason"}.
RAMSES_REPLY_VERSION = (1, 18, 0)


def _ramses_at_least(needed):
    """True only when the installed RAMSES ESP is known to be `needed` or later."""
    version = _ramses_version()
    return version is not None and version >= needed


def _accepted(dev, value, reply):
    """Read RAMSES ESP's answer to Set Temporary Setpoint. 1.18.0 and later answer
    {"accepted": bool, "reason": str}, which executeAction hands back as an indigo.Dict
    (not a dict subclass, so read it through .get). An older RAMSES ESP answers nothing,
    and then the command is taken as sent, as it always was.

    From a RAMSES ESP known to answer, no answer is a refusal (audit of batch A2, N1):
    a plugin that stops between the running check and the action can give back
    None without raising, and that used to be recorded as a setting sent."""
    get = getattr(reply, "get", None)
    if not callable(get):
        if _ramses_at_least(RAMSES_REPLY_VERSION):
            _refuse(dev, "RAMSES ESP gave no answer, so the setting may not have been sent")
            return False
    elif get("accepted", True) is False:
        _refuse(dev, str(get("reason", "") or "RAMSES ESP could not send it"))
        return False
    _REFUSED.pop(int(dev.id), None)
    _REFUSAL_KEYS.pop(int(dev.id), None)
    note_sent(dev, value, mode="temporary override")
    return True


def last_refusal(dev):
    """Why RAMSES ESP last refused a command for this zone, or None."""
    try:
        return _REFUSED.get(int(dev.id))
    except (TypeError, ValueError, AttributeError):
        return None


def refused_now():
    """The device ids of the zones whose last command RAMSES ESP refused."""
    return set(_REFUSED)


# ---------------------------------------------------------------------------
# CHANGES MADE BY HAND (1.16.0)
# ---------------------------------------------------------------------------
# RAMSES ESP 1.15.0 marks each zone with who last changed it: "indigo", "timetable" or
# "manual" (the Evohome controller's screen, a valve's wheel or the app). A room changed
# by hand is left alone until its plan next changes (at the latest midnight), or for as
# long as it stays on a permanent setting. So anyone can run the heating the ordinary
# Evohome way while Indigo is still running, without Indigo undoing it minutes later.
#
# CHANGES MADE THROUGH INDIGO (1.19.0). RAMSES ESP calls every setpoint sent through it
# "indigo", whether this plugin sent it or a person did from the Indigo client, the Home
# app or a dashboard. CliveS turned the En Suite up from the Home app on 09-10-2026 and
# this plugin put it back to 8 five minutes later. So it now remembers what it last sent
# each zone, and an "indigo" change made after that, to a different temperature, is a
# person's and held like one made by hand. It is held until the plan next changes even
# when it arrived as a permanent setting: RAMSES ESP sends Indigo's own thermostat command
# as permanent, so the person never chose "for good".
_MANUAL_ANNOUNCED = {}

# A FIXED HOLD FOR A CHANGE MADE THROUGH INDIGO (1.28.0). "Until the plan next changes"
# gave a hold of anything from seconds to a day: on 24-Nov-2026 an En Suite 24 set at
# 09:58 was handed back at the 10am plan change and turned down four minutes later, while
# a Bedroom 1 change the same minute was held until midnight. A change made through Indigo
# (the client, the Home app, a dashboard) is now held for this many minutes from the moment
# it was made, whatever the plan does meanwhile, and then the room goes back to its plan.
# 0 keeps the old rule.
#
# EVERY CHANGE MADE BY HAND IS HELD FOR THAT LENGTH (1.35.0). Until then a change made at
# the controller, on a valve or in the Evohome app kept its own rule: until the plan next
# changed, or for as long as it stayed a permanent setting. On 28-Nov-2026 the Conservatory
# was set to 25 that way at 13:38 and stayed there for 26 hours with its sliding door
# shut. CliveS, 29-Nov: "make any radiator that is manually increased or decreased to go
# back to the schedule after 1 hour and not stay at the manual overide". So the same
# minutes now apply wherever the change was made; with 0 the old rules stand for both.
HAND_HOLD_DEFAULT_MINS = 60
HAND_HOLD_MAX_MINS     = 720
_HAND_HOLD = {"minutes": HAND_HOLD_DEFAULT_MINS}


def coerce_hand_hold_mins(value, default=HAND_HOLD_DEFAULT_MINS):
    """The hold setting as whole minutes, 0 to HAND_HOLD_MAX_MINS. A Configure textfield
    comes back as a string and can be blank or not a number: anything unreadable gives
    the default, never an exception. bool is refused because int(True) is 1."""
    if isinstance(value, bool):
        return default
    try:
        minutes = int(float(str(value).strip()))
    except (ValueError, TypeError, OverflowError):
        return default
    return max(0, min(HAND_HOLD_MAX_MINS, minutes))


def set_hand_hold_minutes(value):
    """Set how long a change made through Indigo is held; 0 = until the plan next changes."""
    _HAND_HOLD["minutes"] = coerce_hand_hold_mins(value)
    return _HAND_HOLD["minutes"]


def hand_hold_minutes():
    """How long a change made by hand is held just now, in minutes (see above)."""
    return _HAND_HOLD["minutes"]

# {"reason": text} while radiator commands are being refused, so it is said once (1.25.0).
# After a refusal, a command RAMSES ESP accepts is only on its way: "await" holds
# {device id: (temperature, epoch sent, kind)} until the controller is seen to have taken
# one of them, and only then is the outage called over (1.27.1). On 24-Nov-2026 "reaching
# Evohome again" was logged twice while the controller could not be heard at all. "Taken"
# means the zone shows the override itself - its mode and end time as well as its
# temperature (review 07-12-2026, finding 113): a renewal at an unchanged temperature
# already matched, and any report moved lastSeen.
_REFUSAL_ANNOUNCED = {}
RECOVERY_WAIT_SECS = 600      # an accepted command not taken up in this long is forgotten


def _parse_seen(text):
    """RAMSES ESP's lastSeen ("YYYY-MM-DD HH:MM:SS", house time) as a datetime, or None."""
    try:
        return dt.strptime(str(text).strip(), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def _note_accepted_after_refusal(dev, value, now=None):
    """A command was accepted while an outage is still announced: wait for the controller
    to take it before saying the outage is over. The send's own moment and kind come
    from the send record; `now` (a datetime, naive as house time) only when there is none."""
    if "reason" not in _REFUSAL_ANNOUNCED:
        return
    try:
        dev_id = int(dev.id)
        kind   = _LAST_KIND.get(dev_id)
        epoch  = kind["epoch"] if kind and kind.get("epoch") else _now_epoch(now)
        _REFUSAL_ANNOUNCED.setdefault("await", {})[dev_id] = (float(value), float(epoch), kind)
    except (TypeError, ValueError, AttributeError, KeyError):
        pass


def _override_matches(dev, kind, sent_epoch):
    """True when the zone shows the override that was sent: its mode, and for a timed one
    its end time - the very text for a setting with an end time, or within a few minutes
    of the send plus its length (RAMSES ESP rounds to the next whole minute and counts in
    real seconds, so both meanings of a repeated October hour are tried). With nothing on
    record about the send, the temperature alone has to do, as before."""
    if not kind:
        return True
    if dev.states.get("zoneMode") != kind.get("mode"):
        return False
    if kind.get("mode") != "temporary override":
        return True
    text = str(dev.states.get("zoneOverrideUntil", "") or "")[:16]
    if kind.get("until"):
        return text == kind["until"]
    try:
        end = dt.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    expected = float(sent_epoch) + float(kind.get("minutes") or 0) * 60
    return any(expected - 120 <= end.replace(tzinfo=HOUSE_TZ, fold=f).timestamp() <= expected + 180
               for f in (0, 1))


def _recovery_confirmed(dev, now=None):
    """True once the controller has taken a command accepted after a refusal: the zone
    shows the override we sent (temperature, mode and end time), and the controller has
    reported on the zone since. Times are compared in real seconds: lastSeen is house
    wall-clock text, read through Europe/London with both meanings of a repeated hour
    tried (review 07-12-2026, finding 111). An absent or unreadable state is never a
    match. `now` (for tests) is a datetime: aware as it stands, naive as house time."""
    waiting = _REFUSAL_ANNOUNCED.get("await") or {}
    try:
        entry = waiting.get(int(dev.id))
    except (TypeError, ValueError, AttributeError):
        return False
    if entry is None:
        return False
    value, sent_epoch, kind = entry
    now_epoch = _now_epoch(now)
    if now_epoch - sent_epoch > RECOVERY_WAIT_SECS:
        waiting.pop(int(dev.id), None)      # never taken up; a later send starts again
        return False
    try:
        shown = float(dev.states.get("setpointHeat"))
    except (TypeError, ValueError, AttributeError):
        return False
    seen = _parse_seen(dev.states.get("lastSeen"))
    if seen is None or abs(shown - value) > TEMP_CHANGE_TOLERANCE:
        return False
    seen_epoch = now_epoch - _local_text_age_minutes(seen, now_epoch) * 60.0
    if seen_epoch < int(sent_epoch):
        return False
    return _override_matches(dev, kind, sent_epoch)

# {device id: (temperature, when, epoch)} - the last setpoint this plugin sent each zone,
# with the moment as seconds since the epoch too (1.25.0). Saved with the setpoint cache,
# so a plugin restart does not forget a person's change.
_SENT = {}

# {device id: [(temperature, epoch, mode, kind), ...]}: this plugin's recent sends to each
# zone, newest last, at most SENT_ECHO_MAX and none more than SENT_ECHO_WINDOW_SECS older
# than the newest (review 07-12-2026, findings 18 and 147). RAMSES ESP calls a late echo of
# ANY of its last six commands within 15 minutes "indigo" (its SENT_HISTORY_MAX and
# SOURCE_WINDOW_SECONDS), and with only the latest send to compare against, the echo of an
# earlier one was taken for a person's change made through Indigo and held for an hour.
# mode is the kind of setting sent: "temporary override" or "permanent override"; kind is
# its _LAST_KIND record (mode and end time), or None where it is not known. Saved with the
# setpoint cache (audit of batch A1, N2), so a restart within 15 minutes of a send does
# not take that send's late echo for a person's change.
SENT_ECHO_WINDOW_SECS = 900
SENT_ECHO_MAX         = 6
_SENT_RECENT = {}


def note_sent(dev, value, when=None, epoch=None, mode=None):
    """Remember that this plugin sent `value` to `dev` (now, unless `when` is given), and
    the kind of setting it was where the caller knows it."""
    try:
        if when is None:
            # Now: the real clock, never the local time, which repeats an hour in October.
            # `when` is house wall-clock time, as the zone states are, whatever zone the
            # Mac is set to (review 07-12-2026, finding 111).
            epoch = time.time() if epoch is None else epoch
            when  = dt.fromtimestamp(epoch, HOUSE_TZ).replace(tzinfo=None)
        elif epoch is None:
            epoch = _now_epoch(when)
        dev_id = int(dev.id)
        _SENT[dev_id] = (float(value), when, float(epoch))
        clamp = _CLAMPED.get(dev_id)
        if clamp is not None and abs(clamp[0] - float(value)) > TEMP_CHANGE_TOLERANCE:
            _forget_clamp(dev_id)        # another temperature sent: the cap is not known
        recent = [r for r in _SENT_RECENT.get(dev_id, ())
                  if float(epoch) - r[1] <= SENT_ECHO_WINDOW_SECS]
        recent.append((float(value), float(epoch), mode, None))
        _SENT_RECENT[dev_id] = recent[-SENT_ECHO_MAX:]
    except (TypeError, ValueError, AttributeError):
        pass


def _echo_of_recent_send(dev, value, at_epoch, mode=None, whole_setting=False):
    """True when `value`, seen at `at_epoch`, is one of this plugin's recent sends to the
    zone coming back: the same temperature, sent no more than SENT_ECHO_WINDOW_SECS before
    (a second's grace for RAMSES ESP's whole-second stamps), and the same kind of setting
    where both are known. A person who sets the same temperature for good from the Indigo
    client is told apart by the kind: RAMSES ESP sends that as a permanent setting.

    whole_setting: the zone's mode and end time come from the same report as its
    temperature (a change RAMSES ESP has stamped), so where the send's kind is on record
    they must be that send's too (audit of batch A1, N3). A timed setting a person makes
    through RAMSES ESP at the same temperature is then told apart by its end time. Two
    cases still cannot be told: a person's permanent setting at a temperature this plugin
    sent permanent within the window (when overrideMinutes is 0, or an old RAMSES ESP),
    and a timed one of the same length made in the same minute as ours. Without
    whole_setting (a move the stamp has not caught up with, see _own_move) the zone still
    shows the mode and end time of the report before, so only temperature and time count."""
    try:
        recent = _SENT_RECENT.get(int(dev.id)) or ()
        value, at_epoch = float(value), float(at_epoch)
    except (TypeError, ValueError, AttributeError):
        return False
    for entry in recent:
        sent_value, sent_epoch, sent_mode = entry[:3]
        kind = entry[3] if len(entry) > 3 else None
        if (abs(sent_value - value) <= TEMP_CHANGE_TOLERANCE
                and -1.0 <= at_epoch - sent_epoch <= SENT_ECHO_WINDOW_SECS
                and (mode in (None, "") or sent_mode is None or mode == sent_mode)
                and not (whole_setting and kind and not _override_matches(dev, kind,
                                                                          sent_epoch))):
            return True
    return False


# A setting of ours the Evohome controller capped at the zone's own maximum (audit of
# RAMSES ESP 1.19.5, batch B2, S1, and its finding 79). Its echo carries our mode and our
# end time but a lower temperature. RAMSES ESP 1.19.4 called it "manual" and 1.19.5 calls
# it "indigo"; either way it looked like a person's change after our send, the room was
# held for an hour at the capped value, and that came back after each renewal. It is our
# own setting: stamped within CLAMP_ECHO_SECS after our latest send to the zone, in the
# mode we sent, with the end time we sent, and lower than what we sent. CLAMP_ECHO_SECS
# counts from when RAMSES ESP took the command for paced delivery, not from the radio send.
# RAMSES ESP sends one setting every 5 seconds and drops one it has not sent within 120
# (its SETPOINT_SEND_GAP_SECONDS and SETPOINT_QUEUE_MAX_SECONDS), so the last of twelve
# zones can be answered a minute after it was taken, and the window is 120 seconds (audit
# of batch A3, N2; it was 15). The window can be that wide because a report that matches
# any of our recent sends, in its mode and end time, is never taken for a cap (audit of
# batch A3, N1): the late echo of an hourly renewal of 20, landing just after a boost of
# 22, was recorded as "Evohome caps this room at 20", and the boost was then not sent
# again until the next renewal. _override_matches still asks for our mode and end time.
# A person's change through Indigo's own thermostat controls is a permanent override, so
# its mode tells it apart. Only a timed setting of the same length, made through RAMSES
# ESP's action within those seconds and lower than ours, would be taken for ours: it then
# lasts until the hourly renewal instead of its hour. A figure higher than ours (a zone
# minimum above 8 degrees) is still read as a change: the plugin never sends below 8 and
# Evohome's own minimum is 5. _CLAMPED holds {device id: (temperature sent, temperature
# the controller kept)} and _CLAMP_ANNOUNCED {device id: the same pair} once said. A
# record ends when the zone shows the temperature sent or more, or when a setting of
# another temperature is accepted for the zone; a renewal of the same temperature keeps
# it, so a real cap is not sent again every cycle. Its announcement ends with it, so a cap
# found again later is said again. Memory only.
#
# ONLY A REPORT LABELLED "indigo", AND ONLY A TIMED ONE (audit of batch A4, N1 and N2).
# RAMSES ESP 1.19.5 and later label a cap of our setting "indigo", and the house runs a
# later version. A "manual" report is a valve, the controller or the app, and goes to the
# ordinary rules for a change made by hand: a person's lower figure that happened to land
# within CLAMP_ECHO_SECS of our send, with our end time, was taken for a cap, kept for up
# to an hour, and in the Conservatory with its sliding door shut it beat the door. With an
# older RAMSES ESP a cap is not recognised, as in 1.35.4. A permanent report is never a
# cap either: a permanent setting is never renewed, so a person's lower one taken for a
# cap could outlast the hour.
CLAMP_ECHO_SECS  = 120
_CLAMPED         = {}
_CLAMP_ANNOUNCED = {}


def _forget_clamp(dev_id):
    """End the record of a cap on this zone, and its announcement with it."""
    _CLAMPED.pop(dev_id, None)
    _CLAMP_ANNOUNCED.pop(dev_id, None)


def _clamp_record(dev_id, shown):
    """The cap on record for this zone, or None. A zone that shows the temperature sent,
    or more, is no longer capped: the record is ended."""
    clamp = _CLAMPED.get(dev_id)
    if clamp is None:
        return None
    try:
        reached = float(shown) >= clamp[0] - TEMP_CHANGE_TOLERANCE
    except (TypeError, ValueError):
        return clamp                     # nothing readable shown: the record stands
    if reached:
        _forget_clamp(dev_id)
        return None
    return clamp


def _clamped_by_evohome(dev, changed_epoch):
    """True when the change the zone shows is our latest send capped at the zone's own
    maximum by the controller (see CLAMP_ECHO_SECS), and remembered as such. Needs the
    kind of our latest send on record: without its mode and end time it cannot be told.
    A report that matches any of our recent sends is that send's echo, never a cap. Only a
    timed report RAMSES ESP labels "indigo" can be a cap (audit of batch A4, N1 and N2)."""
    try:
        dev_id = int(dev.id)
        sent   = _SENT.get(dev_id)
        kind   = _LAST_KIND.get(dev_id)
        shown  = float(dev.states.get("setpointHeat"))
        change = float(changed_epoch)
        source = dev.states.get("setpointSource")
        mode   = dev.states.get("zoneMode")
    except (TypeError, ValueError, AttributeError):
        return False
    _clamp_record(dev_id, shown)
    if source != "indigo" or mode != "temporary override":
        return False                     # a person's change, or a permanent one: not a cap
    if not sent or not kind or len(sent) < 3 or not sent[2]:
        return False
    sent_value, sent_epoch = float(sent[0]), float(sent[2])
    if shown >= sent_value - TEMP_CHANGE_TOLERANCE:
        return False                     # the same as ours, or higher: not a cap
    # A second's grace before the send, for RAMSES ESP's whole-second stamps.
    if not -1.0 <= change - sent_epoch <= CLAMP_ECHO_SECS:
        return False
    if not _override_matches(dev, kind, sent_epoch):
        return False
    # The late echo of an earlier send of ours, in its own mode and end time (N1).
    if _echo_of_recent_send(dev, shown, change, whole_setting=True):
        return False
    _CLAMPED[dev_id] = (sent_value, shown)
    return True


def _clamped_at(dev, wanted, shown):
    """True when the controller is known to keep `wanted` at `shown` for this zone: sending
    `wanted` again would change nothing."""
    try:
        clamp = _clamp_record(int(dev.id), shown)
    except (TypeError, ValueError, AttributeError):
        return False
    return (clamp is not None
            and abs(clamp[0] - float(wanted)) <= TEMP_CHANGE_TOLERANCE
            and abs(clamp[1] - float(shown)) <= TEMP_CHANGE_TOLERANCE)


def limit_keeps(dev_id, wanted, shown):
    """True when the zone's own limit is on record as keeping `wanted` at `shown`. It only
    looks, for the Heating page's record: _clamped_at() can end the record it reads."""
    clamp = _CLAMPED.get(int(dev_id))
    return (clamp is not None
            and abs(clamp[0] - float(wanted)) <= TEMP_CHANGE_TOLERANCE
            and abs(clamp[1] - float(shown)) <= TEMP_CHANGE_TOLERANCE)


def _announce_clamp(room, dev, log_buffer=None):
    """Say once per zone and temperature that the controller caps this room's setting
    at the zone's own maximum."""
    try:
        dev_id = int(dev.id)
        clamp  = _clamp_record(dev_id, dev.states.get("setpointHeat"))
    except (TypeError, ValueError, AttributeError):
        return
    if clamp is None or _CLAMP_ANNOUNCED.get(dev_id) == clamp:
        return
    _CLAMP_ANNOUNCED[dev_id] = clamp
    sent_value, shown = clamp
    _log(f"Evohome holds the {room} radiator at no more than {shown:g} degrees, so "
         f"{sent_value:g} could not be set.", log_buffer=log_buffer)


def sent_snapshot():
    """The record above as JSON-friendly data, for the setpoint cache."""
    return {str(k): [v[0], v[1].isoformat(), v[2]] for k, v in _SENT.items()}


def recent_snapshot():
    """_SENT_RECENT as JSON-friendly data, for the setpoint cache."""
    return {str(k): [[v[0], v[1], v[2], (v[3] if len(v) > 3 else None)] for v in items]
            for k, items in _SENT_RECENT.items()}


def seen_snapshot():
    """_SEEN_SETTING as JSON-friendly data, for the setpoint cache."""
    return {str(k): {"stamp": list(v["stamp"]), "value": v["value"], "moved": v["moved"],
                     "moved_at": v["moved_at"]} for k, v in _SEEN_SETTING.items()}


def _restored_kind(kind):
    """A saved kind record, checked, or None."""
    if not isinstance(kind, dict) or kind.get("mode") not in ("temporary override",
                                                                 "permanent override"):
        return None
    until = kind.get("until")
    try:
        return {"mode": kind["mode"], "until": str(until) if until else None,
                "minutes": int(kind.get("minutes") or 0), "epoch": float(kind["epoch"])}
    except (TypeError, ValueError, KeyError):
        return None


def restore_sent(data, recent=None):
    """Load what sent_snapshot() wrote, with or without the epoch (older caches have only
    the local time, read as house time), and what recent_snapshot() wrote. Anything
    unreadable is skipped, never raised.

    The recent sends refill _SENT_RECENT, and the kind of each zone's latest send refills
    _LAST_KIND (audit of batch A1, N2): both were memory only, so a restart within 15
    minutes of a send took that send's late echo for a person's change. A cache saved
    before them gives each zone's latest send, with its kind unknown."""
    if not isinstance(data, dict):
        return
    for k, item in data.items():
        try:
            when = dt.fromisoformat(str(item[1]))
            epoch = float(item[2]) if len(item) > 2 else _now_epoch(when)
            _SENT[int(k)] = (float(item[0]), when, epoch)
        except (TypeError, ValueError, IndexError, KeyError):
            continue
    if not isinstance(recent, dict):
        recent = {}
    for dev_id, (value, _when, epoch) in list(_SENT.items()):
        items = []
        for item in recent.get(str(dev_id)) or ():
            try:
                mode = item[2] if item[2] in ("temporary override", "permanent override") else None
                items.append((float(item[0]), float(item[1]), mode,
                              _restored_kind(item[3] if len(item) > 3 else None)))
            except (TypeError, ValueError, IndexError):
                continue
        if not items or abs(items[-1][1] - epoch) > 1.0:
            items.append((value, epoch, None, None))
        _SENT_RECENT[dev_id] = items[-SENT_ECHO_MAX:]
        kind = _SENT_RECENT[dev_id][-1][3]
        if kind is not None and abs(kind["epoch"] - epoch) <= 1.0:
            _LAST_KIND[dev_id] = kind


def restore_seen(data):
    """Load what seen_snapshot() wrote (audit of batch A1, N2), so a move of a zone's
    setting that RAMSES ESP has not stamped keeps the moment it was first seen across a
    restart: without it, the first look after a restart took the moved temperature for
    the zone's reported one, and a change made by hand in that gap could be undone.
    Anything unreadable is skipped, never raised."""
    if not isinstance(data, dict):
        return
    for k, rec in data.items():
        try:
            stamp = tuple(str(x) for x in rec["stamp"])
            if len(stamp) != 2:
                continue
            moved    = rec.get("moved")
            moved_at = rec.get("moved_at")
            _SEEN_SETTING[int(k)] = {
                "stamp": stamp, "value": round(float(rec["value"]), 2),
                "moved": None if moved is None else round(float(moved), 2),
                "moved_at": None if moved is None or moved_at is None else float(moved_at)}
        except (TypeError, ValueError, KeyError, AttributeError):
            continue


def _changed_through_indigo(dev, changed):
    """True when an "indigo" change was not this plugin's: it came after the last thing
    this plugin sent the zone, and to a different temperature. With nothing on record
    (no send since the record began) the change is taken to be ours.

    "After" compares seconds since the epoch where RAMSES ESP gives them
    (setpointChangedAtEpoch, 1.18.0): on the night the clocks go back, a person's change
    at 01:10 GMT read as BEFORE our send at 01:55 BST, and their hold was lost (1.25.0,
    review finding 4). Otherwise the local times, as before."""
    sent = _SENT.get(int(dev.id)) if hasattr(dev, "id") else None
    if sent is None:
        return False
    value, when, when_epoch = (tuple(sent) + (None,))[:3]
    try:
        now_value = float(dev.states.get("setpointHeat"))
    except (TypeError, ValueError):
        return False
    try:
        changed_epoch = int(float(dev.states.get("setpointChangedAtEpoch") or 0))
    except (TypeError, ValueError):
        changed_epoch = 0
    if changed_epoch > 0 and when_epoch:
        later = changed_epoch > when_epoch
    else:
        later = changed > when
    if not (later and abs(now_value - value) > TEMP_CHANGE_TOLERANCE):
        return False
    # A late echo of an earlier send of ours is ours too (review 07-12-2026, findings 18
    # and 147): RAMSES ESP labels it "indigo" after our newer send has gone out.
    at_epoch = changed_epoch if changed_epoch > 0 else _now_epoch(changed)
    return not _echo_of_recent_send(dev, now_value, at_epoch, dev.states.get("zoneMode"),
                                    whole_setting=True)


# {device id: {"stamp", "value", "moved", "moved_at"}}: the setting each zone showed when
# RAMSES ESP last stamped a change on it, and any later move of setpointHeat that the stamp
# has not caught up with (review 07-12-2026, findings 34 and U1). RAMSES ESP moves
# setpointHeat on the controller's 2309 or 2349 reports, but stamps who made a change and
# when (setpointSource, setpointChangedAt) only on a 2349, and a 2309 can come first or
# alone. A move seen without a new stamp was timed from the old stamp, so a change made
# through Indigo could be undone in the gap, and a valve change reported by a 2309 alone
# would have been held from the moment of this plugin's own last command. Such a move is
# now timed from when it was first seen here. Saved with the setpoint cache (audit of
# batch A1, N2): see restore_seen.
_SEEN_SETTING = {}


def _unreported_move(dev, now_epoch):
    """(temperature, first seen) when setpointHeat has moved since RAMSES ESP last stamped
    a change on the zone, else None. Records what it sees; never raises."""
    try:
        dev_id = int(dev.id)
        states = dev.states
        value  = round(float(states.get("setpointHeat")), 2)
    except (TypeError, ValueError, AttributeError):
        return None
    stamp = (str(states.get("setpointChangedAtEpoch") or ""),
             str(states.get("setpointChangedAt") or ""))
    rec = _SEEN_SETTING.get(dev_id)
    if rec is None or rec["stamp"] != stamp:
        _SEEN_SETTING[dev_id] = {"stamp": stamp, "value": value, "moved": None, "moved_at": None}
        return None
    if abs(value - rec["value"]) <= TEMP_CHANGE_TOLERANCE:
        rec["moved"] = rec["moved_at"] = None
        return None
    if rec["moved"] is None or abs(value - rec["moved"]) > TEMP_CHANGE_TOLERANCE:
        rec["moved"], rec["moved_at"] = value, float(now_epoch)
    return rec["moved"], rec["moved_at"]


def _override_has_ended(dev, now_epoch):
    """True when the zone shows a temporary setting whose end time has passed: the
    controller then puts the zone back on its timetable, and may report the new
    temperature before it reports the change of mode."""
    states = dev.states
    if states.get("zoneMode") != "temporary override":
        return False
    try:
        end = dt.strptime(str(states.get("zoneOverrideUntil", ""))[:16], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return False
    return end.replace(tzinfo=HOUSE_TZ).timestamp() <= now_epoch


def _own_move(dev, move, now_epoch):
    """True when a move the stamp has not caught up with is not a person's: a temperature
    this plugin sent (the latest, or a recent one seen within the echo window), or the
    controller ending a setting whose time is up. With no send on record there is nothing
    to tell it by, and it is taken as ours, as _changed_through_indigo does."""
    value, first_seen = move
    sent = _SENT.get(int(dev.id))
    if sent is None or abs(float(sent[0]) - value) <= TEMP_CHANGE_TOLERANCE:
        return True
    # Temperature and time only: the mode and end time shown still belong to the report
    # before this move, so they cannot say whose it is (audit of batch A1, N3).
    if _echo_of_recent_send(dev, value, first_seen):
        return True
    if _clamped_at(dev, sent[0], value):
        return True                  # our send, kept inside the zone's limit (B2, S1)
    return _override_has_ended(dev, now_epoch)


def _hand_change(dev, now_epoch):
    """(moment, how) for the change made by hand that the zone shows now, or None. moment
    is in seconds since the epoch; how is "manual" or "indigo" (the setpointSource of a
    change RAMSES ESP has stamped) or "unreported" (a move its stamp has not caught up
    with, timed from when it was first seen). Our own commands, their late echoes and the
    timetable are never a change made by hand."""
    states = dev.states
    move = _unreported_move(dev, now_epoch)     # first, so the record is always kept
    if states.get("setpointSource") not in ("manual", "indigo"):
        return None
    if states.get("zoneMode", "") == "schedule":
        return None
    if move is not None:
        return None if _own_move(dev, move, now_epoch) else (move[1], "unreported")
    try:
        changed = dt.strptime(str(states.get("setpointChangedAt", ""))[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    source        = states.get("setpointSource")
    changed_epoch = _changed_epoch(states, changed, now_epoch)
    if _clamped_by_evohome(dev, changed_epoch):
        return None                  # our send, kept inside the zone's limit (B2, S1)
    if source == "indigo" and not _changed_through_indigo(dev, changed):
        return None
    return changed_epoch, source


def manual_hold_until(dev, hours, now=None):
    """None when the room is not held; otherwise when the hold ends (a datetime), or
    the string "permanent" while it stays on a permanent setting made by hand."""
    end = manual_hold_end_epoch(dev, hours, now)
    if end is None or end == "permanent":
        return end
    # A house-time clock reading (naive), as before, for the log wording.
    return dt.fromtimestamp(end, HOUSE_TZ).replace(tzinfo=None)


def manual_hold_end_epoch(dev, hours, now=None):
    """The same answer in seconds since the epoch, which a dashboard can show in its
    own clock (1.29.0): None, "permanent", or the moment the hold ends."""
    now_epoch = _now_epoch(now)
    found = _hand_change(dev, now_epoch)
    if found is None:
        return None
    changed_epoch, how = found
    if (how == "manual" and dev.states.get("zoneMode", "") == "permanent override"
            and _HAND_HOLD["minutes"] <= 0):
        return "permanent"
    # Walk REAL hours from the moment of the change, as next_plan_change does (1.25.6,
    # review finding 7). The walk used to step through local wall-clock times, so on the
    # night the clocks change a hold could end an hour early or late, and "now" was
    # compared as a local time that repeats an hour in October.
    if _HAND_HOLD["minutes"] > 0:
        # A set length from the moment of the change (1.28.0 through Indigo, 1.35.0 for
        # the controller, a valve and the app too); real seconds, so the clocks changing
        # cannot shorten or lengthen it.
        end_epoch = changed_epoch + _HAND_HOLD["minutes"] * 60
    else:
        end_epoch = _hold_end_epoch(changed_epoch, hours)
    if end_epoch is None or now_epoch >= end_epoch:
        return None
    return float(end_epoch)


def boost_wins(room_name, is_boost, timed_boost_active, timed_boost_rooms, is_away):
    """True when a boost decides this room's temperature: a running timed boost (1.30.0)
    or the Boost variable (1.32.0, CliveS: "make the global Boost variable follow the
    same rules").

    A boost is a person asking for the boost temperature, so it beats the overheat and
    passive-warmth holds, the mild-weather cut-off, both-out and any setting made by hand
    before it started. Three things still beat it: an open window or outside door
    (handled before this is asked), Away, and the Conservatory's sliding door being
    shut. One answer for the heating check and for the Heating page."""
    asked = bool(is_boost) or bool(timed_boost_active
                                   and room_name in (timed_boost_rooms or ()))
    if not asked or room_name not in schedules.BOOST_TARGETS or is_away:
        return False
    return room_name != "Conservatory" or _slide_door_open()


def timed_boost_wins(room_name, timed_boost_active, timed_boost_rooms, is_away):
    """boost_wins() for a timed boost alone."""
    return boost_wins(room_name, False, timed_boost_active, timed_boost_rooms, is_away)


def boost_since_for(room_name, is_boost, boost_since, timed_boost_active,
                    timed_boost_rooms, timed_boost_since):
    """When the boost now asking for this room started, seconds since the epoch: the
    later of the Boost variable's start and the timed boost's, whichever apply to the
    room. None when neither start is known, and then a hand setting is left to stand."""
    starts = []
    if is_boost:
        starts.append(boost_since)
    if timed_boost_active and room_name in (timed_boost_rooms or ()):
        starts.append(timed_boost_since)
    known = []
    for value in starts:
        try:
            if value is not None and not isinstance(value, bool) and float(value) > 0:
                known.append(float(value))
        except (TypeError, ValueError):
            continue
    return max(known) if known else None


def _slide_door_reads_shut():
    """True only when the Conservatory sliding door's contact positively reads shut. A
    missing device or state, or a sensor that is offline or silent, is not a reading, so
    it is never taken as shut. Every rule that turns on this door reads it through
    contact_reading (review 07-12-2026, findings 37 and 149)."""
    return contact_reading(DEV_SLIDE_DOOR_ID)[0] == "shut"


def door_shut_beats_hand(room_name, dev):
    """True when a setting made by hand must not be held because the Conservatory's
    sliding door is shut. From 1.35.1 it covers every hand change, one made through
    Indigo included (CliveS, 30-11-2026: "a shut door always wins"); 1.35.0 let a change
    through Indigo keep its hour. The room then gets what its rules give, which with the
    door shut is 12. `dev` is kept for the callers; only the door decides."""
    if room_name != "Conservatory":
        return False
    return _slide_door_reads_shut()


_DOOR_BEAT_ANNOUNCED = {}


def _hand_change_key(dev):
    """What identifies one change made by hand, so it is said once: the stamp RAMSES ESP
    gave it, the temperature, and whether the stamp has caught up with the move yet."""
    states = dev.states
    try:
        value = f"{float(states.get('setpointHeat')):.1f}"
    except (TypeError, ValueError):
        value = "?"
    try:
        rec = _SEEN_SETTING.get(int(dev.id))
    except (TypeError, ValueError, AttributeError):
        rec = None
    how = "unreported" if rec is not None and rec.get("moved") is not None else "reported"
    return (str(states.get("setpointChangedAt", "")), value, how)


def _is_new_hand_change(latch, room, key):
    """True, and remembered, when `key` is a change not yet said for this room. The stamp
    catching up with a move already said, at the same temperature, is the same change."""
    before = latch.get(room)
    latch[room] = key
    if before == key:
        return False
    if (isinstance(before, tuple) and len(before) == 3 and before[2] == "unreported"
            and key[2] == "reported" and before[1] == key[1]):
        return False
    return True


def announce_door_beat(room_name, dev, hours, log_buffer=None,
                       then="puts it back on its plan"):
    """Say once for each change made by hand that the Conservatory's shut sliding door
    beats it, and only while that change would otherwise have been held."""
    if manual_hold_end_epoch(dev, hours) is None:
        return
    if not _is_new_hand_change(_DOOR_BEAT_ANNOUNCED, room_name, _hand_change_key(dev)):
        return
    _MANUAL_ANNOUNCED.pop(room_name, None)
    _log(f"{room_name} was set by hand, but its sliding door is shut, so the heating plugin "
         f"{then}.", log_buffer=log_buffer)


def hand_set_before(dev, since_epoch, now=None):
    """True when the zone's setpoint last changed before since_epoch (seconds since the
    epoch). A timed boost started later is the newer instruction, so it replaces that
    setting; a change made after the boost started is the person's and is held as usual.
    No start time, or an unreadable change time, gives False: the hold stands. A move the
    stamp has not caught up with is timed from when it was first seen (finding 34)."""
    try:
        since = float(since_epoch)
    except (TypeError, ValueError):
        return False
    if since <= 0:
        return False
    now_epoch = _now_epoch(now)
    found = _hand_change(dev, now_epoch)
    if found is not None:
        return found[0] < since
    try:
        changed = dt.strptime(str(dev.states.get("setpointChangedAt", ""))[:19],
                              "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return _changed_epoch(dev.states, changed, now_epoch) < since


def hand_changed_after(dev, since_epoch, now=None):
    """True when the zone shows a change made by hand after since_epoch (seconds since the
    epoch): a person's change made after Cancel Timed Boost ends that room's 12-degree hold
    (review 07-12-2026, findings 1, 4, 8 and 20). No time to compare with gives False."""
    try:
        since = float(since_epoch)
    except (TypeError, ValueError):
        return False
    if since <= 0:
        return False
    found = _hand_change(dev, _now_epoch(now))
    return found is not None and found[0] > since


def hand_holds(rooms, devices, now=None, replaced_before=None, open_rooms=None):
    """{device id as text: {"room", "until"}} for every room held by hand now, for
    plugin_state.json and the Heating page (1.29.0). "until" is seconds since the epoch,
    or None for a permanent setting made at the controller. `rooms` is (device id, room,
    plan hours); `devices` maps an id to its device. A room whose device cannot be read
    is left out, never guessed. replaced_before is {room: epoch seconds}: a room named
    there whose setting was made before that moment is not held, because a boost or a
    Cancel Timed Boost given then has replaced it (1.30.0). A room in open_rooms has a
    window or outside door open, which beats a hand setting, so it is not held either
    (review 07-12-2026, finding 31)."""
    out = {}
    replaced_before = replaced_before or {}
    open_rooms = open_rooms or ()
    for dev_id, room, hours in rooms:
        try:
            end = manual_hold_end_epoch(devices[dev_id], hours, now)
            if (end is not None and room in replaced_before
                    and hand_set_before(devices[dev_id], replaced_before[room], now)):
                end = None
            if end is not None and door_shut_beats_hand(room, devices[dev_id]):
                end = None
            if room in open_rooms:
                end = None
        except Exception:
            continue
        if end is None:
            continue
        out[str(int(dev_id))] = {"room": str(room),
                                 "until": None if end == "permanent" else round(float(end), 1)}
    return out


def _changed_epoch(states, changed, now_epoch):
    """When the setpoint changed, in seconds since the epoch: RAMSES ESP's own
    setpointChangedAtEpoch where it gives one, else the local text. A text in the hour
    that happens twice in October is read as whichever of its two moments is not in the
    future and is nearer now, as zone reading ages are."""
    try:
        epoch = float(states.get("setpointChangedAtEpoch") or 0)
    except (TypeError, ValueError):
        epoch = 0.0
    if epoch > 0:
        return epoch
    return now_epoch - _local_text_age_minutes(changed, now_epoch) * 60.0


def _hold_end_epoch(changed_epoch, hours):
    """The first whole hour after the change at which the plan moves or the day ends
    (house midnight), in seconds since the epoch; None if none within 26 real hours.
    The UK's offsets are whole hours, so real hour edges are local hour edges. Each hour
    is compared with the one actually in force before it: after the spring change 02:00
    follows 00:00, and in October 01:00 GMT follows 01:00 BST, which is no change."""
    edge = (int(changed_epoch) // 3600 + 1) * 3600
    for step in range(26):
        candidate = edge + step * 3600
        local     = dt.fromtimestamp(candidate, HOUSE_TZ)
        before    = dt.fromtimestamp(candidate - 3600, HOUSE_TZ)
        if local.hour == 0 or hours[local.hour] != hours[before.hour]:
            return candidate
    return None


def check_manual_hold(room, dev, hours, now=None, log_buffer=None):
    """True when the room should be left alone because it was changed by hand. Says so
    once when a hold starts and once when the room comes back under the plugin."""
    held = manual_hold_until(dev, hours, now)
    if held is None:
        if room in _MANUAL_ANNOUNCED:
            del _MANUAL_ANNOUNCED[room]
            _log(f"{room} is back under the heating plugin's control.", log_buffer=log_buffer)
        _announce_clamp(room, dev, log_buffer)
        return False
    # The key carries the temperature as well as the stamp, so a second change seen
    # before RAMSES ESP stamps it is said too, and the stamp catching up is not.
    key = _hand_change_key(dev)
    if _is_new_hand_change(_MANUAL_ANNOUNCED, room, key):
        try:
            value = f"{float(dev.states.get('setpointHeat')):g} degrees"
        except (TypeError, ValueError):
            value = "a new temperature"
        if held == "permanent":
            how = "while it stays on that permanent setting"
        else:
            how = f"until {_clock_words(held)}"
        where = (" through Indigo" if key[2] == "reported"
                 and dev.states.get("setpointSource") == "indigo" else "")
        # "permanent" is only possible with the hold length set to 0 (1.35.0).
        _log(f"{room} was set to {value} by hand{where}, so the heating plugin leaves it "
             f"alone {how}.", log_buffer=log_buffer)
    return True


def _clock_words(when):
    h, m = when.hour, when.minute
    if (h, m) == (0, 0):
        return "midnight"
    if (h, m) == (12, 0):
        return "noon"
    suffix = "am" if h < 12 else "pm"
    return f"{h % 12 or 12}{suffix}" if m == 0 else f"{h % 12 or 12}:{m:02d}{suffix}"


# ---------------------------------------------------------------------------
# HELPER FUNCTIONS
# ---------------------------------------------------------------------------

def _log(message, level="INFO", log_buffer=None, file_only=False):
    """Log to Indigo event log and optionally to a buffer list.
    file_only=True suppresses the Indigo event log; data still goes to log_buffer."""
    # The daily file always carries the time; the Event Log copy follows the
    # plugin's Toggle Timestamps switch (log_stamp.py).
    if not file_only:
        indigo.server.log(_stamp(message), level=_to_level(level))
    if log_buffer is not None:
        log_buffer.append(f"{_now_stamp()} {message}")


def validate_configuration():
    """Validate that all required Indigo variables and RAMSES TRV devices exist.

    Logs an ERROR for each missing item. Returns True if no errors.
    """
    errors = []

    required_vars = [
        (VAR_BOTH_OUT_ID,   "Both_Out"),
        (VAR_HOME_AWAY_ID,  "Away"),
        (VAR_BOOST_ID,      "Boost"),
        (VAR_TEMP_OFFSET_ID,"varTempOffset"),
        (VAR_GUEST_2_ID,    "varGuest2"),
        (VAR_GUEST_3_ID,    "varGuest3"),
    ]
    for var_id, var_name in required_vars:
        try:
            indigo.variables[var_id]
        except Exception:
            errors.append(f"Missing required variable: {var_name} (ID: {var_id})")

    # Check all 12 RAMSES TRV devices
    required_devices = [
        (DEV_BATHROOM_ID,           "Bathroom TRV"),
        (DEV_BEDROOM_1_ID,          "Bedroom 1 TRV"),
        (DEV_BEDROOM_2_ID,          "Bedroom 2 TRV"),
        (DEV_BEDROOM_3_ID,          "Bedroom 3 TRV"),
        (DEV_CONSERVATORY_ID,       "Conservatory TRV"),
        (DEV_DINING_ROOM_ID,        "Dining Room TRV"),
        (DEV_EN_SUITE_ID,           "En Suite TRV"),
        (DEV_HALL_BEDROOM_ID,       "Hall Bedroom TRV"),
        (DEV_HALL_KITCHEN_ID,       "Hall Kitchen TRV"),
        (DEV_LIVING_ROOM_DOOR_ID,   "Living Room Door TRV"),
        (DEV_LIVING_ROOM_FRONT_ID,  "Living Room Front TRV"),
        (DEV_UTILITY_ROOM_ID,       "Utility Room TRV"),
    ]
    for dev_id, dev_label in required_devices:
        try:
            indigo.devices[dev_id]
        except Exception:
            errors.append(f"Missing required device: {dev_label} (ID: {dev_id})")

    # The window and door contacts, and the En Suite floor devices (1.22.0). A missing
    # contact is treated as shut (contact_reading calls it unknown, and each room warns
    # once), so this check says which id is wrong - the Bathroom's was, for months.
    for dev_id, dev_label in WATCHED_CONTACTS + (
            (DEV_EN_SUITE_FLOOR_HEAT_ID, "En Suite floor heating switch"),
            (DEV_EN_SUITE_FLOOR_THERMOSTAT_ID, "En Suite floor heating thermostat")):
        try:
            indigo.devices[dev_id]
        except Exception:
            errors.append(f"Missing device: {dev_label} (ID: {dev_id}). Until it is fixed "
                          f"in heating_logic.py its room's heating cannot react to it.")

    for error in errors:
        indigo.server.log(_stamp(error), level=_to_level("ERROR"))
    return len(errors) == 0


def update_variable(var_id_or_name, value):
    """Update Indigo variable by ID or name. All values stored as strings."""
    try:
        indigo.variable.updateValue(var_id_or_name, str(value))
    except Exception as e:
        indigo.server.log(_stamp(f"[heating_logic] Error updating variable {var_id_or_name}: {e}"), level=_to_level("ERROR"))


def get_variable_value(var_id_or_name, default=None):
    """Get Indigo variable value by ID or name, with default fallback."""
    try:
        return indigo.variables[var_id_or_name].value
    except Exception:
        return default


def is_within_summer_off(today, start_month, start_day, end_month, end_day):
    """Return True if `today` (a date) falls inside the summer shut-off window.

    The window runs from (start_month, start_day) INCLUSIVE up to
    (end_month, end_day) EXCLUSIVE — i.e. heating returns ON on the end date.
    With the defaults (1 Jun -> 30 Sep) the house is off 1 Jun..29 Sep and
    heating is restored on 30 Sep.

    A window whose start falls later in the year than its end (e.g. 1 Nov ->
    1 Mar) is treated as wrapping across the year boundary.
    """
    start = (start_month, start_day)
    end   = (end_month,   end_day)
    cur   = (today.month,  today.day)
    if start <= end:
        return start <= cur < end
    # Wrapped window (start later than end): off if at/after start OR before end
    return cur >= start or cur < end


# Rooms whose reading cannot be used now, with why ("missing" or "stale"), so the
# warning is logged once when a zone goes quiet and once when it comes back, not every
# five minutes. A mutable dict, never rebound, so the plugin host's copy of this module
# keeps it.
_ZONE_STALE_LATCH = {}


# A stale zone whose valve is still heard is logged as INFO, not WARNING (1.35.9, CliveS
# 08-12-2026). The latch then holds this, so the WARNING still comes if the valve goes
# quiet later in the same spell.
_STALE_VALVE_HEARD = "stale, valve heard"


def valve_heard_recently(dev, now=None):
    """True when RAMSES ESP has heard this zone's valve within ZONE_STALE_MINUTES and
    does not call any of its valves silent; False when it has not; None when it cannot
    be told (no trvLastSeen, or one that cannot be read). The Conservatory drops out of
    the controller's 30C9 broadcast for 1 to 8 hours (measured 07-12-2026) while its
    valve goes on sending, and a valve sends its heat demand about every 20 minutes.

    trvLastSeen is RAMSES ESP's local wall time with no offset, the newest packet from
    any valve in the zone; trvStatus is "answering", "silent" or "unknown"."""
    try:
        states = dev.states
        status = states.get("trvStatus")
        raw    = states.get("trvLastSeen")
    except Exception:
        return None
    if status == "silent":
        return False
    if not raw:
        return None
    try:
        seen = dt.strptime(str(raw)[:19], "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return None
    age = _local_text_age_minutes(seen, _now_epoch(now))
    if age < 0:
        return None
    return age <= ZONE_STALE_MINUTES


def _note_zone_reading(room_name, problem, age=None, last_temp=None, log_buffer=None,
                       valve_heard=None):
    """Say once when a zone's temperature can no longer be used, and once when it can
    again (review 07-12-2026, findings 9, 36 and 115: the missing-reading warning was
    not latched, and both warnings said the radiator kept its last setting, which was
    not what happened). problem is "missing", "stale" or None for a good reading.

    A stale reading while the zone's valve is still heard (valve_heard True) is said
    as INFO: the controller has left the zone out of its broadcast, and the valve is
    still working (1.35.9). With the valve quiet too, or its state unknown, it is a
    WARNING, and one comes if the valve goes quiet, or can no longer be checked, after
    the INFO line. A WARNING already given is not followed by an INFO line when the
    valve is heard again."""
    if problem is None:
        if _ZONE_STALE_LATCH.pop(room_name, None):
            _log(f"{room_name}: the zone is reporting again, so the heating uses its "
                 f"temperature again.", log_buffer=log_buffer)
        return
    latched = _ZONE_STALE_LATCH.get(room_name)
    quiet = problem == "stale" and valve_heard is True
    if latched == problem or (quiet and latched == _STALE_VALVE_HEARD):
        return
    _ZONE_STALE_LATCH[room_name] = _STALE_VALVE_HEARD if quiet else problem
    if problem == "missing":
        heard = "the zone gives no temperature reading"
    elif age is None or age == float("inf") or last_temp is None:
        heard = "no temperature has been reported for this zone yet"
    else:
        heard = (f"no temperature has been reported for this zone for {age:.0f} minutes, "
                 f"so its last reading of {last_temp:.1f} degrees is not used")
    if quiet:
        _log(f"{room_name}: {heard}. Its valve is still being heard, so the controller "
             f"has only left the zone out of its broadcast. Until it reports again the "
             f"radiator is set by the room's plan and every rule except the overheat "
             f"one, and the valve holds that setting by its own sensor.",
             log_buffer=log_buffer)
        return
    if problem == "stale" and latched == _STALE_VALVE_HEARD:
        heard += (", and its valve has now gone quiet too" if valve_heard is False
                  else ", and whether its valve is still heard can no longer be told")
    _log(f"{room_name}: {heard}. Until it reports again the radiator is set by the room's "
         f"plan and every rule except the overheat one, and the valve holds that setting "
         f"by its own sensor.", level="WARNING", log_buffer=log_buffer)


# The house's clock. A zone's temperatureSeen / lastSeen text is local wall-clock time
# with no offset, so it is read through this zone, never through UTC (1.18.1).
HOUSE_TZ = ZoneInfo("Europe/London")


def _now_epoch(now=None):
    """Seconds since the epoch for now, or for a given datetime: an aware one as it
    stands, a naive one as house time."""
    if now is None:
        return time.time()
    if now.tzinfo is None:
        return now.replace(tzinfo=HOUSE_TZ).timestamp()
    return now.timestamp()


def _local_text_age_minutes(seen, now_epoch):
    """Age in minutes of a naive house-time reading.

    On 25 October 01:00-01:59 happens twice, so the text means two moments an hour
    apart; both are tried (fold 0 is the BST one, fold 1 the GMT one). A reading
    cannot come from the future, so a negative age is ruled out, and of what is left
    the newer moment is taken - zones report every few minutes, so that is the likely
    one. In spring a text in the missing hour cannot occur, and the two folds simply
    agree on every real one."""
    ages = sorted((now_epoch - seen.replace(tzinfo=HOUSE_TZ, fold=f).timestamp()) / 60.0
                  for f in (0, 1))
    usable = [a for a in ages if a >= 0]
    return usable[0] if usable else ages[-1]


def zone_reading_age_minutes(dev, now=None):
    """Minutes since this zone's temperature was last reported.

    RAMSES ESP 1.17.0 and later keep that moment in temperatureSeenEpoch, seconds
    since the epoch, which the clocks changing cannot confuse (1.18.1); this is used
    whenever it holds a time. Otherwise the local text: temperatureSeen (RAMSES ESP
    1.16.0 on), read as house time through Europe/London. A blank temperatureSeen
    means no temperature has arrived since the device was made, so the reading (RAMSES
    starts a new zone at 0) is not one: infinity, which every caller treats as too old.
    Older versions have no temperatureSeen, and then lastSeen - any report from the
    zone - is the best there is. None when neither can be read: "cannot tell", and
    the caller carries on rather than stopping the heating on a missing state.

    `now` (for tests) is a datetime: aware as it stands, naive as house time."""
    try:
        states = dev.states
        epoch = states.get("temperatureSeenEpoch")
        try:
            epoch = int(float(epoch)) if epoch not in (None, "") else 0
        except (TypeError, ValueError):
            epoch = 0
        if epoch > 0:
            return (_now_epoch(now) - epoch) / 60.0
        if "temperatureSeen" in states:
            raw = states.get("temperatureSeen")
            if not raw:
                return float("inf")
        else:
            raw = states.get("lastSeen")
    except Exception:
        return None
    if not raw:
        return None
    try:
        seen = dt.strptime(str(raw)[:19], "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return None
    return _local_text_age_minutes(seen, _now_epoch(now))


def calculate_temp_offset(outdoor_temp):
    """
    Return temperature offset applied to all room setpoints.
    Graduated reduction based on outdoor temperature:
      > WARM_WEATHER_TRIGGER     -> -WARM_WEATHER_REDUCTION  (-2°C)
      > WARM_WEATHER_TRIGGER_LOW -> -WARM_WEATHER_REDUCTION_LOW (-1°C)
      otherwise                  -> 0.0
    """
    if outdoor_temp is None:
        return 0.0
    if outdoor_temp > WARM_WEATHER_TRIGGER:
        return -WARM_WEATHER_REDUCTION
    if outdoor_temp > WARM_WEATHER_TRIGGER_LOW:
        return -WARM_WEATHER_REDUCTION_LOW
    return 0.0


def _owner_stopped(dev):
    """True when the plugin that owns `dev` is installed but not running, so its states
    are frozen at whatever it last wrote. Anything that cannot be asked gives False."""
    try:
        owner = indigo.server.getPlugin(dev.pluginId)
        return bool(owner.isInstalled() and not owner.isRunning())
    except Exception:
        return False


def _hours_words(hours):
    """"7 hours" or "3 days", as a person says how long something has been quiet."""
    if hours < 48:
        n = max(1, int(round(hours)))
        return "1 hour" if n == 1 else f"{n} hours"
    return f"{hours / 24:.0f} days"


def contact_reading(dev_id, now=None, check_owner=False):
    """How a window or door contact reads now: ("open", None), ("shut", None), or
    ("unknown", why), where `why` finishes a sentence that starts "the sensor".

    One reader for every contact the heating uses (review 07-12-2026, findings 7, 116
    and 149). zigbee2mqtt reports contact False for OPEN. A contact is unknown when
    its device is missing or disabled, when zigbee2mqtt says it is offline, when it
    has not been heard from for more than CONTACT_SILENT_HOURS (its lastSeen, local
    house time), or when it has never given a reading. Until 07-12-2026 a sensor that
    had stopped reporting kept its last reading for ever, so a window left open when
    its sensor's battery died held that room at 8 degrees indefinitely.

    check_owner also counts a contact whose plugin is stopped as unknown. Only the En
    Suite drying run asks for that: a bridge restart would otherwise warn about every
    window in the house. Never raises."""
    try:
        dev = indigo.devices[dev_id]
    except Exception:
        return "unknown", "is missing from Indigo"
    try:
        if getattr(dev, "enabled", True) is False:
            return "unknown", "is disabled"
        if check_owner and _owner_stopped(dev):
            return "unknown", "belongs to a plugin that is stopped"
        states = dev.states
        if str(states.get("availability", "") or "").strip().lower() == "offline":
            return "unknown", "is offline"
        online = states.get("online")
        if online is not None and str(online).strip().lower() in ("false", "0", "offline"):
            return "unknown", "is offline"
        seen = str(states.get("lastSeen", "") or "").strip()
        if seen:
            try:
                when = dt.strptime(seen[:19], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                when = None
            if when is not None:
                hours = _local_text_age_minutes(when, _now_epoch(now)) / 60.0
                if hours > CONTACT_SILENT_HOURS:
                    return "unknown", f"has not reported for {_hours_words(hours)}"
        contact = states.get("contact")
        if contact is not None:
            text = str(contact).strip().lower()
            if text in ("false", "0", "open"):
                return "open", None
            if text in ("true", "1", "closed"):
                return "shut", None
            return "unknown", "gives a reading the heating does not recognise"
        ui = str(states.get("onOffState.ui", "") or "").strip().lower()
        if ui == "open":
            return "open", None
        if ui == "closed":
            return "shut", None
        return "unknown", "has never said whether it is open"
    except Exception:
        return "unknown", "could not be read"


def _contact_is_open(dev_id, now=None):
    """True only when the contact positively reads open. An unknown contact is not open:
    the room keeps its heating, and process_room_temperature says so once."""
    return contact_reading(dev_id, now)[0] == "open"


# {(room, contact id): True} for each contact a room is treating as unknown, so the
# warning is given once and the return once. A mutable dict, never rebound.
_CONTACT_UNKNOWN_ANNOUNCED = {}


def _contact_label(dev_id):
    """The contact's name as the startup check gives it."""
    for watched_id, label in WATCHED_CONTACTS:
        if watched_id == dev_id:
            return label
    return f"contact {dev_id}"


def _contact_subject(room_name, dev_id):
    """"its window" for a room's own contact, "the Conservatory left window" for one it
    shares with another room, from the contact's name."""
    label = _contact_label(dev_id)
    if label.startswith(room_name + " "):
        return "its " + label[len(room_name) + 1:]
    return "the " + label


def _note_unknown_contacts(room_name, watched, unknown, log_buffer=None):
    """Warn once for each contact this room has to treat as unknown, and say once when it
    reports again. `watched` is every contact read for the room; `unknown` is (contact
    id, why) for those that could not be trusted."""
    unknown_ids = set()
    for dev_id, why in unknown:
        unknown_ids.add(dev_id)
        if _CONTACT_UNKNOWN_ANNOUNCED.get((room_name, dev_id)):
            continue
        _CONTACT_UNKNOWN_ANNOUNCED[(room_name, dev_id)] = True
        if dev_id == DEV_SLIDE_DOOR_ID:
            then = ("the room is neither held at 12 degrees for a shut door nor boosted "
                    "for an open one: it follows its plan")
        else:
            kind = _contact_label(dev_id).split()[-1]
            then = (f"the heating treats the {kind} as shut, so an open {kind} would not "
                    f"turn the radiator down")
        _log(f"{room_name}: {_contact_subject(room_name, dev_id)} sensor {why}. Until it "
             f"reports again {then}.", level="WARNING", log_buffer=log_buffer)
    for dev_id in watched:
        if dev_id not in unknown_ids and _CONTACT_UNKNOWN_ANNOUNCED.pop((room_name, dev_id), None):
            _log(f"{room_name}: {_contact_subject(room_name, dev_id)} sensor is reporting "
                 f"again.", log_buffer=log_buffer)


# ---------------------------------------------------------------------------
# EN SUITE UNDERFLOOR HEATING (1.21.0)
# ---------------------------------------------------------------------------
# The Heatit TF021 thermostat is powered through a Z-Wave switch. Until 1.21.0 the
# plugin turned the floor on and off with that switch, which also cut the thermostat's
# power, so it answered nothing while the floor was off ("no ack" for a week) and the
# 6am "heat to 14" was sent before it had started up. CliveS, 09-10-2026: the switch
# was "a belt and braces fix originally" - control it through the thermostat. Proven
# live that morning: Off, Heat and a setpoint each confirmed with no error.
# So: ON = power on, mode Heat, setpoint FLOOR_HEAT_ON_TEMP. OFF = mode Off. The switch
# is never turned off; with it off the thermostat has no power, so the floor is off.
#
# 1.31.0 made the start hour and the temperature settings and moved them to 4am and 20;
# 1.31.1 (CliveS, the same afternoon, 25-11-2026) put the defaults back to 6am and 14:
# "I do not need the floor being changed from what it is at present, it is only to take
# off the chill from the tiles". MEASURED that day from the En Suite Floor Heating Switch
# (Fibaro FGS223, 22 readings on 24 and 25-11-2026): the mat draws 173 to 182 W, and a
# 6am to 10am morning uses 0.4 to 0.6 kWh (ten days, 16 to 25-11). At 180 W it cannot
# warm the room, only the tiles, so an earlier start or a higher setting buys nothing.
# The settings stay for anyone whose floor is different.
FLOOR_HEAT_ON_TEMP     = 14.0
FLOOR_HEAT_MIN_TEMP    = 5.0
FLOOR_HEAT_MAX_TEMP    = 27.0
EN_SUITE_FLOOR_START_HOUR = 6    # 6 = with the morning schedule, no early start
EN_SUITE_MORNING_START_HOUR = 6
FLOOR_OFF_RESEND_SECS  = 600    # an Off the thermostat has not confirmed is resent this often
FLOOR_OFF_MAX_TRIES    = 6      # floor_off_retry gives up after this many sends (an hour)
# off_wanted: the reason of the last Off the plugin asked for, kept until the thermostat
# reports Off (review 07-12-2026, finding 46), so the heating cycle can send it again.
_FLOOR = {"off_sent_at": 0.0, "on_temp": FLOOR_HEAT_ON_TEMP,
          "start_hour": EN_SUITE_FLOOR_START_HOUR, "off_wanted": None, "off_tries": 0}


def coerce_floor_temp(value):
    """The floor setting as a whole number of degrees between FLOOR_HEAT_MIN_TEMP and
    FLOOR_HEAT_MAX_TEMP (Indigo's setHeatSetpoint takes whole degrees here). Blank or
    not a number gives the default."""
    try:
        temp = float(round(float(str(value).strip())))
    except (TypeError, ValueError):
        return FLOOR_HEAT_ON_TEMP
    return max(FLOOR_HEAT_MIN_TEMP, min(temp, FLOOR_HEAT_MAX_TEMP))


def set_floor_heat_temp(value):
    _FLOOR["on_temp"] = coerce_floor_temp(value)
    return _FLOOR["on_temp"]


def floor_heat_temp():
    return _FLOOR["on_temp"]


def coerce_floor_start_hour(value):
    """The hour the floor starts, 0 to 6. 6 means with the morning schedule. Blank or
    not a number gives the default."""
    try:
        hour = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return EN_SUITE_FLOOR_START_HOUR
    return max(0, min(hour, EN_SUITE_MORNING_START_HOUR))


def set_floor_start_hour(value):
    _FLOOR["start_hour"] = coerce_floor_start_hour(value)
    return _FLOOR["start_hour"]


def floor_start_hour():
    return _FLOOR["start_hour"]


def _floor_devices():
    """(power switch, thermostat), or None for either one Indigo does not have."""
    out = []
    for dev_id in (DEV_EN_SUITE_FLOOR_HEAT_ID, DEV_EN_SUITE_FLOOR_THERMOSTAT_ID):
        try:
            out.append(indigo.devices[dev_id])
        except Exception:
            out.append(None)
    return tuple(out)


def floor_heat_is_heating(thermostat):
    """True only when the thermostat REPORTS heat mode at the morning temperature.
    A missing state is never a match, so an unconfirmed command is sent again."""
    if thermostat is None:
        return False
    states = thermostat.states
    if states.get("hvacOperationModeIsHeat") is not True:
        return False
    try:
        return abs(float(states.get("setpointHeat")) - floor_heat_temp()) <= TEMP_CHANGE_TOLERANCE
    except (TypeError, ValueError):
        return False


def floor_heat_on(log_buffer=None):
    """Turn the En Suite floor on: power the thermostat if it is not, then Heat at
    floor_heat_temp(). A thermostat that has just been powered is not sent anything
    yet - it takes about 25 seconds to start (measured 09-10-2026) and would lose the
    command; the next heating check, within five minutes, finds it not heating and
    sends it. Returns True when the commands were sent."""
    switch, thermostat = _floor_devices()
    if thermostat is None:
        _log("En Suite: the floor heating thermostat is missing from Indigo, so the floor "
             "cannot be turned on", level="WARNING", log_buffer=log_buffer)
        return False
    if switch is not None and switch.states.get("onOffState") is not True:
        indigo.device.turnOn(switch)
        _log("En Suite: the floor heating thermostat had no power, so it has been switched "
             "on. It will be set to heat at the next check.", log_buffer=log_buffer)
        return False
    _FLOOR["off_wanted"] = None   # the plugin wants the floor on now
    _FLOOR["off_tries"]  = 0
    if floor_heat_is_heating(thermostat):
        return True
    indigo.thermostat.setHvacMode(thermostat, value=indigo.kHvacMode.Heat)
    indigo.thermostat.setHeatSetpoint(thermostat, value=floor_heat_temp())
    _FLOOR["off_sent_at"] = 0.0
    _log(f"En Suite: floor heating on (thermostat set to heat to {floor_heat_temp():.0f} "
         f"degrees)", log_buffer=log_buffer)
    return True


def floor_heat_off(reason="", log_buffer=None, now=None):
    """Turn the En Suite floor off through its thermostat (mode Off). Leaves the power
    switch alone. Nothing is sent while the thermostat reports Off already, or has no
    power; an Off it has not confirmed is resent at most every FLOOR_OFF_RESEND_SECS,
    so a 30-second caller cannot flood the Z-Wave network. Returns True when sent.

    The Off is remembered until the thermostat reports it (review 07-12-2026, finding
    46): most callers ask once, at 10am or when Away starts, and the heating cycle sends
    it again through floor_off_retry() if it was lost."""
    if _FLOOR["off_wanted"] is None:
        _FLOOR["off_tries"] = 0
    _FLOOR["off_wanted"] = reason or "the plugin turned it off"
    return _send_floor_off(reason, log_buffer, now)


def _send_floor_off(reason, log_buffer, now):
    """floor_heat_off's sending half. Forgets the wanted Off once the floor is off."""
    switch, thermostat = _floor_devices()
    if thermostat is None:
        _FLOOR["off_wanted"] = None
        return False
    if switch is not None and switch.states.get("onOffState") is False:
        _FLOOR["off_wanted"] = None
        return False   # no power, so the floor is already off
    if thermostat.states.get("hvacOperationModeIsOff") is True:
        _FLOOR["off_wanted"] = None
        return False
    now = time.time() if now is None else now
    if now - _FLOOR["off_sent_at"] < FLOOR_OFF_RESEND_SECS:
        return False
    indigo.thermostat.setHvacMode(thermostat, value=indigo.kHvacMode.Off)
    _FLOOR["off_sent_at"] = now
    why = f" ({reason})" if reason else ""
    _log(f"En Suite: floor heating off{why}", log_buffer=log_buffer)
    return True


def floor_off_retry(log_buffer=None, now=None):
    """Send again an Off the thermostat has not yet reported, once a heating cycle at
    most and no more often than every FLOOR_OFF_RESEND_SECS (review 07-12-2026, finding
    46). Before this the 10am Off, the Off when Away starts and the Off at the end of the
    early start were each sent once, so a lost one left the floor heating until the next
    morning. Gives up after FLOOR_OFF_MAX_TRIES sends and says so once, so a thermostat
    that never reports its mode is not sent an Off every ten minutes for ever. Returns
    True when an Off was sent."""
    reason = _FLOOR["off_wanted"]
    if reason is None:
        return False
    if _FLOOR["off_tries"] >= FLOOR_OFF_MAX_TRIES:
        _FLOOR["off_wanted"] = None
        _FLOOR["off_tries"]  = 0
        _log(f"En Suite: the floor heating thermostat has still not reported Off after "
             f"{FLOOR_OFF_MAX_TRIES} tries, so the floor may still be heating. Check the "
             f"thermostat. Nothing more is sent until the floor is next turned on or off.",
             level="WARNING", log_buffer=log_buffer)
        return False
    sent = _send_floor_off(f"{reason}, sent again because the thermostat has not "
                           f"reported Off", log_buffer, now)
    if sent:
        _FLOOR["off_tries"] += 1
    return sent


# ---------------------------------------------------------------------------
# OVERHEAT DETECTION
# ---------------------------------------------------------------------------

def _is_epoch(value):
    """True for an int or float that is not a bool: a moment that was recorded."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _held_secs(room_data, now):
    """How long the radiator has been turned down in this hold, by the clock; 0 when it
    is not held. A start in the future (the clock was put back) counts as just now."""
    since = room_data.get("off_since")
    if not _is_epoch(since):
        return 0.0
    return max(0.0, now - since)


def _hold_starts(room_data, now):
    """The radiator is turned down from this reading on, unless a hold is already timed."""
    since = room_data.get("off_since")
    if not _is_epoch(since) or since > now:
        room_data["off_since"] = now


def _cut_setting(target_temp, backoff=OVERHEAT_BACKOFF):
    """The setting an overheat hold turns the radiator down to, or None when that would
    not be below the target (review 07-12-2026, finding 43). Every cut was max(12, target
    less the backoff), so a target under 12 - a plan of 12 less the warm-weather offset -
    was 'cut' up to 12 and held there, with Away and the mild-weather cut-off skipped,
    until the plan rose."""
    lowered = max(OVERHEAT_MIN_SETPOINT, target_temp - backoff)
    return lowered if lowered < target_temp else None


def over_with_nothing_lower(current_temp, target_temp, room_name):
    """True when a room is over a target that is already as low as an overheat hold goes
    (OVERHEAT_MIN_SETPOINT), by the trigger of the room's own rule. There is nothing lower
    to set, so nothing is held (finding 43), but the room is still over its target: it is
    reported to the overheat monitor and labelled so in the radiator log (audit of batch
    A2, L1), and every other rule still applies to its setting."""
    for value in (current_temp, target_temp):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
    gentle  = room_name in GENTLE_OVERHEAT_ROOMS
    backoff = GENTLE_BACKOFF if gentle else OVERHEAT_BACKOFF
    trigger = GENTLE_TRIGGER if gentle else OVERHEAT_TRIGGER_THRESHOLD
    return (_cut_setting(target_temp, backoff) is None
            and current_temp - target_temp > trigger)


def _note_reading(room_data, current_temp, now, run_interval_mins):
    """Keep the readings the rate of rise is worked out from: [time, temperature] pairs at
    least RATE_SPACING of a heating interval apart, the last three. A reading closer than
    that to the one before (an extra cycle a door asked for) is not kept. A list saved by
    an earlier version holds bare temperatures with no times, and is dropped."""
    kept = [pair for pair in (room_data.get("temp_history") or [])
            if isinstance(pair, (list, tuple)) and len(pair) == 2
            and _is_epoch(pair[0]) and _is_epoch(pair[1])]
    try:
        spacing = RATE_SPACING * max(1.0, float(run_interval_mins)) * 60
    except (TypeError, ValueError):
        spacing = RATE_SPACING * 5 * 60
    if kept and now < kept[-1][0]:
        kept = []                    # the clock was put back: measure again from here
    if not kept or now - kept[-1][0] >= spacing:
        kept.append([now, current_temp])
    room_data["temp_history"] = kept[-3:]
    return room_data["temp_history"]


def _rise_rate(kept):
    """Degrees per 15 minutes between the first and last kept readings; 0 with fewer
    than two."""
    if len(kept) < 2:
        return 0.0
    secs = kept[-1][0] - kept[0][0]
    if secs <= 0:
        return 0.0
    return (kept[-1][1] - kept[0][1]) / secs * 900.0


def _passive_warmth(overheat_monitor, room_name, now):
    """True when the room's radiator has been turned down for OVERHEAT_PASSIVE_MINUTES,
    by the clock. Before 07-12-2026 it was the third check of the hold, and three checks a
    door asked for in two minutes were enough."""
    try:
        room_data = overheat_monitor.history.get(room_name) or {}
    except Exception:
        return False
    return _held_secs(room_data, now) >= OVERHEAT_PASSIVE_MINUTES * 60


def _release_overheat_hold(overheat_monitor, room_name, current_temp, now=None):
    """Forget a coast or overheat hold left by the earlier target, so a timed boost
    starts clean and nothing stale is carried past it. Never raises.

    current_temp None means the zone has no reading to trust (review 07-12-2026, finding
    9): the gentle rule's hold goes too, and no reading is kept, so the rule starts
    afresh when the zone reports again rather than acting on a cut made before. The
    gentle rule's wait starts again too (finding 41), so after a boost a trial room waits
    its full 30 minutes."""
    if now is None:
        now = time.time()
    try:
        overheat_monitor.initialize_room(room_name)
        room_data = overheat_monitor.history[room_name]
        room_data["is_coasting"]        = False
        room_data["off_since"]          = None
        room_data["consecutive_cycles"] = 0
        room_data["temp_history"]       = [] if current_temp is None else [[now, current_temp]]
        room_data["gentle_active"]      = False
        room_data["gentle_over_since"]  = None
    except Exception:
        pass


def _gentle_overheat(current_temp, target_temp, room_data, now):
    """The gentle rule (see GENTLE_OVERHEAT_ROOMS). Same return as check_overheating.

    The setting is lowered GENTLE_SUSTAIN_MINUTES after the first reading over the line,
    by the clock (review 07-12-2026, findings 5, 129 and 42). Counted in heating checks,
    the sixth check came 25 minutes after the first, and each extra check a door or a
    boost asked for counted as five minutes."""
    amount = current_temp - target_temp
    # Nothing of the standard rule's state may linger and act if the room leaves the trial.
    room_data["is_coasting"]  = False
    room_data["temp_history"] = [[now, current_temp]]
    lowered = _cut_setting(target_temp, GENTLE_BACKOFF)
    if room_data.get("gentle_active"):
        if amount <= GENTLE_RELEASE or lowered is None:
            room_data["gentle_active"]     = False
            room_data["gentle_over_since"] = None
            room_data["off_since"]         = None
            return False, target_temp, 0.0
        _hold_starts(room_data, now)
        return True, lowered, amount
    if amount > GENTLE_TRIGGER:
        # gentle_over_since is saved with the history and counts time the plugin was
        # stopped, so a room over its line before a restart and still over after it is
        # lowered at the first check (audit of batch A2, N4). Left as it is on purpose:
        # the cut is 1 degree and is released within GENTLE_RELEASE of the target.
        since = room_data.get("gentle_over_since")
        if not _is_epoch(since) or since > now:
            room_data["gentle_over_since"] = since = now
        if lowered is not None and now - since >= GENTLE_SUSTAIN_MINUTES * 60:
            room_data["gentle_active"] = True
            room_data["off_since"]     = now
            return True, lowered, amount
    else:
        room_data["gentle_over_since"] = None
    room_data["off_since"] = None
    return False, target_temp, 0.0


def check_overheating(current_temp, target_temp, room_name,
                      overheat_monitor, run_interval_mins=5, now=None):
    """
    Three-tier overheat detection system.

    Tier 0 — Coast closure: close valve before reaching target while rising
    Tier 1 — Predictive:    close valve if rate of rise is too fast
    Tier 2 — Trigger:       close valve if already above threshold
    Tier 3 — Recovery:      reopen valve only after min time + floor temp met

    `now` is the moment the reading is judged at, seconds since the epoch: the start of
    its heating cycle, or the clock when None. Every wait is measured by it, never by
    counting checks. It is never reached during a boost: boost_wins() decides first.

    A hold never raises the setting (finding 43): when the cut would not be below the
    target, there is nothing to hold and the room follows its other rules.

    Returns: (is_overheating: bool, adjusted_setpoint: float, overheat_amount: float)
    """
    if now is None:
        now = time.time()
    overheat_amount = current_temp - target_temp
    cut             = _cut_setting(target_temp)

    # Excluded rooms: simple stateless threshold check only (no timers/alerts)
    if room_name in OVERHEAT_EXCLUDED_ROOMS:
        if overheat_amount > OVERHEAT_TRIGGER_THRESHOLD and cut is not None:
            return True, cut, overheat_amount
        return False, target_temp, 0.0

    try:
        overheat_monitor.initialize_room(room_name)
        room_data = overheat_monitor.history[room_name]
    except Exception:
        # Fallback if monitor unavailable
        if overheat_amount > OVERHEAT_TRIGGER_THRESHOLD and cut is not None:
            return True, cut, overheat_amount
        return False, target_temp, 0.0

    if room_name in GENTLE_OVERHEAT_ROOMS:
        return _gentle_overheat(current_temp, target_temp, room_data, now)

    # The rate of rise, degrees per 15 minutes by the clock.
    temp_rise_rate = _rise_rate(_note_reading(room_data, current_temp, now, run_interval_mins))

    if cut is None:
        room_data["is_coasting"] = False
        room_data["off_since"]   = None
        return False, target_temp, 0.0

    # A hold is running only while off_since holds its start. The monitor also counts a
    # room over a target with nothing lower to set (audit of batch A2, L1), and nothing is
    # held then: that count must not carry a hold into a higher target.
    was_overheating   = (room_data.get("consecutive_cycles", 0) > 0
                         and _is_epoch(room_data.get("off_since")))
    rate_threshold    = ROOM_SPECIFIC_RATE_THRESHOLDS.get(room_name, OVERHEAT_RATE_THRESHOLD)
    coast_margin      = ROOM_COAST_MARGINS.get(room_name, OVERHEAT_COAST_MARGIN)
    min_off_secs      = OVERHEAT_MIN_OFF_MINUTES * 60

    # TIER 0: Coast closure
    if temp_rise_rate > 0 and overheat_amount > -coast_margin:
        room_data["is_coasting"] = True
        _hold_starts(room_data, now)
        return True, cut, overheat_amount

    # Coast complete: room stopped rising
    # Only release if room has also dropped back near target — if it is still
    # significantly above the trigger threshold, fall through to Tier 2 rather
    # than blindly opening the valve just because the rate of rise has stopped.
    #
    # The valve stays closed for OVERHEAT_MIN_OFF_MINUTES unless the room has fallen
    # OVERHEAT_SANITY_FLOOR below target (1.25.0, review finding 6). It used to reopen as
    # soon as the rise stopped, after a single five-minute cycle.
    if room_data.get("is_coasting", False) and temp_rise_rate <= 0:
        if overheat_amount <= OVERHEAT_TRIGGER_THRESHOLD:
            if (_held_secs(room_data, now) >= min_off_secs
                    or overheat_amount < -OVERHEAT_SANITY_FLOOR):
                room_data["is_coasting"] = False
                room_data["off_since"]   = None
                return False, target_temp, 0.0
            _hold_starts(room_data, now)
            return True, cut, overheat_amount
        room_data["is_coasting"] = False
        room_data["off_since"]   = None
        # Still above threshold — fall through to Tier 2

    room_data["is_coasting"] = False

    # TIER 1: Predictive closure
    if temp_rise_rate > rate_threshold and overheat_amount > -OVERHEAT_PREDICTIVE_MARGIN:
        _hold_starts(room_data, now)
        return True, cut, overheat_amount

    # TIER 2 / TIER 3: Threshold and recovery
    if was_overheating:
        # Sanity gate: release immediately if the room has cooled WELL below target. It
        # used the same 0.3 degC as the minimum-time branch below, so that branch could
        # never be reached and the 45 minutes never applied (1.25.0, review finding 6).
        if overheat_amount < -OVERHEAT_SANITY_FLOOR:
            room_data["off_since"]          = None
            room_data["consecutive_cycles"] = 0
            return False, target_temp, 0.0

        min_time_elapsed = _held_secs(room_data, now) >= min_off_secs
        cooled_to_floor  = overheat_amount < -OVERHEAT_REOPEN_FLOOR
        _hold_starts(room_data, now)

        if min_time_elapsed and cooled_to_floor:
            room_data["off_since"] = None
            return False, target_temp, 0.0
        return True, cut, overheat_amount

    if overheat_amount > OVERHEAT_TRIGGER_THRESHOLD:
        room_data["off_since"] = now
        return True, cut, overheat_amount

    room_data["off_since"]   = None
    room_data["is_coasting"] = False
    return False, target_temp, 0.0


# ---------------------------------------------------------------------------
# LOGGING HELPERS
# ---------------------------------------------------------------------------

def get_log_message(message_code, room_name, current_setpoint, new_temp,
                    dev_temp=None, scheduled_temp=None, overheat_amount=None):
    """Generate a fixed-width tabular log line for a room update."""
    if message_code in (16, 17) and overheat_amount is not None:
        temp_diff = overheat_amount
    elif dev_temp is not None and scheduled_temp is not None:
        temp_diff = dev_temp - scheduled_temp
    else:
        temp_diff = 0.0

    current_str  = f"{dev_temp:.1f}degC"    if dev_temp       is not None else "N/A"
    schedule_str = f"{scheduled_temp:.1f}degC" if scheduled_temp is not None else "N/A"
    newset_str   = f"{new_temp:.1f}degC"

    action_map = {
        1:  "Window open        (valve closed)",
        2:  "Windows open       (valve closed)",
        3:  "Door open          (valve closed)",
        4:  "Door+Window open   (valve closed)",
        5:  "Door closed        (reduced 12degC)",
        6:  "Fixed at target",
        7:  f"Outdoor >{OUTDOOR_TEMP_TRIGGER}degC        (valve closed)",
        8:  ("Away mode active   (En Suite 16degC)" if room_name == "En Suite"
             else "Away mode active"),
        9:  f"Reduced   {abs(current_setpoint - new_temp):>5.1f}degC",
        10: f"Increase  {abs(new_temp):>5.1f}degC  (valve opened)",
        11: f"Heating   {temp_diff:>+5.1f}degC  (valve opened)",
        12: "Boost active",
        13: "Both out mode",
        14: "Radiator off",
        15: "Freeze protection",
        16: f"Above target {temp_diff:>+5.1f}degC  (nothing lower to set)",
        17: _overheat_action(overheat_amount),
        18: "Capped at max temp",
        23: f"Above Target {overheat_amount:>+5.1f}degC  (solar gain)" if overheat_amount is not None else "Above Target   (solar gain)",
        19: "Window/door closed  (valve restored)",
        20: "Window open        (valve reduced)",
        21: "Door open          (valve reduced)",
        22: f"En Suite morning   ({EN_SUITE_MORNING_TEMP:.0f}degC)",
        25: "En Suite drying    (radiator only)",
    }

    action = action_map.get(message_code, "Status update")
    return f"{room_name.ljust(18)} {current_str.rjust(9)} {schedule_str.rjust(9)} {newset_str.rjust(9)}  {action}"


def _overheat_action(overheat_amount):
    """The action column for message 17. A room turned down while still below its target
    (the coast and predictive tiers) is not overheating, and is not called so (review
    07-12-2026, finding 40)."""
    if overheat_amount is None:
        return "Overheat (valve closed)"
    if overheat_amount <= 0:
        return f"Early cut {overheat_amount:>+5.1f}degC  (still warming)"
    return f"Overheat  {overheat_amount:>+5.1f}degC  (valve closed)"


def _overheat_reason(t, overheat_amount):
    """The reason for message 17, with the amount signed by the format, never by a
    literal '+' (finding 40: a room 0.4 below target read 'Overheat +-0.4degC')."""
    if overheat_amount is not None and overheat_amount > 0:
        return f"Reduced to {t} - Overheat {overheat_amount:+.1f}degC above target"
    if overheat_amount is not None and overheat_amount < 0:
        return (f"Reduced to {t} - Still warming, turned down early "
                f"{-overheat_amount:.1f}degC below target")
    return f"Reduced to {t} - Overheat prevention"


def get_reason_line(message_code, new_temp, overheat_amount=None):
    """Generate a short human-readable reason string for change log entries."""
    t = f"{int(new_temp)}degC" if new_temp == int(new_temp) else f"{new_temp:.1f}degC"

    reason_map = {
        1:  f"Set to {t} - Window opened",
        2:  f"Set to {t} - Both windows opened",
        3:  f"Set to {t} - Door opened",
        4:  f"Set to {t} - Door and window opened",
        5:  f"Reduced to {t} - Slide door closed",
        7:  f"Set to {t} - Outdoor temperature above {OUTDOOR_TEMP_TRIGGER}degC",
        8:  f"Reduced to {t} - Away mode active",
        9:  f"Reduced to {t} - Schedule step down",
        11: f"Raised to {t} - Schedule step up",
        12: f"Raised to {t} - Boost mode active",
        13: f"Reduced to {t} - Both out mode active",
        14: f"Set to {t} - Radiator turned off",
        15: f"Set to {t} - Freeze protection active",
        16: (f"Set to {t} - {overheat_amount:.1f}degC above target, nothing lower to set"
             if overheat_amount is not None else
             f"Set to {t} - Above target, nothing lower to set"),
        17: _overheat_reason(t, overheat_amount),
        23: (f"Above target {t} - Solar/passive gain ({overheat_amount:+.1f}degC)"
             if overheat_amount else f"Above target {t} - Passive warmth"),
        18: f"Capped at {t} - Maximum temperature limit reached",
        19: f"Restored to {t} - Window/door closed",
        20: f"Reduced to {t} - Window opened",
        21: f"Reduced to {t} - Door opened",
        22: f"Set to {t} - En Suite morning schedule active",
        25: f"Set to {t} - En Suite drying run",
    }
    return "  " + reason_map.get(message_code, f"Set to {t}")


# ---------------------------------------------------------------------------
# SETPOINT UPDATE
# ---------------------------------------------------------------------------

def _report_refusal(dev, log_buffer=None):
    """Say once that settings are not reaching Evohome, with RAMSES ESP's reason. Every
    path that sends a setting reports a refusal here, so one outage gives one warning and
    one recovery line (review 07-12-2026, findings 32 and 119: the hold after Cancel
    Timed Boost used to retry in silence)."""
    reason = last_refusal(dev) or "RAMSES ESP could not send it"
    try:
        key = _REFUSAL_KEYS.get(int(dev.id)) or reason
        (_REFUSAL_ANNOUNCED.get("await") or {}).pop(int(dev.id), None)
    except (TypeError, ValueError, AttributeError):
        key = reason
    if _REFUSAL_ANNOUNCED.get("reason") != key:
        _REFUSAL_ANNOUNCED["reason"] = key
        _log(f"Radiator settings are not reaching Evohome: {reason}. Each room is "
             f"tried again every cycle.", level="WARNING", log_buffer=log_buffer)


def _check_recovery(dev, log_buffer=None):
    """An outage is over when the controller has taken a command, not when RAMSES ESP
    has merely accepted one to send. Checked every cycle for every room."""
    if _REFUSAL_ANNOUNCED.get("await") and _recovery_confirmed(dev):
        _REFUSAL_ANNOUNCED.clear()
        _log("Radiator settings are reaching Evohome again.", log_buffer=log_buffer)


def update_radiator_setpoint(dev_radiator, new_temp, message, room_name,
                              last_setpoints, last_messages,
                              log_buffer, changes_buffer,
                              dev_temp=None, scheduled_temp=None,
                              overheat_amount=None, force_log=False,
                              event_log_dump=True):
    """
    Send new setpoint to RAMSES ESP thermostat and log if changed.

    force_log=True  -> always write the room log line (hourly full dump)
    force_log=False -> only write if setpoint calculation changed

    event_log_dump=False -> the hourly full dump still reaches log_buffer, and so
    the plugin's own daily log file, but is NOT echoed into the shared Indigo
    event log. Twelve room lines an hour is 288 lines a day of routine narration
    in a log the whole estate reads. Defaults True so any caller that does not
    pass it keeps the previous behaviour. Error lines are unaffected - they never
    set file_only and always reach the event log.

    Uses last_setpoints cache (not RAMSES device state) for change detection,
    because RAMSES does not always update setpointHeat promptly after a W 2349.
    """
    try:
        if dev_radiator is None:
            _log(f"Error: device is None for {room_name}", level="ERROR", log_buffer=log_buffer)
            return

        # Read current device setpoint for W 2349 decision
        # When the RAMSES state is unavailable we use the local cache instead of
        # 0.0 — otherwise abs(0 - 12) > tolerance always fires a redundant W 2349.
        setpoint_str       = dev_radiator.states.get("setpointHeat", "0")
        setpoint_available = setpoint_str not in (None, "null", "None", "", "unavailable", "unknown")
        if setpoint_available:
            setpoint_before = float(setpoint_str)
        else:
            cached = last_setpoints.get(room_name)
            setpoint_before = float(cached) if cached is not None else 0.0

        new_temp = float(new_temp)

        # Send when the setpoint changed, the zone is not in the override kind we
        # want, or a timed override is close to running out. If the RAMSES setpoint
        # state is unavailable we still send, so the TRV reflects our target.
        # (RAMSES_ESP v1.2.8 renamed zone_mode -> zoneMode.)
        refresh = needs_override_refresh(dev_radiator)
        changed = abs(setpoint_before - new_temp) > TEMP_CHANGE_TOLERANCE
        # A setting the controller keeps inside the zone's own limit is as near as it will
        # go, so sending it again every cycle changes nothing (B2, S1). It is still renewed
        # when due, so a limit lifted later shows within the hour.
        if changed and _clamped_at(dev_radiator, new_temp, setpoint_before):
            changed = False
        if changed or refresh or not setpoint_available:
            if not send_setpoint(dev_radiator, new_temp):
                # Not sent: say so once, keep the cache as it was, and let the next cycle
                # try again; logging "set to" here would claim a change that never left
                # (1.25.0, review finding 3).
                _report_refusal(dev_radiator, log_buffer)
                return
            _note_accepted_after_refusal(dev_radiator, new_temp)

        _check_recovery(dev_radiator, log_buffer)

        # Change detection uses our own cache (not RAMSES device state)
        last_calc      = last_setpoints.get(room_name)
        script_changed = (last_calc is None) or (abs(last_calc - new_temp) > TEMP_CHANGE_TOLERANCE)
        last_setpoints[room_name] = new_temp
        last_messages[room_name]  = message

        # Changes log: every actual calculation change
        if script_changed and changes_buffer is not None:
            reason   = get_reason_line(message, new_temp, overheat_amount).strip()
            before_s = f"{setpoint_before:.1f}" if setpoint_before else "??"
            changes_buffer.append(
                f"[{dt.now().strftime('%H:%M:%S.%f')[:-3]}] {room_name:<20s}  "
                f"{before_s} -> {new_temp:.1f}  {reason}"
            )

        # Event log / log_buffer: hourly full dump or ALERT_LOG_MESSAGES events
        # file_only=True for per-change events (not hourly) — keeps file logs intact
        # but suppresses routine solar gain / overheat status lines from event log
        if force_log or (script_changed and message in ALERT_LOG_MESSAGES):
            log_line = get_log_message(
                message, room_name, setpoint_before, new_temp,
                dev_temp, scheduled_temp, overheat_amount
            )
            # The hourly dump reaches the event log only when the caller still
            # wants it there; the daily file gets the line either way, because
            # file_only gates indigo.server.log alone and never log_buffer.
            _log(log_line, log_buffer=log_buffer,
                 file_only=(not (force_log and event_log_dump)))
            if not force_log:
                _log(get_reason_line(message, new_temp, overheat_amount),
                     log_buffer=log_buffer, file_only=True)

    except Exception as e:
        _log(f"Error updating {room_name}: {e}", level="ERROR", log_buffer=log_buffer)


# ---------------------------------------------------------------------------
# SPECIAL ROOM RULES
# ---------------------------------------------------------------------------

def _slide_door_open():
    """True only when the Conservatory sliding door positively reads open. An unknown
    reading is not open, so a faulty contact never boosts the room."""
    return contact_reading(DEV_SLIDE_DOOR_ID)[0] == "open"


def conservatory_special_rules(temp, msg, windows_open, doors_open,
                                window_count, door_count, outdoor_temp, hour,
                                store=None):
    """
    Conservatory: with the sliding door shut the room is held at 12 degrees.

    Only a positive "shut" reading counts (review 07-12-2026, finding 149). A missing
    contact state used to read as shut here, while the hand-hold rule read the same
    state as not shut, so the two rules disagreed about one door. With the door's
    sensor unknown the room follows its plan, and process_room_temperature says so.
    """
    if _slide_door_reads_shut():
        temp = CONSERVATORY_DOOR_SHUT_TEMP
        msg  = 5
    return temp, msg


def dining_room_special_rules(temp, msg, windows_open, doors_open,
                               window_count, door_count, outdoor_temp, hour,
                               store=None):
    """
    Dining room: garden window/door open reduces to 16°C rather than closing valve.
    Uses message 20/21 (reduced) not 1/3 (closed).
    """
    if windows_open:
        return 16, 20
    if doors_open:
        return 16, 21
    return temp, msg


def en_suite_special_rules(temp, msg, windows_open, doors_open,
                            window_count, door_count, outdoor_temp, hour,
                            store=None):
    """
    En Suite morning schedule: hold EN_SUITE_MORNING_TEMP from 06:00 to 09:59 if:
      - en_suite_morning_active flag is set in store
      - window is closed (contact state True)

    Cancellation reasons (set in store["en_suite_morning_cancelled_reason"]):
      - "window_open"   — window opened during the morning slot
      - "warm_outdoor"  — retired in 1.20.0; may still be in a saved state file from
                          before, and means nothing now
      - "10am_expired"  — normal end-of-window auto-cancel

    Returns (temp, msg). If window is open during active morning, returns
    unchanged so the standard windows_open branch in process_room_temperature
    closes the valve and turns off floor heating via floor_heat_device.
    """
    if store is None:
        return temp, msg

    # Drying run wins over everything else this room's rules decide. plugin.py's
    # _check_en_suite_drying owns start and stop - it ticks every 30 s, so it ends
    # the run on an opened window far sooner than this 5-minute cycle could, and it
    # is the only path that runs at all during the summer shut-off. This branch only
    # reports the target while the run is live. The window is re-checked here so a
    # window opened between ticks closes the valve on THIS cycle instead of holding
    # the room at the drying temperature for up to five more minutes.
    if store.get("en_suite_drying_active"):
        if _contact_is_open(DEV_EN_SUITE_WINDOW_ID):
            return temp, msg   # fall through to the windows_open branch
        return store.get("en_suite_drying_temp", EN_SUITE_DRYING_TEMP), 25

    morning_active   = store.get("en_suite_morning_active", False)

    # Check En Suite window contact sensor directly
    window_open = _contact_is_open(DEV_EN_SUITE_WINDOW_ID)

    if morning_active:
        if window_open:
            # Window opened — cancel morning schedule for today, don't auto-resume
            today = dt.now().strftime("%Y-%m-%d")
            store["en_suite_morning_active"]           = False
            store["en_suite_morning_cancelled_date"]   = today
            store["en_suite_morning_cancelled_reason"] = "window_open"
            # Return unchanged — windows_open will be True in process_room_temperature
            # which then closes the valve and turns off floor heating
            return temp, msg

        if 6 <= hour < 10:
            return EN_SUITE_MORNING_TEMP, 22  # message 22 = En Suite morning schedule

        # Past 10am reached inside cycle — auto-cancel
        store["en_suite_morning_active"]           = False
        store["en_suite_morning_cancelled_reason"] = "10am_expired"

    return temp, msg


# ---------------------------------------------------------------------------
# AN OPEN WINDOW BEATS EVERYTHING (1.22.0)
# ---------------------------------------------------------------------------
# CliveS, 09-10-2026: "Whenever a window opens then that overrides heating". That
# morning the En Suite window was open with its radiator at 25, set by hand at 8:50,
# and the plugin left it heating: the hand hold returned before the window was read.
# A missing or stale reading returned before it too, and the Conservatory's
# sliding-door rule (12 degC) was exempt from it. Now an open window or outside door
# is read first and the radiator goes to RADIATORS_OFF_TEMP whatever else applies.
# The one exception is the Dining Room's 16 degC (messages 20/21): it has no window of
# its own and reacts to the conservatory's, so it is turned down, not off.
# A hand setting does not come back when the window shuts: sending 8 makes the room
# ours again, and it returns to its plan.
_WINDOW_OVERRIDE_ANNOUNCED = {}


def open_window_override(room_name, dev_radiator, windows_open, doors_open,
                         window_count, door_count, special_rules, floor_heat_device,
                         outdoor_temp, hour, plan_hours=None,
                         last_setpoints=None, last_messages=None,
                         log_buffer=None, changes_buffer=None,
                         force_log=False, event_log_dump=True, is_away=False):
    """Set the radiator for a room with a window or outside door open. The message says
    which: 1 a window, 2 two or more windows, 3 an outside door, 4 a window and an
    outside door together (review 07-12-2026, finding 132: 4 could never be produced)."""
    new_temp = RADIATORS_OFF_TEMP
    if windows_open and doors_open:
        message = 4
    elif windows_open:
        message = 2 if window_count >= 2 else 1
    else:
        message = 3

    # A room's own rule may say what an open window means for it. Only the Dining
    # Room's turn-down (20/21) is kept, and not with away mode on or above
    # OUTDOOR_TEMP_TRIGGER, where it went to 8 before too. The En Suite rule is still
    # called because it cancels the morning for the day when the window opens.
    mild = outdoor_temp is not None and outdoor_temp > OUTDOOR_TEMP_TRIGGER
    if special_rules:
        try:
            rule_temp, rule_msg = special_rules(new_temp, message, windows_open, doors_open,
                                                window_count, door_count, outdoor_temp, hour)
            if rule_msg in (20, 21) and not is_away and not mild:
                new_temp, message = rule_temp, rule_msg
        except Exception as e:
            _log(f"{room_name}: room rule failed with a window open: {e}",
                 level="WARNING", log_buffer=log_buffer)

    if windows_open and floor_heat_device:
        try:
            floor_heat_off("window open", log_buffer=log_buffer)
        except Exception as e:
            _log(f"Error turning off floor heating in {room_name}: {e}",
                 level="ERROR", log_buffer=log_buffer)

    held = manual_hold_until(dev_radiator, plan_hours or [0] * 24)
    if held is not None and not _WINDOW_OVERRIDE_ANNOUNCED.get(room_name):
        _WINDOW_OVERRIDE_ANNOUNCED[room_name] = True
        what = "window" if windows_open else "outside door"
        _log(f"{room_name}: a {what} is open, so the temperature set by hand gives way and "
             f"the radiator goes down to {new_temp:g} degrees. When it shuts the room goes "
             f"back to its plan.", log_buffer=log_buffer)

    temp_str = dev_radiator.states.get("temperatureInput1")
    try:
        dev_temp = float(temp_str)
    except (TypeError, ValueError):
        dev_temp = None
    update_radiator_setpoint(
        dev_radiator, new_temp, message, room_name,
        last_setpoints if last_setpoints is not None else {},
        last_messages if last_messages is not None else {},
        log_buffer, changes_buffer, dev_temp, None, None,
        force_log=force_log, event_log_dump=event_log_dump)


# ---------------------------------------------------------------------------
# MAIN ROOM PROCESSING
# ---------------------------------------------------------------------------

def next_plan_change(plan, now_epoch):
    """Next actual hourly plan change; a constant plan falls back to midnight.

    Walk real hours so the spring gap and autumn repeated hour are not invented
    wall-clock instants. Plans are hourly and this installation uses UK time.
    """
    start = dt.fromtimestamp(now_epoch, HOUSE_TZ)
    previous = plan[start.hour]
    edge = int(now_epoch // 3600 + 1) * 3600
    for step in range(26):
        candidate = edge + step * 3600
        local = dt.fromtimestamp(candidate, HOUSE_TZ)
        value = plan[local.hour]
        if value != previous or (len(set(plan)) == 1 and local.date() != start.date()):
            return candidate
        previous = value
    raise ValueError("No schedule boundary found")


def hold_wire_time(epoch):
    return dt.fromtimestamp(epoch, HOUSE_TZ).strftime("%Y-%m-%d %H:%M")


def valid_cancel_holds(raw, now=None):
    """Accept only future finite epoch deadlines for known radiators."""
    now = time.time() if now is None else now
    if not isinstance(raw, dict):
        return {}
    clean = {}
    for dev_id in ALL_RADIATOR_IDS:
        value = raw.get(str(dev_id))
        if isinstance(value, (int, float)) and now < value <= now + 26 * 3600:
            clean[str(dev_id)] = value
    return clean


def apply_cancel_hold(dev, holds, now=None, log_buffer=None):
    """Keep a cancellation setting until its saved deadline; never renew past it.
    True while the room is held. A refused send is reported once, like any other, and
    tried again next cycle (review 07-12-2026, findings 32 and 119)."""
    if not holds:
        return False
    key = str(dev.id)
    end = holds.get(key)
    now = time.time() if now is None else now
    if not isinstance(end, (int, float)) or not now < end <= now + 26 * 3600:
        if holds is not None:
            holds.pop(key, None)
        return False
    try:
        current = float(dev.states.get("setpointHeat"))
    except (ValueError, TypeError):
        current = None
    until = hold_wire_time(end)
    if current != 12.0 or needs_override_refresh(dev, until=until):
        if not send_setpoint(dev, 12.0, until=until):
            _report_refusal(dev, log_buffer)
            return True
        _note_accepted_after_refusal(dev, 12.0)
    _check_recovery(dev, log_buffer)
    return True


def process_room_temperature(
        room_name, room_schedule, guest_schedule=None,
        window_devices=None, door_devices=None,
        floor_heat_device=None, special_rules=None,
        ha_device_id=None,
        current_hour=None, current_minute=None, temp_offset=0.0,
        current_outdoor_temp=None, is_away=False, is_boost=False,
        is_both_out=False, is_guest=False,
        # Injected state (replaces module globals)
        last_setpoints=None, last_messages=None,
        log_buffer=None, changes_buffer=None,
        overheat_monitor=None, run_interval_mins=5,
        # Timed boost
        timed_boost_active=False, timed_boost_rooms=None, cancel_boost_holds=None,
        # When Cancel Timed Boost was given, seconds since the epoch (review 07-12-2026):
        # a setting made by hand before then is replaced by the cancel's hold, and one
        # made after it ends that room's hold.
        cancel_boost_since=None,
        # When the timed boost started, seconds since the epoch (1.30.0): a setting made
        # by hand before then is replaced by the boost.
        timed_boost_since=None,
        # When the Boost variable was set to yes, the same way (1.32.0).
        boost_since=None,
        # Floor heat restore guard — only True when morning schedule is active
        floor_heat_restore_enabled=False,
        # Override the temperature baseline used for overheat detection.
        # When En Suite morning schedule is active, pass EN_SUITE_MORNING_TEMP
        # so the room is only flagged as overheating above that, not its plan value.
        overheat_target_override=None,
        # True while this room must be left at its target whatever the overheat rule
        # would do - the En Suite morning (1.33.0). The valve closes itself at its
        # setting; the rule's 6 degree cut for 45 minutes emptied the room of heat at
        # shower time.
        overheat_exempt=False,
        # Force this room's line into the hourly full event-log dump. When None
        # (caller did not specify) fall back to the legacy minute == 0 gate.
        # The plugin passes the clock-hour-change flag here so the dump is not
        # lost to heating-cycle drift past the :00 boundary.
        force_log_override=None,
        # Whether the hourly full dump is also echoed into the shared Indigo
        # event log. The plugin passes its logHourlyDumpToEventLog pref, which is
        # quiet by default; the per-room lines always reach log_buffer and so the
        # plugin's own daily log file regardless.
        event_log_dump=True,
        # The moment the plugin's tick that runs this heating cycle started, seconds
        # since the epoch (store["cycle_started"], review 07-12-2026, finding 5). Every
        # overheat wait is measured from it, so the rooms of one cycle are judged at the
        # same moment however long the cycle takes. The clock when None.
        cycle_epoch=None,
):
    """
    Process temperature update for one room.

    Works out the room's setting and sends it to its RAMSES ESP zone device
    (ha_device_id) through update_radiator_setpoint and send_setpoint: in season a
    timed setting that runs for the override length in the settings and is renewed
    before it ends, and a permanent one only from a RAMSES ESP too old for the timed
    action, or with the override length set to none (review 07-12-2026, findings 132
    and 146). All state is injected; no module globals are used.

    The steps, in the order the code takes them:
      1. An open window or outside door beats everything (1.22.0): open_window_override
         sets the radiator to 8 (the Dining Room to 16 in its own conditions) and the
         pass ends there (messages 1 to 4, 20 and 21).
      2. A setting made by hand is held for the hand hold (handHoldMinutes) and the
         pass ends there, unless a boost or Cancel Timed Boost given after it replaces
         it, or the Conservatory's shut sliding door beats it.
      3. The 12-degree hold after Cancel Timed Boost is a hold like a plan (review
         07-12-2026): Away, a boost and a change made by hand after the cancel end it.
      4. The room's plan for the hour (the guest plan in guest mode), plus the weather
         offset, capped at the bedroom limits.
      5. The overheat rule turns a room above its target down (17, or 23 for warmth
         from the sun or the rest of the house; 16 when there is nothing lower to set).
         Not while a boost wins or the room is exempt (the En Suite morning), and not
         for a zone with no usable temperature, which follows every other step.
      6. The room's own rules, unless the overheat rule acted: the Conservatory's shut
         sliding door (5), the En Suite morning (22) and drying run (25).
      7. Away mode (8, or 15 below 3 degrees outside), unless the overheat rule acted.
      8. A mild day outside (7) turns the radiator to 8, except for a boost that wins,
         the overheat rule, the sliding door, the En Suite morning and drying run.
      9. A boost (12), timed (1.30.0) or from the Boost variable (1.32.0), holds its
         rooms at the boost temperature for as long as it runs: only an open window or
         outside door, Away and the Conservatory's shut sliding door beat it. See
         boost_wins().
     10. Both-out (13) takes BOTH_OUT_OFFSET off, except for the steps it must not
         touch (overheat, the sliding door, drying, mild, Away, a winning boost).
     11. Rounded to half a degree, kept between 8 and 30, and capped at the bedroom
         limits again.
    """
    if last_setpoints is None:
        last_setpoints = {}
    if last_messages is None:
        last_messages = {}
    judged_at = cycle_epoch if _is_epoch(cycle_epoch) else time.time()

    dev_radiator    = None
    dev_temp        = None
    windows_open    = False
    doors_open      = False
    window_count    = 0
    door_count      = 0

    # --- Check window states (Zigbee contact sensors) ---
    # Read FIRST (1.22.0): an open window or outside door decides the radiator before
    # anything else is looked at - see open_window_override(). Every contact is read
    # through contact_reading (review 07-12-2026, findings 7, 116 and 149): only a
    # positive "open" counts as open. A sensor that is missing, offline or silent is
    # unknown; the room treats it as shut and says so once.
    unknown_contacts = []
    for dev_id in (window_devices or ()):
        state, why = contact_reading(dev_id)
        if state == "open":
            windows_open = True
            window_count += 1
        elif state == "unknown":
            unknown_contacts.append((dev_id, why))

    # --- Check door states ---
    # The same reader as windows, so a Zigbee2MQTT door contact (states["contact"]:
    # False = open) is read correctly rather than via the raw onOffState.ui.
    for dev_id in (door_devices or ()):
        state, why = contact_reading(dev_id)
        if state == "open":
            doors_open = True
            door_count += 1
        elif state == "unknown":
            unknown_contacts.append((dev_id, why))

    # The Conservatory's sliding door is internal, but its own rules turn on it.
    watched = list(window_devices or ()) + list(door_devices or ())
    if room_name == "Conservatory":
        watched.append(DEV_SLIDE_DOOR_ID)
        state, why = contact_reading(DEV_SLIDE_DOOR_ID)
        if state == "unknown":
            unknown_contacts.append((DEV_SLIDE_DOOR_ID, why))
    _note_unknown_contacts(room_name, watched, unknown_contacts, log_buffer)

    # The En Suite floor, once a heating cycle, before anything about the radiator can
    # end the pass (review 07-12-2026, finding 47): a radiator held by hand, a Cancel
    # Timed Boost hold or a missing radiator device used to stop the floor being set.
    # While the morning (or the floor's early start) runs: the second chance for a 6am
    # start that only powered the thermostat, or a Heat it did not confirm (1.21.0).
    # floor_heat_on sends nothing while the thermostat already reports Heat at the
    # floor temperature. Not while Away, and not while a contact cannot be read (finding
    # 58): plugin.py's window interlock keeps the floor off then, and the two must not
    # take turns. Otherwise an Off the thermostat has not reported is sent again
    # (finding 46). An open window is left to open_window_override, below.
    if floor_heat_device and not (windows_open or doors_open):
        try:
            if floor_heat_restore_enabled and not is_away and not unknown_contacts:
                floor_heat_on(log_buffer=log_buffer)
            else:
                floor_off_retry(log_buffer=log_buffer)
        except Exception as e:
            _log(f"Error setting the floor heating in {room_name}: {e}",
                 level="ERROR", log_buffer=log_buffer)

    # --- Retrieve RAMSES thermostat device ---
    try:
        if not ha_device_id:
            _log(f"ERROR: No RAMSES device ID for {room_name}", level="ERROR", log_buffer=log_buffer)
            return
        dev_radiator = indigo.devices[ha_device_id]

        # An open window or outside door beats everything (1.22.0): a setting made by
        # hand, a missing or stale reading, the En Suite morning or drying run, boost.
        if windows_open or doors_open:
            open_window_override(
                room_name, dev_radiator, windows_open, doors_open, window_count, door_count,
                special_rules, floor_heat_device, current_outdoor_temp, current_hour,
                plan_hours=(guest_schedule if (is_guest and guest_schedule) else room_schedule),
                last_setpoints=last_setpoints, last_messages=last_messages,
                log_buffer=log_buffer, changes_buffer=changes_buffer,
                force_log=(force_log_override if force_log_override is not None
                           else (current_minute == 0)),
                event_log_dump=event_log_dump, is_away=is_away)
            return
        _WINDOW_OVERRIDE_ANNOUNCED.pop(room_name, None)

        setpoint_str = dev_radiator.states.get("setpointHeat", "0")
        dev_setpoint = 0.0 if setpoint_str in (None, "null", "None", "", "unavailable", "unknown") else float(setpoint_str)

        # Changed by hand on the controller, a valve or the app: leave it alone.
        plan_hours = guest_schedule if (is_guest and guest_schedule) else room_schedule
        # A boost started after that change is the newer instruction (1.30.0).
        wins = boost_wins(room_name, is_boost, timed_boost_active, timed_boost_rooms, is_away)
        since = boost_since_for(room_name, is_boost, boost_since, timed_boost_active,
                                timed_boost_rooms, timed_boost_since)
        hold_key = str(getattr(dev_radiator, "id", ""))
        cancel_held = bool(cancel_boost_holds) and hold_key in cancel_boost_holds
        if wins and hand_set_before(dev_radiator, since):
            if _MANUAL_ANNOUNCED.pop(room_name, None) is not None:
                _log(f"{room_name}: the boost replaces the setting made by hand.",
                     log_buffer=log_buffer)
        elif door_shut_beats_hand(room_name, dev_radiator):
            # Said once for each change made by hand, and only while that change would
            # otherwise have been held.
            announce_door_beat(room_name, dev_radiator, plan_hours, log_buffer=log_buffer)
        elif cancel_held and hand_set_before(dev_radiator, cancel_boost_since):
            # Cancel Timed Boost was given after that change, so it is the newer
            # instruction, as a boost started after a change is.
            if _MANUAL_ANNOUNCED.pop(room_name, None) is not None:
                _log(f"{room_name}: Cancel Timed Boost replaces the setting made by hand.",
                     log_buffer=log_buffer)
        elif check_manual_hold(room_name, dev_radiator, plan_hours, log_buffer=log_buffer):
            # A change made by hand after Cancel Timed Boost gets its hour, and the room
            # goes back to its plan after it, not to 12 (review 07-12-2026, finding 1).
            if cancel_boost_holds is not None:
                cancel_boost_holds.pop(hold_key, None)
            return

        # Cancel Timed Boost holds its rooms at 12 until each room's plan next changes
        # (1.23.0). It is a hold like a plan, not a rule above the others (review
        # 07-12-2026, findings 1, 4, 8 and 20): an open window beats it (above), and Away,
        # a boost or a change made by hand after the cancel ends it for good.
        if cancel_held:
            if (is_away or wins
                    or hand_changed_after(dev_radiator, cancel_boost_since)):
                cancel_boost_holds.pop(hold_key, None)
            elif apply_cancel_hold(dev_radiator, cancel_boost_holds, log_buffer=log_buffer):
                return

        # A missing or out-of-date temperature is not a reading (review 07-12-2026,
        # findings 9, 21, 36 and 115). The room still follows its plan and every rule
        # but one: Away, a boost, both-out, the mild-weather cut-off, the end of a hold
        # made by hand and the Conservatory's door all apply, and its timed setting is
        # renewed as usual. Only the overheat rule needs a temperature. It is skipped,
        # and a cut it had made is released, so the radiator is not left turned down.
        # The valve holds the setting by its own sensor. Until 07-12-2026 such a zone was
        # skipped altogether, which froze whatever had last been sent, an overheat cut
        # or a hand setting included, and its timed setting lapsed to the timetable.
        temp_str = dev_radiator.states.get("temperatureInput1")
        try:
            dev_temp = (None if temp_str in (None, "null", "None", "", "unavailable", "unknown")
                        else float(temp_str))
        except (TypeError, ValueError):
            dev_temp = None
        if dev_temp is None:
            _note_zone_reading(room_name, "missing", log_buffer=log_buffer)
        else:
            age = zone_reading_age_minutes(dev_radiator)
            if age is not None and age > ZONE_STALE_MINUTES:
                _note_zone_reading(room_name, "stale", age, dev_temp, log_buffer=log_buffer,
                                   valve_heard=valve_heard_recently(dev_radiator))
                dev_temp = None
            else:
                _note_zone_reading(room_name, None, log_buffer=log_buffer)
        if dev_temp is None:
            _release_overheat_hold(overheat_monitor, room_name, None, judged_at)

    except KeyError:
        _log(f"ERROR: RAMSES device {ha_device_id} not found for {room_name}", level="ERROR", log_buffer=log_buffer)
        return
    except Exception as e:
        _log(f"Error retrieving device for {room_name}: {e}", level="ERROR", log_buffer=log_buffer)
        return

    # --- Base temperature from schedule ---
    if guest_schedule:
        new_temp = guest_schedule[current_hour] + temp_offset
    else:
        new_temp = room_schedule[current_hour] + temp_offset

    # Apply bedroom max temp limit
    if room_name in schedules.MAX_TEMP_LIMITS:
        if is_guest and room_name in schedules.MAX_TEMP_LIMITS_GUEST:
            max_limit = schedules.MAX_TEMP_LIMITS_GUEST[room_name]
        else:
            max_limit = schedules.MAX_TEMP_LIMITS[room_name]
        if new_temp > max_limit:
            new_temp = max_limit

    original_scheduled_temp = new_temp
    overheat_amount         = 0.0

    # --- Determine initial message direction ---
    if dev_setpoint < (new_temp - TEMP_CHANGE_TOLERANCE):
        message = 11
    elif dev_setpoint > (new_temp + TEMP_CHANGE_TOLERANCE):
        message = 9
    else:
        message = 11

    # Whether a boost will actually be added below. Worked out here so overheat
    # detection can judge the room against its boosted target. Until 1.14.0 only a
    # TIMED boost raised that baseline, so a room on the global Boost variable that
    # was still warming within a degree of its normal target was "coasting" and had
    # its valve shut - the Conservatory's +3 could never happen.
    effective_boost = (
        is_boost
        or (timed_boost_active and room_name in (timed_boost_rooms or set()))
    )
    # The Conservatory is boosted only while its sliding door is open (CliveS, 24-10-2026).
    # A closed slide door is already held at 12 by conservatory_special_rules.
    conservatory_slide_open = (room_name != "Conservatory" or _slide_door_open())
    boost_applies = (effective_boost and room_name in schedules.BOOST_TARGETS
                     and not (windows_open or doors_open) and not is_away
                     and conservatory_slide_open)

    # --- Overheat detection ---
    if dev_temp is not None and dev_temp > RADIATORS_OFF_TEMP:
        # Use override target if provided (e.g. the En Suite morning schedule —
        # use that as the baseline so 21.9°C is not falsely flagged as overheating)
        overheat_target = overheat_target_override if overheat_target_override is not None else new_temp
        # A boosted room is judged against its boosted target, so a room at 21.5 degC
        # on a 22 degC boost is not falsely suppressed.
        if boost_applies:
            overheat_target = schedules.BOOST_TARGETS[room_name]
        if wins or overheat_exempt:
            # A boost asks for its temperature for as long as it runs (1.30.0). The
            # valve shuts by itself at 22, so turning the setting down as well only made
            # the Heating page show 14 or 16 in a room that had been boosted.
            _release_overheat_hold(overheat_monitor, room_name, dev_temp, judged_at)
            is_overheating, adjusted_temp, overheat_amt = False, overheat_target, 0.0
        else:
            is_overheating, adjusted_temp, overheat_amt = check_overheating(
                dev_temp, overheat_target, room_name, overheat_monitor, run_interval_mins,
                now=judged_at
            )
        # Over a target of 12 or less, with nothing lower to set (audit of batch A2, L1):
        # the setting stays the target and every other rule still applies, but the room
        # is over its target, so the monitor is told and the log says so (message 16).
        at_floor = (not (wins or overheat_exempt) and not is_overheating
                    and over_with_nothing_lower(dev_temp, overheat_target, room_name))
        is_passive = False
        # The Conservatory's shut sliding door holds it at 12, and an overheat cut must
        # not lift it above that: the room rules are skipped while the overheat rule acts,
        # so the cut used to give max(12, plan - 6), 14 on a plan of 20 (review
        # 07-12-2026, finding 37).
        if (is_overheating and special_rules is conservatory_special_rules
                and _slide_door_reads_shut()):
            adjusted_temp = min(adjusted_temp, CONSERVATORY_DOOR_SHUT_TEMP)
        if is_overheating:
            new_temp        = adjusted_temp
            overheat_amount = overheat_amt
            # Passive warmth: still above target with the radiator turned down for
            # OVERHEAT_PASSIVE_MINUTES by the clock - the sun or the rest of the house, not
            # the radiator. A room turned down early while still below its target is not
            # warm at all (review 07-12-2026, finding 40).
            if overheat_monitor is not None and overheat_amt > 0:
                is_passive = _passive_warmth(overheat_monitor, room_name, judged_at)
            message = 23 if is_passive else 17
        elif at_floor:
            overheat_amt    = dev_temp - overheat_target
            overheat_amount = overheat_amt
            message         = 16

        if overheat_monitor is not None:
            # The target the decision was judged against (boosted, or the En Suite
            # morning), and the setting it chose - not the plain schedule, which made the
            # alert quote the wrong arithmetic (1.25.0, review finding 9).
            overheat_monitor.update_room(
                room_name       = room_name,
                is_overheating  = is_overheating or at_floor,
                overheat_amount = overheat_amt,
                current_temp    = dev_temp,
                target_temp     = overheat_target,
                outdoor_temp    = current_outdoor_temp,
                is_passive      = is_passive,
                reduced_temp    = (adjusted_temp if is_overheating
                                   else overheat_target if at_floor else None),
                now             = judged_at,
            )

    # --- Special room rules ---
    if special_rules and message not in (17, 23):
        new_temp, special_msg = special_rules(
            new_temp, message, windows_open, doors_open,
            window_count, door_count, current_outdoor_temp, current_hour
        )
        if special_msg is not None and special_msg != message:
            message = special_msg

    # --- Standard priority overrides ---

    # Away mode. The En Suite is 16 whatever the weather (1.35.9), with message 8 so
    # every rule after this treats it exactly as Away in any other room.
    if is_away and message not in (17, 23):
        outdoor = current_outdoor_temp if current_outdoor_temp is not None else 10.0
        if room_name == "En Suite":
            new_temp = EN_SUITE_AWAY_TEMP
            message  = 8
        elif outdoor < 3.0:
            new_temp = AWAY_TEMP + 2.0
            message  = 15  # freeze protection
        else:
            new_temp = AWAY_TEMP
            message  = 8

    # Open windows and outside doors never reach here: open_window_override() has
    # already set the radiator and returned (1.22.0).

    # High outdoor temperature
    # 25 (drying run) is exempt: a warm damp morning still leaves wet towels, so a
    # mild day outside must not close the valve on a run that exists to dry the room.
    # 22 (En Suite morning) is exempt too (1.20.0): the shower is every day.
    if (current_outdoor_temp is not None and
            current_outdoor_temp > OUTDOOR_TEMP_TRIGGER and
            not wins and
            message not in (17, 23, 5, 22, 25)):
        new_temp = RADIATORS_OFF_TEMP
        message  = 7

    # Boost / timed boost. Not while a window or outside door is open (CliveS,
    # 27-09-2026): boosting a room with the garden door open only heats the garden,
    # and until 1.11.0 the Dining Room went to 18 degC that way.
    # Nor on top of Away (8/15) or the mild-weather cut-off (7) (1.14.0): Away plus a
    # boost gave 16 degC in an empty house.
    if boost_applies and message not in (17, 23, 5, 7, 8, 15):
        new_temp = schedules.BOOST_TARGETS[room_name]
        message  = 12

    # Both-out. 25 is exempt so the drying run holds one predictable temperature
    # whoever happens to be in the house at 5am. Away (8/15) is exempt because Away
    # already is the empty-house setting - taking four more off gave 10 degC, and
    # 12 instead of 16 in a frost. An open window's setting (1-4, 20, 21) and the
    # mild-weather cut-off (7) are decisions of their own, and relabelling them 13
    # also made the next cycle log "window closed" for a window still open.
    # A boost is exempt (1.30.0): pressed from away to warm the house for coming
    # home, it gave 18 where 22 was asked.
    if (is_both_out and not (wins and message == 12)
            and message not in (17, 23, 5, 25, 7, 8, 15, 1, 2, 3, 4, 20, 21)):
        new_temp += BOTH_OUT_OFFSET
        message   = 13

    # --- Clamp to valid range ---
    # Round to the nearest 0.5degC (RAMSES/Evohome native resolution) rather than to
    # a whole degree, so a fractional offset (e.g. a 1.5degC snow boost) isn't lost.
    new_temp = round(new_temp * 2) / 2
    new_temp = max(RADIATORS_OFF_TEMP, min(new_temp, MAX_ROOM_TEMP))

    # --- Final bedroom max limit ---
    if room_name in schedules.MAX_TEMP_LIMITS and message not in (1, 2, 3, 4, 7, 8, 15, 17, 23):
        if is_guest and room_name in schedules.MAX_TEMP_LIMITS_GUEST:
            max_limit = schedules.MAX_TEMP_LIMITS_GUEST[room_name]
        else:
            max_limit = schedules.MAX_TEMP_LIMITS[room_name]
        if new_temp > max_limit:
            new_temp = max_limit
            message  = 18

    # --- Message refinement ---
    # 23 = above target (passive warmth) is protected exactly like 17 (overheat)
    _OPEN_MESSAGES = {1, 2, 3, 4, 20, 21}

    if dev_temp is not None and abs(dev_temp - new_temp) <= TEMP_CHANGE_TOLERANCE:
        if message not in (1, 2, 3, 4, 5, 7, 8, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22, 23, 25):
            message = 11

    elif abs(dev_setpoint - new_temp) <= TEMP_CHANGE_TOLERANCE:
        if message not in (1, 2, 3, 4, 5, 7, 8, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22, 23, 25):
            message = 11

    # Window/door closed transition (open -> closed detection)
    if message not in _OPEN_MESSAGES and message not in (17, 23):
        if last_messages.get(room_name) in _OPEN_MESSAGES:
            message = 19

    # --- Send setpoint ---
    update_radiator_setpoint(
        dev_radiator, new_temp, message, room_name,
        last_setpoints, last_messages,
        log_buffer, changes_buffer,
        dev_temp, original_scheduled_temp, overheat_amount,
        force_log=(force_log_override if force_log_override is not None
                   else (current_minute == 0)),
        event_log_dump=event_log_dump,
    )
