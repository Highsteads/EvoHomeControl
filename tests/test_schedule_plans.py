#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_schedule_plans.py
# Description: Every plan in schedules.py has 24 numbers, one for each hour, and each is a
#              temperature the radiators can be set to. A short plan used to raise at the
#              missing hours and skip the room every cycle, with an ERROR each time
#              (review 07-12-2026, finding 132). No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import importlib.util
import numbers
import pathlib

import pytest

_HERE = (pathlib.Path(__file__).resolve().parent.parent / "EvoHomeControl.indigoPlugin"
         / "Contents" / "Server Plugin")
# The real plans, loaded from the file: other tests put a stand-in schedules module in
# sys.modules, and plugin.py may have bound to it.
_spec = importlib.util.spec_from_file_location("schedules_real_plans", _HERE / "schedules.py")
schedules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(schedules)


def _plans():
    return sorted((name, value) for name, value in vars(schedules).items()
                  if isinstance(value, list) and not name.startswith("_"))


def test_there_are_plans_to_check():
    names = [name for name, _ in _plans()]
    assert "En_Suite" in names and "Utility_Room" in names
    assert len(names) >= 12


@pytest.mark.parametrize("name,plan", _plans(), ids=[name for name, _ in _plans()])
def test_every_plan_has_a_number_for_each_hour(name, plan, hl):
    assert len(plan) == 24, f"{name} has {len(plan)} entries, not 24"
    for hour, value in enumerate(plan):
        assert isinstance(value, numbers.Real) and not isinstance(value, bool), (
            f"{name} at hour {hour} is {value!r}, not a number")
    if name != "Clock_Time":
        assert all(hl.RADIATORS_OFF_TEMP <= v <= hl.MAX_ROOM_TEMP for v in plan), name


def test_clock_time_counts_the_hours():
    assert schedules.Clock_Time == list(range(24))


def test_every_room_the_plugin_runs_has_a_plan(plugin_mod, monkeypatch):
    """The twelve rooms plugin.py checks the timetable against each carry a 24-hour plan."""
    monkeypatch.setattr(plugin_mod, "schedules", schedules)
    rooms = plugin_mod._room_plans()
    assert len(rooms) == 12
    for _dev_id, room, plan in rooms:
        assert len(plan) == 24, room
