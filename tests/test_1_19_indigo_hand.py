#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_1_19_indigo_hand.py
# Description: 1.19.0 - a setpoint a person changes THROUGH Indigo (the client, the Home
#              app, a dashboard) is held like one changed by hand, instead of being put
#              back by the next cycle. RAMSES ESP tags both that and this plugin's own
#              sends "indigo", so the plugin tells them apart by what it last sent.
# Author:      CliveS & Claude Opus 5.5
# Date:        09-10-2026
# Version:     1.0

import json
import time
import os
import types
import unittest
from datetime import datetime, timedelta

from test_timed_overrides import FakeZone, _Base, _indigo, hl, plugin_mod
from house_clock import house_epoch, house_now
import scratch_folders

_STAMP = "%Y-%m-%d %H:%M:%S"
PLAN = [16] * 7 + [20] * 15 + [16] * 2


def _through_indigo(dev, changed, setpoint="20.0", mode="permanent override"):
    dev.states.update({"setpointSource": "indigo", "zoneMode": mode,
                       "setpointHeat": setpoint, "setpointChangedAt": changed.strftime(_STAMP)})
    return dev


class TestTellingThemApart(unittest.TestCase):

    def setUp(self):
        hl._MANUAL_ANNOUNCED.clear()
        hl._SENT.clear()
        hl.set_hand_hold_minutes(hl.HAND_HOLD_DEFAULT_MINS)

    def tearDown(self):
        hl._SENT.clear()
        hl.set_hand_hold_minutes(hl.HAND_HOLD_DEFAULT_MINS)

    # ---- 1.28.0: a change through Indigo is held for a set time ----

    def test_a_change_through_indigo_is_held_for_an_hour_from_when_it_was_made(self):
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 7, 47, 18))
        _through_indigo(dev, datetime(2026, 10, 9, 7, 52, 50))
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 0)),
                         datetime(2026, 10, 9, 8, 52, 50))
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 52, 50)))

    def test_the_hour_runs_through_a_plan_change(self):
        # 24-Nov-2026: an En Suite 24 set at 09:58 was handed back at the 10am change.
        plan = [19] * 7 + [20] * 3 + [18] * 14
        dev = FakeZone()
        hl.note_sent(dev, 20.0, when=datetime(2026, 11, 24, 9, 55))
        _through_indigo(dev, datetime(2026, 11, 24, 9, 58, 30), setpoint="24.0")
        self.assertEqual(hl.manual_hold_until(dev, plan, now=datetime(2026, 11, 24, 10, 4)),
                         datetime(2026, 11, 24, 10, 58, 30))

    def test_the_hour_runs_past_midnight(self):
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 21, 0))
        _through_indigo(dev, datetime(2026, 10, 9, 23, 30))
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 10, 0, 10)),
                         datetime(2026, 10, 10, 0, 30))

    def test_the_length_is_the_setting(self):
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 7, 47))
        _through_indigo(dev, datetime(2026, 10, 9, 8, 0))
        hl.set_hand_hold_minutes("90")
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 5)),
                         datetime(2026, 10, 9, 9, 30))

    def test_a_change_at_the_controller_keeps_the_old_rule_with_the_length_at_0(self):
        hl.set_hand_hold_minutes(0)
        dev = FakeZone()
        dev.states.update({"setpointSource": "manual", "zoneMode": "temporary override",
                           "setpointHeat": "22.0",
                           "setpointChangedAt": datetime(2026, 10, 9, 8, 15).strftime(_STAMP)})
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 12, 0)),
                         datetime(2026, 10, 9, 22, 0))

    def test_the_setting_is_read_safely(self):
        c = hl.coerce_hand_hold_mins
        self.assertEqual([c("60"), c(" 45 "), c("90.0"), c(0), c("0")], [60, 45, 90, 0, 0])
        self.assertEqual([c(""), c(None), c("an hour"), c(True)], [60, 60, 60, 60])
        self.assertEqual([c("-5"), c("100000")], [0, hl.HAND_HOLD_MAX_MINS])

    def test_the_log_gives_the_end_to_the_minute(self):
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 13, 0))
        _through_indigo(dev, datetime(2026, 10, 9, 13, 5), setpoint="22.0")
        lines = []
        orig = hl._log
        hl._log = lambda msg, **k: lines.append(msg)
        try:
            hl.check_manual_hold("En Suite", dev, PLAN, now=datetime(2026, 10, 9, 13, 6))
        finally:
            hl._log = orig
        self.assertEqual(lines, ["En Suite was set to 22 degrees by hand through Indigo, so the "
                                 "heating plugin leaves it alone until 2:05pm."])

    # ---- 1.29.0: the holds are published for the Heating page ----

    def test_held_rooms_are_listed_with_their_end_in_seconds(self):
        held, ours, fixed = FakeZone(dev_id=1), FakeZone(dev_id=2), FakeZone(dev_id=3)
        made = house_now().replace(microsecond=0) - timedelta(minutes=10)
        hl.note_sent(held, 8.0, when=made - timedelta(minutes=5))
        _through_indigo(held, made, setpoint="22.0")
        fixed.states.update({"setpointSource": "manual", "zoneMode": "permanent override",
                             "setpointHeat": "20.0", "setpointChangedAt": made.strftime(_STAMP)})
        rooms = ((1, "En Suite", PLAN), (2, "Hall", PLAN), (3, "Bathroom", PLAN), (4, "Gone", PLAN))
        out = hl.hand_holds(rooms, {1: held, 2: ours, 3: fixed})
        self.assertEqual(set(out), {"1", "3"}, "a room not held, and one that cannot be read, are left out")
        self.assertEqual(out["1"]["room"], "En Suite")
        self.assertAlmostEqual(out["1"]["until"], house_epoch(made + timedelta(minutes=60)), delta=1)
        # 1.35.0: a permanent setting made at the controller ends after the same hour.
        self.assertEqual(out["3"]["room"], "Bathroom")
        self.assertAlmostEqual(out["3"]["until"], house_epoch(made + timedelta(minutes=60)), delta=1)
        hl.set_hand_hold_minutes(0)
        self.assertEqual(hl.hand_holds(rooms, {3: fixed})["3"], {"room": "Bathroom", "until": None})
        import json
        json.dumps(out)      # it goes into plugin_state.json as it is

    def test_a_hold_that_has_run_out_is_not_listed(self):
        dev = FakeZone(dev_id=1)
        made = house_now() - timedelta(minutes=61)
        hl.note_sent(dev, 8.0, when=made - timedelta(minutes=5))
        _through_indigo(dev, made, setpoint="22.0")
        self.assertEqual(hl.hand_holds(((1, "En Suite", PLAN),), {1: dev}), {})

    # ---- with the setting at 0, the rule from 1.19.0 ----

    def test_a_person_changing_it_after_us_is_held_until_the_plan_moves(self):
        hl.set_hand_hold_minutes(0)
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 7, 47, 18))
        _through_indigo(dev, datetime(2026, 10, 9, 7, 52, 50))
        end = hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 0))
        self.assertEqual(end, datetime(2026, 10, 9, 22, 0))

    def test_a_permanent_setting_through_indigo_is_not_held_for_good(self):
        # RAMSES sends Indigo's own thermostat command as permanent; nobody chose that.
        hl.set_hand_hold_minutes(0)
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 21, 0))
        _through_indigo(dev, datetime(2026, 10, 9, 22, 30))
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 23, 0)),
                         datetime(2026, 10, 10, 0, 0))
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 10, 0, 0)))

    def test_our_own_send_coming_back_is_not_a_hold(self):
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 7, 57, 21))
        _through_indigo(dev, datetime(2026, 10, 9, 7, 57, 25), setpoint="8.0",
                        mode="temporary override")
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 0)))

    def test_a_change_older_than_our_last_send_is_not_a_hold(self):
        # Our send has not been confirmed yet; the zone still shows the earlier value.
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 7, 57, 21))
        _through_indigo(dev, datetime(2026, 10, 9, 7, 10, 0), setpoint="12.0")
        self.assertIsNone(hl.manual_hold_until(dev, [8] * 24, now=datetime(2026, 10, 9, 7, 58)))

    def test_with_nothing_on_record_the_change_is_taken_as_ours(self):
        dev = _through_indigo(FakeZone(), datetime(2026, 10, 9, 7, 52, 50))
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 0)))

    def test_an_unreadable_setpoint_is_not_a_hold(self):
        dev = FakeZone()
        hl.note_sent(dev, 8.0, when=datetime(2026, 10, 9, 7, 47))
        _through_indigo(dev, datetime(2026, 10, 9, 7, 52), setpoint="")
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 10, 9, 8, 0)))

    def test_a_hand_change_on_the_controller_still_holds_for_good(self):
        hl.set_hand_hold_minutes(0)      # with the usual 60 it ends after an hour (1.35.0)
        dev = FakeZone()
        dev.states.update({"setpointSource": "manual", "zoneMode": "permanent override",
                           "setpointHeat": "20.0",
                           "setpointChangedAt": datetime(2026, 10, 9, 7, 52).strftime(_STAMP)})
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 12, 1)),
                         "permanent")


class TestTheRecord(_Base):

    def test_send_setpoint_records_what_it_sent(self):
        zone = FakeZone()
        before = house_now().replace(microsecond=0)    # the record is house time (07-12-2026)
        hl.send_setpoint(zone, 17.5)
        value, when, epoch = hl._SENT[zone.id]
        self.assertEqual(value, 17.5)
        self.assertGreaterEqual(when, before)
        self.assertAlmostEqual(epoch, time.time(), delta=5)   # the real clock (1.25.0)

    def test_the_record_survives_a_round_trip_and_junk_is_skipped(self):
        hl.note_sent(FakeZone(dev_id=11), 8.0, when=datetime(2026, 10, 9, 7, 47, 18))
        snap = json.loads(json.dumps(hl.sent_snapshot()))
        hl._SENT.clear()
        snap["bad"] = ["x"]
        snap["22"] = ["nine", "2026-10-09T07:00:00"]
        hl.restore_sent(snap)
        hl.restore_sent("not a dict")
        self.assertEqual(hl._SENT, {11: (8.0, datetime(2026, 10, 9, 7, 47, 18), hl._now_epoch(datetime(2026, 10, 9, 7, 47, 18)))})

    def test_the_plugin_saves_and_reloads_it_with_the_setpoint_cache(self):
        p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
        p.data_dir = scratch_folders.scratch_dir()
        p.store = {"last_setpoints": {}, "last_messages": {}}
        hl.note_sent(FakeZone(dev_id=11), 8.0, when=datetime(2026, 10, 9, 7, 47, 18))
        p._save_setpoint_cache()
        hl._SENT.clear()
        p._load_state()
        self.assertEqual(hl._SENT, {11: (8.0, datetime(2026, 10, 9, 7, 47, 18), hl._now_epoch(datetime(2026, 10, 9, 7, 47, 18)))})
        self.assertTrue(os.path.exists(os.path.join(p.data_dir, "setpoint_cache.json")))


class TestTheCycleLeavesItAlone(_Base):

    def setUp(self):
        super().setUp()
        hl._MANUAL_ANNOUNCED.clear()
        self.lines = []
        self._saved_log = hl._log
        hl._log = lambda msg, **k: self.lines.append(msg)

    def tearDown(self):
        hl._log = self._saved_log
        super().tearDown()

    def _run(self, zone):
        _indigo.devices[zone.id] = zone
        hl.process_room_temperature(
            room_name="Bedroom 2", room_schedule=[8] * 24, ha_device_id=zone.id,
            current_hour=12, current_minute=5, current_outdoor_temp=5.0,
            last_setpoints={}, last_messages={}, log_buffer=[], changes_buffer=[],
            overheat_monitor=None,
        )

    def test_a_room_turned_up_through_indigo_is_not_put_back(self):
        zone = FakeZone(ends_in=None)
        hl.note_sent(zone, 8.0, when=house_now() - timedelta(minutes=6))
        _through_indigo(zone, house_now() - timedelta(minutes=1))
        self._run(zone)
        self.assertEqual(self.ramses.calls, [])
        self.assertEqual(self.permanent, [])
        self.assertTrue(any("set to 20 degrees by hand through Indigo" in l for l in self.lines))

    def test_our_own_setting_is_still_renewed(self):
        zone = FakeZone(setpoint="8.0", ends_in=10)
        hl.note_sent(zone, 8.0, when=house_now() - timedelta(minutes=110))
        _through_indigo(zone, house_now() - timedelta(minutes=110), setpoint="8.0",
                        mode="temporary override")
        self._run(zone)
        self.assertEqual(len(self.ramses.calls), 1)


class TestSummerToo(_Base):

    def test_a_room_turned_up_through_indigo_is_left_alone_in_summer(self):
        self.ramses.pluginVersion = "1.15.0"
        p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
        p.pluginPrefs = {"enSuiteDryingTemp": "20"}
        p.store = {"en_suite_drying_active": False, "last_setpoints": {}, "last_messages": {}}
        p._save_state = lambda: None
        saved = []
        p._save_setpoint_cache = lambda: saved.append(True)
        p._summer_window = lambda: (6, 1, 10, 14)
        for dev_id in hl.ALL_RADIATOR_IDS:
            _indigo.devices[dev_id] = FakeZone(dev_id=dev_id, setpoint="8.0")
        _indigo.devices[hl.DEV_EN_SUITE_FLOOR_HEAT_ID] = types.SimpleNamespace(onState=False)
        room = _indigo.devices[hl.DEV_BEDROOM_3_ID]
        hl.note_sent(room, 8.0, when=house_now() - timedelta(minutes=10))
        _through_indigo(room, house_now() - timedelta(minutes=2), setpoint="19.0")
        p._apply_summer_off()
        self.assertNotIn(hl.DEV_BEDROOM_3_ID, [c[1] for c in self.ramses.calls])
        # What was sent is saved, because the heating cycle that normally does it is off.
        self.assertEqual(saved, [True])


if __name__ == "__main__":
    unittest.main()
