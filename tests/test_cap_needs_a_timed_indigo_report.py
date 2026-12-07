#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_cap_needs_a_timed_indigo_report.py
# Description: Only a timed report that RAMSES ESP labels "indigo" can be a cap of our
#              setting at a zone's own maximum (audit of batch A4, N1, N2 and N4).
#              - A person's lower change labelled "manual", within 120 seconds of our
#                send and with our end time, is a change made by hand, not a cap: it gets
#                its hour, and in the Conservatory with the sliding door shut our setting
#                is sent again at once.
#              - A real cap labelled "indigo" is still recognised.
#              - A permanent report is never a cap.
#              - A real cap whose temperature matches an earlier send of ours with another
#                end time is still a cap.
#              Drives the real send path, hand-hold check and heating cycle with no
#              Indigo server.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import types

import pytest

import test_evohome_clamped_setting as _clamped
from test_evohome_clamped_setting import (PLAN, Zone, _echo, _london, _now,
                                          _our_end, _send)

wire = _clamped.wire                    # the same stand-ins for RAMSES ESP and the clock

SAID = "Evohome holds"


def test_a_lower_manual_change_with_our_end_time_is_a_hand_change(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", setpointHeat="19.0")
    sent = _send(hl, wire, zone, 22.0)
    # A valve turned down 30 s after our send; its end time is the next switchpoint,
    # which happens to be our own end time.
    _echo(zone, 20.0, "manual", sent + 30, _our_end(sent))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) == pytest.approx(
        sent + 30 + 3600, abs=1)
    assert hl._CLAMPED == {}
    assert not [m for m in wire.lines if SAID in m]


def test_a_real_cap_labelled_indigo_is_still_recognised(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", setpointHeat="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 20.0, "indigo", sent + 30, _our_end(sent))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is None
    assert hl._CLAMPED == {zone.id: (22.0, 20.0)}


def test_a_permanent_report_is_never_a_cap(hl, wire):
    """N2: a permanent setting is never renewed, so a person's lower one taken for a cap
    could outlast the hour. With overrideMinutes 0 our sends are permanent."""
    hl.set_override_minutes(0)
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", setpointHeat="19.0")
    assert hl.send_setpoint(zone, 22.0) is True
    sent = wire.clock
    assert hl._LAST_KIND[zone.id]["mode"] == "permanent override"
    _echo(zone, 20.0, "indigo", sent + 30, "", mode="permanent override")
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) == pytest.approx(
        sent + 30 + 3600, abs=1)
    assert hl._CLAMPED == {}


def test_a_cap_matching_an_earlier_send_with_another_end_time_is_a_cap(hl, wire):
    """N4, mutation A2: a renewal of 20, then five minutes later (inside the 15 minutes a
    late echo can come in) a boost of 22 capped at 20 in the boost's own end time. The
    earlier 20 had another end time, so the report is not that send's echo; it is the
    boost's cap."""
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", setpointHeat="19.0")
    renewal = _send(hl, wire, zone, 20.0)
    wire.clock = renewal + 5 * 60
    boost = _send(hl, wire, zone, 22.0)
    assert _our_end(boost) != _our_end(renewal)
    _echo(zone, 20.0, "indigo", boost + 20, _our_end(boost))
    wire.clock = boost + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is None
    assert hl._CLAMPED == {zone.id: (22.0, 20.0)}


def test_in_the_conservatory_with_the_door_shut_our_setting_is_sent_again(
        hl, wire, indigo_mod, monkeypatch):
    """N1: a person's lower "manual" change just after our send, with our end time, in
    the Conservatory with its sliding door shut. A shut door always wins, so the next
    heating check sends 12 again, as in 1.35.4. Taken for a cap, it stood for an hour."""
    zone = Zone(hl.DEV_CONSERVATORY_ID, temperatureInput1="17.0", setpointHeat="17.0",
                lastSeen=_london(wire.clock))
    door = types.SimpleNamespace(id=hl.DEV_SLIDE_DOOR_ID, name="Sliding Door", enabled=True,
                                 states={"contact": True, "lastSeen": _london(wire.clock)})
    monkeypatch.setitem(indigo_mod.devices, zone.id, zone)
    monkeypatch.setitem(indigo_mod.devices, door.id, door)
    sent = _send(hl, wire, zone, 12.0)
    _echo(zone, 10.0, "manual", sent + 30, _our_end(sent))
    zone.states["lastSeen"] = _london(sent + 30)
    wire.clock = sent + 300                        # the next heating check
    door.states["lastSeen"] = zone.states["lastSeen"] = _london(wire.clock)
    calls = len(wire.ramses.calls)
    last = {}
    hl.process_room_temperature(
        room_name="Conservatory", room_schedule=[20] * 24, window_devices=[],
        door_devices=[], special_rules=hl.conservatory_special_rules,
        ha_device_id=zone.id, current_hour=8, current_minute=5, current_outdoor_temp=5.0,
        is_away=False, last_setpoints={}, last_messages=last, log_buffer=[],
        changes_buffer=[], overheat_monitor=None)
    assert hl._CLAMPED == {}
    assert not [m for m in wire.lines if SAID in m]
    assert last["Conservatory"] == 5
    assert len(wire.ramses.calls) == calls + 1, "12 is sent again"
    assert wire.ramses.calls[-1][2]["setpoint"] == "12.00"
