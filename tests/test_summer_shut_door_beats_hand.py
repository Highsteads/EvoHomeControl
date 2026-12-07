#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_summer_shut_door_beats_hand.py
# Description: During the summer shut-off the Conservatory's shut sliding door beats a
#              change made by hand, as it does the rest of the year: the radiator goes
#              back to 8 at the next check. Only a door that positively reads shut does
#              this. No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import time
import types
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"


def _london_ago(seconds):
    return datetime.fromtimestamp(time.time() - seconds, LONDON).strftime(STAMP)


class Dev:
    def __init__(self, dev_id, name, **states):
        self.id       = dev_id
        self.name     = name
        self.enabled  = True
        self.pluginId = "example.bridge"
        self.states   = dict(states)


@pytest.fixture
def summer(hl, plugin_mod, indigo_mod, monkeypatch):
    saved = dict(indigo_mod.devices)
    indigo_mod.devices.clear()
    sent, lines = [], []
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda d, value=None, **k: sent.append((d.id, value)),
        setHvacMode=lambda *a, **k: None))
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: lines.append(msg))
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO", **k: None)
    monkeypatch.setattr(hl, "floor_heat_off", lambda *a, **k: None)
    plan = [16] * 24
    monkeypatch.setattr(plugin_mod, "_room_plans",
                        lambda: [(hl.DEV_CONSERVATORY_ID, "Conservatory", plan)])
    hl.set_override_minutes(0)
    hl.set_hand_hold_minutes(hl.HAND_HOLD_DEFAULT_MINS)
    for latch in (hl._MANUAL_ANNOUNCED, hl._DOOR_BEAT_ANNOUNCED):
        latch.clear()
    changed = time.time() - 120
    zone = Dev(hl.DEV_CONSERVATORY_ID, "Conservatory", temperatureInput1="19.0",
               setpointHeat="19.0", zoneMode="permanent override", setpointSource="manual",
               setpointChangedAt=_london_ago(120), setpointChangedAtEpoch=int(changed))
    indigo_mod.devices[zone.id] = zone
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"en_suite_drying_active": False}
    p._summer_hold_until = lambda: "2027-10-14 00:00"
    p._save_setpoint_cache = lambda: None

    def door(**states):
        indigo_mod.devices[hl.DEV_SLIDE_DOOR_ID] = Dev(hl.DEV_SLIDE_DOOR_ID, "Sliding Door",
                                                       **states)
    yield types.SimpleNamespace(p=p, sent=sent, lines=lines, zone=zone, door=door)
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)
    for latch in (hl._MANUAL_ANNOUNCED, hl._DOOR_BEAT_ANNOUNCED):
        latch.clear()


def test_a_shut_door_beats_a_hand_change_in_summer(hl, summer):
    summer.door(contact=True, availability="online", lastSeen=_london_ago(60))
    summer.p._apply_summer_off()
    summer.p._apply_summer_off()
    assert summer.sent[0] == (hl.DEV_CONSERVATORY_ID, 8.0)
    assert summer.lines.count(
        "Conservatory was set by hand, but its sliding door is shut, so the heating plugin "
        "puts it back to 8 degrees for the summer.") == 1


def test_with_the_door_open_the_hand_change_keeps_its_hour(summer):
    summer.door(contact=False, availability="online", lastSeen=_london_ago(60))
    summer.p._apply_summer_off()
    assert summer.sent == []


def test_a_door_that_cannot_be_read_is_not_taken_as_shut(summer):
    summer.door(contact=True, availability="online", lastSeen=_london_ago(14 * 3600))
    summer.p._apply_summer_off()
    assert summer.sent == []
