#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_refusal_spell_alert.py
# Description: When every radiator setting has been refused for two hours (RAMSES ESP off,
#              not running, raising or refusing), the plugin sends one Pushover saying the
#              heating cannot reach the radiators, and one when settings get through again.
#              Once per spell; the spell's start and whether its alert went are saved, so a
#              restart repeats neither. Drives the real send path and the plugin's tick
#              check; every send is stubbed, nothing real is ever sent.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import os
import types

import pytest

from scratch_folders import INSTALL_FOLDER, scratch_dir

START = 1_765_000_000.0
HOUR  = 3600.0


class Clock:
    def __init__(self, start):
        self.now = float(start)

    def time(self):
        return self.now

    def __getattr__(self, name):
        import time
        return getattr(time, name)


class _Ramses:
    pluginVersion = "1.19.4"

    def __init__(self):
        self.answer = {"accepted": False, "reason": "the gateway is offline"}

    def isEnabled(self):
        return True

    def isRunning(self):
        return True

    def executeAction(self, action_id, deviceId=0, props=None, **kw):
        return dict(self.answer)


class _Channels:
    """The overheat monitor's Pushover and email senders, stubbed: nothing is sent."""

    def __init__(self):
        self.pushed, self.emailed = [], []

    def _send_pushover(self, title, message, priority=-1):
        self.pushed.append((title, message, priority))
        return True

    def _send_email(self, title, message):
        self.emailed.append((title, message))
        return False


@pytest.fixture
def rig(hl, plugin_mod, indigo_mod, monkeypatch):
    clock = Clock(START)
    ramses = _Ramses()
    lines = []
    monkeypatch.setattr(hl, "time", clock)
    monkeypatch.setattr(indigo_mod, "server", types.SimpleNamespace(
        log=lambda msg, level=None, **k: lines.append((str(msg), level)),
        getInstallFolderPath=lambda: INSTALL_FOLDER,
        getPlugin=lambda pid: ramses))
    hl.set_override_minutes(120)
    data_dir = scratch_dir("refusal-")
    return types.SimpleNamespace(clock=clock, ramses=ramses, lines=lines, data_dir=data_dir)


def _plugin(plugin_mod, rig):
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.store = {"timed_boost_active": False, "en_suite_morning_active": False,
               "refusal_alert_for": None, "refusal_saved": (None, None)}
    p.data_dir = rig.data_dir
    p.overheat = _Channels()
    return p


def _zone(dev_id=7):
    return types.SimpleNamespace(id=dev_id, name=f"Zone {dev_id}", states={})


def _cycle(hl, rig, p, minutes, accepted=False):
    """A heating check `minutes` after START that tries to send one room's setting,
    followed by the tick's check."""
    rig.clock.now = START + minutes * 60
    rig.ramses.answer = ({"accepted": True, "reason": ""} if accepted
                         else {"accepted": False, "reason": "the gateway is offline"})
    hl.send_setpoint(_zone(), 19.0)
    p._check_refusal_spell(now=rig.clock.now)


def test_two_hours_of_refusals_send_one_alert(hl, plugin_mod, rig):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 120, 5):
        _cycle(hl, rig, p, minutes)
    assert p.overheat.pushed == []
    for minutes in range(120, 200, 5):
        _cycle(hl, rig, p, minutes)
    assert len(p.overheat.pushed) == 1
    title, body, _ = p.overheat.pushed[0]
    assert title == "The heating cannot reach the radiators"
    assert "about 2 hours" in body and "the gateway is offline" in body
    assert "timetable" in body and "open windows, Away and boost" in body
    assert body.isascii() and len(body) <= 1024
    assert "|" not in body and "=" not in body


def test_settings_getting_through_again_send_one_all_clear(hl, plugin_mod, rig):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 125, 5):
        _cycle(hl, rig, p, minutes)
    _cycle(hl, rig, p, 130, accepted=True)
    _cycle(hl, rig, p, 135, accepted=True)
    assert [t for t, _, _ in p.overheat.pushed] == [
        "The heating cannot reach the radiators",
        "The heating can reach the radiators again"]


def test_a_spell_shorter_than_two_hours_sends_nothing(hl, plugin_mod, rig):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 115, 5):
        _cycle(hl, rig, p, minutes)
    _cycle(hl, rig, p, 115, accepted=True)
    for minutes in range(120, 300, 5):
        _cycle(hl, rig, p, minutes, accepted=True)
    assert p.overheat.pushed == []


def test_one_accepted_setting_starts_the_two_hours_again(hl, plugin_mod, rig):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 100, 5):
        _cycle(hl, rig, p, minutes)
    _cycle(hl, rig, p, 100, accepted=True)
    for minutes in range(105, 220, 5):
        _cycle(hl, rig, p, minutes)
    assert p.overheat.pushed == []
    _cycle(hl, rig, p, 225)
    assert len(p.overheat.pushed) == 1


def _restart(hl, plugin_mod, rig, monkeypatch):
    """A new plugin instance loading what the old one saved; the spell in memory is
    lost as it would be."""
    hl._REFUSAL_SPELL.update({"since": None, "reason": None})
    p = _plugin(plugin_mod, rig)
    monkeypatch.setattr(p, "_load_setpoint_cache_or_migrate", lambda: None, raising=False)
    p._load_state()
    return p


def test_a_restart_after_the_alert_does_not_send_it_again(hl, plugin_mod, rig, monkeypatch):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 125, 5):
        _cycle(hl, rig, p, minutes)
    assert len(p.overheat.pushed) == 1
    assert os.path.exists(os.path.join(rig.data_dir, "plugin_state.json"))
    p = _restart(hl, plugin_mod, rig, monkeypatch)
    for minutes in range(130, 200, 5):
        _cycle(hl, rig, p, minutes)
    assert p.overheat.pushed == []
    _cycle(hl, rig, p, 200, accepted=True)
    assert [t for t, _, _ in p.overheat.pushed] == ["The heating can reach the radiators again"]
    assert not [m for m, _ in rig.lines if "could not be restored" in m]


def test_a_restart_keeps_the_spell_start(hl, plugin_mod, rig, monkeypatch):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 65, 5):
        _cycle(hl, rig, p, minutes)
    p = _restart(hl, plugin_mod, rig, monkeypatch)
    for minutes in range(70, 120, 5):
        _cycle(hl, rig, p, minutes)
    assert p.overheat.pushed == []
    _cycle(hl, rig, p, 120)
    assert len(p.overheat.pushed) == 1, "two hours from the first refusal, not from the restart"


# ---------------------------------------------------------------------------
# Audit of batch A3, N3: a spell with no alert lapses once nothing more is refused
# ---------------------------------------------------------------------------
def test_one_refusal_followed_by_nothing_gives_no_alert(hl, plugin_mod, rig):
    """In summer one refused setting to a zone that then needs nothing more used to
    leave the spell open, and two hours later the alert went."""
    p = _plugin(plugin_mod, rig)
    _cycle(hl, rig, p, 0)
    for minutes in range(5, 300, 5):              # ticks with nothing sent
        rig.clock.now = START + minutes * 60
        p._check_refusal_spell(now=rig.clock.now)
    assert p.overheat.pushed == []
    assert hl.refusal_spell() == (None, None), "the spell lapsed quietly"
    assert not [m for m, _ in rig.lines if "radiators" in m]


def test_refusals_past_two_hours_still_alert_once(hl, plugin_mod, rig):
    """The hourly renewals keep a real outage's spell going: refused once an hour, it
    still alerts at two hours, and only once."""
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 300, 5):
        if minutes % 60 == 0:
            _cycle(hl, rig, p, minutes)
        else:
            rig.clock.now = START + minutes * 60
            p._check_refusal_spell(now=rig.clock.now)
    assert [t for t, _, _ in p.overheat.pushed] == ["The heating cannot reach the radiators"]


def test_an_alerted_spell_does_not_lapse(hl, plugin_mod, rig):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 125, 5):
        _cycle(hl, rig, p, minutes)
    assert len(p.overheat.pushed) == 1
    for minutes in range(125, 600, 5):            # nothing sent for hours
        rig.clock.now = START + minutes * 60
        p._check_refusal_spell(now=rig.clock.now)
    assert hl.refusal_spell()[0] == START, "only an accepted setting ends it"
    assert len(p.overheat.pushed) == 1
    _cycle(hl, rig, p, 600, accepted=True)
    assert [t for t, _, _ in p.overheat.pushed][-1] == "The heating can reach the radiators again"


def test_the_latest_refusal_is_saved_and_restored(hl, plugin_mod, rig, monkeypatch):
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 105, 5):
        _cycle(hl, rig, p, minutes)
    p = _restart(hl, plugin_mod, rig, monkeypatch)
    assert hl.refusal_spell()[0] == START
    assert hl.refusal_latest() == START + 100 * 60
    rig.clock.now = START + 110 * 60
    p._check_refusal_spell(now=rig.clock.now)
    assert hl.refusal_spell()[0] == START, "not lapsed: refused ten minutes ago"
    _cycle(hl, rig, p, 120)
    assert len(p.overheat.pushed) == 1


def test_an_old_state_file_without_the_latest_refusal_restores(hl, plugin_mod, rig,
                                                               monkeypatch):
    import json
    p = _plugin(plugin_mod, rig)
    for minutes in range(0, 65, 5):
        _cycle(hl, rig, p, minutes)
    path = os.path.join(rig.data_dir, "plugin_state.json")
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    saved.pop("refusal_latest")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(saved, f)
    p = _restart(hl, plugin_mod, rig, monkeypatch)
    assert hl.refusal_spell()[0] == START
    assert hl.refusal_latest() == START, "the spell's start stands in for it"
    assert not [m for m, _ in rig.lines if "could not be restored" in m]
    for minutes in range(70, 120, 5):
        _cycle(hl, rig, p, minutes)
    _cycle(hl, rig, p, 120)
    assert len(p.overheat.pushed) == 1, "the spell carried on from its saved start"
