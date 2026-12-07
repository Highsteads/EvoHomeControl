#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_en_suite_floor_resend.py
# Description: The En Suite floor heating in the heating season (review 07-12-2026,
#              findings 46 and 47, and mutation M26 of the batch A2 audit). An Off the
#              thermostat never reports (the 10am end of the morning, Away) is sent again
#              by the heating cycle, at most every ten minutes, and given up after six
#              tries with one warning. The heating cycle's second chance to set the floor
#              to heat no longer waits on the En Suite radiator: a radiator held by hand or
#              missing from Indigo used to stop it. A morning restored at start-up switches
#              the floor on only with the window positively shut.
#              Drives the real morning check and process_room_temperature with no Indigo
#              server.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import unittest
from unittest import mock

import test_fixes_1_12 as t12
from house_clock import house_ago
from test_fixes_1_12 import FakeDevice, _indigo, hl


class _Floor(unittest.TestCase):

    _F       = t12.TestEnSuiteFloorHeating
    setUp    = _F.setUp
    tearDown = _F.tearDown
    _heating = _F._heating
    _plugin  = _F._plugin
    _at      = _F._at
    ON       = _F.ON
    OFF      = _F.OFF

    def _radiator(self, **states):
        base = {"temperatureInput1": "17.0", "setpointHeat": "15.0",
                "zoneMode": "temporary override", "lastSeen": house_ago(1)}
        base.update(states)
        rad = FakeDevice(base)
        rad.id = hl.DEV_EN_SUITE_ID
        _indigo.devices[hl.DEV_EN_SUITE_ID] = rad
        return rad

    def _cycle(self, morning=False, radiator=True):
        """One heating cycle for the En Suite, as plugin.py runs it."""
        if radiator:
            if hl.DEV_EN_SUITE_ID not in _indigo.devices:
                self._radiator()
        else:
            _indigo.devices.pop(hl.DEV_EN_SUITE_ID, None)
        hl.process_room_temperature(
            room_name="En Suite", room_schedule=[18] * 24,
            window_devices=[hl.DEV_EN_SUITE_WINDOW_ID],
            floor_heat_device=hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
            floor_heat_restore_enabled=morning,
            ha_device_id=hl.DEV_EN_SUITE_ID, current_hour=7, current_minute=5,
            current_outdoor_temp=5.0,
            last_setpoints={}, last_messages={}, log_buffer=[], changes_buffer=[],
            overheat_monitor=None,
        )

    def _floor_calls(self):
        return [c for c in self.sw.calls if c[0] in ("mode", "on", "off")
                or (c[0] == "setpoint" and c[1] == hl.FLOOR_HEAT_ON_TEMP)]

    def _ten_minutes_on(self):
        hl._FLOOR["off_sent_at"] -= hl.FLOOR_OFF_RESEND_SECS


class TestALostOffIsSentAgain(_Floor):
    """Finding 46: the 10am Off was sent once, so a lost one left the floor heating
    until the next morning."""

    def _ten_oclock(self):
        self._heating()
        p = self._plugin(store={"en_suite_morning_active": True})
        self._at(10)
        p._check_en_suite_morning()
        self.assertEqual(self._floor_calls(), self.OFF)
        return p

    def test_the_heating_cycle_sends_it_again_after_ten_minutes(self):
        self._ten_oclock()
        self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF, "not again inside ten minutes")
        self._ten_minutes_on()
        self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF * 2)

    def test_nothing_more_once_the_thermostat_reports_off(self):
        self._ten_oclock()
        self.therm.states.update({"hvacOperationModeIsOff": True,
                                  "hvacOperationModeIsHeat": False})
        self._ten_minutes_on()
        self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF)
        # The floor turned on later by a person is theirs: nothing turns it off again.
        self._heating()
        self._ten_minutes_on()
        self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF)

    def test_it_gives_up_after_six_tries_and_says_so_once(self):
        self._ten_oclock()
        with mock.patch.object(hl, "_log") as log:
            for _ in range(hl.FLOOR_OFF_MAX_TRIES + 4):
                self._ten_minutes_on()
                self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF * (1 + hl.FLOOR_OFF_MAX_TRIES))
        warnings = [c.args[0] for c in log.call_args_list
                    if c.kwargs.get("level") == "WARNING"
                    and "has still not reported Off" in c.args[0]]
        self.assertEqual(len(warnings), 1)

    def test_the_away_off_is_sent_again_too(self):
        self._heating()
        p = self._plugin(store={"en_suite_morning_active": True}, away=True)
        self._at(7)
        p._check_en_suite_morning()
        self._ten_minutes_on()
        self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF * 2)

    def test_the_floor_wanted_on_again_drops_the_off(self):
        self._ten_oclock()
        self._ten_minutes_on()
        self._cycle(morning=True)          # wanted on again (the thermostat still heats)
        self._ten_minutes_on()
        self._cycle()
        self.assertEqual(self._floor_calls(), self.OFF)


class TestTheFloorDoesNotWaitOnTheRadiator(_Floor):
    """Finding 47: the cycle's second chance sat after the radiator's early returns."""

    def test_a_radiator_held_by_hand_does_not_stop_the_floor(self):
        self._radiator(setpointHeat="25.0", zoneMode="permanent override",
                       setpointSource="manual", setpointChangedAt=house_ago(5))
        self._cycle(morning=True)
        self.assertEqual(self._floor_calls(), self.ON)

    def test_a_radiator_missing_from_indigo_does_not_stop_the_floor(self):
        self._cycle(morning=True, radiator=False)
        self.assertEqual(self._floor_calls(), self.ON)

    def test_an_open_window_still_keeps_the_floor_off(self):
        self._heating()
        self.window.states["contact"] = False
        self._radiator()
        hl.process_room_temperature(
            room_name="En Suite", room_schedule=[18] * 24,
            window_devices=[hl.DEV_EN_SUITE_WINDOW_ID],
            floor_heat_device=hl.DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
            floor_heat_restore_enabled=True,
            ha_device_id=hl.DEV_EN_SUITE_ID, current_hour=7, current_minute=5,
            current_outdoor_temp=5.0,
            last_setpoints={}, last_messages={}, log_buffer=[], changes_buffer=[],
            overheat_monitor=None,
        )
        self.assertEqual(self._floor_calls(), self.OFF)


class TestARestoredMorningWaitsForAShutWindow(_Floor):
    """Mutation M26 of the batch A2 audit: dropping the shut-window test from the
    restored morning's floor switch-on failed no test."""

    def _restored_at_eight(self):
        p = self._plugin()
        self._at(8)
        p._restore_en_suite_morning(True)
        return p

    def test_an_open_window_gets_no_floor(self):
        p = self._restored_at_eight()
        self.window.states["contact"] = False
        p._check_en_suite_morning()
        self.assertEqual(self._floor_calls(), [])

    def test_a_window_that_gives_no_reading_gets_no_floor(self):
        p = self._restored_at_eight()
        self.window.states.pop("contact")
        p._check_en_suite_morning()
        self.assertEqual(self._floor_calls(), [])

    def test_a_shut_window_gets_the_floor(self):
        p = self._restored_at_eight()
        p._check_en_suite_morning()
        self.assertEqual(self._floor_calls(), self.ON)


if __name__ == "__main__":
    unittest.main()
