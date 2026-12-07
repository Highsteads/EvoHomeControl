#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_1_35_manual_one_hour.py
# Description: 1.35.0 - a radiator changed by hand on its valve, at the Evohome controller
#              or in the Evohome app goes back to its plan after the same hour as one
#              changed through Indigo, permanent setting or not; and the Conservatory's
#              shut sliding door beats such a change at once. On 28-11-2026 the
#              Conservatory was set to 25 by hand and stayed there for 26 hours with the
#              door shut. CliveS, 29-11-2026: "make any radiator that is manually
#              increased or decreased to go back to the schedule after 1 hour and not
#              stay at the manual overide".
# Author:      CliveS & Claude Fable 5.2
# Date:        29-11-2026
# Version:     1.0

import unittest
from datetime import datetime, timedelta

from test_fixes_1_12 import FakeDevice, _indigo, hl      # first: it installs the indigo stand-in
from test_timed_overrides import FakeZone
from test_1_22_open_window import _Rooms, _STAMP          # noqa: E402
from house_clock import house_ago, house_epoch, house_now

PLAN = [16] * 7 + [20] * 15 + [16] * 2


def _by_hand(dev, changed, mode="permanent override", setpoint="25.0"):
    dev.states.update({"setpointSource": "manual", "zoneMode": mode,
                       "setpointHeat": setpoint, "setpointChangedAt": changed.strftime(_STAMP)})
    return dev


class TestAnHourThenThePlan(unittest.TestCase):

    def setUp(self):
        hl._MANUAL_ANNOUNCED.clear()
        hl._SENT.clear()
        hl.set_hand_hold_minutes(hl.HAND_HOLD_DEFAULT_MINS)

    def tearDown(self):
        hl.set_hand_hold_minutes(hl.HAND_HOLD_DEFAULT_MINS)

    def test_a_permanent_setting_made_on_the_valve_ends_after_an_hour(self):
        dev = _by_hand(FakeZone(), datetime(2026, 11, 28, 13, 38, 56))
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 14, 0)),
                         datetime(2026, 11, 28, 14, 38, 56))
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 14, 38, 56)))
        # The day it happened: still 25 at 15:50 the next afternoon.
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 29, 15, 50)))

    def test_a_timed_setting_made_at_the_controller_ends_after_an_hour_too(self):
        dev = _by_hand(FakeZone(), datetime(2026, 11, 28, 8, 15), mode="temporary override")
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 9, 0)),
                         datetime(2026, 11, 28, 9, 15))
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 9, 15)))

    def test_turned_down_is_treated_as_turned_up(self):
        dev = _by_hand(FakeZone(), datetime(2026, 11, 28, 8, 15), setpoint="10.0")
        self.assertIsNotNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 9, 14)))
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 9, 16)))

    def test_the_length_follows_the_setting(self):
        hl.set_hand_hold_minutes("90")
        dev = _by_hand(FakeZone(), datetime(2026, 11, 28, 8, 0))
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 9, 15)),
                         datetime(2026, 11, 28, 9, 30))

    def test_with_the_length_at_0_the_old_rules_stand(self):
        hl.set_hand_hold_minutes(0)
        dev = _by_hand(FakeZone(), datetime(2026, 11, 28, 8, 0))
        self.assertEqual(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 12, 5)), "permanent")

    def test_back_on_the_timetable_is_still_not_a_hold(self):
        dev = _by_hand(FakeZone(), datetime(2026, 11, 28, 8, 0), mode="schedule")
        self.assertIsNone(hl.manual_hold_until(dev, PLAN, now=datetime(2026, 11, 28, 8, 5)))

    def test_the_log_gives_the_end_and_never_says_permanent(self):
        lines, saved = [], hl._log
        hl._log = lambda msg, **k: lines.append(msg)
        try:
            dev = _by_hand(FakeZone(), house_now() - timedelta(minutes=5))
            self.assertTrue(hl.check_manual_hold("Bedroom 2", dev, PLAN))
        finally:
            hl._log = saved
        self.assertEqual(len(lines), 1)
        self.assertIn("Bedroom 2 was set to 25 degrees by hand, so the heating plugin leaves "
                      "it alone until ", lines[0])
        self.assertNotIn("permanent", lines[0])

    def test_the_heating_page_gets_an_end_time(self):
        made = house_now().replace(microsecond=0) - timedelta(minutes=10)
        dev = _by_hand(FakeZone(dev_id=3), made)
        out = hl.hand_holds(((3, "Bathroom", PLAN),), {3: dev})
        self.assertAlmostEqual(out["3"]["until"], house_epoch(made + timedelta(minutes=60)), delta=1)


class TestTheShutSlidingDoor(_Rooms):

    def setUp(self):
        super().setUp()
        hl._DOOR_BEAT_ANNOUNCED.clear()
        hl.set_hand_hold_minutes(hl.HAND_HOLD_DEFAULT_MINS)

    def _conservatory(self, door_contact, source="manual", minutes_ago=5):
        dev = self._zone(dev_id=hl.DEV_CONSERVATORY_ID, setpointHeat="25.0",
                         zoneMode="permanent override", setpointSource=source,
                         setpointChangedAt=house_ago(minutes_ago))
        if door_contact is None:
            _indigo.devices.pop(hl.DEV_SLIDE_DOOR_ID, None)
        else:
            _indigo.devices[hl.DEV_SLIDE_DOOR_ID] = FakeDevice({"contact": door_contact})
        return dev

    def _go(self):
        return self._run(room="Conservatory", dev_id=hl.DEV_CONSERVATORY_ID, windows=(),
                         doors=(), special=hl.conservatory_special_rules)

    def test_set_to_25_on_the_valve_with_the_door_shut_goes_back_to_12(self):
        self._conservatory(True)
        msgs = self._go()
        self.assertEqual(self.written, [(hl.DEV_CONSERVATORY_ID, 12)])
        self.assertEqual(msgs["Conservatory"], 5)

    def test_it_says_so_once(self):
        self._conservatory(True)
        self._go()
        self._go()
        said = [line for line in self.lines if "sliding door is shut" in line]
        self.assertEqual(said, ["Conservatory was set by hand, but its sliding door is shut, "
                                "so the heating plugin puts it back on its plan."])

    def test_with_the_door_open_the_hand_setting_is_held(self):
        self._conservatory(False)
        self._go()
        self.assertEqual(self.written, [])

    def test_a_door_that_cannot_be_read_does_not_override_it(self):
        dev = self._conservatory(None)
        self.assertFalse(hl.door_shut_beats_hand("Conservatory", dev))
        _indigo.devices[hl.DEV_SLIDE_DOOR_ID] = FakeDevice({})
        self.assertFalse(hl.door_shut_beats_hand("Conservatory", dev))

    def test_a_setting_made_through_indigo_is_beaten_too(self):
        # 1.35.1, CliveS: "a shut door always wins".
        dev = self._conservatory(True, source="indigo")
        self.assertTrue(hl.door_shut_beats_hand("Conservatory", dev))
        msgs = self._go()
        self.assertEqual(self.written, [(hl.DEV_CONSERVATORY_ID, 12)])
        self.assertEqual(msgs["Conservatory"], 5)
        out = hl.hand_holds(((hl.DEV_CONSERVATORY_ID, "Conservatory", PLAN),),
                            {hl.DEV_CONSERVATORY_ID: dev})
        self.assertEqual(out, {})

    def test_through_indigo_with_the_door_open_keeps_its_hour(self):
        self._conservatory(False, source="indigo")
        saved = hl._changed_through_indigo
        hl._changed_through_indigo = lambda dev, changed: True
        try:
            self._go()
        finally:
            hl._changed_through_indigo = saved
        self.assertEqual(self.written, [])

    def test_no_other_room_is_touched(self):
        dev = self._conservatory(True)
        self.assertFalse(hl.door_shut_beats_hand("Dining Room", dev))

    def test_the_heating_page_does_not_list_it_as_held(self):
        dev = self._conservatory(True)
        rooms = ((hl.DEV_CONSERVATORY_ID, "Conservatory", PLAN),)
        self.assertEqual(hl.hand_holds(rooms, {hl.DEV_CONSERVATORY_ID: dev}), {})
        _indigo.devices[hl.DEV_SLIDE_DOOR_ID] = FakeDevice({"contact": False})
        self.assertIn(str(hl.DEV_CONSERVATORY_ID), hl.hand_holds(rooms, {hl.DEV_CONSERVATORY_ID: dev}))


if __name__ == "__main__":
    unittest.main()
