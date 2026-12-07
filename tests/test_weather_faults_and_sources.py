#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_weather_faults_and_sources.py
# Description: The weather side of the heating cycle (review 07-12-2026, findings 45, 48,
#              49, 53 and 54).
#              - A reply that breaks OpenWeatherMap's documented layout, or a fault in the
#                weather update or the snow forecast, never stops the heating cycle.
#              - The move onto the configured fallback temperature is said once, and the
#                move back once. A flap is a WARNING at most once in 30 minutes, with
#                DEBUG between while the debug switch is on, and the move back is INFO
#                only after a WARNING. A quiet spell on the fallback gets its WARNING
#                once it has lasted 30 minutes. The Ecowitt warnings no longer claim
#                OpenWeatherMap takes over when it may not.
#              - Old OpenWeatherMap conditions are not shown as current in the hourly lines.
#              - A missing key, a failed fetch or an unreadable cache is said once, and
#                again when it changes; working fetches after a problem are said once.
#              - The all-time outdoor records never take the fallback.
#              Drives the real WeatherData and the real heating cycle body. Nothing is
#              fetched: requests is a stand-in, so the suite runs where it is not installed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import datetime
import json
import os
import sys
import time
import types

import pytest

import scratch_folders
import weather as wx

KEY     = "made-up-key"
DEV_ID  = 4321
WARNING = 30
ERROR   = 40


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _HTTPError(Exception):
    def __init__(self, status):
        super().__init__(f"{status} Client Error for url: https://api.example/?appid={KEY}")
        self.response = types.SimpleNamespace(status_code=status)


class _Requests(types.ModuleType):
    """A stand-in for requests: each get() takes the next reply (the last one repeats).
    A reply is a payload, or an exception to raise."""

    def __init__(self):
        super().__init__("requests")
        self.replies = [ConnectionError("no reply set up in this test")]
        self.calls   = 0

    def get(self, url, timeout=None):
        self.calls += 1
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, BaseException):
            raise reply
        return _Response(reply)


class _Device:
    def __init__(self, states):
        self.states = dict(states)


@pytest.fixture
def rec(indigo_mod, monkeypatch):
    rec = types.SimpleNamespace(lines=[], requests=_Requests())
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        log=lambda msg, level=None, **k: rec.lines.append((str(msg), level)),
        getInstallFolderPath=lambda: scratch_folders.INSTALL_FOLDER,
        getPlugin=lambda pid: None))
    monkeypatch.setattr(indigo_mod, "devices", {})
    monkeypatch.setitem(sys.modules, "requests", rec.requests)
    rec.devices = indigo_mod.devices
    return rec


def _weather(key=KEY, cache=None, **kw):
    """WeatherData with a location and a cache that is never fresh, so every update()
    asks the stand-in requests module."""
    return wx.WeatherData(api_key=key, lat=53.5, lon=-1.25, bypass_temp=6.0,
                          cache_path=cache or os.path.join(scratch_folders.scratch_dir(), "c.json"),
                          cache_ttl_secs=0, **kw)


def _said(rec, text, level=None):
    return [m for m, lvl in rec.lines if text in m and (level is None or lvl == level)]


def _good_reply(temp=5.0):
    return {"current": {"temp": temp, "weather": [{"description": "light rain"}]},
            "hourly": [], "minutely": [], "daily": []}


# ---------------------------------------------------------------------------
# Finding 53: problems said once, again on change, and the recovery once
# ---------------------------------------------------------------------------
def test_no_key_is_said_once_however_often_the_weather_is_updated(rec):
    w = _weather(key="")
    w.note_key()                                  # startup
    for _ in range(5):
        assert w.update() is False
    assert len(_said(rec, "no OpenWeatherMap API key", WARNING)) == 1
    assert rec.requests.calls == 0


def test_a_key_set_and_removed_again_is_said_again(rec):
    w = _weather(key="")
    w.note_key()
    w.set_credentials(KEY, 53.5, -1.25)
    w.note_key()
    w.set_credentials("", 53.5, -1.25)
    w.note_key()
    w.update()
    assert len(_said(rec, "no OpenWeatherMap API key", WARNING)) == 2


def test_a_failing_fetch_is_said_once_then_its_recovery_once(rec):
    w = _weather()
    rec.requests.replies = [ConnectionError(f"pool at 0x{n:x}, appid={KEY}") for n in range(4)]
    rec.requests.replies.append(_good_reply())
    for _ in range(4):
        assert w.update() is False
    failed = _said(rec, "Fetching the weather from OpenWeatherMap failed", ERROR)
    assert len(failed) == 1
    assert KEY not in failed[0] and "***" in failed[0]
    assert w.update() is True
    assert w.update() is True
    assert len(_said(rec, "fetched from OpenWeatherMap again")) == 1
    rec.requests.replies = [ConnectionError("down again")]
    w.update()
    assert len(_said(rec, "Fetching the weather from OpenWeatherMap failed", ERROR)) == 2


def test_a_different_problem_is_said_again(rec):
    w = _weather()
    rec.requests.replies = [ConnectionError("no route"), _HTTPError(401), _HTTPError(401),
                            _HTTPError(429)]
    for _ in range(4):
        w.update()
    failed = _said(rec, "Fetching the weather from OpenWeatherMap failed", ERROR)
    assert len(failed) == 3
    assert all(KEY not in m for m in failed)


def test_a_reply_with_no_current_conditions_is_said_once(rec):
    w = _weather()
    rec.requests.replies = [{"hourly": []}, ["not", "a", "dict"], {"current": "junk"}]
    for _ in range(3):
        assert w.update() is False
    assert len(_said(rec, "held no current conditions", ERROR)) == 1
    assert w.current == {}


@pytest.mark.parametrize("content, said", [
    ("[1, 2]", 1),
    ('{"fetched_at": "yesterday", "data": {}}', 1),
    ("not json", 1),
    ('{"fetched_at": 1, "data": ["x"]}', 0),       # readable, but holds no weather
])
def test_an_unreadable_cache_is_said_once_and_is_a_cache_miss(rec, content, said):
    cache = os.path.join(scratch_folders.scratch_dir(), "c.json")
    with open(cache, "w", encoding="utf-8") as f:
        f.write(content)
    w = _weather(cache=cache)
    w.ttl = 10 ** 10                              # a readable cache would be fresh
    rec.requests.replies = [ConnectionError("down")]
    for _ in range(3):
        assert w.update() is False
    assert len(_said(rec, "weather cache could not be read", WARNING)) == said
    assert rec.requests.calls == 3, "every update asks OpenWeatherMap instead"


# ---------------------------------------------------------------------------
# Finding 45: a reply that breaks the documented layout never stops anything
# ---------------------------------------------------------------------------
def test_forecast_lists_that_are_not_lists_are_dropped(rec):
    w = _weather()
    rec.requests.replies = [{"current": {"temp": 4.0}, "hourly": {"0": "x"},
                             "minutely": "junk", "daily": None}]
    assert w.update() is True
    assert (w.hourly, w.minutely, w.daily) == ([], [], [])
    assert w.get_snow_forecast(12) == []


def test_a_malformed_forecast_hour_is_skipped_and_the_good_ones_kept(rec):
    w = _weather()
    now = time.time()
    w.last_update = datetime.datetime.now()
    w.hourly = [
        "junk",
        {"dt": "soon"},
        {"dt": now + 600, "weather": {"id": 600}},
        {"dt": now + 3600, "weather": ["text"]},
        {"dt": now + 7200, "weather": [{"id": 601, "description": "snow"}], "snow": 5},
        {"dt": now + 10800, "weather": [{"id": 600, "description": "light snow"}],
         "snow": {"1h": "2.5"}},
        {"dt": now + 14400, "weather": [{"id": 800}]},
    ]
    hours = w.get_snow_forecast(12, now_ts=now)
    assert [h["mm"] for h in hours] == [0.0, 2.5]
    assert hours[1]["description"] == "Light Snow"


@pytest.mark.parametrize("current", [
    {"weather": [], "rain": 3, "snow": {"1h": "lots"}, "sunrise": "x", "sunset": "y"},
    {"weather": None, "rain": {"1h": None}, "wind_speed": "fast"},
    {"weather": ["text"], "snow": [1]},
    {"weather": {"description": "odd"}},
])
def test_malformed_current_conditions_never_stop_the_hourly_lines(rec, plugin_mod, current):
    w = _weather()
    w.current, w.last_update = dict(current, temp=5.0), datetime.datetime.now()
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.store, p.weather = {}, {}, w
    lines = []
    p._log_weather_section(lambda msg, level="INFO": lines.append(msg), 5.0, 0.0)
    assert "OWM Conditions                N/A" in lines
    assert not [line for line in lines if "Precipitation" in line]


@pytest.fixture
def body(plugin_mod, monkeypatch):
    """The heating cycle body with every step but the weather ones stubbed."""
    lines, steps, records = [], [], []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    monkeypatch.setattr(plugin_mod, "update_variable",
                        lambda var, value: records.append((var, value)))
    monkeypatch.setattr(plugin_mod, "get_variable_value", lambda var, default=None: default)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.debug = False
    p.weather = None
    p.store = {"last_header_hour": None, "tick_faults": {}}
    p.overheat = types.SimpleNamespace(save_history=lambda: None)
    p._summer_lockout_active       = lambda: False
    p._announce_summer_lockout_end = lambda: None
    p._read_mode_variables         = lambda: None
    p._save_setpoint_cache         = lambda: None
    p._log_hourly_header           = lambda *a, **k: None
    p._process_all_rooms           = lambda *a, **k: steps.append("rooms")
    p._record_boost_outcome        = lambda: None
    p._flush_log_buffers           = lambda hourly: None
    p._update_controller_device    = lambda *a: None
    return types.SimpleNamespace(p=p, lines=lines, steps=steps, records=records)


def _errors(body, tag):
    return [m for m, lvl in body.lines if lvl == "ERROR" and m.startswith(f"[{tag}]")]


def test_a_snow_forecast_that_raises_does_not_stop_the_rooms(body, rec):
    body.p.weather = _weather()
    body.p.weather.get_snow_forecast = lambda hours: 1 / 0
    body.p._run_heating_cycle_body()
    body.p._run_heating_cycle_body()
    assert body.steps == ["rooms", "rooms"]
    assert len(_errors(body, "Snow")) == 1
    assert body.p.store["snow_forecast"] == []


def test_a_weather_update_that_raises_does_not_stop_the_rooms(body, rec):
    body.p.weather = _weather()

    def broken():
        raise RuntimeError("weather module fault")
    body.p.weather.update = broken
    body.p._run_heating_cycle_body()
    body.p._run_heating_cycle_body()
    assert body.steps == ["rooms", "rooms"]
    assert len(_errors(body, "Weather")) == 1


# ---------------------------------------------------------------------------
# Finding 54: the all-time records never take the fallback
# ---------------------------------------------------------------------------
def _record_ids(plugin_mod):
    return {plugin_mod.VAR_AV_OUT_TEMP_LO_ID, plugin_mod.VAR_AV_OUT_TEMP_HI_ID,
            plugin_mod.VAR_AV_OUT_TEMP_LO_TIME_ID, plugin_mod.VAR_AV_OUT_TEMP_HI_TIME_ID}


def test_the_records_are_not_set_from_the_fallback(body, rec, plugin_mod):
    body.p.weather = _weather(key="")
    body.p._run_heating_cycle_body()
    assert body.p.weather.outdoor_source == "fallback"
    assert not {var for var, _ in body.records} & _record_ids(plugin_mod)


def test_the_records_take_a_real_reading(body, rec, plugin_mod):
    rec.devices[DEV_ID] = _Device({"temperature": 3.5, "temperatureUnit": "degC"})
    body.p.weather = _weather(key="", ecowitt_dev_id=DEV_ID)
    body.p._run_heating_cycle_body()
    written = dict(body.records)
    assert written[plugin_mod.VAR_AV_OUT_TEMP_LO_ID] == 3.5
    assert written[plugin_mod.VAR_AV_OUT_TEMP_HI_ID] == 3.5


# ---------------------------------------------------------------------------
# Finding 48: the fallback is said once, and the move back once
# ---------------------------------------------------------------------------
def test_running_on_the_fallback_is_said_once_and_its_end_once(rec):
    w = _weather()
    w.current = {"temp": 9.0}
    w.last_update = datetime.datetime.now() - datetime.timedelta(hours=4)
    for _ in range(3):
        assert w.get_outdoor_temp() == 6.0
    fallback = _said(rec, "fallback of 6 degrees until a reading comes back", WARNING)
    assert len(fallback) == 1
    w.last_update = datetime.datetime.now()
    assert w.get_outdoor_temp() == 9.0
    assert w.get_outdoor_temp() == 9.0
    assert len(_said(rec, "comes from OpenWeatherMap again")) == 1
    assert all(ord(ch) < 128 for m, _ in rec.lines for ch in m)


class _Clock:
    """weather.time with a clock the test moves."""

    def __init__(self):
        self.now = 1_765_000_000.0

    def time(self):
        return self.now

    def __getattr__(self, name):
        return getattr(time, name)


DEBUG = 10


def test_a_flapping_source_warns_once_in_30_minutes(rec, monkeypatch):
    """An OpenWeatherMap reading sitting at its age limit flaps the source between it and
    the fallback (audit of batch A3, N4). The WARNING comes at most once in 30 minutes,
    with DEBUG lines in between, and the move back is INFO only after a WARNING."""
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather(debug_on=lambda: True)
    w.current = {"temp": 9.0}
    fresh = datetime.datetime.now()
    stale = fresh - datetime.timedelta(hours=4)
    start = clock.now
    for minutes in range(0, 30, 5):            # six flaps inside half an hour
        clock.now = start + minutes * 60
        w.last_update = stale
        assert w.get_outdoor_temp() == 6.0
        w.last_update = fresh
        assert w.get_outdoor_temp() == 9.0
    onto = "fallback of 6 degrees until a reading comes back"
    back = "comes from OpenWeatherMap again"
    assert len(_said(rec, onto, WARNING)) == 1
    assert len(_said(rec, onto, DEBUG)) == 5
    assert len(_said(rec, back, 20)) == 1, "INFO only for the move after the WARNING"
    assert len(_said(rec, back, DEBUG)) == 5
    clock.now = start + 30 * 60                # half an hour on: said again
    w.last_update = stale
    w.get_outdoor_temp()
    w.last_update = fresh
    w.get_outdoor_temp()
    assert len(_said(rec, onto, WARNING)) == 2
    assert len(_said(rec, back, 20)) == 2
    assert all(m.isascii() for m, _ in rec.lines)


ONTO = "fallback of 6 degrees until a reading comes back"
BACK = "comes from OpenWeatherMap again"
HALF = "for half an hour"


def _flap(w, clock, start, minutes, fresh, stale):
    clock.now = start + minutes * 60
    w.last_update = stale
    assert w.get_outdoor_temp() == 6.0
    w.last_update = fresh
    assert w.get_outdoor_temp() == 9.0


def test_with_the_debug_switch_off_a_flap_writes_no_debug_lines(rec, monkeypatch):
    """indigo.server.log writes a DEBUG line whatever the plugin's switch says, so the
    quiet moves are written only while it is on (audit of batch A4, N3)."""
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather()                             # the switch off, as by default
    w.current = {"temp": 9.0}
    fresh = datetime.datetime.now()
    stale = fresh - datetime.timedelta(hours=4)
    start = clock.now
    for minutes in range(0, 30, 5):            # six flaps inside half an hour
        _flap(w, clock, start, minutes, fresh, stale)
    assert len(_said(rec, ONTO, WARNING)) == 1
    assert len(_said(rec, BACK, 20)) == 1
    assert [m for m, lvl in rec.lines if lvl == DEBUG] == []


def test_a_switch_that_cannot_be_read_counts_as_off(rec):
    w = _weather(debug_on=lambda: 1 / 0)
    w._debug("a line")
    assert rec.lines == []


def test_a_quiet_spell_on_the_fallback_is_warned_after_half_an_hour(rec, monkeypatch):
    """A spell that began inside the 30 minutes after a WARNING, so quietly, gets its
    WARNING once it has lasted 30 minutes, and then counts as warned: its move back is
    INFO (audit of batch A4, N3)."""
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather()
    w.current = {"temp": 9.0}
    fresh = datetime.datetime.now()
    stale = fresh - datetime.timedelta(hours=4)
    start = clock.now
    _flap(w, clock, start, 0, fresh, stale)    # warned, and back
    clock.now = start + 5 * 60                 # onto the fallback again, quietly
    w.last_update = stale
    assert w.get_outdoor_temp() == 6.0
    assert len(_said(rec, ONTO, WARNING)) == 1
    for minutes in (10, 20, 34):               # still on it, under 30 minutes
        clock.now = start + minutes * 60
        assert w.get_outdoor_temp() == 6.0
    assert _said(rec, HALF) == []
    for minutes in (35, 40, 60):               # 30 minutes into the spell: said once
        clock.now = start + minutes * 60
        assert w.get_outdoor_temp() == 6.0
    said = _said(rec, HALF, WARNING)
    assert len(said) == 1
    assert "fallback of 6 degrees" in said[0]
    w.last_update = fresh
    assert w.get_outdoor_temp() == 9.0
    assert len(_said(rec, BACK, 20)) == 2, "the move back is INFO once warned"
    assert all(m.isascii() and "|" not in m and "=" not in m for m, _ in rec.lines)


def test_a_warned_spell_is_not_warned_again_at_half_an_hour(rec, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather(key="")
    start = clock.now
    for minutes in (0, 10, 31, 90):
        clock.now = start + minutes * 60
        assert w.get_outdoor_temp() == 6.0
    assert len(_said(rec, ONTO, WARNING)) == 1
    assert _said(rec, HALF) == []


def test_a_clock_gone_backwards_warns_rather_than_stays_quiet(rec, monkeypatch):
    """N4, mutation A22: with the clock put back since the last WARNING, how long it has
    been cannot be told, so the next move onto the fallback is warned."""
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather()
    w.current = {"temp": 9.0}
    fresh = datetime.datetime.now()
    stale = fresh - datetime.timedelta(hours=4)
    start = clock.now
    _flap(w, clock, start, 0, fresh, stale)
    assert len(_said(rec, ONTO, WARNING)) == 1
    clock.now = start - 10 * 60                # the clock goes back ten minutes
    w.last_update = stale
    assert w.get_outdoor_temp() == 6.0
    assert len(_said(rec, ONTO, WARNING)) == 2


def test_a_clock_gone_back_inside_a_quiet_spell_warns_at_once(rec, monkeypatch):
    """A6, from the A5 audit's T1 (mutation M13): a quiet spell whose clock has gone
    back past its start cannot tell how long it has lasted, so it gets its WARNING at
    once rather than staying quiet."""
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather()
    w.current = {"temp": 9.0}
    fresh = datetime.datetime.now()
    stale = fresh - datetime.timedelta(hours=4)
    start = clock.now
    _flap(w, clock, start, 0, fresh, stale)    # warned, and back
    clock.now = start + 5 * 60                 # onto the fallback again, quietly
    w.last_update = stale
    assert w.get_outdoor_temp() == 6.0
    assert _said(rec, HALF) == []
    clock.now = start + 2 * 60                 # the clock goes back past the spell's start
    assert w.get_outdoor_temp() == 6.0
    assert len(_said(rec, HALF, WARNING)) == 1
    assert w.get_outdoor_temp() == 6.0         # warned now, so not said twice
    assert len(_said(rec, HALF, WARNING)) == 1


def test_the_half_hour_warning_holds_off_the_next_spells_warning(rec, monkeypatch):
    """A6, from the A5 audit's T2 (mutation M15): the half-hour WARNING counts as the
    last WARNING, so a new spell that starts a few minutes after it is quiet."""
    clock = _Clock()
    monkeypatch.setattr(wx, "time", clock)
    w = _weather()
    w.current = {"temp": 9.0}
    fresh = datetime.datetime.now()
    stale = fresh - datetime.timedelta(hours=4)
    start = clock.now
    _flap(w, clock, start, 0, fresh, stale)    # warned, and back
    clock.now = start + 5 * 60                 # onto the fallback again, quietly
    w.last_update = stale
    assert w.get_outdoor_temp() == 6.0
    clock.now = start + 35 * 60                # half an hour into the spell: warned
    assert w.get_outdoor_temp() == 6.0
    assert len(_said(rec, HALF, WARNING)) == 1
    _flap(w, clock, start, 36, fresh, stale)   # back at 36 minutes
    clock.now = start + 40 * 60                # a new spell, 5 minutes after that WARNING
    w.last_update = stale
    assert w.get_outdoor_temp() == 6.0
    onto = [m for m in _said(rec, ONTO, WARNING) if HALF not in m]
    assert len(onto) == 1, "the new spell starts quietly"


def test_a_stale_ecowitt_with_recent_owm_is_not_the_fallback(rec):
    rec.devices[DEV_ID] = _Device({"temperature": 2.0, "temperatureUnit": "degC",
                                   "lastUpdate": (datetime.datetime.now()
                                                  - datetime.timedelta(hours=2)
                                                  ).strftime("%Y-%m-%d %H:%M:%S")})
    w = _weather(ecowitt_dev_id=DEV_ID)
    w.current, w.last_update = {"temp": 7.5}, datetime.datetime.now()
    assert w.get_outdoor_temp() == 7.5
    assert w.outdoor_source == "owm"
    assert _said(rec, "fallback") == []
    stale = _said(rec, "has not changed for", WARNING)
    assert len(stale) == 1
    assert "not used" in stale[0] and "OWM" not in stale[0]


def test_an_ecowitt_reading_coming_back_ends_the_fallback(rec):
    w = _weather(key="", ecowitt_dev_id=DEV_ID)
    assert w.get_outdoor_temp() == 6.0
    rec.devices[DEV_ID] = _Device({"temperature": 4.0, "temperatureUnit": "degC"})
    assert w.get_outdoor_temp() == 4.0
    assert len(_said(rec, "comes from the Ecowitt sensor again")) == 1


# ---------------------------------------------------------------------------
# Finding 49: old OpenWeatherMap conditions are not shown as current
# ---------------------------------------------------------------------------
def _section(plugin_mod, w):
    """The hourly weather lines, with the outdoor figure read first as the cycle does."""
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.store, p.weather = {}, {}, w
    lines = []
    p._log_weather_section(lambda msg, level="INFO": lines.append(msg),
                           w.get_outdoor_temp(), 0.0)
    return lines


SNOWY = {"temp": -1.0, "weather": [{"description": "heavy snow"}], "snow": {"1h": 1.2},
         "wind_speed": 5.0, "wind_deg": 90, "uvi": 0.1, "sunrise": 1765094400,
         "sunset": 1765123200}


@pytest.mark.parametrize("hours_old, said", [(5, "5 hours"), (72, "3 days")])
def test_old_conditions_are_left_out_and_their_age_given(rec, plugin_mod, hours_old, said):
    w = _weather()
    w.current = dict(SNOWY)
    w.last_update = datetime.datetime.now() - datetime.timedelta(hours=hours_old, minutes=5)
    lines = _section(plugin_mod, w)
    assert f"OpenWeatherMap data is {said} old, so its conditions are left out" in lines
    assert "Fallback Temperature          6.0degC  (no Ecowitt or OWM reading)" in lines
    assert not [line for line in lines if line.startswith("OWM ")]
    assert not [line for line in lines if "SNOW" in line or "Sunrise" in line]


def test_recent_conditions_are_shown(rec, plugin_mod):
    w = _weather()
    w.current, w.last_update = dict(SNOWY), datetime.datetime.now()
    lines = _section(plugin_mod, w)
    assert "OWM Conditions                Heavy Snow" in lines
    assert "OWM Precipitation             1.2mm/h  SNOW" in lines
    assert [line for line in lines if line.startswith("Sunrise / Sunset")]


def test_solcast_lines_do_not_need_openweathermap(rec, plugin_mod, monkeypatch):
    values = {"solcast_today_kwh": "12.5", "solcast_tomorrow_kwh": "8"}
    monkeypatch.setattr(plugin_mod, "get_variable_value",
                        lambda var, default=None: values.get(var, default))
    lines = _section(plugin_mod, _weather())
    assert "OpenWeatherMap data unavailable" in lines
    assert "Solcast Today                 12.5 kWh" in lines


def test_the_cache_written_by_a_good_fetch_is_read_back(rec):
    cache = os.path.join(scratch_folders.scratch_dir(), "c.json")
    w = _weather(cache=cache)
    rec.requests.replies = [_good_reply(3.0)]
    assert w.update() is True
    with open(cache, encoding="utf-8") as f:
        assert json.load(f)["data"]["current"]["temp"] == 3.0
    again = _weather(cache=cache)
    again.ttl = 10 ** 9
    assert again.update() is True
    assert again.get_current("temp") == 3.0
    assert rec.requests.calls == 1
