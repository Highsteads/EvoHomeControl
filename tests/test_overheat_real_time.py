#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_overheat_real_time.py
# Description: The overheat rule's waits are measured by the clock, not by counting heating
#              checks: the gentle rule's 30 minutes, the standard rule's 45-minute valve-off,
#              the passive-warmth test, the rate of rise, and the monitor's six-hour alert
#              and 30-minute all-clear. Extra checks asked for by a door, a boost or a
#              settings save neither shorten them nor crowd the rate. Also: a cut never
#              raises a setting, a room below its target is not called overheating, the
#              quiet alert line says only what is true, a boost never reaches the rule, and
#              the gentle rule starts its wait again after a boost.
#              Drives the real process_room_temperature, check_overheating and
#              OverheatMonitor with no Indigo server and a clock the test moves.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import json
import os
import time
import types

import pytest

import overheat_monitor as om

ROOM_STD    = "Bedroom 2"      # the standard rule
ROOM_GENTLE = "Dining Room"    # the gentle rule, on trial
PLAN        = 20.0
START       = 1_765_000_000.0  # a fixed moment; every wait is counted from here


class Clock:
    """Stands in for the time module in heating_logic and overheat_monitor: time() gives
    the test's moment, and everything else is the real module's."""

    def __init__(self, start):
        self.now = float(start)

    def time(self):
        return self.now

    def __getattr__(self, name):
        return getattr(time, name)


class Zone:
    """The surface of a RAMSES ESP zone that heating_logic reads. No 'seen' states, so
    the reading's age cannot be told and the reading is used."""

    def __init__(self, dev_id, setpoint):
        self.id      = dev_id
        self.name    = f"Zone {dev_id}"
        self.enabled = True
        self.states  = {"temperatureInput1": "20.0", "setpointHeat": f"{setpoint:.1f}",
                        "zoneMode": "temporary override"}


@pytest.fixture
def clock(hl, monkeypatch):
    c = Clock(START)
    monkeypatch.setattr(hl, "time", c)
    monkeypatch.setattr(om, "time", c)
    return c


@pytest.fixture
def lines(monkeypatch):
    """What the overheat monitor logs, as (text, level)."""
    said = []
    monkeypatch.setattr(om, "_slog", lambda msg, level="INFO": said.append((msg, level)))
    return said


@pytest.fixture
def monitor(tmp_path, clock):
    return om.OverheatMonitor(str(tmp_path / "overheat_history.json"), run_interval_mins=5)


@pytest.fixture
def rig(hl, indigo_mod, monkeypatch, clock):
    saved = dict(indigo_mod.devices)
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda d, value=None, **k: None,
        setHvacMode=lambda *a, **k: None))
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: None)
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS", {}, raising=False)
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS_GUEST", {}, raising=False)
    monkeypatch.setattr(hl.schedules, "BOOST_TARGETS",
                        {ROOM_STD: 22.0, ROOM_GENTLE: 22.0}, raising=False)
    hl.set_override_minutes(0)
    latches = (hl._ZONE_STALE_LATCH, hl._MANUAL_ANNOUNCED, hl._WINDOW_OVERRIDE_ANNOUNCED)
    for latch in latches:
        latch.clear()
    yield
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)
    for latch in latches:
        latch.clear()


class Room:
    """One radiator zone, and the heating checks made on it at chosen moments."""

    def __init__(self, hl, indigo_mod, monitor, clock, name, dev_id, plan=PLAN):
        self.hl, self.monitor, self.clock, self.name, self.plan = hl, monitor, clock, name, plan
        self.zone = Zone(dev_id, plan)
        indigo_mod.devices[dev_id] = self.zone
        self.setpoints, self.messages = {}, {}

    def check(self, temp, minutes, **kw):
        """A heating check `minutes` after START with the room at `temp`: returns the
        setting the room was given and its message code."""
        self.clock.now = START + minutes * 60
        self.zone.states["temperatureInput1"] = f"{temp:.2f}"
        args = dict(room_name=self.name, room_schedule=[self.plan] * 24, window_devices=[],
                    ha_device_id=self.zone.id, current_hour=12, current_minute=5,
                    current_outdoor_temp=5.0, last_setpoints=self.setpoints,
                    last_messages=self.messages, log_buffer=[], changes_buffer=[],
                    overheat_monitor=self.monitor, run_interval_mins=5)
        args.update(kw)
        self.hl.process_room_temperature(**args)
        setpoint = self.setpoints.get(self.name)
        if setpoint is not None:
            self.zone.states["setpointHeat"] = f"{setpoint:.1f}"   # the controller takes it
        return setpoint, self.messages.get(self.name)


@pytest.fixture
def gentle(hl, indigo_mod, monitor, clock, rig):
    return Room(hl, indigo_mod, monitor, clock, ROOM_GENTLE, hl.DEV_DINING_ROOM_ID)


@pytest.fixture
def standard(hl, indigo_mod, monitor, clock, rig):
    return Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID)


# ---------------------------------------------------------------------------
# The gentle rule's 30 minutes (findings 5, 129 and 42)
# ---------------------------------------------------------------------------

def test_six_checks_in_ten_minutes_do_not_lower_a_trial_room(gentle):
    """A busy door asks for a check every two minutes; each used to count as five."""
    for minutes in (0, 2, 4, 6, 8, 10):
        assert gentle.check(21.8, minutes)[0] == PLAN


def test_two_checks_31_minutes_apart_lower_a_trial_room(gentle):
    assert gentle.check(21.8, 0)[0] == PLAN
    assert gentle.check(21.8, 31)[0] == PLAN - 1.0


def test_the_gentle_rule_acts_30_minutes_after_the_first_reading_over_its_line(gentle):
    """The sixth five-minute check, 25 minutes after the first, used to lower it."""
    for minutes in (0, 5, 10, 15, 20, 25):
        assert gentle.check(21.8, minutes)[0] == PLAN, minutes
    assert gentle.check(21.8, 30) == (PLAN - 1.0, 17)


def test_a_dip_under_the_line_starts_the_30_minutes_again(gentle):
    gentle.check(21.8, 0)
    gentle.check(21.2, 20)
    assert gentle.check(21.8, 31)[0] == PLAN
    assert gentle.check(21.8, 60)[0] == PLAN
    assert gentle.check(21.8, 61)[0] == PLAN - 1.0


def test_it_goes_back_at_once_near_its_target(gentle):
    gentle.check(21.8, 0)
    assert gentle.check(21.8, 30)[0] == PLAN - 1.0
    assert gentle.check(20.9, 31)[0] == PLAN - 1.0
    assert gentle.check(20.5, 32)[0] == PLAN


# ---------------------------------------------------------------------------
# The standard rule's 45-minute valve-off and the passive-warmth test (findings 5, 129)
# ---------------------------------------------------------------------------

def test_extra_checks_do_not_shorten_the_45_minute_valve_off(standard):
    cut, message = standard.check(22.0, 0)
    assert cut == PLAN - 6.0 and message == 17
    for minutes in range(1, 11):                    # ten checks in ten minutes
        assert standard.check(19.5, minutes)[0] == cut, minutes


def test_the_valve_reopens_once_45_minutes_have_passed(standard):
    cut, _ = standard.check(22.0, 0)
    assert standard.check(19.5, 44)[0] == cut
    assert standard.check(19.5, 45)[0] == PLAN


def test_extra_checks_do_not_make_a_room_passive_warmth_early(standard):
    """Message 23 ('solar or passive gain') used to follow the third check of a hold,
    even three checks within two minutes."""
    assert standard.check(22.0, 0)[1] == 17
    assert standard.check(22.0, 1)[1] == 17
    assert standard.check(22.0, 2)[1] == 17


def test_still_too_warm_15_minutes_after_the_cut_is_passive_warmth(standard):
    assert standard.check(22.0, 0)[1] == 17
    assert standard.check(22.0, 10)[1] == 17
    assert standard.check(22.0, 15)[1] == 23


def test_readings_seconds_apart_do_not_make_a_rate_of_rise(standard):
    """Three readings within a minute used to be taken as ten minutes of warming, and the
    valve was closed early."""
    assert standard.check(19.50, 0)[0] == PLAN
    assert standard.check(19.55, 0.5)[0] == PLAN
    assert standard.check(19.60, 1)[0] == PLAN


def test_a_rise_over_five_minute_checks_still_closes_the_valve_early(standard):
    assert standard.check(19.0, 0)[0] == PLAN
    cut, message = standard.check(19.4, 5)
    assert cut == PLAN - 6.0 and message == 17


# ---------------------------------------------------------------------------
# The monitor's six-hour rule and its all-clear (finding 5)
# ---------------------------------------------------------------------------

def _judge(monitor, clock, minutes, temp, target=18.0, room="Conservatory"):
    clock.now = START + minutes * 60
    hot = temp - target > 0.25
    monitor.update_room(room, hot, (temp - target) if hot else 0.0, temp, target, 8.0,
                        is_passive=False, reduced_temp=12.0 if hot else None)
    return monitor.history[room]


def test_the_six_hour_rule_waits_six_hours_from_the_first_reading(monitor, clock, lines):
    for minutes in range(0, 360, 5):                # 72 readings, the last at 5h55m
        assert not _judge(monitor, clock, minutes, 22.5)["alert_sent"], minutes
    assert _judge(monitor, clock, 360, 22.5)["alert_sent"]


def test_extra_checks_do_not_bring_the_six_hour_rule_forward(monitor, clock, lines):
    for minutes in range(0, 180, 2):                # 90 readings in three hours
        assert not _judge(monitor, clock, minutes, 22.5)["alert_sent"], minutes


def test_a_gap_with_no_readings_does_not_count_as_hours_too_warm(monitor, clock, lines):
    _judge(monitor, clock, 0, 22.5)
    room = _judge(monitor, clock, 50, 22.5)         # 50 minutes with nothing heard
    assert room["judged_secs"] == pytest.approx(2 * 5 * 60)


def test_the_all_clear_waits_30_minutes_by_the_clock(monitor, clock, lines):
    assert _judge(monitor, clock, 0, 25.0)["alert_sent"]      # 7 over: said at once
    for minutes in range(2, 31, 2):                 # fifteen normal readings in 28 minutes
        assert _judge(monitor, clock, minutes, 17.5)["alert_sent"], minutes
    assert not _judge(monitor, clock, 32, 17.5)["alert_sent"]


def test_the_status_counts_hours_by_the_clock(monitor, clock, lines):
    for minutes in range(0, 61, 2):                 # 31 readings in an hour
        _judge(monitor, clock, minutes, 22.5)
    assert "for 1.0h" in monitor.get_status_summary()


# ---------------------------------------------------------------------------
# Saved state from the counting versions (finding 5)
# ---------------------------------------------------------------------------

OLD_HISTORY = {
    ROOM_GENTLE: {"consecutive_cycles": 0, "max_overheat": 0.0, "alert_sent": False,
                  "alert_type": None, "alert_timestamp": None, "last_update": None,
                  "stable_cycles": 4, "all_clear_sent": True, "off_since_cycle": 0,
                  "temp_history": [21.6, 21.7, 21.8], "is_coasting": False,
                  "judged_cycles": 0, "gentle_active": False, "gentle_over_cycles": 5,
                  "target_dropped_at": None, "target_dropped_from": None,
                  "target_dropped_to": None},
    ROOM_STD: {"consecutive_cycles": 8, "max_overheat": 2.0, "alert_sent": False,
               "alert_type": None, "alert_timestamp": None, "last_update": None,
               "stable_cycles": 0, "all_clear_sent": True, "off_since_cycle": 8,
               "temp_history": [22.0, 22.0, 22.0], "is_coasting": False,
               "judged_cycles": 60, "target_dropped_at": None,
               "target_dropped_from": None, "target_dropped_to": None},
}


def _old_file(tmp_path):
    path = tmp_path / "overheat_history.json"
    path.write_text(json.dumps(OLD_HISTORY), encoding="utf-8")
    os.utime(path, (START - 60, START - 60))
    return str(path)


def test_old_counters_load_as_started_now(tmp_path, clock):
    m = om.OverheatMonitor(_old_file(tmp_path), run_interval_mins=5)
    gentle, standard = m.history[ROOM_GENTLE], m.history[ROOM_STD]
    assert gentle["gentle_over_since"] == START
    assert gentle["stable_since"] == START
    assert gentle["temp_history"] == []
    assert standard["off_since"] == START
    assert standard["overheat_since"] == START
    assert standard["judged_secs"] == 0.0 and standard["judged_at"] == START
    for room in (gentle, standard):
        for old in ("off_since_cycle", "gentle_over_cycles", "judged_cycles", "stable_cycles"):
            assert old not in room


def test_a_saved_count_does_not_shorten_the_wait_after_a_restart(hl, indigo_mod, rig,
                                                                 tmp_path, clock):
    """Five counted checks from before used to leave one: lowered at the first check."""
    m = om.OverheatMonitor(_old_file(tmp_path), run_interval_mins=5)
    room = Room(hl, indigo_mod, m, clock, ROOM_GENTLE, hl.DEV_DINING_ROOM_ID)
    assert room.check(21.8, 0)[0] == PLAN
    assert room.check(21.8, 25)[0] == PLAN
    assert room.check(21.8, 30)[0] == PLAN - 1.0


# ---------------------------------------------------------------------------
# Every room in a cycle is judged at the moment the cycle was due (finding 5)
# ---------------------------------------------------------------------------

def test_a_room_is_judged_at_its_cycle_start_not_when_its_turn_comes(gentle, monitor, clock):
    """A slow weather fetch or a slow room must not move a room's clock: five-minute
    cycles are then never less than five minutes apart."""
    gentle.clock.now = START + 40
    gentle.hl.process_room_temperature(
        room_name=ROOM_GENTLE, room_schedule=[PLAN] * 24, window_devices=[],
        ha_device_id=gentle.zone.id, current_hour=12, current_minute=5,
        current_outdoor_temp=5.0, last_setpoints={}, last_messages={}, log_buffer=[],
        changes_buffer=[], overheat_monitor=monitor, run_interval_mins=5,
        cycle_epoch=START)
    assert monitor.history[ROOM_GENTLE]["gentle_over_since"] is None   # 20.0: not over
    gentle.zone.states["temperatureInput1"] = "21.8"
    gentle.hl.process_room_temperature(
        room_name=ROOM_GENTLE, room_schedule=[PLAN] * 24, window_devices=[],
        ha_device_id=gentle.zone.id, current_hour=12, current_minute=5,
        current_outdoor_temp=5.0, last_setpoints={}, last_messages={}, log_buffer=[],
        changes_buffer=[], overheat_monitor=monitor, run_interval_mins=5,
        cycle_epoch=START + 300)
    assert monitor.history[ROOM_GENTLE]["gentle_over_since"] == START + 300


def _bare_plugin(plugin_mod):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"last_heating_cycle": 0.0, "cycle_requests": 0, "cycle_requests_served": 0}
    for name in ("_check_summer_force_expiry", "_check_en_suite_morning",
                 "_check_en_suite_drying", "_check_timed_boost_expiry"):
        setattr(p, name, lambda: None)
    p._maybe_check_timetable = lambda now: None
    return p


def test_the_tick_records_when_the_cycle_was_due(plugin_mod):
    p = _bare_plugin(plugin_mod)
    seen = []
    p._run_heating_cycle = lambda: seen.append(p.store.get("cycle_started"))
    p._tick(10000.0)
    assert seen == [10000.0]


class _AnySchedules:
    """Stands in for schedules, which another test file replaces with a bare stub."""

    def __getattr__(self, name):
        return {}


def test_every_room_is_given_the_cycle_start(plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "schedules", _AnySchedules())
    p = _bare_plugin(plugin_mod)
    p.store.update(is_guest_2=False, is_guest_3=False, is_away=False, is_boost=False,
                   is_both_out=False, last_setpoints={}, last_messages={}, log_buffer=[],
                   changes_buffer=[], timed_boost_active=False, cycle_started=12345.0)
    p.overheat = None
    p._event_log_dump_enabled = lambda: False
    p._en_suite_overheat_target = lambda: None
    p._note_en_suite_morning_cancelled = lambda was_active: None
    given = []
    p._safe_process_room = lambda **kw: given.append(kw.get("cycle_epoch"))
    p._process_all_rooms(12, 5, 0.0, 5.0, 5)
    assert given == [12345.0] * 12


# ---------------------------------------------------------------------------
# A cut never raises a setting (finding 43)
# ---------------------------------------------------------------------------

def test_a_cut_never_raises_a_low_target(hl, indigo_mod, monitor, clock, rig):
    """A plan of 12 less a 2-degree offset is a target of 10; the cut used to give 12."""
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    setpoint, message = room.check(18.0, 0, temp_offset=-2.0)
    assert setpoint == 10.0
    assert message not in (17, 23)


def test_a_low_target_still_gets_the_mild_weather_cut_off(hl, indigo_mod, monitor, clock, rig):
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    assert room.check(18.0, 0, temp_offset=-2.0, current_outdoor_temp=15.0) == (8.0, 7)


def test_the_gentle_rule_never_holds_a_target_of_12(hl, indigo_mod, monitor, clock, rig):
    room = Room(hl, indigo_mod, monitor, clock, ROOM_GENTLE, hl.DEV_DINING_ROOM_ID, plan=12.0)
    for minutes in (0, 5, 10, 15, 20, 25, 30):
        room.check(18.0, minutes, current_outdoor_temp=15.0)
    assert room.check(18.0, 35, current_outdoor_temp=15.0) == (8.0, 7)


def test_the_excluded_room_is_never_cut_above_its_target(hl, monitor):
    assert hl.check_overheating(18.0, 10.0, "Bedroom 3", monitor) == (False, 10.0, 0.0)
    assert hl.check_overheating(18.0, 20.0, "Bedroom 3", monitor)[:2] == (False, 20.0)
    assert hl.check_overheating(21.0, 20.0, "Bedroom 3", monitor)[:2] == (True, 14.0)


# ---------------------------------------------------------------------------
# A room over a target of 12 has nothing lower to set, and is still over target
# (audit of batch A2, L1)
# ---------------------------------------------------------------------------

class _Spy:
    """Records what process_room_temperature tells the monitor, and passes it on."""

    def __init__(self, monitor, monkeypatch):
        self.calls = []
        real = monitor.update_room

        def update_room(**kw):
            self.calls.append(kw)
            return real(**kw)
        monkeypatch.setattr(monitor, "update_room", update_room)


def _said(hl, monkeypatch):
    lines = []
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: lines.append(msg))
    return lines


def test_a_room_5_degrees_over_a_target_of_12_is_over_target_and_kept_at_12(
        hl, indigo_mod, monitor, clock, rig, monkeypatch):
    """Finding 43's fix holds nothing at 12 (right), but it also stopped calling the room
    over target: the log said 'Heating ... (valve opened)' and the monitor never saw it."""
    spy   = _Spy(monitor, monkeypatch)
    lines = _said(hl, monkeypatch)
    room  = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    setpoint, message = room.check(17.0, 0, force_log_override=True)
    assert setpoint == 12.0
    told = spy.calls[-1]
    assert told["is_overheating"] is True
    assert told["overheat_amount"] == pytest.approx(5.0)
    assert told["target_temp"] == 12.0
    assert monitor.get_overheating_rooms() == [ROOM_STD]
    line = [text for text in lines if text.startswith(ROOM_STD)][-1]
    assert "Heating" not in line and "valve opened" not in line
    assert "Above target" in line and "nothing lower" in line and "+5.0" in line


def test_it_stays_at_12_and_the_monitor_keeps_counting(hl, indigo_mod, monitor, clock, rig):
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    for minutes in range(0, 125, 5):
        assert room.check(17.0, minutes) == (12.0, 16), minutes
    assert monitor.history[ROOM_STD]["consecutive_cycles"] == 25


def test_a_target_under_12_is_still_not_raised_to_12_and_is_over_target(
        hl, indigo_mod, monitor, clock, rig, monkeypatch):
    spy  = _Spy(monitor, monkeypatch)
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    assert room.check(18.0, 0, temp_offset=-2.0) == (10.0, 16)
    assert spy.calls[-1]["is_overheating"] is True
    assert spy.calls[-1]["overheat_amount"] == pytest.approx(8.0)


def test_away_still_applies_to_a_room_over_12(hl, indigo_mod, monitor, clock, rig):
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    assert room.check(17.0, 0, is_away=True) == (hl.AWAY_TEMP, 8)


def test_a_room_only_just_over_12_is_not_called_over_target(hl, indigo_mod, monitor, clock, rig):
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    assert room.check(12.2, 0)[1] != 16
    assert monitor.get_overheating_rooms() == []


def test_when_the_plan_rises_the_room_gets_it_with_no_hold(hl, indigo_mod, monitor, clock, rig):
    """The monitor counted the room while it was over 12, but nothing was held, so the
    overheat rule must not treat that as a hold to carry on when the plan steps up."""
    room = Room(hl, indigo_mod, monitor, clock, ROOM_STD, hl.DEV_BEDROOM_2_ID, plan=12.0)
    for minutes in (0, 5, 10):
        room.check(17.5, minutes)               # steady, so the coast tier stays out of it
    assert monitor.history[ROOM_STD]["consecutive_cycles"] == 3
    room.plan = 18.0
    assert room.check(17.5, 15) == (18.0, 11)


def test_a_trial_room_over_12_is_over_target_with_nothing_held(
        hl, indigo_mod, monitor, clock, rig, monkeypatch):
    spy  = _Spy(monitor, monkeypatch)
    room = Room(hl, indigo_mod, monitor, clock, ROOM_GENTLE, hl.DEV_DINING_ROOM_ID, plan=12.0)
    assert room.check(14.0, 0) == (12.0, 16)
    assert spy.calls[-1]["is_overheating"] is True
    assert room.check(13.0, 5)[1] != 16, "inside the trial rule's 1.5 degrees"


def test_bedroom_3_over_12_is_labelled_honestly_and_never_counted(
        hl, indigo_mod, monitor, clock, rig, monkeypatch):
    """Bedroom 3 is left out of the overheat rule and its monitor (servers warm it)."""
    lines = _said(hl, monkeypatch)
    room  = Room(hl, indigo_mod, monitor, clock, "Bedroom 3", hl.DEV_BEDROOM_3_ID, plan=12.0)
    assert room.check(17.6, 0, force_log_override=True) == (12.0, 16)
    assert monitor.get_overheating_rooms() == []
    line = [text for text in lines if text.startswith("Bedroom 3")][-1]
    assert "Heating" not in line and "Above target" in line


def test_the_reason_line_for_a_room_over_12(hl):
    assert hl.get_reason_line(16, 12.0, 5.6).strip() == (
        "Set to 12degC - 5.6degC above target, nothing lower to set")


# ---------------------------------------------------------------------------
# A room turned down below its target is not called overheating (finding 40)
# ---------------------------------------------------------------------------

def test_the_reason_line_says_a_room_below_target_is_still_warming(hl):
    text = hl.get_reason_line(17, 14.0, -0.4)
    assert "+-" not in text and "Overheat" not in text
    assert "0.4degC below target" in text
    assert hl.get_reason_line(17, 14.0, 0.6).strip() == (
        "Reduced to 14degC - Overheat +0.6degC above target")


def test_the_log_line_says_a_room_below_target_is_still_warming(hl):
    line = hl.get_log_message(17, ROOM_STD, 20.0, 14.0, 19.6, 20.0, -0.4)
    assert "Overheat" not in line and "-0.4" in line


def test_a_room_coasting_below_target_never_gets_the_passive_warmth_message(standard):
    messages = [standard.check(t, m)[1] for t, m in
                ((19.3, 0), (19.4, 5), (19.45, 10), (19.5, 15), (19.55, 20), (19.6, 25))]
    assert 23 not in messages
    assert messages[-1] == 17


def test_only_a_room_above_its_target_is_listed_as_overheating(monitor, clock, lines):
    monitor.update_room("Bedroom 1", True, -0.4, 19.6, 20.0, 5.0, reduced_temp=14.0)
    monitor.update_room("Bedroom 2", True, 0.6, 20.6, 20.0, 5.0, reduced_temp=14.0)
    assert monitor.get_overheating_rooms() == ["Bedroom 2"]
    summary = monitor.get_status_summary()
    assert "Bedroom 1" in summary and "Turned down early" in summary


# ---------------------------------------------------------------------------
# After a boost a trial room waits the full 30 minutes again (finding 41)
# ---------------------------------------------------------------------------

def test_after_a_boost_a_trial_room_waits_the_full_30_minutes_again(gentle):
    gentle.check(21.8, 0)
    assert gentle.check(21.8, 30)[0] == PLAN - 1.0           # in a gentle hold
    boost = dict(timed_boost_active=True, timed_boost_rooms={ROOM_GENTLE})
    assert gentle.check(21.8, 35, **boost) == (22.0, 12)
    assert gentle.check(22.3, 90, **boost) == (22.0, 12)
    assert gentle.check(22.3, 95)[0] == PLAN                  # boost over: no hold yet
    assert gentle.check(22.3, 120)[0] == PLAN
    assert gentle.check(22.3, 125)[0] == PLAN - 1.0


def test_a_part_of_the_30_minutes_before_a_boost_does_not_carry_over(gentle):
    gentle.check(21.8, 0)
    gentle.check(21.8, 20)
    boost = dict(timed_boost_active=True, timed_boost_rooms={ROOM_GENTLE})
    assert gentle.check(21.8, 25, **boost) == (22.0, 12)
    assert gentle.check(21.8, 30)[0] == PLAN
    assert gentle.check(21.8, 55)[0] == PLAN
    assert gentle.check(21.8, 60)[0] == PLAN - 1.0


def test_a_boost_never_consults_the_overheat_rule(gentle, hl, monkeypatch):
    """Finding 133: the boost branch inside check_overheating could not be reached."""
    def refuse(*a, **k):
        raise AssertionError("check_overheating ran during a boost")
    monkeypatch.setattr(hl, "check_overheating", refuse)
    boost = dict(timed_boost_active=True, timed_boost_rooms={ROOM_GENTLE})
    assert gentle.check(23.4, 0, **boost) == (22.0, 12)
    assert gentle.check(23.4, 5, is_boost=True) == (22.0, 12)      # the Boost variable


# ---------------------------------------------------------------------------
# The line logged instead of an alert says only what is true (finding 44)
# ---------------------------------------------------------------------------

def test_a_room_six_degrees_over_is_a_warning_that_names_the_valve(monitor, clock, lines):
    _judge(monitor, clock, 0, 25.0)
    text, level = lines[-1]
    assert level == "WARNING"
    assert "7 degrees over its target" in text
    assert "check the valve" in text and "cooling" not in text


def test_a_falling_room_too_warm_for_six_hours_is_said_quietly(monitor, clock, lines):
    temp = 23.0
    for minutes in range(0, 361, 5):
        temp -= 0.001
        _judge(monitor, clock, minutes, temp)
    text, level = lines[-1]
    assert level == "INFO"
    assert "over its target" in text
    assert "check the valve" not in text and "cooling" not in text


def test_a_rising_room_too_warm_for_six_hours_names_the_valve(monitor, clock, lines):
    temp = 22.5
    for minutes in range(0, 361, 5):
        temp += 0.001
        _judge(monitor, clock, minutes, temp)
    text, _level = lines[-1]
    assert "check the valve" in text


def test_the_line_quotes_the_amount_over_the_earlier_target_in_the_hold_off(monitor, clock,
                                                                            lines):
    _judge(monitor, clock, 0, 21.0, target=21.0)
    _judge(monitor, clock, 5, 27.5, target=15.0)    # set-back to 15, room at 27.5
    text, level = lines[-1]
    assert "6.5 degrees over the 21 it had before its target came down" in text
    assert level == "WARNING"
