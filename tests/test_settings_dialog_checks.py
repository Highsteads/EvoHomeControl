#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_settings_dialog_checks.py
# Description: The Configure dialog's number and device boxes are checked when it is saved
#              (review 07-12-2026, finding 105), and the debug menu toggle stores a real
#              bool and saves it at once (finding 144). A box used to be coerced without a
#              word: '-60' in the hand-hold box became 0, a change held until the plan
#              next changes, and a device typed by name dropped the Ecowitt sensor.
#              Drives the real validatePrefsConfigUi and menuToggleDebug.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import pytest

KNOWN_DEVICE = 4321                     # made up; the stand-in device list holds it

SAVED = {                               # a dialog saved with the usual values
    "handHoldMinutes":         "60",
    "overheatHoldOffMins":     "90",
    "enSuiteFloorTemp":        "14",
    "weatherBypassTemp":       "6.0",
    "weatherBypass":           False,
    "ecowittDeviceId":         "",
    "ecowittIndoorDeviceId":   "",
    "enSuiteDryingEnabled":    True,
    "enSuiteHumidityDeviceId": "",
    "owmLatitude":             "",
    "owmLongitude":            "",
}


@pytest.fixture
def dialog(plugin_mod, indigo_mod, monkeypatch):
    monkeypatch.setattr(indigo_mod, "devices", {KNOWN_DEVICE: object()})
    monkeypatch.setattr(plugin_mod, "_SECRETS_LATITUDE", None)
    monkeypatch.setattr(plugin_mod, "_SECRETS_LONGITUDE", None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)

    def save(**changes):
        values = dict(SAVED, **changes)
        return p.validatePrefsConfigUi(values), values
    return save


def test_the_usual_values_are_taken(dialog):
    result, values = dialog()
    assert result == (True, values)


@pytest.mark.parametrize("changes", [
    {"handHoldMinutes": "0"}, {"handHoldMinutes": "720"}, {"handHoldMinutes": "45.0"},
    {"overheatHoldOffMins": "0"}, {"enSuiteFloorTemp": "5"}, {"enSuiteFloorTemp": "27.0"},
    {"weatherBypassTemp": "-3.5"}, {"ecowittDeviceId": str(KNOWN_DEVICE)},
    {"ecowittIndoorDeviceId": f" {KNOWN_DEVICE} "},
    {"enSuiteHumidityDeviceId": str(KNOWN_DEVICE)},
])
def test_sensible_values_are_taken(dialog, changes):
    result, values = dialog(**changes)
    assert result == (True, values)


@pytest.mark.parametrize("field, text", [
    ("handHoldMinutes", "-60"), ("handHoldMinutes", "1440"), ("handHoldMinutes", "90 mins"),
    ("handHoldMinutes", ""), ("handHoldMinutes", "1.5"),
    ("overheatHoldOffMins", "-1"), ("overheatHoldOffMins", "an hour"),
    ("enSuiteFloorTemp", "4"), ("enSuiteFloorTemp", "28"), ("enSuiteFloorTemp", "14.5"),
    ("enSuiteFloorTemp", "warm"),
    ("weatherBypassTemp", "six"), ("weatherBypassTemp", "60"), ("weatherBypassTemp", "nan"),
    ("ecowittDeviceId", "Ecowitt Outdoor"), ("ecowittDeviceId", "12.5"),
    ("ecowittDeviceId", "0"), ("ecowittDeviceId", "99999"),
    ("ecowittIndoorDeviceId", "-4"), ("enSuiteHumidityDeviceId", "99999"),
])
def test_junk_is_refused_and_the_box_marked(dialog, field, text):
    result, _values = dialog(**{field: text})
    assert result[0] is False
    errors = result[2]
    assert set(errors) == {field, "showAlertText"}
    assert errors[field].isascii() and errors[field].endswith(".")
    assert errors["showAlertText"].isascii()


def test_a_missing_device_is_named(dialog):
    result, _values = dialog(ecowittDeviceId="99999")
    assert "No Indigo device has the ID 99999" in result[2]["ecowittDeviceId"]


def test_the_alert_names_every_refused_setting(dialog):
    result, _values = dialog(handHoldMinutes="-60", enSuiteFloorTemp="40")
    alert = result[2]["showAlertText"]
    assert ("These settings cannot be used as they are: Hold a temperature set by hand for "
            "and Heat the floor to.") in alert


def test_a_location_fault_and_a_box_fault_are_both_given(dialog):
    result, _values = dialog(owmLatitude="53.5", handHoldMinutes="-60")
    errors = result[2]
    assert set(errors) == {"owmLongitude", "handHoldMinutes", "showAlertText"}
    assert "latitude" in errors["showAlertText"]
    assert "This setting cannot be used as it is" in errors["showAlertText"]


def test_a_hidden_device_box_is_not_checked(dialog):
    result, values = dialog(weatherBypass=True, ecowittDeviceId="junk")
    assert result == (True, values)
    result, values = dialog(enSuiteDryingEnabled=False, enSuiteHumidityDeviceId="junk")
    assert result == (True, values)


def test_a_box_the_dialog_did_not_send_is_not_checked(plugin_mod, indigo_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "_SECRETS_LATITUDE", None)
    monkeypatch.setattr(plugin_mod, "_SECRETS_LONGITUDE", None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    assert p.validatePrefsConfigUi({}) == (True, {})


def test_a_device_list_that_cannot_be_asked_does_not_block_a_save(dialog, indigo_mod,
                                                                  monkeypatch):
    class _Broken:
        def __contains__(self, item):
            raise RuntimeError("no device list")
    monkeypatch.setattr(indigo_mod, "devices", _Broken())
    result, values = dialog(ecowittDeviceId="555")
    assert result == (True, values)


# ---------------------------------------------------------------------------
# Finding 144: the debug toggle stores a bool and saves it
# ---------------------------------------------------------------------------
def test_the_debug_toggle_stores_a_bool_and_saves(plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {"showDebugInfo": "false"}
    p.debug = False
    saves = []
    p.savePluginPrefs = lambda: saves.append(dict(p.pluginPrefs))
    assert p.menuToggleDebug() is True
    assert p.pluginPrefs["showDebugInfo"] is True and p.debug is True
    p.menuToggleDebug()
    assert p.pluginPrefs["showDebugInfo"] is False and p.debug is False
    assert [s["showDebugInfo"] for s in saves] == [True, False]
    # The reader takes the bool as it took the string.
    assert (str(p.pluginPrefs["showDebugInfo"]).lower() == "true") is False


def test_the_debug_toggle_works_without_savepluginprefs(plugin_mod, monkeypatch):
    monkeypatch.setattr(plugin_mod, "_log", lambda *a, **k: None)
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs, p.debug = {}, False
    assert p.menuToggleDebug() is True
    assert p.pluginPrefs["showDebugInfo"] is True
