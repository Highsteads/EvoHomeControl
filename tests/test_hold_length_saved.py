#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_hold_length_saved.py
# Description: How long a temperature set by hand is held is saved in plugin_state.json, so
#              that a page offering the change can say how long it lasts (1.35.10). Saved
#              with the hand holds, on a tick, when the file does not say it or says another
#              length, and not written again and again. Never before the first tick: the
#              state file still holds what the first checks have to do after a restart.
# Author:      CliveS & Claude Opus 5.6
# Date:        23-12-2026
# Version:     1.0

import json
from datetime import datetime

import pytest
from test_weather_location import _startup_plugin


@pytest.fixture
def lines(plugin_mod, monkeypatch):
    said = []
    monkeypatch.setattr(plugin_mod, "_log", lambda message, level="INFO": said.append((message, level)))
    return said


@pytest.fixture
def p(plugin_mod, tmp_path, lines, hl):
    one = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    one.pluginPrefs = {}
    one.data_dir    = str(tmp_path)
    one.store       = {"timed_boost_active": False, "en_suite_morning_active": False}
    one.holds       = {}
    one._current_hand_holds = lambda: one.holds
    one.writes      = []
    real = one._save_state
    one._save_state = lambda: (one.writes.append(1), real())
    return one


def _saved(tmp_path, key="hand_hold_minutes"):
    return json.loads((tmp_path / "plugin_state.json").read_text(encoding="utf-8"))[key]


def test_a_file_that_does_not_say_is_told_once(p, tmp_path):
    p._restore_page_records({})
    p._record_hand_holds()
    assert _saved(tmp_path) == 60
    p._record_hand_holds()
    assert len(p.writes) == 1, "not written again while nothing has changed"


def test_a_change_in_the_dialog_is_saved_at_the_next_tick(p, tmp_path, hl):
    p._restore_page_records({"hand_hold_minutes": 60})
    p._record_hand_holds()
    assert p.writes == []
    hl.set_hand_hold_minutes("120")
    p._record_hand_holds()
    assert _saved(tmp_path) == 120 and len(p.writes) == 1


def test_no_hold_at_all_is_a_length_too(p, tmp_path, hl):
    p._restore_page_records({"hand_hold_minutes": 60})
    hl.set_hand_hold_minutes("0")
    p._record_hand_holds()
    assert _saved(tmp_path) == 0


def test_a_new_hold_is_saved_as_before_and_carries_the_length(p, tmp_path, hl):
    p._restore_page_records({"hand_hold_minutes": 60})
    p.holds = {"7": {"room": "Study", "until": 2000000000.0}}
    p._record_hand_holds()
    assert _saved(tmp_path, "hand_holds") == p.holds and _saved(tmp_path) == 60


def test_every_other_save_carries_it(p, tmp_path, hl):
    hl.set_hand_hold_minutes(90)
    p._save_state()
    assert _saved(tmp_path) == 90


# ---------------------------------------------------------------------------
# What the file still has to say after a restart
# ---------------------------------------------------------------------------

def _at_eleven(plugin_mod, monkeypatch):
    fixed = datetime(2026, 12, 23, 11, 5)

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed if tz is None else fixed.astimezone(tz)
    monkeypatch.setattr(plugin_mod, "datetime", _Clock)


def test_the_start_writes_nothing_to_the_state_file(plugin_mod, indigo_mod, monkeypatch, lines, hl):
    """A morning was running when the plugin stopped, and it is past 10 when it starts. The
    floor heating is switched off at the first morning check. Until then only the file
    knows of it: a save during the start, and a second stop before that check, would leave
    the floor heating on with nothing to end it."""
    monkeypatch.setattr(plugin_mod, "_SECRETS_LATITUDE", None)
    monkeypatch.setattr(plugin_mod, "_SECRETS_LONGITUDE", None)
    _at_eleven(plugin_mod, monkeypatch)
    p = _startup_plugin(plugin_mod, indigo_mod, monkeypatch, {"handHoldMinutes": "120"})
    p.store = {"timed_boost_active": False, "en_suite_morning_active": False,
               "last_setpoints": {}, "last_messages": {}}
    path = p.data_dir + "/plugin_state.json"
    text = json.dumps({"en_suite_morning_active": True, "hand_hold_minutes": 60})
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    p._load_state()
    assert p.store.get("en_suite_floor_restore"), "the order is in memory"
    p.startup()
    with open(path, encoding="utf-8") as f:
        assert f.read() == text


def test_a_tick_makes_the_morning_check_before_it_saves(plugin_mod, lines):
    ran = []
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"last_heating_cycle": 0}
    p._run_interval_mins = lambda: 5
    p._run_guarded = lambda tag, *a, **k: ran.append(tag)
    p._tick(1000000.0)
    assert ran.index("EnSuiteMorning") < ran.index("HandHolds") < ran.index("Cycle")


def test_nor_while_the_floor_heating_still_has_to_be_switched_off(p, tmp_path):
    p.store["en_suite_floor_restore"] = "off"
    p._record_hand_holds()
    assert p.writes == []
    p.store.pop("en_suite_floor_restore")             # the morning check has done it
    p._record_hand_holds()
    assert _saved(tmp_path) == 60


def test_a_state_file_that_could_not_be_read_is_not_written_over_for_the_length(p, tmp_path):
    """No copy of it could be made either: it may be readable at the next start."""
    path = tmp_path / "plugin_state.json"
    path.write_text("{}", encoding="utf-8")
    p._plugin_state_unreadable(str(tmp_path / "gone" / "plugin_state.json"), "made up")
    p._record_hand_holds()
    assert p.writes == [] and path.read_text(encoding="utf-8") == "{}"
    p.holds = {"7": {"room": "Study", "until": 2000000000.0}}
    p._record_hand_holds()
    assert len(p.writes) == 1, "a hand hold is saved all the same, as it always was"


def test_nor_when_one_part_of_it_could_not_be_restored(p, tmp_path):
    (tmp_path / "plugin_state.json").write_text('{"timetable_alert_key": "x"}', encoding="utf-8")
    p._load_setpoint_cache_or_migrate = lambda: None

    def fails(st):
        raise KeyError("made up")
    p._restore_drying_run = fails
    p._load_state()
    p._record_hand_holds()
    assert p.writes == []


def test_a_first_start_with_no_file_saves_it(p, tmp_path):
    p._load_setpoint_cache_or_migrate = lambda: None
    p._load_state()
    p._record_hand_holds()
    assert _saved(tmp_path) == 60
