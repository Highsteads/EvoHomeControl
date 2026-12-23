#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    plugin.py
# Description: EvoHome Heating Controller — Indigo plugin main class
#              Converted from EvoHome_Radiator_Update.py v8.14
# Author:      CliveS & Claude Opus 5, Claude Opus 5.5, Claude Fable 5.2 & Codex GPT-6; Codex GPT-6 (1.23.0)
# Date:        23-12-2026 UK
# Version:     1.36.1
#
# Release history: docs/changelog.md in the repository.

import os
import sys
import json
import math
import shutil
import tempfile
import time
import logging
import threading
import traceback
from contextlib import nullcontext
import functools
from datetime import datetime, timedelta

import indigo

# ---------------------------------------------------------------------------
# Startup banner (bundled copy — no shared/system dependency)
# ---------------------------------------------------------------------------
sys.path.insert(0, os.getcwd())
try:
    from plugin_utils import log_startup_banner
except ImportError:
    log_startup_banner = None
try:
    from plugin_utils import install_timestamp_filter
except ImportError:
    install_timestamp_filter = None
try:
    from plugin_utils import as_bool
except ImportError:
    # Local fallback so a stale bundled plugin_utils cannot break pref reads.
    def as_bool(value, default=False):
        if isinstance(value, bool):
            return value
        if value is None or value == "":
            return default
        s = str(value).strip().lower()
        if s in ("true", "1", "yes", "on", "t"):
            return True
        if s in ("false", "0", "no", "off", "f"):
            return False
        return default

# ---------------------------------------------------------------------------
# IndigoSecrets.py first, the Configure dialog's boxes after it. Read through
# secrets_file, so a mistyped line in it neither stops the plugin nor reaches
# the Event Log (1.35.10).
# ---------------------------------------------------------------------------
from secrets_file import problem as secrets_problem, secret

_SECRETS_OWM_KEY        = secret("OWM_API_KEY")
_SECRETS_PUSHOVER_KEY   = secret("PUSHOVER_USER_TOKEN")
_SECRETS_OVERHEAT_EMAIL = secret("OVERHEAT_ALERT_EMAIL")
_SECRETS_LATITUDE       = secret("LATITUDE", None)
_SECRETS_LONGITUDE      = secret("LONGITUDE", None)

# ---------------------------------------------------------------------------
# Plugin modules
# ---------------------------------------------------------------------------
import log_stamp
from weather          import OWM_MAX_AGE_SECS, WeatherData, ecowitt_celsius, unit_kind
from overheat_monitor import (OverheatMonitor, coerce_holdoff_mins, TARGET_DROP_HOLDOFF_MINS,
                              _duration_text)
from heating_logic    import (
    process_room_temperature,
    validate_configuration,
    calculate_temp_offset,
    update_variable,
    get_variable_value,
    conservatory_special_rules,
    dining_room_special_rules,
    en_suite_special_rules,
    VAR_BOTH_OUT_ID, VAR_GUEST_2_ID, VAR_GUEST_3_ID,
    VAR_AV_OUT_TEMP_HI_ID, VAR_AV_OUT_TEMP_HI_TIME_ID,
    VAR_AV_OUT_TEMP_LO_ID, VAR_AV_OUT_TEMP_LO_TIME_ID,
    VAR_TEMP_OFFSET_ID, VAR_HOME_AWAY_ID, VAR_BOOST_ID,
    DEV_BATHROOM_WINDOW_ID, DEV_BEDROOM_1_WINDOW_ID, DEV_BEDROOM_2_WINDOW_ID,
    DEV_BEDROOM_3_WINDOW_ID, DEV_EN_SUITE_WINDOW_ID,
    DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
    DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID, DEV_GARDEN_DOOR_ID,
    DEV_LIVING_ROOM_R_WIN_ID, DEV_LIVING_ROOM_L_WIN_ID,
    DEV_UTILITY_WINDOW_ID, DEV_UTILITY_DOOR_ID,
    DEV_BATHROOM_ID, DEV_BEDROOM_1_ID, DEV_BEDROOM_2_ID, DEV_BEDROOM_3_ID,
    DEV_CONSERVATORY_ID, DEV_DINING_ROOM_ID, DEV_EN_SUITE_ID,
    DEV_HALL_BEDROOM_ID, DEV_HALL_KITCHEN_ID,
    DEV_LIVING_ROOM_DOOR_ID, DEV_LIVING_ROOM_FRONT_ID, DEV_UTILITY_ROOM_ID,
    EN_SUITE_MORNING_TEMP,
    EN_SUITE_DRYING_TEMP,
    EN_SUITE_DRYING_MAX_OUTDOOR,
    EN_SUITE_DRYING_ROOM_BELOW,
    EN_SUITE_DRYING_START_HOUR,
    EN_SUITE_DRYING_END_HOUR,
    ALL_RADIATOR_IDS,
    WATCHED_CONTACTS,
    RADIATORS_OFF_TEMP,
    TEMP_CHANGE_TOLERANCE,
    is_within_summer_off,
    _contact_is_open,
)
import schedules
import heating_logic
import page_record
import timetable_check

# Each radiator and the plan it should carry. The same pairs as _process_all_rooms; the
# timetable check (1.15.0) compares the Evohome controller's own timetable against these.
# Built when asked, not at import, so the plans are read from schedules as it stands.
def _room_plans():
    return (
        (DEV_BATHROOM_ID,          "Bathroom",          schedules.Bathroom),
        (DEV_BEDROOM_1_ID,         "Bedroom 1",         schedules.Bedroom_1),
        (DEV_BEDROOM_2_ID,         "Bedroom 2",         schedules.Bedroom_2),
        (DEV_BEDROOM_3_ID,         "Bedroom 3",         schedules.Bedroom_3),
        (DEV_EN_SUITE_ID,          "En Suite",          schedules.En_Suite),
        (DEV_CONSERVATORY_ID,      "Conservatory",      schedules.Conservatory),
        (DEV_DINING_ROOM_ID,       "Dining Room",       schedules.Dining_Room),
        (DEV_HALL_BEDROOM_ID,      "Hall Bedroom",      schedules.Hall_Bedroom),
        (DEV_HALL_KITCHEN_ID,      "Hall Kitchen",      schedules.Hall_Kitchen),
        (DEV_LIVING_ROOM_FRONT_ID, "Living Room Front", schedules.Living_Room_Front),
        (DEV_LIVING_ROOM_DOOR_ID,  "Living Room Door",  schedules.Living_Room_Door),
        (DEV_UTILITY_ROOM_ID,      "Utility Room",      schedules.Utility_Room),
    )


# Why a boosted room was given less than its boost target, by the message code
# process_room_temperature() recorded for it, in words the Heating page can show
# (1.26.0). An unknown code falls back to a plain "the heating rules".
BOOST_HELD_REASONS = {
    1: "a window is open", 2: "a window is open", 20: "a window is open",
    3: "an outside door is open", 4: "a window and a door are open", 21: "an outside door is open",
    5: "its sliding door is shut",
    7: "it is warm outside",
    8: "away mode is on", 15: "away mode is on",
    17: "it is already warmer than its boost target",
    23: "it is already warm from the sun or the rest of the house",
}


def _boost_started(saved, expiry, hours):
    """When a restored timed boost started, seconds since the epoch: the saved moment,
    or for a state file written before 1.30.0 the expiry less the boost's length."""
    try:
        if saved is not None and not isinstance(saved, bool) and float(saved) > 0:
            return float(saved)
    except (TypeError, ValueError):
        pass
    try:
        return expiry.timestamp() - float(hours) * 3600.0
    except (TypeError, ValueError, AttributeError):
        return None


def boost_outcome(rooms, last_setpoints, last_messages, targets, at, hand=None, blocked=None):
    """Per-room result of the latest heating check while a timed boost runs.

    rooms: (dev_id, room_name) pairs. Returns {str(dev_id): {...}} with the room,
    its boost target, the temperature this plugin last asked for, and a reason
    when that is below the target ("" when the room got its boost). A room the
    cycle has not reached yet has requested None. Pure, so it can be tested.

    hand (1.30.0): {str(dev_id): {"setpoint", "until"}} for a room somebody set by hand
    after the boost started. The heating check leaves such a room alone, so what this
    plugin last asked for is out of date: the entry carries the radiator's own setting,
    by_hand True and when the hold ends. blocked: {room: reason} for a room the boost
    cannot reach (Away, the Conservatory's shut door), which names the reason whatever
    message the check recorded.
    """
    out = {}
    hand = hand or {}
    blocked = blocked or {}
    for dev_id, room in rooms:
        if room not in targets:
            continue
        target = float(targets[room])
        sp = last_setpoints.get(room)
        requested = round(float(sp), 1) if sp is not None else None
        held = ""
        entry = {"room": room, "target": target, "at": at, "by_hand": False}
        mine = hand.get(str(dev_id))
        if mine is not None:
            try:
                requested = round(float(mine.get("setpoint")), 1)
            except (TypeError, ValueError):
                requested = None
            held = "it was set by hand"
            entry["by_hand"] = True
            entry["until"] = mine.get("until")
        elif requested is not None and requested < target - 0.05:
            held = blocked.get(room) or BOOST_HELD_REASONS.get(
                last_messages.get(room), "the heating rules")
        entry["requested"] = requested
        entry["held"] = held
        out[str(dev_id)] = entry
    return out


# RAMSES ESP reads the controller's timetables at 03:15; the check runs after that.
TIMETABLE_CHECK_MINUTE = 4 * 60
# A reading older than this means RAMSES ESP has stopped reading them.
TIMETABLE_STALE_HOURS  = 30
TIMETABLE_RETRY_SECONDS = 3600     # an incomplete daily check is tried again this much later

# Short month labels for summer-window status strings (index 1-12)
_MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PLUGIN_NAME     = "EvoHome Heating Controller"
PLUGIN_VERSION  = "1.36.1"
POLL_SLEEP_SECS = 30   # runConcurrentThread inner sleep

# The Boost variable has no end of its own, and while it is yes the boosted rooms skip
# the overheat rule. After this long one warning says so (review 07-12-2026, finding 35).
# Ending it is left to whoever set it.
BOOST_VARIABLE_REMINDER_HOURS = 4

# En Suite humidity reading — used only to LOG what the drying run achieved, never
# to decide whether it runs. A reading older than this is reported as unknown: a
# zigbee2mqtt sensor holds its last value for ever once it drops off the mesh, and
# this one is known to go offline from time to time. The SNZB-02D reports at least
# hourly, so three hours of silence is well past normal.
EN_SUITE_HUMIDITY_MAX_AGE_MINS = 180
# A never-written numeric state reads 0.0, and this device logged exactly that four
# seconds before its first real report on 12-09-2026. A sensor that is transmitting
# cannot be in air of 0% relative humidity, so anything outside this band is not a
# reading.
EN_SUITE_HUMIDITY_VALID_RANGE  = (1.0, 100.0)
# Same trap for the room temperature: a state never written reads 0.0.
EN_SUITE_ROOM_TEMP_VALID_RANGE = (1.0, 40.0)


def _safe_float(value, default=0.0):
    """Coerce a config value to float, falling back to default on blank/non-numeric input.
    Config textfields come back as strings (and can be blank), so float() must be guarded."""
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _is_number(value):
    """True for an int or float that is not a bool and is not NaN."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value == value)


def _safe_int(value, default=None):
    """Coerce a config value to int, returning default on blank/non-numeric input."""
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _usable_location(lat, lon):
    """True for a real place: both coordinates read, inside the globe, and not 0,0,
    which is open sea that no house sits on. NaN fails every comparison, so it fails."""
    return (lat is not None and lon is not None
            and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
            and not (lat == 0.0 and lon == 0.0))


def _secrets_location():
    """IndigoSecrets.py's (LATITUDE, LONGITUDE) when they make a real place, else None.
    The shipped IndigoSecrets_example.py carries 0.0 and 0.0 as placeholders, and a copy
    of it used to win over the dialog because 0.0 is a value."""
    s_lat = _safe_float(_SECRETS_LATITUDE, None)
    s_lon = _safe_float(_SECRETS_LONGITUDE, None)
    return (s_lat, s_lon) if _usable_location(s_lat, s_lon) else None


def _resolve_location(prefs):
    """(latitude, longitude) for the weather lookup: IndigoSecrets.py first, then the
    Configure dialog's boxes, or (None, None) when neither gives a real place.

    Both coordinates must come from the same place: half a location from each is not a
    location. A blank box used to become 0.0, so blank boxes asked OpenWeatherMap about
    open sea at about 27 degrees all year, and every radiator went to 8 (review
    07-12-2026, finding 3). A blank, half-filled, unreadable or 0,0 pair is now no
    location at all, and the weather module fetches nothing without one.
    """
    secrets = _secrets_location()
    if secrets is not None:
        return secrets
    lat = _safe_float(prefs.get("owmLatitude"), None)
    lon = _safe_float(prefs.get("owmLongitude"), None)
    return (lat, lon) if _usable_location(lat, lon) else (None, None)


def _location_field_errors(values):
    """{field id: message} for Latitude and Longitude boxes that do not make a place.
    Both blank is allowed (no OpenWeatherMap location); the caller skips this when
    IndigoSecrets.py holds a location, because that one wins."""
    texts = {key: str(values.get(key, "") or "").strip() for key in ("owmLatitude", "owmLongitude")}
    if not any(texts.values()):
        return {}
    limits = {"owmLatitude": 90.0, "owmLongitude": 180.0}
    errors = {}
    numbers = {}
    for key, text in texts.items():
        number = _safe_float(text, None) if text else None
        if not text:
            errors[key] = "Fill in both boxes, or leave both blank."
        elif number is None or not -limits[key] <= number <= limits[key]:
            errors[key] = f"Not a {key[3:].lower()}: give a number from -{limits[key]:g} to {limits[key]:g}."
        numbers[key] = number
    if not errors and numbers["owmLatitude"] == 0.0 and numbers["owmLongitude"] == 0.0:
        errors = {key: "0,0 is open sea, not a house." for key in texts}
    return errors


# The Configure boxes _settings_field_errors checks, by the words the dialog shows.
_SETTING_NAMES = {
    "handHoldMinutes":         "Hold a temperature set by hand for",
    "overheatHoldOffMins":     "Wait after a room's target drops",
    "enSuiteFloorTemp":        "Heat the floor to",
    "weatherBypassTemp":       "Fallback temperature",
    "ecowittDeviceId":         "Ecowitt outdoor sensor device ID",
    "ecowittIndoorDeviceId":   "Ecowitt indoor sensor device ID",
    "enSuiteHumidityDeviceId": "En Suite room sensor device ID",
}
FALLBACK_TEMP_RANGE = (-30.0, 40.0)     # the outdoor figures the fallback box takes


def _whole_number(text):
    """The int a box holds when it is a whole number ('60', '60.0'), else None."""
    number = _safe_float(text, None)
    if number is None or number != number or number in (float("inf"), float("-inf")):
        return None
    return int(number) if number == int(number) else None


def _device_exists(dev_id):
    """True when Indigo has a device with this id. When the device list cannot be asked,
    True: a save is not refused on a doubt, and the plugin copes with a missing device
    when it reads one."""
    try:
        return dev_id in indigo.devices
    except Exception:
        return True


def _settings_field_errors(values, device_exists):
    """{field id: message} for the number and device boxes that hold something the
    plugin cannot use (review 07-12-2026, finding 105). A box the dialog did not send is
    not checked. A device box may be left blank; one the dialog hides (the Ecowitt
    outdoor box with OWM forced, the room sensor box with the drying run off) is not
    checked, so a hidden value never blocks a save."""
    errors = {}
    texts = {key: str(values.get(key, "") or "").strip() for key in _SETTING_NAMES
             if key in values}

    for key, usual, zero in (("handHoldMinutes", 60, "0 holds a change until the room's "
                                                    "plan next changes"),
                             ("overheatHoldOffMins", 90, "0 means no wait")):
        if key in texts:
            minutes = _whole_number(texts[key])
            if minutes is None or not 0 <= minutes <= 720:
                errors[key] = (f"Give a whole number of minutes from 0 to 720. {usual} is the "
                               f"usual value, and {zero}.")

    if "enSuiteFloorTemp" in texts:
        degrees = _whole_number(texts["enSuiteFloorTemp"])
        if degrees is None or not 5 <= degrees <= 27:
            errors["enSuiteFloorTemp"] = ("Give a whole number of degrees from 5 to 27. 14 is "
                                          "the usual value.")

    if "weatherBypassTemp" in texts:
        low, high = FALLBACK_TEMP_RANGE
        degrees = _safe_float(texts["weatherBypassTemp"], None)
        if degrees is None or degrees != degrees or not low <= degrees <= high:
            errors["weatherBypassTemp"] = (f"Give the fallback outdoor temperature as a number "
                                           f"of degrees from {low:g} to {high:g}. 6 is the "
                                           f"usual value.")

    hidden = set()
    if as_bool(values.get("weatherBypass"), False):
        hidden.add("ecowittDeviceId")
    if not as_bool(values.get("enSuiteDryingEnabled"), True):
        hidden.add("enSuiteHumidityDeviceId")
    for key in ("ecowittDeviceId", "ecowittIndoorDeviceId", "enSuiteHumidityDeviceId"):
        if key not in texts or not texts[key] or key in hidden:
            continue
        dev_id = _whole_number(texts[key])
        if dev_id is None or dev_id <= 0:
            errors[key] = ("Give the device's ID number, as Indigo shows it, or leave the box "
                           "blank.")
        elif not device_exists(dev_id):
            errors[key] = (f"No Indigo device has the ID {dev_id}. Give the device's ID number, "
                           f"as Indigo shows it, or leave the box blank.")
    return errors


def _atomic_write_json(path, obj, **dump_kwargs):
    """Write JSON to path atomically (temp file + os.replace).

    A crash or power loss mid-write must never leave a half-written file that the
    reader then trusts (a truncated plugin_state.json would silently drop an active
    24h force-on; a truncated setpoint cache would make every room re-log). os.replace
    is atomic on the same filesystem, so the reader always sees either the old file
    or the fully-written new one.

    Each write gets its OWN temporary file. With one shared "<path>.tmp", two
    writers opened the same file, and the slower one went on writing into it after
    the faster one had renamed it into place - leaving invalid JSON behind.

    A fault names `path`, never that temporary file (1.36.0): its name is another each
    time, so a full disk read as a new fault at every heating check, and _run_guarded
    logged it 288 times a day.
    """
    try:
        _write_beside(path, obj, dump_kwargs)
    except OSError as e:
        if e.errno is None:
            raise
        raise type(e)(e.errno, e.strerror, path) from None


def _write_beside(path, obj, dump_kwargs):
    """_atomic_write_json's own work."""
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".",
                               suffix=".tmp", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, **dump_kwargs)
            f.flush()
            os.fsync(f.fileno())
        # mkstemp makes the file private (0600); keep the mode the old file had.
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        except OSError:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# Saves of plugin_state.json come from the heating thread (timers, morning, drying)
# and from Indigo's callback thread (actions, menus). One lock around taking the
# snapshot AND writing it, so an older snapshot can never land after a newer one.
_STATE_WRITE_LOCK = threading.RLock()

# The timed boost's fields and the Cancel Timed Boost holds are written from the tick
# thread (expiry, the heating cycle) and from Indigo's callback thread (actions, menus).
# One lock around each change of them, so a start landing in the middle of an expiry
# cannot leave a boost running with no end time (review 07-12-2026, finding 29). Always
# taken after self._cycle_lock where both are needed, never before it; events are fired
# and cycles asked for outside it.
_BOOST_LOCK = threading.RLock()


def _mode_flag(value):
    """One reading of a mode variable for every caller (review 07-12-2026, finding 39):
    spaces and case ignored, and yes, true, on or 1 all mean on, whichever the variable
    normally holds. Away was read with spaces stripped in one place and not another."""
    return str(value).strip().lower() in ("true", "yes", "on", "1")

# Ecowitt sensor device IDs come entirely from PluginConfig.xml
# (ecowittDeviceId = outdoor, ecowittIndoorDeviceId = indoor). A blank field
# simply skips that section — no hard-coded install-specific device id defaults.

# Solcast solar forecast variables are looked up BY NAME
# ("solcast_today_kwh" / "solcast_tomorrow_kwh") at the read site — no hard-coded
# ids, so a recreated or absent variable can never break the header.

# Legacy cache file paths (Python Scripts folder — migrate on first run).
# Overheat history migration was retired in v1.4 (Indigo 2025.1 install no
# longer exists; one-time migration already completed for this user).
_OLD_SETPOINT_CACHE = "/Library/Application Support/Perceptive Automation/Python Scripts/Radiator_setpoint_cache.json"
_OLD_WEATHER_CACHE  = "/Library/Application Support/Perceptive Automation/Python Scripts/Radiator_weather_cache.json"

# Daily log file handles (module-level so they survive across _tick() calls)
_heating_log_fh  = None
_changes_log_fh  = None
_log_date        = None


_LOG_LEVELS = {
    "INFO":    logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR":   logging.ERROR,
    "DEBUG":   logging.DEBUG,
    "CRITICAL": logging.CRITICAL,
}


def _to_level(level):
    """Translate a string log level to a Python logging int.

    indigo.server.log()'s level= expects a logging int; a STRING is silently
    ignored and the line is logged as Info. Callers throughout this plugin pass
    string levels ('WARNING'/'ERROR'), so translate here at the single choke point.
    """
    if isinstance(level, str):
        return _LOG_LEVELS.get(level.upper(), logging.INFO)
    return level


def _now_aware():
    """Now, with the local UTC offset attached. Timer expiries are kept this way so
    adding 1 or 24 hours is real elapsed time: a naive local time crossing the
    25 October clock change made a 1-hour boost run 2 hours and a 24-hour force-on 25."""
    return datetime.now().astimezone()


def _as_aware(value):
    """A datetime with an offset; a naive one (older state files) is taken as local."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.astimezone()


def _hour_words(hour):
    """An hour of the day as a person says it: 4 -> "4am", 0 -> "midnight"."""
    hour = int(hour) % 24
    if hour == 0:
        return "midnight"
    if hour == 12:
        return "midday"
    return f"{hour}am" if hour < 12 else f"{hour - 12}pm"


def _and_join(names):
    """["a", "b", "c"] as "a, b and c", the way a person lists things."""
    names = [str(n) for n in names]
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _cached_setpoint(value):
    """A setpoint from setpoint_cache.json as a float, or None when it is not a number:
    text that does not read as one, True or False, NaN or infinity (review 07-12-2026,
    finding 26). Text that does read as a number, "18.5", is taken."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _cached_message(value):
    """A message number from setpoint_cache.json as an int, or None when it is not a
    whole number (finding 26)."""
    number = _cached_setpoint(value)
    if number is None or number != int(number):
        return None
    return int(number)


_OVERRIDE_LENGTH_WORDS = {60: "an hour", 120: "two hours", 240: "four hours"}


def _room_fault_effect():
    """What a room whose check keeps failing is left with, for the fault line (review
    07-12-2026, finding 22). A fault before the room's send means its setting is not
    renewed: a timed one runs out and the Evohome controller's timetable takes over, a
    permanent one stays. Either way the room's window, away and boost rules stop."""
    try:
        timed   = heating_logic._timed_overrides_on()
        minutes = int(heating_logic._OVERRIDE["minutes"])
    except Exception:
        timed, minutes = None, 0
    if timed is None:
        return ("Until it clears, the room may not be set at all, so its window, away and "
                "boost rules may not act.")
    if timed:
        length = _OVERRIDE_LENGTH_WORDS.get(minutes, f"{minutes} minutes")
        return (f"Until it clears, the room may not be set at all: within {length} its last "
                f"setting runs out and the Evohome controller's own timetable takes over, "
                f"without the room's window, away and boost rules.")
    return ("Until it clears, the room may not be set at all: it keeps the last setting the "
            "plugin sent it, without its window, away and boost rules.")


def _local_clock(value, fmt="%H:%M"):
    """Format an expiry in the CURRENT local time, whichever side of a clock change
    it was set on."""
    return _as_aware(value).astimezone().strftime(fmt)


# Settings from earlier versions of the Configure dialog that nothing reads any more.
# Removed once at startup (1.14.0) - among them an old OpenWeatherMap key in plain
# text ("apiKey"). An explicit list, never "anything not in the dialog", so a setting
# a later version adds can never be swept away by this.
_ORPHAN_PREF_KEYS = (
    "alertsLabel", "apiKey", "awayTemp", "bothOutOffset", "debugLabel", "debugLogging",
    "devBathroom", "devBathroomWindow", "devBedroom1", "devBedroom2", "devBedroom3",
    "devConservatory", "devConservatoryDoor", "devConservatoryWindowL",
    "devConservatoryWindowR", "devDiningRoom", "devDiningRoomSlideDoor", "devEnSuite",
    "devEnSuiteWindow", "devHallBedroom", "devHallKitchen", "devLivingRoomDoor",
    "devLivingRoomFront", "devLivingRoomFrontWindow", "devLocalFeelsLike",
    "devLocalHumidity", "devLocalSolarLux", "devLocalTemp", "devLocalWindDirection",
    "devLocalWindGust", "devLocalWindSpeed", "devUtilityRoom", "devUtilityRoomWindow",
    "emailAlertsEnabled", "infoLabel", "latitude", "longitude", "maxRoomTemp",
    "outdoorTempTrigger", "overheatLabel", "overheatMinOffCycles",
    "overheatRateThreshold", "overheatRecoveryThreshold", "overheatTriggerThreshold",
    "overheatUseRadiatorOff", "pushoverEnabled", "radiatorsLabel", "radiatorsOffTemp",
    "recordsLabel", "scheduleFileLabel", "scheduleFilePath", "sensorsLabel",
    "separator1", "separator10", "separator11", "separator2", "separator3",
    "separator4", "separator4b", "separator5", "separator6", "separator7",
    "separator8", "separator9", "tempChangeTolerance", "thresholdsLabel",
    "updateInterval", "updateLabel", "varAvOutTempHi", "varAvOutTempHiTime",
    "varAvOutTempLo", "varAvOutTempLoTime", "varBoost", "varBothOut", "varGuest2",
    "varGuest3", "varHomeAway", "varTempOffset", "variablesLabel", "weatherLabel",
    "windowsLabel",
)


def _log(message, level="INFO"):
    """Log to the Indigo event log, stamped unless Toggle Timestamps has turned it off."""
    indigo.server.log(log_stamp.stamp(message), level=_to_level(level))


def _timetable_entry(room, diff):
    """A room's timetable difference as one stable key entry: the room, then the day,
    the minute and the two temperatures. Room names carry no colon or bar."""
    return f"{room}:{diff[0]}:{diff[1]}:{diff[2]}:{diff[3]}"


def _owm_description(weather_list):
    """OpenWeatherMap's description of the current weather, or "N/A" when the field is
    not the list of dicts One Call 3.0 documents (review 07-12-2026, finding 45)."""
    if isinstance(weather_list, list) and weather_list and isinstance(weather_list[0], dict):
        return str(weather_list[0].get("description", "N/A")).title()
    return "N/A"


def _owm_hour_mm(block):
    """The '1h' figure of OpenWeatherMap's rain or snow block as a float, or None when
    there is none or it cannot be read (finding 45)."""
    if not isinstance(block, dict):
        return None
    value = _safe_float(block.get("1h"), None)
    return value if value is not None and value == value else None


def _wind_compass(degrees):
    """Convert wind bearing (degrees) to 16-point compass label."""
    try:
        labels = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                  "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
        return labels[round(float(degrees) / 22.5) % 16]
    except (ValueError, TypeError):
        return "?"


# ===========================================================================
class Plugin(indigo.PluginBase):
# ===========================================================================

    def __init__(self, plugin_id, plugin_display_name, plugin_version, plugin_prefs):
        super().__init__(plugin_id, plugin_display_name, plugin_version, plugin_prefs)

        # A saved dialog stores this as the string "false"/"true"; bool("false") is
        # truthy, so coerce by value (matching the showDebugInfo coercion) rather than
        # by truthiness. Missing/true -> enabled.
        self.timestamp_enabled = str(plugin_prefs.get("timestampEnabled", True)).strip().lower() \
            not in ("false", "0", "no", "off")
        if install_timestamp_filter:
            self._ts_filter = install_timestamp_filter(self, enabled=self.timestamp_enabled)
        else:
            self._ts_filter = None
        # The same switch for the lines that reach the Event Log without going
        # through self.logger - which is most of them.
        log_stamp.set_enabled(self.timestamp_enabled)

        # Startup banner moved to showPluginInfo on demand (revised 25-May-2026 per Jay).

        # Library check happens here (not startup()) so a missing dependency
        # aborts before any half-initialised state is created.
        self._check_libraries()

        self.debug = str(plugin_prefs.get("showDebugInfo", "false")).lower() == "true"

        # Data directory for JSON persistence and log files
        self.data_dir = self._get_data_dir()

        # ----------------------------------------------------------------
        # All mutable state in self.store (never use global variables)
        # ----------------------------------------------------------------
        self.store = {}

        # Poll timer
        self.store["last_heating_cycle"] = 0.0
        # Requests for a cycle now (actions, menus, saved settings). A counter rather
        # than zeroing last_heating_cycle: a cycle already running sets that marker
        # when it finishes, which wiped a request made while it ran.
        self.store["cycle_requests"]        = 0
        self.store["cycle_requests_served"] = 0

        # Clock hour of the last hourly event-log dump (header + full room
        # table). Tracked by clock hour rather than gating on minute == 0 so
        # the dump cannot be lost to cycle drift — see _run_heating_cycle.
        self.store["last_header_hour"] = None

        # Mode flags (read from Indigo variables each cycle)
        self.store["is_away"]     = False
        self.store["is_boost"]    = False
        self.store["is_both_out"] = False
        self.store["is_guest_2"]  = False
        self.store["is_guest_3"]  = False

        # Timed boost state (new requirement: 1h/2h boost for 4 living rooms)
        self.store["timed_boost_active"]  = False
        self.store["timed_boost_expiry"]  = None   # datetime object or None
        self.store["timed_boost_hours"]   = 0      # 1 or 2
        self.store["timed_boost_started"] = None   # seconds since the epoch, or None
        self.store["boost_started"]       = None   # when the Boost variable went to yes
        self.store["boost_var_read"]      = False  # True once the variable has been read

        # Whole-house summer shut-off: 24h force-on override state.
        # When active, the seasonal lockout yields and normal heating resumes
        # until the expiry datetime, then auto-reverts to summer-off.
        self.store["summer_force_active"] = False
        self.store["summer_force_expiry"] = None   # datetime object or None

        # Once-on-change latch for the summer shut-off status line. Holds the
        # exact sentence last put in the shared Indigo event log, or None when
        # the shut-off is not being announced. The shut-off is a STATE, not an
        # event: it was re-logged once per clock hour, which was 106 of this
        # plugin's 113 event-log lines over the 5 days to 06-09-2026 (about 21
        # identical sentences a day) in a log the whole estate shares. In-memory
        # only, so a plugin restart re-announces once and then stays quiet.
        self.store["summer_lockout_logged"] = None

        # En Suite morning schedule (auto EN_SUITE_MORNING_TEMP 06:00-09:59, cancelled by window open)
        self.store["en_suite_morning_active"]           = False
        self.store["en_suite_morning_cancelled_date"]   = None  # "YYYY-MM-DD"
        self.store["en_suite_morning_cancelled_reason"] = None
        # The floor was switched on ahead of the morning (1.31.0), so that a morning
        # which then does not start still gets its floor switched off.
        self.store["en_suite_floor_early"] = False

        # En Suite drying run — radiator only, independent of the morning schedule
        # above and of the floor heating. Runs inside the summer shut-off, which is
        # why _check_en_suite_drying is ticked rather than driven from the per-room
        # cycle (that cycle is skipped entirely while the shut-off is on).
        self.store["en_suite_drying_active"]         = False
        self.store["en_suite_drying_cancelled_date"] = None  # "YYYY-MM-DD"
        self.store["en_suite_drying_started"]        = None  # ISO timestamp
        self.store["en_suite_drying_start_humidity"] = None  # float or None
        self.store["en_suite_drying_temp"]           = EN_SUITE_DRYING_TEMP
        self.store["en_suite_drying_manual_expiry"]  = None  # datetime or None
        # Warn-once latch for a window contact that cannot be read. Ticking every
        # 30 s would otherwise put ~600 identical warnings in the log across one run.
        self.store["en_suite_window_warned"]         = None

        # The spell of refused radiator settings (audit of batch A2, N3): the spell start
        # its Pushover went for, and what was last saved about it (start, alert, latest
        # refusal).
        self.store["refusal_alert_for"] = None
        self.store["refusal_saved"]     = (None, None, None)

        # Per-room setpoint + message cache (replaces _last_setpoints/_last_messages globals)
        self.store["last_setpoints"] = {}  # {room_name: float}
        self.store["last_messages"]  = {}  # {room_name: int}

        # Per-run log accumulation buffers (replaces _log_buffer/_changes_buffer globals)
        self.store["log_buffer"]     = []
        self.store["changes_buffer"] = []

        # Snow forecast cache (updated each heating cycle)
        self.store["snow_forecast"]  = []

        # Plugin modules — fully initialised in startup()
        self.weather  = None
        self.overheat = None

        # Active event triggers — populated by triggerStartProcessing / triggerStopProcessing
        self.event_triggers = {}

        # Serialises the per-cycle log buffer between the runConcurrentThread cycle
        # and menu-thread callbacks that temporarily swap it (menuForceFullLog), so
        # menu output can't leak into the daily log or clobber a live cycle's lines.
        self._cycle_lock = threading.Lock()

        # Load persisted state from previous run
        self._load_state()

    # -----------------------------------------------------------------------
    # Indigo lifecycle
    # -----------------------------------------------------------------------

    def _run_interval_mins(self):
        """Configured heating-cycle interval in minutes, coerced and clamped to >= 1.

        Config textfields come back as strings (blank after a dialog save), so a bare
        int() would raise on the hot path; a 0 would ZeroDivision the OverheatMonitor
        timers. Route every read of runIntervalMins through here.
        """
        n = _safe_int(self.pluginPrefs.get("runIntervalMins", 5), 5)
        return max(1, n)

    def _event_log_dump_enabled(self):
        """True if the hourly weather header and room table should also be
        echoed into the shared Indigo event log.

        Defaults to FALSE (quiet). In season this dump is by far the largest
        thing this plugin puts in the event log: measured from the dated event
        logs, the day after the hourly gate was fixed in v1.7.0 the plugin went
        from ~210 lines a day to 965-991 a day (24 dumps x ~40 lines), against
        an estate-wide total of about 2,031 lines a day. Every one of those
        lines is already written to this plugin's own daily radiator_<date>.log
        by _flush_log_buffers, so turning the echo off loses nothing - it just
        stops routine narration filling a log the whole house shares. Set the
        checkbox, or use the 'Show Full Weather Log' menu item, to see it."""
        return as_bool(self.pluginPrefs.get("logHourlyDumpToEventLog", False), False)

    def startup(self):
        _log(f"{PLUGIN_NAME} v{PLUGIN_VERSION} starting")
        if secrets_problem():
            _log(f"[Startup] {secrets_problem()} Until it is put right and this plugin is "
                 f"restarted, the plugin uses only what its Configure dialog holds.",
                 level="ERROR")

        run_interval = self._run_interval_mins()
        heating_logic.set_override_minutes(self._override_minutes(self.pluginPrefs))
        heating_logic.set_hand_hold_minutes(self.pluginPrefs.get(
            "handHoldMinutes", heating_logic.HAND_HOLD_DEFAULT_MINS))
        self._apply_floor_settings(self.pluginPrefs)
        self._remove_orphan_prefs()

        # OWM API key: IndigoSecrets.py wins over PluginConfig. A missing key is said
        # once by the weather module below, not again at every heating check.
        owm_key = _SECRETS_OWM_KEY or self.pluginPrefs.get("owmApiKey", "")

        # Resolve Pushover key
        pushover_key = _SECRETS_PUSHOVER_KEY or self.pluginPrefs.get("pushoverUserKey", "")

        # Weather module
        ecowitt_raw    = self.pluginPrefs.get("ecowittDeviceId", "")
        ecowitt_dev_id = _safe_int(ecowitt_raw, None) if ecowitt_raw else None

        lat, lon = _resolve_location(self.pluginPrefs)

        self.weather = WeatherData(
            api_key        = owm_key,
            cache_path     = os.path.join(self.data_dir, "weather_cache.json"),
            lat            = lat,
            lon            = lon,
            bypass         = self.pluginPrefs.get("weatherBypass", False),
            bypass_temp    = _safe_float(self.pluginPrefs.get("weatherBypassTemp"), 6.0),
            ecowitt_dev_id = ecowitt_dev_id,
            # The plugin's own debug switch, read live (audit of batch A4, N3).
            debug_on       = lambda: bool(getattr(self, "debug", False)),
        )
        self.weather.note_key()
        self._warn_if_no_location(owm_key)

        # Overheat monitor
        self.overheat = OverheatMonitor(
            history_path      = os.path.join(self.data_dir, "overheat_history.json"),
            run_interval_mins = run_interval,
        )
        self.overheat.pushover_user_key = pushover_key
        self.overheat.target_drop_holdoff_mins = self._overheat_holdoff_mins(self.pluginPrefs)
        self.overheat.email_address     = (
            _SECRETS_OVERHEAT_EMAIL or self.pluginPrefs.get("alertEmailAddress", "")
        )
        if not self.overheat.email_address:
            _log(
                "No overheat-alert email configured, so alerts go by Pushover only. Set "
                "OVERHEAT_ALERT_EMAIL in IndigoSecrets.py or fill the Alert Email field "
                "in Plugin Preferences to have them emailed as well.",
            )
        # Wire up Indigo plugin events for overheat alert / all-clear
        self.overheat.event_callback    = self._fire_event

        # Validate Indigo variable IDs before first cycle
        if not validate_configuration():
            _log("[Startup] Some Indigo variables or devices are missing. Check the IDs in "
                 "heating_logic.py.", level="WARNING")

        # Set initial device states
        for dev in indigo.devices.iter("self"):
            self._set_device_initial_state(dev)

        _log(f"{PLUGIN_NAME} ready (cycle every {run_interval} min, poll every {POLL_SLEEP_SECS}s)")
        _log(f"[Summer] {self._summer_status_str()}")

        # Seed the once-on-change latch. The line just logged IS this restart's
        # announcement of the shut-off, so the first heating cycle must not say
        # it again - a restart is worth one line in the event log, not two.
        if self._summer_lockout_active():
            self.store["summer_lockout_logged"] = self._summer_lockout_summary()

    def shutdown(self):
        global _heating_log_fh, _changes_log_fh
        _log(f"{PLUGIN_NAME} shutting down")
        for fh in (_heating_log_fh, _changes_log_fh):
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
        _heating_log_fh = None
        _changes_log_fh = None

    def deviceStartComm(self, dev):
        self._set_device_initial_state(dev)

    def deviceStopComm(self, dev):
        pass

    @staticmethod
    def didDeviceCommPropertyChange(oldDevice, newDevice):
        """Suppress unnecessary deviceStopComm/deviceStartComm cycles.

        Devices in this plugin are created and managed internally; there are
        no user-editable pluginProps that justify a comm restart. Returning
        False prevents Indigo from cycling comm on every internal
        replacePluginPropsOnServer write.
        """
        return False

    def _remove_orphan_prefs(self):
        """Drop settings left by earlier versions that nothing reads (names only are
        logged, never values - one of them held an API key)."""
        gone = [k for k in _ORPHAN_PREF_KEYS if k in self.pluginPrefs]
        if not gone:
            return
        for key in gone:
            try:
                del self.pluginPrefs[key]
            except Exception:
                pass
        try:
            self.savePluginPrefs()
        except Exception:
            pass   # outside Indigo (tests) there is no savePluginPrefs
        _log(f"Removed {len(gone)} old settings from earlier versions that nothing uses "
             f"any more, among them an old OpenWeatherMap key stored in plain text.")

    @staticmethod
    def _override_minutes(prefs):
        """How long each setpoint holds, in minutes; 0 = permanent. 120 when unset."""
        minutes = _safe_int(prefs.get("overrideMinutes", 120), 120)
        return minutes if minutes in (0, 60, 120, 240) else 120

    @staticmethod
    def _overheat_holdoff_mins(prefs):
        """Minutes with no overheat judgement after a room's target steps down. 90 when
        the box is blank, never saved or not a number; 0 switches the wait off."""
        return coerce_holdoff_mins(prefs.get("overheatHoldOffMins", TARGET_DROP_HOLDOFF_MINS))

    def validatePrefsConfigUi(self, values_dict):
        """Refuse a Latitude and Longitude that do not make a place: one box filled and
        the other blank, a box that is not a number or is off the globe, or 0,0. Both
        blank is allowed. With a location in IndigoSecrets.py the boxes are not used, so
        they are not checked (review 07-12-2026, finding 3).

        The number and device boxes are checked too (finding 105): they used to be
        coerced without a word, so '-60' in the hand-hold box became 0 (a change held
        until the plan next changes) and a device typed by name dropped the Ecowitt
        sensor. Each refused box is marked with what it needs."""
        location = {} if _secrets_location() is not None else _location_field_errors(values_dict)
        others   = _settings_field_errors(values_dict, _device_exists)
        if not location and not others:
            return True, values_dict
        errors_dict = indigo.Dict()
        for key, message in list(location.items()) + list(others.items()):
            errors_dict[key] = message
        alert = []
        if location:
            alert.append(
                "The weather location needs both a latitude (-90 to 90) and a longitude "
                "(-180 to 180), and 0,0 is open sea. Leave both boxes blank if you do not "
                "use OpenWeatherMap, or set LATITUDE and LONGITUDE in IndigoSecrets.py "
                "instead.")
        if others:
            names = _and_join([_SETTING_NAMES[key] for key in others])
            alert.append(f"{'This setting' if len(others) == 1 else 'These settings'} "
                         f"cannot be used as {'it is' if len(others) == 1 else 'they are'}: "
                         f"{names}. Each marked box says what it needs.")
        errors_dict["showAlertText"] = " ".join(alert)
        return False, values_dict, errors_dict

    def _warn_if_no_location(self, owm_key):
        """Say, at startup and after each Configure save, that OpenWeatherMap has no
        usable location: names the settings, never a value. Quiet without an OWM key,
        which has its own warning, because then nothing is fetched anyway."""
        if not owm_key or not self.weather or self.weather.has_location:
            return
        _log("[Weather] OpenWeatherMap has no usable location, so no weather is fetched "
             "from it. Set both Latitude and Longitude in Configure (owmLatitude and "
             "owmLongitude), or LATITUDE and LONGITUDE in IndigoSecrets.py: a blank, "
             "half-filled, unreadable or 0,0 pair is not used. Until then the outdoor "
             f"temperature comes from the Ecowitt sensor, or the fallback of "
             f"{self.weather.bypass_temp:g} degrees when there is none.", level="WARNING")

    def closedPrefsConfigUi(self, values_dict, user_cancelled):
        if not user_cancelled:
            self.debug = str(values_dict.get("showDebugInfo", "false")).lower() == "true"
            # Re-init modules with new prefs
            if self.weather:
                owm_key = _SECRETS_OWM_KEY or values_dict.get("owmApiKey", "")
                # Re-resolve coordinates (IndigoSecrets wins) and rebuild the request
                # URL, so a changed key OR location takes effect now — not only after
                # a restart (the URL bakes in key+lat+lon at construction time).
                lat, lon = _resolve_location(values_dict)
                self.weather.set_credentials(owm_key, lat, lon)
                self.weather.bypass         = values_dict.get("weatherBypass", False)
                self.weather.bypass_temp    = _safe_float(values_dict.get("weatherBypassTemp", 6.0), 6.0)
                ecowitt_raw                 = values_dict.get("ecowittDeviceId", "")
                self.weather.ecowitt_dev_id = _safe_int(ecowitt_raw, None) if ecowitt_raw else None
                self.weather.note_key()
                self._warn_if_no_location(owm_key)
            if self.overheat:
                self.overheat.pushover_user_key = (
                    _SECRETS_PUSHOVER_KEY or values_dict.get("pushoverUserKey", "")
                )
                self.overheat.email_address = (
                    _SECRETS_OVERHEAT_EMAIL or values_dict.get("alertEmailAddress", "")
                )
                self.overheat.target_drop_holdoff_mins = self._overheat_holdoff_mins(values_dict)
                run_interval = max(1, _safe_int(values_dict.get("runIntervalMins", 5), 5))
                # The six hours and the all-clear's 30 minutes are measured by the
                # clock (review 07-12-2026, finding 42), so only the interval changes.
                self.overheat.run_interval_mins        = run_interval
            heating_logic.set_override_minutes(self._override_minutes(values_dict))
            heating_logic.set_hand_hold_minutes(values_dict.get(
                "handHoldMinutes", heating_logic.HAND_HOLD_DEFAULT_MINS))
            self._apply_floor_settings(values_dict)
            # Force an immediate cycle so any change (interval, sources, alerts)
            # takes effect now rather than at the next scheduled cycle.
            self._request_cycle()

    # -----------------------------------------------------------------------
    # Main polling loop
    # -----------------------------------------------------------------------

    def runConcurrentThread(self):
        while True:
            try:
                self._tick(time.time())
            except self.StopThread:
                raise
            except Exception as e:
                # Per-tick isolation: one transient error (blank pref, deleted
                # variable, a bad zone, a weather edge case) must NOT permanently
                # kill the 24/7 heating loop. Log and carry on to the next tick.
                self.logger.exception(f"[Cycle] Unhandled error in the heating tick, carrying on: {e}")
            try:
                # Keep normal work at 30 seconds, but notice a requested cycle promptly.
                # self.sleep keeps Indigo's shutdown cancellation intact.
                deadline = time.monotonic() + POLL_SLEEP_SECS
                while time.monotonic() < deadline:
                    self.sleep(min(1, max(0, deadline - time.monotonic())))
                    if self.store.get("cycle_requests", 0) != self.store.get("cycle_requests_served", 0):
                        break
            except self.StopThread:
                raise

    def _tick(self, now):
        """Called every POLL_SLEEP_SECS. Dispatches timed tasks."""
        run_interval_secs = self._run_interval_mins() * 60

        # Summer 24h force-on expiry check (every tick) — revert to shut-off.
        # Every per-tick check runs guarded: a fault in one is logged once and cannot stop
        # the others or the heating cycle. Four of them had no guard before 1.25.4 (review
        # finding 5); the other three had their own try but warned every 30 seconds until
        # 1.25.7. Each has its own tag, which is also the key its fault is remembered by.
        self._run_guarded("Summer", "24-hour force-on check",
                          lambda: self._check_summer_force_expiry())

        # En Suite morning auto-start / auto-cancel (every tick for responsiveness)
        self._run_guarded("EnSuiteMorning", "morning check",
                          lambda: self._check_en_suite_morning())

        # En Suite open window -> floor heating off, every tick, whatever the radiator
        # path decided (1.18.1).
        self._run_guarded("EnSuiteWindow", "En Suite window check",
                          lambda: self._check_en_suite_window_interlock())

        # En Suite drying run — every tick, so an opened window ends it within 30 s
        # rather than at the next 5-minute cycle.
        self._run_guarded("EnSuiteDrying", "drying-run check",
                          lambda: self._check_en_suite_drying())

        # Daily check that the Evohome controller's own timetable still matches the plans
        self._run_guarded("Timetable", "timetable check",
                          lambda: self._maybe_check_timetable(datetime.now()))

        # Timed boost expiry check (every tick)
        self._run_guarded("TimedBoost", "boost expiry check",
                          lambda: self._check_timed_boost_expiry())

        # A window or door opening or shutting gets a heating cycle at once (1.22.0),
        # not up to five minutes later.
        self._run_guarded("Windows", "window and door check",
                          lambda: self._check_contacts_changed())

        # Rooms held by hand, for the Heating page (1.29.0): every tick, so a tile shows
        # "held until" within half a minute of the change being confirmed.
        self._run_guarded("HandHolds", "hand-hold record",
                          lambda: self._record_hand_holds())

        # Main heating cycle (time-delta dispatch), or sooner when one was asked for.
        # The request count is read BEFORE the cycle, so a request that arrives while
        # it runs is still outstanding afterwards and gets its own cycle next tick.
        requested = self.store.get("cycle_requests", 0)
        if (now - self.store["last_heating_cycle"] >= run_interval_secs
                or requested != self.store.get("cycle_requests_served", 0)):
            # A cycle that fails is logged once for each different fault, with its
            # traceback, and runs again when it is next due, like any other: the time
            # and the request count are recorded whatever happened (review 07-12-2026,
            # findings 6 and 150). It used to run again on the next 30-second tick, or
            # about every second once a cycle had been asked for, with a full traceback
            # each time.
            minutes = max(1, int(run_interval_secs // 60))
            # Every room in this cycle is judged at this one moment: the overheat rules
            # time themselves by it, not by how many cycles ran (review 07-12-2026,
            # findings 5, 129 and 42).
            self.store["cycle_started"] = now
            try:
                self._run_guarded(
                    "Cycle", "heating cycle", self._run_heating_cycle,
                    after=(f"It runs again at the next heating check, in "
                           f"{minutes} minute{'' if minutes == 1 else 's'}, or sooner if "
                           f"one is asked for."))
            finally:
                self.store["last_heating_cycle"]    = now
                self.store["cycle_requests_served"] = requested

        # Every tick, summer included: one Pushover once radiator settings have been
        # refused for two hours, and one when they get through again.
        self._run_guarded("RefusalAlert", "check on settings reaching Evohome",
                          lambda: self._check_refusal_spell())

    def _run_guarded(self, tag, what, check, after=None):
        """Run one per-tick check so that a fault in it cannot stop the rest of the tick,
        the heating cycle above all. The fault is logged once, with its traceback, and
        again only if it changes; when the check works again that is said once too. Every
        30 seconds a lasting fault would otherwise put 2,880 identical errors a day in the
        shared event log. StopThread is never caught: Indigo uses it to stop the plugin.
        `after` says what happens next, for a step that is not a per-tick check."""
        store  = self.store if isinstance(getattr(self, "store", None), dict) else {}
        faults = store.setdefault("tick_faults", {})
        try:
            check()
        except Exception as e:
            stop = getattr(self, "StopThread", None)
            if isinstance(stop, type) and isinstance(e, stop):
                raise
            key = f"{type(e).__name__}: {e}"
            if faults.get(tag) != key:
                faults[tag] = key
                if after is None:
                    after = (f"The heating cycle carries on; the check is tried again every "
                             f"{POLL_SLEEP_SECS} seconds and this is not repeated unless the "
                             f"fault changes.")
                else:
                    after = f"{after} This is not repeated unless the fault changes."
                _log(f"[{tag}] The {what} failed ({key}). {after}\n{traceback.format_exc()}",
                     level="ERROR")
            return
        if faults.pop(tag, None) is not None:
            _log(f"[{tag}] The {what} is working again.")

    def _check_refusal_spell(self, now=None):
        """One Pushover (and email, where one is set up) when every radiator setting this
        plugin has tried to send has been refused for heating_logic.REFUSAL_ALERT_SECS, for
        any reason, and one when settings are accepted again (audit of batch A2, N3). A
        refused timed setting sends nothing at all, so the rooms lapse to the Evohome
        controller's own timetable and nothing else said so. Sent once per spell: the
        spell's start and whether its alert went are saved, so a restart repeats neither.

        A spell whose alert has not gone ends quietly once nothing has been refused for
        heating_logic.REFUSAL_LAPSE_SECS (audit of batch A3, N3): no all-clear is owed for
        an alert never sent. Once the alert has gone, only an accepted setting ends the
        spell, with its all-clear."""
        now = time.time() if now is None else float(now)
        since, reason = heating_logic.refusal_spell()
        alerted = self.store.get("refusal_alert_for")
        if since is not None and alerted != since:
            latest = heating_logic.refusal_latest()
            latest = since if latest is None else latest
            if now - latest > heating_logic.REFUSAL_LAPSE_SECS:
                heating_logic.end_refusal_spell()
                since, reason = None, None
        if since is None:
            if alerted is not None:
                self.store["refusal_alert_for"] = None
                self._send_refusal_news(
                    "The heating can reach the radiators again",
                    "The heating plugin's radiator settings are reaching Evohome again, so "
                    "open windows, Away and boost change the rooms once more. Nothing "
                    "needs doing.", level="INFO")
        elif alerted != since and now - since >= heating_logic.REFUSAL_ALERT_SECS:
            self.store["refusal_alert_for"] = since
            why = str(reason or "RAMSES ESP could not send it")
            why = why.encode("ascii", "replace").decode("ascii")[:200].rstrip(". ")
            self._send_refusal_news(
                "The heating cannot reach the radiators",
                f"For {_duration_text((now - since) / 3600.0)} the heating plugin has not "
                f"been able to send any radiator setting to Evohome. The last reason given "
                f"was that {why}. Until that is put right the rooms follow the Evohome "
                f"controller's own timetable, which holds the same plans, but open "
                f"windows, Away and boost no longer change them. Check that the RAMSES "
                f"ESP plugin is running and its gateway is connected.", level="WARNING")
        saved = (since, self.store.get("refusal_alert_for"), heating_logic.refusal_latest())
        if saved != self.store.get("refusal_saved", (None, None, None)):
            self.store["refusal_saved"] = saved
            self._save_state()

    def _send_refusal_news(self, title, body, level="INFO"):
        """Say it in the event log, and send it by Pushover and email through the overheat
        monitor's channels, as the overheat alerts go."""
        monitor = getattr(self, "overheat", None)
        pushed = emailed = False
        if monitor is not None:
            pushed  = bool(monitor._send_pushover(title, body,
                                                  priority=0 if level == "WARNING" else -1))
            emailed = bool(monitor._send_email(title, body))
        sent = " and ".join(name for name, ok in (("Pushover", pushed), ("email", emailed))
                            if ok)
        tail = f" Sent by {sent}." if sent else ""
        _log(f"[Heating] {title}. {body}{tail}", level=level)

    def _check_contacts_changed(self):
        """Ask for a heating cycle when any watched window or door has opened or shut
        since the last tick. The first tick only records what is open."""
        now_open = frozenset(dev_id for dev_id, _ in WATCHED_CONTACTS
                             if _contact_is_open(dev_id))
        last = self.store.get("open_contacts")
        self.store["open_contacts"] = now_open
        if last is not None and now_open != last:
            self._request_cycle()

    def _request_cycle(self):
        """Ask for a heating cycle at the next tick, even if one is running now."""
        self.store["cycle_requests"] = self.store.get("cycle_requests", 0) + 1

    # -----------------------------------------------------------------------
    # Heating cycle
    # -----------------------------------------------------------------------

    def _run_heating_cycle(self):
        """Run one heating cycle while holding the cycle lock, so a menu-thread
        buffer swap (menuForceFullLog) can't race the per-cycle log buffer."""
        with self._cycle_lock:
            self._run_heating_cycle_body()

    def _run_heating_cycle_body(self):
        """Execute one full heating cycle across all 12 zones."""
        now_dt  = datetime.now()
        hour    = now_dt.hour
        minute  = now_dt.minute

        # Clear per-run buffers
        self.store["log_buffer"]     = []
        self.store["changes_buffer"] = []

        # ----------------------------------------------------------------
        # Whole-house summer shut-off gate
        # ----------------------------------------------------------------
        # When the seasonal window is active (and no 24h force-on override is
        # running) skip the entire normal cycle: every radiator is held at
        # RADIATORS_OFF_TEMP and the En Suite floor heating is off. The status
        # sentence goes to the shared event log once on change and to this
        # plugin's own log every cycle - see _announce_summer_lockout.
        if self._summer_lockout_active():
            # Reset overheat tracking ONCE on lockout entry: update_room stops being
            # called during lockout, so a room left mid-alert would otherwise keep a
            # stale alert_sent for the whole season.
            if self.overheat and not self.store.get("summer_overheat_cleared"):
                self.overheat.reset_all_tracking()
                self.store["summer_overheat_cleared"] = True
            self._apply_summer_off()
            self._announce_summer_lockout()
            # No hourly header is emitted during the shut-off, so the tracked hour
            # would go stale for the whole season and could still match the hour
            # heating resumes in, silently skipping the first full dump of the
            # season. None guarantees that dump fires on the first in-season cycle.
            self.store["last_header_hour"] = None
            self._run_guarded(
                "HeatingPage", "record for the Heating page",
                lambda: self._save_heating_page(summer=True),
                after="The shut-off carries on, and it is tried again at the next heating check.")
            self._update_controller_device(None, 0.0)
            return

        # Not in summer lockout — re-arm the one-time reset for the next lockout entry.
        self.store["summer_overheat_cleared"] = False
        # Close the once-on-change latch if the season itself has ended.
        self._announce_summer_lockout_end()

        # Read Indigo mode variables
        self._read_mode_variables()

        # Update weather (uses cache if fresh). A fault in it, or in reading the snow
        # forecast, is said once and never stops the cycle (review 07-12-2026, finding
        # 45): the rooms are processed with the weather already loaded.
        then_weather = ("The heating cycle carries on with the weather it already has, "
                        "and it is tried again at the next heating check.")
        if self.weather:
            self._run_guarded("Weather", "weather update", self.weather.update,
                              after=then_weather)

        # Get outdoor temperature and calculate offset
        outdoor_temp  = self.weather.get_outdoor_temp() if self.weather else None
        snow_box      = []
        self._run_guarded("Snow", "reading of the snow forecast",
                          lambda: snow_box.append(self._get_snow_forecast()),
                          after="The heating cycle carries on with no snow boost, and it "
                                "is tried again at the next heating check.")
        snow_forecast = snow_box[0] if snow_box else []
        self.store["snow_forecast"] = snow_forecast
        temp_offset   = calculate_temp_offset(outdoor_temp)
        if snow_forecast and as_bool(self.pluginPrefs.get("snowHeatingEnabled", True), True):
            snow_boost   = _safe_float(self.pluginPrefs.get("snowHeatingBoost", "1.0"), 1.0)
            temp_offset += snow_boost
            # Fire only on rising edge (was no snow last cycle, snow this cycle).
            # The log line follows the same edge: it used to repeat every
            # 5-minute cycle (12 an hour) for as long as snow stayed forecast.
            if not self.store.get("_snow_event_fired"):
                _log(f"[Snow] Snow is forecast, so the heating is raised by {snow_boost:g} "
                     f"degrees while it is.")
                self._fire_event("snowForecastDetected")
                self.store["_snow_event_fired"] = True
        elif not snow_forecast:
            self.store["_snow_event_fired"] = False
        update_variable(VAR_TEMP_OFFSET_ID, temp_offset)

        # Update high/low temperature records, from a real reading only: never the
        # configured fallback, which get_outdoor_temp() gives when there is no reading
        # (review 07-12-2026, finding 54).
        self._update_temp_records(
            self.weather.get_measured_outdoor_temp() if self.weather else None)

        # Hourly full event-log dump (header + full room table). Fire on the
        # FIRST cycle of each new clock hour rather than gating on minute == 0:
        # the cycle is dispatched on a time-delta and drifts ~10-12s/hour, so a
        # minute == 0 gate is missed for whole days once the phase creeps past
        # the :00 boundary. Tracking the clock hour is immune to that drift and
        # to any runIntervalMins value.
        do_hourly = (self.store.get("last_header_hour") != hour)
        if do_hourly:
            # Recorded first and run guarded (review 07-12-2026, finding 6): a header that
            # raised left the hour unrecorded, so every cycle tried it again and none
            # reached the rooms.
            self.store["last_header_hour"] = hour
            self._run_guarded(
                "Header", "hourly log header",
                lambda: self._log_hourly_header(outdoor_temp, temp_offset),
                after="The rooms are still processed, and it is tried again next hour.")

        # Process all 12 rooms
        run_interval = self._run_interval_mins()
        self._process_all_rooms(hour, minute, temp_offset, outdoor_temp, run_interval,
                                force_hourly=do_hourly)
        then = "The heating cycle carries on, and it is tried again at the next heating check."
        self._run_guarded("BoostOutcome", "record of the timed boost's result",
                          self._record_boost_outcome, after=then)

        # Save state
        self.overheat.save_history()
        self._save_setpoint_cache()
        self._run_guarded("HeatingPage", "record for the Heating page",
                          self._save_heating_page, after=then)

        # Write log files
        self._run_guarded("LogFiles", "writing of the plugin's log files",
                          lambda: self._flush_log_buffers(do_hourly), after=then)

        # Update heatingController device states
        self._run_guarded("Controller", "update of the Heating Controller device",
                          lambda: self._update_controller_device(outdoor_temp, temp_offset),
                          after=then)

        if self.debug:
            _log(f"[Debug] Cycle complete at {datetime.now().strftime('%H:%M:%S')}")

    def _safe_process_room(self, **kwargs):
        """Per-room isolation wrapper: one failing zone (missing device, bad sensor
        read) must not abort the remaining zones or the save/flush tail of the cycle.

        A room's fault is logged once, with its traceback, and again only if it changes;
        when the room works again that is said once too (review 07-12-2026, finding 22).
        It used to log one line per room at every heating check, with no traceback,
        calling a lasting fault 'this cycle'. The line says what the room is left with
        meanwhile. StopThread is never caught: Indigo uses it to stop the plugin."""
        room   = kwargs.get("room_name", "?")
        store  = self.store if isinstance(getattr(self, "store", None), dict) else {}
        faults = store.setdefault("room_faults", {})
        try:
            process_room_temperature(**kwargs)
        except Exception as e:
            stop = getattr(self, "StopThread", None)
            if isinstance(stop, type) and isinstance(e, stop):
                raise
            key = f"{type(e).__name__}: {e}"
            if faults.get(room) != key:
                faults[room] = key
                _log(f"[Cycle] {room} could not be checked ({key}), so it is skipped and "
                     f"the other rooms carry on. {_room_fault_effect()} It is tried again "
                     f"at every heating check, and this is not repeated unless the fault "
                     f"changes.\n{traceback.format_exc()}", level="ERROR")
            return
        if faults.pop(room, None) is not None:
            _log(f"[Cycle] {room} is being checked again: its fault has cleared.")

    def _process_all_rooms(self, hour, minute, temp_offset, outdoor_temp, run_interval,
                           force_hourly=False):
        """Dispatch process_room_temperature() for all 12 RAMSES zones.

        force_hourly: when True this is the first cycle of a new clock hour, so
        every room's line is forced to the event log (the hourly full dump),
        regardless of the wall-clock minute.
        """
        guest_2 = self.store["is_guest_2"]
        guest_3 = self.store["is_guest_3"]
        guest_active = guest_2 or guest_3

        # En Suite special rules need access to self.store
        en_suite_rules = functools.partial(en_suite_special_rules, store=self.store)
        # A room's Cancel Timed Boost hold can end during the pass (a change made by hand,
        # Away, a boost or its time being up); saved once afterwards.
        holds_before = dict(self.store.get("cancel_boost_holds") or {})
        # The moment this cycle started, which the overheat rules time themselves by.
        started     = self.store.get("cycle_started")
        cycle_epoch = (started if isinstance(started, (int, float))
                       and not isinstance(started, bool) else time.time())

        common = dict(
            current_hour         = hour,
            current_minute       = minute,
            temp_offset          = temp_offset,
            current_outdoor_temp = outdoor_temp,
            is_away              = self.store["is_away"],
            is_boost             = self.store["is_boost"],
            is_both_out          = self.store["is_both_out"],
            last_setpoints       = self.store["last_setpoints"],
            last_messages        = self.store["last_messages"],
            log_buffer           = self.store["log_buffer"],
            changes_buffer       = self.store["changes_buffer"],
            overheat_monitor     = self.overheat,
            run_interval_mins    = run_interval,
            timed_boost_active   = self.store["timed_boost_active"],
            timed_boost_rooms    = schedules.TIMED_BOOST_ROOMS,
            timed_boost_since    = self.store.get("timed_boost_started"),
            boost_since          = self.store.get("boost_started"),
            cancel_boost_holds   = self.store.setdefault("cancel_boost_holds", {}),
            cancel_boost_since   = self.store.get("cancel_boost_since"),
            force_log_override   = force_hourly,
            # Quiet by default: the hourly table still goes to the plugin's own
            # daily log, just not into the shared estate event log.
            event_log_dump       = self._event_log_dump_enabled(),
            cycle_epoch          = cycle_epoch,
        )

        # 1. Bathroom
        self._safe_process_room(
            room_name      = "Bathroom",
            room_schedule  = schedules.Bathroom,
            guest_schedule = schedules.Bathroom_Guest if guest_active else None,
            window_devices = [DEV_BATHROOM_WINDOW_ID],
            ha_device_id   = DEV_BATHROOM_ID,
            is_guest       = guest_active,
            **common,
        )

        # 2. Bedroom 1
        self._safe_process_room(
            room_name      = "Bedroom 1",
            room_schedule  = schedules.Bedroom_1,
            window_devices = [DEV_BEDROOM_1_WINDOW_ID],
            ha_device_id   = DEV_BEDROOM_1_ID,
            **common,
        )

        # 3. Bedroom 2
        self._safe_process_room(
            room_name      = "Bedroom 2",
            room_schedule  = schedules.Bedroom_2,
            guest_schedule = schedules.Bedroom_2_Guest if guest_2 else None,
            window_devices = [DEV_BEDROOM_2_WINDOW_ID],
            ha_device_id   = DEV_BEDROOM_2_ID,
            is_guest       = guest_2,
            **common,
        )

        # 4. Bedroom 3
        self._safe_process_room(
            room_name      = "Bedroom 3",
            room_schedule  = schedules.Bedroom_3,
            guest_schedule = schedules.Bedroom_3_Guest if guest_3 else None,
            window_devices = [DEV_BEDROOM_3_WINDOW_ID],
            ha_device_id   = DEV_BEDROOM_3_ID,
            is_guest       = guest_3,
            **common,
        )

        # 5. En Suite (with morning schedule special rules + floor heating)
        morning_active = self.store.get("en_suite_morning_active", False)
        self._safe_process_room(
            room_name                  = "En Suite",
            room_schedule              = schedules.En_Suite,
            window_devices             = [DEV_EN_SUITE_WINDOW_ID],
            floor_heat_device          = DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
            special_rules              = en_suite_rules,
            ha_device_id               = DEV_EN_SUITE_ID,
            floor_heat_restore_enabled = (morning_active
                                          or bool(self.store.get("en_suite_floor_early"))),
            overheat_target_override   = self._en_suite_overheat_target(),
            overheat_exempt            = morning_active,
            **common,
        )
        self._note_en_suite_morning_cancelled(morning_active)

        # 6. Conservatory
        self._safe_process_room(
            room_name      = "Conservatory",
            room_schedule  = schedules.Conservatory,
            window_devices = [DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [DEV_GARDEN_DOOR_ID],
            special_rules  = conservatory_special_rules,
            ha_device_id   = DEV_CONSERVATORY_ID,
            **common,
        )

        # 7. Dining Room (garden window/door reduces rather than closes valve)
        self._safe_process_room(
            room_name      = "Dining Room",
            room_schedule  = schedules.Dining_Room,
            window_devices = [DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [DEV_GARDEN_DOOR_ID],
            special_rules  = dining_room_special_rules,
            ha_device_id   = DEV_DINING_ROOM_ID,
            **common,
        )

        # 8. Hall Bedroom
        self._safe_process_room(
            room_name     = "Hall Bedroom",
            room_schedule = schedules.Hall_Bedroom,
            ha_device_id  = DEV_HALL_BEDROOM_ID,
            **common,
        )

        # 9. Hall Kitchen
        self._safe_process_room(
            room_name     = "Hall Kitchen",
            room_schedule = schedules.Hall_Kitchen,
            ha_device_id  = DEV_HALL_KITCHEN_ID,
            **common,
        )

        # 10. Living Room Front
        self._safe_process_room(
            room_name      = "Living Room Front",
            room_schedule  = schedules.Living_Room_Front,
            window_devices = [DEV_LIVING_ROOM_L_WIN_ID, DEV_LIVING_ROOM_R_WIN_ID],
            ha_device_id   = DEV_LIVING_ROOM_FRONT_ID,
            **common,
        )

        # 11. Living Room Door
        self._safe_process_room(
            room_name      = "Living Room Door",
            room_schedule  = schedules.Living_Room_Door,
            window_devices = [DEV_LIVING_ROOM_L_WIN_ID, DEV_LIVING_ROOM_R_WIN_ID],
            ha_device_id   = DEV_LIVING_ROOM_DOOR_ID,
            **common,
        )

        # 12. Utility Room
        self._safe_process_room(
            room_name      = "Utility Room",
            room_schedule  = schedules.Utility_Room,
            window_devices = [DEV_UTILITY_WINDOW_ID],
            door_devices   = [DEV_UTILITY_DOOR_ID],
            ha_device_id   = DEV_UTILITY_ROOM_ID,
            **common,
        )

        if (self.store.get("cancel_boost_holds") or {}) != holds_before:
            with _BOOST_LOCK:
                if not self.store.get("cancel_boost_holds"):
                    self.store["cancel_boost_since"] = None
                self._save_state()

    # -----------------------------------------------------------------------
    # Timed boost
    # -----------------------------------------------------------------------

    def triggerStartProcessing(self, trigger):
        self.event_triggers[trigger.id] = trigger

    def triggerStopProcessing(self, trigger):
        self.event_triggers.pop(trigger.id, None)

    def _fire_event(self, event_id):
        """Fire all Indigo triggers configured for this plugin event."""
        try:
            for trigger in self.event_triggers.values():
                if trigger.pluginTypeId == event_id:
                    indigo.trigger.execute(trigger)
        except Exception as e:
            _log(f"[Events] Could not fire {event_id}: {e}", level="WARNING")

    def _record_boost_outcome(self):
        """After a heating check, save what each timed-boost room was asked for, and
        why a room got less, so the Heating page can say so (1.26.0). Cleared when no
        boost is running, so an old boost's result is never shown for a new one."""
        if not self.store.get("timed_boost_active"):
            if self.store.get("timed_boost_outcome"):
                self.store["timed_boost_outcome"] = {}
                self._save_state()
            return
        rooms = [(dev_id, room) for dev_id, room, _plan in _room_plans()
                 if room in schedules.TIMED_BOOST_ROOMS]
        hand, blocked = {}, {}
        holds = self._current_hand_holds()
        for dev_id, room in rooms:
            if self.store.get("is_away"):
                blocked[room] = "away mode is on"
            elif not heating_logic.timed_boost_wins(room, True, schedules.TIMED_BOOST_ROOMS, False):
                blocked[room] = "its sliding door is shut"
            held = holds.get(str(int(dev_id)))
            if held is not None:
                try:
                    setpoint = float(indigo.devices[dev_id].states.get("setpointHeat"))
                except Exception:
                    setpoint = None
                hand[str(dev_id)] = {"setpoint": setpoint, "until": held.get("until")}
        self.store["timed_boost_outcome"] = boost_outcome(
            rooms, self.store.get("last_setpoints", {}), self.store.get("last_messages", {}),
            schedules.BOOST_TARGETS, _now_aware().isoformat(), hand=hand, blocked=blocked)
        self._save_state()

    def _current_hand_holds(self):
        """Rooms held by hand now. A setting made before a running timed boost started
        is not a hold where the boost decides the room: the boost has replaced it. The
        same goes for one made before Cancel Timed Boost in a room that hold still covers,
        and a room with a window or outside door open is not held either: the open window
        beats the hand setting (review 07-12-2026, findings 20 and 31). Not in the summer
        shut-off, where no window is looked at and the setting has its hour (1.36.0). The
        same rules as the heating cycle, so the page and the radiators agree."""
        is_boost = bool(self.store.get("is_boost"))
        timed    = bool(self.store.get("timed_boost_active"))
        replaced = {}
        if is_boost or timed:
            for room in schedules.BOOST_TARGETS:
                if not heating_logic.boost_wins(room, is_boost, timed,
                                                schedules.TIMED_BOOST_ROOMS,
                                                bool(self.store.get("is_away"))):
                    continue
                since = heating_logic.boost_since_for(
                    room, is_boost, self.store.get("boost_started"), timed,
                    schedules.TIMED_BOOST_ROOMS, self.store.get("timed_boost_started"))
                if since is not None:
                    replaced[room] = since
        cancel_since = self.store.get("cancel_boost_since")
        if isinstance(cancel_since, (int, float)) and not isinstance(cancel_since, bool):
            holds = heating_logic.valid_cancel_holds(self.store.get("cancel_boost_holds"))
            for dev_id, room, _plan in _room_plans():
                if str(dev_id) in holds:
                    replaced.setdefault(room, float(cancel_since))
        open_rooms = set() if self._summer_lockout_active() else self._open_rooms()
        return heating_logic.hand_holds(_room_plans(), indigo.devices,
                                        replaced_before=replaced, open_rooms=open_rooms)

    def _open_rooms(self):
        """The rooms whose radiator an open window or outside door decides now."""
        return {room for room, (windows, doors) in heating_logic.ROOM_CONTACTS.items()
                if any(_contact_is_open(dev_id) for dev_id in windows + doors)}

    def _start_timed_boost(self, hours):
        """Activate timed boost for 1 or 2 hours on TIMED_BOOST_ROOMS."""
        if self._summer_lockout_active():
            _log("[TimedBoost] Ignored, because the whole-house summer shut-off is on. "
                 "Use 'Force Heating On (24h)' first if you need heat now.",
                 level="WARNING")
            return
        with _BOOST_LOCK:
            expiry = _now_aware() + timedelta(hours=hours)
            self.store["cancel_boost_holds"]  = {}
            self.store["cancel_boost_since"]  = None
            self.store["timed_boost_expiry"]  = expiry
            self.store["timed_boost_hours"]   = hours
            self.store["timed_boost_started"] = time.time()
            self.store["timed_boost_outcome"] = {}
            self.store["timed_boost_active"]  = True
            rooms  = _and_join(sorted(schedules.TIMED_BOOST_ROOMS))
            _log(f"[TimedBoost] A {hours}-hour boost has started and ends at "
                 f"{_local_clock(expiry)}. Rooms: {rooms}.")
            self._save_state()
        self._request_cycle()
        self._fire_event("timedBoostStarted")

    def _cancel_timed_boost(self, reason="expired"):
        """End the timed boost. A manual cancel while a boost runs holds every radiator at
        12 until its next plan change, as a plan would: an open window, Away, a boost and
        a change made by hand after the cancel all beat it (see process_room_temperature).

        With no boost running a manual cancel changes nothing (review 07-12-2026,
        findings 27 and 120): it used to turn the whole house down to 12. With the
        summer shut-off or Away on, the boost ends without the 12-degree hold: those
        decide the rooms."""
        manual = reason in ("manual cancel", "menu cancel")
        ended = False
        with (self._cycle_lock if manual else nullcontext()), _BOOST_LOCK:
            was_active = self.store.get("timed_boost_active", False)
            if not was_active and manual:
                _log("[TimedBoost] No timed boost is running, so nothing was cancelled.")
                return
            if reason == "timer expired":
                # Looked at again under the lock: a boost started since the expiry check
                # read the old one is left running.
                expiry = self.store.get("timed_boost_expiry")
                if not was_active or (expiry and _now_aware() < _as_aware(expiry)):
                    return
            ended = was_active
            self.store["timed_boost_active"] = False
            self.store["timed_boost_expiry"] = None
            self.store["timed_boost_hours"] = 0
            self.store["timed_boost_started"] = None
            self.store["timed_boost_outcome"] = {}
            if manual and self._summer_lockout_active():
                self._save_state()
                _log("[TimedBoost] Cancelled. The summer shut-off is on, so the radiators "
                     "stay at 8 degrees.")
            elif manual and self._away_mode_on():
                self._save_state()
                _log("[TimedBoost] Cancelled. Away is on, so the rooms take their Away "
                     "setting rather than 12 degrees.")
            elif manual:
                now = time.time()
                holds = {}
                for dev_id, room, plan in _room_plans():
                    guest = self.store.get("is_guest_2") or self.store.get("is_guest_3")
                    if room == "Bathroom" and guest:
                        plan = schedules.Bathroom_Guest
                    elif room == "Bedroom 2" and self.store.get("is_guest_2"):
                        plan = schedules.Bedroom_2_Guest
                    elif room == "Bedroom 3" and self.store.get("is_guest_3"):
                        plan = schedules.Bedroom_3_Guest
                    holds[str(dev_id)] = heating_logic.next_plan_change(plan, now)
                self.store["cancel_boost_holds"] = holds
                # When the cancel was given: a change made by hand before it is replaced
                # by the hold, and one made after it ends that room's hold.
                self.store["cancel_boost_since"] = now
                # Persist before dispatch so a restart cannot lose the user's intent.
                self._save_state()
                for dev_id in ALL_RADIATOR_IDS:
                    try:
                        dev = indigo.devices[dev_id]
                        end = holds[str(dev_id)]
                        if not heating_logic.send_setpoint(
                                dev, 12.0, until=heating_logic.hold_wire_time(end)):
                            _log(f"[TimedBoost] {dev.name} was not turned down to 12 degrees: "
                                 f"{heating_logic.last_refusal(dev)}. The next heating cycle "
                                 f"tries again.", level="WARNING")
                    except Exception as exc:
                        _log(f"[TimedBoost] Could not turn radiator {dev_id} down to "
                             f"12 degrees: {exc}", level="WARNING")
                self._save_setpoint_cache()
                _log("[TimedBoost] Cancel requested: all radiators are being set to 12 degrees "
                     "until each room's next scheduled temperature change, unless a window is "
                     "open, Away comes on, a boost is asked for or a room is changed by hand.")
            elif was_active:
                self._save_state()
                _log(f"[TimedBoost] Cancelled ({reason}) - rooms reverting to schedule")
                self._log_boost_revert_summary()
        if ended:
            self._fire_event("timedBoostEnded")
        self._request_cycle()

    def _check_timed_boost_expiry(self):
        """Cancel timed boost if its expiry datetime has passed. A boost marked running
        with no end time has nothing that could end it, so it is ended too (review
        07-12-2026, finding 29). _cancel_timed_boost looks again under its lock."""
        if not self.store["timed_boost_active"]:
            return
        expiry = self.store.get("timed_boost_expiry")
        if not expiry or _now_aware() >= _as_aware(expiry):
            self._cancel_timed_boost("timer expired")

    def _log_boost_revert_summary(self):
        """Say which rooms the boost leaves. No temperatures (review 07-12-2026, findings
        33 and 151): what each room gets turns on Away, guests, both-out, its windows,
        hand settings and the overheat rule, which only the next heating check works out,
        and the old list left the Conservatory out."""
        rooms = sorted(schedules.TIMED_BOOST_ROOMS)
        if not rooms:
            return
        back = ("goes back to its plan" if len(rooms) == 1
                else "go back to their plans")
        _log(f"[TimedBoost] {timetable_check.join_names(rooms)} {back} and the usual rules "
             f"at the next heating check.")

    def _end_cancel_holds(self, why, then):
        """End every 12-degree hold from Cancel Timed Boost at once, and say why (review
        07-12-2026, findings 1, 4 and 8). True when there were holds to end."""
        with _BOOST_LOCK:
            if not self.store.get("cancel_boost_holds"):
                return False
            self.store["cancel_boost_holds"] = {}
            self.store["cancel_boost_since"] = None
            self._save_state()
        _log(f"[TimedBoost] {why}, so the 12-degree hold from Cancel Timed Boost has ended "
             f"and {then}.")
        return True

    # -----------------------------------------------------------------------
    # Whole-house summer shut-off
    # -----------------------------------------------------------------------

    def _summer_enabled(self):
        """True if the summer shut-off feature is switched on in prefs."""
        return str(self.pluginPrefs.get("summerLockoutEnabled", True)).lower() in ("true", "1", "yes")

    def _summer_window(self):
        """Return (start_month, start_day, on_month, on_day) from prefs, coerced.

        Config values round-trip as strings after a dialog save, so every read
        is funnelled through _safe_int with a sensible default."""
        start_m = _safe_int(self.pluginPrefs.get("summerOffStartMonth", 6),  6)
        start_d = _safe_int(self.pluginPrefs.get("summerOffStartDay",   1),  1)
        on_m    = _safe_int(self.pluginPrefs.get("summerOnMonth",       9),  9)
        on_d    = _safe_int(self.pluginPrefs.get("summerOnDay",        30), 30)
        return start_m, start_d, on_m, on_d

    def _summer_window_active(self):
        """True when the feature is enabled AND today falls inside the seasonal
        off-window, IGNORING any 24h force-on override.

        Separate from _summer_lockout_active because the two answer different
        questions: "is the season on?" versus "is the shut-off being enforced
        this minute?". A force-on makes the second False while the first stays
        True, and only the first should close the once-on-change latch - the
        force-on logs its own START and END lines."""
        if not self._summer_enabled():
            return False
        start_m, start_d, on_m, on_d = self._summer_window()
        return is_within_summer_off(datetime.now().date(), start_m, start_d, on_m, on_d)

    def _summer_lockout_active(self):
        """True when the whole-house shut-off should be enforced right now:
        feature enabled, today inside the off-window, and no 24h force override."""
        if self.store.get("summer_force_active"):
            return False
        return self._summer_window_active()

    def _summer_hold_until(self, today=None):
        """Midnight at the start of the day heating is due back, as "YYYY-MM-DD HH:MM":
        the end of every summer hold, so the house goes back to its timetable then even
        if Indigo is not running."""
        _, _, on_m, on_d = self._summer_window()
        today = today or datetime.now().date()
        for year in (today.year, today.year + 1):
            try:
                day = datetime(year, on_m, on_d)
            except ValueError:
                continue
            if day.date() > today:
                return day.strftime("%Y-%m-%d %H:%M")
        return (datetime.combine(today, datetime.min.time()) + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")

    def _summer_on_date_str(self):
        _, _, on_m, on_d = self._summer_window()
        abbr = _MONTH_ABBR[on_m] if 1 <= on_m <= 12 else str(on_m)
        return f"{on_d} {abbr}"

    def _summer_off_start_str(self):
        start_m, start_d, _, _ = self._summer_window()
        abbr = _MONTH_ABBR[start_m] if 1 <= start_m <= 12 else str(start_m)
        return f"{start_d} {abbr}"

    def _summer_status_str(self):
        """One-line human-readable summary of the summer shut-off state."""
        if not self._summer_enabled():
            return "Summer shut-off DISABLED: heating follows the normal schedule all year"
        if self.store.get("summer_force_active"):
            exp = self.store.get("summer_force_expiry")
            if exp:
                secs = max(0, (_as_aware(exp) - _now_aware()).total_seconds())
                hrs  = int(secs // 3600)
                mins = int((secs % 3600) // 60)
                return (f"FORCED ON: full heating for {hrs}h {mins}m more "
                        f"(reverts to summer shut-off {_local_clock(exp, '%a %d %b %H:%M')})")
            return "FORCED ON: full heating (24h override)"
        if self._summer_lockout_active():
            return (f"Summer shut-off ACTIVE: all radiators off, "
                    f"heating resumes {self._summer_on_date_str()}")
        return (f"In season: heating normal. Summer shut-off runs "
                f"{self._summer_off_start_str()} to {self._summer_on_date_str()}")

    def _summer_lockout_summary(self):
        """The one-line summary of an ACTIVE whole-house shut-off.

        Kept as its own method so the cycle, the startup seed and the tests all
        compare the same sentence - the latch works by string equality, so a
        second copy of this text would re-announce on every cycle."""
        return (f"[Summer] Whole-house heating OFF for summer: all radiators "
                f"at {RADIATORS_OFF_TEMP:.0f} degrees, En Suite floor heat off. "
                f"Resumes {self._summer_on_date_str()}.")

    def _announce_summer_lockout(self):
        """Record the active shut-off: event log ONCE per change, own log always.

        The shared Indigo event log is the estate's dashboard and this sentence
        was being re-logged once per clock hour - about 21 identical lines a day,
        106 of this plugin's 113 lines over the 5 days to 06-09-2026. It states a
        SEASON, so it belongs in the event log when the shut-off starts (or when
        its wording changes, e.g. the resume date is edited in prefs) and nowhere
        else. self.logger.debug still writes it every cycle to the plugin's own
        log file, which does not echo to the event log, so nothing is lost."""
        summary = self._summer_lockout_summary()
        self.logger.debug(summary)
        if self.store.get("summer_lockout_logged") != summary:
            _log(summary)
            self.store["summer_lockout_logged"] = summary

    def _announce_summer_lockout_end(self):
        """Announce the end of the shut-off once, and disarm the latch.

        Only fires when the SEASON has ended (or the feature was switched off).
        A 24h force-on also stops the lockout being enforced, but it already
        logs its own START and END lines, so the latch is deliberately left
        armed through it - otherwise ending a force-on would put the shut-off
        summary back in the event log a second time."""
        if not self.store.get("summer_lockout_logged"):
            return
        if self._summer_window_active():
            return
        _log("[Summer] Summer shut-off ENDED - normal heating resumed.")
        self.store["summer_lockout_logged"] = None

    def _record_hand_holds(self):
        """Save which rooms are being left alone because somebody set them by hand, and
        until when, so the Heating page can say so on each tile (1.29.0), and how long
        such a change is held, for the words beside its buttons (1.35.10). Written only
        when one of them changes: this runs every tick. The length alone is not written
        over a saved state that could not all be read, nor while the floor heating still
        has to be switched off after a restart: until then only the file knows of it."""
        holds   = self._current_hand_holds()
        minutes = heating_logic.hand_hold_minutes()
        waits   = self.store.get("state_not_restored") or self.store.get("en_suite_floor_restore")
        if (holds != self.store.get("hand_holds", {})
                or (minutes != self.store.get("hand_hold_minutes") and not waits)):
            self.store["hand_holds"]        = holds
            self.store["hand_hold_minutes"] = minutes
            self._save_state()

    def _apply_summer_off(self):
        """Hold every radiator at RADIATORS_OFF_TEMP and turn the En Suite floor
        heating off. Idempotent — only writes a TRV when its setpoint differs
        from the off temperature or its zone mode has drifted, mirroring the
        W 2349 decision in process_room_temperature() to avoid RAMSES spam.

        The En Suite is the one exception: while its drying run is live it is held
        at the drying temperature instead of the off temperature. Without that this
        method would push 8 degC back over the run every five minutes, which is
        exactly why the run could not have been a Python Script."""
        drying = self.store.get("en_suite_drying_active", False)
        try:
            plans = {dev_id: (room, hours) for dev_id, room, hours in _room_plans()}
        except (AttributeError, NameError):
            plans = {}   # no plan to hand: a hold made by hand then lasts until midnight
        hold_end = self._summer_hold_until()
        sent_any = False
        for dev_id in ALL_RADIATOR_IDS:
            try:
                dev = indigo.devices[dev_id]
            except Exception as e:
                _log(f"[Summer] Radiator {dev_id} not found: {e}", level="WARNING")
                continue
            room, hours = plans.get(dev_id, (dev.name, [0] * 24))
            # The Conservatory's shut sliding door beats a change made by hand in summer
            # too (review 07-12-2026, finding 30), as it does in the heating cycle.
            if heating_logic.door_shut_beats_hand(room, dev):
                heating_logic.announce_door_beat(
                    room, dev, hours, then="puts it back to 8 degrees for the summer")
            elif heating_logic.check_manual_hold(room, dev, hours):
                continue
            target = RADIATORS_OFF_TEMP
            if drying and dev_id == DEV_EN_SUITE_ID:
                target = self._en_suite_run_temp()
            setpoint_str = dev.states.get("setpointHeat", "0")
            available    = setpoint_str not in (None, "null", "None", "", "unavailable", "unknown")
            try:
                before = float(setpoint_str) if available else None
            except (ValueError, TypeError):
                before = None
            # The 8 degC hold ends by itself on the day heating is due back (1.16.0),
            # so a stopped Indigo can neither heat the house in summer nor leave it
            # cold into the winter. The drying target is a normal two-hour setting.
            is_drying = drying and dev_id == DEV_EN_SUITE_ID
            until     = None if is_drying else hold_end
            changed   = (before is None) or (abs(before - target) > TEMP_CHANGE_TOLERANCE)
            if changed or heating_logic.needs_override_refresh(dev, until=until):
                sent_any = True
                try:
                    if heating_logic.send_setpoint(dev, target, until=until):
                        self.store.pop("summer_refusal_logged", None)
                    else:
                        # Said once per reason, not for every radiator every cycle: with
                        # RAMSES ESP stopped that was 12 lines each five minutes (1.25.2).
                        why = heating_logic.last_refusal(dev)
                        if self.store.get("summer_refusal_logged") != why:
                            self.store["summer_refusal_logged"] = why
                            _log(f"[Summer] {dev.name} was not set to {target:.0f} degrees: "
                                 f"{why}. Every radiator is tried again each cycle.",
                                 level="WARNING")
                except Exception as e:
                    _log(f"[Summer] Could not set radiator {dev.name} to "
                         f"{target:.0f}degC: {e}", level="WARNING")
        # Keep the record of what was sent across a restart (1.19.0); the heating
        # cycle that normally saves it does not run during the shut-off.
        if sent_any:
            try:
                self._save_setpoint_cache()
            except Exception as e:
                _log(f"[Summer] Could not save the setpoint cache: {e}", level="WARNING")

        # En Suite floor heating off, through its thermostat (1.21.0). Sends nothing
        # while the thermostat already reports Off, so this per-tick call is quiet.
        try:
            heating_logic.floor_heat_off("summer shut-off")
        except Exception as e:
            _log(f"[Summer] Could not turn off En Suite floor heat: {e}", level="WARNING")

        # Clear any lingering En Suite morning mode so it can't fight the lockout
        if self.store.get("en_suite_morning_active") or self.store.get("en_suite_floor_early"):
            self.store["en_suite_morning_active"] = False
            self.store["en_suite_floor_early"]    = False
            self._save_state()

    def _start_summer_force(self, hours=24):
        """Start a 24h force-on: suspend the summer shut-off and resume fully
        normal heating until the expiry, then auto-revert."""
        if not self._summer_enabled():
            _log("[Summer] Force-on requested but the summer shut-off feature is "
                 "disabled, so there is nothing to override.", level="WARNING")
            return
        expiry = _now_aware() + timedelta(hours=hours)
        self.store["summer_force_active"] = True
        self.store["summer_force_expiry"] = expiry
        _log(f"[Summer] Force-on START: full heating restored for {hours}h, "
             f"reverts to summer shut-off at {_local_clock(expiry, '%a %d %b %H:%M')}")
        self._save_state()
        self._fire_event("summerForceStarted")
        # Apply normal heating immediately rather than waiting for the next cycle
        self._request_cycle()

    def _cancel_summer_force(self, reason="expired"):
        """End the 24h force-on and (if still in-window) re-assert the shut-off."""
        if self.store.get("summer_force_active"):
            self.store["summer_force_active"] = False
            self.store["summer_force_expiry"] = None
            _log(f"[Summer] Force-on END ({reason}). {self._summer_status_str()}")
            self._save_state()
            self._fire_event("summerForceEnded")
            # Re-evaluate immediately so the lockout re-applies this cycle
            self._request_cycle()

    def _check_summer_force_expiry(self):
        """Cancel the 24h force-on once its expiry datetime has passed."""
        if not self.store.get("summer_force_active"):
            return
        exp = self.store.get("summer_force_expiry")
        if exp and _now_aware() >= _as_aware(exp):
            self._cancel_summer_force("24h timer expired")

    def _log_summer_status(self):
        """Log the current summer shut-off status (menu / on-demand)."""
        _log("=== Summer Shut-off Status ===")
        _log(f"  {self._summer_status_str()}")
        _log(f"  Off window:   {self._summer_off_start_str()} -> {self._summer_on_date_str()} "
             f"(heating returns on the end date)")
        _log(f"  Enabled:      {self._summer_enabled()}")
        _log(f"  Lockout now:  {self._summer_lockout_active()}")
        _log(f"  Force active: {self.store.get('summer_force_active', False)}")

    # -----------------------------------------------------------------------
    # En Suite drying run
    # -----------------------------------------------------------------------
    # Radiator only. The floor heating is CliveS's to switch by hand and nothing
    # here touches it. Ticked every POLL_SLEEP_SECS rather than driven from the
    # per-room cycle, because (a) an opened window then ends the run within 30 s
    # instead of up to five minutes, and (b) the per-room cycle does not run at all
    # during the summer shut-off, which the drying run is deliberately exempt from.
    # -----------------------------------------------------------------------

    @staticmethod
    def _hour_in_window(hour, start, end):
        """True when `hour` falls inside [start, end).

        A window that crosses midnight (start > end) needs `hour >= start or
        hour < end`. The obvious `start <= hour < end` is FALSE for every hour of
        such a window, so setting 22 -> 6 would silently CLOSE the run rather than
        widen it, with nothing logged and nothing to see.
        """
        if start == end:
            return False
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _en_suite_drying_enabled(self):
        return as_bool(self.pluginPrefs.get("enSuiteDryingEnabled", True), True)

    def _en_suite_drying_window(self):
        """(start_hour, end_hour) for the drying run, guarded against junk prefs."""
        start = _safe_int(self.pluginPrefs.get("enSuiteDryingStartHour"), EN_SUITE_DRYING_START_HOUR)
        end   = _safe_int(self.pluginPrefs.get("enSuiteDryingEndHour"),   EN_SUITE_DRYING_END_HOUR)
        if start is None or not 0 <= start <= 23:
            start = EN_SUITE_DRYING_START_HOUR
        if end is None or not 0 <= end <= 23:
            end = EN_SUITE_DRYING_END_HOUR
        return start, end

    def _en_suite_drying_temp(self):
        """The drying target, clamped to something it is sane to ask a radiator for."""
        target = _safe_float(self.pluginPrefs.get("enSuiteDryingTemp"), EN_SUITE_DRYING_TEMP)
        return max(RADIATORS_OFF_TEMP, min(target, 26.0))

    def _en_suite_run_temp(self):
        """The temperature the running drying run holds: the one it started with, kept in
        store["en_suite_drying_temp"] and saved with the run, which en_suite_special_rules
        asks the radiator for (review 07-12-2026, finding 56). Every reader of a running
        run uses this one, so a setting changed mid-run, or a restart, cannot split them.
        The setting when none is on record."""
        saved = self.store.get("en_suite_drying_temp")
        if _is_number(saved):
            return max(RADIATORS_OFF_TEMP, min(float(saved), 26.0))
        return self._en_suite_drying_temp()

    def _en_suite_drying_max_outdoor(self):
        """Only dry the room below this outdoor temperature. None means no limit.

        0 is the "no limit" token rather than a real threshold: nobody wants a drying
        run that fires only below freezing, and a blank or junk pref must not silently
        become one.
        """
        raw = _safe_float(self.pluginPrefs.get("enSuiteDryingMaxOutdoor"),
                          EN_SUITE_DRYING_MAX_OUTDOOR)
        if raw is None or raw <= 0:
            return None
        return min(raw, 30.0)

    def _en_suite_drying_room_limit(self):
        """Start a run when the room is colder than this. None means leave the room
        temperature out of it, which is the rule as it was before 1.17.0."""
        raw = _safe_float(self.pluginPrefs.get("enSuiteDryingRoomBelow"),
                          EN_SUITE_DRYING_ROOM_BELOW)
        if raw is None or raw <= 0:
            return None
        return min(raw, 26.0)

    def _say_no_run_once(self, today, text):
        """One line a day saying why no run has started. Saved, so a restart does not
        repeat it."""
        if self.store.get("en_suite_drying_warm_date") == today:
            return
        self.store["en_suite_drying_warm_date"] = today
        self._save_state()
        _log(f"[EnSuiteDrying] No drying run so far today: {text}")

    def _en_suite_drying_start_reason(self, today):
        """Why a run may start now, in words for the log, or None when it may not.

        CliveS, 30-09-2026, after a 17 degC morning left the room at 17.8 with no run:
        use the temperature inside as well as outside, so it comes on when the room is
        cold and stays off when it is warm. In order:

          1. The room is already at the temperature the run would hold: no run. The
             radiator would not open anyway, and a "started" line would be untrue.
          2. The room is colder than its limit: run, whatever the weather. A cold room
             is its own evidence, so this needs no outdoor reading.
          3. Otherwise the outdoor rule decides, as before.

        With no room reading worth trusting, only step 3 applies.
        """
        target     = self._en_suite_drying_temp()
        room_limit = self._en_suite_drying_room_limit()
        room       = self._en_suite_room_temp()[0] if room_limit is not None else None
        if room is not None and room >= target:
            self._say_no_run_once(
                today, f"the En Suite is already at {room:.1f}degC, and a run would "
                       f"only hold it at {target:.0f}degC.")
            return None
        if room is not None and room < room_limit:
            return "the room is cold"
        if self._en_suite_drying_max_outdoor() is None:
            return "the morning schedule"
        if self._en_suite_drying_cold_enough(today, room, room_limit):
            return "it is cold outside"
        return None

    def _en_suite_drying_cold_enough(self, today, room=None, room_limit=None):
        """Is it cold enough outside to be worth heating the room dry?

        CliveS, 15-09-2026, after watching a run heat the room for three and a half
        hours on a 16.9 degC morning: only turn the radiator on "when the outside temp
        goes below 12c".

        NO READING MEANS NO RUN, and that is deliberately the OPPOSITE of the
        warm-morning skip twenty lines down, which proceeds when the temperature is
        unknown. The two differ because the rules differ in kind: that one CANCELS a
        schedule when it is definitely warm, so the schedule is the default; this one
        permits a run ONLY when it is definitely cold, so evidence is the precondition.
        Running without a reading would defeat the whole point of the gate.

        A feature that silently stops is worse than one that misbehaves loudly, so a
        skip for want of a reading is logged as a WARNING once a day — enough for
        Log_Error_Watch to record it and for the status menu to show it, without a line
        every thirty seconds.
        """
        limit = self._en_suite_drying_max_outdoor()
        if limit is None:
            return True

        outdoor = self._en_suite_drying_outdoor_temp()
        if outdoor is None:
            if self.store.get("en_suite_drying_no_outdoor_date") != today:
                self.store["en_suite_drying_no_outdoor_date"] = today
                self._save_state()
                _log("[EnSuiteDrying] No outdoor temperature to hand, so the run is "
                     f"held: it only starts below {limit:.0f}degC and that cannot be "
                     "confirmed.", level="WARNING")
            return False

        if outdoor >= limit:
            # Said once a day (1.16.1): a skip for mild weather used to write nothing,
            # so a morning with no run had no line anywhere to explain it.
            _, end = self._en_suite_drying_window()
            if room is None or room_limit is None:
                self._say_no_run_once(
                    today, f"it is {outdoor:.1f}degC outside and a run only starts below "
                           f"{limit:.0f}degC. One will still start if it gets colder "
                           f"before {end}:00.")
            else:
                self._say_no_run_once(
                    today, f"the En Suite is at {room:.1f}degC and it is {outdoor:.1f}degC "
                           f"outside. A run starts when the room is below "
                           f"{room_limit:.0f}degC or it is below {limit:.0f}degC outside, "
                           f"and one will still start if either happens before {end}:00.")
            return False
        return True

    def _en_suite_drying_outdoor_temp(self):
        """A MEASURED outdoor temperature for the drying run's cold gate, or None.

        Never the configured fallback temperature. get_outdoor_temp() returns that
        fallback (6 degC to start with) when there is no reading, and 6 is below every
        limit on offer, so a house with no reading ran every morning whatever the
        weather - the opposite of what the setting promises.

        The summer shut-off skips the heating cycle, and with it the OpenWeatherMap
        refresh, so a house without an Ecowitt sensor had no fresh reading all
        summer. When there is no reading this asks the weather module to refresh, at
        most once every five minutes: it answers from its 15-minute cache when it can,
        so this costs no more calls than the heating season does.
        """
        if not self.weather:
            return None
        outdoor = self.weather.get_measured_outdoor_temp()
        if outdoor is not None:
            return outdoor
        now_ts = time.time()
        if now_ts - self.store.get("en_suite_drying_weather_tried", 0.0) < 300:
            return None
        self.store["en_suite_drying_weather_tried"] = now_ts
        try:
            self.weather.update()
        except Exception as e:
            _log(f"[EnSuiteDrying] Weather refresh raised {type(e).__name__}: {e}",
                 level="WARNING")
            return None
        return self.weather.get_measured_outdoor_temp()

    def _away_mode_on(self):
        """Read the Away variable now. The heating cycle's copy in self.store is not
        refreshed during the summer shut-off, which is when the drying run runs. Read
        the same way as the heating cycle reads it (_mode_flag)."""
        return _mode_flag(get_variable_value(VAR_HOME_AWAY_ID, "false"))

    def _en_suite_humidity(self):
        """The En Suite humidity, or None when no reading is worth trusting."""
        return self._en_suite_sensor_reading("humidity", EN_SUITE_HUMIDITY_VALID_RANGE)

    def _en_suite_room_temp(self):
        """(temperature, where it came from), or (None, None) when there is no reading
        worth trusting.

        The room sensor first, because it reads the air in the room. When it has
        nothing fresh to say, the radiator valve's own reading, which sits about half
        a degree lower at rest (measured 13 to 30-09-2026) and so leans towards
        starting a run. A valve RAMSES ESP has not heard for ZONE_STALE_MINUTES, or
        whose last contact cannot be read, does not count: an old reading is not
        evidence that the room is cold now.
        """
        value = self._en_suite_sensor_reading("temperature", EN_SUITE_ROOM_TEMP_VALID_RANGE)
        if value is not None:
            return value, "sensor"
        try:
            dev = indigo.devices[DEV_EN_SUITE_ID]
            if not dev.enabled:
                return None, None
            age = heating_logic.zone_reading_age_minutes(dev)
            if age is None or age > heating_logic.ZONE_STALE_MINUTES:
                return None, None
            value = float(dev.states.get("temperatureInput1"))
        except Exception:
            return None, None
        low, high = EN_SUITE_ROOM_TEMP_VALID_RANGE
        return (value, "valve") if low <= value <= high else (None, None)

    @staticmethod
    def _sensor_age_mins(dev, now_epoch=None):
        """Minutes since the sensor itself last reported, or None when that is not known.

        Its own lastSeen where it has one (review 07-12-2026, finding 57): Zigbee2MQTT
        Bridge writes zigbee2mqtt's last_seen there as local wall time with no offset,
        so it is read as house time, the same way a window contact's lastSeen is, and
        the night the clocks go back cannot make an old report look an hour newer.
        Indigo moves lastSuccessfulComm on any state write, and the bridge writes its
        health counters to every device on each health report, so a sensor that had
        stopped reporting could still look recently heard. lastSuccessfulComm only when
        there is no lastSeen that can be read. `now_epoch` is for tests."""
        seen = str(dev.states.get("lastSeen", "") or "").strip()
        if seen:
            try:
                when = datetime.strptime(seen[:19], "%Y-%m-%d %H:%M:%S")
            except (TypeError, ValueError):
                when = None
            if when is not None:
                if now_epoch is None:
                    now_epoch = heating_logic._now_epoch()
                return heating_logic._local_text_age_minutes(when, now_epoch)
        last = getattr(dev, "lastSuccessfulComm", None)
        if last is None:
            return None
        try:
            return (datetime.now() - last).total_seconds() / 60.0
        except TypeError:
            return None

    def _en_suite_sensor_reading(self, state, valid_range):
        """One state of the En Suite room sensor as a float, or None.

        Humidity only describes what a run achieved; the temperature helps decide
        whether one starts (1.17.0), and a missing one falls back to the valve. None is
        returned - never a number - when the device is missing, disabled, its owning
        plugin is stopped, zigbee2mqtt reports it offline, its last report (see
        _sensor_age_mins) is older than EN_SUITE_HUMIDITY_MAX_AGE_MINS, or the value sits outside
        valid_range. A zigbee sensor holds its last value for ever
        once it drops off the mesh, and a state that has never been written reads
        0.0 - this device logged exactly that four seconds before its first real
        report on 12-09-2026 - so neither an absent nor a stale reading may pass
        itself off as dry air.
        """
        raw    = self.pluginPrefs.get("enSuiteHumidityDeviceId", "")
        dev_id = _safe_int(raw, None) if str(raw).strip() else None
        if dev_id is None:
            return None
        try:
            dev = indigo.devices[dev_id]
        except Exception:
            return None
        if not dev.enabled:
            return None
        try:
            owner = indigo.server.getPlugin(dev.pluginId)
            if owner.isInstalled() and not owner.isRunning():
                return None
        except Exception:
            pass
        if str(dev.states.get("availability", "online")).strip().lower() == "offline":
            return None
        age_mins = self._sensor_age_mins(dev)
        if age_mins is None or age_mins > EN_SUITE_HUMIDITY_MAX_AGE_MINS:
            return None
        try:
            value = float(dev.states.get(state))
        except (TypeError, ValueError):
            return None
        low, high = valid_range
        return value if low <= value <= high else None

    def _warn_window_once(self, message):
        """Log a window-sensor problem once, and again only when it changes.

        The run is checked every 30 s, so an unlatched warning would put roughly 600
        identical lines in the log across a single five-hour run.
        """
        if message is None:
            self.store["en_suite_window_warned"] = None
            return
        if self.store.get("en_suite_window_warned") == message:
            return
        self.store["en_suite_window_warned"] = message
        _log(f"[EnSuiteDrying] The drying run is held off because {message}.", level="WARNING")

    def _en_suite_window_is_shut(self):
        """True only when the window contact positively reports SHUT.

        Read through heating_logic.contact_reading, the one reader every contact goes
        through (review 07-12-2026, findings 7, 58 and 116), with the owning plugin
        checked as well. Ordinary heating treats an unknown window as shut; here an
        unknown reading stops the run, because an unreadable sensor would leave the
        radiator at the drying temperature into an open window for five hours. Heating
        the garden is the expensive error and a damp towel is the cheap one, so a
        doubtful read stops the run - and warns, because a guard that silently switches
        a feature off is worse than one that fails loudly.
        """
        state, why = heating_logic.contact_reading(DEV_EN_SUITE_WINDOW_ID, check_owner=True)
        if state == "unknown":
            self._warn_window_once(f"its window sensor {why}")
            return False
        self._warn_window_once(None)
        return state == "shut"

    def _warn_floor_window_once(self, why):
        """Say once that the floor heating is kept off because the En Suite window
        sensor cannot be read, and once when it can again (review 07-12-2026, finding
        58). `why` finishes "the sensor ..."; None means the sensor reads again."""
        before = self.store.get("en_suite_floor_window_warned")
        if why is None:
            if before:
                self.store["en_suite_floor_window_warned"] = None
                _log("[EnSuiteWindow] The En Suite window sensor is reporting again, so the "
                     "floor heating follows the morning schedule again.")
            return
        if before == why:
            return
        self.store["en_suite_floor_window_warned"] = why
        _log(f"[EnSuiteWindow] The En Suite window sensor {why}, so the floor heating is "
             f"kept off until it reports again: an open window could not be seen.",
             level="WARNING")

    @staticmethod
    def _drying_points(n):
        """"1 point" or "N points" - a bare {n:.0f} says "1 points" at 0.6."""
        return "1 point" if round(abs(n)) == 1 else f"{abs(n):.0f} points"

    @classmethod
    def _drying_humidity_sentence(cls, before, after):
        """One plain-English sentence about what the run did to the humidity."""
        if before is None and after is None:
            return "There was no humidity reading at either end, so there is nothing to compare."
        if before is None:
            return (f"The room is at {after:.0f}% humidity now, but there was no reading "
                    f"when the run began.")
        if after is None:
            return f"It began at {before:.0f}% humidity and there is no reading now."
        change = before - after
        if round(change) == 0:
            return f"Humidity held at about {after:.0f}%, so the run made no measurable difference."
        if change > 0:
            return (f"Humidity fell from {before:.0f}% to {after:.0f}%, so the room dried out "
                    f"by {cls._drying_points(change)}.")
        return (f"Humidity rose from {before:.0f}% to {after:.0f}%, so the room got damper "
                f"by {cls._drying_points(change)}.")

    def _start_en_suite_drying(self, reason="the morning schedule", manual_minutes=None):
        """Begin a drying run and push the setpoint out on the next tick."""
        if self.store.get("en_suite_drying_active"):
            return
        humidity = self._en_suite_humidity()
        target   = self._en_suite_drying_temp()
        _, end   = self._en_suite_drying_window()
        self.store["en_suite_drying_active"]         = True
        self.store["en_suite_drying_started"]        = datetime.now().isoformat(timespec="seconds")
        self.store["en_suite_drying_start_humidity"] = humidity
        self.store["en_suite_drying_temp"]           = target
        self.store["en_suite_drying_manual_expiry"]  = (
            _now_aware() + timedelta(minutes=manual_minutes) if manual_minutes else None
        )
        if manual_minutes:
            until = f"for the next {manual_minutes} minutes"
        else:
            until = f"until {end}:00"
        damp = (f"The room is at {humidity:.0f}% humidity."
                if humidity is not None else "There is no humidity reading to hand.")
        # The outdoor reading that let this run start, recorded so the threshold can be
        # judged later from real mornings rather than from memory.
        outdoor = self.weather.get_measured_outdoor_temp() if self.weather else None
        if outdoor is not None:
            damp += f" It is {outdoor:.1f}degC outside."
        room = self._en_suite_room_temp()[0]
        if room is not None:
            damp += f" The room itself is at {room:.1f}degC."
        _log(f"[EnSuiteDrying] Started ({reason}) - holding the En Suite radiator at "
             f"{target:.0f}degC {until}, or until the window is opened. {damp}")
        self._save_state()
        self._fire_event("enSuiteDryingStarted")
        # Send the setpoint now rather than waiting up to a full cycle for it.
        self._request_cycle()

    def _stop_en_suite_drying(self, reason, cancel_for_today=False):
        """End a drying run and let the radiator return to its normal setpoint."""
        if not self.store.get("en_suite_drying_active"):
            return
        before = self.store.get("en_suite_drying_start_humidity")
        after  = self._en_suite_humidity()
        self.store["en_suite_drying_active"]         = False
        self.store["en_suite_drying_started"]        = None
        self.store["en_suite_drying_start_humidity"] = None
        self.store["en_suite_drying_manual_expiry"]  = None
        if cancel_for_today:
            self.store["en_suite_drying_cancelled_date"] = datetime.now().strftime("%Y-%m-%d")
        _log(f"[EnSuiteDrying] Finished ({reason}). "
             f"{self._drying_humidity_sentence(before, after)}")
        self._save_state()
        self._fire_event("enSuiteDryingEnded")
        # Return the radiator to its normal setpoint now, not at the next cycle.
        self._request_cycle()

    def _check_en_suite_drying(self):
        """The ONE owner of the drying run's start and stop decision."""
        active = self.store.get("en_suite_drying_active", False)

        if not self._en_suite_drying_enabled():
            if active:
                self._stop_en_suite_drying("the drying run was switched off in the settings")
            return

        now        = datetime.now()
        today      = now.strftime("%Y-%m-%d")
        start, end = self._en_suite_drying_window()
        in_window  = self._hour_in_window(now.hour, start, end)

        # A manual test run ignores the clock entirely and ends on its own timer, so
        # a forgotten one cannot hold the radiator warm all day.
        manual_expiry = self.store.get("en_suite_drying_manual_expiry")
        if active and manual_expiry:
            # Offset-aware, like the boost and force-on timers: a 30-minute test begun
            # in the repeated hour of 25 October must end 30 real minutes later, not 90.
            if _now_aware() >= _as_aware(manual_expiry):
                self._stop_en_suite_drying("the test run reached its time limit")
            elif not self._en_suite_window_is_shut():
                self._stop_en_suite_drying("the window was opened")
            return

        # THE HEATING SEASON OWNS THIS ROOM. From the day normal heating returns, the
        # hardcoded 06:00 morning schedule runs the En Suite, and the drying rule sits
        # ABOVE the morning rule in en_suite_special_rules and returns first — so an
        # active run would hold the room at the drying temperature and the morning
        # setpoint would never be reached. The drying run exists to dry the room while
        # nothing else is heating it, so it stands down.
        #
        # Keyed on the summer shut-off, NOT on a date. That flag IS "the morning
        # schedule is not running": the morning check returns immediately while the
        # lockout is in force and runs as soon as it lifts, so the two can never
        # disagree. It also follows the configured summer window rather than a literal
        # 1 October, so changing those dates moves this with them, and a 24h force-on —
        # which wakes the normal cycle mid-summer — stands the drying run down for its
        # duration too.
        #
        # A hand-fired TEST run is deliberate and still works: it is handled by the
        # manual branch above, which has already returned by here.
        if not self._summer_lockout_active():
            if active:
                self._stop_en_suite_drying(
                    "normal heating has resumed, so the morning schedule owns the room")
            return

        # AWAY MODE WINS: an empty house has no wet towels. Read from the variable on
        # every tick, because the cycle that normally reads the modes is skipped for
        # the whole summer shut-off. Not a cancellation for the day, so a household
        # that comes home at 7am still gets its run.
        if self._away_mode_on():
            if active:
                self._stop_en_suite_drying("away mode was switched on")
            return

        if active:
            if not self._en_suite_window_is_shut():
                self._stop_en_suite_drying("the window was opened", cancel_for_today=True)
            elif not in_window:
                self._stop_en_suite_drying(f"the {end}:00 finish was reached")
            return

        if not in_window:
            # Tidy yesterday's cancellation away so the log and the state file agree.
            if self.store.get("en_suite_drying_cancelled_date") not in (None, today):
                self.store["en_suite_drying_cancelled_date"] = None
                self._save_state()
            return

        if self.store.get("en_suite_drying_cancelled_date") == today:
            return
        # Gates the START only. A run already going is left to finish at its own hour
        # or on an opened window: stopping it because the sun came up would flap the
        # valve on a warming morning, and the room still needs drying. The flip side
        # is that a morning which only drops below the limit at 07:00 starts then —
        # this is re-asked every tick, not once at 05:00.
        reason = self._en_suite_drying_start_reason(today)
        if reason is None:
            return
        if self._en_suite_window_is_shut():
            self._start_en_suite_drying(reason)

    def _en_suite_overheat_target(self):
        """The temperature the En Suite's overheat check should judge the room against.

        None means "use the schedule". An elevated run needs the baseline raised to
        match it, or the room is measured against its 18-20 degC schedule and a
        perfectly ordinary 19.6 degC reads as overheating - which closes the valve on
        the very run that opened it. Drying wins over the morning schedule because it
        is the higher-priority rule in en_suite_special_rules, and the baseline has to
        agree with whichever target is actually being asked for.
        """
        if self.store.get("en_suite_drying_active"):
            return self._en_suite_run_temp()
        if self.store.get("en_suite_morning_active"):
            return EN_SUITE_MORNING_TEMP
        return None

    def _log_en_suite_drying_status(self):
        """Log the drying run's settings and current state (menu / on-demand)."""
        start, end = self._en_suite_drying_window()
        humidity   = self._en_suite_humidity()
        _log("=== En Suite Drying Run ===")
        _log(f"  Enabled:      {self._en_suite_drying_enabled()}")
        # A setting whose behaviour has a seasonal gate is a trap unless the gate is
        # on screen beside it — this is the line that says why nothing ran in January.
        if self._summer_lockout_active():
            _log(f"  Season:       summer shut-off, so the drying run may start "
                 f"(normal heating returns {self._summer_on_date_str()})")
        else:
            _log("  Season:       normal heating, so the 06:00 morning schedule owns "
                 "the room and the drying run stands down")
        if self._away_mode_on():
            _log("  Away mode:    on, so no run starts until it is switched off")
        _log(f"  Window:       {start}:00 to {end}:00, radiator only, "
             f"target {self._en_suite_drying_temp():.0f}degC")
        limit   = self._en_suite_drying_max_outdoor()
        outdoor = self.weather.get_measured_outdoor_temp() if self.weather else None
        now_out = f"{outdoor:.1f}degC" if outdoor is not None else "no reading"
        if limit is None:
            _log(f"  Outdoor:      no limit set, so the weather cannot stop a run "
                 f"(it is {now_out} now)")
        else:
            verdict = ("cold enough" if outdoor is not None and outdoor < limit
                       else "too mild" if outdoor is not None
                       else "unknown, so a run is held")
            _log(f"  Outdoor:      starts below {limit:.0f}degC, now {now_out} "
                 f"({verdict})")
        room_limit   = self._en_suite_drying_room_limit()
        room, source = self._en_suite_room_temp()
        now_room     = (f"{room:.1f}degC on the {'room sensor' if source == 'sensor' else 'radiator valve'}"
                        if room is not None else "no reading worth trusting")
        if room_limit is None:
            _log(f"  Room:         left out of the decision (it is {now_room} now)")
        else:
            target  = self._en_suite_drying_temp()
            verdict = ("no reading, so only the outdoor rule applies" if room is None
                       else "already warm, so no run starts" if room >= target
                       else "cold, so a run may start" if room < room_limit
                       else "not cold, so the outdoor rule decides")
            _log(f"  Room:         starts below {room_limit:.0f}degC, now {now_room} ({verdict})")
        _log(f"  Running now:  {self.store.get('en_suite_drying_active', False)}")
        if self.store.get("en_suite_drying_started"):
            _log(f"  Started at:   {self.store['en_suite_drying_started']}")
        _log(f"  Window shut:  {self._en_suite_window_is_shut()}")
        _log("  Humidity:     " + (f"{humidity:.1f}%" if humidity is not None
                                   else "no reading worth trusting"))
        _log(f"  Cancelled:    {self.store.get('en_suite_drying_cancelled_date') or 'not today'}")

    # -----------------------------------------------------------------------
    # En Suite morning schedule
    # -----------------------------------------------------------------------

    def _check_en_suite_morning(self):
        """
        Auto-start En Suite morning schedule at 06:00 and auto-cancel at 10:00.
        Window-open cancellation is handled inside en_suite_special_rules().

        The plugin owns the floor heating switch completely:
          - Turned ON here at 6am start (so Indigo schedules for this are redundant)
          - Turned OFF here at 10am cancel (so Indigo schedules for this are redundant)
          - Also turned OFF inside process_room_temperature() when window opens

        1.31.0: the floor alone starts earlier, at heating_logic.floor_start_hour()
        when that setting is earlier than 6 (it is 6 unless changed, so by default
        there is no early start). The radiator's morning always starts at 6am. store["en_suite_floor_early"] records
        that the floor was switched on ahead of the morning, so it is switched off
        again if the morning then does not start (away, a cancelled day) or the
        plugin was not running at 6am.

        Cheap-out fast paths so the check is essentially free outside the
        morning window — _tick() runs this every POLL_SLEEP_SECS.
        """
        # A morning saved as running is switched on or off here, once, at the first check
        # after startup() has applied the floor settings: never from __init__ (review
        # 07-12-2026, finding 24). An ended morning's floor is switched off whatever else
        # holds, as the restore itself used to do.
        restore = self.store.pop("en_suite_floor_restore", None)
        if restore == "off":
            self._en_suite_floor_off()

        # Summer shut-off in force (and not overridden) — never start the
        # morning floor-heat boost; the lockout owns the En Suite.
        if self._summer_lockout_active():
            return

        hour  = datetime.now().hour

        # A morning still active outside 06:00-09:59 has run past its end, whatever
        # hour this is. Checked first: the plugin may not have been running during the
        # 10:00 hour (a restart, a sleeping Mac), and the room cycle's own fallback is
        # skipped when the En Suite zone is quiet, which left the floor switch on.
        if self.store["en_suite_morning_active"] and not (6 <= hour < 10):
            self.store["en_suite_morning_active"]           = False
            self.store["en_suite_morning_cancelled_reason"] = "10am_expired"
            _log("[EnSuiteMorning] The morning schedule has ended, so the En Suite goes "
                 "back to its plan and its floor heating is turned off.")
            self._en_suite_floor_off()
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")

        # A floor switched on early and still marked so outside the early start to
        # 10:00 was left behind (the plugin was not running at 6am). Off, unless a
        # morning is running, which owns the floor.
        floor_start = heating_logic.floor_start_hour()
        if self.store.get("en_suite_floor_early") and not (floor_start <= hour < 10):
            self.store["en_suite_floor_early"] = False
            self._en_suite_floor_off("early floor heating ended")
            self._save_state()

        # Outside the early start to 10:00, and 00:00 (midnight reset), the rest of
        # the function is a no-op — return early to avoid pointless work.
        in_morning_window = min(floor_start, 6) <= hour < 10
        is_midnight       = hour == 0
        if not (in_morning_window or is_midnight):
            return

        today = datetime.now().strftime("%Y-%m-%d")

        # Away mode: an empty house needs no warm floor. Stop a running morning and
        # do not start one. Not a cancel-for-today, so a return home before 10:00
        # still gets the rest of the morning.
        away = self._away_mode_on()
        if away and self.store["en_suite_morning_active"]:
            self.store["en_suite_morning_active"]           = False
            self.store["en_suite_morning_cancelled_reason"] = "away"
            _log("[EnSuiteMorning] Away mode is on - morning schedule stopped")
            self._en_suite_floor_off()
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")
        if away and self.store.get("en_suite_floor_early"):
            self.store["en_suite_floor_early"] = False
            _log("[EnSuiteMorning] Away mode is on - early floor heating stopped")
            self._en_suite_floor_off("away")
            self._save_state()

        window = heating_logic.contact_reading(DEV_EN_SUITE_WINDOW_ID)[0]

        # A morning still running when it was restored at start-up gets its floor heating
        # back here, at the first check, with the window positively shut (finding 58).
        # Away has already stopped the morning above, and from 10:00 it has ended.
        if (restore == "on" and self.store["en_suite_morning_active"] and 6 <= hour < 10
                and window == "shut"):
            try:
                heating_logic.floor_heat_on()
            except Exception as e:
                _log(f"[EnSuiteMorning] Floor heat on error: {e}", level="ERROR")

        # Early floor start (1.31.0): from the floor's start hour until 6am the floor
        # heating alone is on. Not while away, and only with the window positively shut
        # (review 07-12-2026, finding 58) - it starts on the first tick after the window
        # shuts or its sensor reports again.
        if (floor_start <= hour < 6
                and not away
                and not self.store.get("en_suite_floor_early")
                and window == "shut"):
            self.store["en_suite_floor_early"] = True
            _log(f"[EnSuiteMorning] The floor heating is on early, from "
                 f"{_hour_words(floor_start)}, ahead of the 6am morning schedule.")
            try:
                heating_logic.floor_heat_on()
            except Exception as e:
                _log(f"[EnSuiteMorning] Floor heat on error: {e}", level="ERROR")
            self._save_state()

        # Auto-start: 06:00-09:59, not already active, not cancelled by window today.
        # Not while the window is open (1.18.1): the window interlock would switch the
        # floor straight back off. It starts on the first tick after the window shuts.
        # A window sensor that cannot be read does not stop the radiator's morning, as it
        # does not stop ordinary heating, but the floor waits for a positive shut: the
        # heating cycle turns it on once the sensor reports again.
        cancelled_today = self.store.get("en_suite_morning_cancelled_date") == today
        if (6 <= hour < 10
                and not away
                and not self.store["en_suite_morning_active"]
                and not cancelled_today
                and window != "open"):

            # Every day, whatever the weather (1.20.0, CliveS: "I would like the
            # EnSuite to be 20 each day for the morning shower"). The warm-morning
            # skip at 10 degC outside is gone.
            self.store["en_suite_morning_active"]           = True
            self.store["en_suite_morning_cancelled_reason"] = None
            _log(f"[EnSuiteMorning] The morning schedule has started: the En Suite is held "
                 f"at {EN_SUITE_MORNING_TEMP:g} degrees until 10am.")
            # Floor heating on through its thermostat (1.21.0); powers it first if the
            # switch is off, and the heating cycle then sets it once it has started.
            if window == "shut":
                try:
                    heating_logic.floor_heat_on()
                except Exception as e:
                    _log(f"[EnSuiteMorning] Floor heat on error: {e}", level="ERROR")
            self._save_state()
            self._fire_event("enSuiteMorningStarted")

        # 6am or later: the early start is over. A morning that started keeps the
        # floor; one that did not (cancelled today, window open, away) gives it up.
        if self.store.get("en_suite_floor_early") and hour >= 6:
            self.store["en_suite_floor_early"] = False
            if not self.store["en_suite_morning_active"]:
                self._en_suite_floor_off("the morning schedule did not start")
            self._save_state()

        # Reset cancelled_date at midnight so tomorrow auto-starts again.
        # Must persist to disk — otherwise a plugin restart before the next
        # _save_state() call would restore the cancelled_date and silently
        # block tomorrow's auto-start.
        if hour == 0 and self.store.get("en_suite_morning_cancelled_date") not in (None, today):
            self.store["en_suite_morning_cancelled_date"] = None
            self._save_state()

    def _check_en_suite_window_interlock(self):
        """An open En Suite window switches the floor heating off and ends a running
        morning schedule for the day. Runs on every 30-second tick (1.18.1).

        It used to happen only inside the radiator's heating cycle, after that cycle's
        early returns - a radiator held by hand, a missing temperature or a stale one -
        so on any of those the floor heated an open window until 10:00. The radiator is
        left alone here: a hand-set radiator stays as it was set.

        A window sensor that cannot be read (missing, offline, silent) keeps the floor
        off as well, and says so once (review 07-12-2026, finding 58): it used to read
        as shut, so the floor could heat an open window. The morning is not cancelled
        for that: it carries on when the sensor reports again."""
        state, why = heating_logic.contact_reading(DEV_EN_SUITE_WINDOW_ID)
        self._warn_floor_window_once(why if state == "unknown" else None)
        if state == "shut":
            return
        if state == "open" and self.store.get("en_suite_morning_active"):
            self.store["en_suite_morning_active"]           = False
            self.store["en_suite_morning_cancelled_date"]   = datetime.now().strftime("%Y-%m-%d")
            self.store["en_suite_morning_cancelled_reason"] = "window_open"
            _log("[EnSuiteMorning] Window opened - morning schedule cancelled for today")
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")
        try:
            indigo.devices[DEV_EN_SUITE_FLOOR_THERMOSTAT_ID]
        except Exception:
            if not getattr(self, "_floor_missing_warned", False):
                self._floor_missing_warned = True
                _log("[EnSuiteMorning] The En Suite floor heating thermostat is missing from "
                     "Indigo, so an open window cannot switch the floor off", level="WARNING")
            return
        self._floor_missing_warned = False
        heating_logic.floor_heat_off("window open" if state == "open"
                                     else "the window sensor gives no reading")

    def _apply_floor_settings(self, prefs):
        """Hand the two floor settings to heating_logic; blank or wrong gives the
        defaults (14 degrees from 6am, with the morning schedule)."""
        heating_logic.set_floor_heat_temp(prefs.get(
            "enSuiteFloorTemp", heating_logic.FLOOR_HEAT_ON_TEMP))
        heating_logic.set_floor_start_hour(prefs.get(
            "enSuiteFloorStartHour", heating_logic.EN_SUITE_FLOOR_START_HOUR))

    def _en_suite_floor_off(self, reason="morning schedule ended"):
        """Turn the En Suite floor heating off, the one way every path does it -
        through its thermostat since 1.21.0; the power switch is left on."""
        try:
            heating_logic.floor_heat_off(reason)
        except Exception as e:
            _log(f"[EnSuiteMorning] Floor heat off error: {e}", level="ERROR")

    def _restore_en_suite_morning(self, saved_active):
        """Bring back a morning schedule saved as running.

        Still inside 06:00-09:59 (and no summer shut-off): carry on, and have the floor
        heating put back on. Otherwise the morning ended while the plugin was stopped,
        so nothing was there at 10:00 to switch the floor heating off - before 1.12.0 it
        then stayed on until 10:00 the next day - so have it switched off.

        Only the flags are set here: store["en_suite_floor_restore"] asks the first
        morning check to switch the floor on or off. This runs from __init__, before
        startup() has applied the floor settings, and the floor used to be sent the
        default 14 degrees from here whatever its setting (review 07-12-2026, finding 24).
        """
        if not saved_active:
            return
        if 6 <= datetime.now().hour < 10 and not self._summer_lockout_active():
            self.store["en_suite_morning_active"] = True
            self.store["en_suite_floor_restore"]  = "on"
            _log("[EnSuiteMorning] The morning schedule was running when the plugin "
                 "stopped, and it is still within its hours, so it carries on.")
            return
        self.store["en_suite_floor_restore"] = "off"
        _log("[EnSuiteMorning] The morning schedule ended while the plugin was stopped, so "
             "its floor heating is switched off at the first morning check.")

    def _note_en_suite_morning_cancelled(self, was_active):
        """Fire En Suite Morning Cancelled when the room's own rule ended the
        morning schedule during this cycle.

        Opening the window is noticed inside en_suite_special_rules, which runs in
        the heating cycle and cannot reach Indigo's triggers. Without this the
        trigger fired for the 10am finish and the warm-morning skip, but never for
        the window, although the event has always promised it. The cancellation is
        saved too, so a restart later that morning does not start the schedule again.
        """
        if was_active and not self.store.get("en_suite_morning_active", False):
            reason = self.store.get("en_suite_morning_cancelled_reason")
            if reason == "window_open":
                _log("[EnSuiteMorning] Window opened - morning schedule cancelled for today")
            elif reason == "10am_expired":
                # The cycle crossed 10:00 before the 30-second check did, and the
                # check only switches the floor off for a morning still marked active.
                _log("[EnSuiteMorning] The morning schedule has ended, so the En Suite goes "
                     "back to its plan and its floor heating is turned off.")
                self._en_suite_floor_off()
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")

    # -----------------------------------------------------------------------
    # Device state helpers
    # -----------------------------------------------------------------------

    def _set_device_initial_state(self, dev):
        if dev.deviceTypeId == "heatingController":
            dev.updateStateOnServer("activeMode", value="Starting")
            dev.updateStateImageOnServer(indigo.kStateImageSel.SensorOff)

    def _update_controller_device(self, outdoor_temp, temp_offset):
        """Push current status into heatingController device states."""
        dev = self._find_device("heatingController")
        if not dev:
            return

        # Determine active mode display string (priority order)
        if self.store.get("summer_force_active"):
            mode = "Forced On (summer)"
        elif self._summer_lockout_active():
            mode = "Summer Off"
        elif self.store["is_away"]:
            mode = "Away"
        elif self.store["is_both_out"]:
            mode = "Both-Out"
        elif self.store["timed_boost_active"]:
            hrs  = self.store.get("timed_boost_hours", 1)
            mode = f"Timed Boost {hrs}h"
        elif self.store["is_boost"]:
            mode = "Boost"
        elif self.store["en_suite_morning_active"]:
            mode = "En Suite Morning"
        else:
            mode = "Schedule"

        overheating = self.overheat.get_overheating_rooms() if self.overheat else []
        overheat_str = ", ".join(overheating) if overheating else "None"

        expiry_str = ""
        if self.store["timed_boost_active"] and self.store.get("timed_boost_expiry"):
            expiry_str = _local_clock(self.store["timed_boost_expiry"])

        now_str = datetime.now().strftime("%d %b %Y %H:%M:%S")

        dev.updateStatesOnServer([
            {"key": "activeMode",          "value": mode},
            {"key": "outdoorTempC",        "value": f"{outdoor_temp:.1f}" if outdoor_temp is not None else "N/A"},
            {"key": "tempOffset",          "value": f"{temp_offset:.1f}"},
            {"key": "isAway",              "value": str(self.store["is_away"])},
            {"key": "isBothOut",           "value": str(self.store["is_both_out"])},
            {"key": "isBoost",             "value": str(self.store["is_boost"])},
            {"key": "timedBoostActive",    "value": str(self.store["timed_boost_active"])},
            {"key": "timedBoostExpiry",    "value": expiry_str},
            {"key": "enSuiteMorningActive","value": str(self.store["en_suite_morning_active"])},
            {"key": "summerStatus",        "value": self._summer_status_str()},
            {"key": "overheatRooms",       "value": overheat_str},
            {"key": "lastCycleTime",       "value": now_str},
            {"key": "lastUpdate",          "value": now_str},
        ])

        img = (indigo.kStateImageSel.SensorTripped
               if overheating
               else indigo.kStateImageSel.SensorOn)
        dev.updateStateImageOnServer(img)

    def _find_device(self, type_id):
        """Return the first enabled device of the given typeId, or None."""
        for dev in indigo.devices.iter("self"):
            if dev.deviceTypeId == type_id and dev.enabled:
                return dev
        return None

    # -----------------------------------------------------------------------
    # Mode variable reading
    # -----------------------------------------------------------------------

    def _note_boost_variable(self, was_boost):
        """Remember when the Boost variable went to yes, so a setting made by hand before
        then is replaced by the boost and one made after it is left alone (1.32.0). On the
        first read after a start the moment saved in plugin_state.json is kept; with none
        saved it stays unknown, and then a hand setting is left to stand."""
        first = not self.store.get("boost_var_read")
        self.store["boost_var_read"] = True
        before = self.store.get("boost_started")
        if not self.store["is_boost"]:
            self.store["boost_started"] = None
        elif not first and not was_boost:
            self.store["boost_started"] = time.time()
        if self.store.get("boost_started") != before:
            self._save_state()
        # The Boost variable going to yes after Cancel Timed Boost is the newer request,
        # so the cancel's 12-degree holds end (review 07-12-2026, findings 1, 4 and 8).
        started = self.store.get("boost_started")
        since   = self.store.get("cancel_boost_since")
        if self.store["is_boost"] and self.store.get("cancel_boost_holds") and (
                (not first and not was_boost)
                or (isinstance(started, (int, float)) and isinstance(since, (int, float))
                    and started > since)):
            self._end_cancel_holds("The Boost variable is set to yes",
                                   "the rooms go back to their plans, with the boosted "
                                   "rooms at their boost temperature")

    def _remind_boost_variable(self, now=None):
        """Warn once when the Boost variable has been yes for more than
        BOOST_VARIABLE_REMINDER_HOURS (review 07-12-2026, finding 35). Unlike a timed
        boost it has no end, and while it lasts the boosted rooms skip the overheat rule.
        Timed from when it went to yes or, where that is not known, from when this plugin
        first saw it set."""
        now = time.time() if now is None else now
        if not self.store.get("is_boost"):
            self.store["boost_seen_since"] = None
            self.store["boost_reminded"]   = False
            return
        if self.store.get("is_away"):
            # Away beats the boost, so no room is held at its boost temperature. The
            # clock keeps running, and the reminder comes at the first read after Away
            # ends.
            return
        since = self.store.get("boost_started")
        if not isinstance(since, (int, float)) or isinstance(since, bool) or since <= 0:
            since = self.store.get("boost_seen_since")
            if since is None:
                since = self.store["boost_seen_since"] = now
        if (not self.store.get("boost_reminded")
                and now - since > BOOST_VARIABLE_REMINDER_HOURS * 3600):
            self.store["boost_reminded"] = True
            _log(f"[Boost] The Boost variable has been set to yes for more than "
                 f"{BOOST_VARIABLE_REMINDER_HOURS} hours, so the boosted rooms are still held "
                 f"at their boost temperature and are not turned down when they get too "
                 f"warm. Set it back to no once the boost is no longer wanted.",
                 level="WARNING")

    def _read_mode_variables(self):
        """Read current mode flags from Indigo variables into self.store, all through
        _mode_flag. Away ends the 12-degree holds from Cancel Timed Boost: an empty
        house takes its Away setting (review 07-12-2026, findings 1, 4 and 8)."""
        self.store["is_away"]     = _mode_flag(get_variable_value(VAR_HOME_AWAY_ID, "false"))
        if self.store["is_away"]:
            self._end_cancel_holds("Away is on", "the rooms take their Away setting")
        was_boost = bool(self.store.get("is_boost"))
        self.store["is_boost"]    = _mode_flag(get_variable_value(VAR_BOOST_ID, "no"))
        self._note_boost_variable(was_boost)
        self._remind_boost_variable()
        self.store["is_both_out"] = _mode_flag(get_variable_value(VAR_BOTH_OUT_ID, "no"))
        self.store["is_guest_2"]  = _mode_flag(get_variable_value(VAR_GUEST_2_ID, "false"))
        self.store["is_guest_3"]  = _mode_flag(get_variable_value(VAR_GUEST_3_ID, "false"))

    # -----------------------------------------------------------------------
    # Temperature records
    # -----------------------------------------------------------------------

    def _update_temp_records(self, current_temp):
        """Update all-time outdoor temperature high/low Indigo variables.

        Defaults are inverted so the FIRST reading on a fresh install always
        sets both records: high default -999 (so any reading is higher),
        low default +999 (so any reading is lower).
        """
        if current_temp is None:
            return
        # An empty or non-numeric variable counts as "no record yet", so the first
        # reading fills it. float("") used to raise here and the method returned,
        # which left an empty record variable empty for ever.
        av_high = _safe_float(get_variable_value(VAR_AV_OUT_TEMP_HI_ID, "-999"), -999.0)
        av_low  = _safe_float(get_variable_value(VAR_AV_OUT_TEMP_LO_ID,  "999"),  999.0)

        ts = datetime.now().strftime("%A %d %b %Y %H:%M:%S")
        if current_temp <= av_low:
            update_variable(VAR_AV_OUT_TEMP_LO_ID,      current_temp)
            update_variable(VAR_AV_OUT_TEMP_LO_TIME_ID, ts)
        if current_temp >= av_high:
            update_variable(VAR_AV_OUT_TEMP_HI_ID,      current_temp)
            update_variable(VAR_AV_OUT_TEMP_HI_TIME_ID, ts)

    # -----------------------------------------------------------------------
    # Snow forecast helper
    # -----------------------------------------------------------------------

    def _get_snow_forecast(self):
        """Return snow forecast list, or [] if disabled / no snow expected."""
        if not self.weather:
            return []
        hours = _safe_int(self.pluginPrefs.get("snowForecastHours", "12"), 12)
        return self.weather.get_snow_forecast(hours)

    # -----------------------------------------------------------------------
    # Menu: force full log output
    # -----------------------------------------------------------------------

    def menuForceFullLog(self, valuesDict=None, typeId=None):
        """Immediately emit a full weather + status log, as if it were the top of the hour.

        Uses a throw-away buffer so the menu output never leaks into the next
        cycle's daily log file via _flush_log_buffers().
        """
        if self.weather:
            try:
                self.weather.update()
            except Exception as e:
                _log(f"[Weather] update() raised {type(e).__name__}: {e}", level="WARNING")
        outdoor_temp  = self.weather.get_outdoor_temp() if self.weather else None
        snow_forecast = self._get_snow_forecast()
        # Don't pollute the running cycle's snow_forecast cache from a menu click
        temp_offset   = calculate_temp_offset(outdoor_temp)
        if snow_forecast and as_bool(self.pluginPrefs.get("snowHeatingEnabled", True), True):
            temp_offset += _safe_float(self.pluginPrefs.get("snowHeatingBoost", "1.0"), 1.0)

        # Swap the log buffer for a throwaway one for the duration of this call.
        # Hold the cycle lock so a concurrent heating cycle can't observe the
        # throwaway buffer (menu lines leaking into the daily log) or have its own
        # buffer clobbered by the restore.
        with self._cycle_lock:
            saved_buf = self.store["log_buffer"]
            saved_snow = self.store.get("snow_forecast")
            self.store["log_buffer"]    = []
            self.store["snow_forecast"] = snow_forecast
            try:
                # to_event_log=True unconditionally: the user clicked a menu item
                # asking to SEE this, so it must appear whatever the quiet-by-default
                # logHourlyDumpToEventLog pref says. Throwing it only into the daily
                # file would make the menu item look broken.
                self._log_hourly_header(outdoor_temp, temp_offset, menu_mode=True,
                                        to_event_log=True)
            finally:
                self.store["log_buffer"]    = saved_buf
                self.store["snow_forecast"] = saved_snow

    # -----------------------------------------------------------------------
    # Hourly log header
    # -----------------------------------------------------------------------

    def _log_hourly_header(self, outdoor_temp, temp_offset, menu_mode=False,
                           to_event_log=None):
        """Log full weather header and mode status.

        menu_mode=True: omits the room-processing header lines — used by the
        'Show Full Weather Log' menu item which has no per-room table to
        precede.

        to_event_log: None (default) asks the logHourlyDumpToEventLog pref,
        which is quiet by default; True forces the echo for the on-demand menu
        item. Either way every line still reaches the per-cycle log buffer and
        so the plugin's own daily radiator_<date>.log, so the dump is never
        lost - only its copy in the shared estate event log is optional.

        Split into focused helpers (_b emits to the per-cycle log buffer, and
        to the Indigo event log when that is enabled):
          _log_weather_section  - Ecowitt + OWM + Solcast + snow + offset + suntimes
          _log_records_section  - all-time high/low
          _log_modes_section    - per-mode active/inactive + overheat status
        """
        echo = self._event_log_dump_enabled() if to_event_log is None else to_event_log

        def _b(msg, level="INFO"):
            # The daily file always keeps the time; the Event Log copy follows the
            # Toggle Timestamps switch, and self.logger has its own stamping filter.
            formatted = f"{log_stamp.now_stamp()} {msg}"
            # A fault must never be silenced by a verbosity pref: WARNING and
            # above always reach the event log, because Log_Error_Watch.py reads
            # the event log and nothing else. No line in this header is above
            # INFO today (the SNOW FORECAST line was demoted to INFO in 1.34.2,
            # at CliveS's request), so the guard is defensive: a fault line added
            # here later must still not go quiet when the dump pref is off, which
            # is the default. test_event_log_volume.py pins both halves.
            if echo or _to_level(level) >= logging.WARNING:
                indigo.server.log(log_stamp.stamp(msg), level=_to_level(level))
            else:
                self.logger.debug(msg)
            self.store["log_buffer"].append(formatted)

        _b("")
        _b(f"Todays Weather on {datetime.now().strftime('%A %d %B %Y at %H:%M:%S')}")
        _b("--------------------------------------------------")
        _b("")

        self._log_weather_section(_b, outdoor_temp, temp_offset)
        _b("")
        self._log_records_section(_b)
        _b("")
        self._log_modes_section(_b)

        if not menu_mode:
            _b("")
            _b("Processing room temperature updates...")
            _b("")
            _b("Room               Current   Schedule    New     Action")
            _b("=" * 80)

    def _note_indoor_unit_problem(self, problem):
        """Say once that the indoor Ecowitt reading is in a unit that cannot be read; a
        problem that clears and comes back is said again."""
        store = getattr(self, "store", None)
        if not isinstance(store, dict) or store.get("indoor_unit_problem") == problem:
            return
        store["indoor_unit_problem"] = problem
        if problem is not None:
            _log(f"[Weather] The Ecowitt indoor sensor has {problem}, so its temperature is "
                 f"left out of the hourly weather lines until it does.", level="WARNING")

    def _log_weather_section(self, _b, outdoor_temp, temp_offset):
        """Emit weather lines: Ecowitt (active) + OWM (reference) + Solcast + snow + offset."""
        # Active outdoor temperature source
        using_ecowitt = bool(
            self.weather and not self.weather.bypass and self.weather.ecowitt_dev_id
        )
        # Name the source that really gave the figure: with the Ecowitt reading refused
        # (stale, offline, or in a unit that cannot be read) it came from OWM or the
        # configured fallback, and the line must not call it an Ecowitt reading.
        source = getattr(self.weather, "outdoor_source", None) if self.weather else None
        if outdoor_temp is not None and source == "fallback":
            _b(f"Fallback Temperature          {outdoor_temp:.1f}degC  (no Ecowitt or OWM reading)")
        elif using_ecowitt and outdoor_temp is not None and source != "owm":
            _b(f"Ecowitt Temperature           {outdoor_temp:.1f}degC  (active source)")
        elif outdoor_temp is not None:
            _b(f"OWM Temperature               {outdoor_temp:.1f}degC  (active source)")

        # Ecowitt outdoor humidity (uses the CONFIGURED outdoor device, not a hardcoded ID)
        if using_ecowitt:
            try:
                out_dev = indigo.devices[self.weather.ecowitt_dev_id]
                out_hum = out_dev.states.get("humidity")
                if out_hum is not None:
                    _b(f"Ecowitt Humidity              {out_hum}%  (outdoor)")
            except Exception as exc:
                self.logger.debug(f"Ecowitt outdoor humidity lookup failed (dev_id={self.weather.ecowitt_dev_id}): {exc}")

        # Ecowitt indoor sensor — pressure + indoor temp/humidity (configurable ID).
        # Default None (matching the outdoor path + the empty XML default): a blank
        # field simply skips the indoor section rather than reading a device id that
        # only exists on the developer's install.
        indoor_id_raw = self.pluginPrefs.get("ecowittIndoorDeviceId", "")
        indoor_id     = _safe_int(indoor_id_raw, None) if indoor_id_raw else None
        if indoor_id:
            try:
                in_dev  = indigo.devices[indoor_id]
                press   = in_dev.states.get("pressureRelative")
                p_unit  = in_dev.states.get("pressureRelativeUnit", "hPa")
                in_temp = in_dev.states.get("temperature")
                in_hum  = in_dev.states.get("humidity")
                if press is not None:
                    _b(f"Ecowitt Pressure              {press}{p_unit}")
                if in_temp is not None and in_hum is not None:
                    # The same unit rule as the outdoor reading (review 07-12-2026,
                    # finding 2): Celsius shown exactly as written, Fahrenheit converted,
                    # any other unit left out and said once.
                    in_c, problem = ecowitt_celsius(in_dev.states)
                    self._note_indoor_unit_problem(problem)
                    if in_c is not None:
                        shown = in_temp if unit_kind(in_dev.states.get("temperatureUnit")) == "C" \
                            else f"{in_c:.1f}"
                        _b(f"Ecowitt Indoor                {shown}degC  /  {in_hum}% humidity")
            except Exception as exc:
                self.logger.debug(f"Ecowitt indoor sensor lookup failed (dev_id={indoor_id}): {exc}")

        # OWM current conditions (reference - shown for cloud/wind/UV context). Only
        # while they are recent (review 07-12-2026, finding 49): self.current is kept
        # through failed fetches, and a day-old snow line read as now beside a cycle
        # that had rightly stopped using it. Each field is read with care, because a
        # reply that breaks OpenWeatherMap's documented layout must not stop the hourly
        # lines (finding 45).
        owm_age = self.weather.owm_age_secs() if self.weather and self.weather.current \
            else None
        if owm_age is not None and owm_age == float("inf"):
            owm_age = None                      # conditions with no time they were loaded
        if owm_age is not None and owm_age > OWM_MAX_AGE_SECS:
            hours = int(owm_age // 3600)
            age   = f"{hours} hours" if hours < 48 else f"{hours // 24} days"
            _b(f"OpenWeatherMap data is {age} old, so its conditions are left out")
        elif owm_age is not None:
            w          = self.weather
            desc       = _owm_description(w.get_current("weather"))
            temp_c     = w.get_current("temp",       "N/A")
            feels      = w.get_current("feels_like", "N/A")
            humid      = w.get_current("humidity",   "N/A")
            wind_spd   = w.get_current("wind_speed")   # m/s
            wind_deg   = w.get_current("wind_deg")
            wind_gust  = w.get_current("wind_gust")    # m/s, optional
            uvi        = w.get_current("uvi")

            _b(f"OWM Conditions                {desc}")
            rain_1h = _owm_hour_mm(w.get_current("rain"))
            snow_1h = _owm_hour_mm(w.get_current("snow"))
            if snow_1h:
                _b(f"OWM Precipitation             {snow_1h:.1f}mm/h  SNOW")
            elif rain_1h:
                _b(f"OWM Precipitation             {rain_1h:.1f}mm/h  rain")
            if not using_ecowitt:
                _b(f"OWM Temperature               {temp_c}degC  (feels like {feels}degC)")
                _b(f"OWM Humidity                  {humid}%")

            # Wind speed + direction
            if wind_spd is not None:
                try:
                    mph        = float(wind_spd) * 2.237
                    compass    = _wind_compass(wind_deg)
                    wind_str   = f"{mph:.1f}mph {compass}"
                    if wind_gust is not None:
                        wind_str += f"  (gusting {float(wind_gust) * 2.237:.1f}mph)"
                    _b(f"OWM Wind                      {wind_str}")
                except Exception:
                    pass

            # UV Index
            if uvi is not None:
                _b(f"OWM UV Index                  {uvi}")
        else:
            _b("OpenWeatherMap data unavailable")

        # Solcast solar forecast - looked up BY NAME (not hard-coded id) so a
        # recreated/absent variable can't break it, and it silently omits the
        # lines on any install where the Solcast feed isn't present. It is not
        # OpenWeatherMap's, so it is shown whatever OpenWeatherMap's state.
        try:
            sol_today    = get_variable_value("solcast_today_kwh")
            sol_tomorrow = get_variable_value("solcast_tomorrow_kwh")
            if sol_today is not None and sol_tomorrow is not None:
                _b(f"Solcast Today                 {float(sol_today):.1f} kWh")
                _b(f"Solcast Tomorrow              {float(sol_tomorrow):.1f} kWh")
        except Exception:
            pass

        # Snow forecast warning (from cached forecast computed during cycle)
        snow_forecast = self.store.get("snow_forecast", [])
        if snow_forecast:
            first     = snow_forecast[0]
            total_mm  = sum(h["mm"] for h in snow_forecast)
            count     = len(snow_forecast)
            mm_str    = f", {total_mm:.1f}mm total" if total_mm > 0.0 else ""
            _b(f"** SNOW FORECAST: starts {first['time_str']}, "
               f"{count}h affected{mm_str} **")

        if outdoor_temp is not None:
            _b(f"Temperature Offset            {temp_offset:+.1f}degC")

        # Sunrise / Sunset (OWM - shown last, and only from recent data)
        if owm_age is not None and owm_age <= OWM_MAX_AGE_SECS:
            try:
                sunrise_ts = self.weather.get_current("sunrise")
                sunset_ts  = self.weather.get_current("sunset")
                if sunrise_ts and sunset_ts:
                    sr = datetime.fromtimestamp(int(sunrise_ts)).strftime("%H:%M")
                    ss = datetime.fromtimestamp(int(sunset_ts)).strftime("%H:%M")
                    _b(f"Sunrise / Sunset              {sr}  /  {ss}")
            except Exception:
                pass

    def _log_records_section(self, _b):
        """Emit all-time outdoor temperature high/low records."""
        try:
            hi_raw = get_variable_value(VAR_AV_OUT_TEMP_HI_ID, None)
            lo_raw = get_variable_value(VAR_AV_OUT_TEMP_LO_ID, None)
            hi_t   = get_variable_value(VAR_AV_OUT_TEMP_HI_TIME_ID, "N/A")
            lo_t   = get_variable_value(VAR_AV_OUT_TEMP_LO_TIME_ID, "N/A")
            hi_str = f"{float(hi_raw):.1f}degC" if hi_raw not in (None, "") else "no record yet"
            lo_str = f"{float(lo_raw):.1f}degC" if lo_raw not in (None, "") else "no record yet"
            _b(f"Outside Temp Highest          {hi_str} on {hi_t}")
            _b(f"Outside Temp Lowest           {lo_str} on {lo_t}")
        except Exception:
            pass

    def _log_modes_section(self, _b):
        """Emit one line per active mode + overheat status."""
        for flag, label in [
            (self.store["is_away"],                 "AWAY"),
            (self.store["is_boost"],                "GLOBAL BOOST"),
            (self.store["timed_boost_active"],      "TIMED BOOST"),
            (self.store["is_both_out"],             "BOTH OUT"),
            (self.store["en_suite_morning_active"], "EN SUITE MORNING"),
        ]:
            status = "Active" if flag else "Inactive"
            _b(f"{label:<30}{status}")
        _b(f"{'OVERHEAT PREVENTION':<30}Enabled")

    # -----------------------------------------------------------------------
    # Log file management
    # -----------------------------------------------------------------------

    def _ensure_logs(self):
        """Open daily log file handles, rotating when date changes."""
        global _heating_log_fh, _changes_log_fh, _log_date
        today = datetime.now().strftime("%Y-%m-%d")
        if _log_date == today:
            return
        for fh in (_heating_log_fh, _changes_log_fh):
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
        log_dir = os.path.join(self.data_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        _heating_log_fh = open(os.path.join(log_dir, f"radiator_{today}.log"), "a", encoding="utf-8")
        _changes_log_fh = open(os.path.join(log_dir, f"changes_{today}.log"),  "a", encoding="utf-8")
        _log_date = today
        self._purge_old_logs(log_dir, days=14)

    def _purge_old_logs(self, log_dir, days=14):
        """Delete log files older than `days` days."""
        cutoff = time.time() - days * 86400
        try:
            for fname in os.listdir(log_dir):
                if not fname.endswith(".log"):
                    continue
                fpath = os.path.join(log_dir, fname)
                if os.path.getmtime(fpath) < cutoff:
                    os.remove(fpath)
        except Exception as e:
            _log(f"[Logs] Purge error: {e}", level="WARNING")

    def _flush_log_buffers(self, is_hourly):
        """Write accumulated log and changes buffers to daily log files.

        is_hourly: True on the first cycle of a new clock hour. On the hourly
        dump the table header is already present in log_buffer (added by
        _log_hourly_header), so it is not written again; on non-hourly cycles
        the header line is prepended here so each block is self-describing.
        """
        try:
            self._ensure_logs()
        except Exception as e:
            _log(f"[Logs] Could not open log files: {e}", level="WARNING")
            return

        log_buf     = self.store["log_buffer"]
        changes_buf = self.store["changes_buffer"]

        if log_buf and _heating_log_fh:
            try:
                if not is_hourly:
                    _heating_log_fh.write("Room               Current   Schedule    New     Action\n")
                    _heating_log_fh.write("=" * 80 + "\n")
                _heating_log_fh.write(datetime.now().strftime("%d %b %Y at %H:%M:%S") + "\n")
                for line in log_buf:
                    _heating_log_fh.write(line + "\n")
                _heating_log_fh.write("\n")
                _heating_log_fh.flush()
            except Exception as e:
                _log(f"[Logs] Heating log write error: {e}", level="WARNING")

        if changes_buf and _changes_log_fh:
            try:
                for line in changes_buf:
                    _changes_log_fh.write(line + "\n")
                _changes_log_fh.flush()
            except Exception as e:
                _log(f"[Logs] Changes log write error: {e}", level="WARNING")

    # -----------------------------------------------------------------------
    # Persistence
    # -----------------------------------------------------------------------

    def _get_data_dir(self):
        """Return (and create if needed) the plugin's data directory."""
        data_dir = os.path.join(
            indigo.server.getInstallFolderPath(),
            "Preferences", "Plugins",
            "com.clives.indigoplugin.evohomecontrol"
        )
        os.makedirs(data_dir, exist_ok=True)
        return data_dir

    def _load_state(self):
        """
        Load persisted state on startup:
          - Setpoint cache (with one-time migration from Python Scripts dir)
          - plugin_state.json: the timed boost, the summer force-on, the Cancel Timed
            Boost holds, the En Suite morning and drying run, and the Heating page's two
            records

        This runs from __init__, so nothing in it may stop the plugin starting, and it
        sends nothing to a device (review 07-12-2026, findings 23 to 25). A missing
        plugin_state.json is a first start and is not mentioned. One that cannot be read
        is kept beside it as plugin_state.json.unreadable, and the line names what it may
        have held. Each part of the file is restored on its own, so one bad part does not
        lose the rest. A morning restored here has its floor heating switched on or off
        by the first morning check, after startup() has applied the floor settings.
        """
        try:
            self._load_setpoint_cache_or_migrate()
        except Exception as e:
            self.store["last_setpoints"] = {}
            self.store["last_messages"]  = {}
            _log(f"[SetpointCache] The saved setpoint cache could not be loaded "
                 f"({type(e).__name__}: {e}), so the plugin starts without it. Until each "
                 f"room has been set again, a temperature changed by hand through Indigo or "
                 f"the Home app may be taken for the plugin's own and put back at the next "
                 f"heating check.", level="WARNING")

        state_path = os.path.join(self.data_dir, "plugin_state.json")
        st = self._read_plugin_state(state_path)
        if st is None:
            return
        for what, restore in (
                ("the Cancel Timed Boost holds",            self._restore_cancel_holds),
                ("the time the Boost variable went to yes", self._restore_boost_started),
                ("the timed boost",                         self._restore_timed_boost),
                ("the summer force-on",                     self._restore_summer_force),
                ("the En Suite morning",                    self._restore_morning_state),
                ("the timetable check's last alert",        self._restore_timetable_alert),
                ("the En Suite drying run",                 self._restore_drying_run),
                ("the spell of refused radiator settings",  self._restore_refusal_spell),
                ("the Heating page's records",              self._restore_page_records)):
            try:
                restore(st)
            except Exception as e:
                self.store["state_not_restored"] = True
                _log(f"[State] {what[0].upper()}{what[1:]} could not be restored from "
                     f"plugin_state.json ({type(e).__name__}: {e}), so the plugin starts "
                     f"without that part of its saved state. The other parts are restored "
                     f"on their own.", level="WARNING")

    def _load_setpoint_cache_or_migrate(self):
        """Load setpoint_cache.json, first copying the one the Python Script kept before
        this plugin, when there is no cache of the plugin's own."""
        cache_path = os.path.join(self.data_dir, "setpoint_cache.json")
        if not os.path.exists(cache_path) and os.path.exists(_OLD_SETPOINT_CACHE):
            try:
                shutil.copy2(_OLD_SETPOINT_CACHE, cache_path)
                _log("[EvoHomeControl] Migrated setpoint cache from Python Scripts dir")
            except Exception as e:
                _log(f"[EvoHomeControl] Setpoint cache migration failed: {e}", level="WARNING")
        self._load_setpoint_cache(cache_path)

    def _read_plugin_state(self, state_path):
        """plugin_state.json as a dict, or None. No file is a first start and is not
        mentioned. A file that cannot be read, or is not laid out as this plugin writes
        it, is said once and kept (_plugin_state_unreadable): the next save writes over
        it. Never raises."""
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
        except FileNotFoundError:
            return None
        except Exception as e:
            self._plugin_state_unreadable(state_path, f"{type(e).__name__}: {e}")
            return None
        if not isinstance(st, dict):
            self._plugin_state_unreadable(state_path, "its contents are not laid out as "
                                          "this plugin writes them")
            return None
        return st

    def _plugin_state_unreadable(self, state_path, why):
        """Say once that plugin_state.json could not be read, keep a copy of it as
        plugin_state.json.unreadable, and name what it may have held (review 07-12-2026,
        finding 23). It used to be called a fresh start, and the bad file was written
        over at the next save, so nothing was left to look at."""
        self.store["state_not_restored"] = True
        kept = state_path + ".unreadable"
        try:
            shutil.copy2(state_path, kept)
            where = f" A copy of it is kept as {os.path.basename(kept)}."
        except OSError:
            where = ""
        _log(f"[State] The plugin's saved state could not be read ({why}), so the plugin "
             f"starts without it.{where} It may have held a timed boost, a summer force-on, "
             f"the Cancel Timed Boost holds, or an En Suite morning or drying run, so start "
             f"again any of those that should still be running.", level="WARNING")

    def _restore_cancel_holds(self, st):
        """The rooms Cancel Timed Boost holds at 12, and when it was given. The time is
        kept only while one of its holds is."""
        self.store["cancel_boost_holds"] = heating_logic.valid_cancel_holds(
            st.get("cancel_boost_holds", {}))
        saved_since = st.get("cancel_boost_since")
        if (self.store["cancel_boost_holds"] and isinstance(saved_since, (int, float))
                and not isinstance(saved_since, bool) and saved_since > 0):
            self.store["cancel_boost_since"] = float(saved_since)

    def _restore_boost_started(self, st):
        """When the Boost variable went to yes (1.32.0); dropped at the first read of the
        variable if it is no longer yes."""
        saved_boost = st.get("boost_started")
        if (isinstance(saved_boost, (int, float)) and not isinstance(saved_boost, bool)
                and saved_boost > 0):
            self.store["boost_started"] = float(saved_boost)

    def _restore_timed_boost(self, st):
        """A timed boost, only if its expiry is still in the future."""
        expiry_str = st.get("timed_boost_expiry")
        if not expiry_str:
            return
        try:
            expiry = _as_aware(datetime.fromisoformat(expiry_str))
        except (ValueError, TypeError):
            # Malformed/legacy value - ignore the stale boost rather than crash startup.
            return
        if expiry > _now_aware():
            self.store["timed_boost_active"]  = True
            self.store["timed_boost_expiry"]  = expiry
            self.store["timed_boost_hours"]   = st.get("timed_boost_hours", 1)
            self.store["timed_boost_started"] = _boost_started(
                st.get("timed_boost_started"), expiry, self.store["timed_boost_hours"])
            _log(f"[TimedBoost] The timed boost was restored after the restart, and ends "
                 f"at {_local_clock(expiry)}.")

    def _restore_summer_force(self, st):
        """The summer 24-hour force-on, only if its expiry is still in the future."""
        force_expiry_str = st.get("summer_force_expiry")
        if not force_expiry_str:
            return
        try:
            fexp = _as_aware(datetime.fromisoformat(force_expiry_str))
        except (ValueError, TypeError):
            return
        if fexp > _now_aware():
            self.store["summer_force_active"] = True
            self.store["summer_force_expiry"] = fexp
            _log(f"[Summer] The force-on was restored after the restart, and ends "
                 f"{_local_clock(fexp, '%a %d %b %H:%M')}.")

    def _restore_morning_state(self, st):
        """The En Suite morning: carried on if still within 06:00-09:59, otherwise marked
        for its floor heating to be switched off at the first morning check. An early
        floor start is carried over as saved; the 30-second morning check then keeps it,
        hands it to the morning or switches it off."""
        self._restore_en_suite_morning(st.get("en_suite_morning_active"))
        self.store["en_suite_floor_early"]            = bool(st.get("en_suite_floor_early"))
        self.store["en_suite_morning_cancelled_date"] = st.get("en_suite_morning_cancelled_date")

    def _restore_timetable_alert(self, st):
        """The timetable check's last alert, so a restart does not repeat it."""
        self.store["timetable_alert_key"] = st.get("timetable_alert_key", "") or ""

    def _restore_drying_run(self, st):
        """The En Suite drying run, only if it is still legitimately live. A run restored
        outside its hours would hold the radiator warm with nothing left to end it until
        the next midnight. A stored MANUAL test run is judged on its own expiry, never on
        the clock window it ignores."""
        self.store["en_suite_drying_cancelled_date"] = st.get("en_suite_drying_cancelled_date")
        # The two once-a-day notices: without these a restart repeats the line.
        self.store["en_suite_drying_warm_date"]       = st.get("en_suite_drying_warm_date")
        self.store["en_suite_drying_no_outdoor_date"] = st.get("en_suite_drying_no_outdoor_date")
        if not st.get("en_suite_drying_active"):
            return
        manual_raw = st.get("en_suite_drying_manual_expiry")
        manual_exp = None
        if manual_raw:
            try:
                manual_exp = _as_aware(datetime.fromisoformat(manual_raw))
            except (ValueError, TypeError):
                manual_exp = None
        if manual_raw:
            still_live = manual_exp is not None and manual_exp > _now_aware()
        else:
            d_start, d_end = self._en_suite_drying_window()
            still_live = self._hour_in_window(datetime.now().hour, d_start, d_end)
        if self._en_suite_drying_enabled() and still_live:
            self.store["en_suite_drying_active"]         = True
            self.store["en_suite_drying_started"]        = st.get("en_suite_drying_started")
            self.store["en_suite_drying_start_humidity"] = st.get("en_suite_drying_start_humidity")
            self.store["en_suite_drying_manual_expiry"]  = manual_exp
            # The temperature the run started with (review 07-12-2026, finding 56). It
            # was not saved, so a restored run asked the radiator for the built-in 22
            # while the overheat check and the summer path used the setting.
            saved_temp = st.get("en_suite_drying_temp")
            self.store["en_suite_drying_temp"] = (
                saved_temp if _is_number(saved_temp) else self._en_suite_drying_temp())
            _log("[EnSuiteDrying] The drying run was restored after the restart, and "
                 "carries on.")
        else:
            _log("[EnSuiteDrying] The saved drying run had ended, so it was not restored.")

    def _restore_refusal_spell(self, st):
        """The spell of refused radiator settings, so a restart neither forgets it nor
        sends its Pushover again (audit of batch A2, N3). A start that is not a moment
        in the past is dropped."""
        heating_logic.restore_refusal_spell(st.get("refusal_since"), st.get("refusal_reason"),
                                            st.get("refusal_latest"))
        since, _ = heating_logic.refusal_spell()
        alerted  = st.get("refusal_alert_for")
        if (since is not None and isinstance(alerted, (int, float))
                and not isinstance(alerted, bool) and float(alerted) == since):
            self.store["refusal_alert_for"] = since
        self.store["refusal_saved"] = (since, self.store.get("refusal_alert_for"),
                                       heating_logic.refusal_latest())

    def _restore_page_records(self, st):
        """The two records the Heating page reads from plugin_state.json: the rooms held
        by hand, and the timed boost's result. Reloaded so the first tick's
        _record_hand_holds and heating check's _record_boost_outcome see what the file
        holds, and clear an entry that ended while the plugin was stopped (review
        07-12-2026, finding 25). Before, a permanent hand hold that ended while stopped
        stayed on the Heating page until some unrelated save. A record that is not laid
        out right starts empty."""
        for key in ("hand_holds", "timed_boost_outcome"):
            value = st.get(key)
            self.store[key] = dict(value) if isinstance(value, dict) else {}
        self.store["hand_hold_minutes"] = st.get("hand_hold_minutes")

    def _load_setpoint_cache(self, cache_path):
        """Load the setpoint cache: what each room was last set to, and what this plugin
        last sent each zone (heating_logic._SENT), which is how a change made by hand
        through Indigo or the Home app is told apart from the plugin's own.

        No file is a normal fresh start and is not mentioned. A file that is there but
        cannot be read used to be ignored without a word (1.25.5, review finding 6): the
        plugin then forgot what it had sent, so a person's change could be taken for its
        own and undone at the next cycle. Now it says so once, keeps a copy of the bad
        file beside it as setpoint_cache.json.unreadable, and starts afresh."""
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return   # fresh start - all rooms log once on the first cycle
        except (OSError, ValueError) as e:
            self._setpoint_cache_unreadable(cache_path, f"{type(e).__name__}: {e}")
            return
        if isinstance(raw, dict) and "setpoints" in raw:
            setpoints, messages = raw.get("setpoints", {}), raw.get("messages", {})
            if not isinstance(setpoints, dict) or not isinstance(messages, dict):
                self._setpoint_cache_unreadable(cache_path, "its contents are not laid out "
                                                "as this plugin writes them")
                return
            heating_logic.restore_sent(raw.get("sent", {}), raw.get("sent_recent"))
            heating_logic.restore_seen(raw.get("seen_setting"))
        elif isinstance(raw, dict):
            # The layout before 1.19.0: {room: temperature} and nothing else.
            setpoints, messages = raw, {}
        else:
            self._setpoint_cache_unreadable(cache_path, "its contents are not laid out as "
                                            "this plugin writes them")
            return
        # Only entries that are numbers are kept (review 07-12-2026, finding 26): a setpoint
        # that was not one made its room log an error at every heating check, and it was
        # saved back each time.
        dropped = set()
        clean_setpoints, clean_messages = {}, {}
        for room, value in setpoints.items():
            number = _cached_setpoint(value)
            if number is None:
                dropped.add(str(room))
            else:
                clean_setpoints[room] = number
        for room, value in messages.items():
            number = _cached_message(value)
            if number is None:
                dropped.add(str(room))
            else:
                clean_messages[room] = number
        self.store["last_setpoints"] = clean_setpoints
        self.store["last_messages"]  = clean_messages
        if dropped:
            names = _and_join(sorted(dropped))
            if len(dropped) == 1:
                said = (f"The saved setpoint cache's entry for {names} is not a number, so "
                        f"it was left out. That room starts afresh at the next heating "
                        f"check, as on a first start.")
            else:
                said = (f"The saved setpoint cache's entries for {names} are not numbers, "
                        f"so they were left out. Those rooms start afresh at the next "
                        f"heating check, as on a first start.")
            _log(f"[SetpointCache] {said}", level="WARNING")

    def _setpoint_cache_unreadable(self, cache_path, why):
        kept = cache_path + ".unreadable"
        try:
            shutil.copy2(cache_path, kept)
            where = f" A copy of it is kept as {os.path.basename(kept)}."
        except OSError:
            where = ""
        _log(f"[SetpointCache] The saved setpoint cache could not be read ({why}), so the "
             f"plugin starts without it.{where} Until each room has been set again, a "
             f"temperature changed by hand through Indigo or the Home app may be taken for "
             f"the plugin's own and put back at the next heating check.", level="WARNING")

    def _save_state(self):
        """Persist timed boost and En Suite morning state to plugin_state.json."""
        with _STATE_WRITE_LOCK:
            self._save_state_locked()

    def _save_state_locked(self):
        state_path = os.path.join(self.data_dir, "plugin_state.json")
        expiry     = self.store.get("timed_boost_expiry")
        force_exp  = self.store.get("summer_force_expiry")
        data = {
            "cancel_boost_holds":          self.store.get("cancel_boost_holds", {}),
            "cancel_boost_since":          self.store.get("cancel_boost_since"),
            "timed_boost_active":           self.store["timed_boost_active"],
            "timed_boost_expiry":           expiry.isoformat() if expiry else None,
            "timed_boost_hours":            self.store.get("timed_boost_hours", 0),
            "timed_boost_started":          self.store.get("timed_boost_started"),
            "boost_started":                self.store.get("boost_started"),
            "timed_boost_outcome":          self.store.get("timed_boost_outcome", {}),
            "hand_holds":                   self.store.get("hand_holds", {}),
            "hand_hold_minutes":            heating_logic.hand_hold_minutes(),
            "summer_force_active":          self.store.get("summer_force_active", False),
            "summer_force_expiry":          force_exp.isoformat() if force_exp else None,
            "en_suite_morning_active":      self.store["en_suite_morning_active"],
            "en_suite_floor_early":         bool(self.store.get("en_suite_floor_early")),
            "en_suite_morning_cancelled_date": self.store.get("en_suite_morning_cancelled_date"),
            "timetable_alert_key":          self.store.get("timetable_alert_key", ""),
            "refusal_since":                heating_logic.refusal_spell()[0],
            "refusal_reason":               heating_logic.refusal_spell()[1],
            "refusal_latest":               heating_logic.refusal_latest(),
            "refusal_alert_for":            self.store.get("refusal_alert_for"),
            "en_suite_drying_active":          self.store.get("en_suite_drying_active", False),
            "en_suite_drying_cancelled_date":  self.store.get("en_suite_drying_cancelled_date"),
            "en_suite_drying_warm_date":       self.store.get("en_suite_drying_warm_date"),
            "en_suite_drying_no_outdoor_date": self.store.get("en_suite_drying_no_outdoor_date"),
            "en_suite_drying_started":         self.store.get("en_suite_drying_started"),
            "en_suite_drying_start_humidity":  self.store.get("en_suite_drying_start_humidity"),
            "en_suite_drying_temp":            self.store.get("en_suite_drying_temp"),
            "en_suite_drying_manual_expiry":   (
                self.store["en_suite_drying_manual_expiry"].isoformat()
                if self.store.get("en_suite_drying_manual_expiry") else None
            ),
        }
        try:
            _atomic_write_json(state_path, data, indent=2)
        except OSError as e:
            _log(f"[State] Write error: {e}", level="WARNING")

    def _save_setpoint_cache(self):
        """Persist per-room setpoint and message cache."""
        cache_path = os.path.join(self.data_dir, "setpoint_cache.json")
        try:
            _atomic_write_json(cache_path, {
                "setpoints":    self.store["last_setpoints"],
                "messages":     self.store["last_messages"],
                "sent":         heating_logic.sent_snapshot(),
                # The recent sends and the settings each zone last showed (audit of
                # batch A1, N2), so a restart does not take a late echo, or a move
                # RAMSES ESP has not yet stamped, for something it is not.
                "sent_recent":  heating_logic.recent_snapshot(),
                "seen_setting": heating_logic.seen_snapshot(),
            })
        except OSError as e:
            _log(f"[SetpointCache] Write error: {e}", level="WARNING")

    def _guest_rooms(self, hour):
        """The rooms that _process_all_rooms has on their guest plan now, and what that
        plan has for this hour."""
        two, three = bool(self.store.get("is_guest_2")), bool(self.store.get("is_guest_3"))
        return {room: plan[hour] for room, on, plan in (
            ("Bathroom",  two or three, schedules.Bathroom_Guest),
            ("Bedroom 2", two,          schedules.Bedroom_2_Guest),
            ("Bedroom 3", three,        schedules.Bedroom_3_Guest)) if on}

    def _heating_modes(self):
        """Away, a mild day and both out, as the check that has just run had them, in the
        words of page_record.rule_behind()."""
        weather = getattr(self, "weather", None)
        outdoor = weather.get_outdoor_temp() if weather else None
        return {"away":     bool(self.store.get("is_away")),
                "mild":     outdoor is not None and outdoor > heating_logic.OUTDOOR_TEMP_TRIGGER,
                "both_out": bool(self.store.get("is_both_out"))}

    def _settings_shown(self, entries):
        """{device id: the setting that its radiator shows now} for the entries of the page's
        record. Left out: one that cannot be read, and one whose own limit in the controller
        keeps it from the setting it was sent, which it will never show."""
        shown = {}
        for entry in entries:
            try:
                setting = float(indigo.devices[entry["id"]].states.get("setpointHeat"))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if not heating_logic.limit_keeps(entry["id"], entry["temp"], setting):
                shown[entry["id"]] = setting
        return shown

    def _save_heating_page(self, summer=False):
        """Write heating_page.json after a heating check: why each radiator has the setting
        it was sent and which rule stands behind it, the rooms a timed boost warms, the
        summer shut-off's dates and the En Suite's next morning, for the Heating page of
        Dashboards (1.36.0). It reports what the check has done and is never read back.
        `every` is the minutes between checks, so a reader can tell a record that has
        stopped being written. `bothOut` is what is taken off every plan while both are
        out, in degrees, and 0 while they are not. `floorId` is the floor's thermostat,
        named also when no run of it is to come: this plugin switches it on and off."""
        now    = datetime.now(heating_logic.HOUSE_TZ)
        plans  = _room_plans()
        hand   = self._current_hand_holds()
        away   = self._away_mode_on()
        season = self._summer_window_active()
        forced = bool(self.store.get("summer_force_active"))
        ends   = self.store.get("summer_force_expiry") if forced else None
        ends   = _as_aware(ends) if ends is not None else None
        modes  = {} if summer else self._heating_modes()
        shut   = {room for _dev_id, room, _plan in plans
                  if heating_logic.door_shut_beats_hand(room, None)}
        if summer:
            drying = ((DEV_EN_SUITE_ID, self._en_suite_run_temp())
                      if self.store.get("en_suite_drying_active") else None)
            rooms = page_record.summer_rooms(plans, RADIATORS_OFF_TEMP, hand, drying, shut)
        else:
            rooms = page_record.rooms(
                plans, self.store.get("last_setpoints", {}), self.store.get("last_messages", {}),
                by_hand=hand, faults=self.store.get("room_faults") or {},
                refused=heating_logic.refused_now(),
                guests=self._guest_rooms(now.hour), open_rooms=self._open_rooms(),
                door_shut=shut, modes=modes,
                cancelled=heating_logic.valid_cancel_holds(self.store.get("cancel_boost_holds")))
        rooms = page_record.unanswered(rooms, self._settings_shown(rooms),
                                       self.store.get("page_rooms"), now.timestamp())
        self.store["page_rooms"] = rooms

        def heated(begins):
            """False for a morning inside the summer shut-off, unless the 24 hours of
            Force Heating On still run then."""
            if not (self._summer_enabled()
                    and is_within_summer_off(begins.date(), *self._summer_window())):
                return True
            return ends is not None and begins < ends

        done    = self.store.get("en_suite_morning_cancelled_date") == now.strftime("%Y-%m-%d")
        morning = bool(self.store.get("en_suite_morning_active"))
        early   = bool(self.store.get("en_suite_floor_early"))
        start   = heating_logic.floor_start_hour()
        room = floor = None
        if not away:
            room  = page_record.daily_run(now, 6, 10, morning, done, heated)
            floor = page_record.daily_run(now, start, 10, morning or early, done, heated)
        if room:
            room.update(id=DEV_EN_SUITE_ID, temp=EN_SUITE_MORNING_TEMP)
        if floor:
            # Its window, for a floor that is off in its own hours: open, or a sensor that
            # says nothing, and then it stays off too. Force Heating On ends it as it ends.
            floor.update(id=DEV_EN_SUITE_FLOOR_THERMOSTAT_ID, temp=heating_logic.floor_heat_temp(),
                         window=heating_logic.contact_reading(DEV_EN_SUITE_WINDOW_ID)[0])
            if ends is not None:
                floor["until"] = min(floor["until"], int(ends.timestamp()))
        _atomic_write_json(os.path.join(self.data_dir, page_record.FILE_NAME), {
            "version": page_record.VERSION,
            "at":      int(now.timestamp()),
            "every":   self._run_interval_mins(),
            "rooms":   rooms,
            "boost":   page_record.boost(plans, schedules.TIMED_BOOST_ROOMS, schedules.BOOST_TARGETS),
            "bothOut": heating_logic.BOTH_OUT_OFFSET if modes.get("both_out") else 0,
            "summer":  page_record.summer(self._summer_enabled(), season, forced,
                                          self._summer_window(), now, ends),
            "morning": room,
            "floor":   floor,
            "floorId": DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
        })

    # -----------------------------------------------------------------------
    # Library guard
    # -----------------------------------------------------------------------

    def _check_libraries(self):
        """Abort startup if required third-party libraries are missing."""
        missing = []
        try:
            import requests  # noqa
        except ImportError:
            missing.append("requests")
        if missing:
            fix = f"pip3 install {' '.join(missing)}"
            indigo.server.log(
                log_stamp.stamp(f"[EvoHomeControl] Missing libraries: {', '.join(missing)}. "
                                f"Fix: open Terminal and run: {fix}"),
                isError=True
            )
            raise RuntimeError(f"Missing libraries: {', '.join(missing)}")

    # -----------------------------------------------------------------------
    # Action callbacks
    # -----------------------------------------------------------------------

    def actionStartTimedBoost1h(self, action):
        """Action: Start 1-hour timed boost on Dining/Living/HallKitchen."""
        self._start_timed_boost(hours=1)

    def actionStartTimedBoost2h(self, action):
        """Action: Start 2-hour timed boost on Dining/Living/HallKitchen."""
        self._start_timed_boost(hours=2)

    def actionCancelTimedBoost(self, action):
        """Action: Cancel timed boost immediately."""
        self._cancel_timed_boost(reason="manual cancel")

    def actionForceHeatingOn24h(self, action):
        """Action: Force whole-house heating on for 24h (override summer shut-off)."""
        self._start_summer_force(hours=24)

    def actionCancelForcedHeating(self, action):
        """Action: Cancel the 24h force-on and revert to the summer shut-off."""
        self._cancel_summer_force(reason="manual cancel")

    def actionStartEnSuiteDryingTest(self, action):
        """Action: start a 30-minute En Suite drying test run, whatever the clock says."""
        self._start_en_suite_drying(reason="a test run was requested", manual_minutes=30)

    def actionStopEnSuiteDrying(self, action):
        """Action: stop the En Suite drying run now."""
        if not self.store.get("en_suite_drying_active"):
            _log("[EnSuiteDrying] Nothing to stop: no drying run is going.")
            return
        self._stop_en_suite_drying("it was stopped by hand")

    def actionShowEnSuiteDryingStatus(self, action):
        """Action: log the En Suite drying run status."""
        self._log_en_suite_drying_status()

    def actionShowSummerStatus(self, action):
        """Action: Log the whole-house summer shut-off status (dashboard-invocable)."""
        self._log_summer_status()

    # -----------------------------------------------------------------------
    # Evohome controller timetable check (1.15.0)
    # -----------------------------------------------------------------------

    def _maybe_check_timetable(self, now):
        """Once a day after 04:00, after RAMSES ESP has read the timetables at 03:15.

        The day counts as done only when every room was checked (1.25.0, review finding
        7). A check with rooms missing or stale, or one that failed, is tried again an
        hour later, so a read RAMSES ESP retries later in the morning is still checked."""
        today = now.strftime("%Y-%m-%d")
        if self.store.get("timetable_check_date") == today:
            return
        if now.hour * 60 + now.minute < TIMETABLE_CHECK_MINUTE:
            return
        retry = str(self.store.get("timetable_retry_after") or "")
        if retry[:10] == today and now.strftime("%Y-%m-%d %H:%M") < retry:
            return
        try:
            complete = self._check_timetable(now, manual=False) is not False
        except Exception as exc:
            _log(f"[Timetable] The daily timetable check failed ({exc}). It runs again in "
                 f"an hour.", level="WARNING")
            complete = False
        if complete:
            self.store["timetable_check_date"]  = today
            self.store["timetable_retry_after"] = ""
        else:
            # Held in the same local time the check runs on; a retry left from an earlier
            # day is ignored by the date test above.
            later = now + timedelta(seconds=TIMETABLE_RETRY_SECONDS)
            self.store["timetable_retry_after"] = later.strftime("%Y-%m-%d %H:%M")

    def _check_timetable(self, now, manual=False):
        """Compare each room's timetable on the Evohome controller with its plan.

        That timetable is what a room falls back to within two hours if Indigo stops, so a
        difference is worth knowing about. Silent when everything matches (DEBUG), one
        WARNING per room that differs, and one Pushover when the set of differing rooms
        changes - keyed on the rooms and the differences, never on the message text.

        Returns True when every room was checked. Rooms that could not be checked are
        named, and "matches" is said only of rooms actually compared (1.25.0): it used to
        report "matches ... in all 0 rooms checked" when every reading was out of date.

        Review 07-12-2026: a room's difference is warned about once a day, not again at
        each hourly retry (finding 50); a room that could not be checked keeps its place
        in the Pushover key, so its difference is not pushed again when it is read again
        (finding 51); and with no radiator carrying a timetable the daily check says so
        once a day instead of nothing at all (finding 52)."""
        plans = _room_plans()
        missing, stale, differ = [], [], []
        for dev_id, room, hours in plans:
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                missing.append(room)
                continue
            if "timetableData" not in dev.states:
                missing.append(room)
                continue
            read_at = str(dev.states.get("timetableRead", "") or "")
            week = timetable_check.parse(dev.states.get("timetableData", ""))
            try:
                age_h = (now - datetime.strptime(read_at[:16], "%Y-%m-%d %H:%M")).total_seconds() / 3600
            except ValueError:
                age_h = None
            if week is None or age_h is None or age_h > TIMETABLE_STALE_HOURS:
                stale.append(room)
                continue
            diff = timetable_check.first_difference(hours, week)
            if diff is not None:
                differ.append((room, diff))

        today = now.strftime("%Y-%m-%d")
        if len(missing) == len(plans):
            if manual:
                _log("[Timetable] The radiators carry no timetable yet. This needs RAMSES ESP "
                     "1.13.0 or later, which reads the Evohome controller's timetable each night.")
            elif self.store.get("timetable_none_date") != today:
                self.store["timetable_none_date"] = today
                _log("[Timetable] None of the radiators carries a timetable from RAMSES ESP, so "
                     "the Evohome controller's timetable could not be checked against the "
                     "plans. This needs RAMSES ESP 1.13.0 or later, which reads it each night. "
                     "It is tried again each hour, and this is said once a day.",
                     level="WARNING")
            return False
        warned = self.store.get("timetable_warned")
        if not isinstance(warned, dict) or warned.get("date") != today:
            warned = {"date": today, "rooms": {}}
            self.store["timetable_warned"] = warned
        for room, diff in differ:
            entry = _timetable_entry(room, diff)
            if not manual and warned["rooms"].get(room) == entry:
                continue                  # said today already: not again at each retry
            warned["rooms"][room] = entry
            _log(f"[Timetable] {timetable_check.describe_difference(room, diff)} If Indigo "
                 f"stopped, this room would fall back to the controller's version.",
                 level="WARNING")
        unchecked = "missing:" + ",".join(sorted(missing)) + "|stale:" + ",".join(sorted(stale))
        if (stale or missing) and (manual or unchecked != self.store.get("timetable_unchecked_key")):
            # Said once for a given set of rooms, not on every hourly retry.
            self.store["timetable_unchecked_key"] = unchecked
            if stale:
                _log(f"[Timetable] RAMSES ESP has not read the Evohome timetable in the last "
                     f"{TIMETABLE_STALE_HOURS} hours for {timetable_check.join_names(stale)}, so "
                     f"they could not be checked.", level="WARNING")
            if missing:
                _log(f"[Timetable] {timetable_check.join_names(missing)} "
                     f"{'carries' if len(missing) == 1 else 'carry'} no timetable from RAMSES "
                     f"ESP, so {'it' if len(missing) == 1 else 'they'} could not be checked.",
                     level="WARNING")
        checked = len(plans) - len(missing) - len(stale)
        if not differ:
            if checked == 0:
                line = "[Timetable] No room could be checked: every timetable reading is missing or out of date."
            elif stale or missing:
                line = (f"[Timetable] The Evohome controller's timetable matches the plan in the "
                        f"{checked} room{'s' if checked != 1 else ''} that could be checked; "
                        f"{len(plans) - checked} could not be.")
            else:
                line = (f"[Timetable] The Evohome controller's timetable matches the plan in all "
                        f"{checked} rooms.")
            if manual:
                _log(line)
            else:
                self.logger.debug(line)

        # A room that could not be checked this time keeps the entry it had, so it is not
        # dropped from the key while unread and pushed again when read with the same
        # difference. A room leaves the key only once it is compared and found to match.
        before = {entry.split(":", 1)[0]: entry
                  for entry in str(self.store.get("timetable_alert_key", "") or "").split("|")
                  if entry}
        now_differ = {room: _timetable_entry(room, d) for room, d in differ}
        unread = set(stale) | set(missing)
        key = "|".join(now_differ[room] if room in now_differ else before[room]
                       for _dev_id, room, _hours in plans
                       if room in now_differ or (room in unread and room in before))
        if key != self.store.get("timetable_alert_key", ""):
            self.store["timetable_alert_key"] = key
            self._save_state()
            if differ:
                self._send_timetable_alert(differ)
        if not (stale or missing):
            self.store["timetable_unchecked_key"] = None
        return not (stale or missing)

    def _send_timetable_alert(self, differ):
        """One Pushover naming the rooms whose timetable differs, as compared this time."""
        rooms = [room for room, _d in differ]
        title = (f"Evohome timetable differs in the {rooms[0]}" if len(rooms) == 1
                 else f"Evohome timetable differs in {len(rooms)} rooms")
        body = (f"The timetable stored on the Evohome controller no longer matches the plan "
                f"for the {timetable_check.join_names(rooms)}. That timetable is what the "
                f"house falls back to if Indigo stops. "
                + " ".join(timetable_check.describe_difference(room, d) for room, d in differ)
                + " Write the plans to the controller again, or change the plan to match.")
        if self.overheat:
            self.overheat._send_pushover(title, body[:1024], priority=0)

    def actionCheckTimetable(self, action):
        self._check_timetable(datetime.now(), manual=True)

    def menuCheckTimetable(self, values_dict=None, type_id=None):
        self._check_timetable(datetime.now(), manual=True)
        return True

    def actionRunCycleNow(self, action):
        """Action: Force an immediate heating cycle."""
        _log("[Action] Manual heating cycle triggered")
        self._request_cycle()

    def actionSetAwayMode(self, action):
        """Action: Set or clear away mode via Indigo variable.

        Forces an immediate heating cycle so the change applies now rather
        than waiting up to runIntervalMins minutes for the next scheduled cycle.
        """
        active = str(action.props.get("awayActive", "true")).lower() == "true"
        update_variable(VAR_HOME_AWAY_ID, "true" if active else "false")
        _log(f"[Action] Away mode {'activated' if active else 'deactivated'}, so a heating "
             f"cycle runs now.")
        self._request_cycle()

    # -----------------------------------------------------------------------
    # Menu callbacks
    # -----------------------------------------------------------------------

    def menuStartTimedBoost1h(self, values_dict=None, type_id=None):
        """Menu: Start 1-hour timed boost."""
        self._start_timed_boost(hours=1)
        return True

    def menuStartTimedBoost2h(self, values_dict=None, type_id=None):
        """Menu: Start 2-hour timed boost."""
        self._start_timed_boost(hours=2)
        return True

    def menuCancelTimedBoost(self, values_dict=None, type_id=None):
        """Menu: Cancel timed boost immediately."""
        self._cancel_timed_boost(reason="menu cancel")
        return True

    def menuForceHeatingOn24h(self, values_dict=None, type_id=None):
        """Menu: Force whole-house heating on for 24h (override summer shut-off)."""
        self._start_summer_force(hours=24)
        return True

    def menuCancelForcedHeating(self, values_dict=None, type_id=None):
        """Menu: Cancel the 24h force-on and revert to the summer shut-off."""
        self._cancel_summer_force(reason="menu cancel")
        return True

    def menuStartEnSuiteDryingTest(self, values_dict=None, type_id=None):
        """Menu: start a 30-minute En Suite drying test run."""
        self._start_en_suite_drying(reason="a test run was requested", manual_minutes=30)
        return True

    def menuStopEnSuiteDrying(self, values_dict=None, type_id=None):
        """Menu: stop the En Suite drying run now."""
        if not self.store.get("en_suite_drying_active"):
            _log("[EnSuiteDrying] Nothing to stop: no drying run is going.")
            return True
        self._stop_en_suite_drying("it was stopped by hand")
        return True

    def menuShowEnSuiteDryingStatus(self, values_dict=None, type_id=None):
        """Menu: log the En Suite drying run status."""
        self._log_en_suite_drying_status()
        return True

    def menuShowSummerStatus(self, values_dict=None, type_id=None):
        """Menu: Show the whole-house summer shut-off status."""
        self._log_summer_status()
        return True

    def menuRunCycleNow(self, values_dict=None, type_id=None):
        """Menu: Run heating cycle now."""
        _log("[Menu] Manual heating cycle triggered")
        self._request_cycle()
        return True

    def menuShowStatus(self, values_dict=None, type_id=None):
        """Menu: Show current heating controller status."""
        _log("=== EvoHome Heating Controller Status ===")
        _log(f"  Away mode:           {self.store['is_away']}")
        _log(f"  Both-Out mode:       {self.store['is_both_out']}")
        _log(f"  Global boost:        {self.store['is_boost']}")
        _log(f"  Timed boost active:  {self.store['timed_boost_active']}")
        if self.store["timed_boost_active"]:
            expiry = self.store.get("timed_boost_expiry")
            _log(f"  Timed boost expiry:  {_local_clock(expiry) if expiry else 'N/A'}")
        _log(f"  En Suite morning:    {self.store['en_suite_morning_active']}")
        _log(f"  En Suite floor:      heats to {heating_logic.floor_heat_temp():.0f} degrees "
             f"from {_hour_words(heating_logic.floor_start_hour())}"
             f"{' (on early now)' if self.store.get('en_suite_floor_early') else ''}")
        _log(f"  Summer shut-off:     {self._summer_status_str()}")
        if self.overheat:
            rooms = self.overheat.get_overheating_rooms()
            if not rooms:
                _log("  Overheating rooms:   None")
            else:
                _log("  Overheating rooms:")
                for room in rooms:
                    data        = self.overheat.history.get(room, {})
                    current     = data.get("current_temp")
                    setpoint    = data.get("target_temp")
                    cur_str = f"{current:.1f}degC" if current is not None else "N/A"
                    set_str = f"{setpoint:.1f}degC" if setpoint is not None else "N/A"
                    _log(f"    {room:<24}  temp: {cur_str:<10}  setpoint: {set_str}")
        return True

    def menuShowOverheatStatus(self, values_dict=None, type_id=None):
        """Menu: Show overheat monitor status."""
        if self.overheat:
            for line in self.overheat.get_status_summary().split("\n"):
                _log(line)
        else:
            _log("[OverheatMonitor] Not yet initialised")
        return True

    def menuShowTimedBoostStatus(self, values_dict=None, type_id=None):
        """Menu: Show timed boost status."""
        if self.store["timed_boost_active"]:
            expiry = self.store.get("timed_boost_expiry")
            hrs    = self.store.get("timed_boost_hours", 0)
            rooms  = ", ".join(sorted(schedules.TIMED_BOOST_ROOMS))
            _log(f"[TimedBoost] ACTIVE: {hrs}h boost, "
                 f"ends {_local_clock(expiry) if expiry else 'N/A'}")
            _log(f"[TimedBoost] Rooms: {rooms}")
        else:
            _log("[TimedBoost] Not active")
        return True

    def menuToggleDebug(self, values_dict=None, type_id=None):
        """Menu: Toggle debug logging.

        showDebugInfo is a checkbox, so a real bool is stored, as the dialog stores it,
        and saved straight away like the timestamp toggle (review 07-12-2026, finding
        144): a pref written from a menu callback otherwise reaches disk only on a clean
        shutdown. The readers take a bool or the strings "true"/"false" alike.
        """
        self.debug = not self.debug
        self.pluginPrefs["showDebugInfo"] = self.debug
        try:
            self.savePluginPrefs()
        except AttributeError:
            pass   # outside Indigo (tests) there is no savePluginPrefs
        _log(f"[Debug] Debug logging {'enabled' if self.debug else 'disabled'}")
        return True

    def showPluginInfo(self, values_dict=None, type_id=None):
        """Menu: Re-display startup banner and current status."""
        extras = [("Timestamps in Log:", "ON" if self.timestamp_enabled else "OFF")]
        if log_startup_banner:
            log_startup_banner(self.pluginId, self.pluginDisplayName, self.pluginVersion, extras=extras)
        else:
            _log(f"{self.pluginDisplayName} v{self.pluginVersion}")
            for label, value in extras:
                _log(f"  {label} {value}")
        # Also show current status
        self.menuShowStatus(values_dict, type_id)

    def menuToggleTimestamps(self, values_dict=None, type_id=None):
        """Menu: the [HH:MM:SS.mmm] stamp on every line this plugin writes to the
        Event Log, on or off. The daily radiator log file keeps its times either way.

        One switch covers every route to the Event Log (log_stamp.py) as well as
        self.logger's filter. Saved straight away: a pref written from a menu
        callback otherwise only reaches disk on a clean shutdown.
        """
        self.timestamp_enabled = not self.timestamp_enabled
        self.pluginPrefs["timestampEnabled"] = self.timestamp_enabled
        log_stamp.set_enabled(self.timestamp_enabled)
        if self._ts_filter:
            self._ts_filter.enabled = self.timestamp_enabled
        try:
            self.savePluginPrefs()
        except AttributeError:
            pass   # outside Indigo (tests) there is no savePluginPrefs
        state = "ON" if self.timestamp_enabled else "OFF"
        _log(f"[{self.pluginDisplayName}] Timestamps in Log -> {state}")
        return True
