#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_1_35_9_en_suite_away_and_quiet_stale.py
# Description: 1.35.9, CliveS's answers 2 and 3 to the heating deep review (08-12-2026).
#              (2) Under Away the En Suite is 16 whatever the weather, every other room
#              keeps 14, or 16 below 3 degrees outside, and a day above 14 outside still
#              sets 8. (3) A stale zone temperature is logged as INFO while the zone's
#              valve is still heard, and as WARNING when the valve is quiet too or cannot
#              be checked, including when it goes quiet after the INFO. What the heating
#              does with a stale reading is the same either way.
#              Drives the real process_room_temperature with no Indigo server.
# Author:      CliveS & Claude Opus 5.5
# Date:        10-12-2026 09:10 UK
# Version:     1.0

import os
import time
import types
import xml.etree.ElementTree as ET
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"


def _london(epoch):
    """A RAMSES ESP style local time: house time, no offset."""
    return datetime.fromtimestamp(epoch, LONDON).strftime(STAMP)


def _minutes_ago(minutes):
    return _london(time.time() - minutes * 60)


class Zone:
    """The surface of a RAMSES ESP zone that heating_logic reads."""

    def __init__(self, dev_id, **states):
        self.id      = dev_id
        self.name    = f"Zone {dev_id}"
        self.enabled = True
        self.states  = dict(states)


@pytest.fixture
def rig(hl, indigo_mod, monkeypatch):
    saved = dict(indigo_mod.devices)
    sent, lines = [], []
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda d, value=None, **k: sent.append(value),
        setHvacMode=lambda *a, **k: None))
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: lines.append((msg, level)))
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS", {}, raising=False)
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS_GUEST", {}, raising=False)
    monkeypatch.setattr(hl.schedules, "BOOST_TARGETS", {}, raising=False)
    hl.set_override_minutes(0)
    latches = (hl._ZONE_STALE_LATCH, hl._MANUAL_ANNOUNCED, hl._WINDOW_OVERRIDE_ANNOUNCED)
    for latch in latches:
        latch.clear()
    yield types.SimpleNamespace(sent=sent, lines=lines)
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)
    for latch in latches:
        latch.clear()


def _zone(hl, indigo_mod, dev_id, temp="15.0", seen_minutes_ago=2, **states):
    base = {"temperatureInput1": temp, "setpointHeat": "18.0",
            "zoneMode": "temporary override",
            "temperatureSeenEpoch": int(time.time() - seen_minutes_ago * 60)}
    base.update(states)
    zone = Zone(dev_id, **base)
    indigo_mod.devices[zone.id] = zone
    return zone


def _run(hl, zone, room, plan=18.0, outdoor=5.0, **kw):
    messages = {}
    hl.process_room_temperature(
        room_name=room, room_schedule=[plan] * 24, window_devices=kw.pop("windows", []),
        ha_device_id=zone.id, current_hour=12, current_minute=5,
        current_outdoor_temp=outdoor, last_setpoints={}, last_messages=messages,
        log_buffer=[], changes_buffer=[], overheat_monitor=None, **kw)
    return messages.get(room)


# ===========================================================================
# (2) The En Suite under Away
# ===========================================================================

def _en_suite(hl, indigo_mod, **states):
    return _zone(hl, indigo_mod, hl.DEV_EN_SUITE_ID, **states)


@pytest.mark.parametrize("outdoor", [10.0, 5.0, 3.0, 2.99, 0.0, -5.0, None, 14.0])
def test_the_en_suite_is_sixteen_under_away_whatever_the_weather(rig, hl, indigo_mod, outdoor):
    """16 written out: the figure CliveS asked for. 14.0 outside is not above the
    mild-day trigger, so it still gets 16."""
    zone = _en_suite(hl, indigo_mod)
    msg = _run(hl, zone, "En Suite", outdoor=outdoor, is_away=True)
    assert rig.sent == [16.0]
    assert msg == 8


def test_a_mild_day_still_takes_the_en_suite_to_eight_under_away(rig, hl, indigo_mod):
    zone = _en_suite(hl, indigo_mod)
    msg = _run(hl, zone, "En Suite", outdoor=14.5, is_away=True)
    assert rig.sent == [8.0]
    assert msg == 7


@pytest.mark.parametrize("outdoor, expected, message", [
    (10.0, 14.0, 8), (3.0, 14.0, 8), (2.9, 16.0, 15), (None, 14.0, 8), (14.5, 8.0, 7)])
def test_every_other_room_keeps_its_away_figures(rig, hl, indigo_mod, outdoor, expected,
                                                message):
    zone = _zone(hl, indigo_mod, hl.DEV_BEDROOM_2_ID)
    msg = _run(hl, zone, "Bedroom 2", outdoor=outdoor, is_away=True)
    assert rig.sent == [expected]
    assert msg == message


def test_both_out_does_not_take_four_off_the_en_suite_away(rig, hl, indigo_mod):
    zone = _en_suite(hl, indigo_mod)
    msg = _run(hl, zone, "En Suite", is_away=True, is_both_out=True)
    assert rig.sent == [16.0]
    assert msg == 8


def test_both_out_without_away_still_gives_the_en_suite_its_plan_less_four(rig, hl,
                                                                         indigo_mod):
    zone = _en_suite(hl, indigo_mod)
    msg = _run(hl, zone, "En Suite", plan=22.0, is_both_out=True)
    assert rig.sent == [18.0]
    assert msg == 13


def test_an_open_window_still_takes_the_en_suite_to_eight_under_away(rig, hl, indigo_mod):
    zone = _en_suite(hl, indigo_mod)
    indigo_mod.devices[hl.DEV_EN_SUITE_WINDOW_ID] = types.SimpleNamespace(
        id=hl.DEV_EN_SUITE_WINDOW_ID, name="window", enabled=True,
        states={"contact": False, "onOffState": False, "lastSeen": _minutes_ago(1)})
    _run(hl, zone, "En Suite", is_away=True, windows=[hl.DEV_EN_SUITE_WINDOW_ID])
    assert rig.sent == [hl.RADIATORS_OFF_TEMP]


def test_the_overheat_rule_still_turns_the_en_suite_down_under_away(rig, hl, indigo_mod):
    zone = _en_suite(hl, indigo_mod, temp="25.0")
    msg = _run(hl, zone, "En Suite", is_away=True)
    assert msg == 17
    assert len(rig.sent) == 1 and rig.sent[0] < 16.0


def test_a_hand_change_inside_its_hour_is_left_alone_under_away(rig, hl, indigo_mod):
    now = time.time()
    zone = _en_suite(hl, indigo_mod, setpointHeat="21.0", zoneMode="permanent override",
                     setpointSource="manual", setpointChangedAt=_london(now - 20 * 60),
                     setpointChangedAtEpoch=int(now - 20 * 60))
    _run(hl, zone, "En Suite", is_away=True)
    assert rig.sent == []


def test_the_morning_and_drying_run_give_way_to_sixteen_under_away(rig, hl, indigo_mod):
    for store in ({"en_suite_morning_active": True},
                  {"en_suite_drying_active": True, "en_suite_drying_temp": 25.0}):
        rig.sent.clear()
        zone = _en_suite(hl, indigo_mod)
        indigo_mod.devices[hl.DEV_EN_SUITE_WINDOW_ID] = types.SimpleNamespace(
            id=hl.DEV_EN_SUITE_WINDOW_ID, name="window", enabled=True,
            states={"contact": True, "onOffState": True, "lastSeen": _minutes_ago(1)})
        hl.process_room_temperature(
            room_name="En Suite", room_schedule=[18.0] * 24,
            window_devices=[hl.DEV_EN_SUITE_WINDOW_ID],
            special_rules=lambda *a, store=store, **k: hl.en_suite_special_rules(
                *a, store=store, **k),
            ha_device_id=zone.id, current_hour=7, current_minute=5,
            current_outdoor_temp=5.0, last_setpoints={}, last_messages={},
            log_buffer=[], changes_buffer=[], overheat_monitor=None, is_away=True,
            overheat_target_override=22.0)
        assert rig.sent == [16.0], store


def test_the_log_line_names_the_en_suite_away_figure(hl):
    line = hl.get_log_message(8, "En Suite", 18.0, 16.0, 15.0, 18.0)
    assert "En Suite 16degC" in line
    other = hl.get_log_message(8, "Bedroom 2", 18.0, 14.0, 15.0, 18.0)
    assert "En Suite" not in other.split("Bedroom 2", 1)[1]
    assert "Away mode active" in other


def test_the_away_option_names_the_en_suite_figure(hl):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "EvoHomeControl.indigoPlugin", "Contents", "Server Plugin",
                        "Actions.xml")
    root = ET.parse(path).getroot()
    option = root.find(".//Action[@id='setAwayMode']//Field[@id='awayActive']"
                       "/List/Option[@value='true']")
    assert "En Suite always 16" in option.text


# ===========================================================================
# (3) A stale zone: INFO while its valve is heard, WARNING otherwise
# ===========================================================================

ROOM = "Bedroom 2"


def _stale(hl, indigo_mod, temp="25.0", **valve):
    return _zone(hl, indigo_mod, hl.DEV_BEDROOM_2_ID, temp=temp, seen_minutes_ago=180,
                 setpointHeat="20.0", **valve)


def _levels(rig):
    return [level for msg, level in rig.lines if "no temperature has been reported" in msg]


def _said(rig):
    return [(msg, level) for msg, level in rig.lines
            if "no temperature has been reported" in msg]


def test_a_stale_zone_whose_valve_is_heard_logs_info_once(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="answering", trvLastSeen=_minutes_ago(5))
    for _ in range(3):
        _run(hl, zone, ROOM, plan=20.0)
    said = _said(rig)
    assert len(said) == 1
    msg, level = said[0]
    assert level == "INFO"
    assert "valve is still being heard" in msg
    assert not [m for m, lv in rig.lines if lv == "WARNING"]


def test_the_heating_does_the_same_whether_the_valve_is_heard_or_not(rig, hl, indigo_mod):
    """No control change: a hot stale reading gives the plan, not an overheat cut, with
    the valve heard, quiet or unknown."""
    for valve in ({"trvStatus": "answering", "trvLastSeen": _minutes_ago(5)},
                  {"trvStatus": "answering", "trvLastSeen": _minutes_ago(120)},
                  {}):
        rig.sent.clear()
        hl._ZONE_STALE_LATCH.clear()
        zone = _stale(hl, indigo_mod, **valve)
        msg = _run(hl, zone, ROOM, plan=20.0)
        assert rig.sent == [20.0], valve
        assert msg != 17, valve


@pytest.mark.parametrize("valve", [
    {"trvStatus": "answering", "trvLastSeen": None},
    {"trvStatus": "answering", "trvLastSeen": "minutes_ago:46"},
    {"trvStatus": "silent", "trvLastSeen": "minutes_ago:5"},
    {"trvStatus": "answering", "trvLastSeen": "not a time"},
    {"trvStatus": "answering", "trvLastSeen": "minutes_ago:-30"},
    {},
], ids=["no-last-seen", "heard-46-min-ago", "called-silent", "unreadable", "future", "old-ramses"])
def test_a_stale_zone_warns_when_its_valve_is_quiet_or_unknown(rig, hl, indigo_mod, valve):
    states = {}
    for key, value in valve.items():
        if isinstance(value, str) and value.startswith("minutes_ago:"):
            value = _minutes_ago(float(value.split(":", 1)[1]))
        if value is not None:
            states[key] = value
    zone = _stale(hl, indigo_mod, **states)
    _run(hl, zone, ROOM, plan=20.0)
    assert _levels(rig) == ["WARNING"]


def test_a_valve_heard_45_minutes_ago_still_counts(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="unknown", trvLastSeen=_minutes_ago(44.5))
    _run(hl, zone, ROOM, plan=20.0)
    assert _levels(rig) == ["INFO"]


def test_a_valve_that_goes_quiet_after_the_info_still_warns(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="answering", trvLastSeen=_minutes_ago(5))
    _run(hl, zone, ROOM, plan=20.0)
    zone.states["trvLastSeen"] = _minutes_ago(90)
    _run(hl, zone, ROOM, plan=20.0)
    _run(hl, zone, ROOM, plan=20.0)
    said = _said(rig)
    assert [lv for _, lv in said] == ["INFO", "WARNING"]
    assert "its valve has now gone quiet too" in said[1][0]


def test_a_valve_called_silent_after_the_info_still_warns(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="answering", trvLastSeen=_minutes_ago(5))
    _run(hl, zone, ROOM, plan=20.0)
    zone.states["trvStatus"] = "silent"
    _run(hl, zone, ROOM, plan=20.0)
    assert _levels(rig) == ["INFO", "WARNING"]


def test_a_valve_that_can_no_longer_be_checked_after_the_info_warns(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="answering", trvLastSeen=_minutes_ago(5))
    _run(hl, zone, ROOM, plan=20.0)
    zone.states["trvLastSeen"] = ""
    _run(hl, zone, ROOM, plan=20.0)
    said = _said(rig)
    assert [lv for _, lv in said] == ["INFO", "WARNING"]
    assert "can no longer be told" in said[1][0]


def test_a_warning_is_not_followed_by_info_when_the_valve_is_heard_again(rig, hl,
                                                                        indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="answering", trvLastSeen=_minutes_ago(90))
    _run(hl, zone, ROOM, plan=20.0)
    zone.states["trvLastSeen"] = _minutes_ago(1)
    _run(hl, zone, ROOM, plan=20.0)
    assert _levels(rig) == ["WARNING"]


def test_the_zone_reporting_again_after_the_info_is_said(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, temp="19.0", trvStatus="answering",
                  trvLastSeen=_minutes_ago(5))
    _run(hl, zone, ROOM, plan=20.0)
    zone.states["temperatureSeenEpoch"] = int(time.time() - 60)
    _run(hl, zone, ROOM, plan=20.0)
    _run(hl, zone, ROOM, plan=20.0)
    back = [msg for msg, _ in rig.lines if "reporting again" in msg]
    assert len(back) == 1
    assert hl._ZONE_STALE_LATCH.get(ROOM) is None


def test_a_missing_reading_still_warns_whatever_the_valve(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, temp="", trvStatus="answering",
                  trvLastSeen=_minutes_ago(1))
    _run(hl, zone, ROOM, plan=20.0)
    assert [lv for m, lv in rig.lines if "gives no temperature reading" in m] == ["WARNING"]


def test_every_line_is_plain_ascii(rig, hl, indigo_mod):
    zone = _stale(hl, indigo_mod, trvStatus="answering", trvLastSeen=_minutes_ago(5))
    _run(hl, zone, ROOM, plan=20.0)
    zone.states["trvStatus"] = "silent"
    _run(hl, zone, ROOM, plan=20.0)
    assert rig.lines and all(m.isascii() for m, _ in rig.lines)
