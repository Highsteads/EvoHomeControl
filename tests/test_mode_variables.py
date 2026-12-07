#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_mode_variables.py
# Description: Every mode variable (Away, Boost, Both_Out and the two guest flags) is read
#              the same way by every part of the plugin: spaces and case ignored, and
#              yes, true, on or 1 all mean on. A Boost variable left on for more than four
#              hours is mentioned once in the event log, as it has no end of its own and
#              keeps the boosted rooms from being turned down. No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import time
import types

import pytest

REMINDER = ("[Boost] The Boost variable has been set to yes for more than 4 hours, so the "
            "boosted rooms are still held at their boost temperature and are not turned "
            "down when they get too warm. Set it back to no once the boost is no longer "
            "wanted.")


@pytest.fixture
def modes(plugin_mod, monkeypatch):
    values, lines = {}, []
    monkeypatch.setattr(plugin_mod, "get_variable_value",
                        lambda var_id, default="": values.get(var_id, default))
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"boost_var_read": True}
    p._save_state = lambda: None
    return types.SimpleNamespace(p=p, values=values, lines=lines, mod=plugin_mod)


def _reminders(modes):
    return [m for m, lvl in modes.lines if m.startswith("[Boost]")]


# ---------------------------------------------------------------------------
# One reading for every caller (finding 39)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value,expected", [
    ("true", True), (" true ", True), ("True\n", True), ("TRUE", True), ("yes", True),
    ("false", False), (" false ", False), ("", False), ("no", False)])
def test_away_reads_the_same_for_the_heating_and_the_en_suite(modes, value, expected):
    modes.values[modes.mod.VAR_HOME_AWAY_ID] = value
    modes.p._read_mode_variables()
    assert modes.p.store["is_away"] is expected
    assert modes.p._away_mode_on() is expected


@pytest.mark.parametrize("value,expected", [
    ("yes", True), (" Yes ", True), ("true", True), ("no", False), (" no ", False)])
def test_the_boost_variable_reads_with_spaces_and_case_ignored(modes, value, expected):
    modes.values[modes.mod.VAR_BOOST_ID] = value
    modes.p._read_mode_variables()
    assert modes.p.store["is_boost"] is expected


@pytest.mark.parametrize("name", ["VAR_BOTH_OUT_ID", "VAR_GUEST_2_ID", "VAR_GUEST_3_ID"])
def test_the_other_flags_read_the_same_way(modes, name):
    key = {"VAR_BOTH_OUT_ID": "is_both_out", "VAR_GUEST_2_ID": "is_guest_2",
           "VAR_GUEST_3_ID": "is_guest_3"}[name]
    for value, expected in ((" yes ", True), ("True ", True), (" no", False)):
        modes.values[getattr(modes.mod, name)] = value
        modes.p._read_mode_variables()
        assert modes.p.store[key] is expected, value


# ---------------------------------------------------------------------------
# The Boost variable left on (finding 35)
# ---------------------------------------------------------------------------
def _boost_on_since(modes, hours_ago):
    modes.values[modes.mod.VAR_BOOST_ID] = "yes"
    modes.p.store.update(is_boost=True, boost_started=time.time() - hours_ago * 3600)


def test_a_boost_left_on_is_mentioned_once_after_four_hours(modes):
    _boost_on_since(modes, 4.5)
    modes.p._read_mode_variables()
    modes.p._read_mode_variables()
    assert [(m, lvl) for m, lvl in modes.lines if m.startswith("[Boost]")] == [
        (REMINDER, "WARNING")]


def test_a_boost_on_for_less_than_four_hours_is_not_mentioned(modes):
    _boost_on_since(modes, 3.5)
    modes.p._read_mode_variables()
    assert _reminders(modes) == []


def test_the_reminder_comes_again_for_a_later_boost(modes):
    _boost_on_since(modes, 5)
    modes.p._read_mode_variables()
    modes.values[modes.mod.VAR_BOOST_ID] = "no"
    modes.p._read_mode_variables()
    modes.values[modes.mod.VAR_BOOST_ID] = "yes"
    modes.p._read_mode_variables()                 # a new boost: timed from now
    assert len(_reminders(modes)) == 1
    modes.p.store["boost_started"] = time.time() - 5 * 3600
    modes.p._read_mode_variables()
    assert len(_reminders(modes)) == 2


def test_a_boost_with_no_known_start_is_timed_from_when_it_was_first_seen(modes):
    modes.p.store.update(is_boost=True, boost_started=None)
    t = 1_800_000_000.0
    modes.p._remind_boost_variable(now=t)
    modes.p._remind_boost_variable(now=t + 3 * 3600)
    assert _reminders(modes) == []
    modes.p._remind_boost_variable(now=t + 4 * 3600 + 1)
    assert _reminders(modes) == [REMINDER]


def test_no_reminder_while_away_beats_the_boost_and_one_after_it_ends(modes):
    _boost_on_since(modes, 5)
    modes.values[modes.mod.VAR_HOME_AWAY_ID] = "true"
    modes.p._read_mode_variables()
    assert _reminders(modes) == []
    modes.values[modes.mod.VAR_HOME_AWAY_ID] = "false"
    modes.p._read_mode_variables()
    assert _reminders(modes) == [REMINDER]
