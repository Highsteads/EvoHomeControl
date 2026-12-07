#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_override_renewal_clock_change.py
# Description: RAMSES ESP counts a timed override's end in real seconds and writes it as
#              house wall-clock text. The renewal test subtracted the Mac's naive clock
#              from that text, so on the October night every timed room was resent every
#              cycle for about two hours, and in March a one-hour setting could lapse
#              before it was renewed. Times here are pinned to Europe/London, whatever
#              zone the test machine is in.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import types
from datetime import datetime

import pytest

from house_clock import LONDON
import scratch_folders

FMT = "%Y-%m-%d %H:%M"


def _epoch(*args, fold=0):
    return datetime(*args, tzinfo=LONDON, fold=fold).timestamp()


def _at(epoch):
    """House wall-clock time for an epoch, naive as the zone states are, with its fold
    kept, so the second 01:30 in October is still the GMT one."""
    return datetime.fromtimestamp(epoch, LONDON).replace(tzinfo=None)


def _ramses_end_text(send_epoch, minutes):
    """The end RAMSES ESP writes for a send at `send_epoch`: whole minutes, plus one,
    in real seconds, then shown as house wall-clock time."""
    end = (int(send_epoch // 60) + minutes + 1) * 60
    return datetime.fromtimestamp(end, LONDON).strftime(FMT)


class _Ramses:
    pluginVersion = "1.19.3"

    def __init__(self):
        self.calls = []

    def isEnabled(self):
        return True

    def isRunning(self):
        return True

    def executeAction(self, action_id, deviceId=0, props=None, **kw):
        self.calls.append((action_id, deviceId, dict(props or {})))
        return {"accepted": True, "reason": ""}


@pytest.fixture
def clock(hl, indigo_mod, monkeypatch):
    rec = types.SimpleNamespace(now=0.0, ramses=_Ramses(), lines=[])
    monkeypatch.setattr(hl.time, "time", lambda: rec.now)
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        log=lambda msg, level=None, **k: rec.lines.append((msg, level)),
        getInstallFolderPath=lambda: scratch_folders.INSTALL_FOLDER,
        getPlugin=lambda pid: rec.ramses))
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda dev, value=None: None))
    return rec


def _zone():
    return types.SimpleNamespace(id=7, name="Zone 7", states={
        "setpointHeat": "19.0", "zoneMode": "schedule", "zoneOverrideUntil": ""})


def _send(hl, clock, zone, minutes):
    """Send through the real path at the pinned time, then show what the controller
    reports back: the override and its end."""
    assert hl.send_setpoint(zone, 19.0) is True
    zone.states["zoneMode"] = "temporary override"
    zone.states["zoneOverrideUntil"] = _ramses_end_text(clock.now, minutes)


def _night(hl, clock, start, end, minutes):
    """Five-minute cycles from `start` to `end` (epochs): how many sends."""
    hl.set_override_minutes(minutes)
    zone, sends = _zone(), 0
    clock.now = start
    while clock.now <= end:
        if hl.needs_override_refresh(zone, now=_at(clock.now)):
            _send(hl, clock, zone, minutes)
            sends += 1
        clock.now += 300
    return sends


def test_the_october_night_renews_each_room_about_once_an_hour(hl, clock):
    # 25-Oct-2026: 23:00 BST on the 24th to 03:00 GMT is five real hours.
    sends = _night(hl, clock, _epoch(2026, 10, 24, 23, 0), _epoch(2026, 10, 25, 3, 0), 120)
    assert sends <= 6, f"{sends} sends in five hours"


def test_an_override_sent_just_before_the_change_is_not_renewed_five_minutes_later(hl, clock):
    hl.set_override_minutes(120)
    zone = _zone()
    clock.now = _epoch(2026, 10, 25, 0, 30)                 # 00:30 BST
    _send(hl, clock, zone, 120)
    assert zone.states["zoneOverrideUntil"] == "2026-10-25 01:31"   # GMT, the second 01:31
    for minutes in range(5, 61, 5):
        assert hl.needs_override_refresh(zone, now=_at(clock.now + minutes * 60)) is False, minutes
    assert hl.needs_override_refresh(zone, now=_at(clock.now + 65 * 60)) is True


def test_with_no_send_on_record_the_earlier_meaning_is_taken(hl, clock):
    """Renewing early costs one command; letting it lapse costs the room its rules."""
    hl.set_override_minutes(120)
    zone = _zone()
    zone.states.update({"zoneMode": "temporary override", "zoneOverrideUntil": "2026-10-25 01:31"})
    assert hl.needs_override_refresh(zone, now=_at(_epoch(2026, 10, 25, 0, 40))) is True


def test_a_one_hour_setting_in_march_is_renewed_before_it_lapses(hl, clock):
    # 29-Mar-2026: 01:00 GMT becomes 02:00 BST. Sent at 00:00 GMT, it ends at 01:01 GMT,
    # written 02:01. At 00:35 GMT 26 real minutes are left: under the 30 that renew it.
    hl.set_override_minutes(60)
    zone = _zone()
    clock.now = _epoch(2026, 3, 29, 0, 0)
    _send(hl, clock, zone, 60)
    assert zone.states["zoneOverrideUntil"] == "2026-03-29 02:01"
    assert hl.needs_override_refresh(zone, now=_at(clock.now + 5 * 60)) is False
    assert hl.needs_override_refresh(zone, now=_at(clock.now + 35 * 60)) is True


def test_the_march_night_sends_no_more_than_a_normal_night(hl, clock):
    sends = _night(hl, clock, _epoch(2026, 3, 28, 23, 0), _epoch(2026, 3, 29, 4, 0), 120)
    assert sends <= 5, f"{sends} sends in five hours"


def test_the_send_record_is_kept_in_house_time(hl, clock):
    clock.now = _epoch(2026, 10, 25, 1, 20, fold=1)          # 01:20 GMT, second pass
    zone = _zone()
    hl.set_override_minutes(120)
    hl.send_setpoint(zone, 19.0)
    value, when, epoch = hl._SENT[7]
    assert epoch == clock.now
    assert when.strftime(FMT) == "2026-10-25 01:20"


def test_a_report_in_the_repeated_hour_after_the_send_confirms_recovery(hl, clock):
    """Sent at 01:58 BST, reported at 01:01 GMT three minutes later: the text reads as
    earlier than the send, but it is not."""
    hl.set_override_minutes(120)
    zone = _zone()
    hl._REFUSAL_ANNOUNCED["reason"] = "the gateway is offline"
    clock.now = _epoch(2026, 10, 25, 1, 58)                  # 01:58 BST
    _send(hl, clock, zone, 120)
    hl._note_accepted_after_refusal(zone, 19.0)
    zone.states["lastSeen"] = "2026-10-25 01:01:00"          # 01:01 GMT
    assert hl._recovery_confirmed(zone, now=_at(clock.now + 4 * 60)) is True


def test_a_report_from_before_the_send_does_not(hl, clock):
    hl.set_override_minutes(120)
    zone = _zone()
    hl._REFUSAL_ANNOUNCED["reason"] = "the gateway is offline"
    clock.now = _epoch(2026, 10, 25, 1, 10, fold=1)          # 01:10 GMT
    _send(hl, clock, zone, 120)
    hl._note_accepted_after_refusal(zone, 19.0)
    zone.states["lastSeen"] = "2026-10-25 01:05:00"          # five minutes before
    assert hl._recovery_confirmed(zone, now=_at(clock.now + 60)) is False
