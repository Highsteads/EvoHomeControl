#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_timed_action_refusals.py
# Description: How a timed setting that does not get through is handled. An exception
#              from RAMSES ESP's timed action used to switch every room to permanent
#              settings for 15 minutes, as if timed ones were unsupported; it is now a
#              refusal for that cycle, and permanent settings are kept for a RAMSES ESP
#              known to be too old. Also: an unreadable version, RAMSES ESP enabled but
#              not running, and the two "again" lines, which wait for a reply that has
#              been read and accepted and for the controller to show the override itself.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import types
from datetime import timedelta

import pytest

from house_clock import house_now
import scratch_folders

FMT   = "%Y-%m-%d %H:%M"
UNTIL = "2026-11-02 07:00"


class _Ramses:
    """RAMSES ESP as the plugin sees it. `answer` is what executeAction hands back
    (1.18.0 and later always answer {"accepted", "reason"}, so the default is an
    accepted one); `raises` makes it raise."""

    def __init__(self, version="1.19.3", enabled=True, running=True):
        self.pluginVersion = version
        self.enabled, self.running = enabled, running
        self.raises, self.calls = None, []
        self.answer = {"accepted": True, "reason": ""}

    def isEnabled(self):
        return self.enabled

    def isRunning(self):
        return self.running

    def executeAction(self, action_id, deviceId=0, props=None, **kw):
        if self.raises:
            raise self.raises
        self.calls.append((action_id, deviceId, dict(props or {})))
        return dict(self.answer) if self.answer is not None else None


@pytest.fixture
def wire(hl, indigo_mod, monkeypatch):
    rec = types.SimpleNamespace(ramses=_Ramses(), permanent=[], lines=[])
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        log=lambda msg, level=None, **k: rec.lines.append((msg, level)),
        getInstallFolderPath=lambda: scratch_folders.INSTALL_FOLDER,
        getPlugin=lambda pid: rec.ramses))
    monkeypatch.setattr(indigo_mod, "thermostat", types.SimpleNamespace(
        setHeatSetpoint=lambda dev, value=None: rec.permanent.append((dev.id, value))))
    rec.said = lambda text: [m for m, _ in rec.lines if text in m]
    getattr(hl, "_VERSION_WARNED", {}).clear()
    hl.set_override_minutes(120)
    return rec


def _zone(dev_id=7, **states):
    base = {"setpointHeat": "16.0", "zoneMode": "temporary override",
            "zoneOverrideUntil": (house_now() + timedelta(minutes=90)).strftime(FMT),
            "lastSeen": house_now().strftime("%Y-%m-%d %H:%M:%S")}
    base.update(states)
    return types.SimpleNamespace(id=dev_id, name=f"Zone {dev_id}", states=base)


# ------------------------------------------ an exception is a refusal (108)

def test_an_exception_from_the_timed_action_is_a_refusal_for_that_cycle(hl, wire):
    wire.ramses.raises = RuntimeError("busy")
    zone = _zone()
    assert hl.send_setpoint(zone, 19.0) is False
    assert wire.permanent == [], "an exception is not proof that timed settings are unsupported"
    assert 7 not in hl._SENT
    reason = hl.last_refusal(zone)
    assert "RuntimeError" in reason and "busy" in reason


def test_the_next_cycle_tries_a_timed_setting_again(hl, wire):
    wire.ramses.raises = RuntimeError("busy")
    hl.send_setpoint(_zone(), 19.0)
    wire.ramses.raises = None
    assert hl.send_setpoint(_zone(), 19.0) is True
    assert wire.ramses.calls == [("setTemporarySetpoint", 7, {"setpoint": "19.00", "minutes": "120"})]
    assert wire.permanent == []


def test_a_lasting_exception_is_logged_once_with_the_real_exception(hl, wire):
    wire.ramses.raises = KeyError("zone table")
    zone, cache = _zone(), {"Bedroom 2": 16.0}
    for _ in range(3):
        hl.update_radiator_setpoint(zone, 19.0, 11, "Bedroom 2", cache, {}, [], [])
    warned = wire.said("not reaching Evohome")
    assert len(warned) == 1 and "KeyError" in warned[0] and "zone table" in warned[0]
    assert cache == {"Bedroom 2": 16.0}, "nothing was sent, so nothing is recorded"
    assert wire.said("Could not send a timed setpoint") == []


def test_an_end_time_setting_that_raises_is_a_refusal_too(hl, wire):
    wire.ramses.raises = RuntimeError("busy")
    assert hl.send_setpoint(_zone(), 12.0, until=UNTIL) is False
    assert wire.permanent == []
    wire.ramses.raises = None
    assert hl.send_setpoint(_zone(), 12.0, until=UNTIL) is True
    assert wire.ramses.calls == [("setTemporarySetpoint", 7, {"setpoint": "12.00", "until": UNTIL})]


def test_a_refusal_reply_is_still_read_as_a_refusal(hl, wire):
    wire.ramses.answer = {"accepted": False, "reason": "the gateway is offline"}
    assert hl.send_setpoint(_zone(), 19.0) is False
    assert hl.last_refusal(_zone()) == "the gateway is offline"
    assert wire.permanent == []


# ------------------------------------------ only a known-old RAMSES ESP goes permanent

def test_a_ramses_older_than_the_timed_action_gets_permanent_settings(hl, wire):
    wire.ramses.pluginVersion = "1.11.0"
    for dev_id in (7, 8, 9):
        assert hl.send_setpoint(_zone(dev_id), 19.0) is True
    assert wire.ramses.calls == []
    assert wire.permanent == [(7, 19.0), (8, 19.0), (9, 19.0)]
    warned = wire.said("1.11.0")
    assert len(warned) == 1 and "1.12.0 or later" in warned[0]
    assert hl.needs_override_refresh(_zone(zoneMode="permanent override")) is False


def test_a_ramses_older_than_end_times_gets_a_permanent_hold(hl, wire):
    wire.ramses.pluginVersion = "1.14.0"
    assert hl.send_setpoint(_zone(), 12.0, until=UNTIL) is True
    assert wire.permanent == [(7, 12.0)] and wire.ramses.calls == []
    assert any("1.15.0 or later" in m for m in wire.said("1.14.0"))
    assert hl.needs_override_refresh(_zone(zoneMode="permanent override"), until=UNTIL) is False


# ------------------------------------------ an unreadable version (148)

@pytest.mark.parametrize("version", ["1.20.0-beta", "1.20", " 1.19.3 "])
def test_a_version_with_extra_text_is_still_read(hl, wire, version):
    wire.ramses.pluginVersion = version
    assert hl.send_setpoint(_zone(), 12.0, until=UNTIL) is True
    assert wire.ramses.calls and wire.permanent == []
    assert wire.said("version") == []


def test_an_unreadable_version_prefers_a_timed_setting_and_says_so_once(hl, wire):
    wire.ramses.pluginVersion = "next"
    for _ in range(3):
        assert hl.send_setpoint(_zone(), 12.0, until=UNTIL) is True
    assert len(wire.ramses.calls) == 3 and wire.permanent == []
    warned = wire.said("version")
    assert len(warned) == 1 and "'next'" in warned[0]


# ------------------------------------------ enabled but not running (114)

@pytest.mark.parametrize("minutes, until", [(120, None), (0, None), (120, UNTIL)])
def test_enabled_but_not_running_is_a_refusal(hl, wire, minutes, until):
    hl.set_override_minutes(minutes)
    wire.ramses.running = False
    zone = _zone()
    assert hl.send_setpoint(zone, 19.0, until=until) is False
    assert wire.permanent == [] and wire.ramses.calls == []
    assert 7 not in hl._SENT
    assert hl.last_refusal(zone) == "the RAMSES ESP plugin is not running"


# ------------------------------------------ "reaching RAMSES ESP again" (145)

def test_the_ramses_line_waits_for_a_reply_read_and_accepted(hl, wire):
    wire.ramses.pluginVersion = "1.11.0"
    hl.send_setpoint(_zone(), 19.0)
    wire.ramses.pluginVersion = "1.19.3"
    wire.ramses.answer = {"accepted": False, "reason": "the gateway is offline"}
    assert hl.send_setpoint(_zone(), 19.0) is False
    assert wire.said("reaching RAMSES ESP again") == []
    wire.ramses.answer = {"accepted": True, "reason": ""}
    assert hl.send_setpoint(_zone(), 19.0) is True
    hl.send_setpoint(_zone(), 19.0)
    assert len(wire.said("reaching RAMSES ESP again")) == 1


# ------------------------------------------ "reaching Evohome again" (113)

def _outage_then_accepted(hl, wire, zone, cache):
    wire.ramses.answer = {"accepted": False, "reason": "the gateway is offline"}
    hl.update_radiator_setpoint(zone, 19.0, 11, "Bedroom 2", cache, {}, [], [])
    wire.ramses.answer = {"accepted": True, "reason": ""}
    hl.update_radiator_setpoint(zone, 19.0, 11, "Bedroom 2", cache, {}, [], [])
    assert wire.said("reaching Evohome again") == []


def test_a_same_temperature_renewal_is_not_proof_until_the_end_time_moves(hl, wire):
    """The room already showed 19 under its old override, and any report moves
    lastSeen. Only the new end time shows the controller took the renewal."""
    old_end = (house_now() + timedelta(minutes=50)).strftime(FMT)        # due for renewal
    zone, cache = _zone(setpointHeat="19.0", zoneOverrideUntil=old_end), {"Bedroom 2": 19.0}
    _outage_then_accepted(hl, wire, zone, cache)
    zone.states["lastSeen"] = (house_now() + timedelta(seconds=2)).strftime("%Y-%m-%d %H:%M:%S")
    hl.update_radiator_setpoint(zone, 19.0, 11, "Bedroom 2", cache, {}, [], [])
    assert wire.said("reaching Evohome again") == []
    zone.states["zoneOverrideUntil"] = (house_now() + timedelta(minutes=121)).strftime(FMT)
    hl.update_radiator_setpoint(zone, 19.0, 11, "Bedroom 2", cache, {}, [], [])
    assert len(wire.said("reaching Evohome again")) == 1


def test_the_right_temperature_in_the_wrong_mode_is_not_proof(hl, wire):
    zone, cache = _zone(), {"Bedroom 2": 16.0}
    _outage_then_accepted(hl, wire, zone, cache)
    zone.states.update({"setpointHeat": "19.0", "zoneMode": "permanent override",
                        "zoneOverrideUntil": (house_now() + timedelta(minutes=121)).strftime(FMT),
                        "lastSeen": (house_now() + timedelta(seconds=2)).strftime("%Y-%m-%d %H:%M:%S")})
    assert hl._recovery_confirmed(zone) is False
    zone.states["zoneMode"] = "temporary override"
    assert hl._recovery_confirmed(zone) is True


def test_an_end_time_hold_must_show_its_own_end_time(hl, wire):
    zone = _zone(setpointHeat="12.0", zoneOverrideUntil="")
    wire.ramses.answer = {"accepted": False, "reason": "the gateway is offline"}
    assert hl.send_setpoint(zone, 12.0, until=UNTIL) is False
    hl._report_refusal(zone)
    wire.ramses.answer = {"accepted": True, "reason": ""}
    assert hl.send_setpoint(zone, 12.0, until=UNTIL) is True
    hl._note_accepted_after_refusal(zone, 12.0)
    zone.states["lastSeen"] = (house_now() + timedelta(seconds=2)).strftime("%Y-%m-%d %H:%M:%S")
    zone.states["zoneOverrideUntil"] = "2026-11-02 08:00"
    assert hl._recovery_confirmed(zone) is False
    zone.states["zoneOverrideUntil"] = UNTIL
    assert hl._recovery_confirmed(zone) is True


# ------------------------------------------ no answer from a RAMSES ESP that answers (A2 N1)

def test_no_answer_from_a_ramses_that_always_answers_is_a_refusal(hl, wire):
    """Under Woad, a RAMSES ESP that stops between the running check and the action
    gives back None without raising. 1.18.0 and later always answer, so None means
    nothing was sent, and the room must not be recorded as set."""
    wire.ramses.answer = None
    zone = _zone()
    assert hl.send_setpoint(zone, 19.0) is False
    assert 7 not in hl._SENT
    assert "no answer" in hl.last_refusal(zone)


def test_no_answer_from_an_older_ramses_is_still_taken_as_sent(hl, wire):
    """1.12.0 to 1.17.x answer nothing, and that has always meant sent."""
    wire.ramses.pluginVersion = "1.17.2"
    wire.ramses.answer = None
    zone = _zone()
    assert hl.send_setpoint(zone, 19.0) is True
    assert hl._SENT[7][0] == 19.0
    assert hl.last_refusal(zone) is None


def test_no_answer_with_an_unreadable_version_is_taken_as_sent(hl, wire):
    """An unknown version is not known to answer, so no answer stays a send."""
    wire.ramses.pluginVersion = "next"
    wire.ramses.answer = None
    assert hl.send_setpoint(_zone(), 19.0) is True


# ------------------------------------------ one warning per kind of exception (A2 N2)

class _ZoneError(RuntimeError):
    pass


def test_an_exception_naming_each_zone_warns_once_not_once_per_room(hl, wire):
    """The latch used to hold one reason text for all rooms. An exception whose text
    named the zone alternated between rooms, so the warning came back for every room
    at every cycle."""
    cache = {}
    for cycle in range(3):
        for dev_id, room in ((7, "Bedroom 2"), (8, "Bedroom 3"), (9, "Office")):
            wire.ramses.raises = _ZoneError(f"zone {dev_id} has no address")
            hl.update_radiator_setpoint(_zone(dev_id), 19.0, 11, room, cache, {}, [], [])
    warned = wire.said("not reaching Evohome")
    assert len(warned) == 1
    assert "_ZoneError" in warned[0] and "zone 7 has no address" in warned[0], \
        "the first one is logged with its full text"


def test_a_different_kind_of_exception_is_warned_about_again(hl, wire):
    cache = {}
    wire.ramses.raises = _ZoneError("zone 7 has no address")
    hl.update_radiator_setpoint(_zone(7), 19.0, 11, "Bedroom 2", cache, {}, [], [])
    wire.ramses.raises = KeyError("zone table")
    hl.update_radiator_setpoint(_zone(8), 19.0, 11, "Bedroom 3", cache, {}, [], [])
    warned = wire.said("not reaching Evohome")
    assert len(warned) == 2 and "KeyError" in warned[1]


def test_a_refusal_reply_still_latches_on_its_reason(hl, wire):
    cache = {}
    wire.ramses.answer = {"accepted": False, "reason": "the gateway is offline"}
    for dev_id, room in ((7, "Bedroom 2"), (8, "Bedroom 3")):
        hl.update_radiator_setpoint(_zone(dev_id), 19.0, 11, room, cache, {}, [], [])
    wire.ramses.answer = {"accepted": False, "reason": "the setpoint is not a number"}
    hl.update_radiator_setpoint(_zone(9), 19.0, 11, "Office", cache, {}, [], [])
    warned = wire.said("not reaching Evohome")
    assert len(warned) == 2 and "not a number" in warned[1]
