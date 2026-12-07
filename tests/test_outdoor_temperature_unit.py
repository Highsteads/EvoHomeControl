#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_outdoor_temperature_unit.py
# Description: The Ecowitt plugin writes its temperature in the unit its own dialog is set
#              to, with temperatureUnit beside it. A Fahrenheit reading read as Celsius
#              made a 40 degF morning 40 degrees, and every radiator went to 8. A reading
#              in a unit that cannot be read is no reading at all.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import os
import types
from datetime import datetime

import pytest

import weather as wx
import scratch_folders

DEV_ID    = 4321
INDOOR_ID = 4322


class _Device:
    """An Ecowitt device: states only, no lastUpdate, so its age cannot be read and the
    stale-reading check leaves it alone."""

    def __init__(self, states):
        self.states = dict(states)


@pytest.fixture
def rig(indigo_mod, monkeypatch):
    rec = types.SimpleNamespace(lines=[])
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        log=lambda msg, level=None, **k: rec.lines.append((msg, level)),
        getInstallFolderPath=lambda: scratch_folders.INSTALL_FOLDER,
        getPlugin=lambda pid: None))
    monkeypatch.setattr(indigo_mod, "devices", {})
    rec.devices = indigo_mod.devices
    rec.weather = wx.WeatherData(api_key="", cache_path=os.path.join(scratch_folders.scratch_dir(), "c.json"),
                                 bypass_temp=6.0, ecowitt_dev_id=DEV_ID)
    return rec


def _outdoor(rig, temp, unit="degC"):
    states = {"temperature": temp, "deviceOnline": True}
    if unit is not None:
        states["temperatureUnit"] = unit
    rig.devices[DEV_ID] = _Device(states)


def _warnings(rig, text):
    return [m for m, lvl in rig.lines if text in m and lvl is not None and lvl >= 30]


# ------------------------------------------------------------------ outdoor

def test_a_celsius_reading_comes_out_exactly_as_written(rig):
    _outdoor(rig, 7.2)
    assert rig.weather.get_outdoor_temp() == 7.2
    assert rig.weather.get_measured_outdoor_temp() == 7.2
    _outdoor(rig, "11.35")
    assert rig.weather.get_outdoor_temp() == 11.35
    assert rig.lines == []


def test_a_fahrenheit_reading_is_turned_into_celsius(rig):
    _outdoor(rig, 40.0, unit="degF")
    assert rig.weather.get_outdoor_temp() == pytest.approx(4.444, abs=0.001)
    assert rig.weather.get_measured_outdoor_temp() == pytest.approx(4.444, abs=0.001)


def test_a_reading_with_no_unit_is_not_used_and_is_warned_about_once(rig):
    rig.weather.current, rig.weather.last_update = {"temp": 9.5}, datetime.now()
    _outdoor(rig, 40.0, unit=None)
    for _ in range(3):
        assert rig.weather.get_outdoor_temp() == 9.5
    warned = _warnings(rig, "Ecowitt")
    assert len(warned) == 1
    assert "no temperature unit" in warned[0]
    assert "OpenWeatherMap" in warned[0] and "6 degrees" in warned[0]


def test_a_unit_it_cannot_read_falls_to_the_fallback_figure(rig):
    _outdoor(rig, 280.0, unit="K")
    assert rig.weather.get_outdoor_temp() == 6.0
    assert rig.weather.get_measured_outdoor_temp() is None
    warned = _warnings(rig, "Ecowitt outdoor sensor")
    assert len(warned) == 1 and "'K'" in warned[0]
    assert all(ord(ch) < 128 for ch in warned[0])
    # The move onto the fallback is said too (review 07-12-2026, finding 48).
    assert len(_warnings(rig, "fallback of 6 degrees until a reading comes back")) == 1


def test_a_fault_that_clears_and_comes_back_is_warned_about_again(rig):
    _outdoor(rig, 40.0, unit=None)
    rig.weather.get_outdoor_temp()
    _outdoor(rig, 7.0)
    assert rig.weather.get_outdoor_temp() == 7.0
    _outdoor(rig, 40.0, unit=None)
    rig.weather.get_outdoor_temp()
    assert len(_warnings(rig, "no temperature unit")) == 2


def test_the_log_header_names_the_source_that_gave_the_figure(rig, plugin_mod):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.store, p.weather = {}, {}, rig.weather
    _outdoor(rig, 40.0, unit=None)
    out = rig.weather.get_outdoor_temp()
    lines = []
    p._log_weather_section(lambda msg, level="INFO": lines.append(msg), out, 0.0)
    assert not any(line.startswith("Ecowitt Temperature") for line in lines)
    assert any(line.startswith("Fallback Temperature") and "6.0degC" in line for line in lines)


# ------------------------------------------------------------------ indoor

def _indoor_lines(rig, plugin_mod, temp, unit):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {"ecowittIndoorDeviceId": str(INDOOR_ID)}
    p.store, p.weather = {}, None
    states = {"temperature": temp, "humidity": 45}
    if unit is not None:
        states["temperatureUnit"] = unit
    rig.devices[INDOOR_ID] = _Device(states)
    lines = []
    p._log_weather_section(lambda msg, level="INFO": lines.append(msg), None, 0.0)
    return p, [line for line in lines if line.startswith("Ecowitt Indoor")]


def test_the_indoor_line_is_unchanged_in_celsius(rig, plugin_mod):
    _, lines = _indoor_lines(rig, plugin_mod, "21.3", "degC")
    assert lines == ["Ecowitt Indoor                21.3degC  /  45% humidity"]


def test_the_indoor_line_converts_fahrenheit(rig, plugin_mod):
    _, lines = _indoor_lines(rig, plugin_mod, 70.0, "degF")
    assert lines == ["Ecowitt Indoor                21.1degC  /  45% humidity"]


def test_an_indoor_reading_in_an_unknown_unit_is_left_out_and_warned_once(rig, plugin_mod):
    p, lines = _indoor_lines(rig, plugin_mod, 70.0, None)
    assert lines == []
    p._log_weather_section(lambda msg, level="INFO": None, None, 0.0)
    warned = _warnings(rig, "indoor")
    assert len(warned) == 1 and "no temperature unit" in warned[0]
