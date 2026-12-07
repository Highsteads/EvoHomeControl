#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_plugin_state_restore.py
# Description: Review 07-12-2026, findings 22 to 26. A room that keeps failing is logged
#              once per fault with its traceback, and again when it works; a missing
#              plugin_state.json is quiet, an unreadable one is kept beside it and what it
#              may have held is named, and each saved section is restored on its own;
#              nothing is sent to a device from __init__; the Heating page's two records
#              are reloaded, so stale entries are cleared at the first check; and setpoint
#              cache entries that are not numbers are dropped with one line.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import json
import time
import types
from datetime import datetime, timedelta

import pytest


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------

@pytest.fixture
def lines(plugin_mod, monkeypatch):
    """Every line the plugin logs, as (message, level)."""
    said = []
    monkeypatch.setattr(plugin_mod, "_log",
                        lambda message, level="INFO": said.append((message, level)))
    return said


@pytest.fixture
def fired():
    return []


@pytest.fixture
def bare(plugin_mod, tmp_path, fired, monkeypatch):
    """A plugin with no Indigo behind it, its data folder in scratch, and no cache from
    before the plugin to migrate."""
    monkeypatch.setattr(plugin_mod, "_OLD_SETPOINT_CACHE", str(tmp_path / "none.json"))
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.data_dir    = str(tmp_path)
    p.store       = {"timed_boost_active": False, "en_suite_morning_active": False,
                     "last_setpoints": {}, "last_messages": {}}
    p.weather     = None
    p.overheat    = None
    p._summer_lockout_active = lambda: False
    p._away_mode_on          = lambda: False
    p._fire_event            = lambda event_id, *a, **k: fired.append(event_id)
    return p


def _write(tmp_path, name, content):
    path = tmp_path / name
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_text(json.dumps(content), encoding="utf-8")
    return path


def _saved(tmp_path):
    return json.loads((tmp_path / "plugin_state.json").read_text(encoding="utf-8"))


def _warnings(lines):
    return [message for message, level in lines if level == "WARNING"]


def _at(plugin_mod, monkeypatch, hour):
    """The plugin's clock at `hour`:05 on a weekday in October."""
    fixed = datetime(2026, 10, 5, hour, 5)

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed if tz is None else fixed.astimezone(tz)

    monkeypatch.setattr(plugin_mod, "datetime", _Clock)


# ---------------------------------------------------------------------------
# A room that keeps failing (finding 22)
# ---------------------------------------------------------------------------

def _failing(plugin_mod, monkeypatch, *faults):
    """process_room_temperature raising each fault in turn, then working."""
    queue = list(faults)

    def process(**kwargs):
        if queue:
            raise queue.pop(0)

    monkeypatch.setattr(plugin_mod, "process_room_temperature", process)


def test_a_room_that_keeps_failing_is_logged_once_with_its_traceback(
        plugin_mod, bare, lines, monkeypatch):
    _failing(plugin_mod, monkeypatch, *[KeyError("setpointHeat") for _ in range(3)])
    for _ in range(3):
        bare._safe_process_room(room_name="Bedroom 2")
    errors = [message for message, level in lines if level == "ERROR"]
    assert len(errors) == 1
    assert "Bedroom 2" in errors[0] and "KeyError" in errors[0]
    assert "Traceback" in errors[0]
    assert "this cycle" not in errors[0]


def test_the_line_says_the_room_goes_back_to_the_controller_timetable(
        plugin_mod, hl, bare, lines, monkeypatch):
    hl.set_override_minutes(120)
    _failing(plugin_mod, monkeypatch, KeyError("setpointHeat"))
    bare._safe_process_room(room_name="Bedroom 2")
    assert "within two hours" in lines[0][0]
    assert "Evohome controller's own timetable" in lines[0][0]


def test_with_permanent_settings_the_room_keeps_its_last_setting(
        plugin_mod, hl, bare, lines, monkeypatch):
    hl.set_override_minutes(0)
    _failing(plugin_mod, monkeypatch, KeyError("setpointHeat"))
    bare._safe_process_room(room_name="Bedroom 2")
    assert "keeps the last setting" in lines[0][0]
    assert "timetable" not in lines[0][0]


def test_a_new_fault_is_logged_and_recovery_is_said_once(plugin_mod, bare, lines, monkeypatch):
    _failing(plugin_mod, monkeypatch, KeyError("a"), KeyError("a"), ValueError("b"))
    for _ in range(5):
        bare._safe_process_room(room_name="Bedroom 2")
    assert [level for _m, level in lines] == ["ERROR", "ERROR", "INFO"]
    assert "ValueError" in lines[1][0]
    assert "Bedroom 2" in lines[2][0] and "again" in lines[2][0]


def test_two_rooms_with_the_same_fault_are_each_said(plugin_mod, bare, lines, monkeypatch):
    _failing(plugin_mod, monkeypatch, KeyError("a"), KeyError("a"))
    bare._safe_process_room(room_name="Bedroom 2")
    bare._safe_process_room(room_name="Hall Kitchen")
    assert [m.split(" ")[1] for m, _l in lines] == ["Bedroom", "Hall"]


def test_stop_thread_is_never_swallowed(plugin_mod, bare, monkeypatch):
    stop = type("StopThread", (Exception,), {})
    bare.StopThread = stop
    _failing(plugin_mod, monkeypatch, stop())
    with pytest.raises(stop):
        bare._safe_process_room(room_name="Bedroom 2")


# ---------------------------------------------------------------------------
# plugin_state.json (finding 23)
# ---------------------------------------------------------------------------

def test_no_saved_state_is_a_quiet_first_start(bare, lines):
    bare._load_state()
    assert lines == []
    assert bare.store["timed_boost_active"] is False


def test_an_unreadable_state_file_is_kept_and_what_it_may_have_held_is_named(
        bare, lines, tmp_path):
    _write(tmp_path, "plugin_state.json", '{"timed_boost_active": tru')
    bare._load_state()
    kept = tmp_path / "plugin_state.json.unreadable"
    assert kept.read_text(encoding="utf-8") == '{"timed_boost_active": tru'
    warnings = _warnings(lines)
    assert len(warnings) == 1
    for words in ("plugin_state.json.unreadable", "timed boost", "summer force-on",
                  "Cancel Timed Boost"):
        assert words in warnings[0], words
    assert "fresh start" not in warnings[0]


def test_a_state_file_that_is_not_a_record_is_kept_as_well(bare, lines, tmp_path):
    _write(tmp_path, "plugin_state.json", [1, 2, 3])
    bare._load_state()
    assert (tmp_path / "plugin_state.json.unreadable").exists()
    assert len(_warnings(lines)) == 1


def test_one_section_that_fails_does_not_lose_the_rest(
        plugin_mod, bare, lines, monkeypatch, tmp_path):
    expiry = (datetime.now().astimezone() + timedelta(hours=1)).isoformat()
    _write(tmp_path, "plugin_state.json", {
        "timed_boost_active": True, "timed_boost_expiry": expiry, "timed_boost_hours": 2,
        "cancel_boost_holds": {"123": time.time() + 3600}})

    def broken(value):
        raise KeyError("holds")

    monkeypatch.setattr(plugin_mod.heating_logic, "valid_cancel_holds", broken)
    bare._load_state()
    assert bare.store["timed_boost_active"] is True
    warnings = _warnings(lines)
    assert len(warnings) == 1
    assert "Cancel Timed Boost holds" in warnings[0] and "KeyError" in warnings[0]
    assert "fresh start" not in warnings[0]
    assert not (tmp_path / "plugin_state.json.unreadable").exists()


def test_an_unexpected_error_never_stops_the_plugin_starting(
        plugin_mod, bare, lines, monkeypatch, tmp_path):
    _write(tmp_path, "plugin_state.json", {"timed_boost_active": False})

    def boom(*args, **kwargs):
        raise KeyError("not a reading error")

    monkeypatch.setattr(plugin_mod.json, "load", boom)
    bare._load_state()                      # must not raise
    warnings = _warnings(lines)             # the setpoint cache is not there: no line
    assert len(warnings) == 1 and "KeyError" in warnings[0]


def test_an_unexpected_error_in_the_setpoint_cache_never_stops_the_plugin_starting(
        plugin_mod, bare, lines, monkeypatch, tmp_path):
    _write(tmp_path, "setpoint_cache.json", {"setpoints": {"Bedroom 2": 19.0},
                                             "messages": {}, "sent": {}})
    expiry = (datetime.now().astimezone() + timedelta(hours=1)).isoformat()
    _write(tmp_path, "plugin_state.json", {"timed_boost_active": True,
                                           "timed_boost_expiry": expiry})
    real_load = json.load

    def cache_only(fh, *args, **kwargs):
        if fh.name.endswith("setpoint_cache.json"):
            raise KeyError("not a reading error")
        return real_load(fh, *args, **kwargs)

    monkeypatch.setattr(plugin_mod.json, "load", cache_only)
    bare._load_state()                      # must not raise
    warnings = _warnings(lines)
    assert len(warnings) == 1 and "setpoint cache" in warnings[0] and "KeyError" in warnings[0]
    assert bare.store["last_setpoints"] == {}
    assert bare.store["timed_boost_active"] is True, "plugin_state.json is still restored"


# ---------------------------------------------------------------------------
# Nothing sent from __init__ (finding 24)
# ---------------------------------------------------------------------------

class _Device:
    def __init__(self, dev_id, states):
        self.id          = dev_id
        self.states      = dict(states)
        self.lastChanged = datetime.now()
        self.enabled     = True


@pytest.fixture
def floor(plugin_mod, monkeypatch):
    """The En Suite floor heating, its power switch and its window, with every command
    sent to them recorded in order."""
    hl  = plugin_mod.heating_logic
    ind = plugin_mod.indigo
    calls = []
    monkeypatch.setattr(ind, "device", types.SimpleNamespace(
        turnOn=lambda dev, *a, **k: calls.append(("on", dev.id)),
        turnOff=lambda dev, *a, **k: calls.append(("off", dev.id))))
    monkeypatch.setattr(ind, "thermostat", types.SimpleNamespace(
        setHvacMode=lambda dev, value=None, **k: calls.append(("mode", value)),
        setHeatSetpoint=lambda dev, value=None, **k: calls.append(("setpoint", value))))
    monkeypatch.setitem(ind.devices, hl.DEV_EN_SUITE_FLOOR_HEAT_ID,
                        _Device(hl.DEV_EN_SUITE_FLOOR_HEAT_ID, {"onOffState": True}))
    monkeypatch.setitem(ind.devices, hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
                        _Device(hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
                                {"hvacOperationModeIsHeat": True,
                                 "hvacOperationModeIsOff": False, "setpointHeat": 14.0}))
    monkeypatch.setitem(ind.devices, hl.DEV_EN_SUITE_WINDOW_ID,
                        _Device(hl.DEV_EN_SUITE_WINDOW_ID, {"contact": True}))
    monkeypatch.setattr(hl, "_FLOOR", dict(hl._FLOOR, off_sent_at=0.0))
    return calls


def test_a_morning_restored_before_ten_sends_nothing_until_the_first_check(
        plugin_mod, bare, floor, lines, monkeypatch, tmp_path):
    _write(tmp_path, "plugin_state.json", {"en_suite_morning_active": True})
    _at(plugin_mod, monkeypatch, 8)
    bare._load_state()
    assert floor == []
    assert bare.store["en_suite_morning_active"] is True
    bare._apply_floor_settings({"enSuiteFloorTemp": "16"})     # what startup() does
    bare._check_en_suite_morning()
    assert floor == [("mode", "Heat"), ("setpoint", 16.0)]
    bare._check_en_suite_morning()
    assert floor == [("mode", "Heat"), ("setpoint", 16.0)], "said once, not every tick"


def test_a_morning_that_ended_while_stopped_is_switched_off_at_the_first_check(
        plugin_mod, bare, floor, fired, lines, monkeypatch, tmp_path):
    _write(tmp_path, "plugin_state.json", {"en_suite_morning_active": True})
    _at(plugin_mod, monkeypatch, 11)
    bare._load_state()
    assert floor == []
    assert bare.store["en_suite_morning_active"] is False
    bare._check_en_suite_morning()
    assert floor == [("mode", "Off")]
    assert fired == [], "a morning that ended while the plugin was stopped fires nothing"


# ---------------------------------------------------------------------------
# The Heating page's records (finding 25)
# ---------------------------------------------------------------------------

HOLDS   = {"123": {"setpoint": 19.0, "until": None}}
OUTCOME = {"9": {"room": "Dining Room", "requested": 22.0, "held": ""}}


def test_the_heating_page_records_are_reloaded(bare, tmp_path):
    _write(tmp_path, "plugin_state.json", {"hand_holds": HOLDS, "timed_boost_outcome": OUTCOME})
    bare._load_state()
    assert bare.store["hand_holds"] == HOLDS
    assert bare.store["timed_boost_outcome"] == OUTCOME


def test_a_hand_hold_that_ended_while_stopped_leaves_the_file_at_the_first_tick(
        bare, monkeypatch, tmp_path):
    _write(tmp_path, "plugin_state.json", {"hand_holds": HOLDS})
    bare._load_state()
    monkeypatch.setattr(bare, "_current_hand_holds", lambda: {})
    bare._record_hand_holds()
    assert _saved(tmp_path)["hand_holds"] == {}


def test_an_old_boost_outcome_leaves_the_file_once_no_boost_runs(bare, tmp_path):
    _write(tmp_path, "plugin_state.json", {"timed_boost_outcome": OUTCOME})
    bare._load_state()
    bare._record_boost_outcome()
    assert _saved(tmp_path)["timed_boost_outcome"] == {}


def test_records_that_are_not_laid_out_right_are_not_reloaded(bare, tmp_path):
    _write(tmp_path, "plugin_state.json", {"hand_holds": "junk", "timed_boost_outcome": [1]})
    bare._load_state()
    assert bare.store["hand_holds"] == {}
    assert bare.store["timed_boost_outcome"] == {}


# ---------------------------------------------------------------------------
# Setpoint cache entries that are not numbers (finding 26)
# ---------------------------------------------------------------------------

def test_cache_entries_that_are_not_numbers_are_dropped_with_one_line(bare, lines, tmp_path):
    _write(tmp_path, "setpoint_cache.json", {
        "setpoints": {"Bedroom 2": 19.0, "Hall Kitchen": "warm", "Bathroom": True,
                      "En Suite": "18.5", "Bedroom 1": float("nan")},
        "messages":  {"Bedroom 2": 11, "Hall Kitchen": "x", "Bathroom": 6},
        "sent":      {}})
    bare._load_state()
    assert bare.store["last_setpoints"] == {"Bedroom 2": 19.0, "En Suite": 18.5}
    assert bare.store["last_messages"] == {"Bedroom 2": 11, "Bathroom": 6}
    warnings = _warnings(lines)
    assert len(warnings) == 1
    assert "Bathroom" in warnings[0] and "Bedroom 1" in warnings[0]
    assert "Hall Kitchen" in warnings[0]


def test_the_old_cache_layout_is_checked_too(bare, lines, tmp_path):
    _write(tmp_path, "setpoint_cache.json", {"Bedroom 2": 19.0, "Hall Kitchen": None})
    bare._load_state()
    assert bare.store["last_setpoints"] == {"Bedroom 2": 19.0}
    assert len(_warnings(lines)) == 1


def test_a_clean_cache_says_nothing(bare, lines, tmp_path):
    _write(tmp_path, "setpoint_cache.json", {
        "setpoints": {"Bedroom 2": 19.0}, "messages": {"Bedroom 2": 11}, "sent": {}})
    bare._load_state()
    assert bare.store["last_setpoints"] == {"Bedroom 2": 19.0}
    assert lines == []
