#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    conftest.py
# Description: Test seam for the tests/ folder. Puts the bundle's Server Plugin folder on
#              sys.path and makes sure an `indigo` stand-in exists BEFORE plugin.py or
#              heating_logic.py is imported, so they load with no Indigo server.
#              The bundle's own tests (test_timed_overrides.py and friends) install the same
#              kind of stand-in, so this one only ADDS attributes that are missing and never
#              replaces a module object another test already bound to - swapping it would
#              leave heating_logic reading a stub nobody updates (see test_heating_logic.py).
#              Only names plugin code actually touches, and only real Indigo names.
# Author:      CliveS & Claude Opus 5.5; Claude Opus 5.6 (1.2)
# Date:        23-12-2026
# Version:     1.2

import glob
import os
import sys
import types

import pytest
import scratch_folders

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BUNDLES  = sorted(glob.glob(os.path.join(REPO_ROOT, "*.indigoPlugin")))
SERVER_PLUGIN = os.path.join(_BUNDLES[0], "Contents", "Server Plugin") if _BUNDLES else ""

if SERVER_PLUGIN and SERVER_PLUGIN not in sys.path:
    sys.path.insert(0, SERVER_PLUGIN)


class _FakeServer:
    """indigo.server: log lines are kept so a test can read what was said."""

    def __init__(self):
        self.lines = []

    def log(self, message, type=None, level=None, isError=False):
        self.lines.append((message, level))

    def getInstallFolderPath(self):
        return scratch_folders.INSTALL_FOLDER

    def getPlugin(self, plugin_id):
        """Every plugin asked about is installed and enabled - the normal state, and what
        test_en_suite_drying.py's stand-in answers. heating_logic refuses to send when
        RAMSES ESP is not enabled (1.25.2), so answering None here would stop every send."""
        return types.SimpleNamespace(isEnabled=lambda: True)


class _FakePluginBase:
    """indigo.PluginBase, minimal."""

    class StopThread(Exception):
        pass

    def __init__(self, *args, **kwargs):
        pass


def _install_indigo():
    ind = sys.modules.get("indigo") or types.ModuleType("indigo")
    if not hasattr(ind, "server") or not hasattr(ind.server, "getInstallFolderPath"):
        ind.server = _FakeServer()
    for name, value in (
        ("PluginBase", _FakePluginBase),
        ("Dict",       dict),
        ("List",       list),
        ("devices",    {}),
        ("variables",  {}),
        ("thermostat", types.SimpleNamespace(setHeatSetpoint=lambda *a, **k: None,
                                             setHvacMode=lambda *a, **k: None)),
        ("device",     types.SimpleNamespace(turnOn=lambda *a, **k: None,
                                             turnOff=lambda *a, **k: None)),
        ("trigger",    types.SimpleNamespace(execute=lambda *a, **k: None)),
        ("kHvacMode",  types.SimpleNamespace(Heat="Heat", Off="Off")),
    ):
        if not hasattr(ind, name):
            setattr(ind, name, value)
    sys.modules["indigo"] = ind
    return ind


INDIGO = _install_indigo()

# An empty stand-in for IndigoSecrets.py, before plugin.py is loaded: on the Mac that runs
# Indigo the real one is on the path, and no test may read it (1.35.10).
sys.modules["IndigoSecrets"] = types.ModuleType("IndigoSecrets")


@pytest.fixture(autouse=True)
def _fresh_heating_records():
    """heating_logic keeps some records in memory only: this plugin's recent sends to
    each zone, the setting each zone showed when last stamped, which rooms have been told
    a contact cannot be read, the kind of setting each zone was last sent and the RAMSES
    ESP version texts already warned about. Cleared before every test, so one test's zone
    cannot make the next one's change look like a late echo or a move already seen."""
    hl_mod = sys.modules.get("heating_logic")
    if hl_mod is not None:
        for name in ("_SENT_RECENT", "_SEEN_SETTING", "_CONTACT_UNKNOWN_ANNOUNCED",
                     "_LAST_KIND", "_VERSION_WARNED", "_REFUSAL_KEYS", "_CLAMPED",
                     "_CLAMP_ANNOUNCED"):
            record = getattr(hl_mod, name, None)
            if isinstance(record, dict):
                record.clear()
        spell = getattr(hl_mod, "_REFUSAL_SPELL", None)
        if isinstance(spell, dict):
            spell.update({"since": None, "reason": None, "latest": None})
        floor = getattr(hl_mod, "_FLOOR", None)
        if isinstance(floor, dict):
            floor.update({"off_wanted": None, "off_tries": 0})
    yield


# A path in the run's scratch folder where no file is ever written.
_NO_OLD_CACHE = scratch_folders.scratch_path("Radiator_setpoint_cache.json", "old-cache-")


@pytest.fixture(autouse=True)
def _no_live_old_cache(monkeypatch):
    """plugin.py copies the old Python Script's setpoint cache from the live Python
    Scripts folder when its own is missing. Pointed at a scratch path that does not exist
    for every test, so no test that loads the plugin's state can copy the real file in
    (review 07-12-2026, finding 153: no test reads or writes a live path)."""
    plugin = sys.modules.get("plugin")
    if plugin is not None and hasattr(plugin, "_OLD_SETPOINT_CACHE"):
        monkeypatch.setattr(plugin, "_OLD_SETPOINT_CACHE", _NO_OLD_CACHE)
    yield


@pytest.fixture
def indigo_mod():
    return sys.modules["indigo"]


@pytest.fixture
def hl():
    """heating_logic, with its module-level send records cleared before and after."""
    import heating_logic
    for d in (heating_logic._SENT, heating_logic._REFUSED, heating_logic._OVERRIDE_WARNED,
              heating_logic._REFUSAL_ANNOUNCED, heating_logic._REFUSAL_KEYS):
        d.clear()
    heating_logic.set_hand_hold_minutes(heating_logic.HAND_HOLD_DEFAULT_MINS)
    yield heating_logic
    heating_logic.set_override_minutes(0)
    heating_logic.set_hand_hold_minutes(heating_logic.HAND_HOLD_DEFAULT_MINS)
    for d in (heating_logic._SENT, heating_logic._REFUSED, heating_logic._OVERRIDE_WARNED,
              heating_logic._REFUSAL_ANNOUNCED, heating_logic._REFUSAL_KEYS):
        d.clear()


@pytest.fixture
def plugin_mod(monkeypatch):
    """plugin.py, with the old Python Script's setpoint cache pointed at a scratch path
    that does not exist (see _no_live_old_cache)."""
    import plugin
    monkeypatch.setattr(plugin, "_OLD_SETPOINT_CACHE", _NO_OLD_CACHE)
    return plugin
