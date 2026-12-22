#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_en_suite_drying.py
# Description: Unit tests for the En Suite drying run — the special rule, the
#              exemptions that let it survive this plugin's own cut-offs, the
#              humidity and window readers, and the prose it logs.
#              Run from this directory with:  python3 test_en_suite_drying.py
#              No Indigo runtime required - `indigo` is stubbed at import time.
# Author:      CliveS & Claude Opus 5
# Date:        12-09-2026
# Version:     1.0
#
# Why these tests exist. The drying run is one setpoint on one radiator, and
# THREE separate rules in this plugin would each have cancelled it: the summer
# shut-off, the 06:00 warm-morning skip and the OUTDOOR_TEMP_TRIGGER cut-off.
# Each exemption is a single tuple membership that a later edit could quietly
# drop, and the failure would be silent - a radiator that simply does not warm
# up, on a morning nobody is watching. The end-to-end case below drives the real
# process_room_temperature with a mild day outside and asserts the written
# setpoint, which is the one test that fails if any exemption is lost.

import ast
import inspect
import os
import sys
import types
import unittest
from datetime import datetime, timedelta
from unittest import mock
import scratch_folders

_HERE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "EvoHomeControl.indigoPlugin", "Contents", "Server Plugin"))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


# ---------------------------------------------------------------------------
# Stub `indigo` so heating_logic / plugin import outside the Indigo runtime.
# Augment an existing stub rather than replacing it: whichever test module the
# runner imports first installs one, and the modules under test bind to it at
# THEIR import, so swapping the object would leave them reading a stale stub.
# ---------------------------------------------------------------------------
# Scratch files go under the system temp folder for this user (TMPDIR), never /tmp: a file
# left in /private/tmp fails other checks on the same Mac (24-11-2026).
_SCRATCH_DIR = None


def _scratch(name):
    global _SCRATCH_DIR
    if _SCRATCH_DIR is None:
        import atexit
        import shutil
        _SCRATCH_DIR = scratch_folders.scratch_dir(prefix="evohome-test-")
        atexit.register(shutil.rmtree, _SCRATCH_DIR, ignore_errors=True)
    import os as _os_scratch
    return _os_scratch.path.join(_SCRATCH_DIR, name)



class _ServerStub:
    @staticmethod
    def log(msg, level=None, isError=False, **kwargs):
        pass

    @staticmethod
    def getInstallFolderPath():
        return scratch_folders.INSTALL_FOLDER

    @staticmethod
    def getPlugin(plugin_id):
        return types.SimpleNamespace(isInstalled=lambda: True,
                                     isRunning=lambda: True,
                                     isEnabled=lambda: True)


class _PluginBaseStub:
    def __init__(self, *args, **kwargs):
        pass


_existing = sys.modules.get("indigo")
_indigo = _existing if _existing is not None else types.ModuleType("indigo")
if not hasattr(_indigo, "server") or not hasattr(_indigo.server, "getInstallFolderPath"):
    _indigo.server = _ServerStub()
if not hasattr(_indigo.server, "getPlugin"):
    _indigo.server.getPlugin = _ServerStub.getPlugin
for _name, _value in (
    ("PluginBase", _PluginBaseStub),
    ("devices",    {}),
    ("variables",  {}),
    ("thermostat", types.SimpleNamespace(setHeatSetpoint=lambda *a, **k: None)),
    ("device",     types.SimpleNamespace(turnOn=lambda *a, **k: None,
                                         turnOff=lambda *a, **k: None)),
    ("trigger",    types.SimpleNamespace(execute=lambda *a, **k: None)),
):
    if not hasattr(_indigo, _name):
        setattr(_indigo, _name, _value)
sys.modules["indigo"] = _indigo

if "schedules" not in sys.modules:
    _schedules = types.ModuleType("schedules")
    _schedules.MAX_TEMP_LIMITS       = {}
    _schedules.MAX_TEMP_LIMITS_GUEST = {}
    _schedules.BOOST_TARGETS         = {}
    _schedules.TIMED_BOOST_ROOMS     = set()
    sys.modules["schedules"] = _schedules

import heating_logic as hl        # noqa: E402
import plugin as plugin_mod       # noqa: E402
from house_clock import house_ago   # noqa: E402

# The module name mock.patch needs for the plugin's own `datetime` symbol.
_PLUGIN = plugin_mod.__name__


class FakeDevice:
    """Only the surface heating_logic and the readers actually touch."""

    def __init__(self, name="fake", states=None, enabled=True,
                 plugin_id="com.clives.indigoplugin.z2mbridge", last_comm=None):
        self.name      = name
        self.states    = states or {}
        self.enabled   = enabled
        self.pluginId  = plugin_id
        self.lastSuccessfulComm = last_comm if last_comm is not None else datetime.now()


def _radiator(temp=19.6, setpoint=15.0):
    """Starts at 15 degC ON PURPOSE. update_radiator_setpoint is idempotent, so a
    fake sitting at RADIATORS_OFF_TEMP makes "wrote 8" and "wrote nothing"
    indistinguishable - two tests here passed vacuously until this was changed."""
    return FakeDevice("En Suite Radiator", {
        "temperatureInput1": temp,
        "setpointHeat":      setpoint,
        "zoneMode":          "permanent override",
    })


def _window(shut=True):
    return FakeDevice("En Suite Window Contact Sensor",
                      {"contact": shut, "availability": "online"})


def _bare_plugin(prefs=None, store=None):
    """A Plugin with no __init__ run — enough for the pure readers and helpers."""
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = prefs if prefs is not None else {}
    p.store       = store if store is not None else {}
    # startup() always sets this, to a module or to None. A bare instance had neither,
    # so a test reaching the weather gate got AttributeError instead of a verdict.
    p.weather     = None
    return p


# ---------------------------------------------------------------------------
class TestDryingSpecialRule(unittest.TestCase):
    """en_suite_special_rules must report the drying target while a run is live."""

    def setUp(self):
        self._saved = dict(_indigo.devices) if isinstance(_indigo.devices, dict) else {}
        _indigo.devices.clear()
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=True)

    def tearDown(self):
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def test_active_run_returns_the_drying_temperature_and_message_25(self):
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0}
        temp, msg = hl.en_suite_special_rules(18, 11, False, False, 0, 0, 5.0, 5, store=store)
        self.assertEqual((temp, msg), (22.0, 25))

    def test_it_uses_the_stored_target_not_the_module_default(self):
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 21.0}
        temp, _ = hl.en_suite_special_rules(18, 11, False, False, 0, 0, 5.0, 5, store=store)
        self.assertEqual(temp, 21.0)

    def test_an_open_window_falls_through_so_the_valve_closes(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=False)
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0}
        temp, msg = hl.en_suite_special_rules(18, 11, True, False, 1, 0, 5.0, 5, store=store)
        self.assertEqual((temp, msg), (18, 11),
                         "an open window must return unchanged so windows_open closes the valve")

    def test_drying_beats_the_morning_schedule(self):
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0,
                 "en_suite_morning_active": True}
        _, msg = hl.en_suite_special_rules(18, 11, False, False, 0, 0, 5.0, 7, store=store)
        self.assertEqual(msg, 25, "drying is the higher-priority rule")

    def test_drying_beats_a_saved_warm_morning_reason(self):
        # The warm-morning skip (retired in 1.20.0) used to force the radiator OFF
        # between 06:00 and 09:59; a saved state file may still carry its reason.
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0,
                 "en_suite_morning_active": False,
                 "en_suite_morning_cancelled_reason": "warm_outdoor"}
        temp, msg = hl.en_suite_special_rules(19, 11, False, False, 0, 0, 15.0, 7, store=store)
        self.assertEqual((temp, msg), (22.0, 25))


# ---------------------------------------------------------------------------
class TestDryingSurvivesTheCutOffs(unittest.TestCase):
    """The end-to-end case: what setpoint actually reaches the radiator."""

    def setUp(self):
        self._saved = dict(_indigo.devices)
        _indigo.devices.clear()
        self.radiator = _radiator()
        _indigo.devices[hl.DEV_EN_SUITE_ID]        = self.radiator
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=True)
        self.written = []
        self._saved_thermostat = _indigo.thermostat
        _indigo.thermostat = types.SimpleNamespace(
            setHeatSetpoint=lambda dev, value=None: self.written.append(value))

    def tearDown(self):
        _indigo.thermostat = self._saved_thermostat
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def _run(self, store, outdoor, hour=5, **kw):
        hl.process_room_temperature(
            room_name      = "En Suite",
            room_schedule  = [18] * 24,
            window_devices = [hl.DEV_EN_SUITE_WINDOW_ID],
            special_rules  = lambda *a, **k: hl.en_suite_special_rules(*a, store=store, **k),
            ha_device_id   = hl.DEV_EN_SUITE_ID,
            current_hour   = hour,
            current_minute = 0,
            current_outdoor_temp = outdoor,
            overheat_target_override = 22.0,
            last_setpoints = {}, last_messages = {},
            log_buffer = [], changes_buffer = [],
            overheat_monitor = None,
            **kw,
        )

    def test_a_mild_morning_does_not_close_the_valve_on_a_drying_run(self):
        # 20 degC outside is well past OUTDOOR_TEMP_TRIGGER (14), which normally
        # forces every radiator to the off temperature.
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0}
        self._run(store, outdoor=20.0)
        self.assertEqual(self.written, [22.0],
                         "the mild-weather cut-off must not override the drying run")

    def test_without_a_run_a_mild_morning_still_closes_the_valve(self):
        store = {"en_suite_drying_active": False}
        self._run(store, outdoor=20.0)
        self.assertEqual(self.written, [hl.RADIATORS_OFF_TEMP],
                         "the cut-off must still work for every other case")

    def test_both_out_does_not_knock_four_degrees_off_the_drying_target(self):
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0}
        self._run(store, outdoor=5.0, is_both_out=True)
        self.assertEqual(self.written, [22.0])

    def test_away_mode_still_beats_the_drying_run(self):
        # An empty house has no wet towels, so away is deliberately the winner. The
        # En Suite's Away setting is 16 (1.35.9).
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0}
        self._run(store, outdoor=5.0, is_away=True)
        self.assertEqual(self.written, [16.0])

    def test_an_open_window_still_closes_the_valve_during_a_run(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=False)
        store = {"en_suite_drying_active": True, "en_suite_drying_temp": 22.0}
        self._run(store, outdoor=5.0)
        self.assertEqual(self.written, [hl.RADIATORS_OFF_TEMP])


# ---------------------------------------------------------------------------
class TestHourWindow(unittest.TestCase):
    """A window that crosses midnight needs different arithmetic."""

    def setUp(self):
        self.f = plugin_mod.Plugin._hour_in_window

    def test_ordinary_window(self):
        for hour in (5, 6, 9):
            self.assertTrue(self.f(hour, 5, 10), hour)
        for hour in (4, 10, 11, 23, 0):
            self.assertFalse(self.f(hour, 5, 10), hour)

    def test_start_is_inclusive_and_end_is_exclusive(self):
        self.assertTrue(self.f(5, 5, 10))
        self.assertFalse(self.f(10, 5, 10))

    def test_a_window_crossing_midnight_is_open_not_closed(self):
        # `start <= hour < end` is False for EVERY hour when start > end, so the
        # obvious form silently closes a 22->6 window instead of widening it.
        for hour in (22, 23, 0, 3, 5):
            self.assertTrue(self.f(hour, 22, 6), hour)
        for hour in (6, 12, 21):
            self.assertFalse(self.f(hour, 22, 6), hour)

    def test_a_zero_length_window_never_opens(self):
        for hour in range(24):
            self.assertFalse(self.f(hour, 7, 7), hour)


# ---------------------------------------------------------------------------
class TestHumidityReader(unittest.TestCase):
    """A reading is used only in prose, so anything doubtful must read as unknown."""

    DEV_ID = 286568782

    def setUp(self):
        self._saved = dict(_indigo.devices)
        _indigo.devices.clear()
        self.plugin = _bare_plugin(prefs={"enSuiteHumidityDeviceId": str(self.DEV_ID)})

    def tearDown(self):
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def _install(self, **kw):
        states = {"humidity": kw.pop("humidity", 70.9),
                  "availability": kw.pop("availability", "online")}
        _indigo.devices[self.DEV_ID] = FakeDevice("En Suite T+H", states, **kw)

    def test_a_good_reading_comes_back(self):
        self._install(humidity=70.9)
        self.assertAlmostEqual(self.plugin._en_suite_humidity(), 70.9)

    def test_zero_is_not_a_reading(self):
        # Measured 12-09-2026: this device logged 0.0% four seconds before its
        # first real report. A transmitting sensor cannot be in 0% air.
        self._install(humidity=0.0)
        self.assertIsNone(self.plugin._en_suite_humidity())

    def test_an_offline_sensor_reads_unknown_not_dry(self):
        self._install(humidity=70.9, availability="offline")
        self.assertIsNone(self.plugin._en_suite_humidity())

    def test_a_stale_reading_reads_unknown(self):
        stale = datetime.now() - timedelta(minutes=plugin_mod.EN_SUITE_HUMIDITY_MAX_AGE_MINS + 5)
        self._install(humidity=70.9, last_comm=stale)
        self.assertIsNone(self.plugin._en_suite_humidity())

    def test_a_fresh_reading_just_inside_the_age_bound_is_kept(self):
        fresh = datetime.now() - timedelta(minutes=plugin_mod.EN_SUITE_HUMIDITY_MAX_AGE_MINS - 5)
        self._install(humidity=70.9, last_comm=fresh)
        self.assertAlmostEqual(self.plugin._en_suite_humidity(), 70.9)

    def test_a_disabled_device_reads_unknown(self):
        self._install(humidity=70.9, enabled=False)
        self.assertIsNone(self.plugin._en_suite_humidity())

    def test_a_missing_device_reads_unknown(self):
        self.assertIsNone(self.plugin._en_suite_humidity())

    def test_no_configured_sensor_reads_unknown(self):
        self.plugin.pluginPrefs = {"enSuiteHumidityDeviceId": ""}
        self.assertIsNone(self.plugin._en_suite_humidity())

    def test_a_junk_device_id_reads_unknown_rather_than_raising(self):
        self.plugin.pluginPrefs = {"enSuiteHumidityDeviceId": "not a number"}
        self.assertIsNone(self.plugin._en_suite_humidity())


# ---------------------------------------------------------------------------
class TestWindowReader(unittest.TestCase):
    """Only a positive SHUT lets the run go. A doubtful read stops it, loudly."""

    def setUp(self):
        self._saved = dict(_indigo.devices)
        _indigo.devices.clear()
        self.plugin = _bare_plugin()

    def tearDown(self):
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def test_a_shut_window_reads_shut(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=True)
        self.assertTrue(self.plugin._en_suite_window_is_shut())

    def test_an_open_window_reads_open(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=False)
        self.assertFalse(self.plugin._en_suite_window_is_shut())

    def test_a_missing_sensor_stops_the_run(self):
        self.assertFalse(self.plugin._en_suite_window_is_shut())

    def test_a_sensor_that_never_reported_stops_the_run(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = FakeDevice("w", {"availability": "online"})
        self.assertFalse(self.plugin._en_suite_window_is_shut())

    def test_an_offline_sensor_stops_the_run(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = FakeDevice(
            "w", {"contact": True, "availability": "offline"})
        self.assertFalse(self.plugin._en_suite_window_is_shut())

    def test_a_disabled_sensor_stops_the_run(self):
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=True)
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID].enabled = False
        self.assertFalse(self.plugin._en_suite_window_is_shut())

    def test_the_warning_is_latched_so_it_cannot_repeat_every_thirty_seconds(self):
        # Count the LOG CALLS, not the stored value: an unlatched version rewrites
        # the store with the same string, so comparing it passes either way and a
        # mutation removing the latch survived the suite.
        lines = []
        saved = plugin_mod._log
        plugin_mod._log = lambda msg, level="INFO": lines.append(msg)
        try:
            for _ in range(5):
                self.plugin._en_suite_window_is_shut()   # missing sensor -> warns
        finally:
            plugin_mod._log = saved
        self.assertEqual(len(lines), 1,
                         f"five checks must warn once, got {len(lines)}: {lines}")
        self.assertIsNotNone(self.plugin.store.get("en_suite_window_warned"))

    def test_a_changed_problem_warns_again(self):
        lines = []
        saved = plugin_mod._log
        plugin_mod._log = lambda msg, level="INFO": lines.append(msg)
        try:
            self.plugin._en_suite_window_is_shut()       # missing
            _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=True)
            _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID].enabled = False
            self.plugin._en_suite_window_is_shut()       # disabled — a new problem
        finally:
            plugin_mod._log = saved
        self.assertEqual(len(lines), 2)

    def test_a_good_read_clears_the_latch(self):
        self.plugin._en_suite_window_is_shut()
        self.assertIsNotNone(self.plugin.store.get("en_suite_window_warned"))
        _indigo.devices[hl.DEV_EN_SUITE_WINDOW_ID] = _window(shut=True)
        self.plugin._en_suite_window_is_shut()
        self.assertIsNone(self.plugin.store.get("en_suite_window_warned"))


# ---------------------------------------------------------------------------
class TestDryingProse(unittest.TestCase):
    """The log sentence has to read like English, plurals included."""

    def setUp(self):
        self.say = plugin_mod.Plugin._drying_humidity_sentence

    def test_a_fall_is_reported_as_drying_out(self):
        s = self.say(80.0, 66.0)
        self.assertIn("fell from 80% to 66%", s)
        self.assertIn("14 points", s)

    def test_a_rise_is_reported_as_getting_damper(self):
        s = self.say(66.0, 72.0)
        self.assertIn("rose from 66% to 72%", s)
        self.assertIn("damper by 6 points", s)

    def test_one_point_is_singular(self):
        self.assertIn("1 point.", self.say(71.0, 70.0))
        self.assertNotIn("1 points", self.say(71.0, 70.0))

    def test_a_rounding_sized_change_says_no_difference(self):
        self.assertIn("no measurable difference", self.say(70.2, 70.0))

    def test_both_readings_missing(self):
        self.assertIn("nothing to compare", self.say(None, None))

    def test_only_the_start_missing(self):
        self.assertIn("no reading when the run began", self.say(None, 68.0))

    def test_only_the_end_missing(self):
        self.assertIn("no reading now", self.say(70.0, None))

    def test_every_sentence_is_plain_ascii_and_ends_in_a_full_stop(self):
        for before, after in ((80.0, 66.0), (66.0, 72.0), (71.0, 70.0),
                              (70.2, 70.0), (None, None), (None, 68.0), (70.0, None)):
            s = self.say(before, after)
            self.assertTrue(s.endswith("."), s)
            s.encode("ascii")           # raises if any Unicode crept in
            self.assertNotIn("|", s)
            self.assertNotIn("=", s)


# ---------------------------------------------------------------------------
class TestDryingSettings(unittest.TestCase):
    """Blank and junk prefs must fall back, never raise."""

    def test_defaults_when_nothing_is_saved(self):
        p = _bare_plugin()
        self.assertEqual(p._en_suite_drying_window(),
                         (hl.EN_SUITE_DRYING_START_HOUR, hl.EN_SUITE_DRYING_END_HOUR))
        self.assertEqual(p._en_suite_drying_temp(), hl.EN_SUITE_DRYING_TEMP)
        self.assertTrue(p._en_suite_drying_enabled())

    def test_saved_values_are_honoured(self):
        p = _bare_plugin(prefs={"enSuiteDryingStartHour": "6",
                                "enSuiteDryingEndHour": "9",
                                "enSuiteDryingTemp": "21.0"})
        self.assertEqual(p._en_suite_drying_window(), (6, 9))
        self.assertEqual(p._en_suite_drying_temp(), 21.0)

    def test_junk_hours_fall_back_to_the_defaults(self):
        p = _bare_plugin(prefs={"enSuiteDryingStartHour": "",
                                "enSuiteDryingEndHour": "banana"})
        self.assertEqual(p._en_suite_drying_window(),
                         (hl.EN_SUITE_DRYING_START_HOUR, hl.EN_SUITE_DRYING_END_HOUR))

    def test_an_out_of_range_hour_falls_back(self):
        p = _bare_plugin(prefs={"enSuiteDryingStartHour": "99"})
        self.assertEqual(p._en_suite_drying_window()[0], hl.EN_SUITE_DRYING_START_HOUR)

    def test_the_target_is_clamped_to_something_sane(self):
        self.assertEqual(_bare_plugin(prefs={"enSuiteDryingTemp": "99"})._en_suite_drying_temp(), 26.0)
        self.assertEqual(_bare_plugin(prefs={"enSuiteDryingTemp": "-5"})._en_suite_drying_temp(),
                         hl.RADIATORS_OFF_TEMP)

    def test_the_string_false_switches_it_off(self):
        # bool("false") is True, which is exactly the wrong answer.
        self.assertFalse(_bare_plugin(prefs={"enSuiteDryingEnabled": "false"})._en_suite_drying_enabled())


# ---------------------------------------------------------------------------
class TestSummerShutOffExemption(unittest.TestCase):
    """The shut-off is the ONLY path that runs before 30 September.

    _apply_summer_off pushes the off temperature back over any radiator that
    differs, every five minutes. Without the exemption below the drying run would
    be undone before anyone was awake to see it, and no other test in this file
    touches that code path - a mutation removing it survived the whole suite.
    """

    def setUp(self):
        self._saved = dict(_indigo.devices)
        _indigo.devices.clear()
        # Distinct names per zone. They all shared one name at first, so keying the
        # captured writes by name collapsed twelve radiators into one entry and the
        # test could not tell which zone had been written what.
        for dev_id in hl.ALL_RADIATOR_IDS:
            rad = _radiator(setpoint=15.0)
            rad.name = ("En Suite Radiator" if dev_id == hl.DEV_EN_SUITE_ID
                        else f"Radiator {dev_id}")
            _indigo.devices[dev_id] = rad
        _indigo.devices[hl.DEV_EN_SUITE_FLOOR_HEAT_ID] = FakeDevice(
            "En Suite Floor Heating Switch", {"onOffState": False})
        _indigo.devices[hl.DEV_EN_SUITE_FLOOR_HEAT_ID].onState = False
        self.written = []
        self._saved_thermostat = _indigo.thermostat
        _indigo.thermostat = types.SimpleNamespace(
            setHeatSetpoint=lambda dev, value=None: self.written.append((dev.name, value)))
        self._saved_device = _indigo.device
        self.turned_off = []
        _indigo.device = types.SimpleNamespace(
            turnOn=lambda *a, **k: self.turned_off.append(("on", a)),
            turnOff=lambda *a, **k: self.turned_off.append(("off", a)))

    def tearDown(self):
        _indigo.thermostat = self._saved_thermostat
        _indigo.device     = self._saved_device
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def _apply(self, store):
        p = _bare_plugin(prefs={}, store=store)
        p._apply_summer_off()
        return dict(self.written)

    def test_the_en_suite_is_held_at_the_drying_target_while_a_run_is_going(self):
        written = self._apply({"en_suite_drying_active": True})
        self.assertEqual(written["En Suite Radiator"], 22.0,
                         "the shut-off must not push 8 degC back over a drying run")

    def test_every_other_radiator_still_goes_to_the_off_temperature(self):
        self._apply({"en_suite_drying_active": True})
        others = [v for name, v in self.written]
        self.assertEqual(others.count(hl.RADIATORS_OFF_TEMP), len(hl.ALL_RADIATOR_IDS) - 1)
        self.assertEqual(others.count(22.0), 1)

    def test_with_no_run_going_the_en_suite_goes_off_like_the_rest(self):
        self._apply({"en_suite_drying_active": False})
        values = {v for _, v in self.written}
        self.assertEqual(values, {hl.RADIATORS_OFF_TEMP})

    def test_the_shut_off_never_switches_the_floor_heating_on(self):
        self._apply({"en_suite_drying_active": True})
        self.assertEqual([d for d, _ in self.turned_off], [],
                         "the floor switch is already off and must be left alone")


# ---------------------------------------------------------------------------
class TestOverheatBaseline(unittest.TestCase):
    """An elevated run must raise the baseline it is judged against."""

    def test_no_run_uses_the_schedule(self):
        self.assertIsNone(_bare_plugin(store={})._en_suite_overheat_target())

    def test_a_drying_run_raises_the_baseline_to_its_own_target(self):
        p = _bare_plugin(prefs={"enSuiteDryingTemp": "22.0"},
                         store={"en_suite_drying_active": True})
        self.assertEqual(p._en_suite_overheat_target(), 22.0)

    def test_the_morning_schedule_raises_it_to_the_morning_temperature(self):
        p = _bare_plugin(store={"en_suite_morning_active": True})
        self.assertEqual(p._en_suite_overheat_target(), hl.EN_SUITE_MORNING_TEMP)

    def test_drying_wins_when_both_are_somehow_set(self):
        p = _bare_plugin(prefs={"enSuiteDryingTemp": "21.0"},
                         store={"en_suite_drying_active": True,
                                "en_suite_morning_active": True})
        self.assertEqual(p._en_suite_overheat_target(), 21.0,
                         "the baseline must agree with the higher-priority rule")


# ---------------------------------------------------------------------------
class TestStructure(unittest.TestCase):
    """Read from the parsed tree, not from the source text."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(_HERE, "plugin.py"), encoding="utf-8") as f:
            cls.tree = ast.parse(f.read())
        cls.funcs = {n.name: n for n in ast.walk(cls.tree)
                     if isinstance(n, ast.FunctionDef)}

    def test_the_tick_calls_the_drying_check(self):
        tick = self.funcs["_tick"]
        called = {n.func.attr for n in ast.walk(tick)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        self.assertIn("_check_en_suite_drying", called,
                      "_tick must run the drying check every poll, or an opened "
                      "window is not noticed for up to five minutes")

    def test_the_drying_code_never_touches_the_floor_heating(self):
        # CliveS's instruction, 12-09-2026: the floor thermostat is his to switch
        # by hand. This is the guard that keeps it that way.
        floor = {"DEV_EN_SUITE_FLOOR_HEAT_ID", "DEV_EN_SUITE_FLOOR_THERMOSTAT_ID"}
        names = [n for n in self.funcs
                 if "drying" in n or n in ("_en_suite_window_is_shut", "_en_suite_humidity")]
        self.assertGreaterEqual(len(names), 8,
                                f"expected the drying methods, found {sorted(names)}")
        offenders = []
        for name in names:
            used = {n.id for n in ast.walk(self.funcs[name]) if isinstance(n, ast.Name)}
            if used & floor:
                offenders.append(name)
        self.assertEqual(offenders, [])

    def test_the_en_suite_dispatch_asks_for_the_raised_overheat_baseline(self):
        """Testing the decision is not testing that anything calls it.

        _en_suite_overheat_target has its own tests, and a mutation pinning the
        dispatch's argument to None still passed all of them - the room dispatch is
        a 150-line method no unit test enters, so only the parsed tree can say
        whether the value is actually asked for.
        """
        calls = []
        for node in ast.walk(self.funcs["_process_all_rooms"]):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_safe_process_room"):
                continue
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            room = kw.get("room_name")
            if isinstance(room, ast.Constant) and room.value == "En Suite":
                calls.append(kw)
        self.assertEqual(len(calls), 1,
                         f"expected exactly one En Suite dispatch, found {len(calls)}")
        override = calls[0].get("overheat_target_override")
        self.assertIsInstance(override, ast.Call,
                              "the En Suite must be given a computed overheat baseline")
        self.assertEqual(override.func.attr, "_en_suite_overheat_target")

    def test_message_25_is_wired_all_the_way_through(self):
        self.assertIn(25, hl.ALERT_LOG_MESSAGES)
        self.assertIn("drying", hl.get_log_message(25, "En Suite", 8.0, 22.0, 19.6, 18.0).lower())
        self.assertIn("drying", hl.get_reason_line(25, 22.0).lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)


# ---------------------------------------------------------------------------
class TestTheHeatingSeasonOwnsTheRoom(unittest.TestCase):
    """The drying run stands down the day normal heating returns.

    The 06:00 morning schedule is hardcoded at EN_SUITE_MORNING_TEMP and runs the En
    Suite from the moment the summer shut-off lifts. The drying rule sits ABOVE the
    morning rule in en_suite_special_rules and returns first, so a run left going
    would hold the room at the drying temperature and the morning setpoint would
    never be reached. CliveS, 15-09-2026: the drying temperature "should only be used
    when the hard coded 06:00 morning schedule is not running".

    Keyed on the summer shut-off rather than a literal date, because that flag IS
    "the morning schedule is not running" — _check_en_suite_morning returns on the
    same condition, so the two cannot disagree, and changing the configured summer
    window moves both together.
    """

    def _plugin(self, lockout, store=None, prefs=None):
        # "0" = no outdoor limit: this class is about the season, and a second gate
        # in the way would make a pass here mean two different things.
        prefs = dict(prefs or {})
        prefs.setdefault("enSuiteDryingMaxOutdoor", "0")
        p = _bare_plugin(prefs=prefs, store=store or {})
        self.consulted = []
        p._summer_lockout_active = lambda: (self.consulted.append(True) or lockout)
        self.stopped = []
        p._stop_en_suite_drying = lambda reason, cancel_for_today=False: \
            self.stopped.append(reason)
        self.started = []
        p._start_en_suite_drying = lambda *a, **k: self.started.append(True)
        p._en_suite_window_is_shut = lambda: True
        p._save_state = lambda: None
        return p

    # -- in summer, nothing changes --------------------------------------------
    def test_a_run_starts_in_the_window_during_the_summer_shut_off(self):
        p = self._plugin(lockout=True)
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(self.started, [True])
        self.assertEqual(self.stopped, [])

    def test_a_running_run_is_left_alone_during_the_summer_shut_off(self):
        p = self._plugin(lockout=True, store={"en_suite_drying_active": True})
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(self.stopped, [])

    # -- once heating returns, it stands down -----------------------------------
    def test_no_run_starts_once_normal_heating_has_returned(self):
        p = self._plugin(lockout=False)
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 10, 1, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(self.started, [], "the morning schedule owns the room")

    def test_a_run_still_going_is_stopped_the_moment_heating_returns(self):
        """The 30-Sep crossover: a run started at 05:00 under the shut-off."""
        p = self._plugin(lockout=False, store={"en_suite_drying_active": True})
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 9, 30, 6, 30)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(len(self.stopped), 1)
        self.assertIn("morning schedule", self.stopped[0])

    def test_the_decision_actually_consults_the_summer_lockout(self):
        """Pins the coupling, not just the outcome — the date must not be hardcoded."""
        p = self._plugin(lockout=False)
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 12, 25, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertTrue(self.consulted, "_summer_lockout_active was never called")

    def test_no_literal_october_date_anywhere_in_the_decision(self):
        """A hardcoded month would not follow the configured summer window."""
        src = inspect.getsource(plugin_mod.Plugin._check_en_suite_drying)
        body = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
        for literal in ("month", "== 10", "October"):
            self.assertNotIn(literal, body, f"{literal!r} hardcodes the season")

    # -- a hand-fired test run is a deliberate act and still works ---------------
    def test_a_manual_test_run_is_not_killed_by_the_season(self):
        """The menu item is the only way to exercise this, and blocking it for eight
        months of the year is how a feature quietly rots. It has its own timer."""
        p = self._plugin(lockout=False, store={
            "en_suite_drying_active": True,
            "en_suite_drying_manual_expiry": datetime(2026, 12, 25, 7, 0),
        })
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 12, 25, 6, 30)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(self.stopped, [], "a deliberate test run must survive")

    def test_a_manual_test_run_still_ends_on_its_own_timer_in_winter(self):
        p = self._plugin(lockout=False, store={
            "en_suite_drying_active": True,
            "en_suite_drying_manual_expiry": datetime(2026, 12, 25, 6, 0),
        })
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 12, 25, 6, 30)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(len(self.stopped), 1)
        self.assertIn("time limit", self.stopped[0])

    # -- the switch-off still wins over everything ------------------------------
    def test_the_enabled_switch_is_still_checked_first(self):
        p = self._plugin(lockout=True, store={"en_suite_drying_active": True},
                         prefs={"enSuiteDryingEnabled": "false"})
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(len(self.stopped), 1)
        self.assertIn("switched off", self.stopped[0])


class _FakeWeather:
    """Behaves like WeatherData: get_outdoor_temp() falls back to the configured
    6 degC when there is no real reading, get_measured_outdoor_temp() says None.
    The fallback is the whole point - until 1.10.0 the cold gate read
    get_outdoor_temp(), so "no reading" was 6 degC and every morning ran."""

    def __init__(self, measured, fallback=6.0, refreshed=None):
        self.measured  = measured
        self.fallback  = fallback
        self.refreshed = refreshed      # what a successful update() would bring
        self.updates   = 0

    def get_measured_outdoor_temp(self):
        return self.measured

    def get_outdoor_temp(self):
        return self.measured if self.measured is not None else self.fallback

    def update(self):
        self.updates += 1
        if self.refreshed is not None:
            self.measured = self.refreshed
            return True
        return False


# ---------------------------------------------------------------------------
class TestOnlyRunsWhenItIsColdOutside(unittest.TestCase):
    """CliveS, 15-09-2026, after a run heated the room for three and a half hours on
    a 16.9 degC morning: only turn the radiator on "when the outside temp goes below
    12c". Measured on the Ecowitt outdoor sensor that morning — 16.9 at 06:00, 14.7
    by 08:00.
    """

    def _plugin(self, outdoor, limit="12.0", store=None):
        # The room temperature is switched off here ("0"), so these stay tests of the
        # outdoor rule alone. TestTheRoomDecidesToo covers the two together.
        p = _bare_plugin(prefs={"enSuiteDryingMaxOutdoor": limit,
                                "enSuiteDryingRoomBelow": "0"},
                         store=store if store is not None else {})
        p._summer_lockout_active   = lambda: True      # summer, so the season allows it
        p._en_suite_window_is_shut = lambda: True
        p._save_state              = lambda: None
        p.weather = _FakeWeather(outdoor)
        self.started = []
        p._start_en_suite_drying = lambda *a, **k: self.started.append(True)
        self.stopped = []
        p._stop_en_suite_drying = lambda reason, cancel_for_today=False: \
            self.stopped.append(reason)
        return p

    def _run_at_0600(self, p):
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()

    # -- the gate itself --------------------------------------------------------
    def test_a_cold_morning_starts_a_run(self):
        p = self._plugin(outdoor=8.4)
        self._run_at_0600(p)
        self.assertEqual(self.started, [True])

    def test_a_mild_morning_does_not(self):
        """16.9 degC is the reading that prompted the whole rule."""
        p = self._plugin(outdoor=16.9)
        self._run_at_0600(p)
        self.assertEqual(self.started, [])

    def test_the_threshold_itself_is_too_mild(self):
        """'below 12' — 12.0 exactly does not qualify."""
        p = self._plugin(outdoor=12.0)
        self._run_at_0600(p)
        self.assertEqual(self.started, [])
        p = self._plugin(outdoor=11.9)
        self._run_at_0600(p)
        self.assertEqual(self.started, [True])

    def test_the_limit_is_configurable_not_hardcoded(self):
        p = self._plugin(outdoor=15.0, limit="16.0")
        self._run_at_0600(p)
        self.assertEqual(self.started, [True], "a raised limit must let it through")

    def test_zero_means_no_limit_rather_than_below_freezing(self):
        p = self._plugin(outdoor=25.0, limit="0")
        self._run_at_0600(p)
        self.assertEqual(self.started, [True])

    def test_a_junk_setting_falls_back_to_the_default_not_to_no_limit(self):
        p = self._plugin(outdoor=16.9, limit="banana")
        self._run_at_0600(p)
        self.assertEqual(self.started, [], "a bad pref must not disable the gate")

    # -- a mild morning says why, once ------------------------------------------
    def test_a_mild_morning_is_announced_once_a_day_not_every_tick(self):
        p = self._plugin(outdoor=17.1)
        with mock.patch(_PLUGIN + "._log") as log:
            self._run_at_0600(p)
            self._run_at_0600(p)
            self._run_at_0600(p)
        lines = [c for c in log.call_args_list if "No drying run so far today" in c.args[0]]
        self.assertEqual(len(lines), 1, "once a day, not once a tick")
        self.assertIn("it is 17.1degC outside and a run only starts below 12degC", lines[0].args[0])
        self.assertIn("before 10:00", lines[0].args[0])
        self.assertNotIn("level", lines[0].kwargs, "a skip by design is not a warning")
        self.assertEqual(self.started, [])

    def test_a_new_mild_day_gets_its_own_line(self):
        p = self._plugin(outdoor=17.1, store={"en_suite_drying_warm_date": "2026-07-03"})
        with mock.patch(_PLUGIN + "._log") as log:
            self._run_at_0600(p)
        self.assertEqual(
            len([c for c in log.call_args_list if "No drying run so far today" in c.args[0]]), 1)

    def test_a_cold_morning_says_nothing_about_warmth(self):
        p = self._plugin(outdoor=8.4)
        with mock.patch(_PLUGIN + "._log") as log:
            self._run_at_0600(p)
        self.assertEqual(
            [c for c in log.call_args_list if "No drying run so far today" in c.args[0]], [])

    def test_both_once_a_day_notices_survive_a_restart(self):
        """A latch kept only in memory repeats its line after every restart."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            first = _bare_plugin(store={
                "timed_boost_active": False, "en_suite_morning_active": False,
                "en_suite_drying_warm_date": "2026-07-04",
                "en_suite_drying_no_outdoor_date": "2026-07-03"})
            first.data_dir = tmp
            first._save_state()
            second = _bare_plugin(store={})
            second.data_dir = tmp
            second._summer_lockout_active = lambda: True
            second._load_state()
        self.assertEqual(second.store.get("en_suite_drying_warm_date"), "2026-07-04")
        self.assertEqual(second.store.get("en_suite_drying_no_outdoor_date"), "2026-07-03")

    # -- no reading is not permission -------------------------------------------
    def test_no_outdoor_reading_holds_the_run(self):
        """The opposite of the warm-morning skip, and on purpose: that one cancels
        when it is definitely warm, this one permits only when definitely cold."""
        p = self._plugin(outdoor=None)
        self._run_at_0600(p)
        self.assertEqual(self.started, [])

    def test_no_weather_module_at_all_holds_the_run(self):
        p = self._plugin(outdoor=None)
        p.weather = None
        self._run_at_0600(p)
        self.assertEqual(self.started, [])

    def test_a_missing_reading_is_announced_once_a_day_not_every_tick(self):
        """A feature that silently stops is worse than one that misbehaves loudly."""
        p = self._plugin(outdoor=None)
        with mock.patch(_PLUGIN + "._log") as log:
            self._run_at_0600(p)
            self._run_at_0600(p)
            self._run_at_0600(p)
        warns = [c for c in log.call_args_list
                 if c.kwargs.get("level") == "WARNING"
                 and "outdoor temperature" in c.args[0]]
        self.assertEqual(len(warns), 1, "once a day, not once a tick")

    def test_a_new_day_gets_its_own_warning(self):
        p = self._plugin(outdoor=None,
                         store={"en_suite_drying_no_outdoor_date": "2026-07-03"})
        with mock.patch(_PLUGIN + "._log") as log:
            self._run_at_0600(p)
        warns = [c for c in log.call_args_list if c.kwargs.get("level") == "WARNING"]
        self.assertEqual(len(warns), 1)

    # -- it gates the START, and only the START ---------------------------------
    def test_a_run_already_going_is_not_stopped_when_it_warms_up(self):
        """Stopping mid-run would flap the valve on a warming morning, and the room
        still needs drying. The window and the 10:00 finish end a run, not the sun."""
        p = self._plugin(outdoor=18.0, store={"en_suite_drying_active": True})
        self._run_at_0600(p)
        self.assertEqual(self.stopped, [])

    def test_a_morning_that_turns_cold_later_still_gets_a_run(self):
        """Re-asked every tick, so 07:00 is as good a start as 05:00."""
        p = self._plugin(outdoor=16.0)
        self._run_at_0600(p)
        self.assertEqual(self.started, [])
        p.weather.measured = 11.0
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, 7, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()
        self.assertEqual(self.started, [True])

    # -- it sits below the rules that already existed ---------------------------
    def test_the_season_gate_still_wins_over_a_cold_morning(self):
        p = self._plugin(outdoor=2.0)
        p._summer_lockout_active = lambda: False
        self._run_at_0600(p)
        self.assertEqual(self.started, [], "the morning schedule owns the room")

    def test_an_open_window_still_wins_over_a_cold_morning(self):
        p = self._plugin(outdoor=2.0)
        p._en_suite_window_is_shut = lambda: False
        self._run_at_0600(p)
        self.assertEqual(self.started, [])

    # -- no reading means the configured fallback is NOT used (1.10.0) ----------
    def test_the_fallback_temperature_is_not_a_reading(self):
        """get_outdoor_temp() says 6 degC here, below the 12 degC limit. That is the
        configured fallback, not the weather, so the run must still be held."""
        p = self._plugin(outdoor=None)
        self.assertEqual(p.weather.get_outdoor_temp(), 6.0)
        self._run_at_0600(p)
        self.assertEqual(self.started, [])

    def test_with_no_reading_it_asks_for_fresh_weather(self):
        """The summer shut-off skips the heating cycle and its weather fetch, so the
        drying gate has to ask for one itself or a house without Ecowitt never has
        a reading all summer."""
        p = self._plugin(outdoor=None)
        p.weather.refreshed = 8.0
        self._run_at_0600(p)
        self.assertEqual(p.weather.updates, 1)
        self.assertEqual(self.started, [True])

    def test_a_refresh_that_brings_a_mild_reading_does_not_start_a_run(self):
        p = self._plugin(outdoor=None)
        p.weather.refreshed = 15.0
        self._run_at_0600(p)
        self.assertEqual(self.started, [])

    def test_the_refresh_is_asked_for_at_most_every_five_minutes(self):
        p = self._plugin(outdoor=None)
        with mock.patch(_PLUGIN + ".time") as t:
            t.time.return_value = 1_000_000.0
            self._run_at_0600(p)
            self._run_at_0600(p)
            t.time.return_value = 1_000_000.0 + 299
            self._run_at_0600(p)
            self.assertEqual(p.weather.updates, 1, "a tick every 30 s must not fetch each time")
            t.time.return_value = 1_000_000.0 + 301
            self._run_at_0600(p)
        self.assertEqual(p.weather.updates, 2)

    def test_a_real_reading_needs_no_refresh(self):
        p = self._plugin(outdoor=8.0)
        self._run_at_0600(p)
        self.assertEqual(p.weather.updates, 0)


# ---------------------------------------------------------------------------
class TestTheRoomDecidesToo(unittest.TestCase):
    """CliveS, 30-09-2026: the room was 17.8 degC on a 17.1 degC morning, no run
    started and the room was cold. On 15-09 it was 21.2 with 16.9 outside and a run
    was not wanted. The weather is the same; the room is what tells them apart."""

    def _plugin(self, room, outdoor, room_limit=None, limit="12.0", target="20.0", store=None):
        prefs = {"enSuiteDryingMaxOutdoor": limit, "enSuiteDryingTemp": target}
        if room_limit is not None:
            prefs["enSuiteDryingRoomBelow"] = room_limit
        p = _bare_plugin(prefs=prefs, store=store if store is not None else {})
        p._summer_lockout_active   = lambda: True
        p._en_suite_window_is_shut = lambda: True
        p._save_state              = lambda: None
        p._en_suite_room_temp      = lambda: (room, "sensor" if room is not None else None)
        p.weather = _FakeWeather(outdoor)
        self.reasons = []
        p._start_en_suite_drying = lambda reason="the morning schedule", **k: self.reasons.append(reason)
        p._stop_en_suite_drying  = lambda reason, cancel_for_today=False: None
        return p

    def _run(self, p):
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, 6, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()

    def test_a_cold_room_on_a_mild_morning_gets_a_run(self):
        """30-09-2026 exactly."""
        p = self._plugin(room=17.8, outdoor=17.1)
        self._run(p)
        self.assertEqual(self.reasons, ["the room is cold"])

    def test_a_warm_room_on_a_mild_morning_does_not(self):
        """15-09-2026 exactly (the run then held 22)."""
        p = self._plugin(room=21.2, outdoor=16.9, target="22.0")
        self._run(p)
        self.assertEqual(self.reasons, [])

    def test_the_default_limit_is_nineteen_and_nineteen_is_not_cold(self):
        p = self._plugin(room=19.0, outdoor=17.0)
        self._run(p)
        self.assertEqual(self.reasons, [])
        p = self._plugin(room=18.9, outdoor=17.0)
        self._run(p)
        self.assertEqual(self.reasons, ["the room is cold"])

    def test_the_limit_is_a_setting(self):
        p = self._plugin(room=17.8, outdoor=17.1, room_limit="17.0")
        self._run(p)
        self.assertEqual(self.reasons, [])

    def test_a_cold_morning_still_starts_one_in_a_room_that_is_not_cold(self):
        p = self._plugin(room=19.4, outdoor=8.0)
        self._run(p)
        self.assertEqual(self.reasons, ["it is cold outside"])

    def test_a_room_already_at_the_run_temperature_gets_none_however_cold_it_is_outside(self):
        p = self._plugin(room=20.0, outdoor=2.0)
        with mock.patch(_PLUGIN + "._log") as log:
            self._run(p)
            self._run(p)
        self.assertEqual(self.reasons, [])
        lines = [c.args[0] for c in log.call_args_list]
        self.assertEqual(lines, ["[EnSuiteDrying] No drying run so far today: the En Suite is "
                                 "already at 20.0degC, and a run would only hold it at 20degC."])

    def test_a_cold_room_needs_no_outdoor_reading(self):
        p = self._plugin(room=17.0, outdoor=None)
        with mock.patch(_PLUGIN + "._log") as log:
            self._run(p)
        self.assertEqual(self.reasons, ["the room is cold"])
        self.assertEqual(log.call_args_list, [], "no warning about the weather either")

    def test_no_room_reading_leaves_the_outdoor_rule_in_charge(self):
        p = self._plugin(room=None, outdoor=17.1)
        self._run(p)
        self.assertEqual(self.reasons, [])
        p = self._plugin(room=None, outdoor=8.0)
        self._run(p)
        self.assertEqual(self.reasons, ["it is cold outside"])

    def test_switched_off_it_is_the_outdoor_rule_alone(self):
        p = self._plugin(room=15.0, outdoor=17.1, room_limit="0")
        self._run(p)
        self.assertEqual(self.reasons, [])

    def test_no_outdoor_limit_still_does_not_heat_a_warm_room(self):
        p = self._plugin(room=21.0, outdoor=25.0, limit="0")
        self._run(p)
        self.assertEqual(self.reasons, [])
        p = self._plugin(room=19.5, outdoor=25.0, limit="0")
        self._run(p)
        self.assertEqual(self.reasons, ["the morning schedule"])

    def test_the_daily_line_gives_both_readings_and_both_limits(self):
        p = self._plugin(room=19.6, outdoor=14.2)
        with mock.patch(_PLUGIN + "._log") as log:
            self._run(p)
            self._run(p)
        self.assertEqual([c.args[0] for c in log.call_args_list], [
            "[EnSuiteDrying] No drying run so far today: the En Suite is at 19.6degC and "
            "it is 14.2degC outside. A run starts when the room is below 19degC or it is "
            "below 12degC outside, and one will still start if either happens before 10:00."])

    def test_it_never_starts_in_the_heating_season(self):
        """Only for the mornings the main heating is off."""
        p = self._plugin(room=15.0, outdoor=2.0)
        p._summer_lockout_active = lambda: False
        self._run(p)
        self.assertEqual(self.reasons, [])


class _Zone:
    def __init__(self, temp="17.3", seen_mins_ago=5, enabled=True):
        self.enabled = enabled
        self.states = {"temperatureInput1": temp}
        if seen_mins_ago is not None:
            # A zone time: on the house clock, as RAMSES ESP gives it.
            self.states["lastSeen"] = house_ago(seen_mins_ago)


class TestRoomReading(unittest.TestCase):
    """The room sensor first; the radiator valve when the sensor has nothing fresh."""

    def setUp(self):
        self._saved = dict(_indigo.devices)
        _indigo.devices.clear()

    def tearDown(self):
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def _plugin(self, sensor):
        p = _bare_plugin()
        p._en_suite_sensor_reading = lambda state, valid: sensor
        return p

    def test_the_room_sensor_wins(self):
        _indigo.devices[hl.DEV_EN_SUITE_ID] = _Zone("17.3")
        self.assertEqual(self._plugin(17.8)._en_suite_room_temp(), (17.8, "sensor"))

    def test_the_valve_stands_in_when_the_sensor_has_nothing(self):
        _indigo.devices[hl.DEV_EN_SUITE_ID] = _Zone("17.3")
        self.assertEqual(self._plugin(None)._en_suite_room_temp(), (17.3, "valve"))

    def test_a_valve_not_heard_lately_is_not_a_reading(self):
        _indigo.devices[hl.DEV_EN_SUITE_ID] = _Zone("17.3", seen_mins_ago=90)
        self.assertEqual(self._plugin(None)._en_suite_room_temp(), (None, None))

    def test_a_valve_with_no_last_heard_time_is_not_a_reading(self):
        _indigo.devices[hl.DEV_EN_SUITE_ID] = _Zone("17.3", seen_mins_ago=None)
        self.assertEqual(self._plugin(None)._en_suite_room_temp(), (None, None))

    def test_a_disabled_or_missing_valve_is_not_a_reading(self):
        self.assertEqual(self._plugin(None)._en_suite_room_temp(), (None, None))
        _indigo.devices[hl.DEV_EN_SUITE_ID] = _Zone("17.3", enabled=False)
        self.assertEqual(self._plugin(None)._en_suite_room_temp(), (None, None))

    def test_a_zero_or_blank_valve_reading_is_not_a_cold_room(self):
        for junk in ("0.0", "", None, "unavailable"):
            _indigo.devices[hl.DEV_EN_SUITE_ID] = _Zone(junk)
            self.assertEqual(self._plugin(None)._en_suite_room_temp(), (None, None), junk)


class TestAwayModeStopsTheDryingRun(unittest.TestCase):
    """1.10.0: the settings promised "Away mode still wins", but since 1.9.1 the run
    only happens during the summer shut-off, when the heating cycle - the only
    reader of the Away variable - is skipped. Away mode never stopped it."""

    def setUp(self):
        self._saved_vars = dict(_indigo.variables)
        _indigo.variables.clear()

    def tearDown(self):
        _indigo.variables.clear()
        _indigo.variables.update(self._saved_vars)

    def _away(self, value):
        _indigo.variables[hl.VAR_HOME_AWAY_ID] = types.SimpleNamespace(value=value)

    def _plugin(self, store=None):
        p = _bare_plugin(prefs={"enSuiteDryingMaxOutdoor": "0"},
                         store=store if store is not None else {})
        p._summer_lockout_active   = lambda: True
        p._en_suite_window_is_shut = lambda: True
        p._save_state              = lambda: None
        self.started, self.stopped = [], []
        p._start_en_suite_drying = lambda *a, **k: self.started.append(True)

        def _stop(reason, cancel_for_today=False):
            self.stopped.append((reason, cancel_for_today))
            p.store["en_suite_drying_active"] = False
        p._stop_en_suite_drying = _stop
        return p

    def _tick(self, p, hour=6):
        with mock.patch(_PLUGIN + ".datetime") as dt:
            dt.now.return_value = datetime(2026, 7, 4, hour, 0)
            dt.strptime = datetime.strptime
            p._check_en_suite_drying()

    def test_away_stops_a_run_from_starting(self):
        self._away("true")
        p = self._plugin()
        self._tick(p)
        self.assertEqual(self.started, [])

    def test_away_ends_a_run_already_going(self):
        self._away("true")
        p = self._plugin(store={"en_suite_drying_active": True})
        self._tick(p)
        self.assertEqual(len(self.stopped), 1)
        self.assertIn("away", self.stopped[0][0])

    def test_coming_home_later_in_the_window_still_gets_a_run(self):
        """Away is not a cancellation for the day."""
        self._away("true")
        p = self._plugin(store={"en_suite_drying_active": True})
        self._tick(p, hour=6)
        self.assertFalse(self.stopped[0][1], "must not cancel for the day")
        self._away("false")
        self._tick(p, hour=7)
        self.assertEqual(self.started, [True])

    def test_the_variable_is_read_even_though_the_cycle_is_skipped(self):
        """The heating cycle's copy in store says home; the variable says away."""
        self._away("true")
        p = self._plugin(store={"is_away": False})
        self._tick(p)
        self.assertEqual(self.started, [])

    def test_home_runs_as_before(self):
        self._away("false")
        p = self._plugin()
        self._tick(p)
        self.assertEqual(self.started, [True])

    def test_a_missing_away_variable_counts_as_home(self):
        p = self._plugin()
        self._tick(p)
        self.assertEqual(self.started, [True])

    def test_a_hand_fired_test_run_is_not_ended_by_away(self):
        """The test run is deliberate and has its own 30-minute timer."""
        self._away("true")
        p = self._plugin(store={
            "en_suite_drying_active": True,
            "en_suite_drying_manual_expiry": datetime(2026, 7, 4, 7, 0),
        })
        self._tick(p, hour=6)
        self.assertEqual(self.stopped, [])


# ---------------------------------------------------------------------------
class TestMeasuredOutdoorReading(unittest.TestCase):
    """WeatherData.get_measured_outdoor_temp() is a real reading or None, never the
    configured fallback, and never OpenWeatherMap data gone stale."""

    def setUp(self):
        import weather as wx
        self.wx = wx
        self._saved = dict(_indigo.devices)
        _indigo.devices.clear()

    def tearDown(self):
        _indigo.devices.clear()
        _indigo.devices.update(self._saved)

    def _weather(self, **kw):
        return self.wx.WeatherData(api_key="", cache_path=_scratch("_evo_wx_measured.json"), **kw)

    def test_nothing_at_all_is_none_not_the_fallback(self):
        w = self._weather(bypass_temp=6.0)
        self.assertIsNone(w.get_measured_outdoor_temp())
        self.assertEqual(w.get_outdoor_temp(), 6.0, "the heating cycle still gets its number")

    def test_fresh_openweathermap_data_counts(self):
        w = self._weather()
        w.current, w.last_update = {"temp": 9.5}, datetime.now()
        self.assertEqual(w.get_measured_outdoor_temp(), 9.5)

    def test_stale_openweathermap_data_does_not(self):
        w = self._weather()
        w.current     = {"temp": 9.5}
        w.last_update = datetime.now() - timedelta(hours=2)
        self.assertIsNone(w.get_measured_outdoor_temp())
        # 1.12.0: the heating cycle keeps OWM data up to three hours old (see
        # test_fixes_1_12 for what happens beyond that).
        self.assertEqual(w.get_outdoor_temp(), 9.5, "the heating cycle is unchanged")

    def test_ecowitt_comes_first(self):
        _indigo.devices[4242] = FakeDevice("Ecowitt", {"temperature": 7.2, "deviceOnline": True,
                                                         "temperatureUnit": "degC"})
        w = self._weather(ecowitt_dev_id=4242)
        w.current, w.last_update = {"temp": 15.0}, datetime.now()
        self.assertEqual(w.get_measured_outdoor_temp(), 7.2)

    def test_bypass_skips_ecowitt(self):
        _indigo.devices[4242] = FakeDevice("Ecowitt", {"temperature": 7.2, "deviceOnline": True,
                                                         "temperatureUnit": "degC"})
        w = self._weather(ecowitt_dev_id=4242, bypass=True)
        self.assertIsNone(w.get_measured_outdoor_temp())
