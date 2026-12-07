#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_en_suite_morning_exemption_wiring.py
# Description: The heating cycle asks for the En Suite's overheat exemption only while the
#              morning schedule runs, and for no other room. It drives the real cycle and
#              reads what each room is asked for, where the old test read the source text
#              (review 07-12-2026, finding 152). No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import importlib.util
import pathlib
import time
import types

import pytest

_HERE = (pathlib.Path(__file__).resolve().parent.parent / "EvoHomeControl.indigoPlugin"
         / "Contents" / "Server Plugin")
# The real plans, loaded from the file: other tests put a stand-in schedules module in
# sys.modules, and plugin.py may have bound to it.
_spec = importlib.util.spec_from_file_location("schedules_real_wiring", _HERE / "schedules.py")
REAL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(REAL)


@pytest.fixture
def cycle(plugin_mod, monkeypatch):
    asked = []
    monkeypatch.setattr(plugin_mod, "schedules", REAL)
    monkeypatch.setattr(plugin_mod, "process_room_temperature",
                        lambda **kw: asked.append(kw))
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    monkeypatch.setattr(plugin_mod, "update_variable", lambda *a, **k: None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.debug = False
    p.weather = None
    p.store = {
        "last_header_hour": None, "tick_faults": {}, "cycle_started": time.time(),
        "is_guest_2": False, "is_guest_3": False, "is_away": False, "is_boost": False,
        "is_both_out": False, "timed_boost_active": False,
        "last_setpoints": {}, "last_messages": {},
        "en_suite_morning_active": False, "en_suite_drying_active": False,
    }
    p.overheat = types.SimpleNamespace(save_history=lambda: None)
    p._summer_lockout_active       = lambda: False
    p._announce_summer_lockout_end = lambda: None
    p._read_mode_variables         = lambda: None
    p._get_snow_forecast           = lambda: False
    p._update_temp_records         = lambda t: None
    p._save_setpoint_cache         = lambda: None
    p._log_hourly_header           = lambda *a, **k: None
    p._record_boost_outcome        = lambda: None
    p._flush_log_buffers           = lambda hourly: None
    p._update_controller_device    = lambda *a: None
    p._save_state                  = lambda: None
    p._fire_event                  = lambda *a, **k: None

    def run(morning):
        asked.clear()
        p.store["en_suite_morning_active"] = morning
        p._run_heating_cycle_body()
        return {kw["room_name"]: kw for kw in asked}
    return run


def test_every_room_is_asked_for(cycle):
    rooms = cycle(morning=False)
    assert len(rooms) == 12


def test_the_en_suite_is_exempt_while_its_morning_runs(cycle):
    rooms = cycle(morning=True)
    assert rooms["En Suite"]["overheat_exempt"] is True
    assert rooms["En Suite"]["overheat_target_override"] == 22.0


def test_the_en_suite_is_not_exempt_outside_its_morning(cycle):
    rooms = cycle(morning=False)
    assert rooms["En Suite"]["overheat_exempt"] is False
    assert rooms["En Suite"]["overheat_target_override"] is None


def test_no_other_room_is_ever_exempt(cycle):
    for morning in (True, False):
        rooms = cycle(morning=morning)
        others = {name: kw.get("overheat_exempt", False)
                  for name, kw in rooms.items() if name != "En Suite"}
        assert not any(others.values()), others
