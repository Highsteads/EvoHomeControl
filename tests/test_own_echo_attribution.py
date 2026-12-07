#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_own_echo_attribution.py
# Description: Telling this plugin's own commands from a person's change. RAMSES ESP
#              moves setpointHeat on the controller's 2309 or 2349 reports, but stamps who
#              made a change and when (setpointSource, setpointChangedAt) only on a 2349,
#              and calls a late echo of any of its last six commands within 15 minutes
#              "indigo". So: a late echo of an earlier send of ours is ours; a move seen
#              before its stamp is timed from when it was first seen; our own command
#              confirmed by a 2309 first is not a change by hand. No Indigo server.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import time
import types
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"
ROOM   = "Bedroom 2"
PLAN   = [20.0] * 24


def _london(epoch):
    return datetime.fromtimestamp(epoch, LONDON).strftime(STAMP)


def _at(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc)


class Zone:
    def __init__(self, dev_id, **states):
        self.id      = dev_id
        self.name    = f"Zone {dev_id}"
        self.enabled = True
        self.states  = dict(states)


@pytest.fixture
def T():
    """Now, on a whole second, as RAMSES ESP stamps."""
    return float(int(time.time()))


@pytest.fixture
def zone(hl):
    hl._MANUAL_ANNOUNCED.clear()
    yield Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", zoneMode="temporary override")
    hl._MANUAL_ANNOUNCED.clear()


def _sent(hl, zone, value, epoch, mode="temporary override"):
    hl.note_sent(zone, value, when=datetime.fromtimestamp(epoch, LONDON).replace(tzinfo=None),
                 epoch=epoch, mode=mode)


def _stamp(zone, value, source, epoch, mode=None):
    zone.states.update(setpointHeat=str(value), setpointSource=source,
                       setpointChangedAt=_london(epoch), setpointChangedAtEpoch=int(epoch))
    if mode is not None:
        zone.states["zoneMode"] = mode


# ---------------------------------------------------------------------------
# Late echoes (findings 18 and 147)
# ---------------------------------------------------------------------------
def test_a_late_echo_of_an_earlier_send_is_ours(hl, zone, T):
    _sent(hl, zone, 19.0, T - 600)
    _sent(hl, zone, 20.0, T - 300)
    _stamp(zone, 19.0, "indigo", T - 120)
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) is None


def test_a_change_through_indigo_to_a_new_temperature_is_a_persons(hl, zone, T):
    _sent(hl, zone, 19.0, T - 600)
    _sent(hl, zone, 20.0, T - 300)
    _stamp(zone, 22.0, "indigo", T - 120)
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) == pytest.approx(T - 120 + 3600, abs=1)


def test_an_echo_of_a_send_older_than_fifteen_minutes_is_a_persons(hl, zone, T):
    _sent(hl, zone, 19.0, T - 1500)
    _sent(hl, zone, 20.0, T - 300)
    _stamp(zone, 19.0, "indigo", T - 120)
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) is not None


def test_the_same_temperature_set_for_good_through_indigo_is_a_persons(hl, zone, T):
    """Indigo's own thermostat command reaches the zone as a permanent setting, which
    tells it apart from our timed one at the same temperature."""
    _sent(hl, zone, 19.0, T - 600)
    _sent(hl, zone, 20.0, T - 300)
    _stamp(zone, 19.0, "indigo", T - 120, mode="permanent override")
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) is not None


def test_only_six_sends_are_remembered(hl, zone, T):
    for i, value in enumerate((15.0, 16.0, 17.0, 18.0, 19.0, 20.0, 21.0)):
        _sent(hl, zone, value, T - 700 + i * 60)
    assert [v for v, _, _ in hl._SENT_RECENT[zone.id]] == [16.0, 17.0, 18.0, 19.0, 20.0, 21.0]


# ---------------------------------------------------------------------------
# Moves seen before their stamp (finding 34 and U1)
# ---------------------------------------------------------------------------
def _ours_confirmed(hl, zone, T, value=20.0, ago=1800):
    """Our command, sent `ago` seconds before T and stamped by RAMSES ESP ten seconds
    later, seen by the plugin a minute before T."""
    _sent(hl, zone, value, T - ago)
    _stamp(zone, value, "indigo", T - ago + 10)
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T - 60)) is None


def test_a_valve_change_reported_without_a_new_stamp_is_held_from_when_it_was_seen(
        hl, zone, T):
    """U1: it was held from our last command's stamp, up to an hour early."""
    _ours_confirmed(hl, zone, T)
    zone.states["setpointHeat"] = "23.0"            # a 2309 only
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) == pytest.approx(T + 3600, abs=1)
    later = hl.manual_hold_end_epoch(zone, PLAN, now=_at(T + 600))
    assert later == pytest.approx(T + 3600, abs=1), "timed from when it was first seen"


def test_a_change_through_indigo_seen_before_its_stamp_is_not_undone(hl, zone, T):
    """Finding 34: our last command was two hours ago, so a hold timed from its stamp
    had already run out, and the plan was sent over the person's value."""
    _ours_confirmed(hl, zone, T, ago=7200)
    zone.states["setpointHeat"] = "23.0"
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) == pytest.approx(T + 3600, abs=1)


def test_the_room_is_left_alone_while_the_stamp_catches_up(hl, zone, T, indigo_mod,
                                                           monkeypatch):
    saved = dict(indigo_mod.devices)
    sent, lines = [], []
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda d, value=None, **k: sent.append(value),
        setHvacMode=lambda *a, **k: None))
    monkeypatch.setattr(hl, "_log", lambda msg, level="INFO", **k: lines.append(msg))
    monkeypatch.setattr(hl.schedules, "MAX_TEMP_LIMITS", {}, raising=False)
    hl.set_override_minutes(0)
    try:
        zone.states["temperatureSeenEpoch"] = int(time.time() - 60)
        indigo_mod.devices[zone.id] = zone
        now = time.time()
        _ours_confirmed(hl, zone, now, ago=7200)
        zone.states["setpointHeat"] = "23.0"
        for _ in range(2):
            hl.process_room_temperature(
                room_name=ROOM, room_schedule=PLAN, window_devices=[], ha_device_id=zone.id,
                current_hour=12, current_minute=5, current_outdoor_temp=5.0,
                last_setpoints={}, last_messages={}, log_buffer=[], changes_buffer=[],
                overheat_monitor=None)
        assert sent == []
        said = [m for m in lines if "by hand" in m]
        assert len(said) == 1
        assert said[0].startswith(f"{ROOM} was set to 23 degrees by hand, so")
        # The 2349 arrives: RAMSES ESP stamps the person's change. Not said again.
        _stamp(zone, 23.0, "indigo", now + 5)
        hl.process_room_temperature(
            room_name=ROOM, room_schedule=PLAN, window_devices=[], ha_device_id=zone.id,
            current_hour=12, current_minute=5, current_outdoor_temp=5.0,
            last_setpoints={}, last_messages={}, log_buffer=[], changes_buffer=[],
            overheat_monitor=None)
        assert sent == []
        assert len([m for m in lines if "by hand" in m]) == 1
    finally:
        indigo_mod.devices.clear()
        indigo_mod.devices.update(saved)


def test_our_own_command_confirmed_by_a_2309_first_is_not_a_hand_change(hl, zone, T):
    _ours_confirmed(hl, zone, T)
    _sent(hl, zone, 21.0, T - 30)
    zone.states["setpointHeat"] = "21.0"            # the 2309; the 2349 is still to come
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) is None


def test_a_late_echo_seen_before_its_stamp_is_ours(hl, zone, T):
    _ours_confirmed(hl, zone, T)
    _sent(hl, zone, 19.0, T - 200)
    _sent(hl, zone, 21.0, T - 100)
    zone.states["setpointHeat"] = "19.0"
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) is None


def test_the_timetable_taking_over_after_an_override_ends_is_not_a_hand_change(hl, zone, T):
    _ours_confirmed(hl, zone, T)
    zone.states["zoneOverrideUntil"] = _london(T - 120)[:16]
    zone.states["setpointHeat"] = "16.0"
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_at(T)) is None
