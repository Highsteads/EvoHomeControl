#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_stale_zone_follows_plan.py
# Description: A zone whose temperature is missing or out of date still follows its plan
#              and every rule except the overheat one: an overheat cut is lifted, a hand
#              setting still ends after its hour, and Away and the Boost variable still
#              apply. The warning says what happens, once, and so does the recovery.
#              Drives the real process_room_temperature with no Indigo server.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import os
import tempfile
import time
import types
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import scratch_folders

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"
ROOM   = "Bedroom 2"
PLAN   = 20.0


def _london(epoch):
    """A RAMSES ESP style local time: house time, no offset."""
    return datetime.fromtimestamp(epoch, LONDON).strftime(STAMP)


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
    monkeypatch.setattr(hl.schedules, "BOOST_TARGETS", {ROOM: 22.0}, raising=False)
    hl.set_override_minutes(0)
    latches = (hl._ZONE_STALE_LATCH, hl._MANUAL_ANNOUNCED, hl._WINDOW_OVERRIDE_ANNOUNCED)
    for latch in latches:
        latch.clear()
    yield types.SimpleNamespace(sent=sent, lines=lines)
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)
    for latch in latches:
        latch.clear()


def _zone(hl, indigo_mod, temp="25.0", seen_minutes_ago=180, **states):
    now  = time.time()
    base = {"temperatureInput1": temp, "setpointHeat": "20.0",
            "zoneMode": "temporary override",
            "temperatureSeenEpoch": int(now - seen_minutes_ago * 60)}
    base.update(states)
    zone = Zone(hl.DEV_BEDROOM_2_ID, **base)
    indigo_mod.devices[zone.id] = zone
    return zone


def _run(hl, zone, monitor=None, **kw):
    hl.process_room_temperature(
        room_name=ROOM, room_schedule=[PLAN] * 24, window_devices=[],
        ha_device_id=zone.id, current_hour=12, current_minute=5,
        current_outdoor_temp=5.0, last_setpoints={}, last_messages={},
        log_buffer=[], changes_buffer=[], overheat_monitor=monitor, **kw)


def _warnings(rig):
    return [msg for msg, level in rig.lines if level == "WARNING"]


@pytest.fixture
def monitor():
    import overheat_monitor as om
    fd, path = tempfile.mkstemp(suffix=".json", dir=scratch_folders.scratch_dir())
    os.close(fd)
    yield om.OverheatMonitor(path, run_interval_mins=5)
    os.unlink(path)


# ---------------------------------------------------------------------------
def test_a_fresh_hot_reading_is_cut_for_overheating(rig, hl, indigo_mod):
    """The control case: the same zone with a current reading is turned down."""
    zone = _zone(hl, indigo_mod, seen_minutes_ago=2)
    _run(hl, zone)
    assert len(rig.sent) == 1 and rig.sent[0] < PLAN


def test_a_stale_hot_reading_gives_the_plan_not_an_overheat_cut(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod, seen_minutes_ago=180)
    _run(hl, zone)
    assert rig.sent == [PLAN]


def test_a_missing_reading_gives_the_plan(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod, temp="")
    _run(hl, zone)
    assert rig.sent == [PLAN]
    assert hl._ZONE_STALE_LATCH.get(ROOM) == "missing"


def test_an_overheat_cut_is_lifted_when_the_reading_goes_stale(rig, hl, indigo_mod, monitor):
    """Finding 9: the cut used to stay on the radiator until the reading came back."""
    zone = _zone(hl, indigo_mod, seen_minutes_ago=2)
    _run(hl, zone, monitor=monitor)
    cut = rig.sent[-1]
    assert cut < PLAN
    assert monitor.history[ROOM]["consecutive_cycles"] == 1
    zone.states["setpointHeat"] = str(cut)
    zone.states["temperatureSeenEpoch"] = int(time.time() - 60 * 60)
    _run(hl, zone, monitor=monitor)
    assert rig.sent[-1] == PLAN
    room = monitor.history[ROOM]
    assert room["consecutive_cycles"] == 0
    assert room["temp_history"] == []
    assert room["is_coasting"] is False


@pytest.mark.parametrize("temp", ["19.0", ""], ids=["stale", "missing"])
def test_a_hand_setting_still_ends_after_its_hour(rig, hl, indigo_mod, temp):
    """Finding 21: with no usable reading the room used to keep a hand setting for as
    long as the reading stayed away."""
    now = time.time()
    zone = _zone(hl, indigo_mod, temp=temp, seen_minutes_ago=60, setpointHeat="25.0",
                 zoneMode="permanent override", setpointSource="manual",
                 setpointChangedAt=_london(now - 61 * 60),
                 setpointChangedAtEpoch=int(now - 61 * 60))
    _run(hl, zone)
    assert rig.sent == [PLAN]


def test_a_hand_setting_through_indigo_still_ends_after_its_hour(rig, hl, indigo_mod):
    now = time.time()
    zone = _zone(hl, indigo_mod, seen_minutes_ago=60, setpointHeat="25.0",
                 zoneMode="permanent override", setpointSource="indigo",
                 setpointChangedAt=_london(now - 61 * 60),
                 setpointChangedAtEpoch=int(now - 61 * 60))
    sent_at = now - 2 * 3600
    hl.note_sent(zone, PLAN, when=datetime.fromtimestamp(sent_at, LONDON).replace(tzinfo=None),
                 epoch=sent_at, mode="temporary override")
    _run(hl, zone)
    assert rig.sent == [PLAN]


def test_a_hand_setting_inside_its_hour_is_left_alone(rig, hl, indigo_mod):
    now = time.time()
    zone = _zone(hl, indigo_mod, seen_minutes_ago=60, setpointHeat="25.0",
                 zoneMode="permanent override", setpointSource="manual",
                 setpointChangedAt=_london(now - 30 * 60),
                 setpointChangedAtEpoch=int(now - 30 * 60))
    _run(hl, zone)
    assert rig.sent == []


def test_away_still_applies(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod)
    _run(hl, zone, is_away=True)
    assert rig.sent == [hl.AWAY_TEMP]


def test_the_boost_variable_still_applies(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod)
    _run(hl, zone, is_boost=True)
    assert rig.sent == [22.0]


# ---------------------------------------------------------------------------
def test_the_warning_says_the_plan_is_followed_and_is_said_once(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod, seen_minutes_ago=180)
    for _ in range(3):
        _run(hl, zone)
    said = _warnings(rig)
    assert len(said) == 1
    assert said[0].startswith(f"{ROOM}: no temperature has been reported for this zone for 180")
    assert "set by the room's plan" in said[0]
    assert "last setting" not in said[0]
    assert "last reading of 25.0 degrees is not used" in said[0]


def test_a_missing_reading_is_said_once_not_every_cycle(rig, hl, indigo_mod):
    """Finding 36: the missing-reading warning was not latched."""
    zone = _zone(hl, indigo_mod, temp="")
    for _ in range(3):
        _run(hl, zone)
    said = _warnings(rig)
    assert len(said) == 1
    assert "gives no temperature reading" in said[0]


def test_the_recovery_is_said_once(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod, temp="19.0", seen_minutes_ago=180)
    _run(hl, zone)
    zone.states["temperatureSeenEpoch"] = int(time.time() - 60)
    _run(hl, zone)
    _run(hl, zone)
    back = [msg for msg, _ in rig.lines if "reporting again" in msg]
    assert back == [f"{ROOM}: the zone is reporting again, so the heating uses its "
                    f"temperature again."]


def test_a_change_of_problem_is_said_again(rig, hl, indigo_mod):
    zone = _zone(hl, indigo_mod, seen_minutes_ago=180)
    _run(hl, zone)
    zone.states["temperatureInput1"] = ""
    _run(hl, zone)
    assert len(_warnings(rig)) == 2
