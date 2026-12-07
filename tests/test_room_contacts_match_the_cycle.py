#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_room_contacts_match_the_cycle.py
# Description: The Heating page decides which rooms have a window or outside door open
#              from heating_logic.ROOM_CONTACTS. The heating cycle passes each room its
#              own window and door lists. The two must name the same contacts for every
#              room, or the page and the radiators would disagree about which hand
#              settings an open window beats. No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

PLANS = ("Bathroom", "Bathroom_Guest", "Bedroom_1", "Bedroom_2", "Bedroom_2_Guest",
         "Bedroom_3", "Bedroom_3_Guest", "En_Suite", "Conservatory", "Dining_Room",
         "Hall_Bedroom", "Hall_Kitchen", "Living_Room_Front", "Living_Room_Door",
         "Utility_Room")


def test_every_room_watches_the_same_contacts_on_the_page_and_in_the_cycle(
        hl, plugin_mod, monkeypatch):
    for name in PLANS:
        monkeypatch.setattr(plugin_mod.schedules, name, [20] * 24, raising=False)
    rooms = {}
    p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
    p.pluginPrefs = {}
    p.overheat = None
    p.store = {"is_guest_2": False, "is_guest_3": False, "is_away": False,
               "is_boost": False, "is_both_out": False, "last_setpoints": {},
               "last_messages": {}, "log_buffer": [], "changes_buffer": [],
               "timed_boost_active": False, "cancel_boost_holds": {}}
    p._safe_process_room = lambda **kw: rooms.__setitem__(
        kw["room_name"], (tuple(kw.get("window_devices") or ()),
                          tuple(kw.get("door_devices") or ())))
    p._en_suite_overheat_target = lambda: None
    p._note_en_suite_morning_cancelled = lambda active: None
    p._event_log_dump_enabled = lambda: False
    p._save_state = lambda: None
    p._process_all_rooms(12, 0, 0.0, 5.0, 5)
    assert len(rooms) == 12
    assert rooms == {room: (tuple(w), tuple(d))
                     for room, (w, d) in hl.ROOM_CONTACTS.items()}
