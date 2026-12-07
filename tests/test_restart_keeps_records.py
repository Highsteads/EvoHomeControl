#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_restart_keeps_records.py
# Description: What a restart must not forget, and the echo rules around it (audit of
#              batch A1, N2, N3 and N5; review 07-12-2026, findings 56, 57 and 130).
#              - The recent sends and the setting each zone last showed are saved with the
#                setpoint cache, so a late echo of an earlier send, or a move RAMSES ESP
#                has not stamped, is judged after a restart as it was before it.
#              - A stamped echo must match the send's mode and end time as well as its
#                temperature: a person's timed setting at the same temperature is theirs.
#              - The 15-minute echo window: just inside is ours, just past is a change.
#              - A hold dropped during a heating pass is saved; a cancel with no boost
#                running builds no holds.
#              - A running timed boost and a drying run come back from plugin_state.json
#                as they were; a boost that ran out while stopped does not.
#              - The En Suite sensor is judged by its own last report.
#              Drives the real send path, save and load. Every send is stubbed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import json
import math
import os
import threading
import time
import types
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from house_clock import house_now
from scratch_folders import INSTALL_FOLDER, scratch_dir

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"
ROOM   = "Bedroom 2"
PLAN   = [21.0] * 24


class _Ramses:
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
        log=lambda msg, level=None, **k: rec.lines.append(str(msg).split("] ", 1)[-1]),
        getInstallFolderPath=lambda: INSTALL_FOLDER,
        getPlugin=lambda pid: rec.ramses))
    monkeypatch.setattr(hl.time, "time", lambda: rec.clock)
    hl._MANUAL_ANNOUNCED.clear()
    hl.set_override_minutes(120)
    yield rec
    hl._MANUAL_ANNOUNCED.clear()


def _london(epoch, fmt=STAMP):
    return datetime.fromtimestamp(epoch, LONDON).strftime(fmt)


def _end(sent_epoch, minutes=120):
    """The end time RAMSES ESP gives a timed setting: the next whole minute after the
    send plus its length, as house wall-clock text."""
    return _london(math.ceil((sent_epoch + minutes * 60) / 60.0) * 60, "%Y-%m-%d %H:%M")


def _send(hl, wire, zone, value, at):
    wire.clock = at
    assert hl.send_setpoint(zone, value) is True
    return at


def _stamp(zone, value, source, epoch, until, mode="temporary override"):
    zone.states.update(setpointHeat=str(value), setpointSource=source, zoneMode=mode,
                       zoneOverrideUntil=until, setpointChangedAt=_london(epoch),
                       setpointChangedAtEpoch=int(epoch))


def _now(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc)


def _forget(hl):
    """What a restart loses from memory."""
    for record in (hl._SENT, hl._SENT_RECENT, hl._LAST_KIND, hl._SEEN_SETTING):
        record.clear()


def _bare(plugin_mod, data_dir, store=None, prefs=None):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = dict(prefs or {})
    p.store = {"timed_boost_active": False, "en_suite_morning_active": False,
               "last_setpoints": {}, "last_messages": {}}
    p.store.update(store or {})
    p.data_dir = data_dir
    p.weather  = None
    p.overheat = None
    return p


def _restart(hl, plugin_mod, old):
    """Save the setpoint cache and plugin_state.json as the old instance would, forget
    the memory records, and load both into a new instance."""
    old._save_setpoint_cache()
    old._save_state()
    _forget(hl)
    new = _bare(plugin_mod, old.data_dir, prefs=old.pluginPrefs)
    new._load_state()
    return new


# ---------------------------------------------------------------------------
# N2: a restart keeps the recent sends and the settings each zone last showed
# ---------------------------------------------------------------------------
def test_a_late_echo_of_an_earlier_send_is_ours_after_a_restart(hl, plugin_mod, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    t0 = float(int(wire.clock))
    _send(hl, wire, zone, 20.0, t0)
    _send(hl, wire, zone, 21.0, t0 + 60)
    _restart(hl, plugin_mod, _bare(plugin_mod, scratch_dir("restart-")))
    # The controller's report of the first send arrives late, after the restart.
    _stamp(zone, 20.0, "indigo", t0 + 120, _end(t0))
    wire.clock = t0 + 180
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire.clock)) is None


def test_a_move_first_seen_before_a_restart_keeps_its_moment(hl, plugin_mod, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    t0 = float(int(wire.clock))
    _send(hl, wire, zone, 21.0, t0)
    _stamp(zone, 21.0, "indigo", t0 + 5, _end(t0))
    hl.manual_hold_end_epoch(zone, PLAN, now=_now(t0 + 60))       # the stamp is seen
    zone.states["setpointHeat"] = "24.0"                          # moved, not stamped
    first_seen = t0 + 300
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(first_seen)) == pytest.approx(
        first_seen + 3600, abs=1)
    _restart(hl, plugin_mod, _bare(plugin_mod, scratch_dir("restart-")))
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(t0 + 900)) == pytest.approx(
        first_seen + 3600, abs=1)


def test_an_older_cache_without_the_new_records_still_loads(hl, plugin_mod, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    _send(hl, wire, zone, 21.0, float(int(wire.clock)))
    folder = scratch_dir("restart-")
    with open(os.path.join(folder, "setpoint_cache.json"), "w", encoding="utf-8") as f:
        json.dump({"setpoints": {ROOM: 21.0}, "messages": {ROOM: 11},
                   "sent": hl.sent_snapshot()}, f)
    _forget(hl)
    p = _bare(plugin_mod, folder)
    p._load_state()
    assert hl._SENT[zone.id][0] == 21.0
    assert [r[0] for r in hl._SENT_RECENT[zone.id]] == [21.0]
    assert zone.id not in hl._LAST_KIND, "a kind not on record is not made up"
    assert not [m for m in wire.lines if "could not be" in m]


def test_junk_in_the_saved_records_is_skipped(hl, plugin_mod, wire):
    hl.restore_sent({"7": [19.0, "2026-12-07T10:00:00", 1765101600.0]},
                    {"7": [["x", 1, None, None], [19.0, 1765101600.0, "odd", {"mode": "x"}]]})
    hl.restore_seen({"7": {"stamp": ["a"]}, "8": "junk",
                     "9": {"stamp": ["1", "t"], "value": "18.5", "moved": None}})
    assert hl._SENT_RECENT[7] == [(19.0, 1765101600.0, None, None)]
    assert 7 not in hl._LAST_KIND
    assert set(hl._SEEN_SETTING) == {9}


# ---------------------------------------------------------------------------
# N3: a stamped echo must be the whole setting we sent
# ---------------------------------------------------------------------------
def test_a_persons_timed_setting_at_a_temperature_we_sent_is_theirs(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    t0 = float(int(wire.clock))
    _send(hl, wire, zone, 20.0, t0)
    _send(hl, wire, zone, 21.0, t0 + 60)
    # Five minutes later a person sets 20 for 45 minutes through RAMSES ESP's action.
    made = t0 + 300
    _stamp(zone, 20.0, "indigo", made, _end(made, 45))
    wire.clock = made + 60
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire.clock)) == pytest.approx(
        made + 3600, abs=1)


def test_the_late_echo_with_our_end_time_is_still_ours(hl, wire):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    t0 = float(int(wire.clock))
    _send(hl, wire, zone, 20.0, t0)
    _send(hl, wire, zone, 21.0, t0 + 60)
    _stamp(zone, 20.0, "indigo", t0 + 300, _end(t0))
    wire.clock = t0 + 360
    assert hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire.clock)) is None


# ---------------------------------------------------------------------------
# N5: the 15-minute echo window, the saved dropped hold, the cancel with no boost
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("after, ours", [(899, True), (900, True), (901, False),
                                         (1200, False)])
def test_the_fifteen_minute_echo_window(hl, wire, after, ours):
    zone = Zone(hl.DEV_BEDROOM_2_ID, temperatureInput1="19.0")
    t0 = float(int(wire.clock))
    _send(hl, wire, zone, 20.0, t0)
    _send(hl, wire, zone, 21.0, t0 + 60)
    _stamp(zone, 20.0, "indigo", t0 + after, _end(t0))
    wire.clock = t0 + after + 30
    held = hl.manual_hold_end_epoch(zone, PLAN, now=_now(wire.clock))
    assert (held is None) is ours


def test_a_hold_dropped_during_a_pass_is_saved(hl, plugin_mod, monkeypatch):
    dropped = str(hl.DEV_BEDROOM_2_ID)
    kept    = str(hl.DEV_BATHROOM_ID)

    class _Plans:
        TIMED_BOOST_ROOMS = set()

        def __getattr__(self, name):
            return [20.0] * 24

    def _room(**kw):
        # Stands in for process_room_temperature ending Bedroom 2's hold (Away, a boost,
        # a change made by hand or its time being up).
        if kw["room_name"] == ROOM:
            kw["cancel_boost_holds"].pop(dropped, None)

    monkeypatch.setattr(plugin_mod, "schedules", _Plans())
    monkeypatch.setattr(plugin_mod, "process_room_temperature", _room)
    p = _bare(plugin_mod, scratch_dir("holds-"), store={
        "is_guest_2": False, "is_guest_3": False, "is_away": False, "is_boost": False,
        "is_both_out": False, "log_buffer": [], "changes_buffer": [],
        "cancel_boost_holds": {dropped: time.time() + 3600, kept: time.time() + 3600},
        "cancel_boost_since": time.time() - 600})
    p._process_all_rooms(12, 5, 0.0, 5.0, 5)
    with open(os.path.join(p.data_dir, "plugin_state.json"), encoding="utf-8") as f:
        saved = json.load(f)
    assert set(saved["cancel_boost_holds"]) == {kept}


def test_a_cancel_with_no_boost_running_builds_no_holds(hl, plugin_mod, monkeypatch):
    """Audit of batch A1, N5 (mutation M2): asserted directly, not through a stub error."""
    monkeypatch.setattr(plugin_mod, "_room_plans",
                        lambda: ((hl.DEV_BEDROOM_2_ID, ROOM, [20.0] * 24),))
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    send = Mock(return_value=True)
    monkeypatch.setattr(hl, "send_setpoint", send)
    p = _bare(plugin_mod, scratch_dir("cancel-"), store={"timed_boost_hours": 0,
                                                         "timed_boost_expiry": None,
                                                         "cycle_requests": 0})
    p._cycle_lock = threading.Lock()
    p._save_state = Mock()
    p._save_setpoint_cache = Mock()
    p._fire_event = Mock()
    p._summer_lockout_active = lambda: False
    p._away_mode_on = lambda: False
    p.actionCancelTimedBoost(None)
    assert p.store.get("cancel_boost_holds", {}) == {}
    assert p.store.get("cancel_boost_since") is None
    send.assert_not_called()
    p._save_state.assert_not_called()


# ---------------------------------------------------------------------------
# Finding 130: a running timed boost across a restart
# ---------------------------------------------------------------------------
def _boost_store(plugin_mod, hours, ends_in_minutes):
    """A timed boost as the plugin keeps it: the expiry as an aware datetime and the
    start as seconds since the epoch."""
    now = plugin_mod._now_aware()
    return {"timed_boost_active": True, "timed_boost_hours": hours,
            "timed_boost_expiry": now + timedelta(minutes=ends_in_minutes),
            "timed_boost_started": now.timestamp() - (hours * 60 - ends_in_minutes) * 60}


def test_a_running_timed_boost_comes_back_after_a_restart(hl, plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    old = _bare(plugin_mod, scratch_dir("boost-"), store=_boost_store(plugin_mod, 2, 90))
    new = _restart(hl, plugin_mod, old)
    assert new.store.get("timed_boost_active") is True
    assert new.store["timed_boost_expiry"] == old.store["timed_boost_expiry"]
    assert new.store["timed_boost_started"] == old.store["timed_boost_started"]
    assert new.store["timed_boost_hours"] == 2


def test_a_boost_that_ran_out_while_stopped_is_not_restored(hl, plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    old = _bare(plugin_mod, scratch_dir("boost-"), store=_boost_store(plugin_mod, 1, -60))
    new = _restart(hl, plugin_mod, old)
    assert new.store.get("timed_boost_active") is False
    assert new.store.get("timed_boost_expiry") is None


# ---------------------------------------------------------------------------
# Finding 56: a restored drying run keeps the temperature it started with
# ---------------------------------------------------------------------------
def _drying_store(temp):
    return {"en_suite_drying_active": True,
            "en_suite_drying_started": datetime.now().isoformat(timespec="seconds"),
            "en_suite_drying_start_humidity": 80.0, "en_suite_drying_temp": temp,
            "en_suite_drying_manual_expiry": datetime.now(timezone.utc) + timedelta(minutes=40)}


def test_a_restored_drying_run_keeps_its_temperature(hl, plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    old = _bare(plugin_mod, scratch_dir("drying-"), store=_drying_store(20.0),
                prefs={"enSuiteDryingTemp": "20"})
    old._save_state()
    _forget(hl)
    new = _bare(plugin_mod, old.data_dir, prefs={"enSuiteDryingTemp": "24"})
    new._load_state()
    assert new.store["en_suite_drying_active"] is True
    assert new.store["en_suite_drying_temp"] == 20.0
    assert new._en_suite_overheat_target() == 20.0
    temp, message = hl.en_suite_special_rules(18, 11, False, False, 0, 0, 5.0, 5,
                                              store=new.store)
    assert message == 25
    assert temp == 20.0


def test_a_run_saved_before_its_temperature_was_takes_the_setting(hl, plugin_mod,
                                                                  monkeypatch):
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    store = _drying_store(20.0)
    old = _bare(plugin_mod, scratch_dir("drying-"), store=store)
    old._save_state()
    path = os.path.join(old.data_dir, "plugin_state.json")
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    saved.pop("en_suite_drying_temp")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(saved, f)
    new = _bare(plugin_mod, old.data_dir, prefs={"enSuiteDryingTemp": "19"})
    new._load_state()
    assert new._en_suite_run_temp() == 19.0, "the setting, not the built-in 22"


# ---------------------------------------------------------------------------
# Finding 57: the En Suite sensor is judged by its own last report
# ---------------------------------------------------------------------------
class _Sensor:
    def __init__(self, last_seen, last_comm):
        self.enabled  = True
        self.pluginId = "com.example.bridge"
        self.lastSuccessfulComm = last_comm
        self.states = {"humidity": 70.0, "availability": "online"}
        if last_seen is not None:
            self.states["lastSeen"] = last_seen.strftime(STAMP)


@pytest.fixture
def sensor(plugin_mod, indigo_mod, monkeypatch):
    saved = dict(indigo_mod.devices)
    p = _bare(plugin_mod, scratch_dir("sensor-"), prefs={"enSuiteHumidityDeviceId": "4242"})

    def install(last_seen, last_comm):
        indigo_mod.devices[4242] = _Sensor(last_seen, last_comm)
        return p._en_suite_humidity()
    yield install
    indigo_mod.devices.clear()
    indigo_mod.devices.update(saved)


# The sensor's lastSeen is house time (Europe/London wall time, as a window contact's
# is read); lastSuccessfulComm is the Mac's own clock, as Indigo gives it.
def test_health_counters_do_not_make_a_silent_sensor_look_fresh(plugin_mod, sensor):
    limit = plugin_mod.EN_SUITE_HUMIDITY_MAX_AGE_MINS
    assert sensor(house_now() - timedelta(minutes=limit + 30), datetime.now()) is None


def test_a_recent_report_counts_whatever_the_comm_time(plugin_mod, sensor):
    assert sensor(house_now() - timedelta(minutes=5),
                  datetime.now() - timedelta(days=2)) == 70.0


def test_the_night_the_clocks_go_back_does_not_make_an_old_report_new(plugin_mod):
    # 25-10-2026: 01:00-01:59 happens twice. A report at 23:30 BST is 230 minutes old
    # at 02:20 GMT, though the two wall times are only 170 minutes apart, so a sensor
    # that stopped then must not pass the 180-minute limit.
    age_of = plugin_mod.Plugin._sensor_age_mins
    old    = _Sensor(datetime(2026, 10, 24, 23, 30), None)
    now    = datetime(2026, 10, 25, 2, 20, tzinfo=LONDON).timestamp()
    assert age_of(old, now_epoch=now) == pytest.approx(230.0)
    assert age_of(old, now_epoch=now) > plugin_mod.EN_SUITE_HUMIDITY_MAX_AGE_MINS
    # In the repeated hour the text names two moments; the one that is not in the
    # future is taken: 01:50 BST, twenty minutes before 01:10 GMT.
    late = _Sensor(datetime(2026, 10, 25, 1, 50), None)
    now  = datetime(2026, 10, 25, 1, 10, tzinfo=LONDON, fold=1).timestamp()
    assert age_of(late, now_epoch=now) == pytest.approx(20.0)


def test_with_no_last_report_the_comm_time_decides(plugin_mod, sensor):
    limit = plugin_mod.EN_SUITE_HUMIDITY_MAX_AGE_MINS
    now = datetime.now()
    assert sensor(None, now - timedelta(minutes=5)) == 70.0
    assert sensor(None, now - timedelta(minutes=limit + 5)) is None


@pytest.mark.parametrize("last_seen", [None, "not a time"])
def test_with_neither_time_the_sensor_is_not_fresh(plugin_mod, sensor, last_seen):
    """No readable lastSeen and no lastSuccessfulComm: the age is unknown, so the
    reading is not used (audit of batch A3, M44)."""
    p = plugin_mod.Plugin
    dev = _Sensor(None, None)
    if last_seen is not None:
        dev.states["lastSeen"] = last_seen
    assert p._sensor_age_mins(dev) is None
    del dev.lastSuccessfulComm
    assert p._sensor_age_mins(dev) is None
    assert sensor(None, None) is None
