#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_heating_page_record.py
# Description: heating_page.json (1.36.0): what the Heating page of Dashboards is told after
#              every heating check. The setting of each radiator, the reason for it and the
#              rule that stands behind it, the rooms a timed boost warms, the summer shut-off's
#              dates, and the En Suite's next morning with its floor. It reports only: the
#              heating never reads it back, and a fault in writing it stops nothing.
# Author:      CliveS & Claude Opus 5.6
# Date:        23-12-2026
# Version:     1.0

import importlib.util
import json
import os
import re
import time
import types
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import page_record
import pytest

LONDON = ZoneInfo("Europe/London")
PLANS  = ((11, "Study", [16] * 24), (12, "Lounge", [20] * 24), (13, "Porch", [18] * 24))


def _plans_file():
    """The real plans, loaded from the file: other tests put a stand-in schedules module in
    sys.modules, which has none (see test_schedule_plans.py)."""
    spec = importlib.util.spec_from_file_location(
        "schedules_for_the_page", os.path.join(os.path.dirname(page_record.__file__), "schedules.py"))
    plans = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plans)
    return plans


REAL_PLANS = _plans_file()


@pytest.fixture
def plugin_with_plans(plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "schedules", REAL_PLANS)
    return plugin_mod


def _at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=LONDON)


def _clock(seconds):
    return datetime.fromtimestamp(seconds, LONDON).strftime("%Y-%m-%d %H:%M")


# ------------------------------------------------------------------ the reasons

def test_each_radiator_gives_its_setting_and_the_reason_for_it():
    got = page_record.rooms(PLANS, {"Study": 12.0, "Lounge": 8, "Porch": 18.04},
                            {"Study": 23, "Lounge": 1, "Porch": 11})
    assert got == [{"id": 11, "room": "Study", "why": "warm", "temp": 12.0, "rule": ""},
                   {"id": 12, "room": "Lounge", "why": "window", "temp": 8.0, "rule": ""},
                   {"id": 13, "room": "Porch", "why": "", "temp": 18.0, "rule": ""}]


def test_a_room_that_was_not_checked_or_not_set_is_left_out():
    last = {"Study": 12.0, "Lounge": 20.0, "Porch": 18.0}
    names = lambda **k: [r["room"] for r in page_record.rooms(PLANS, last, {}, **k)]
    assert names(faults={"Porch": "KeyError: 13"}) == ["Study", "Lounge"]
    for nothing in (None, "", "n/a", float("nan"), True, 1000.0, float("inf")):
        assert [r["room"] for r in page_record.rooms(PLANS, {"Study": nothing}, {})] == []


def test_one_set_by_hand_is_told_with_the_rule_that_waits_for_it():
    got = page_record.rooms(PLANS, {"Study": 12.0, "Lounge": 14.0}, {"Study": 17, "Lounge": 8},
                            by_hand={"12": {"until": 1.0}}, modes={"away": True})
    assert [(r["room"], r["why"], r["rule"]) for r in got] == [("Study", "warm", "away"), ("Lounge", "hand", "away")]


def test_away_and_both_out_are_two_reasons():
    got = page_record.rooms(PLANS, {"Study": 14.0, "Lounge": 13.0, "Porch": 14.0}, {"Study": 8, "Lounge": 13, "Porch": 15})
    assert [r["why"] for r in got] == ["away", "both out", "away"]


def test_a_cancelled_boost_holds_its_rooms_at_twelve_until_its_end():
    got = page_record.rooms(PLANS, {"Lounge": 22.0}, {"Lounge": 12}, cancelled={"12": 1766520000.4})
    assert got == [{"id": 12, "room": "Lounge", "why": "boost cancelled", "temp": 12.0, "rule": "", "until": 1766520000}]


def test_a_window_opened_during_that_hold_is_the_reason_until_it_shuts():
    """The room is left as it was while the hold lasts, so the code of the open window
    stays behind it, and only the contact says which of the two it is."""
    held, last = {"cancelled": {"12": 1766520000.0}}, ({"Lounge": 8.0}, {"Lounge": 1})
    assert [(r["why"], r["temp"]) for r in page_record.rooms(PLANS, *last, **held, open_rooms={"Lounge"})] == [("window", 8.0)]
    assert [(r["why"], r["temp"]) for r in page_record.rooms(PLANS, *last, **held)] == [("boost cancelled", 12.0)]


def test_a_room_on_its_guest_plan_gives_that_plans_figure_whatever_the_reason():
    got = page_record.rooms(PLANS, {"Study": 18.0, "Lounge": 8.0, "Porch": 18.0},
                            {"Study": 11, "Lounge": 1, "Porch": 17}, guests={"Study": 18, "Lounge": 21.0})
    assert [(r["why"], r.get("guest")) for r in got] == [("", 18.0), ("window", 21.0), ("warm", None)]


def test_a_setting_that_was_not_taken_leaves_no_old_reason_standing():
    """The last reason recorded is that of the last setting the radiator took."""
    last = ({"Study": 8.0, "Lounge": 8.0, "Porch": 12.0}, {"Study": 1, "Lounge": 1, "Porch": 11})
    got = page_record.rooms(PLANS, *last, refused={11, 13}, cancelled={"13": 1766520000.0}, by_hand={"13": {}})
    assert [(r["why"], r["temp"]) for r in got] == [("refused", 8.0), ("window", 8.0), ("hand", 12.0)]
    assert [r["why"] for r in page_record.rooms(PLANS, *last, refused={13}, cancelled={"13": 1766520000.0})] == ["window", "window", "refused"]


def test_a_shut_sliding_door_is_the_rule_and_a_change_by_hand_would_not_hold():
    got = page_record.rooms(PLANS, {"Study": 12.0, "Lounge": 12.0}, {"Study": 17, "Lounge": 17}, door_shut={"Study"})
    assert [(r["rule"], r.get("firm")) for r in got] == [("sliding door", True), ("", None)]


def test_the_dining_room_goes_by_the_conservatorys_windows_and_door():
    """It has none of its own, and with Away on the plain message code is used."""
    plans = ((21, "Dining Room", [20] * 24), (22, "Conservatory", [20] * 24))
    said = lambda code: [r["why"] for r in page_record.rooms(plans, {"Dining Room": 8.0, "Conservatory": 8.0},
                                                             {"Dining Room": code, "Conservatory": code})]
    assert [said(code) for code in (1, 2, 3, 4)] == [
        ["conservatory window", "window"], ["conservatory window", "window"],
        ["conservatory door", "door"], ["conservatory window and door", "window and door"]]


def test_the_guest_rooms_are_the_ones_the_cycle_gives_a_guest_plan(plugin_with_plans):
    """The same rule as _process_all_rooms, checked against what that passes on, and the
    figure for the hour out of the same plan."""
    plugin_mod = plugin_with_plans
    for two, three in ((False, False), (True, False), (False, True), (True, True)):
        p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
        p.pluginPrefs = {}
        p.store = {"is_guest_2": two, "is_guest_3": three, "is_away": False, "is_boost": False,
                   "is_both_out": False, "last_setpoints": {}, "last_messages": {}, "log_buffer": [],
                   "changes_buffer": [], "timed_boost_active": False}
        p.overheat = None
        given = {}
        p._safe_process_room = lambda **k: given.update({k["room_name"]: k.get("guest_schedule")})
        p._en_suite_overheat_target      = lambda: None
        p._note_en_suite_morning_cancelled = lambda was: None
        p._process_all_rooms(12, 0, 0.0, 5.0, 5)
        for hour in (0, 9, 12, 23):
            assert {room: plan[hour] for room, plan in given.items() if plan} == p._guest_rooms(hour)


ROOMS_AND_DOORS = [("Conservatory", "open"), ("Conservatory", "shut"), ("Conservatory", "unknown"),
                   ("Dining Room", "shut"), ("Living Room Front", "shut"), ("En Suite", "shut")]


@pytest.mark.parametrize("room, door", ROOMS_AND_DOORS)
@pytest.mark.parametrize("away", [False, True])
@pytest.mark.parametrize("outdoor", [2.0, 10.0, 15.0])
@pytest.mark.parametrize("both_out", [False, True])
def test_the_rule_behind_is_the_one_the_heating_goes_by(hl, indigo_mod, monkeypatch, room, door, away, outdoor, both_out):
    """The real check of a cold room with nothing passing in its way, in every state of the
    house: the reason it records is the rule that the page is told stands behind."""
    monkeypatch.setattr(hl, "_log", lambda *a, **k: None)
    monkeypatch.setattr(hl, "send_setpoint", lambda *a, **k: True)
    for name in ("MAX_TEMP_LIMITS", "MAX_TEMP_LIMITS_GUEST", "BOOST_TARGETS"):
        monkeypatch.setattr(hl.schedules, name, {}, raising=False)
    zone = types.SimpleNamespace(id=901, name="Zone", enabled=True, states={
        "temperatureInput1": "11.0", "setpointHeat": "18.0", "zoneMode": "temporary override"})
    contact = {} if door == "unknown" else {"contact": door == "shut"}
    monkeypatch.setattr(indigo_mod, "devices", {901: zone, hl.DEV_SLIDE_DOOR_ID: types.SimpleNamespace(
        id=hl.DEV_SLIDE_DOOR_ID, name="Slide door", enabled=True, errorState="", states=contact)})
    rules = {"Conservatory": hl.conservatory_special_rules, "Dining Room": hl.dining_room_special_rules}.get(room)
    setpoints, messages = {}, {}
    hl.process_room_temperature(room, [18] * 24, ha_device_id=901, special_rules=rules, current_hour=12, current_minute=5,
                                current_outdoor_temp=outdoor, is_away=away, is_both_out=both_out,
                                last_setpoints=setpoints, last_messages=messages, log_buffer=[], changes_buffer=[])
    shut = hl.door_shut_beats_hand(room, zone)
    assert shut is (room == "Conservatory" and door == "shut")
    rule = page_record.rule_behind(away=away, mild=outdoor > hl.OUTDOOR_TEMP_TRIGGER, door_shut=shut, both_out=both_out)
    assert page_record.WHY.get(messages[room], "") == rule, setpoints


def test_every_message_the_heating_records_has_a_reason_or_is_the_plan(hl):
    """A code added to the heating logic must be placed here on purpose: a room held at 8
    for a new reason would otherwise be shown as following its plan."""
    source = open(hl.__file__, encoding="utf-8").read()
    used = {int(n) for n in re.findall(r"\bmessage\s*=\s*(\d+)\b", source)}
    used |= {int(n) for n in re.findall(r"\bmsg\s*=\s*(\d+)\b", source)}
    used |= {int(n) for n in re.findall(r"\breturn [^\n#]*?,\s*(\d+)\s*(?:#.*)?$", source, re.M)
             if int(n) in (20, 21, 22, 25)}
    used |= {2, 1, 23, 17}                    # "message = 2 if ... else 1", "23 if ... else 17"
    plan = {9, 11, 19}                         # down to the plan, up to it, a window has shut
    assert {5, 7, 8, 12, 13, 15, 16, 18, 22, 25, 20, 21} <= used, "the search found too little"
    assert used - plan == set(page_record.WHY)


def test_the_words_agree_with_the_boosts_own_reasons(plugin_mod):
    for code, words in plugin_mod.BOOST_HELD_REASONS.items():
        kind = page_record.WHY[code]
        assert {"window": "window", "door": "door", "window and door": "window and a door",
                "conservatory window": "window", "conservatory door": "door",
                "sliding door": "sliding door", "mild": "warm outside", "away": "away",
                "warm": "warm"}[kind] in words


def test_the_summer_list_has_every_radiator():
    got = page_record.summer_rooms(PLANS, 8.0, by_hand={"13": {}}, drying=(11, 22.0), door_shut={"Lounge"})
    assert got == [{"id": 11, "room": "Study", "why": "drying", "temp": 22.0, "rule": "summer"},
                   {"id": 12, "room": "Lounge", "why": "summer", "temp": 8.0, "rule": "summer", "firm": True},
                   {"id": 13, "room": "Porch", "why": "hand", "temp": 8.0, "rule": "summer"}]


def test_the_boost_rooms_are_in_the_pages_order_with_their_targets():
    assert page_record.boost(PLANS, {"Porch", "Lounge", "Attic"}, {"Porch": 21, "Lounge": 22.0, "Study": 20}) == [
        {"id": 12, "room": "Lounge", "temp": 22.0}, {"id": 13, "room": "Porch", "temp": 21.0}]


# --------------------------------------------------------- when the shut-off turns

WINDOW = (6, 1, 10, 9)


def _turns(now, active, forced=False, until=None, window=WINDOW, enabled=True):
    got = page_record.summer(enabled, active, forced, window, _at(now), until and _at(until))
    return tuple(got[k] and _clock(got[k]) for k in ("off", "on"))


def test_out_of_season_it_is_the_first_day_that_comes():
    assert _turns("2026-05-31 22:30", False) == ("2026-06-01 00:00", None)
    assert _turns("2026-12-23 18:00", False) == ("2027-06-01 00:00", None)


def test_in_force_it_is_the_day_the_heating_is_back():
    assert _turns("2026-06-01 00:00", True) == (None, "2026-10-09 00:00")
    assert _turns("2026-10-08 19:00", True) == (None, "2026-10-09 00:00")


def test_while_heating_is_forced_on_it_is_the_end_of_that():
    assert _turns("2026-06-02 07:10", True, True, "2026-06-02 11:01") == ("2026-06-02 11:01", "2026-10-09 00:00")
    assert _turns("2026-10-08 19:00", True, True, "2026-10-09 19:00") == (None, "2026-10-09 00:00")


def test_a_shut_off_that_runs_over_the_new_year():
    assert _turns("2026-12-23 18:00", True, window=(11, 1, 3, 1)) == (None, "2027-03-01 00:00")
    assert _turns("2026-06-23 18:00", False, window=(11, 1, 3, 1)) == ("2026-11-01 00:00", None)


def test_without_one_or_with_no_day_in_it_there_is_nothing_to_wait_for():
    assert _turns("2026-05-31 22:30", False, enabled=False) == (None, None)
    assert _turns("2026-05-31 22:30", False, window=(6, 1, 6, 1)) == (None, None)
    assert page_record.summer(True, False, False, WINDOW)["off"] is None
    # Heating forced on with no end written down: nobody knows when it goes off again.
    forced = page_record.summer(True, True, True, WINDOW, _at("2026-07-10 09:00"), None)
    assert forced["off"] is None and _clock(forced["on"]) == "2026-10-09 00:00" and forced["now"] is False


@pytest.mark.parametrize("window", [(6, 1, 9, 30), (2, 30, 4, 31), (11, 1, 3, 1), (2, 29, 6, 15)])
def test_the_turns_are_the_days_the_heating_itself_counts(hl, window):
    """A date that its month has not is the first of the next, as is_within_summer_off
    has it: day by day through two years."""
    day = date(2026, 1, 1)
    while day < date(2028, 1, 1):
        noon = datetime(day.year, day.month, day.day, 12, tzinfo=LONDON)
        active = hl.is_within_summer_off(day, *window)
        got = page_record.summer(True, active, False, window, noon)
        turns = datetime.fromtimestamp(got["on"] if active else got["off"], LONDON)
        assert (turns.hour, turns.minute) == (0, 0) and turns > noon
        assert hl.is_within_summer_off(turns.date(), *window) is not active
        assert hl.is_within_summer_off(turns.date() - timedelta(days=1), *window) is active
        day += timedelta(days=5)


# ------------------------------------------------------------- the next morning

def _run(now, on=False, done=False, start=6, allowed=lambda begins: True):
    got = page_record.daily_run(_at(now), start, 10, on, done, allowed)
    return got and (_clock(got["from"]), _clock(got["until"]), got["on"], got["waits"])


def test_before_it_starts_it_is_todays():
    assert _run("2026-12-23 03:15") == ("2026-12-23 06:00", "2026-12-23 10:00", False, False)


def test_while_it_runs_it_is_on():
    assert _run("2026-12-23 08:15", on=True) == ("2026-12-23 06:00", "2026-12-23 10:00", True, False)


def test_ended_early_it_is_tomorrows():
    assert _run("2026-12-23 08:15", done=True) == ("2026-12-24 06:00", "2026-12-24 10:00", False, False)


def test_one_that_was_ended_and_runs_all_the_same_is_todays():
    """The floor, switched on again after the morning was cancelled."""
    assert _run("2026-12-23 08:15", on=True, done=True) == ("2026-12-23 06:00", "2026-12-23 10:00", True, False)


def test_before_its_hour_it_is_not_on_whatever_is_said():
    assert _run("2026-12-23 05:59", on=True) == ("2026-12-23 06:00", "2026-12-23 10:00", False, False)


def test_tomorrow_is_the_houses_tomorrow():
    """Half past midnight in July is still the day before by Greenwich."""
    assert _run("2026-07-02 00:30", done=True)[0] == "2026-07-03 06:00"


def test_after_ten_it_is_tomorrows():
    assert _run("2026-12-23 10:00")[0] == "2026-12-24 06:00"
    assert _run("2026-12-31 23:59")[0] == "2027-01-01 06:00"


def test_its_hour_has_come_and_it_has_not_started():
    assert _run("2026-12-23 06:20") == ("2026-12-23 06:00", "2026-12-23 10:00", False, True)


def test_a_morning_the_summer_shut_off_covers_is_left_out():
    until = _at("2026-05-31 12:00")
    assert _run("2026-05-31 03:00", allowed=lambda begins: begins < until)[0] == "2026-05-31 06:00"
    assert _run("2026-05-31 12:00", allowed=lambda begins: begins < until) is None


def test_six_in_the_morning_is_six_on_the_days_the_clocks_change():
    for day in ("2026-03-28", "2026-10-24"):
        got = _run(f"{day} 20:00")
        assert got[0].endswith(" 06:00") and got[1].endswith(" 10:00")


# ------------------------------------------------------------ the plugin writes it

@pytest.fixture
def p(plugin_with_plans, tmp_path, hl, monkeypatch):
    plugin_mod = plugin_with_plans
    one = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    one.pluginPrefs = {"runIntervalMins": "5"}
    one.outdoor     = 5.0
    one.weather     = types.SimpleNamespace(get_outdoor_temp=lambda: one.outdoor)
    one.data_dir    = str(tmp_path)
    one.store       = {"last_setpoints": {"Bathroom": 12.0, "Conservatory": 12.0},
                       "last_messages":  {"Bathroom": 17, "Conservatory": 5}}
    one.holds, one.away = {}, False
    one._current_hand_holds = lambda: one.holds
    one._away_mode_on       = lambda: one.away
    one.open, one.shut      = set(), set()
    one._open_rooms         = lambda: one.open
    monkeypatch.setattr(hl, "door_shut_beats_hand", lambda room, dev: room in one.shut)
    one.now = _at("2026-12-23 18:00")

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return one.now.astimezone(tz) if tz else one.now.replace(tzinfo=None)
    monkeypatch.setattr(plugin_mod, "datetime", Clock)
    monkeypatch.setitem(hl._FLOOR, "on_temp", 14.0)
    monkeypatch.setitem(hl._FLOOR, "start_hour", 6)
    one.read = lambda: json.loads((tmp_path / "heating_page.json").read_text(encoding="utf-8"))
    return one


def test_a_winter_evening(p, plugin_mod):
    p._save_heating_page()
    got = p.read()
    assert got["version"] == 1 and got["every"] == 5 and got["at"] == int(p.now.timestamp())
    assert [(r["room"], r["why"], r["temp"]) for r in got["rooms"]] == [
        ("Bathroom", "warm", 12.0), ("Conservatory", "sliding door", 12.0)]
    assert {b["room"] for b in got["boost"]} == set(plugin_mod.schedules.TIMED_BOOST_ROOMS)
    assert {b["temp"] for b in got["boost"]} == {22.0}
    assert (_clock(got["summer"].pop("off")), got["summer"].pop("on")) == ("2027-06-01 00:00", None)
    assert got["summer"] == {"enabled": True, "season": False, "now": False,
                             "first": [6, 1], "back": [9, 30]}
    assert got["bothOut"] == 0 and {r["rule"] for r in got["rooms"]} == {""}
    assert _clock(got["morning"]["from"]) == "2026-12-24 06:00" and got["morning"]["temp"] == 22.0
    assert got["morning"]["id"] == plugin_mod.DEV_EN_SUITE_ID
    assert got["floor"]["id"] == plugin_mod.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID
    assert _clock(got["floor"]["until"]) == "2026-12-24 10:00" and got["floor"]["temp"] == 14.0


def test_what_the_check_itself_knows_of_each_room(p, plugin_mod):
    """The rooms set by hand, not checked, held by a cancelled boost or on a guest plan are
    told apart in the file as they are in the check."""
    p.pluginPrefs["runIntervalMins"] = "12"
    p.now = _at("2026-12-23 18:07")
    ids = {room: str(dev_id) for dev_id, room, _plan in plugin_mod._room_plans()}
    p.store["last_setpoints"].update({"Bedroom 1": 17.0, "Bedroom 2": 18.0, "Dining Room": 19.0, "Hall Kitchen": 18.0})
    p.store["last_messages"].update({"Bedroom 2": 11})
    p.store.update(room_faults={"Bedroom 1": "KeyError: 13"}, is_guest_2=True,
                   cancel_boost_holds={ids["Dining Room"]: time.time() + 3600, ids["Bathroom"]: time.time() - 60})
    p.holds = {ids["Hall Kitchen"]: {"until": time.time() + 600}}
    p._save_heating_page()
    got = p.read()
    assert (got["every"], got["at"]) == (12, int(p.now.timestamp()))
    assert {r["room"]: r["why"] for r in got["rooms"]} == {
        "Bathroom": "warm", "Conservatory": "sliding door", "Dining Room": "boost cancelled", "Bedroom 2": "",
        "Hall Kitchen": "hand"}
    assert {r["room"]: r["guest"] for r in got["rooms"] if "guest" in r} == {
        "Bathroom": REAL_PLANS.Bathroom_Guest[18], "Bedroom 2": REAL_PLANS.Bedroom_2_Guest[18]}
    assert [r["until"] > time.time() + 3500 for r in got["rooms"] if "until" in r] == [True]
    p.open = {"Dining Room"}
    p._save_heating_page()
    assert {r["room"]: r["why"] for r in p.read()["rooms"]}["Dining Room"] == "", "the open window beats that hold"


def test_the_modes_are_the_checks_own(p):
    """What stands behind every radiator: the store's Away and both out, the weather the
    check used, and the sliding door."""
    rule = lambda: {r["room"]: (r["rule"], r.get("firm")) for r in p.read()["rooms"]}
    for more, outdoor, shut, expect in (
            ({"is_away": True}, 5.0, set(), ("away", None)),
            ({"is_away": True}, 14.1, {"Conservatory"}, ("mild", True)),
            ({"is_away": False}, 14.1, {"Conservatory"}, ("sliding door", True)),
            ({}, 14.0, set(), ("", None)),
            ({"is_both_out": True}, None, set(), ("both out", None))):
        p.store.update(more)
        p.outdoor, p.shut = outdoor, shut
        p._save_heating_page()
        assert rule()["Conservatory"] == expect
        assert p.read()["bothOut"] == (-4 if more.get("is_both_out") else 0)
    p.weather = None
    p._save_heating_page()
    assert rule()["Bathroom"] == ("both out", None)


def test_a_reader_never_finds_half_a_file(p, plugin_mod, monkeypatch, tmp_path):
    """It is written beside the old one and put in its place whole."""
    p._save_heating_page()
    before, swaps = (tmp_path / "heating_page.json").read_text(encoding="utf-8"), []
    real = plugin_mod.os.replace

    def replace(src, dst):
        swaps.append((os.path.basename(dst), json.loads(open(src, encoding="utf-8").read())["every"],
                      (tmp_path / "heating_page.json").read_text(encoding="utf-8") == before))
        return real(src, dst)
    monkeypatch.setattr(plugin_mod.os, "replace", replace)
    p.pluginPrefs["runIntervalMins"] = "7"
    p._save_heating_page()
    assert swaps == [("heating_page.json", 7, True)] and p.read()["every"] == 7


def test_the_floor_is_on_with_the_morning(p):
    p.now = _at("2026-12-23 07:10")
    p.store["en_suite_morning_active"] = True
    p._save_heating_page()
    assert p.read()["morning"]["on"] is True and p.read()["floor"]["on"] is True


def test_an_early_floor_has_its_own_start(p, hl, monkeypatch):
    monkeypatch.setitem(hl._FLOOR, "start_hour", 4)
    p._save_heating_page()
    assert _clock(p.read()["floor"]["from"]) == "2026-12-24 04:00"
    assert _clock(p.read()["morning"]["from"]) == "2026-12-24 06:00"
    p.now = _at("2026-12-24 04:30")
    p.store["en_suite_floor_early"] = True
    p._save_heating_page()
    assert p.read()["floor"]["on"] is True and p.read()["morning"]["on"] is False


def test_the_floors_window_and_the_end_of_heating_forced_on(p, plugin_mod, hl, monkeypatch):
    said = {"window": ("unknown", "is offline")}
    monkeypatch.setattr(hl, "contact_reading", lambda dev_id, *a, **k: said["window"] if dev_id == plugin_mod.DEV_EN_SUITE_WINDOW_ID else ("shut", None))
    p.now = _at("2026-07-11 07:52")
    p.store.update(en_suite_morning_active=True, summer_force_active=True, summer_force_expiry=_at("2026-07-11 08:26"))
    p._save_heating_page()
    got = p.read()
    assert got["floor"]["window"] == "unknown" and _clock(got["floor"]["until"]) == "2026-07-11 08:26"
    assert _clock(got["morning"]["until"]) == "2026-07-11 10:00"
    said["window"] = ("open", None)
    p.store["summer_force_expiry"] = _at("2026-07-12 06:00")
    p._save_heating_page()
    assert p.read()["floor"]["window"] == "open" and _clock(p.read()["floor"]["until"]) == "2026-07-11 10:00"


def test_the_floor_is_named_when_it_has_no_run_to_come(p, plugin_mod):
    p.away = True
    p._save_heating_page()
    assert p.read()["floor"] is None and p.read()["floorId"] == plugin_mod.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID


def test_a_setting_refused_in_the_check_is_told(p, hl, plugin_mod, monkeypatch):
    monkeypatch.setattr(hl, "refused_now", lambda: {plugin_mod.DEV_BATHROOM_ID})
    p._save_heating_page()
    assert {r["room"]: r["why"] for r in p.read()["rooms"]} == {"Bathroom": "refused", "Conservatory": "sliding door"}


def test_what_was_refused_last_is_what_the_heating_keeps(hl):
    assert hl.refused_now() == set()
    hl._REFUSED[901] = "the gateway is offline"
    assert hl.refused_now() == {901}
    hl.refused_now().clear()
    assert hl.last_refusal(types.SimpleNamespace(id=901)) == "the gateway is offline"


def test_away_has_no_morning_to_come(p):
    p.away = True
    p._save_heating_page()
    assert p.read()["morning"] is None and p.read()["floor"] is None


def test_a_morning_ended_today_is_tomorrows(p):
    p.now = _at("2026-12-23 07:10")
    p.store["en_suite_morning_cancelled_date"] = "2026-12-23"
    p._save_heating_page()
    assert _clock(p.read()["morning"]["from"]) == "2026-12-24 06:00"


def test_the_summer_shut_off(p, plugin_mod):
    p.now = _at("2026-07-01 12:00")
    p.holds = {str(plugin_mod.DEV_BEDROOM_2_ID): {"until": None}}
    p.store.update(en_suite_drying_active=True, en_suite_drying_temp=20.0)
    p._save_heating_page(summer=True)
    got = p.read()
    assert got["summer"]["now"] is True and got["summer"]["season"] is True
    assert got["morning"] is None and got["floor"] is None
    why = {r["room"]: (r["why"], r["temp"]) for r in got["rooms"]}
    assert len(why) == 12 and {r["rule"] for r in got["rooms"]} == {"summer"}
    assert why["En Suite"] == ("drying", 20.0) and why["Bathroom"] == ("summer", 8.0) and why["Bedroom 2"] == ("hand", 8.0)
    assert _clock(got["summer"]["on"]) == "2026-09-30 00:00" and got["summer"]["off"] is None


def test_heating_forced_on_in_summer_has_a_morning_while_it_lasts(p):
    p.now = _at("2026-07-01 12:00")
    p.store.update(summer_force_active=True, summer_force_expiry=p.now + timedelta(hours=24))
    p._save_heating_page()
    got = p.read()
    assert got["summer"]["now"] is False and got["summer"]["season"] is True
    assert _clock(got["summer"]["off"]) == "2026-07-02 12:00"
    assert _clock(got["morning"]["from"]) == "2026-07-02 06:00"
    for ends in (p.now + timedelta(hours=2), _at("2026-07-02 06:00")):        # before it, and as it would begin
        p.store["summer_force_expiry"] = ends
        p._save_heating_page()
        assert p.read()["morning"] is None


def test_the_last_evening_before_the_shut_off_has_no_morning(p):
    p.now = _at("2026-05-31 20:00")
    p._save_heating_page()
    assert p.read()["morning"] is None and p.read()["summer"]["season"] is False


def test_with_the_summer_shut_off_switched_off_there_is_none(p):
    p.pluginPrefs["summerLockoutEnabled"] = False
    p.now = _at("2026-07-01 12:00")
    p._save_heating_page()
    got = p.read()
    assert got["summer"]["enabled"] is False and got["summer"]["now"] is False
    assert _clock(got["morning"]["from"]) == "2026-07-02 06:00"


# ------------------------------------ a setting that the radiator does not show yet

ASKED = [{"id": 11, "room": "Study", "why": "", "temp": 18.0, "rule": ""},
         {"id": 12, "room": "Lounge", "why": "warm", "temp": 12.0, "rule": ""}]


def test_a_radiator_that_has_not_answered_yet_is_told_with_the_time_it_was_asked():
    got = page_record.unanswered(ASKED, {11: 19.0, 12: 12.0}, None, 1000.9)
    assert got == [{**ASKED[0], "asked": 1000}, ASKED[1]]
    assert "asked" not in ASKED[0], "the list that was handed in is left as it was"


def test_the_time_is_that_of_the_first_asking_for_as_long_as_the_same_is_asked_for():
    first  = page_record.unanswered(ASKED, {11: 19.0, 12: 12.0}, [], 1000)
    second = page_record.unanswered(ASKED, {11: 19.0, 12: 12.0}, first, 1300)
    assert second[0]["asked"] == 1000
    lower  = [{**ASKED[0], "temp": 16.0}, ASKED[1]]
    assert page_record.unanswered(lower, {11: 19.0, 12: 12.0}, second, 1600)[0]["asked"] == 1600
    took   = page_record.unanswered(ASKED, {11: 18.0, 12: 12.0}, second, 1600)
    assert "asked" not in took[0]
    assert page_record.unanswered(ASKED, {11: 19.0}, took, 1900)[0]["asked"] == 1900, "it was answered in between"


@pytest.mark.parametrize("why", ["hand", "refused"])
def test_where_the_figure_is_an_older_one_nothing_is_waited_for(why):
    assert "asked" not in page_record.unanswered([{**ASKED[0], "why": why}], {11: 21.0}, None, 1000)[0]


@pytest.mark.parametrize("shown", [{}, {11: None}, {11: "n/a"}, {11: float("nan")}, {11: 18.0}, {11: 18.2}, {11: 17.8}])
def test_a_radiator_that_cannot_be_read_or_has_its_setting_is_not_waited_for(shown):
    assert "asked" not in page_record.unanswered(ASKED[:1], shown, None, 1000)[0]


def _shows(indigo_mod, monkeypatch, plugin_mod, bathroom, conservatory=12.0):
    made = {plugin_mod.DEV_BATHROOM_ID: bathroom, plugin_mod.DEV_CONSERVATORY_ID: conservatory}
    monkeypatch.setattr(indigo_mod, "devices", {i: types.SimpleNamespace(id=i, states={"setpointHeat": v}) for i, v in made.items()})


def test_the_record_waits_for_the_answer_and_no_longer(p, plugin_mod, indigo_mod, monkeypatch):
    asked = lambda: {r["room"]: r.get("asked") for r in (p._save_heating_page(), p.read())[1]["rooms"]}
    start = int(p.now.timestamp())
    _shows(indigo_mod, monkeypatch, plugin_mod, 18.0)
    assert asked() == {"Bathroom": start, "Conservatory": None}
    p.now += timedelta(minutes=5)
    assert asked() == {"Bathroom": start, "Conservatory": None}, "a message that was lost: since the first time"
    _shows(indigo_mod, monkeypatch, plugin_mod, 12.0)
    assert asked() == {"Bathroom": None, "Conservatory": None}


def test_a_zone_kept_off_its_setting_by_its_own_limit_is_not_waited_for(p, hl, plugin_mod, indigo_mod, monkeypatch):
    p.store["last_setpoints"]["Bathroom"] = 22.0
    _shows(indigo_mod, monkeypatch, plugin_mod, 20.0)
    cap = {plugin_mod.DEV_BATHROOM_ID: (22.0, 20.0)}
    monkeypatch.setattr(hl, "_CLAMPED", cap)
    p._save_heating_page()
    assert [r.get("asked") for r in p.read()["rooms"]] == [None, None]
    assert cap == {plugin_mod.DEV_BATHROOM_ID: (22.0, 20.0)}, "the record of the limit is only looked at"
    _shows(indigo_mod, monkeypatch, plugin_mod, 16.0)
    p._save_heating_page()
    assert p.read()["rooms"][0]["asked"] == int(p.now.timestamp()), "that is another setting, not the limit's"


def test_a_radiator_with_no_setting_to_read_stops_nothing(p, plugin_mod, indigo_mod, monkeypatch):
    for states in ({}, {"setpointHeat": None}, {"setpointHeat": "n/a"}):
        monkeypatch.setattr(indigo_mod, "devices", {plugin_mod.DEV_BATHROOM_ID: types.SimpleNamespace(id=1, states=states)})
        p._save_heating_page()
        assert [r.get("asked") for r in p.read()["rooms"]] == [None, None]


def test_the_summers_own_setting_is_waited_for_too(p, plugin_mod, indigo_mod, monkeypatch):
    _shows(indigo_mod, monkeypatch, plugin_mod, 18.0, 8.0)
    p._save_heating_page(summer=True)
    assert {r["room"]: r.get("asked") for r in p.read()["rooms"] if r["room"] in ("Bathroom", "Conservatory")} == {
        "Bathroom": int(p.now.timestamp()), "Conservatory": None}


def test_no_step_of_the_heating_reads_it_back(hl, plugin_mod):
    folder = os.path.dirname(plugin_mod.__file__)
    for name in sorted(n for n in os.listdir(folder) if n.endswith(".py")):
        source = open(os.path.join(folder, name), encoding="utf-8").read()
        found = re.findall(r"heating_page\.json|page_record\.FILE_NAME", source)
        if name == "page_record.py":
            assert "open(" not in source and "import indigo" not in source
        elif name == "plugin.py":
            assert source.count("page_record.FILE_NAME") == 1, "written in one place, read in none"
        else:
            assert not found, name


# --------------------------------------------------- after every check, and only then

def test_it_is_written_after_the_rooms_are_set_and_a_fault_in_it_stops_nothing(plugin_mod, monkeypatch):
    said, steps = [], []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": said.append((msg, level)))
    monkeypatch.setattr(plugin_mod, "update_variable", lambda *a, **k: None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.debug, p.weather = {}, False, None
    p.store    = {"last_header_hour": None, "tick_faults": {}}
    p.overheat = types.SimpleNamespace(save_history=lambda: None)
    for name in ("_announce_summer_lockout_end", "_read_mode_variables", "_get_snow_forecast",
                 "_record_boost_outcome", "_log_hourly_header", "_update_temp_records"):
        setattr(p, name, lambda *a, **k: None)
    p._summer_lockout_active    = lambda: False
    p._process_all_rooms        = lambda *a, **k: steps.append("rooms")
    p._save_setpoint_cache      = lambda: steps.append("cache")
    p._flush_log_buffers        = lambda hourly: steps.append("files")
    p._update_controller_device = lambda *a: steps.append("controller")

    def broken(summer=False):
        steps.append("page")
        raise OSError("no room on the disk")
    p._save_heating_page = broken
    p._run_heating_cycle_body()
    p._run_heating_cycle_body()
    assert steps == ["rooms", "cache", "page", "files", "controller"] * 2
    errors = [m for m, level in said if level == "ERROR"]
    assert len(errors) == 1 and errors[0].startswith(
        "[HeatingPage] The record for the Heating page failed (OSError: no room on the disk). "
        "The heating cycle carries on")


def test_a_disk_that_cannot_be_written_to_is_one_fault_however_long_it_lasts(p, plugin_mod, monkeypatch, tmp_path):
    """The temporary file's name is another each time. It stood in the text of the fault,
    so the same fault was logged at every check."""
    said, folder = [], tmp_path / "gone"
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO", **k: said.append((msg, level)))
    p.data_dir = str(folder)
    for _check in range(3):
        p._run_guarded("HeatingPage", "record for the Heating page", p._save_heating_page, after="It goes on.")
    assert len(said) == 1 and said[0][1] == "ERROR"
    assert str(folder / "heating_page.json") in said[0][0] and ".tmp" not in said[0][0].split("\n")[0]
    with pytest.raises(FileNotFoundError) as fault:
        plugin_mod._atomic_write_json(str(folder / "x.json"), {})
    assert fault.value.filename == str(folder / "x.json")

    def nameless(*a, **k):
        raise OSError("no number")
    monkeypatch.setattr(plugin_mod, "_write_beside", nameless)
    with pytest.raises(OSError, match="no number"):
        plugin_mod._atomic_write_json(str(folder / "x.json"), {})


def test_the_summer_check_writes_it_too(plugin_mod, monkeypatch):
    steps = []
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.overheat = {}, None
    p.store = {"tick_faults": {}}
    p._summer_lockout_active    = lambda: True
    p._apply_summer_off         = lambda: steps.append("off")
    p._announce_summer_lockout  = lambda: None
    p._update_controller_device = lambda *a: steps.append("controller")
    p._save_heating_page        = lambda summer=False: steps.append(("page", summer))
    p._run_heating_cycle_body()
    assert steps == ["off", ("page", True), "controller"]

    def broken(summer=False):
        raise OSError("no room on the disk")
    p._save_heating_page, steps[:] = broken, []
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    p._run_heating_cycle_body()
    assert steps == ["off", "controller"], "a fault in it stops nothing in summer either"


def test_a_day_is_a_day_whatever_the_machines_zone():
    assert page_record.daily_run(_at("2026-12-23 23:30"), 6, 10, False, False,
                                 lambda b: b.date() == date(2026, 12, 24)) is not None
