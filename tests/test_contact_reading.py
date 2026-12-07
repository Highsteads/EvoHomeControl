#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_contact_reading.py
# Description: Every window and door contact is read through one reader that answers
#              open, shut or unknown. A sensor that is missing, disabled, offline or has
#              not reported for more than 13 hours is unknown: never open, so it cannot
#              park a room at 8 degrees for ever, and never a positive shut, so it cannot
#              drive the Conservatory's shut-door rule. The En Suite floor stays off while
#              its window cannot be read. No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import time
import types
from datetime import datetime, timezone
from unittest import mock
from zoneinfo import ZoneInfo

import pytest

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"
PLAN   = 20.0


def _london_ago(hours):
    """zigbee2mqtt's lastSeen as the bridge writes it: house time, no offset."""
    return datetime.fromtimestamp(time.time() - hours * 3600, LONDON).strftime(STAMP)


class Dev:
    """The surface of an Indigo device that the readers touch."""

    def __init__(self, dev_id=1, enabled=True, **states):
        self.id       = dev_id
        self.name     = f"Device {dev_id}"
        self.enabled  = enabled
        self.pluginId = "example.zigbee.bridge"
        self.states   = dict(states)


@pytest.fixture
def devices(indigo_mod):
    saved = dict(indigo_mod.devices)
    yield indigo_mod.devices
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)


SENSOR = 4242


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("contact,expected", [
    (True, "shut"), (False, "open"), ("true", "shut"), ("false", "open"), ("1", "shut")])
def test_a_contact_reads_open_or_shut(hl, devices, contact, expected):
    devices[SENSOR] = Dev(contact=contact, availability="online")
    assert hl.contact_reading(SENSOR) == (expected, None)


@pytest.mark.parametrize("ui,expected", [("open", "open"), ("closed", "shut")])
def test_a_sensor_without_a_contact_state_is_read_from_its_display_state(hl, devices, ui,
                                                                          expected):
    devices[SENSOR] = Dev(**{"onOffState.ui": ui})
    assert hl.contact_reading(SENSOR)[0] == expected


@pytest.mark.parametrize("make,why", [
    (lambda: None,                                         "is missing from Indigo"),
    (lambda: Dev(enabled=False, contact=False),            "is disabled"),
    (lambda: Dev(contact=False, availability="offline"),   "is offline"),
    (lambda: Dev(contact=False, online=False),             "is offline"),
    (lambda: Dev(availability="online"),                   "has never said whether it is open"),
    (lambda: Dev(contact="ajar"),                          "gives a reading the heating does "
                                                           "not recognise"),
], ids=["missing", "disabled", "offline", "online-false", "never-reported", "unrecognised"])
def test_a_reading_that_cannot_be_trusted_is_unknown(hl, devices, make, why):
    dev = make()
    if dev is not None:
        devices[SENSOR] = dev
    assert hl.contact_reading(SENSOR) == ("unknown", why)


def test_a_sensor_silent_for_more_than_13_hours_is_unknown(hl, devices):
    devices[SENSOR] = Dev(contact=False, lastSeen=_london_ago(14))
    assert hl.contact_reading(SENSOR) == ("unknown", "has not reported for 14 hours")


def test_a_sensor_heard_from_inside_13_hours_is_read(hl, devices):
    """The slowest sensors here, the Tuya SNTZ007s, check in about every 4 hours 8 minutes
    when nothing moves. Twelve hours of quiet is three of those and is still a reading."""
    devices[SENSOR] = Dev(contact=False, lastSeen=_london_ago(12))
    assert hl.contact_reading(SENSOR) == ("open", None)


def test_the_silence_limit_allows_three_missed_sntz007_check_ins(hl):
    """Six hours, the first choice, called a healthy SNTZ007 silent after one missed
    check-in (audit of batch A1, 07-12-2026)."""
    assert hl.CONTACT_SILENT_HOURS >= 3 * (4 + 8 / 60)


def test_days_of_silence_are_said_in_days(hl, devices):
    devices[SENSOR] = Dev(contact=False, lastSeen=_london_ago(72))
    assert hl.contact_reading(SENSOR) == ("unknown", "has not reported for 3 days")


@pytest.mark.parametrize("seen,now,expected", [
    # Spring: 00:30 GMT to 14:00 BST is twelve and a half real hours, not thirteen and a half.
    ("2026-03-29 00:30:00", datetime(2026, 3, 29, 13, 0, tzinfo=timezone.utc), "open"),
    # Autumn: 01:30 happens twice; the later one is 12 h 50 m before 14:20 GMT.
    ("2026-10-25 01:30:00", datetime(2026, 10, 25, 14, 20, tzinfo=timezone.utc), "open"),
    # ...and 13 h 10 m before 14:40 GMT, which is past the limit.
    ("2026-10-25 01:30:00", datetime(2026, 10, 25, 14, 40, tzinfo=timezone.utc), "unknown"),
], ids=["spring", "autumn-inside", "autumn-past"])
def test_silence_is_counted_in_real_hours_across_the_clock_change(hl, devices, seen, now,
                                                                  expected):
    devices[SENSOR] = Dev(contact=False, lastSeen=seen)
    assert hl.contact_reading(SENSOR, now=now)[0] == expected


def test_a_stopped_owner_counts_only_when_asked(hl, devices, indigo_mod, monkeypatch):
    devices[SENSOR] = Dev(contact=True, availability="online")
    monkeypatch.setattr(indigo_mod.server, "getPlugin", lambda pid: types.SimpleNamespace(
        isInstalled=lambda: True, isRunning=lambda: False, isEnabled=lambda: True),
        raising=False)
    assert hl.contact_reading(SENSOR) == ("shut", None)
    assert hl.contact_reading(SENSOR, check_owner=True) == (
        "unknown", "belongs to a plugin that is stopped")


def test_the_reader_never_raises(hl, devices):
    class Broken(Dev):
        @property
        def states(self):
            raise RuntimeError("no states")

        @states.setter
        def states(self, value):
            pass
    devices[SENSOR] = Broken()
    assert hl.contact_reading(SENSOR) == ("unknown", "could not be read")


# ---------------------------------------------------------------------------
# The rooms
# ---------------------------------------------------------------------------
class Zone(Dev):
    pass


@pytest.fixture
def rooms(hl, indigo_mod, devices, monkeypatch):
    sent, lines = [], []
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda d, value=None, **k: sent.append((d.id, value)),
        setHvacMode=lambda *a, **k: None))
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: lines.append((msg, level)))
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS", {}, raising=False)
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS_GUEST", {}, raising=False)
    monkeypatch.setattr(hl.schedules, "BOOST_TARGETS", {"Conservatory": 22.0}, raising=False)
    hl.set_override_minutes(0)
    latches = (hl._ZONE_STALE_LATCH, hl._MANUAL_ANNOUNCED, hl._WINDOW_OVERRIDE_ANNOUNCED,
               hl._CONTACT_UNKNOWN_ANNOUNCED)
    for latch in latches:
        latch.clear()
    yield types.SimpleNamespace(sent=sent, lines=lines)
    for latch in latches:
        latch.clear()


def _zone(hl, devices, dev_id, temp="19.0"):
    zone = Zone(dev_id, temperatureInput1=temp, setpointHeat="15.0",
                zoneMode="temporary override",
                temperatureSeenEpoch=int(time.time() - 60))
    devices[dev_id] = zone
    return zone


def _bedroom(hl, last=None, **kw):
    hl.process_room_temperature(
        room_name="Bedroom 2", room_schedule=[PLAN] * 24,
        window_devices=[hl.DEV_BEDROOM_2_WINDOW_ID], ha_device_id=hl.DEV_BEDROOM_2_ID,
        current_hour=12, current_minute=5, current_outdoor_temp=5.0, last_setpoints={},
        last_messages=last if last is not None else {}, log_buffer=[], changes_buffer=[],
        overheat_monitor=None, **kw)


def _conservatory(hl, **kw):
    hl.process_room_temperature(
        room_name="Conservatory", room_schedule=[PLAN] * 24,
        window_devices=[hl.DEV_GARDEN_WINDOW_L_ID, hl.DEV_GARDEN_WINDOW_R_ID],
        door_devices=[hl.DEV_GARDEN_DOOR_ID], special_rules=hl.conservatory_special_rules,
        ha_device_id=hl.DEV_CONSERVATORY_ID, current_hour=12, current_minute=5,
        current_outdoor_temp=5.0, last_setpoints={}, last_messages={}, log_buffer=[],
        changes_buffer=[], overheat_monitor=None, **kw)


def _shut_garden(hl, devices):
    for dev_id in (hl.DEV_GARDEN_WINDOW_L_ID, hl.DEV_GARDEN_WINDOW_R_ID, hl.DEV_GARDEN_DOOR_ID):
        devices[dev_id] = Dev(dev_id, contact=True, availability="online")


def test_an_open_window_still_turns_the_radiator_off(hl, devices, rooms):
    _zone(hl, devices, hl.DEV_BEDROOM_2_ID)
    devices[hl.DEV_BEDROOM_2_WINDOW_ID] = Dev(contact=False, lastSeen=_london_ago(1))
    _bedroom(hl)
    assert rooms.sent == [(hl.DEV_BEDROOM_2_ID, hl.RADIATORS_OFF_TEMP)]


def test_a_window_sensor_gone_silent_no_longer_parks_the_room_at_eight(hl, devices, rooms):
    """Findings 7 and 116: the last reading of a dead sensor was trusted for ever."""
    _zone(hl, devices, hl.DEV_BEDROOM_2_ID)
    devices[hl.DEV_BEDROOM_2_WINDOW_ID] = Dev(contact=False, lastSeen=_london_ago(14))
    _bedroom(hl)
    assert rooms.sent == [(hl.DEV_BEDROOM_2_ID, PLAN)]


def test_an_unknown_window_is_said_once_and_its_return_once(hl, devices, rooms):
    _zone(hl, devices, hl.DEV_BEDROOM_2_ID)
    window = Dev(contact=True, lastSeen=_london_ago(14))
    devices[hl.DEV_BEDROOM_2_WINDOW_ID] = window
    for _ in range(3):
        _bedroom(hl)
    said = [msg for msg, level in rooms.lines if level == "WARNING"]
    assert said == ["Bedroom 2: its window sensor has not reported for 14 hours. Until it "
                    "reports again the heating treats the window as shut, so an open window "
                    "would not turn the radiator down."]
    window.states["lastSeen"] = _london_ago(0)
    _bedroom(hl)
    _bedroom(hl)
    back = [msg for msg, _ in rooms.lines if "reporting again" in msg]
    assert back == ["Bedroom 2: its window sensor is reporting again."]


def test_a_missing_window_device_is_said_once(hl, devices, rooms):
    _zone(hl, devices, hl.DEV_BEDROOM_2_ID)
    for _ in range(3):
        _bedroom(hl)
    said = [msg for msg, level in rooms.lines if level == "WARNING"]
    assert len(said) == 1 and "its window sensor is missing from Indigo" in said[0]
    assert rooms.sent[0] == (hl.DEV_BEDROOM_2_ID, PLAN)


def test_the_conservatory_with_an_unreadable_sliding_door_follows_its_plan(hl, devices,
                                                                             rooms):
    """Findings 37 and 149: an absent contact state used to read as a shut door, so the
    room was held at 12."""
    _zone(hl, devices, hl.DEV_CONSERVATORY_ID)
    _shut_garden(hl, devices)
    devices[hl.DEV_SLIDE_DOOR_ID] = Dev(hl.DEV_SLIDE_DOOR_ID, availability="online")
    _conservatory(hl)
    assert rooms.sent == [(hl.DEV_CONSERVATORY_ID, PLAN)]
    said = [msg for msg, level in rooms.lines if level == "WARNING"]
    assert len(said) == 1
    assert said[0] == ("Conservatory: its sliding door sensor has never said whether it is "
                       "open. Until it reports again the room is neither held at 12 degrees "
                       "for a shut door nor boosted for an open one: it follows its plan.")


def test_the_conservatory_with_its_sliding_door_shut_is_held_at_twelve(hl, devices, rooms):
    _zone(hl, devices, hl.DEV_CONSERVATORY_ID)
    _shut_garden(hl, devices)
    devices[hl.DEV_SLIDE_DOOR_ID] = Dev(hl.DEV_SLIDE_DOOR_ID, contact=True)
    _conservatory(hl)
    assert rooms.sent == [(hl.DEV_CONSERVATORY_ID, hl.CONSERVATORY_DOOR_SHUT_TEMP)]


def test_an_unreadable_sliding_door_gets_no_boost(hl, devices, rooms):
    """A boost heats the Conservatory only through an open sliding door."""
    _zone(hl, devices, hl.DEV_CONSERVATORY_ID)
    _shut_garden(hl, devices)
    devices[hl.DEV_SLIDE_DOOR_ID] = Dev(hl.DEV_SLIDE_DOOR_ID, contact=True,
                                        availability="offline")
    _conservatory(hl, is_boost=True)
    assert rooms.sent == [(hl.DEV_CONSERVATORY_ID, PLAN)]


def test_an_overheating_conservatory_with_its_door_shut_gets_twelve(hl, devices, rooms):
    """Finding 37: the overheat cut skipped the room rules and gave max(12, plan - 6)."""
    _zone(hl, devices, hl.DEV_CONSERVATORY_ID, temp="25.0")
    _shut_garden(hl, devices)
    devices[hl.DEV_SLIDE_DOOR_ID] = Dev(hl.DEV_SLIDE_DOOR_ID, contact=True)
    _conservatory(hl)
    assert rooms.sent == [(hl.DEV_CONSERVATORY_ID, hl.CONSERVATORY_DOOR_SHUT_TEMP)]


def test_the_shut_door_rule_is_read_through_the_one_reader(hl, devices):
    """conservatory_special_rules, the boost rule and the hand-hold rule agree."""
    devices[hl.DEV_SLIDE_DOOR_ID] = Dev(hl.DEV_SLIDE_DOOR_ID, availability="online")
    temp, msg = hl.conservatory_special_rules(PLAN, 11, False, False, 0, 0, 5.0, 12)
    assert (temp, msg) == (PLAN, 11)
    assert hl._slide_door_reads_shut() is False
    assert hl._slide_door_open() is False
    assert hl.door_shut_beats_hand("Conservatory", None) is False


# ---------------------------------------------------------------------------
# The En Suite floor
# ---------------------------------------------------------------------------
@pytest.fixture
def floor(hl, plugin_mod, indigo_mod, devices, monkeypatch):
    calls, lines = [], []
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda d, value=None, **k: calls.append(("setpoint", value)),
        setHvacMode=lambda d, value=None, **k: calls.append(("mode", value))))
    monkeypatch.setattr(indigo_mod, "device", types.SimpleNamespace(
        turnOn=lambda d, **k: calls.append(("on", d.id)),
        turnOff=lambda d, **k: calls.append(("off", d.id))))
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: lines.append((msg, level)))
    devices[hl.DEV_EN_SUITE_FLOOR_HEAT_ID] = Dev(hl.DEV_EN_SUITE_FLOOR_HEAT_ID, onOffState=True)
    devices[hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID] = Dev(
        hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID, hvacOperationModeIsHeat=True,
        hvacOperationModeIsOff=False, setpointHeat=hl.floor_heat_temp())
    saved_floor = dict(hl._FLOOR)
    hl._FLOOR["off_sent_at"] = 0.0
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"en_suite_morning_active": True}
    p.weather = None
    p.overheat = None
    p._summer_lockout_active = lambda: False
    p._away_mode_on          = lambda: False
    p._save_state            = lambda: None
    p._fire_event            = lambda *a, **k: None
    yield types.SimpleNamespace(p=p, calls=calls, lines=lines)
    hl._FLOOR.clear()
    hl._FLOOR.update(saved_floor)


def test_an_unreadable_window_keeps_the_floor_off(hl, devices, floor):
    """Finding 58: an offline sensor read as shut, so the floor could heat an open
    window."""
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=True, availability="offline")
    floor.p._check_en_suite_window_interlock()
    assert floor.calls == [("mode", hl.indigo.kHvacMode.Off)]
    assert floor.p.store["en_suite_morning_active"] is True, "the morning is not cancelled"


def test_the_floor_warning_is_said_once_and_its_return_once(hl, devices, floor):
    window = Dev(contact=True, availability="offline")
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = window
    for _ in range(4):
        floor.p._check_en_suite_window_interlock()
    said = [msg for msg, level in floor.lines if level == "WARNING"]
    assert said == ["[EnSuiteWindow] The En Suite window sensor is offline, so the floor "
                    "heating is kept off until it reports again: an open window could not "
                    "be seen."]
    window.states["availability"] = "online"
    floor.p._check_en_suite_window_interlock()
    floor.p._check_en_suite_window_interlock()
    back = [msg for msg, _ in floor.lines if "reporting again" in msg]
    assert len(back) == 1


def test_a_shut_window_leaves_the_floor_alone(hl, devices, floor):
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=True, availability="online")
    floor.p._check_en_suite_window_interlock()
    assert floor.calls == []


def test_an_open_window_still_cancels_the_morning(hl, devices, floor):
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=False, availability="online")
    floor.p._check_en_suite_window_interlock()
    assert floor.p.store["en_suite_morning_active"] is False
    assert floor.p.store["en_suite_morning_cancelled_reason"] == "window_open"


def _at(plugin_mod, hour):
    patcher = mock.patch.object(plugin_mod, "datetime", wraps=datetime)
    fake = patcher.start()
    fake.now.return_value = datetime(2026, 10, 5, hour, 5)
    fake.strptime = datetime.strptime
    return patcher


def test_six_am_with_an_unreadable_window_starts_the_radiator_but_not_the_floor(
        hl, plugin_mod, devices, floor):
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=True, lastSeen=_london_ago(14))
    devices[hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID].states.update(
        hvacOperationModeIsHeat=False, hvacOperationModeIsOff=True)
    floor.p.store["en_suite_morning_active"] = False
    patcher = _at(plugin_mod, 6)
    try:
        floor.p._check_en_suite_morning()
    finally:
        patcher.stop()
    assert floor.p.store["en_suite_morning_active"] is True
    assert not [c for c in floor.calls if c[0] in ("mode", "setpoint")]


def test_six_am_with_a_shut_window_starts_the_floor_too(hl, plugin_mod, devices, floor):
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=True, lastSeen=_london_ago(1))
    devices[hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID].states.update(
        hvacOperationModeIsHeat=False, hvacOperationModeIsOff=True)
    floor.p.store["en_suite_morning_active"] = False
    patcher = _at(plugin_mod, 6)
    try:
        floor.p._check_en_suite_morning()
    finally:
        patcher.stop()
    assert floor.p.store["en_suite_morning_active"] is True
    assert ("setpoint", hl.floor_heat_temp()) in floor.calls


def test_the_early_floor_start_needs_a_positive_shut(hl, plugin_mod, devices, floor,
                                                     monkeypatch):
    saved = dict(hl._FLOOR)
    hl.set_floor_start_hour(4)
    try:
        devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=True, availability="offline")
        devices[hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID].states.update(
            hvacOperationModeIsHeat=False, hvacOperationModeIsOff=True)
        floor.p.store["en_suite_morning_active"] = False
        patcher = _at(plugin_mod, 4)
        try:
            floor.p._check_en_suite_morning()
        finally:
            patcher.stop()
        assert not floor.p.store.get("en_suite_floor_early")
        assert floor.calls == []
    finally:
        hl._FLOOR.clear()
        hl._FLOOR.update(saved)


def test_the_room_cycle_does_not_turn_the_floor_back_on_while_the_window_is_unknown(
        hl, devices, floor):
    """The heating cycle's floor restore and the interlock must not take turns."""
    devices[hl.DEV_EN_SUITE_WINDOW_ID] = Dev(contact=True, availability="offline")
    devices[hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID].states.update(
        hvacOperationModeIsHeat=False, hvacOperationModeIsOff=True)
    devices[hl.DEV_EN_SUITE_ID] = Zone(hl.DEV_EN_SUITE_ID, temperatureInput1="19.0",
                                       setpointHeat="15.0", zoneMode="temporary override",
                                       temperatureSeenEpoch=int(time.time() - 60))
    hl.process_room_temperature(
        room_name="En Suite", room_schedule=[18] * 24,
        window_devices=[hl.DEV_EN_SUITE_WINDOW_ID], ha_device_id=hl.DEV_EN_SUITE_ID,
        floor_heat_device=hl.DEV_EN_SUITE_FLOOR_HEAT_ID, floor_heat_restore_enabled=True,
        current_hour=7, current_minute=5, current_outdoor_temp=5.0, last_setpoints={},
        last_messages={}, log_buffer=[], changes_buffer=[], overheat_monitor=None)
    assert ("mode", hl.indigo.kHvacMode.Heat) not in floor.calls
