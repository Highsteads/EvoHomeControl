#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_boost_lock.py
# Description: Starting a timed boost from an action or menu and the boost running out on
#              the tick cannot leave a boost with no end time, or lose a boost that has
#              just been started. A boost marked running with no end time is ended. No
#              Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import threading
import types
from datetime import timedelta

import pytest


class _Store(dict):
    """The plugin's store, with a hook run as soon as the boost is marked ended."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_end = None

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key == "timed_boost_active" and value is False and self.on_end:
            hook, self.on_end = self.on_end, None
            hook()


@pytest.fixture
def boost(plugin_mod, monkeypatch):
    lines, events = [], []
    monkeypatch.setattr(plugin_mod, "_log", lambda msg, level="INFO": lines.append((msg, level)))
    monkeypatch.setattr(plugin_mod.schedules, "TIMED_BOOST_ROOMS", {"Dining Room"},
                        raising=False)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.weather = None
    p.store = _Store(timed_boost_active=True, timed_boost_hours=2,
                     timed_boost_expiry=plugin_mod._now_aware() - timedelta(seconds=5),
                     timed_boost_started=1.0, timed_boost_outcome={},
                     cancel_boost_holds={}, cancel_boost_since=None)
    p._save_state = lambda: None
    p._fire_event = events.append
    p._summer_lockout_active = lambda: False
    return types.SimpleNamespace(p=p, lines=lines, events=events, mod=plugin_mod)


def test_a_boost_started_while_the_old_one_is_ending_keeps_its_end_time(boost):
    """Finding 29: the old one's end wrote its fields one by one, so a start landing in
    the middle left the new boost running with no end time, which nothing then ended."""
    starter = []

    def press_boost():
        t = threading.Thread(target=boost.p._start_timed_boost, args=(2,), daemon=True)
        starter.append(t)
        t.start()
        t.join(timeout=0.3)
    boost.p.store.on_end = press_boost
    boost.p._check_timed_boost_expiry()
    starter[0].join(timeout=5)
    assert not starter[0].is_alive()
    store = boost.p.store
    assert store["timed_boost_active"] is True
    assert store["timed_boost_expiry"] is not None
    assert store["timed_boost_expiry"] > boost.mod._now_aware() + timedelta(hours=1)
    assert store["timed_boost_started"] is not None


def test_a_boost_started_after_the_expiry_check_is_not_ended(boost):
    """The expiry check read the old boost; a new one started before the end was written."""
    new_end = boost.mod._now_aware() + timedelta(hours=2)
    boost.p.store.update(timed_boost_expiry=new_end, timed_boost_started=2.0)
    boost.p._cancel_timed_boost("timer expired")
    assert boost.p.store["timed_boost_active"] is True
    assert boost.p.store["timed_boost_expiry"] == new_end
    assert boost.events == []


def test_a_boost_with_no_end_time_is_ended(boost):
    boost.p.store["timed_boost_expiry"] = None
    boost.p._check_timed_boost_expiry()
    assert boost.p.store["timed_boost_active"] is False
    assert boost.events == ["timedBoostEnded"]


def test_a_boost_still_running_is_left_alone(boost):
    boost.p.store["timed_boost_expiry"] = boost.mod._now_aware() + timedelta(minutes=30)
    boost.p._check_timed_boost_expiry()
    assert boost.p.store["timed_boost_active"] is True
    assert boost.events == []
