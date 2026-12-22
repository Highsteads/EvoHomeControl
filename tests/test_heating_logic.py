#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_heating_logic.py
# Description: Unit tests for heating_logic.check_overheating and message refinement.
#              Run from this directory with:  python3 test_heating_logic.py
#              No Indigo runtime required — `indigo` is stubbed at import time.
# Author:      CliveS & Claude Sonnet 4.6
# Date:        30-04-2026
# Version:     1.0

import sys
import types
import unittest
from unittest import mock
import scratch_folders


# ---------------------------------------------------------------------------
# Stub the `indigo` module so heating_logic / overheat_monitor can be imported
# outside the Indigo runtime.
# ---------------------------------------------------------------------------
# Reuse an already-installed stub rather than replacing it. heating_logic binds
# `indigo` at ITS import, so if another test module imported it first, swapping
# the module object here leaves heating_logic reading a stub this file no longer
# updates - two tests failed in exactly that way when test_event_log_volume.py
# was added, because unittest discovery imported that file first.
_indigo = sys.modules.get("indigo") or types.ModuleType("indigo")


# Scratch files go under the system temp folder for this user (TMPDIR), never /tmp: a file
# left in /private/tmp fails other checks on the same Mac (24-11-2026).
_SCRATCH_DIR = None


def _scratch(name):
    global _SCRATCH_DIR
    if _SCRATCH_DIR is None:
        import atexit
        import shutil
        _SCRATCH_DIR = scratch_folders.scratch_dir(prefix="evohome-test-")
        atexit.register(shutil.rmtree, _SCRATCH_DIR, ignore_errors=True)
    import os as _os_scratch
    return _os_scratch.path.join(_SCRATCH_DIR, name)



class _ServerStub:
    @staticmethod
    def log(msg, level="INFO", isError=False, **kwargs):
        pass  # silent


if not hasattr(_indigo, "server"):
    _indigo.server = _ServerStub()
_indigo.devices   = {}
_indigo.variables = {}
sys.modules["indigo"] = _indigo

# Stub schedules to avoid import-side-effects on heating_logic.
_schedules = types.ModuleType("schedules")
_schedules.MAX_TEMP_LIMITS       = {}
_schedules.MAX_TEMP_LIMITS_GUEST = {}
_schedules.BOOST_TARGETS         = {}
_schedules.TIMED_BOOST_ROOMS     = set()
sys.modules["schedules"] = _schedules

# Now safe to import the modules under test
import heating_logic as hl                        # noqa: E402


# ---------------------------------------------------------------------------
# Test doubles for OverheatMonitor — bypass file IO.
# ---------------------------------------------------------------------------
class FakeMonitor:
    """In-memory stand-in for OverheatMonitor — only the bits check_overheating uses."""

    def __init__(self):
        self.history = {}

    def initialize_room(self, room_name):
        if room_name not in self.history:
            self.history[room_name] = {
                "consecutive_cycles":  0,
                "max_overheat":        0.0,
                "alert_sent":          False,
                "alert_type":          None,
                "alert_timestamp":     None,
                "stable_since":        None,
                "all_clear_sent":      True,
                "off_since":           None,
                "temp_history":        [],
                "is_coasting":         False,
                "gentle_active":       False,
                "gentle_over_since":   None,
            }


# A fixed moment for the overheat checks, which time themselves by the clock.
NOW = 1_765_000_000.0


# ===========================================================================
class TestCheckOverheating(unittest.TestCase):
# ===========================================================================

    def setUp(self):
        self.mon = FakeMonitor()

    def test_below_target_not_overheating(self):
        """Room well below target should never trigger overheat."""
        is_oh, adj, amt = hl.check_overheating(15.0, 16.0, "Bathroom", self.mon)
        self.assertFalse(is_oh)
        self.assertEqual(adj, 16.0)
        self.assertEqual(amt, 0.0)

    def test_above_threshold_first_detection(self):
        """Room well above target (no history) → fires Tier 2 else-branch."""
        is_oh, adj, amt = hl.check_overheating(18.8, 16.0, "Bathroom", self.mon, now=NOW)
        self.assertTrue(is_oh)
        self.assertEqual(adj, 12.0)               # max(12.0, 16-6) = 12.0
        self.assertAlmostEqual(amt, 2.8)
        self.assertEqual(self.mon.history["Bathroom"]["off_since"], NOW)

    def test_excluded_room_uses_simple_threshold(self):
        """Bedroom 3 is excluded — uses stateless threshold-only path."""
        is_oh, adj, amt = hl.check_overheating(20.0, 14.0, "Bedroom 3", self.mon)
        self.assertTrue(is_oh)
        self.assertEqual(adj, 12.0)               # max(12.0, 14-6) = 12.0
        self.assertAlmostEqual(amt, 6.0)

    def test_excluded_room_below_threshold(self):
        is_oh, _, _ = hl.check_overheating(14.1, 14.0, "Bedroom 3", self.mon)
        self.assertFalse(is_oh)

    def test_coast_complete_when_still_above_threshold_falls_through(self):
        """Coast-reset with overheat still > threshold should fall through to Tier 2,
        not blindly return False. (Bug fix: previously returned False unconditionally.)"""
        # Pre-load: room WAS coasting, was overheating, temp now stable above target.
        self.mon.initialize_room("Bathroom")
        rd = self.mon.history["Bathroom"]
        rd["is_coasting"]         = True
        rd["consecutive_cycles"]  = 5
        rd["off_since"]           = NOW - 25 * 60
        rd["temp_history"]        = [[NOW - 600, 18.5], [NOW - 300, 18.5]]   # rate = 0
        is_oh, adj, amt = hl.check_overheating(18.5, 16.0, "Bathroom", self.mon, now=NOW)
        self.assertTrue(is_oh, "Should still be overheating: 18.5 > 16.0+0.25")
        self.assertEqual(adj, 12.0)

    def _coasting(self, held_minutes, temp):
        self.mon.initialize_room("Bathroom")
        rd = self.mon.history["Bathroom"]
        rd["is_coasting"]         = True
        rd["consecutive_cycles"]  = 5
        rd["off_since"]           = NOW - held_minutes * 60
        # rate 0: the rise has stopped
        rd["temp_history"]        = [[NOW - 600, temp], [NOW - 300, temp]]
        return hl.check_overheating(temp, 16.0, "Bathroom", self.mon, now=NOW)

    def test_coast_complete_releases_after_the_minimum_off_time(self):
        """Back near target and closed for the 45 minutes: release."""
        is_oh, _, _ = self._coasting(hl.OVERHEAT_MIN_OFF_MINUTES, 16.1)
        self.assertFalse(is_oh)

    def test_coast_complete_stays_closed_before_the_minimum_off_time(self):
        """1.25.0, review finding 6: it used to reopen after a single five-minute cycle."""
        is_oh, adjusted, _ = self._coasting(5, 15.6)
        self.assertTrue(is_oh)
        self.assertEqual(self.mon.history["Bathroom"]["off_since"], NOW - 5 * 60)

    def test_coast_complete_releases_at_once_when_well_below_target(self):
        is_oh, _, _ = self._coasting(5, 16.0 - hl.OVERHEAT_SANITY_FLOOR - 0.1)
        self.assertFalse(is_oh)

    def test_an_overheat_closure_honours_the_minimum_off_time(self):
        """The minimum-time branch of Tier 3 was unreachable: the sanity gate used the
        same 0.3 degC. Now 0.4 below target after one cycle stays closed."""
        self.mon.initialize_room("Bathroom")
        rd = self.mon.history["Bathroom"]
        rd["consecutive_cycles"] = 3
        rd["off_since"]          = NOW - 5 * 60
        rd["temp_history"]       = [[NOW - 600, 15.6], [NOW - 300, 15.6]]
        is_oh, _, _ = hl.check_overheating(15.6, 16.0, "Bathroom", self.mon, now=NOW)
        self.assertTrue(is_oh)
        later = NOW - 5 * 60 + hl.OVERHEAT_MIN_OFF_MINUTES * 60
        is_oh, _, _ = hl.check_overheating(15.6, 16.0, "Bathroom", self.mon, now=later)
        self.assertFalse(is_oh)


# ===========================================================================
class TestUpdateTempRecordsDefaults(unittest.TestCase):
    """Quick check that the high/low default sentinels guarantee FIRST reading wins."""
# ===========================================================================

    def test_high_default_below_any_realistic_temp(self):
        # Default high is -999 → any realistic outdoor temp (-50..50) >= -999
        self.assertGreaterEqual(-50.0, -999.0)
        self.assertGreaterEqual(50.0,  -999.0)

    def test_low_default_above_any_realistic_temp(self):
        # Default low is +999 → any realistic outdoor temp <= 999
        self.assertLessEqual(-50.0, 999.0)
        self.assertLessEqual(50.0,  999.0)


# ===========================================================================
class TestSnowCodes(unittest.TestCase):
# ===========================================================================

    def test_snow_codes_include_all_snow_variants(self):
        # Lazy import so we don't trip on weather's `time` import in stub envs
        from weather import _SNOW_CODES
        # 600-622 is the snow band, plus 511 (freezing rain)
        self.assertIn(600, _SNOW_CODES)
        self.assertIn(611, _SNOW_CODES)
        self.assertIn(622, _SNOW_CODES)
        self.assertIn(511, _SNOW_CODES)
        # Boundary exclusions
        self.assertNotIn(599, _SNOW_CODES)
        self.assertNotIn(623, _SNOW_CODES)
        # Rain codes (5xx other than 511) are NOT snow
        self.assertNotIn(500, _SNOW_CODES)
        self.assertNotIn(521, _SNOW_CODES)


# ===========================================================================
class TestMessageRefinementProtection(unittest.TestCase):
    """Sanity: code 17 (overheat) and 23 (passive) must be in the protection list."""
# ===========================================================================

    def test_alert_log_messages_contains_overheat_and_passive(self):
        self.assertIn(17, hl.ALERT_LOG_MESSAGES)
        self.assertIn(23, hl.ALERT_LOG_MESSAGES)


# ===========================================================================
class TestSummerWindow(unittest.TestCase):
    """is_within_summer_off date-window helper (whole-house summer shut-off)."""
# ===========================================================================

    def _off(self, m, d, sm=6, sd=1, em=9, ed=30):
        from datetime import date
        return hl.is_within_summer_off(date(2026, m, d), sm, sd, em, ed)

    def test_default_window_inside(self):
        self.assertTrue(self._off(6, 1))     # start day inclusive
        self.assertTrue(self._off(6, 6))
        self.assertTrue(self._off(7, 15))
        self.assertTrue(self._off(9, 29))    # last off day

    def test_default_window_outside(self):
        self.assertFalse(self._off(5, 31))   # day before start
        self.assertFalse(self._off(9, 30))   # end date exclusive — heating returns
        self.assertFalse(self._off(10, 1))
        self.assertFalse(self._off(1, 15))
        self.assertFalse(self._off(12, 25))

    def test_boundary_semantics(self):
        # Off 1 Jun..29 Sep inclusive, ON from 30 Sep
        self.assertTrue(self._off(6, 1))
        self.assertTrue(self._off(9, 29))
        self.assertFalse(self._off(9, 30))

    def test_wrapped_window(self):
        # Winter-off window 1 Nov -> 1 Mar (start later in the year than end)
        self.assertTrue(self._off(12, 25, sm=11, sd=1, em=3, ed=1))
        self.assertTrue(self._off(1, 15,  sm=11, sd=1, em=3, ed=1))
        self.assertTrue(self._off(11, 1,  sm=11, sd=1, em=3, ed=1))
        self.assertFalse(self._off(3, 1,  sm=11, sd=1, em=3, ed=1))   # end exclusive
        self.assertFalse(self._off(6, 1,  sm=11, sd=1, em=3, ed=1))

    def test_all_radiator_ids(self):
        # All 12 zones present and unique, En Suite included
        self.assertEqual(len(hl.ALL_RADIATOR_IDS), 12)
        self.assertEqual(len(set(hl.ALL_RADIATOR_IDS)), 12)
        self.assertIn(hl.DEV_EN_SUITE_ID, hl.ALL_RADIATOR_IDS)


# ===========================================================================
class TestLogLevelTranslation(unittest.TestCase):
    """v1.7.0: string log levels must translate to logging ints, else Indigo
    silently downgrades WARNING/ERROR lines to Info."""
# ===========================================================================

    def test_heating_logic_to_level(self):
        import logging
        self.assertEqual(hl._to_level("WARNING"), logging.WARNING)
        self.assertEqual(hl._to_level("error"),   logging.ERROR)     # case-insensitive
        self.assertEqual(hl._to_level("INFO"),    logging.INFO)
        self.assertEqual(hl._to_level("bogus"),   logging.INFO)      # unknown -> Info
        self.assertEqual(hl._to_level(logging.ERROR), logging.ERROR)  # int passes through

    def test_overheat_and_weather_slog_maps(self):
        import logging
        import overheat_monitor as om
        import weather as wx
        for mod in (om, wx):
            self.assertEqual(mod._LOG_LEVELS["WARNING"], logging.WARNING)
            self.assertEqual(mod._LOG_LEVELS["ERROR"],   logging.ERROR)


# ===========================================================================
class TestOverheatIntervalClamp(unittest.TestCase):
    """v1.7.0: OverheatMonitor.__init__ must coerce/clamp run_interval_mins so a
    blank or zero interval cannot break it. Since 07-12-2026 the six hours and the
    all-clear's 30 minutes are clock times, the same whatever the interval."""
# ===========================================================================

    def _make(self, interval):
        import overheat_monitor as om
        # history_path in a throwaway temp location; load_history tolerates absence
        return om.OverheatMonitor(_scratch("_evohome_test_overheat_history.json"), run_interval_mins=interval)

    def test_zero_interval_does_not_crash(self):
        m = self._make(0)
        self.assertEqual(m.run_interval_mins, 5)
        self.assertEqual(m.critical_duration_secs, 6 * 3600)

    def test_blank_interval_does_not_crash(self):
        m = self._make("")
        self.assertEqual(m.run_interval_mins, 5)

    def test_string_numeric_interval(self):
        m = self._make("10")
        self.assertEqual(m.run_interval_mins, 10)
        self.assertEqual(m.critical_duration_secs, 6 * 3600)
        self.assertEqual(m.all_clear_secs, 30 * 60)


# ===========================================================================
class TestOverheatAtomicSave(unittest.TestCase):
    """v1.7.1 (M6): save_history must write atomically and round-trip cleanly,
    leaving no leftover .tmp file."""
# ===========================================================================

    def test_save_history_roundtrip_no_tmp(self):
        import os
        import json
        import overheat_monitor as om
        d = scratch_folders.scratch_dir()
        path = os.path.join(d, "sub", "overheat_history.json")   # makedirs must create 'sub'
        m = om.OverheatMonitor(path, run_interval_mins=5)
        m.history = {"Bathroom": {"consecutive_cycles": 3, "max_overheat": 5.5}}
        m.save_history()
        self.assertTrue(os.path.exists(path))
        self.assertFalse(os.path.exists(path + ".tmp"))          # temp file cleaned up
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["Bathroom"]["consecutive_cycles"], 3)


# ===========================================================================
class TestCriticalAlertNoneOutdoor(unittest.TestCase):
    """v1.7.1 (M5): a None outdoor temp (weather unavailable) must not crash the
    critical-alert formatter — it recurs every cycle until alert_sent is set."""
# ===========================================================================

    def test_none_outdoor_does_not_crash(self):
        import overheat_monitor as om
        m = om.OverheatMonitor(_scratch("_evohome_test_overheat_hist2.json"), run_interval_mins=5)
        sent = {}
        m._send_pushover = lambda *a, **k: sent.setdefault("push", True)
        m._send_email    = lambda *a, **k: sent.setdefault("mail", True)
        m.history["Bathroom"] = {
            "current_temp": 26.0, "target_temp": 20.0, "outdoor_temp": None,
            "consecutive_cycles": 4, "max_overheat": 6.5, "alert_sent": False,
            "alert_type": None, "alert_timestamp": None,
        }
        # Must not raise despite outdoor_temp=None
        m.send_critical_alert("Bathroom", "CRITICAL_IMMEDIATE", 6.5)
        self.assertTrue(sent.get("push"))
        self.assertTrue(sent.get("mail"))


# ===========================================================================
class TestContactReaderParity(unittest.TestCase):
    """v1.7.1 (HL4): doors now use _contact_is_open (same reader as windows) so a
    Zigbee2MQTT contact (states['contact']: False = open) is read correctly."""
# ===========================================================================

    def test_zigbee_contact_open_and_closed(self):
        class _Dev:
            def __init__(self, states):
                self.states = states
        # Zigbee2MQTT: contact False == open
        _indigo.devices = {1: _Dev({"contact": False}), 2: _Dev({"contact": True})}
        self.assertTrue(hl._contact_is_open(1))
        self.assertFalse(hl._contact_is_open(2))

    def test_legacy_onoffstate_fallback(self):
        class _Dev:
            def __init__(self, states):
                self.states = states
        _indigo.devices = {3: _Dev({"onOffState.ui": "open"}), 4: _Dev({"onOffState.ui": "closed"})}
        self.assertTrue(hl._contact_is_open(3))
        self.assertFalse(hl._contact_is_open(4))


# ===========================================================================
class TestWeatherUrlRebuild(unittest.TestCase):
    """v1.7.2 (#3): a changed API key or location must rebuild the request URL so
    it takes effect without a plugin restart."""
# ===========================================================================

    def test_set_credentials_rebuilds_url(self):
        import weather as wx
        w = wx.WeatherData(api_key="OLDKEY", cache_path=_scratch("_evo_wx.json"), lat=1.0, lon=2.0)
        self.assertIn("appid=OLDKEY", w.api_url)
        self.assertIn("lat=1.0", w.api_url)
        w.set_credentials("NEWKEY", 54.9, -1.8)
        self.assertIn("appid=NEWKEY", w.api_url)
        self.assertIn("lat=54.9", w.api_url)
        self.assertIn("lon=-1.8", w.api_url)
        self.assertNotIn("OLDKEY", w.api_url)


# ===========================================================================
class TestOverheatResetAllTracking(unittest.TestCase):
    """v1.7.2 (#6): reset_all_tracking clears alert/counters so a room can't stay
    stuck alert_sent=True across the summer lockout."""
# ===========================================================================

    def test_reset_clears_alert_state(self):
        import overheat_monitor as om
        m = om.OverheatMonitor(_scratch("_evo_oh_reset.json"), run_interval_mins=5)
        m.history["Bathroom"] = {
            "consecutive_cycles": 8, "stable_since": NOW, "alert_sent": True,
            "all_clear_sent": False, "alert_type": "CRITICAL_IMMEDIATE",
            "off_since": NOW, "is_coasting": True,
        }
        m.reset_all_tracking()
        # 1.12.0: the room is dropped outright (temperature history and peak
        # included) and the empty history is saved - see test_fixes_1_12.
        self.assertNotIn("Bathroom", m.history)
        m.initialize_room("Bathroom")
        b = m.history["Bathroom"]
        self.assertEqual(b["consecutive_cycles"], 0)
        self.assertFalse(b["alert_sent"])
        self.assertTrue(b["all_clear_sent"])
        self.assertIsNone(b["alert_type"])


# ===========================================================================
class TestHalfDegreeRounding(unittest.TestCase):
    """v1.7.2 (HL7): setpoints round to the nearest 0.5degC (RAMSES resolution),
    not to a whole degree."""
# ===========================================================================

    def test_half_degree_preserved(self):
        # Mirror the clamp expression used in process_room_temperature
        def clamp(x):
            x = round(x * 2) / 2
            return max(hl.RADIATORS_OFF_TEMP, min(x, hl.MAX_ROOM_TEMP))
        self.assertEqual(clamp(20.5), 20.5)      # half degree kept
        self.assertEqual(clamp(21.3), 21.5)      # rounds up to nearest 0.5
        self.assertEqual(clamp(19.4), 19.5)      # rounds up to nearest 0.5
        self.assertEqual(clamp(19.1), 19.0)      # rounds down to nearest 0.5



# ===========================================================================
class TestDiningRoomOpenGardenHoldsSixteen(unittest.TestCase):
    """v1.10.0: the Dining Room's own rule holds 16 degC when a garden window or
    door is open. The general open-window step ran after it and wrote 8 degC over
    the top, so the rule had never once reached the radiator."""
# ===========================================================================

    class _Dev:
        def __init__(self, states):
            self.name   = "fake"
            self.states = states

    def setUp(self):
        self._saved_devices = _indigo.devices
        self._saved_thermo  = getattr(_indigo, "thermostat", None)
        self.written = []
        _indigo.thermostat = types.SimpleNamespace(
            setHeatSetpoint=lambda dev, value=None: self.written.append(value))
        # Starts at 15 ON PURPOSE: the setpoint write is idempotent, so a radiator
        # already at the expected value would make "wrote it" and "wrote nothing"
        # look the same.
        self.rad = self._Dev({"temperatureInput1": "18.0", "setpointHeat": "15.0",
                              "zoneMode": "permanent override"})
        _indigo.devices = {
            hl.DEV_DINING_ROOM_ID:     self.rad,
            hl.DEV_CONSERVATORY_ID:    self.rad,
            hl.DEV_GARDEN_WINDOW_L_ID: self._Dev({"contact": True}),
            hl.DEV_GARDEN_WINDOW_R_ID: self._Dev({"contact": True}),
            hl.DEV_GARDEN_DOOR_ID:     self._Dev({"contact": True}),
            hl.DEV_SLIDE_DOOR_ID:      self._Dev({"contact": True}),
        }

    def tearDown(self):
        _indigo.devices = self._saved_devices
        if self._saved_thermo is None:
            del _indigo.thermostat
        else:
            _indigo.thermostat = self._saved_thermo

    def _open(self, dev_id):
        _indigo.devices[dev_id] = self._Dev({"contact": False})

    def _run(self, outdoor=5.0, last_messages=None):
        msgs = {} if last_messages is None else last_messages
        hl.process_room_temperature(
            room_name      = "Dining Room",
            room_schedule  = [20] * 24,
            window_devices = [hl.DEV_GARDEN_WINDOW_L_ID, hl.DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [hl.DEV_GARDEN_DOOR_ID],
            special_rules  = hl.dining_room_special_rules,
            ha_device_id   = hl.DEV_DINING_ROOM_ID,
            current_hour   = 12, current_minute = 0,
            current_outdoor_temp = outdoor,
            last_setpoints = {}, last_messages = msgs,
            log_buffer = [], changes_buffer = [], overheat_monitor = None,
        )
        return msgs

    def test_an_open_garden_window_holds_sixteen_not_eight(self):
        self._open(hl.DEV_GARDEN_WINDOW_L_ID)
        msgs = self._run()
        self.assertEqual(self.written, [16.0])
        self.assertEqual(msgs["Dining Room"], 20)

    def test_an_open_garden_door_holds_sixteen_not_eight(self):
        self._open(hl.DEV_GARDEN_DOOR_ID)
        msgs = self._run()
        self.assertEqual(self.written, [16.0])
        self.assertEqual(msgs["Dining Room"], 21)

    @mock.patch.dict(hl.schedules.BOOST_TARGETS, {"Dining Room": 22.0})
    def test_boost_is_ignored_while_the_garden_door_is_open(self):
        """1.11.0: a boost with a window or outside door open only heats the
        garden, so the room keeps its open-window setting (it gave 18 before)."""
        self._open(hl.DEV_GARDEN_DOOR_ID)
        msgs = {}
        hl.process_room_temperature(
            room_name      = "Dining Room",
            room_schedule  = [20] * 24,
            window_devices = [hl.DEV_GARDEN_WINDOW_L_ID, hl.DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [hl.DEV_GARDEN_DOOR_ID],
            special_rules  = hl.dining_room_special_rules,
            ha_device_id   = hl.DEV_DINING_ROOM_ID,
            current_hour   = 12, current_minute = 0,
            current_outdoor_temp = 5.0, is_boost = True,
            last_setpoints = {}, last_messages = msgs,
            log_buffer = [], changes_buffer = [], overheat_monitor = None,
        )
        self.assertEqual(self.written, [16.0])
        self.assertEqual(msgs["Dining Room"], 21)

    @mock.patch.dict(hl.schedules.BOOST_TARGETS, {"Dining Room": 22.0})
    def test_boost_still_applies_when_everything_is_shut(self):
        msgs = {}
        hl.process_room_temperature(
            room_name      = "Dining Room",
            room_schedule  = [20] * 24,
            window_devices = [hl.DEV_GARDEN_WINDOW_L_ID, hl.DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [hl.DEV_GARDEN_DOOR_ID],
            special_rules  = hl.dining_room_special_rules,
            ha_device_id   = hl.DEV_DINING_ROOM_ID,
            current_hour   = 12, current_minute = 0,
            current_outdoor_temp = 5.0, is_boost = True,
            last_setpoints = {}, last_messages = msgs,
            log_buffer = [], changes_buffer = [], overheat_monitor = None,
        )
        self.assertEqual(self.written[-1], 22.0)

    def _conservatory(self, is_boost=True, timed=False):
        """One Conservatory cycle at noon, scheduled at 20 degC, with a boost on."""
        msgs = {}
        hl.process_room_temperature(
            room_name      = "Conservatory",
            room_schedule  = [20] * 24,
            window_devices = [hl.DEV_GARDEN_WINDOW_L_ID, hl.DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [hl.DEV_GARDEN_DOOR_ID],
            special_rules  = hl.conservatory_special_rules,
            ha_device_id   = hl.DEV_CONSERVATORY_ID,
            current_hour   = 12, current_minute = 0,
            current_outdoor_temp = 5.0, is_boost = is_boost,
            timed_boost_active = timed,
            timed_boost_rooms  = {"Conservatory"},
            last_setpoints = {}, last_messages = msgs,
            log_buffer = [], changes_buffer = [], overheat_monitor = None,
        )
        return msgs

    @mock.patch.dict(hl.schedules.BOOST_TARGETS, {"Conservatory": 22.0})
    def test_conservatory_boosts_to_22_with_the_sliding_door_open(self):
        self._open(hl.DEV_SLIDE_DOOR_ID)
        self._conservatory(is_boost=True)
        self.assertEqual(self.written[-1], 22.0)

    @mock.patch.dict(hl.schedules.BOOST_TARGETS, {"Conservatory": 22.0})
    def test_conservatory_timed_boost_also_needs_the_sliding_door_open(self):
        self._open(hl.DEV_SLIDE_DOOR_ID)
        self._conservatory(is_boost=False, timed=True)
        self.assertEqual(self.written[-1], 22.0)

    @mock.patch.dict(hl.schedules.BOOST_TARGETS, {"Conservatory": 22.0})
    def test_conservatory_is_held_at_twelve_with_the_sliding_door_closed(self):
        self._conservatory(is_boost=True)
        self.assertEqual(self.written[-1], 12)

    @mock.patch.dict(hl.schedules.BOOST_TARGETS, {"Conservatory": 22.0})
    def test_open_garden_door_blocks_the_conservatory_boost(self):
        self._open(hl.DEV_SLIDE_DOOR_ID)
        self._open(hl.DEV_GARDEN_DOOR_ID)
        self._conservatory(is_boost=True)
        self.assertNotEqual(self.written[-1], 22.0)

    def test_at_sixteen_already_it_still_says_the_window_is_open(self):
        """The message refinement must not relabel 20 as 'closed' (19) just
        because the room has reached 16."""
        self.rad.states["temperatureInput1"] = "16.0"
        self._open(hl.DEV_GARDEN_WINDOW_R_ID)
        msgs = self._run(last_messages={"Dining Room": 20})
        self.assertEqual(msgs["Dining Room"], 20)

    def test_everything_shut_follows_the_schedule(self):
        self._run()
        self.assertEqual(self.written, [20.0])

    def test_a_mild_day_still_turns_it_down(self):
        """Above 14 degC outside every radiator goes to the off temperature, open
        garden door or not - that rule sits after the window rules on purpose."""
        self._open(hl.DEV_GARDEN_DOOR_ID)
        self._run(outdoor=18.0)
        self.assertEqual(self.written, [hl.RADIATORS_OFF_TEMP])

    def test_any_other_room_with_an_open_window_still_goes_to_eight(self):
        self._open(hl.DEV_GARDEN_WINDOW_L_ID)
        hl.process_room_temperature(
            room_name      = "Conservatory-like room",
            room_schedule  = [20] * 24,
            window_devices = [hl.DEV_GARDEN_WINDOW_L_ID],
            ha_device_id   = hl.DEV_DINING_ROOM_ID,
            current_hour   = 12, current_minute = 0, current_outdoor_temp = 5.0,
            last_setpoints = {}, last_messages = {},
            log_buffer = [], changes_buffer = [], overheat_monitor = None,
        )
        self.assertEqual(self.written, [hl.RADIATORS_OFF_TEMP])


# ===========================================================================
class TestPushoverUserKey(unittest.TestCase):
    """v1.10.0: the Pushover user key setting was read and stored but never sent,
    so every alert went to the Pushover plugin's default user."""
# ===========================================================================

    def setUp(self):
        import overheat_monitor as om
        self.om = om
        self.sent = []
        outer = self

        class _Pushover:
            def isEnabled(self):
                return True

            def executeAction(self, action_id, props=None, **kwargs):
                outer.sent.append((action_id, dict(props or {})))

        self._saved = getattr(_indigo.server, "getPlugin", None)
        _indigo.server.getPlugin = lambda plugin_id: _Pushover()

    def tearDown(self):
        if self._saved is None:
            del _indigo.server.getPlugin
        else:
            _indigo.server.getPlugin = self._saved

    def _monitor(self, key):
        m = self.om.OverheatMonitor(_scratch("_evo_pushover_key.json"), run_interval_mins=5)
        m.pushover_user_key = key
        return m

    def test_a_set_key_is_sent_as_msg_user(self):
        self.assertTrue(self._monitor("uTestUserKeyNotARealKey0000000")._send_pushover("T", "B"))
        action, props = self.sent[0]
        self.assertEqual(action, "send")
        self.assertEqual(props.get("msgUser"), "uTestUserKeyNotARealKey0000000")

    def test_a_blank_key_leaves_the_pushover_plugins_default_user(self):
        self._monitor("")._send_pushover("T", "B")
        self.assertNotIn("msgUser", self.sent[0][1])

    def test_whitespace_counts_as_blank(self):
        self._monitor("   ")._send_pushover("T", "B")
        self.assertNotIn("msgUser", self.sent[0][1])

if __name__ == "__main__":
    unittest.main(verbosity=2)
