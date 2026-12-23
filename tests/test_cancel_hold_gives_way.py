#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_cancel_hold_gives_way.py
# Description: The 12-degree hold after Cancel Timed Boost is a hold like a plan, not a
#              rule above the others. A change made by hand after the cancel gets its
#              hour, Away and a boost end the hold, a refused send is reported, and a
#              cancel with no boost running changes nothing. Rooms nobody touched stay at
#              12. The Heating page uses the same rules. No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import json
import threading
import time
import types
from datetime import datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"
ROOM   = "Bedroom 2"
PLAN   = 20.0


def _london(epoch):
    return datetime.fromtimestamp(epoch, LONDON).strftime(STAMP)


class Zone:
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
    latches = (hl._MANUAL_ANNOUNCED, hl._WINDOW_OVERRIDE_ANNOUNCED, hl._ZONE_STALE_LATCH)
    for latch in latches:
        latch.clear()
    now = time.time()
    # Cancel Timed Boost was given ten minutes ago; the hold runs for another hour.
    yield types.SimpleNamespace(sent=sent, lines=lines, now=now, since=now - 600,
                                holds={str(hl.DEV_BEDROOM_2_ID): now + 3600})
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)
    for latch in latches:
        latch.clear()


def _zone(hl, indigo_mod, rig, **states):
    base = {"temperatureInput1": "19.0", "setpointHeat": "12.0",
            "zoneMode": "temporary override",
            "temperatureSeenEpoch": int(rig.now - 60)}
    base.update(states)
    zone = Zone(hl.DEV_BEDROOM_2_ID, **base)
    indigo_mod.devices[zone.id] = zone
    # The plugin's own 12 went out at the cancel.
    hl.note_sent(zone, 12.0, when=datetime.fromtimestamp(rig.since, LONDON).replace(tzinfo=None),
                 epoch=rig.since, mode="temporary override")
    return zone


def _hand(rig, minutes_after_cancel, source="manual", value="18.0",
          mode="permanent override"):
    when = rig.since + minutes_after_cancel * 60
    return dict(setpointHeat=value, zoneMode=mode, setpointSource=source,
                setpointChangedAt=_london(when), setpointChangedAtEpoch=int(when))


def _run(hl, rig, zone, windows=(), **kw):
    hl.process_room_temperature(
        room_name=ROOM, room_schedule=[PLAN] * 24, window_devices=list(windows),
        ha_device_id=zone.id, current_hour=12, current_minute=5, current_outdoor_temp=5.0,
        last_setpoints={}, last_messages={}, log_buffer=[], changes_buffer=[],
        overheat_monitor=None, cancel_boost_holds=rig.holds,
        cancel_boost_since=rig.since, **kw)


# ---------------------------------------------------------------------------
# The rooms
# ---------------------------------------------------------------------------
def test_a_room_nobody_touched_is_held_at_twelve(hl, indigo_mod, rig):
    zone = _zone(hl, indigo_mod, rig, setpointHeat="20.0")
    _run(hl, rig, zone)
    assert rig.sent == [12.0]
    assert str(zone.id) in rig.holds


def test_a_room_already_at_twelve_is_left_there(hl, indigo_mod, rig):
    # The rig sends permanent settings (no timed overrides), so a held room shows one.
    zone = _zone(hl, indigo_mod, rig, zoneMode="permanent override")
    _run(hl, rig, zone)
    assert rig.sent == []
    assert str(zone.id) in rig.holds


@pytest.mark.parametrize("source", ["manual", "indigo"])
def test_a_change_made_by_hand_after_the_cancel_gets_its_hour(hl, indigo_mod, rig, source):
    """Findings 1, 4, 8 and 20: it used to be put back to 12 within five minutes."""
    zone = _zone(hl, indigo_mod, rig, **_hand(rig, 5, source=source))
    _run(hl, rig, zone)
    _run(hl, rig, zone)
    assert rig.sent == []
    assert str(zone.id) not in rig.holds
    said = [msg for msg, _ in rig.lines if "by hand" in msg]
    assert len(said) == 1 and said[0].startswith(f"{ROOM} was set to 18 degrees by hand")


def test_after_its_hour_the_room_goes_back_to_its_plan_not_to_twelve(hl, indigo_mod, rig):
    rig.since -= 2 * 3600
    zone = _zone(hl, indigo_mod, rig, **_hand(rig, 30))     # changed 90 minutes ago
    _run(hl, rig, zone)
    assert rig.sent == [PLAN]
    assert str(zone.id) not in rig.holds


def test_a_change_made_before_the_cancel_is_replaced_by_twelve(hl, indigo_mod, rig):
    """The cancel is the newer instruction, as a boost started after a change is."""
    zone = _zone(hl, indigo_mod, rig, **_hand(rig, -5))
    _run(hl, rig, zone)
    assert rig.sent == [12.0]
    assert str(zone.id) in rig.holds


def test_away_ends_the_hold(hl, indigo_mod, rig):
    zone = _zone(hl, indigo_mod, rig)
    _run(hl, rig, zone, is_away=True)
    assert rig.sent == [hl.AWAY_TEMP]
    assert str(zone.id) not in rig.holds


def test_the_boost_variable_ends_the_hold(hl, indigo_mod, rig):
    zone = _zone(hl, indigo_mod, rig)
    _run(hl, rig, zone, is_boost=True)
    assert rig.sent == [22.0]
    assert str(zone.id) not in rig.holds


def test_an_open_window_still_wins_and_the_hold_comes_back_after(hl, indigo_mod, rig):
    zone = _zone(hl, indigo_mod, rig, setpointHeat="20.0")
    indigo_mod.devices[hl.DEV_BEDROOM_2_WINDOW_ID] = Zone(hl.DEV_BEDROOM_2_WINDOW_ID,
                                                          contact=False)
    _run(hl, rig, zone, windows=(hl.DEV_BEDROOM_2_WINDOW_ID,))
    assert rig.sent == [hl.RADIATORS_OFF_TEMP]
    indigo_mod.devices[hl.DEV_BEDROOM_2_WINDOW_ID].states["contact"] = True
    _run(hl, rig, zone, windows=(hl.DEV_BEDROOM_2_WINDOW_ID,))
    assert rig.sent[-1] == 12.0


def test_a_refused_twelve_is_reported_once_and_tried_again(hl, indigo_mod, rig, monkeypatch):
    """Findings 32 and 119: the hold retried every cycle in silence."""
    zone = _zone(hl, indigo_mod, rig, setpointHeat="20.0")
    monkeypatch.setattr(hl, "_ramses_running", lambda: False)
    tried = []
    real_send = hl.send_setpoint

    def counting_send(dev, value, **kw):
        tried.append(value)
        return real_send(dev, value, **kw)
    monkeypatch.setattr(hl, "send_setpoint", counting_send)
    for _ in range(3):
        _run(hl, rig, zone)
    assert tried == [12.0, 12.0, 12.0]
    said = [msg for msg, level in rig.lines if level == "WARNING"]
    assert said == ["Radiator settings are not reaching Evohome: the RAMSES ESP plugin is "
                    "not running. Each room is tried again every cycle."]
    assert str(zone.id) in rig.holds


def test_the_end_of_a_refusal_is_said_once_the_controller_takes_the_twelve(
        hl, indigo_mod, rig, monkeypatch):
    zone = _zone(hl, indigo_mod, rig, setpointHeat="20.0")
    monkeypatch.setattr(hl, "_ramses_running", lambda: False)
    _run(hl, rig, zone)
    monkeypatch.setattr(hl, "_ramses_running", lambda: True)
    _run(hl, rig, zone)
    assert rig.sent == [12.0]
    # The controller shows the permanent 12 itself, mode as well as temperature
    # (review 07-12-2026, finding 113), and reports after the send.
    zone.states["setpointHeat"] = "12.0"
    zone.states["zoneMode"] = "permanent override"
    zone.states["lastSeen"] = _london(time.time() + 1)
    _run(hl, rig, zone)
    assert [msg for msg, _ in rig.lines if "reaching Evohome again" in msg] == [
        "Radiator settings are reaching Evohome again."]


# ---------------------------------------------------------------------------
# The plugin
# ---------------------------------------------------------------------------
def _controller(plugin_mod, active=True):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p._cycle_lock = threading.Lock()
    p.pluginPrefs = {}
    p.store = {"timed_boost_active": active, "timed_boost_hours": 1 if active else 0,
               "timed_boost_expiry": None, "en_suite_morning_active": False,
               "last_setpoints": {}, "last_messages": {}, "cycle_requests": 0}
    p._save_state = Mock()
    p._save_setpoint_cache = Mock()
    p._fire_event = Mock()
    p._summer_lockout_active = lambda: False
    p._away_mode_on = lambda: False
    return p


@pytest.fixture
def said(plugin_mod, monkeypatch):
    lines = []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    return lines


def test_cancel_with_no_boost_running_changes_nothing(hl, plugin_mod, said, monkeypatch):
    """Findings 27 and 120: it used to turn the whole house down to 12."""
    p = _controller(plugin_mod, active=False)
    send = Mock()
    monkeypatch.setattr(hl, "send_setpoint", send)
    p.actionCancelTimedBoost(None)
    send.assert_not_called()
    assert not p.store.get("cancel_boost_holds")
    assert said == [("[TimedBoost] No timed boost is running, so nothing was cancelled.",
                     "INFO")]
    p._fire_event.assert_not_called()


def test_cancel_during_the_summer_shut_off_holds_nothing(hl, plugin_mod, said, monkeypatch):
    p = _controller(plugin_mod)
    p._summer_lockout_active = lambda: True
    send = Mock()
    monkeypatch.setattr(hl, "send_setpoint", send)
    p.actionCancelTimedBoost(None)
    send.assert_not_called()
    assert not p.store.get("cancel_boost_holds")
    assert p.store["timed_boost_active"] is False
    assert "summer shut-off is on" in said[-1][0]
    p._fire_event.assert_called_once_with("timedBoostEnded")


def test_cancel_with_away_on_holds_nothing(hl, plugin_mod, said, monkeypatch):
    p = _controller(plugin_mod)
    p._away_mode_on = lambda: True
    send = Mock()
    monkeypatch.setattr(hl, "send_setpoint", send)
    p.actionCancelTimedBoost(None)
    send.assert_not_called()
    assert not p.store.get("cancel_boost_holds")
    assert "Away is on" in said[-1][0]


def test_cancel_records_when_it_was_given(hl, plugin_mod, said, monkeypatch, indigo_mod):
    p = _controller(plugin_mod)
    ids = plugin_mod.ALL_RADIATOR_IDS
    monkeypatch.setattr(hl, "send_setpoint", Mock(return_value=True))
    monkeypatch.setattr(indigo_mod, "devices", {i: Zone(i) for i in ids})
    monkeypatch.setattr(plugin_mod, "_room_plans", lambda: [(i, str(i), [16] * 24) for i in ids])
    before = time.time()
    p.actionCancelTimedBoost(None)
    assert len(p.store["cancel_boost_holds"]) == len(plugin_mod.ALL_RADIATOR_IDS)
    assert before <= p.store["cancel_boost_since"] <= time.time()


def _with_holds(plugin_mod, since):
    p = _controller(plugin_mod, active=False)
    key = str(plugin_mod.ALL_RADIATOR_IDS[0])
    p.store.update(cancel_boost_holds={key: time.time() + 3600}, cancel_boost_since=since,
                   is_boost=False, boost_var_read=True, boost_started=None)
    return p


def test_the_boost_variable_going_on_after_the_cancel_ends_every_hold(plugin_mod, said):
    p = _with_holds(plugin_mod, time.time() - 600)
    p.store["is_boost"] = True
    p._note_boost_variable(was_boost=False)
    assert p.store["cancel_boost_holds"] == {}
    assert p.store["cancel_boost_since"] is None
    assert said[-1][0] == ("[TimedBoost] The Boost variable is set to yes, so the 12-degree "
                           "hold from Cancel Timed Boost has ended and the rooms go back to "
                           "their plans, with the boosted rooms at their boost temperature.")


def test_a_boost_variable_already_on_before_the_cancel_leaves_the_holds(plugin_mod, said):
    """The boosted rooms keep their boost in the room rules; the rest stay held."""
    p = _with_holds(plugin_mod, time.time() - 600)
    p.store.update(is_boost=True, boost_started=time.time() - 3600)
    p._note_boost_variable(was_boost=True)
    assert p.store["cancel_boost_holds"]


def test_away_coming_on_ends_every_hold(plugin_mod, said, monkeypatch):
    p = _with_holds(plugin_mod, time.time() - 600)
    values = {plugin_mod.VAR_HOME_AWAY_ID: " True "}
    monkeypatch.setattr(plugin_mod, "get_variable_value",
                        lambda var, default=None: values.get(var, default))
    p._read_mode_variables()
    assert p.store["is_away"] is True
    assert p.store["cancel_boost_holds"] == {}
    assert any("Away is on, so the 12-degree hold" in msg for msg, _ in said)


def test_the_cancel_time_survives_a_restart(plugin_mod, tmp_path):
    p = _with_holds(plugin_mod, time.time() - 600)
    p.data_dir = str(tmp_path)
    plugin_mod.Plugin._save_state_locked(p)
    saved = json.loads((tmp_path / "plugin_state.json").read_text())
    assert saved["cancel_boost_since"] == p.store["cancel_boost_since"]
    q = _controller(plugin_mod, active=False)
    q.data_dir = str(tmp_path)
    (tmp_path / "setpoint_cache.json").write_text("{}")
    q._load_setpoint_cache = lambda path: None
    plugin_mod.Plugin._load_state(q)
    assert q.store["cancel_boost_since"] == p.store["cancel_boost_since"]


# ---------------------------------------------------------------------------
# The Heating page
# ---------------------------------------------------------------------------
def test_the_page_uses_the_same_rules(hl, plugin_mod, indigo_mod, rig, monkeypatch):
    """Finding 31: a room under the cancel hold or with its window open was listed as
    held by hand."""
    plans = [(hl.DEV_BEDROOM_1_ID, "Bedroom 1", [PLAN] * 24),
             (hl.DEV_BEDROOM_2_ID, "Bedroom 2", [PLAN] * 24),
             (hl.DEV_BEDROOM_3_ID, "Bedroom 3", [PLAN] * 24)]
    monkeypatch.setattr(plugin_mod, "_room_plans", lambda: plans)
    devices = {}
    ids = {room: dev_id for dev_id, room, _plan in plans}

    def zone_for(room, **states):
        z = Zone(ids[room], **states)
        devices[z.id] = z
        return z
    before = _hand(rig, -5)
    after  = _hand(rig, 5)
    zone_for("Bedroom 1", **before)                 # under the hold, changed before it
    zone_for("Bedroom 2", **after)                  # changed after the cancel: held
    zone_for("Bedroom 3", **after)                  # held by hand, but its window is open
    devices[hl.DEV_BEDROOM_3_WINDOW_ID] = Zone(hl.DEV_BEDROOM_3_WINDOW_ID, contact=False)
    monkeypatch.setattr(indigo_mod, "devices", devices)
    p = _controller(plugin_mod, active=False)
    p.store.update(cancel_boost_since=rig.since, is_boost=False, is_away=False,
                   cancel_boost_holds={str(ids["Bedroom 1"]): rig.now + 3600,
                                       str(ids["Bedroom 2"]): rig.now + 3600})
    held = p._current_hand_holds()
    assert set(held) == {str(ids["Bedroom 2"])}


def test_in_the_summer_shut_off_an_open_window_ends_no_hold(hl, plugin_mod, indigo_mod, rig, monkeypatch):
    """The shut-off looks at no window, so a radiator turned up by hand has its hour with
    the window open too (1.36.0): it was listed as held by nobody, with no end."""
    plans = [(hl.DEV_BEDROOM_3_ID, "Bedroom 3", [PLAN] * 24)]
    monkeypatch.setattr(plugin_mod, "_room_plans", lambda: plans)
    monkeypatch.setattr(indigo_mod, "devices", {
        hl.DEV_BEDROOM_3_ID: Zone(hl.DEV_BEDROOM_3_ID, **_hand(rig, 5)),
        hl.DEV_BEDROOM_3_WINDOW_ID: Zone(hl.DEV_BEDROOM_3_WINDOW_ID, contact=False)})
    p = _controller(plugin_mod, active=False)
    p.store.update(is_boost=False, is_away=False)
    for summer, held in ((False, set()), (True, {str(hl.DEV_BEDROOM_3_ID)})):
        p._summer_lockout_active = lambda on=summer: on
        assert set(p._current_hand_holds()) == held
