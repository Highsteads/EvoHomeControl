#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_heating_cycle_guard.py
# Description: A heating cycle that raises runs again at the normal interval, not on the
#              next 30-second tick or about every second while a cycle request waits. Its
#              fault is logged once with its traceback, again only if it changes, and its
#              recovery is said once. A fault in the hourly header or a reporting step
#              cannot stop the rooms being processed. No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import types

import pytest

CHECKS = ("_check_summer_force_expiry", "_check_en_suite_morning",
          "_check_en_suite_drying", "_check_timed_boost_expiry",
          "_check_en_suite_window_interlock", "_check_contacts_changed",
          "_record_hand_holds")


def _boom():
    raise RuntimeError("zone 7 has no plan")


@pytest.fixture
def rig(plugin_mod, monkeypatch):
    lines = []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"last_heating_cycle": 0.0, "cycle_requests": 0, "cycle_requests_served": 0}
    for name in CHECKS:
        setattr(p, name, lambda: None)
    p._maybe_check_timetable = lambda now: None
    runs = []

    def cycle():
        runs.append(True)
        if rig_state["fault"] is not None:
            rig_state["fault"]()
    rig_state = {"fault": _boom}
    p._run_heating_cycle = cycle
    return types.SimpleNamespace(p=p, runs=runs, lines=lines, state=rig_state)


def _cycle_errors(rig):
    return [(m, lvl) for m, lvl in rig.lines if m.startswith("[Cycle] The heating cycle failed")]


def test_a_failing_cycle_waits_for_the_normal_interval(rig):
    """Finding 150: it ran again on every 30-second tick."""
    for i in range(10):                 # five minutes of ticks
        rig.p._tick(10000.0 + 30 * i)
    assert rig.runs == [True]
    rig.p._tick(10300.0)
    assert rig.runs == [True, True]


def test_a_failing_cycle_does_not_spin_on_a_request(rig):
    """Finding 6: with a request outstanding the sleep loop came back after a second,
    and a failed cycle left the request unserved, so it ran about every second."""
    rig.p.store["cycle_requests"] = 1
    rig.p._tick(10000.0)
    assert rig.p.store["cycle_requests_served"] == 1
    assert rig.p.store["last_heating_cycle"] == 10000.0
    rig.p._tick(10001.0)
    assert rig.runs == [True]


def test_a_request_made_while_the_cycle_runs_still_gets_its_own_cycle(rig):
    def asks_then_fails():
        rig.p._request_cycle()
        raise RuntimeError("zone 7 has no plan")
    rig.state["fault"] = asks_then_fails
    rig.p._tick(10000.0)
    rig.state["fault"] = None
    rig.p._tick(10001.0)
    assert rig.runs == [True, True]


def test_the_fault_is_logged_once_with_its_traceback(rig):
    for i in range(3):
        rig.p._tick(10000.0 + 300 * i)
    assert len(rig.runs) == 3
    errors = _cycle_errors(rig)
    assert len(errors) == 1
    message, level = errors[0]
    assert level == "ERROR"
    assert message.startswith(
        "[Cycle] The heating cycle failed (RuntimeError: zone 7 has no plan). It runs again "
        "at the next heating check, in 5 minutes, or sooner if one is asked for. This is "
        "not repeated unless the fault changes.\nTraceback")


def test_a_different_fault_is_logged_again_and_the_recovery_once(rig):
    rig.p._tick(10000.0)

    def other():
        raise KeyError("is_away")
    rig.state["fault"] = other
    rig.p._tick(10300.0)
    rig.state["fault"] = None
    rig.p._tick(10600.0)
    rig.p._tick(10900.0)
    assert len(_cycle_errors(rig)) == 2
    assert [m for m, _ in rig.lines if "working again" in m] == [
        "[Cycle] The heating cycle is working again."]


def test_stop_thread_still_stops_the_plugin(rig, plugin_mod, monkeypatch):
    class StopThread(Exception):
        pass
    monkeypatch.setattr(plugin_mod.Plugin, "StopThread", StopThread, raising=False)

    def stop():
        raise StopThread()
    rig.state["fault"] = stop
    with pytest.raises(StopThread):
        rig.p._tick(10000.0)


# ---------------------------------------------------------------------------
# Steps inside the cycle
# ---------------------------------------------------------------------------
@pytest.fixture
def body(plugin_mod, monkeypatch):
    lines, steps = [], []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    monkeypatch.setattr(plugin_mod, "update_variable", lambda *a, **k: None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.debug = False
    p.weather = None
    p.store = {"last_header_hour": None, "tick_faults": {}}
    p.overheat = types.SimpleNamespace(save_history=lambda: steps.append("history"))
    p._summer_lockout_active        = lambda: False
    p._announce_summer_lockout_end  = lambda: None
    p._read_mode_variables          = lambda: None
    p._get_snow_forecast            = lambda: False
    p._update_temp_records          = lambda t: None
    p._save_setpoint_cache          = lambda: steps.append("cache")
    p._log_hourly_header            = lambda *a, **k: steps.append("header")
    p._process_all_rooms            = lambda *a, **k: steps.append("rooms")
    p._record_boost_outcome         = lambda: steps.append("outcome")
    p._save_heating_page            = lambda **k: steps.append("page")
    p._flush_log_buffers            = lambda hourly: steps.append("files")
    p._update_controller_device     = lambda *a: steps.append("controller")
    return types.SimpleNamespace(p=p, lines=lines, steps=steps)


def _fails(name, steps):
    def raise_it(*a, **k):
        steps.append(name)
        raise ValueError(f"{name} went wrong")
    return raise_it


def test_a_failing_hourly_header_does_not_stop_the_rooms(body):
    body.p._log_hourly_header = _fails("header", body.steps)
    body.p._run_heating_cycle_body()
    assert "rooms" in body.steps and "controller" in body.steps
    assert body.p.store["last_header_hour"] is not None
    body.p._run_heating_cycle_body()                 # the same hour: not tried again
    assert body.steps.count("header") == 1
    errors = [m for m, lvl in body.lines if lvl == "ERROR"]
    assert len(errors) == 1 and errors[0].startswith("[Header] The hourly log header failed")


@pytest.mark.parametrize("step,attr", [
    ("outcome", "_record_boost_outcome"),
    ("page", "_save_heating_page"),
    ("files", "_flush_log_buffers"),
])
def test_a_failing_report_step_does_not_stop_the_rest(body, step, attr):
    setattr(body.p, attr, _fails(step, body.steps))
    body.p._run_heating_cycle_body()
    assert body.steps[-1] == "controller"
    assert "rooms" in body.steps
    assert len([m for m, lvl in body.lines if lvl == "ERROR"]) == 1
