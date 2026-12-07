#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_boost_end_summary.py
# Description: When a timed boost runs out, the event log names every room it leaves,
#              the Conservatory included, and gives no temperatures: what each room gets
#              next turns on Away, guests, its windows, hand settings and the overheat
#              rule, which only the next heating check works out. No Indigo server is
#              needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import types
from datetime import timedelta

import pytest

ROOMS = {"Conservatory", "Dining Room", "Living Room Door", "Living Room Front",
         "Hall Kitchen"}
SUMMARY = ("[TimedBoost] Conservatory, Dining Room, Hall Kitchen, Living Room Door and "
           "Living Room Front go back to their plans and the usual rules at the next "
           "heating check.")


@pytest.fixture
def ending(plugin_mod, monkeypatch):
    lines, events = [], []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    monkeypatch.setattr(plugin_mod.schedules, "TIMED_BOOST_ROOMS", set(ROOMS), raising=False)
    # Plans for the rooms the old summary looked up, so it had figures to give.
    for name in ("Dining_Room", "Living_Room_Door", "Living_Room_Front", "Hall_Kitchen"):
        monkeypatch.setattr(plugin_mod.schedules, name, [20] * 24, raising=False)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.weather = None
    p.store = {"timed_boost_active": True, "is_away": True,
               "timed_boost_expiry": plugin_mod._now_aware() - timedelta(minutes=1),
               "timed_boost_hours": 2, "timed_boost_started": 1.0,
               "timed_boost_outcome": {}, "cancel_boost_holds": {}}
    p._save_state = lambda: None
    p._fire_event = events.append
    return types.SimpleNamespace(p=p, lines=lines, events=events)


def test_the_end_of_a_boost_names_every_room_and_no_temperatures(ending):
    ending.p._check_timed_boost_expiry()
    assert ending.p.store["timed_boost_active"] is False
    assert ending.events == ["timedBoostEnded"]
    summary = [m for m, _ in ending.lines if "back to" in m]
    assert summary == [SUMMARY]
    assert not any("degC" in m or "->" in m for m, _ in ending.lines)


def test_one_room_reads_as_one(ending, plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod.schedules, "TIMED_BOOST_ROOMS", {"Conservatory"},
                        raising=False)
    ending.p._log_boost_revert_summary()
    assert [m for m, _ in ending.lines] == [
        "[TimedBoost] Conservatory goes back to its plan and the usual rules at the next "
        "heating check."]
