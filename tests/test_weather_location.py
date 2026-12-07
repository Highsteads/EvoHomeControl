#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_weather_location.py
# Description: Blank latitude and longitude boxes became 0,0, OpenWeatherMap answered for
#              open sea at about 27 degrees all year, and every radiator went to 8 with
#              nothing said about the location. A blank, half-filled, unreadable or 0,0
#              location is no location: nothing is fetched, the outdoor figure falls to
#              the configured fallback, and the plugin says why. IndigoSecrets.py is never
#              read here: the module names it loads into are patched with fakes.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import json
import os
import sys
import time
import types

import pytest

import weather as wx
import scratch_folders

SECRET_LAT, SECRET_LON = 51.25, -2.75            # made-up places, nobody's house
DIALOG = {"owmLatitude": "53.5", "owmLongitude": "-1.25"}


@pytest.fixture
def secrets(plugin_mod, monkeypatch):
    """Set the IndigoSecrets.py location the plugin sees: (lat, lon), or None for none."""
    def _set(pair):
        lat, lon = pair if pair is not None else (None, None)
        monkeypatch.setattr(plugin_mod, "_SECRETS_LATITUDE", lat)
        monkeypatch.setattr(plugin_mod, "_SECRETS_LONGITUDE", lon)
    _set(None)
    return _set


@pytest.fixture
def lines(indigo_mod, monkeypatch):
    rec = []
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        log=lambda msg, level=None, **k: rec.append((msg, level)),
        getInstallFolderPath=lambda: scratch_folders.INSTALL_FOLDER,
        getPlugin=lambda pid: None))
    return rec


def _warned(lines, text="location"):
    return [m for m, lvl in lines if text in m and lvl is not None and lvl >= 30]


# ------------------------------------------------------------- resolving it

@pytest.mark.parametrize("prefs", [
    {},
    {"owmLatitude": "", "owmLongitude": ""},
    {"owmLatitude": "53.5", "owmLongitude": ""},
    {"owmLatitude": "", "owmLongitude": "-1.25"},
    {"owmLatitude": "0", "owmLongitude": "0.0"},
    {"owmLatitude": "north", "owmLongitude": "-1.25"},
    {"owmLatitude": "95", "owmLongitude": "-1.25"},
    {"owmLatitude": "53.5", "owmLongitude": "200"},
])
def test_no_usable_location_is_none(plugin_mod, secrets, prefs):
    assert plugin_mod._resolve_location(prefs) == (None, None)


def test_the_dialog_pair_is_used_when_whole(plugin_mod, secrets):
    assert plugin_mod._resolve_location(DIALOG) == (53.5, -1.25)


def test_a_place_on_the_equator_or_the_meridian_is_still_a_place(plugin_mod, secrets):
    assert plugin_mod._resolve_location({"owmLatitude": "0", "owmLongitude": "32.5"}) == (0.0, 32.5)
    assert plugin_mod._resolve_location({"owmLatitude": "51.5", "owmLongitude": "0"}) == (51.5, 0.0)


def test_indigosecrets_wins_over_the_dialog(plugin_mod, secrets):
    secrets((SECRET_LAT, SECRET_LON))
    assert plugin_mod._resolve_location(DIALOG) == (SECRET_LAT, SECRET_LON)
    assert plugin_mod._resolve_location({}) == (SECRET_LAT, SECRET_LON)


# ------------------------------------------------------------- the fetch

def test_with_no_location_nothing_is_fetched_and_the_fallback_is_used(monkeypatch, lines):
    folder = scratch_folders.scratch_dir()
    cache = os.path.join(folder, "weather_cache.json")
    with open(cache, "w", encoding="utf-8") as f:     # a fresh cache from open sea
        json.dump({"fetched_at": time.time(), "data": {"current": {"temp": 27.0}}}, f)
    # A stand-in requests module (weather.py imports requests inside update()). CI installs
    # only pytest, so the real one is not there, and it is not needed to prove nothing is fetched.
    fake = types.ModuleType("requests")
    fake.get = lambda *a, **k: pytest.fail("fetched with no location")
    monkeypatch.setitem(sys.modules, "requests", fake)
    w = wx.WeatherData(api_key="made-up-key", cache_path=cache, lat=None, lon=None, bypass_temp=6.0)
    assert w.update() is False
    assert w.get_outdoor_temp() == 6.0
    assert w.get_measured_outdoor_temp() is None


def test_clearing_the_location_drops_what_was_fetched_for_the_old_one(lines):
    w = wx.WeatherData(api_key="made-up-key", cache_path=os.path.join(scratch_folders.scratch_dir(), "c.json"),
                       lat=53.5, lon=-1.25, bypass_temp=6.0)
    from datetime import datetime
    w.current, w.last_update = {"temp": 9.5}, datetime.now()
    w.set_credentials("made-up-key", None, None)
    assert w.get_outdoor_temp() == 6.0


def test_an_unchanged_location_keeps_what_was_fetched(lines):
    w = wx.WeatherData(api_key="made-up-key", cache_path=os.path.join(scratch_folders.scratch_dir(), "c.json"),
                       lat=53.5, lon=-1.25, bypass_temp=6.0)
    from datetime import datetime
    w.current, w.last_update = {"temp": 9.5}, datetime.now()
    w.set_credentials("made-up-key", 53.5, -1.25)
    assert w.get_outdoor_temp() == 9.5


# ------------------------------------------------------------- saying so

def _startup_plugin(plugin_mod, indigo_mod, monkeypatch, prefs):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = dict(prefs)
    p.store = {}
    p.data_dir = scratch_folders.scratch_dir()
    p._summer_status_str = lambda: "status"
    p._summer_lockout_active = lambda: False
    monkeypatch.setattr(plugin_mod, "validate_configuration", lambda: True)
    monkeypatch.setattr(indigo_mod, "devices", types.SimpleNamespace(iter=lambda *a: iter(())))
    return p


def test_startup_says_once_that_there_is_no_location(plugin_mod, indigo_mod, monkeypatch,
                                                     secrets, lines, hl):
    monkeypatch.setattr(plugin_mod, "_SECRETS_OWM_KEY", "made-up-key")
    p = _startup_plugin(plugin_mod, indigo_mod, monkeypatch, {"owmLatitude": "53.5"})
    p.startup()
    warned = _warned(lines)
    assert len(warned) == 1
    for name in ("owmLatitude", "owmLongitude", "LATITUDE", "LONGITUDE", "IndigoSecrets.py"):
        assert name in warned[0]
    assert "53.5" not in warned[0], "never a value"
    assert p.weather.lat is None and p.weather.lon is None


def test_startup_is_quiet_with_a_location(plugin_mod, indigo_mod, monkeypatch, secrets, lines, hl):
    monkeypatch.setattr(plugin_mod, "_SECRETS_OWM_KEY", "made-up-key")
    secrets((SECRET_LAT, SECRET_LON))
    p = _startup_plugin(plugin_mod, indigo_mod, monkeypatch, {})
    p.startup()
    assert _warned(lines) == []
    assert (p.weather.lat, p.weather.lon) == (SECRET_LAT, SECRET_LON)


def test_the_weather_reads_the_plugins_debug_switch_live(plugin_mod, indigo_mod, monkeypatch,
                                                         secrets, lines, hl):
    """The fallback's DEBUG lines follow the plugin's own debug switch, the menu toggle
    included (audit of batch A4, N3): no setting of their own."""
    monkeypatch.setattr(plugin_mod, "_SECRETS_OWM_KEY", "made-up-key")
    secrets((SECRET_LAT, SECRET_LON))
    p = _startup_plugin(plugin_mod, indigo_mod, monkeypatch, {})
    p.startup()
    p.debug = False
    assert p.weather.debug_on() is False
    p.debug = True
    assert p.weather.debug_on() is True


def test_saving_the_dialog_with_the_location_cleared_says_so(plugin_mod, indigo_mod, monkeypatch,
                                                             secrets, lines, hl):
    monkeypatch.setattr(plugin_mod, "_SECRETS_OWM_KEY", "made-up-key")
    p = _startup_plugin(plugin_mod, indigo_mod, monkeypatch, DIALOG)
    p.startup()
    assert _warned(lines) == []
    p._request_cycle = lambda: None
    p.closedPrefsConfigUi({"owmLatitude": "", "owmLongitude": ""}, False)
    assert len(_warned(lines)) == 1
    assert p.weather.lat is None and p.weather.lon is None


# ------------------------------------------------------------- the dialog

@pytest.mark.parametrize("lat, lon, bad", [
    ("53.5", "", {"owmLongitude"}),
    ("", "-1.25", {"owmLatitude"}),
    ("0", "0", {"owmLatitude", "owmLongitude"}),
    ("north", "-1.25", {"owmLatitude"}),
    ("53.5", "200", {"owmLongitude"}),
])
def test_the_dialog_refuses_half_a_location_or_open_sea(plugin_mod, secrets, lat, lon, bad):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    values = {"owmLatitude": lat, "owmLongitude": lon}
    result = p.validatePrefsConfigUi(values)
    assert result[0] is False
    errors = result[2]
    assert set(errors) - {"showAlertText"} == bad
    assert "showAlertText" in errors


@pytest.mark.parametrize("values", [
    {"owmLatitude": "53.5", "owmLongitude": "-1.25"},
    {"owmLatitude": "", "owmLongitude": ""},
    {},
])
def test_the_dialog_takes_a_whole_location_or_none(plugin_mod, secrets, values):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    assert p.validatePrefsConfigUi(values) == (True, values)


def test_with_an_indigosecrets_location_the_boxes_are_not_checked(plugin_mod, secrets):
    secrets((SECRET_LAT, SECRET_LON))
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    values = {"owmLatitude": "53.5", "owmLongitude": ""}
    assert p.validatePrefsConfigUi(values) == (True, values)
