#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_timetable_check_repeats.py
# Description: How often the daily timetable check speaks (review 07-12-2026, findings 50,
#              51 and 52).
#              - A room's difference is warned about once a day, not again at each hourly
#                retry while another room's reading is out of date.
#              - A room whose reading goes out of date keeps its place in the Pushover key,
#                so the same difference is not pushed again when it is read again.
#              - With no radiator carrying a timetable the daily check says so once a day.
#              Drives the real _maybe_check_timetable and _check_timetable with the real
#              plans. Pushover is a stand-in.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import importlib.util
import json
import os
import types
from datetime import datetime, timedelta
from unittest import mock

import pytest

_HERE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                      "EvoHomeControl.indigoPlugin", "Contents", "Server Plugin"))
# The real plans, loaded from the file: other tests put a stand-in schedules module in
# sys.modules, and plugin.py may have bound to it.
_spec = importlib.util.spec_from_file_location("schedules_real_repeats",
                                               os.path.join(_HERE, "schedules.py"))
REAL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(REAL)

DAY_ONE = datetime(2026, 10, 5, 4, 0)


def _as_written(hours):
    """A plan as the controller holds it: a switchpoint at each hour it changes."""
    points = [(h * 60, float(v)) for h, v in enumerate(hours) if h > 0 and v != hours[h - 1]]
    if not points:
        points = [(0, float(hours[0])), (23 * 60 + 50, float(hours[0]))]
    return {d: list(points) for d in range(7)}


def _json(week):
    return json.dumps({str(d): [[m, sp] for m, sp in pts] for d, pts in week.items()})


@pytest.fixture
def rig(plugin_mod, indigo_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "schedules", REAL)
    lines, pushes = [], []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    devices = {}
    monkeypatch.setattr(indigo_mod, "devices", devices)
    for dev_id, room, hours in plugin_mod._room_plans():
        devices[dev_id] = types.SimpleNamespace(id=dev_id, name=room, states={
            "timetableData": _json(_as_written(hours)), "timetableRead": ""})
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.store = {}, {}
    p._save_state = lambda: None
    p.logger = mock.MagicMock()
    p.overheat = types.SimpleNamespace(
        _send_pushover=lambda title, body, priority=0: pushes.append(title))
    rec = types.SimpleNamespace(p=p, lines=lines, pushes=pushes, devices=devices,
                                plugin=plugin_mod)

    def read_at(when, stale=()):
        """Every room read 50 minutes before `when`, the rooms in `stale` two days before."""
        for dev_id, room, _hours in plugin_mod._room_plans():
            at = when - (timedelta(days=2) if room in stale else timedelta(minutes=50))
            devices[dev_id].states["timetableRead"] = at.strftime("%Y-%m-%d %H:%M")
    rec.read_at = read_at
    return rec


def _differ(rig, dev_id, temp=21.0):
    rig.devices[dev_id].states["timetableData"] = _json({d: [(0, temp)] for d in range(7)})


def _warnings(rig, text):
    return [m for m, lvl in rig.lines if lvl == "WARNING" and text in m]


def _run_hours(rig, day, hours, stale=()):
    """The daily check at each of `hours` on `day`, as runConcurrentThread calls it."""
    for hour in hours:
        when = day.replace(hour=hour, minute=0)
        rig.read_at(when, stale)
        rig.p._maybe_check_timetable(when)


# ---------------------------------------------------------------------------
# Finding 50: a difference is warned about once a day
# ---------------------------------------------------------------------------
def test_a_difference_is_not_warned_again_at_each_retry(rig):
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID)
    _run_hours(rig, DAY_ONE, range(4, 12), stale={"Bathroom"})
    assert len(_warnings(rig, "Utility Room: ")) == 1
    assert len(_warnings(rig, "has not read the Evohome timetable")) == 1
    assert rig.p.store.get("timetable_check_date") is None, "the day is still not complete"
    _run_hours(rig, DAY_ONE + timedelta(days=1), (4, 5), stale={"Bathroom"})
    assert len(_warnings(rig, "Utility Room: ")) == 2, "and once again the next day"


def test_a_check_asked_for_by_hand_always_says_it(rig):
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID)
    rig.read_at(DAY_ONE)
    rig.p._check_timetable(DAY_ONE)
    rig.p._check_timetable(DAY_ONE, manual=True)
    rig.p._check_timetable(DAY_ONE, manual=True)
    assert len(_warnings(rig, "Utility Room: ")) == 3


def test_a_new_difference_the_same_day_is_warned_about(rig):
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID, 21.0)
    _run_hours(rig, DAY_ONE, (4,), stale={"Bathroom"})
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID, 23.0)
    _run_hours(rig, DAY_ONE, (5,), stale={"Bathroom"})
    assert len(_warnings(rig, "Utility Room: ")) == 2


# ---------------------------------------------------------------------------
# Finding 51: a room that goes unread keeps its place in the Pushover key
# ---------------------------------------------------------------------------
def test_a_room_read_again_with_the_same_difference_is_not_pushed_again(rig):
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID)
    _differ(rig, rig.plugin.DEV_BATHROOM_ID)
    rig.read_at(DAY_ONE)
    rig.p._check_timetable(DAY_ONE)
    assert len(rig.pushes) == 1
    rig.read_at(DAY_ONE, stale={"Bathroom"})
    rig.p._check_timetable(DAY_ONE)
    assert len(rig.pushes) == 1, "the Bathroom going unread is not a change"
    rig.read_at(DAY_ONE)
    rig.p._check_timetable(DAY_ONE)
    assert len(rig.pushes) == 1, "nor is it read again with the same difference"


def test_the_only_differing_room_going_unread_and_back_is_not_pushed_again(rig):
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID)
    rig.read_at(DAY_ONE)
    rig.p._check_timetable(DAY_ONE)
    rig.read_at(DAY_ONE, stale={"Utility Room"})
    rig.p._check_timetable(DAY_ONE)
    rig.read_at(DAY_ONE)
    rig.p._check_timetable(DAY_ONE)
    assert rig.pushes == ["Evohome timetable differs in the Utility Room"]


def test_a_room_leaves_the_key_only_when_it_is_read_and_matches(rig):
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID)
    rig.read_at(DAY_ONE)
    rig.p._check_timetable(DAY_ONE)
    rig.devices[rig.plugin.DEV_UTILITY_ROOM_ID].states["timetableData"] = _json(
        _as_written(REAL.Utility_Room))
    rig.p._check_timetable(DAY_ONE)
    assert rig.p.store["timetable_alert_key"] == ""
    _differ(rig, rig.plugin.DEV_UTILITY_ROOM_ID)
    rig.p._check_timetable(DAY_ONE)
    assert len(rig.pushes) == 2, "a difference that comes back is pushed again"


# ---------------------------------------------------------------------------
# Finding 52: no timetable anywhere is said once a day
# ---------------------------------------------------------------------------
def test_no_timetable_on_any_radiator_is_said_once_a_day(rig):
    for dev in rig.devices.values():
        del dev.states["timetableData"]
    _run_hours(rig, DAY_ONE, range(4, 10))
    said = _warnings(rig, "None of the radiators carries a timetable")
    assert len(said) == 1
    assert "RAMSES ESP 1.13.0" in said[0] and said[0].isascii()
    _run_hours(rig, DAY_ONE + timedelta(days=1), range(4, 6))
    assert len(_warnings(rig, "None of the radiators carries a timetable")) == 2
