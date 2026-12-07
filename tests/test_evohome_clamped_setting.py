#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_evohome_clamped_setting.py
# Description: A setting of ours that the Evohome controller caps at a zone's own
#              maximum. Its echo carries our mode and end time but a lower temperature,
#              and RAMSES ESP 1.19.5 and later label it "indigo" (1.19.4 said "manual",
#              which is now a change made by hand, audit of batch A4, N1). It is our
#              own setting, not a person's: no hour's hand hold, one plain line per room
#              and value, and no resend every cycle. A real change by hand, one more than
#              120 seconds after our send, or a figure higher than ours, is still held.
#              Drives the real send path, hand-hold check and radiator update with no
#              Indigo server.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import math
import time
import types
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
import scratch_folders

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"
ROOM   = "Bedroom 2"
PLAN   = [22.0] * 24


class _Ramses:
    """RAMSES ESP 1.19.x: it answers every timed setting."""
    pluginVersion = "1.19.5"

    def __init__(self):
        self.calls = []

    def isEnabled(self):
        return True

    def isRunning(self):
        return True

    def executeAction(self, action_id, deviceId=0, props=None, **kw):
        self.calls.append((action_id, deviceId, dict(props or {})))
        return {"accepted": True, "reason": ""}


class Zone:
    def __init__(self, dev_id, **states):
        self.id      = dev_id
        self.name    = f"Zone {dev_id}"
        self.enabled = True
        self.states  = dict(states)


@pytest.fixture
def wire(hl, indigo_mod, monkeypatch):
    rec = types.SimpleNamespace(ramses=_Ramses(), lines=[], clock=float(int(time.time())))
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        # The plugin's lines carry a [HH:MM:SS.mmm] stamp first; kept without it.
        log=lambda msg, level=None, **k: rec.lines.append(str(msg).split("] ", 1)[-1]),
        getInstallFolderPath=lambda: scratch_folders.INSTALL_FOLDER,
        getPlugin=lambda pid: rec.ramses))
    monkeypatch.setattr(hl.time, "time", lambda: rec.clock)
    hl._MANUAL_ANNOUNCED.clear()
    hl.set_override_minutes(120)
    yield rec
    hl._MANUAL_ANNOUNCED.clear()


def _london(epoch, fmt=STAMP):
    return datetime.fromtimestamp(epoch, LONDON).strftime(fmt)


def _our_end(sent_epoch):
    """The end time RAMSES ESP gives a two-hour setting: the next whole minute after
    the send plus 120 minutes, as house wall-clock text."""
    return _london(math.ceil((sent_epoch + 120 * 60) / 60.0) * 60, "%Y-%m-%d %H:%M")


def _send(hl, wire, zone, value):
    assert hl.send_setpoint(zone, value) is True
    return wire.clock


def _echo(zone, value, source, epoch, until, mode="temporary override"):
    zone.states.update(setpointHeat=str(value), setpointSource=source, zoneMode=mode,
                       zoneOverrideUntil=until, setpointChangedAt=_london(epoch),
                       setpointChangedAtEpoch=int(epoch))


def _now(wire):
    return datetime.fromtimestamp(wire.clock, timezone.utc)


@pytest.mark.parametrize("source", ["indigo"])
def test_a_clamped_echo_of_our_send_gives_no_hold(hl, wire, source):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, source, sent + 3, _our_end(sent))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is None
    assert hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire)) is False
    said = [m for m in wire.lines if "Evohome holds" in m]
    assert said == ["Evohome holds the Bedroom 2 radiator at no more than 21 degrees, "
                    "so 22 could not be set."]


def test_the_line_is_said_once_per_room_and_value(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", sent + 3, _our_end(sent))
    for minutes in (1, 6, 11):
        wire.clock = sent + minutes * 60
        hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire))
    assert len([m for m in wire.lines if "Evohome holds" in m]) == 1
    wire.clock = sent + 3600                       # the hourly renewal, clamped again
    renewed = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", renewed + 2, _our_end(renewed))
    hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire))
    assert len([m for m in wire.lines if "Evohome holds" in m]) == 1
    wire.clock += 600
    renewed = _send(hl, wire, zone, 23.0)          # another value capped: said again
    _echo(zone, 21.0, "indigo", renewed + 2, _our_end(renewed))
    hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire))
    assert wire.lines[-1] == ("Evohome holds the Bedroom 2 radiator at no more than "
                              "21 degrees, so 23 could not be set.")


@pytest.mark.parametrize("source", ["indigo", "manual"])
def test_a_figure_higher_than_ours_within_seconds_is_still_a_change(hl, wire, source):
    """Only a cap is our own echo (finding 79): a higher figure, even with our mode and
    end time, is a change and gets its hour."""
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 8.0)
    _echo(zone, 10.0, source, sent + 2, _our_end(sent))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) == pytest.approx(
        sent + 2 + 3600, abs=1)
    assert not [m for m in wire.lines if "Evohome holds" in m]


def test_a_real_hand_change_with_another_end_time_still_gets_its_hour(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "manual", sent + 5, _london(sent + 45 * 60, "%Y-%m-%d %H:%M"))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) == pytest.approx(
        sent + 5 + 3600, abs=1)
    assert not [m for m in wire.lines if "Evohome holds" in m]


def test_a_permanent_hand_change_within_seconds_is_still_a_persons(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "manual", sent + 5, "", mode="permanent override")
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is not None


@pytest.mark.parametrize("after", [125, 300])
def test_a_change_more_than_120_seconds_after_our_send_is_a_hand_change(hl, wire, after):
    """CLAMP_ECHO_SECS is 120 (audit of batch A3, N2): RAMSES ESP drops a setting it has
    not sent within 120 seconds, so a later report is not our send's answer."""
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", sent + after, _our_end(sent))
    wire.clock = sent + 400
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) == pytest.approx(
        sent + after + 3600, abs=1)


def test_without_a_record_of_what_was_sent_it_cannot_be_told(hl, wire):
    """After a restart the kind of the last send is not known: a person's change is never
    taken for ours on a guess."""
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    hl._LAST_KIND.clear()
    _echo(zone, 21.0, "manual", sent + 3, _our_end(sent))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is not None


def test_the_kept_setting_is_not_sent_again_every_cycle(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", sent + 3, _our_end(sent))
    wire.clock = sent + 300
    assert hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire)) is False
    calls_before = len(wire.ramses.calls)
    cache = {ROOM: 22.0}
    for minutes in (5, 10, 15):
        wire.clock = sent + minutes * 60
        hl.update_radiator_setpoint(zone, 22.0, 11, ROOM, cache, {}, [], [])
    assert len(wire.ramses.calls) == calls_before, "no resend while the setting stands"
    wire.clock = sent + 65 * 60                    # due for renewal: it is still renewed
    hl.update_radiator_setpoint(zone, 22.0, 11, ROOM, cache, {}, [], [])
    assert len(wire.ramses.calls) == calls_before + 1
    assert wire.ramses.calls[-1][2]["setpoint"] == "22.00"
