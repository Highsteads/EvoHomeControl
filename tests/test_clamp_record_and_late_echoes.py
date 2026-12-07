#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_clamp_record_and_late_echoes.py
# Description: The record of a setting the Evohome controller capped at a zone's own
#              maximum (audit of batch A3, N1 and N2, and its test gaps M8 and M35).
#              - The late echo of an earlier send of ours is never a cap: an hourly
#                renewal of 20 answered just after a boost of 22 no longer stops the boost.
#              - A cap record ends when the zone shows the temperature sent, or when a
#                setting of another temperature is accepted; a renewal of the same
#                temperature keeps it. A cap found again is said again.
#              - A real cap answered up to 120 seconds after the send is recognised and
#                not sent again every cycle until its renewal.
#              - After a restart, the restored kind of the last send lets a cap be told.
#              - A cap reported before RAMSES ESP stamps it is not a hand change.
#              Drives the real send path, hand-hold check and radiator update with no
#              Indigo server.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import test_evohome_clamped_setting as _clamped
from test_evohome_clamped_setting import PLAN, ROOM, Zone, _echo, _now, _our_end, _send

wire = _clamped.wire                    # the same stand-ins for RAMSES ESP and the clock

SAID = "Evohome holds"


def _update(hl, zone, value, cache_value):
    hl.update_radiator_setpoint(zone, value, 12, ROOM, {ROOM: cache_value}, {}, [], [])


def test_a_late_echo_of_an_earlier_send_is_not_a_cap(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", setpointHeat="20.0")
    renewal = _send(hl, wire, zone, 20.0)          # the hour's renewal of the plan's 20
    wire.clock += 5
    boost = _send(hl, wire, zone, 22.0)            # a boost asked for 5 s later
    # The renewal's own report, late from RAMSES ESP's paced queue, stamped after the boost.
    _echo(zone, 20.0, "indigo", boost + 4, _our_end(renewal))
    wire.clock = boost + 10
    assert hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire)) is False
    assert hl._CLAMPED == {}, "an echo of our own 20 is not Evohome capping 22"
    assert not [m for m in wire.lines if SAID in m]
    calls = len(wire.ramses.calls)
    wire.clock = boost + 300                       # the next heating check
    _update(hl, zone, 22.0, 22.0)
    assert len(wire.ramses.calls) == calls + 1, "the boost is sent again"
    assert wire.ramses.calls[-1][2]["setpoint"] == "22.00"


def test_a_cap_record_ends_once_the_zone_shows_the_send(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", sent + 3, _our_end(sent))
    wire.clock = sent + 60
    hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire))
    assert hl._CLAMPED == {zone.id: (22.0, 21.0)}
    _echo(zone, 22.0, "indigo", sent + 90, _our_end(sent))   # the zone limit was lifted
    wire.clock = sent + 120
    assert hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire)) is False
    assert hl._CLAMPED == {}
    assert hl._clamped_at(zone, 22.0, 21.0) is False
    # Capped again at the next renewal: recorded and said again.
    wire.clock = sent + 3600
    renewed = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", renewed + 2, _our_end(renewed))
    wire.clock = renewed + 30
    hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire))
    assert hl._CLAMPED == {zone.id: (22.0, 21.0)}
    assert len([m for m in wire.lines if SAID in m]) == 2


def test_a_send_of_another_temperature_ends_the_record_and_a_renewal_keeps_it(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    _echo(zone, 21.0, "indigo", sent + 3, _our_end(sent))
    wire.clock = sent + 60
    hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire))
    wire.clock = sent + 3600
    _send(hl, wire, zone, 22.0)                    # the renewal of the same 22
    assert hl._CLAMPED == {zone.id: (22.0, 21.0)}
    wire.clock += 300
    _send(hl, wire, zone, 18.0)                    # the plan drops to 18
    assert hl._CLAMPED == {}
    assert hl._CLAMP_ANNOUNCED == {}


def test_a_real_cap_answered_90_seconds_later_is_kept_and_not_resent(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0", setpointHeat="19.0")
    sent = _send(hl, wire, zone, 22.0)             # no earlier send of 20 on record
    _echo(zone, 20.0, "indigo", sent + 90, _our_end(sent))
    wire.clock = sent + 120
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is None
    assert hl.check_manual_hold(ROOM, zone, PLAN, now=_now(wire)) is False
    assert hl._CLAMPED == {zone.id: (22.0, 20.0)}
    calls = len(wire.ramses.calls)
    for minutes in (5, 10, 30, 55):
        wire.clock = sent + minutes * 60
        _update(hl, zone, 22.0, 22.0)
    assert len(wire.ramses.calls) == calls, "not sent again every cycle"
    wire.clock = sent + 65 * 60                    # its renewal falls due
    _update(hl, zone, 22.0, 22.0)
    assert len(wire.ramses.calls) == calls + 1
    assert hl._CLAMPED == {zone.id: (22.0, 20.0)}, "a renewal of the same 22 keeps it"


def test_a_cap_is_told_after_a_restart(hl, wire):
    """restore_sent refills the kind of each zone's latest send (audit of batch A1, N2):
    without it a cap answered just after a restart is taken for a person's change."""
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    sent = _send(hl, wire, zone, 22.0)
    saved, recent = hl.sent_snapshot(), hl.recent_snapshot()
    for record in (hl._SENT, hl._SENT_RECENT, hl._LAST_KIND):
        record.clear()
    hl.restore_sent(saved, recent)
    assert hl._LAST_KIND.get(zone.id, {}).get("mode") == "temporary override"
    _echo(zone, 21.0, "indigo", sent + 3, _our_end(sent))
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is None
    assert hl._CLAMPED == {zone.id: (22.0, 21.0)}


def test_a_cap_seen_before_its_stamp_is_not_a_hand_change(hl, wire):
    """The cap can show in setpointHeat before RAMSES ESP stamps the change (the move
    _own_move judges): with the cap on record it is our own setting, not a person's."""
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    _echo(zone, 19.0, "indigo", wire.clock - 3 * 3600, _our_end(wire.clock))
    wire.clock += 60
    hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire))       # the stamp is seen at 19
    sent = _send(hl, wire, zone, 22.0)
    hl._CLAMPED[zone.id] = (22.0, 21.0)        # what the stamped report of the last hour left
    zone.states["setpointHeat"] = "21.0"       # the controller's answer, not yet stamped
    wire.clock = sent + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire)) is None
