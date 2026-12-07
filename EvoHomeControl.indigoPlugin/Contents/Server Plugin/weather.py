#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    weather.py
# Description: WeatherData class — Ecowitt primary / OWM fallback outdoor temperature
# Author:      CliveS & Claude Sonnet 4.6
# Date:        30-04-2026
# Version:     1.4

import os
import json
import tempfile
import logging
import datetime
import time

import indigo  # noqa — available in plugin context

from log_stamp import stamp as _stamp

# _slog()'s level= wants a Python logging int; a STRING is silently
# ignored and the line logs as Info. Translate string levels at the choke point.
_LOG_LEVELS = {
    "INFO":     logging.INFO,
    "WARNING":  logging.WARNING,
    "ERROR":    logging.ERROR,
    "DEBUG":    logging.DEBUG,
    "CRITICAL": logging.CRITICAL,
}


def _slog(message, level="INFO"):
    """indigo.server.log with string-level translation (string levels are otherwise
    silently downgraded to Info by Indigo)."""
    lvl = _LOG_LEVELS.get(level.upper(), logging.INFO) if isinstance(level, str) else level
    indigo.server.log(_stamp(message), level=lvl)


# The WARNING for a move onto the fallback outdoor temperature is given at most once in
# this many seconds (audit of batch A3, N4); the moves in between are DEBUG lines, written
# only while the plugin's debug switch is on (audit of batch A4, N3). A spell on the
# fallback that began without its WARNING gets it once it has lasted this long.
FALLBACK_WARN_GAP_SECS = 30 * 60

# OWM weather condition codes that indicate snow or freezing precipitation
# 600-622: all snow variants  |  511: freezing rain
_SNOW_CODES = frozenset(range(600, 623)) | {511}


# A reading older than these is not used. MEASURED 28-09-2026: the Ecowitt outdoor
# sensor's lastUpdate state moves about every 15 seconds, and its longest gap in 30
# days was 4 minutes. The Ecowitt plugin never sets deviceOnline to False, so the
# age is the only sign that the station has stopped. OWM is fetched every 15
# minutes while heating; three hours old means the fetches are failing.
ECOWITT_MAX_AGE_SECS = 1800
OWM_MAX_AGE_SECS     = 3 * 3600


def unit_kind(unit):
    """'C' or 'F' for a temperature unit as the Ecowitt plugin writes it ('degC',
    'degF'), or None when it is missing or not one of the two. Only the letters count,
    so 'degC', 'C' and 'Celsius' are all Celsius."""
    letters = "".join(ch for ch in str(unit or "").lower() if "a" <= ch <= "z")
    if letters in ("c", "degc", "celsius", "degreesc", "degreescelsius"):
        return "C"
    if letters in ("f", "degf", "fahrenheit", "degreesf", "degreesfahrenheit"):
        return "F"
    return None


def ecowitt_celsius(states):
    """(degrees Celsius, None) from an Ecowitt device's states, or (None, problem).

    The Ecowitt plugin writes 'temperature' in the unit its own Configure dialog is set
    to, and 'temperatureUnit' beside it. Read as Celsius whatever the unit, a 40 degF
    morning was 40 degrees and every radiator went to 8 (review 07-12-2026, finding 2).
    A missing unit, or one that is neither, is no reading: guessing would turn an
    unknown into a value. A Celsius reading comes out exactly as written."""
    raw = states.get("temperature")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, "a temperature that is not a number"
    unit = states.get("temperatureUnit")
    kind = unit_kind(unit)
    if kind == "C":
        return value, None
    if kind == "F":
        return (value - 32.0) * 5.0 / 9.0, None
    text = str(unit or "").strip()
    if not text:
        return None, "no temperature unit"
    shown = text[:20].encode("ascii", "replace").decode("ascii")
    return None, f"a temperature unit EvoHomeControl cannot read ('{shown}')"


class WeatherData:
    """
    Outdoor temperature with Ecowitt as primary source, OWM as fallback.

    Priority when bypass=False (normal operation):
      1. Ecowitt outdoor sensor device state (ecowitt_dev_id)
      2. OWM One Call API 3.0 (cached, 15-min TTL, ~96 calls/day)
      3. bypass_temp (last-resort configured value)

    When bypass=True (Ecowitt unavailable):
      1. OWM cached/fetched temperature
      2. bypass_temp
    """

    def __init__(self, api_key, cache_path, lat=None, lon=None,
                 bypass=False, bypass_temp=6.0, cache_ttl_secs=900,
                 ecowitt_dev_id=None, debug_on=None):
        # lat/lon are None when there is no usable location (plugin._resolve_location):
        # then nothing is fetched from OpenWeatherMap, and get_outdoor_temp() falls back
        # to bypass_temp. They used to default to 0,0, open sea at about 27 degrees all
        # year, which held every radiator at 8 (review 07-12-2026, finding 3).
        self.api_key        = api_key
        self.cache_path     = cache_path
        self.lat            = lat
        self.lon            = lon
        self._rebuild_url()
        self.bypass         = bypass
        self.bypass_temp    = bypass_temp
        self.ttl            = cache_ttl_secs
        self.ecowitt_dev_id = ecowitt_dev_id

        self.current      = {}
        self.minutely     = []
        self.hourly       = []
        self.daily        = []
        self.last_update  = None

        # Ecowitt warning rate-limit: only log once per failure type per
        # _ECOWITT_WARN_INTERVAL seconds, so a missing/offline sensor does
        # not flood the event log every cycle.
        self._ecowitt_last_warn = {}   # {reason: timestamp}
        self._ECOWITT_WARN_INTERVAL = 1800  # 30 minutes
        # The unit problem last warned about, so it is said once, not every cycle.
        self._ecowitt_unit_problem = None
        # Where get_outdoor_temp() last took its figure: "ecowitt", "owm" or "fallback".
        # A move onto the fallback, and back off it, is said once each (finding 48).
        self.outdoor_source = None
        # When the fallback WARNING was last given, and whether the present spell on the
        # fallback had one (audit of batch A3, N4).
        self._fallback_warned_at = None
        self._fallback_spell_warned = False
        # When the present spell on the fallback began (audit of batch A4, N3).
        self._fallback_spell_since = None
        # Asked before a DEBUG line is written: the plugin's own debug switch (its
        # showDebugInfo setting, read live so the menu toggle counts). A DEBUG line given
        # to indigo.server.log is written whatever the switch says (audit of batch A4, N3).
        self.debug_on = debug_on if callable(debug_on) else (lambda: False)
        # The OpenWeatherMap problem and the cache problem last logged, so a missing key,
        # a failed fetch or an unreadable cache is said once and again only when it
        # changes (review 07-12-2026, finding 53). Each used to be logged at every
        # heating check: about 288 warnings a day with no key, and 12 errors an hour
        # while OpenWeatherMap was down.
        self._fetch_problem = None
        self._cache_problem = None

    def _rebuild_url(self):
        """(Re)build the OWM One Call URL from the current key + coordinates."""
        self.api_url = (
            f"https://api.openweathermap.org/data/3.0/onecall"
            f"?lat={self.lat}&lon={self.lon}&appid={self.api_key}"
            f"&units=metric&exclude=alerts"
        )

    @property
    def has_location(self):
        """True when there is a location to ask OpenWeatherMap about."""
        return self.lat is not None and self.lon is not None

    def set_credentials(self, api_key, lat, lon):
        """Update key + coordinates and rebuild the request URL. Used by
        closedPrefsConfigUi so a changed API key or location takes effect
        immediately rather than only after a plugin restart. Weather fetched for
        another place, or for none, is dropped, so it is not used for the new one."""
        if (lat, lon) != (self.lat, self.lon):
            self.current, self.minutely, self.hourly, self.daily = {}, [], [], []
            self.last_update = None
        self.api_key = api_key
        self.lat     = lat
        self.lon     = lon
        self._rebuild_url()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self):
        """
        Refresh weather data, using cache if still fresh.
        Returns True on success (cache hit or fresh fetch), False on failure.
        """
        now_ts = time.time()

        # No location, no weather: the cache may hold an answer for open sea or for
        # another place, and a fetch would ask about one. startup() and the Configure
        # save say why once; saying it here would repeat it every fetch.
        if not self.has_location:
            return False

        # --- Try cache first ---
        try:
            if os.path.exists(self.cache_path):
                with open(self.cache_path, 'r', encoding='utf-8') as f:
                    cached = json.load(f)
                age_secs = now_ts - float(cached.get('fetched_at', 0))
                if age_secs < self.ttl:
                    data = cached.get('data', {})
                    if isinstance(data, dict) and isinstance(data.get('current'), dict):
                        self._take(data)
                        self._cache_problem = None
                        return True  # cache hit - no log to avoid file write noise
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            # A cache that is not laid out as this module writes it is a cache miss.
            problem = type(e).__name__
            if problem != self._cache_problem:
                self._cache_problem = problem
                _slog(f"[Weather] The weather cache could not be read ({e}), so the "
                      f"weather is fetched afresh. This is not repeated unless the "
                      f"problem changes.", level="WARNING")

        # --- Cache miss or stale: fetch from OWM ---
        if not self.api_key:
            self.note_key()
            return False

        try:
            import requests
            response = requests.get(self.api_url, timeout=10)
            response.raise_for_status()
            data = response.json()

            if not isinstance(data, dict) or not isinstance(data.get('current'), dict):
                self._note_fetch_problem(
                    "no current",
                    "OpenWeatherMap's reply held no current conditions, so it was not "
                    "used. It is asked again at each heating check, and this is not "
                    "repeated unless the problem changes.", "ERROR")
                return False

            self._take(data)
            self._note_fetch_ok()

            # Write cache atomically (temp file + os.replace) so a crash mid-write
            # cannot leave a truncated cache that the reader then trusts.
            try:
                cache_dir = os.path.dirname(self.cache_path)
                if cache_dir:
                    os.makedirs(cache_dir, exist_ok=True)
                # A temporary file of its own, so two writers can never share one.
                fd, tmp = tempfile.mkstemp(prefix=os.path.basename(self.cache_path) + ".",
                                           suffix=".tmp", dir=os.path.dirname(self.cache_path) or ".")
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    json.dump({'fetched_at': now_ts, 'data': data}, f)
                    f.flush()
                    os.fsync(f.fileno())
                # mkstemp makes the file private (0600); keep the mode the old file had.
                try:
                    os.chmod(tmp, os.stat(self.cache_path).st_mode & 0o777)
                except OSError:
                    os.chmod(tmp, 0o644)
                os.replace(tmp, self.cache_path)
                self._cache_problem = None
            except OSError as e:
                _slog(
                    f"[Weather] Cache write error (data still usable): {e}",
                    level="WARNING"
                )

            return True

        except Exception as e:
            # requests exception text can echo the full request URL, which carries
            # the OWM API key as ?appid=<key> - redact it before it reaches the log.
            msg = str(e)
            if self.api_key:
                msg = msg.replace(self.api_key, "***")
            # Keyed on the kind of failure, not its text: a connection error's text
            # carries a new object address every time.
            status = getattr(getattr(e, "response", None), "status_code", None)
            key = type(e).__name__ + (f" {status}" if status is not None else "")
            self._note_fetch_problem(
                key,
                f"Fetching the weather from OpenWeatherMap failed: {msg}. It is tried "
                f"again at each heating check, and this is not repeated unless the "
                f"problem changes.", "ERROR")
            return False

    def _take(self, data):
        """Keep a One Call reply whose 'current' is a dict. The forecast lists are kept
        only when they are lists, so a reply that breaks OpenWeatherMap's documented
        layout cannot stop the snow check (review 07-12-2026, finding 45)."""
        self.current     = data['current']
        self.minutely    = _list_or_empty(data.get('minutely'))
        self.hourly      = _list_or_empty(data.get('hourly'))
        self.daily       = _list_or_empty(data.get('daily'))
        self.last_update = datetime.datetime.now()

    def note_key(self):
        """Say once that there is no OpenWeatherMap API key, and nothing while there is
        one. Called at startup, after a Configure save and by update(), so the warning
        is given once whichever comes first, and again after a key is set and removed."""
        if self.api_key:
            if self._fetch_problem == "no key":
                self._fetch_problem = None
            return
        self._note_fetch_problem(
            "no key",
            "There is no OpenWeatherMap API key, so no weather is fetched from it. Set "
            "OWM_API_KEY in IndigoSecrets.py, or the OWM API key box in Configure.",
            "WARNING")

    def _note_fetch_problem(self, key, message, level):
        """Log an OpenWeatherMap problem once, and again only when it changes."""
        if key == self._fetch_problem:
            return
        self._fetch_problem = key
        _slog(f"[Weather] {message}", level=level)

    def _note_fetch_ok(self):
        """Say once that fetches work again after a problem was logged."""
        if self._fetch_problem is not None:
            self._fetch_problem = None
            _slog("[Weather] The weather is being fetched from OpenWeatherMap again.")

    def get_current(self, key, default=None):
        """Return a value from the current conditions dict."""
        return self.current.get(key, default) if self.current else default

    def get_outdoor_temp(self):
        """
        Return best available outdoor temperature as float, or bypass_temp.

        Priority when bypass=False (Ecowitt active):
          1. Ecowitt outdoor sensor device state
          2. OWM cached/fetched temperature
          3. bypass_temp (last-resort configured value)

        When bypass=True (Ecowitt unavailable):
          1. OWM cached/fetched temperature
          2. bypass_temp

        Never returns None, so it is right for the heating cycle, which must always
        have a number to work with. A rule that must know whether it is REALLY cold
        uses get_measured_outdoor_temp() instead.
        """
        # --- Primary: Ecowitt (when bypass=False and device configured) ---
        ecowitt = self._ecowitt_temp()
        if ecowitt is not None:
            self._set_source("ecowitt")
            return ecowitt

        # --- Secondary: OWM, if it is recent. self.current is never cleared, so a
        # run of failed fetches would otherwise hand back the last reading for ever.
        owm_temp = self.get_current('temp') if self._owm_age_secs() <= OWM_MAX_AGE_SECS else None
        if owm_temp is not None:
            try:
                value = float(owm_temp)
                self._set_source("owm")
                return value
            except (ValueError, TypeError):
                pass

        # --- Last resort ---
        self._set_source("fallback")
        return self.bypass_temp

    def _set_source(self, source):
        """Record where the outdoor temperature came from. A move onto the configured
        fallback is said once as a warning, and a move back to a real reading once
        (review 07-12-2026, finding 48): nothing used to say that the house was running
        on the fallback, and the hourly lines that name the source reach the event log
        only when the hourly dump is switched on.

        The WARNING is given at most once in FALLBACK_WARN_GAP_SECS, with DEBUG lines in
        between, and the INFO for the move back only after a spell that had its WARNING
        (audit of batch A3, N4): an Ecowitt reading sitting at its age limit could
        otherwise flap the pair into the event log every few minutes.

        The DEBUG lines are written only while the plugin's debug switch is on, and a
        spell that began without its WARNING gets it once it has lasted
        FALLBACK_WARN_GAP_SECS, and then counts as warned, so its move back is INFO
        (audit of batch A4, N3). A clock that has gone backwards cannot say how long it
        has been, so it is taken as long enough."""
        was = self.outdoor_source
        self.outdoor_source = source
        if source == "fallback":
            now = time.time()
            if source == was:
                since = self._fallback_spell_since
                if (not self._fallback_spell_warned and since is not None
                        and (now - since >= FALLBACK_WARN_GAP_SECS or now < since)):
                    self._fallback_warned_at = now
                    self._fallback_spell_warned = True
                    _slog(f"[Weather] There has been no outdoor temperature from the Ecowitt "
                          f"sensor or OpenWeatherMap for half an hour, so the heating works "
                          f"from the fallback of {self.bypass_temp:g} degrees until a "
                          f"reading comes back.", level="WARNING")
                return
            self._fallback_spell_since = now
            last = self._fallback_warned_at
            loud = last is None or now - last >= FALLBACK_WARN_GAP_SECS or now < last
            if loud:
                self._fallback_warned_at = now
            self._fallback_spell_warned = loud
            text = (f"[Weather] There is no outdoor temperature from the Ecowitt sensor or "
                    f"OpenWeatherMap, so the heating works from the fallback of "
                    f"{self.bypass_temp:g} degrees until a reading comes back.")
            if loud:
                _slog(text, level="WARNING")
            else:
                self._debug(text)
        elif was == "fallback":
            name = "the Ecowitt sensor" if source == "ecowitt" else "OpenWeatherMap"
            text = (f"[Weather] The outdoor temperature comes from {name} again, so the "
                    f"fallback of {self.bypass_temp:g} degrees is no longer used.")
            if self._fallback_spell_warned:
                _slog(text, level="INFO")
            else:
                self._debug(text)
            self._fallback_spell_warned = False
            self._fallback_spell_since = None

    def _debug(self, text):
        """A DEBUG line, written only while the plugin's debug switch is on. A switch
        that cannot be read counts as off."""
        try:
            on = bool(self.debug_on())
        except Exception:
            on = False
        if on:
            _slog(text, level="DEBUG")

    def owm_age_secs(self):
        """Seconds since the OpenWeatherMap data in memory was loaded, or infinity when
        none has been. For the hourly log, which must not show old conditions as
        current (finding 49)."""
        return self._owm_age_secs()

    def _owm_age_secs(self):
        """Seconds since the OWM data in memory was loaded, or infinity if never."""
        if self.last_update is None:
            return float("inf")
        return (datetime.datetime.now() - self.last_update).total_seconds()

    def get_measured_outdoor_temp(self, max_owm_age_secs=3600):
        """
        A real outdoor reading, or None. Never the configured fallback temperature.

        Ecowitt first, then OpenWeatherMap - but only OWM data loaded within the
        last max_owm_age_secs, because self.current is never cleared: after the
        summer shut-off stops the hourly fetches it would otherwise hand back a
        reading from days ago as if it were now.
        """
        ecowitt = self._ecowitt_temp()
        if ecowitt is not None:
            return ecowitt
        if self.last_update is None:
            return None
        age = (datetime.datetime.now() - self.last_update).total_seconds()
        if age > max_owm_age_secs:
            return None
        owm_temp = self.get_current('temp')
        if owm_temp is None:
            return None
        try:
            return float(owm_temp)
        except (ValueError, TypeError):
            return None

    def _ecowitt_temp(self):
        """The Ecowitt outdoor reading as a float, or None when bypassed, not
        configured, offline or unreadable (each failure warns, rate-limited)."""
        if self.bypass or not self.ecowitt_dev_id:
            return None
        try:
            dev = indigo.devices[self.ecowitt_dev_id]
            online = dev.states.get("deviceOnline", True)
            temp   = dev.states.get("temperature")
            age    = self._ecowitt_age_secs(dev)
            if online and temp is not None and age is not None and age > ECOWITT_MAX_AGE_SECS:
                self._warn_ecowitt(
                    "stale",
                    f"The Ecowitt outdoor reading has not changed for {age / 60:.0f} "
                    f"minutes, so it is not used until it does."
                )
                return None
            if online and temp is not None:
                celsius, problem = ecowitt_celsius(dev.states)
                self._note_unit_problem(problem)
                return celsius
            # Distinguish the two failure modes so the log is meaningful
            if not online:
                self._warn_ecowitt(
                    "offline",
                    "The Ecowitt outdoor sensor is offline, so its reading is not used."
                )
            else:
                self._warn_ecowitt(
                    "no_temp",
                    "The Ecowitt outdoor sensor has no temperature, so it is not used."
                )
        except (KeyError, ValueError, TypeError) as e:
            self._warn_ecowitt(
                "read_error",
                f"The Ecowitt outdoor sensor could not be read ({e}), so it is not used."
            )
        return None

    @staticmethod
    def _ecowitt_age_secs(dev, now_epoch=None):
        """Seconds since the Ecowitt plugin last wrote this sensor: its lastUpdate
        state, else the device's lastChanged. None when neither can be read.

        Both are local times with no offset. On the night the clocks go back the hour
        01:00-01:59 happens twice, and a reading 50 minutes old read as 10 minutes in
        the future, so a stale outdoor temperature passed for fresh (1.25.0, review
        finding 4). Both meanings are tried and the newer one that is not in the future
        is taken, as heating_logic does for zone readings."""
        now = time.time() if now_epoch is None else now_epoch
        raw = dev.states.get("lastUpdate")
        if raw:
            try:
                seen = datetime.datetime.strptime(str(raw)[:19], "%Y-%m-%d %H:%M:%S")
                return _local_age_secs(seen, now)
            except (ValueError, TypeError):
                pass
        changed = getattr(dev, "lastChanged", None)
        if isinstance(changed, datetime.datetime):
            if changed.tzinfo is not None:
                return now - changed.timestamp()
            return _local_age_secs(changed, now)
        return None

    def get_precipitation_forecast(self, minutes=60):
        """Return precipitation forecast for next N minutes."""
        return list(self.minutely[:minutes]) if self.minutely else []

    def get_hourly_forecast(self, hours=48):
        """Return hourly forecast for next N hours."""
        return list(self.hourly[:hours]) if self.hourly else []

    def get_daily_forecast(self, days=7):
        """Return daily forecast for next N days."""
        return list(self.daily[:days]) if self.daily else []

    def _note_unit_problem(self, problem):
        """Say once that the Ecowitt reading is in a unit that cannot be read, and what
        is used instead; a problem that clears and comes back is said again."""
        if problem == self._ecowitt_unit_problem:
            return
        self._ecowitt_unit_problem = problem
        if problem is None:
            _slog("[Weather] The Ecowitt outdoor reading can be read again, so it is used again.")
            return
        _slog(f"[Weather] The Ecowitt outdoor sensor has {problem}, so its reading is not "
              f"used. The heating takes the outdoor temperature from OpenWeatherMap "
              f"instead, or the fallback of {self.bypass_temp:g} degrees when that has "
              f"none, until it does.", level="WARNING")

    def _warn_ecowitt(self, reason, message):
        """Rate-limited warning for Ecowitt issues (one per reason per 30 min)."""
        now_ts   = time.time()
        last_ts  = self._ecowitt_last_warn.get(reason, 0)
        if now_ts - last_ts >= self._ECOWITT_WARN_INTERVAL:
            _slog(f"[Weather] {message}", level="WARNING")
            self._ecowitt_last_warn[reason] = now_ts

    def get_snow_forecast(self, hours=12, now_ts=None):
        """
        Scan hourly forecast for snow or freezing precipitation in next N hours.

        Returns a list of dicts (one per affected hour):
            hour_offset  — hours from now (0 = this hour)
            time_str     — formatted as HH:MM
            mm           — expected accumulation in mm (may be 0.0 if OWM omits it)
            description  — e.g. "Light Snow", "Heavy Snow"

        Empty list means no snow expected within the window.

        Hours are chosen by their own forecast time, not by position in the list:
        self.hourly is never cleared, so after failed fetches its first entries are
        hours that have already passed, and their snow would keep the heating boost
        on. A forecast older than OWM_MAX_AGE_SECS (the limit the outdoor reading
        uses) is not trusted at all, and an hour with no time is skipped.
        """
        if self._owm_age_secs() > OWM_MAX_AGE_SECS:
            return []
        now_ts  = time.time() if now_ts is None else now_ts
        horizon = now_ts + hours * 3600
        results = []
        for entry in _list_or_empty(self.hourly):
            # An hour not laid out as One Call 3.0 documents it is skipped, so one bad
            # entry cannot stop the heating cycle (review 07-12-2026, finding 45).
            try:
                hour = _snow_hour(entry, now_ts, horizon)
            except (TypeError, ValueError, AttributeError, KeyError, IndexError,
                    OverflowError, OSError):
                continue
            if hour is not None:
                results.append(hour)
        return results


def _list_or_empty(value):
    """value when it is a list, else an empty list."""
    return value if isinstance(value, list) else []


def _snow_hour(entry, now_ts, horizon):
    """One hourly forecast entry as a snow hour (see get_snow_forecast), or None when
    it is not inside the window or forecasts no snow. Raises on an entry that is not
    laid out as OpenWeatherMap documents it."""
    hour_ts = int(entry.get("dt", 0))
    # OWM stamps each hour with its START, so the current hour is the one whose start
    # is less than an hour ago.
    if hour_ts <= 0 or hour_ts + 3600 <= now_ts or hour_ts >= horizon:
        return None
    first = (entry.get("weather") or [{}])[0]
    if first.get("id", 0) not in _SNOW_CODES:
        return None
    # The weather code decides that it snows. An amount that cannot be read counts as
    # none given, so the hour still counts.
    try:
        mm = float((entry.get("snow") or {}).get("1h", 0.0))
    except (TypeError, ValueError, AttributeError):
        mm = 0.0
    if mm != mm or mm < 0.0:
        mm = 0.0
    return {
        "hour_offset": max(0, int((hour_ts - now_ts) // 3600)),
        "time_str":    datetime.datetime.fromtimestamp(hour_ts).strftime("%H:%M"),
        "mm":          mm,
        "description": str(first.get("description", "snow")).title(),
    }


def _local_age_secs(seen, now_epoch):
    """Age in seconds of a naive local-time reading, trying both meanings of a time in
    the repeated hour (fold 0 the earlier one, BST here; fold 1 the later, GMT). A naive
    datetime's timestamp() reads it in this Mac's own zone and honours the fold, which
    is the zone the Ecowitt plugin writes in. A reading cannot come from the future, so
    of the ages that are not negative the smaller is taken; if both are negative the
    larger, which is the closer to now."""
    ages = sorted(now_epoch - seen.replace(tzinfo=None, fold=f).timestamp() for f in (0, 1))
    usable = [a for a in ages if a >= 0]
    return usable[0] if usable else ages[-1]
