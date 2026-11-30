#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    plugin.py
# Description: EvoHome Heating Controller — Indigo plugin main class
#              Converted from EvoHome_Radiator_Update.py v8.14
# Author:      CliveS & Claude Opus 5, Claude Opus 5.5, Claude Fable 5.2 & Codex GPT-6; Codex GPT-6 (1.23.0)
# Date:        30-11-2026 UK
# Version:     1.35.1
#
# v1.35.1 (30-11-2026): the Conservatory's shut sliding door beats every change made by hand, one
#   made through Indigo included (CliveS: "a shut door always wins"). heating_logic.
#   door_shut_beats_hand no longer asks where the change came from; 1.35.0 let a change through
#   Indigo keep its hour. A positive shut reading only, as before.
#
# v1.35.0 (29-11-2026): every change made by hand is held for handHoldMinutes (60), wherever it was
#   made. A change at the controller, on a valve or in the Evohome app used to last until the plan
#   next changed, or for good while it stayed a permanent setting: the Conservatory sat at 25 for 26
#   hours from 13:38 on 28-11 with its sliding door shut. CliveS: "make any radiator that is manually
#   increased or decreased to go back to the schedule after 1 hour and not stay at the manual
#   overide". heating_logic.manual_hold_end_epoch: one length for "manual" and "indigo"; 0 keeps the
#   old rules for both. Also the Conservatory's shut sliding door beats a change made that way at
#   once (door_shut_beats_hand, a positive shut reading only; a change through Indigo keeps its
#   hold). test_1_35_manual_one_hour.py.
#
# v1.34.2 (26-11-2026): the hourly "** SNOW FORECAST **" line is INFO, not WARNING (CliveS: not wanted
#   in the Event Log). With the dump pref off it stays out of the Event Log; the daily log keeps it.
#
# v1.34.1 (26-11-2026): the "[Snow] Forecast detected" Event Log line is written once when snow
#   enters the forecast (the same rising edge as the snowForecastDetected event), not every 5-minute
#   cycle. The heating boost is unchanged.
#
# v1.34.0 (26-11-2026): a gentler overheat rule on trial in two rooms (CliveS: "Yes, trial it").
#   heating_logic.GENTLE_OVERHEAT_ROOMS = Dining Room and Living Room Door: check_overheating hands
#   them to _gentle_overheat, which leaves the target alone and lowers it by GENTLE_BACKOFF (1) only
#   after GENTLE_SUSTAIN_MINUTES (30) more than GENTLE_TRIGGER (1.5) above target, back at once within
#   GENTLE_RELEASE (0.5). No coast, no early closing, no 45-minute wait. The other rooms are unchanged.
#
# v1.33.0 (26-11-2026): the En Suite morning is 22 degrees and is not cut for overheating (CliveS:
#   "Exempt it and increase the temperature to 22c during this time"). heating_logic
#   EN_SUITE_MORNING_TEMP 22 (20 since 1.20.0); process_room_temperature takes overheat_exempt, which
#   skips check_overheating and releases any hold, as a boost does; _run_heating_cycle passes it True
#   while store en_suite_morning_active. Measured that morning: 20.1 reached at 08:21, the overheat
#   rule then held 14 from 08:25 to 09:10, and the room read 19.1 at 09:30.
#
# v1.32.0 (25-11-2026): the Boost variable follows the timed boost's rules (CliveS: "make the global Boost
#   variable follow the same rules"). heating_logic.boost_wins(room, is_boost, timed_active, timed_rooms,
#   is_away) is now the one answer (timed_boost_wins is kept as a wrapper). store boost_started = when the
#   variable went to yes (_note_boost_variable, saved and restored; unknown after a start with nothing
#   saved, and then a hand setting stands). boost_since_for picks the later start that applies to a room.
#   hand_holds takes replaced_before={room: epoch}.
#
# v1.31.1 (25-11-2026): the En Suite floor is back to 6am and 14 degrees (CliveS: "I do not need the
#   floor being changed from what it is at present, it is only to take off the chill from the tiles").
#   Only the two defaults changed: heating_logic FLOOR_HEAT_ON_TEMP 14 and EN_SUITE_FLOOR_START_HOUR 6,
#   and the same in PluginConfig.xml. The settings and the early-start code of 1.31.0 stay, unused at
#   these values. Measured from the floor's switch: the mat draws about 180 W, 0.4 to 0.6 kWh a morning.
#
# v1.31.0 (25-11-2026): the En Suite floor starts at 4am and heats to 20 (CliveS: "start the floor at
#   4am and lift its limit"). Measured 17 to 25-11, 0 to 4 degC outside: the floor read 7 to 8 at 6am,
#   took two hours to reach the old 14 and then gave the room nothing, while the radiator, calling all
#   night, left the room at 19 at 9:30 against 20. _check_en_suite_morning switches the floor alone on
#   from heating_logic.floor_start_hour() (setting enSuiteFloorStartHour, 2 to 6, default 4) and marks
#   store en_suite_floor_early (saved); at 6am the morning takes the floor over, or it is switched off
#   if the morning does not start; away, the window interlock and the summer shut-off stop it as they
#   stop the morning. The floor heats to heating_logic.floor_heat_temp() (setting enSuiteFloorTemp, 5
#   to 27 whole degrees, default 20). The radiator's 6am to 10am 20 degrees is unchanged.
#
# v1.30.0 (25-11-2026): a timed boost holds its rooms at the boost temperature for the whole time.
#   heating_logic.timed_boost_wins(room, active, rooms, is_away) is the one answer: where it is True the
#   overheat and passive-warmth holds, the mild-weather cut-off and both-out no longer lower the room, and
#   a setting made by hand BEFORE the boost started (store timed_boost_started, epoch seconds, saved and
#   restored) is replaced by it (hand_set_before). An open window or outside door, Away and the
#   Conservatory's shut sliding door still beat a boost, and a setting made by hand during it is still held.
#   timed_boost_outcome: a room held by hand carries by_hand True, until, and the radiator's OWN setpoint as
#   requested (last_setpoints is out of date for a room the check skips: on 25-Nov the Heating page said
#   'kept at 20' and 'kept at 14' for two rooms that were at 22 by hand); blocked names Away or the shut door.
#
# v1.29.0 (24-11-2026): plugin_state.json carries hand_holds: {device id: {room, until}} for every room
#   being left alone because somebody set it by hand, until in seconds since the epoch or null for a
#   permanent setting made at the controller. Recorded every tick by _record_hand_holds (guarded, saved
#   only when it changes) from heating_logic.hand_holds / manual_hold_end_epoch. Dashboards 3.72.0 shows
#   it on each radiator tile.
#
# v1.28.0 (24-11-2026): a temperature set through Indigo (the client, the Home app, a dashboard) is held
#   for a set time, 60 minutes unless changed (setting handHoldMinutes, 0 to 720; blank or not a number
#   gives 60), and then the room goes back to its plan. It was held until the plan next changed, which
#   on 24-Nov gave an En Suite 24 two minutes and a Bedroom 1 change fourteen hours. The hold runs from
#   setpointChangedAtEpoch in real seconds, through a plan change and past midnight. 0 keeps the old
#   rule. A change at the controller, on a valve or in the Evohome app is unchanged. An open window
#   still beats it. heating_logic: _HAND_HOLD, coerce_hand_hold_mins, set_hand_hold_minutes.
#
# v1.27.1 (24-11-2026): "Radiator settings are reaching Evohome again" waits for the controller. It was
#   logged as soon as RAMSES ESP accepted a command to send, twice on 24-Nov while the controller could
#   not be heard at all. heating_logic now keeps the accepted command in _REFUSAL_ANNOUNCED["await"] and
#   calls the outage over only when that zone shows the temperature sent and a controller report
#   (lastSeen) no older than the command. Not taken up in RECOVERY_WAIT_SECS (600): forgotten, outage
#   stays open. A fresh refusal cancels the wait.
#
# v1.27.0 (10-11-2026): no overheat judgement for 90 minutes after a room's target steps down by a
#   degree or more (overheat_monitor 1.6; setting overheatHoldOffMins, 0 to 720, blank or not a number
#   gives 90, 0 = no wait). Seven of the sixteen alerts of 27-Oct to 05-Nov fired within minutes of the
#   8pm or 10pm set-back. The radiator is turned down exactly as before and the status menu still lists
#   the room; only the alert/log judgement waits, and the wait does not count towards "too warm for six
#   hours". Alert wording made true when sent: how long the radiator has really been turned down (it
#   said "for a while"), a recent step down named with its time, "1 degree", "about 4 days". Alerts
#   remain switched off (ALERT_WHEN_RADIATOR_DOWN = False, 1.25.9), so none of this sends anything today.
#
# v1.26.0 (09-11-2026): after each heating check during a timed boost, plugin_state.json carries
#   timed_boost_outcome: per boost room the target, the temperature asked for and, when that is
#   lower, why (boost_outcome() + BOOST_HELD_REASONS, from the room's message code). Cleared on
#   start, cancel and expiry. Dashboards 3.70.0 shows it room by room on the Heating page.
#
# v1.25.10 (09-11-2026): Boost acts at once. Starting a timed boost asks for a heating cycle and
#   the worker wakes within a second (it used to wait for the five-minute cycle, 3m47s and 4m08s
#   measured 05/06-Nov). A boosted room below its target is no longer held back by a coast or
#   passive-warmth hold left over from its normal plan; real overheating above target, windows,
#   doors and Away still win. Paced delivery of the commands is RAMSES ESP 1.18.1.
#
# v1.25.9 (06-11-2026): a room that is too warm with its radiator already turned down no longer sends a
#   Pushover, email, trigger event or all-clear (overheat_monitor 1.5, ALERT_WHEN_RADIATOR_DOWN = False).
#   It was the room cooling slowly, and CliveS did not want telling. The log line and the status menu stay.
#
# v1.25.8 (01-11-2026): the fallback warning names the RAMSES ESP version each kind of setting needs:
#   1.12.0 for timed settings, 1.15.0 for settings with an end time. It said 1.12.0 for both.
#
# v1.25.7 (01-11-2026): the En Suite window interlock, the timetable check and the window/door check in
#   _tick run through _run_guarded too, so a lasting fault in one is logged once with its traceback (and
#   once when it clears) instead of a warning every 30 seconds.
#
# v1.25.6 (01-11-2026): heating_logic.manual_hold_until works out when a hold made by hand ends in real
#   hours (seconds since the epoch, setpointChangedAtEpoch where RAMSES ESP gives it), so the clocks
#   changing no longer end it early or late (review of 01-11-2026, finding 7).
#
# v1.25.5 (01-11-2026): an unreadable setpoint_cache.json (corrupt, or not laid out as written) is no
#   longer ignored without a word: _load_setpoint_cache warns once, keeps a copy as
#   setpoint_cache.json.unreadable and starts afresh. A missing file is still a quiet fresh start
#   (review of 01-11-2026, finding 6).
#
# v1.25.4 (01-11-2026): the summer force-on, En Suite morning, En Suite drying and boost expiry checks in
#   _tick each run through _run_guarded, so a fault in one can no longer stop the heating cycle; logged once
#   with its traceback, and once when it works again (review of 01-11-2026, finding 5).
#
# v1.25.3 (01-11-2026): a setting with an end time (the summer 8 degC hold, the 12 degC hold after Cancel
#   Timed Boost) that RAMSES ESP refuses now uses the same fallback as other timed sends: warned once per
#   outage, sent permanent, retried after 15 minutes. It used to warn for every room on every call
#   (review of 01-11-2026, finding 4).
#
# v1.25.2 (01-11-2026): with the RAMSES ESP plugin missing or not enabled, heating_logic.send_setpoint
#   now returns False (refused) instead of sending Indigo's thermostat command to a RAMSES device that
#   cannot act on it and recording it as sent (review of 01-11-2026, finding 3). It does not switch later
#   sends to permanent. The summer hold's refusal warning is said once per reason, not per radiator per cycle.
#
# v1.25.1 (01-11-2026): a failed timed send (RAMSES ESP restarting, say) no longer keeps every room on
#   PERMANENT settings until the settings are saved or the plugin restarts: heating_logic retries timed
#   sends every OVERRIDE_RETRY_SECS (15 min), says when they get through again, and the warn-once record
#   is cleared on recovery and on Save, so a second outage is reported too (review of 01-11-2026, 1 and 2).
#
# v1.25.0 (24-10-2026): FIXES FROM THE 17-OCT JOINT REVIEW WITH RAMSES ESP. (3) send_setpoint returns
#   whether RAMSES ESP 1.18.0 accepted the command ({accepted, reason}); a refused one is not recorded as
#   sent, the cycle keeps its cache and says once that settings are not reaching Evohome. (4) _SENT keeps
#   an epoch and is compared with setpointChangedAtEpoch; the Ecowitt reading age tries both meanings of a
#   repeated-hour time. (5) a room still too warm after being turned down alerts (normal priority, both
#   explanations) instead of being suppressed as passive gain. (6) the 45-minute minimum off time is
#   honoured in the coast and Tier 3 paths; only OVERHEAT_SANITY_FLOOR (1.0) below target reopens at once.
#   (7) the timetable check names what it could not check, never claims a match in no rooms, and retries
#   hourly until complete. (9) the overheat alert gets the target and setting actually used.
#
# v1.24.0 (24-10-2026): Boost sets the boosted rooms to a fixed 22 degrees (BOOST_TARGETS); the
#   Conservatory is boosted only while its sliding door is open, and is in the timed boost too.
#
# v1.22.1 (17-10-2026): Six morning radiator plans reduced by 1 degree until noon
#   at CliveS's request: Bathroom, Bedroom 2, Hall Bedroom and both Living Room
#   radiators from 5am, Dining Room from 6am. En Suite and guest plans unchanged.
#
# v1.22.0 (09-10-2026): AN OPEN WINDOW BEATS EVERYTHING. CliveS: "Whenever a window opens then
#   that overrides heating" - the En Suite heated an open window at 25 degC set by hand, because
#   the manual-hold return came before the window was read (a missing/stale reading returned
#   first too, and the Conservatory's message 5 was exempt). heating_logic now reads the
#   contacts first and open_window_override() sets RADIATORS_OFF_TEMP, keeping only the Dining
#   Room's 16 (20/21; not with away or mild). The hand setting is not restored (our 8 makes the
#   room ours). _check_contacts_changed() requests a cycle on any change, every 30-s tick.
#   DEV_BATHROOM_WINDOW_ID was 470834502, a device that no longer exists - now 528094753 - and
#   validate_configuration() checks every WATCHED_CONTACTS id at startup. The dead window
#   branches in process_room_temperature are gone. test_1_22_open_window.py 14 tests,
#   10/10 mutations caught. (Claude Opus 5.5)
#
# v1.21.0 (09-10-2026): THE EN SUITE FLOOR IS SWITCHED THROUGH ITS THERMOSTAT. The Heatit
#   TF021 is powered through Z-Wave switch 69786879, and the plugin used that switch as the
#   floor's on/off, so the thermostat had no power whenever the floor was off ("no ack"
#   2-9 Oct) and the 6am Heat/14 went to a thermostat still starting (it answered 24 s after
#   power-on, measured). CliveS: the switch was "a belt and braces fix originally". New
#   heating_logic floor_heat_on / floor_heat_off / floor_heat_is_heating: ON = power on if
#   off (and send nothing yet), mode Heat + FLOOR_HEAT_ON_TEMP (14 then, 20 from 1.31.0); OFF = mode Off, never the
#   switch; nothing sent to an unpowered or already-Off thermostat; an unconfirmed Off resent
#   at most every 10 min. Every floor path uses them (morning start, 10am, away, window
#   interlock + cycle, restore, summer). The cycle's restore branch is the second chance for
#   a morning: it resends while the thermostat does not REPORT Heat at 14. Proven live first:
#   Off, Heat and setpoint each confirmed. test_1_21_floor_by_thermostat.py 8 tests, 9
#   floor tests rewritten, 12/12 mutations caught. (Claude Opus 5.5)
#
# v1.20.0 (09-10-2026): THE EN SUITE IS 20 DEGC EVERY MORNING FOR THE SHOWER. CliveS: "I would
#   like the EnSuite to be 20 each day for the morning shower". EN_SUITE_MORNING_TEMP 22 -> 20;
#   the 1.5 warm-morning skip (EN_SUITE_WARM_MORNING_THRESHOLD 10 degC at 6am, message 24,
#   cancelled reason "warm_outdoor") is removed, and message 22 is exempt from the mild-weather
#   cut-off (OUTDOOR_TEMP_TRIGGER 14) like the drying run's 25. That morning it was 14.5 degC at
#   6am, so the run was skipped and the room sat at 16. A saved "warm_outdoor" reason now means
#   nothing. test_1_20_en_suite_morning.py, 6 tests, 4/4 mutations caught. (Claude Opus 5.5)
#
# v1.19.0 (09-10-2026): A ROOM CHANGED THROUGH INDIGO IS LEFT ALONE TOO. RAMSES ESP tags this
#   plugin's sends and a person's change from the Indigo client, the Home app or a dashboard
#   alike as "indigo", so 1.16.0's hand hold missed them: CliveS turned the En Suite up from
#   8 to 20 at 07:52 on 09-10-2026 and the next cycle put it back at 07:57. heating_logic now
#   remembers what send_setpoint last sent each zone (_SENT, saved in setpoint_cache.json); an
#   "indigo" change after that, to a different temperature, is held like a hand change, until
#   the plan next changes even when it came as a permanent override (RAMSES sends Indigo's own
#   thermostat command as permanent). test_1_19_indigo_hand.py, 13 tests, 8/8 mutations caught.
#   (Claude Opus 5.5)
#
# v1.18.1 (05-10-2026): TWO FINDINGS FROM AN EXTERNAL AUDIT, tests watched failing first
#   (test_1_18_1_fixes.py, 17 tests, 14 red on 1.18.0). HI-03: new _check_en_suite_window_interlock
#   on every 30-s tick - an open En Suite window ends a running morning (window_open, for the day,
#   event fired) and switches the floor heating off, independent of the radiator path's early
#   returns (manual hold, missing or stale temperature), which used to skip it. The radiator is
#   not touched. The morning no longer starts while the window is open. HI-09:
#   zone_reading_age_minutes uses RAMSES ESP 1.17.0's temperatureSeenEpoch when it holds a time,
#   else reads the local text through ZoneInfo("Europe/London"), trying both folds and taking the
#   newest non-negative age, so 25-10-2026 no longer gives -5 for a 55-minute-old reading.
#   (Claude Opus 5.5)
#
# v1.18.0 (02-10-2026): THE EIGHT FAULTS FROM AN INDEPENDENT REVIEW OF 1.17.0, each reproduced
#   and each with a test watched failing first (test_1_18_review.py, 29 tests).
#   (1) zone_reading_age_minutes reads RAMSES ESP 1.16.0's temperatureSeen (blank = never
#   reported = too old); lastSeen only when that state is absent. lastSeen moves on setpoint
#   reports, so a frozen temperature looked current. An absent temperatureInput1 skips the
#   zone instead of reading as 0. (2) A critical alert no channel took is no longer marked
#   sent: retried every ALERT_RETRY_SECS (30 min); overheatAlert fires once; both messages in
#   plain English. (3) _atomic_write_json uses a temp file per write (mkstemp), and
#   _save_state snapshots and writes under _STATE_WRITE_LOCK; weather cache and overheat
#   history also get their own temp files. (4) _check_en_suite_morning ends an active morning
#   at ANY hour outside 06-10, before the fast return. (5) get_snow_forecast picks hours by
#   their dt and ignores a forecast older than OWM_MAX_AGE_SECS. (6) override_renew_minutes()
#   = min(60, overrideMinutes / 2). (7) _request_cycle() bumps a counter that _tick reads
#   before the cycle, so a request made mid-cycle is not wiped. (8) The drying test's expiry
#   is offset-aware. snowHeatingEnabled read through as_bool. (Claude Opus 5.5)
#
# v1.17.0 (30-09-2026): THE EN SUITE RUN LOOKS AT THE ROOM AS WELL AS THE WEATHER. New pref
#   enSuiteDryingRoomBelow (19, 0 = ignore): a run starts when the room is below it, whatever
#   it is doing outside; never when the room is already at the run's temperature; otherwise the
#   outdoor rule decides as before (_en_suite_drying_start_reason). Room reading = the room
#   sensor when fresh, else the radiator valve if heard within 45 min. Measured: 30-09 room
#   17.8 / outside 17.1, no run, room cold; 15-09 room 21.2 / outside 16.9, run not wanted.
#   Summer shut-off only, as before. (Claude Opus 5.5)
# v1.16.1 (30-09-2026): the En Suite drying run says once a day (INFO) when it is held off
#   because it is too warm outside; that skip used to write nothing. (Claude Opus 5.5)
# v1.16.0 (29-09-2026): A ROOM CHANGED BY HAND IS LEFT ALONE, and the summer hold ends by itself.
#   RAMSES ESP 1.15.0 tags each zone setpointSource indigo/timetable/manual; a "manual" room not
#   on its timetable is skipped (heating_logic.check_manual_hold) until its plan next changes,
#   at the latest midnight, or for as long as it stays on a permanent setting - in the heating
#   check and in the summer hold. One INFO line when a hold starts, one when it ends. The summer
#   8 degC hold is now a timed override ending at midnight on the heating-back-on date
#   (_summer_hold_until), so a stopped Indigo cannot leave the house cold into the winter;
#   with RAMSES ESP older than 1.15.0 it stays permanent as before. (Claude Opus 5.5)
# v1.15.0 (29-09-2026): daily 04:00 check that the Evohome controller's timetable (RAMSES ESP 1.13.0
#   timetableData) matches the plans (timetable_check.py, 10-minute slots, wrap from the day
#   before); WARNING per differing room, one Pushover per change of the differing set (keyed,
#   persisted), stale readings > 30 h reported; action/menu checkTimetable. (Claude Opus 5.5)
# v1.14.0 (28-09-2026): boost/force-on expiries are offset-aware (_now_aware/_as_aware/
#   _local_clock) so 25-Oct does not stretch them an hour; Away no longer stacks with Boost or
#   Both Out and no longer beats an open window (windows is an `if`, not an `elif` of Away);
#   Both Out leaves open-window/mild-weather settings alone; global Boost raises the overheat
#   baseline (boost_applies); Bathroom_Guest[0] 10 -> 16; no-email line INFO; 81 orphan prefs
#   (incl. a plain-text OWM key) removed once at startup. (Claude Opus 5.5)
# v1.13.0 (28-09-2026): TIMED OVERRIDES - setpoints go through RAMSES ESP's setTemporarySetpoint
#   (pref overrideMinutes, default 120; 0 = permanent) and are renewed when under 60 min is
#   left (heating_logic.needs_override_refresh / send_setpoint), so a stopped Indigo lapses
#   the house to the Evohome timetable. The summer 8 degC hold stays permanent; the drying
#   target is timed. A refused timed send falls back to permanent, once. (Claude Opus 5.5)
# v1.12.0 (28-09-2026): before the heating returns - overheat history cleared and saved at
#   the shut-off and ignored when over an hour old; Ecowitt readings over 30 min old and OWM
#   over 3 h old not used; a zone RAMSES has not heard for 45 min is skipped; the En Suite
#   floor heating is switched off after a missed 10am, stopped by away mode, and switched
#   off by an open window whatever the mode. (Claude Opus 5.5)
# v1.10.0 (27-09-2026): the faults found while writing the plain-English guide.
# v1.11.0 (27-09-2026): no boost for a room with a window or outside door open.
# Dining Room holds 16 degC with a garden window/door open (the general open-window
# step no longer overwrites messages 20/21 with 8 degC); the Pushover user key is
# sent as msgUser; the drying run's cold gate reads a MEASURED outdoor temperature
# (WeatherData.get_measured_outdoor_temp - Ecowitt or OWM under an hour old, never
# the 6 degC fallback, which is below every limit) and fetches OWM itself during the
# shut-off, at most every 5 min; away mode now stops the drying run, read from the
# variable because the cycle that reads the modes is skipped all summer; En Suite
# Morning Cancelled fires when the window ends the schedule; LATITUDE/LONGITUDE both
# 0.0 (the template) count as unset; an empty Highest/Lowest record variable is
# filled by the next reading; Toggle Timestamps reaches every Event Log route via
# log_stamp.py and saves at once. Tests 154 -> 198.
#
# v1.9.2 (15-09-2026): THE DRYING RUN ONLY STARTS ON A COLD MORNING. CliveS, after
# watching it hold the radiator at 20 degC for three and a half hours on a mild
# morning: only turn the En Suite radiator on "when the outside temp goes below 12c".
# MEASURED that morning on the Ecowitt outdoor sensor (889210700) — 16.9 degC at
# 06:00, 14.7 by 08:00. The run is deliberately exempt from the warm-morning skip
# (10 degC) and the mild-weather cut-off (14 degC), so nothing else was going to stop
# it; this is the drying run's own limit.
#
# * New pref enSuiteDryingMaxOutdoor (menu, default 12). 0 is the "no limit" token,
#   so a blank or junk pref can never silently become "only below freezing" — it
#   falls back to the default instead, which a mutation pins.
# * Reads self.weather.get_outdoor_temp(), the SAME source as the warm-morning skip
#   and the mild-weather cut-off, so the three rules cannot disagree about the weather.
# * NO READING MEANS NO RUN, and that is deliberately the OPPOSITE of the warm-morning
#   skip, which proceeds when the temperature is unknown. The rules differ in kind:
#   that one CANCELS when it is definitely warm, so the schedule is the default; this
#   one PERMITS only when it is definitely cold, so evidence is the precondition.
#   Running without a reading would defeat the gate. Logged as a WARNING once a day —
#   a feature that silently stops is worse than one that misbehaves loudly.
# * GATES THE START ONLY. A run already going finishes at its hour or on an opened
#   window; stopping it because the sun came up would flap the valve on a warming
#   morning and the room still needs drying. The gate is re-asked every tick, so a
#   morning that only turns cold at 07:00 still gets a run.
# * The start line now records the outdoor temperature, so the threshold can be judged
#   later from real mornings rather than from memory, and the status menu item gained
#   an Outdoor line naming the limit, the current reading and the verdict.
# * 14 tests; 7 deliberate breakages each verified to turn the suite red. 140 -> 154.
#   ONE first-pass survivor was a badly built mutation, not a blind test: it put the
#   stop AFTER the `if active: ... return` branch, which an active run never reaches.
#   Re-run inside that branch it went red at once. An unreachable mutation proves
#   nothing — check reachability before reading a survivor as a finding.
#
# v1.9.1 (15-09-2026): THE DRYING RUN STANDS DOWN WHEN THE HEATING SEASON STARTS.
# The 06:00 morning schedule is hardcoded at EN_SUITE_MORNING_TEMP and runs the En
# Suite from the day the summer shut-off lifts. The drying rule sits ABOVE the morning
# rule in en_suite_special_rules and returns first, so a run left going would hold the
# room at the drying temperature and the morning setpoint would never be reached — and
# with the drying target now 20 degC against the morning schedule's 22, the room would
# quietly run two degrees cooler all winter. CliveS: the drying temperature "should
# only be used when the hard coded 06:00 morning schedule is not running".
#
# * KEYED ON THE SUMMER SHUT-OFF, NOT ON A DATE. That flag IS "the morning schedule is
#   not running": _check_en_suite_morning returns on the identical condition, so the
#   two can never disagree. It also follows the CONFIGURED summer window rather than a
#   literal 1 October, so moving those dates moves this with them — and note the
#   default window ends on the 30th, so the real changeover is 30 September, not the
#   1 October it is easy to assume.
# * A 24h force-on wakes the normal cycle mid-summer, and _summer_lockout_active is
#   already False throughout one, so the drying run stands down for its duration too.
#   That falls out of the coupling rather than being a second rule.
# * A HAND-FIRED TEST RUN STILL WORKS. It is handled by the manual branch, which has
#   already returned before the gate. The menu item is the only way to exercise this
#   feature, and making it silently do nothing for eight months of the year is how a
#   feature rots unnoticed; it has its own 30-minute timer, so it cannot be forgotten.
# * THE GATE IS ON SCREEN WHERE IT MATTERS. "Show En Suite Drying Run Status" gains a
#   Season line naming which side of the changeover we are on and when heating returns,
#   and the Configure help no longer claims the run works all year. A setting whose
#   behaviour has a hidden seasonal gate is a trap.
# * 9 tests in TestTheHeatingSeasonOwnsTheRoom, driving the real _check_en_suite_drying
#   on a frozen clock; 5 deliberate breakages (gate removed, gate inverted, a live run
#   left alone, the season hardcoded to October, a manual run killed) each verified to
#   turn the suite red. 131 -> 140.
#
# v1.9.0 (12-09-2026): EN SUITE DRYING RUN. A daily warm-through of the En Suite
# radiator, 05:00 to 10:00 at 22 degC, ending the moment the window is opened —
# wet towels keep the room humid (70.9% measured on 12-09-2026, against the
# humidity sensor's own comfort ceiling of 60%). RADIATOR ONLY: the floor heating
# is CliveS's to switch by hand and nothing here touches it.
#
# Three of this plugin's own rules would each have cancelled it, and all three are
# exempted: the whole-house summer shut-off (which otherwise pushes 8 degC back
# over any zone that differs, every five minutes — the reason this could not be a
# Python Script), the 06:00 warm-morning skip at 10 degC outdoors, and the
# OUTDOOR_TEMP_TRIGGER 14 degC cut-off. Away mode still wins, because an empty
# house has no wet towels, and an open window still closes the valve.
#
# _check_en_suite_drying is the ONE owner of start and stop, ticked every 30 s
# rather than on the 5-minute cycle: that ends the run promptly on an opened
# window, and it is the only path that runs at all during the summer shut-off.
# An unreadable window sensor STOPS the run and warns once — heating the garden
# for five hours is the expensive error, a damp towel the cheap one. The run logs
# the humidity at both ends so a threshold for "skip if already dry" can be chosen
# from real mornings later rather than invented now. A menu item starts a 30-minute
# test run outside the hours, so the path is not first exercised at 5am.
#
# v1.7.4 (08-08-2026): REQUIRED Info.plist KEY. `CFBundleURLTypes` was PRESENT but
# EMPTY, so the plugin shipped without the support URL that becomes its
# "About" menu item — one of the SIX keys the official Developer's Guide lists as
# required. An empty array satisfies "key exists" while giving users nowhere to go,
# which is why an earlier sweep that only looked for a MISSING key passed it. Found
# by an estate check auditing the VALUE rather than the key's presence.
# No plugin logic changed.
#
# v1.7.3 (21-07-2026): shared plugin_utils.py refreshed to v1.3 — the
# estate-wide propagation of the four Appliance Monitor deep-review fixes.
# * install_timestamp_filter() is idempotent — a second call used to stack a
#   second filter, so every log line came out with two timestamps.
# * `import indigo` is soft, so the module imports outside the Indigo host and
#   can be exercised by offline tests.
# * A malformed log call keeps its arguments in the log instead of dropping
#   them, so a %-placeholder mismatch is visible.
# * New shared as_bool() — a pref re-serialised as the string "false" is
#   truthy, which is exactly the wrong answer.
#
# v1.7.2 (04-07-2026): Deep-review LOW batch. (1) A changed OWM API key OR location
# now takes effect on config-save without a restart — WeatherData rebuilds its
# request URL via set_credentials() (the key was previously never re-applied either).
# (2) timestampEnabled is coerced by value, not truthiness (bool("false") was truthy).
# (3) _load_state no longer re-asserts En Suite floor heat ON during a summer lockout.
# (4) Overheat status readers snapshot the history dict so a menu-thread read can't
# hit 'dict changed size' against the cycle writer; overheat tracking is reset once on
# summer-lockout entry so no room stays stuck alert_sent across the season. (5) The
# critical-alert valve-status line reports the ACTUAL backoff, not a hard-coded 6degC.
# (6) Solcast values looked up BY NAME (hard-coded ids removed); the Clive-only Ecowitt
# device-id defaults removed (blank field just skips the section). (7) Setpoints round
# to the nearest 0.5degC (RAMSES resolution) instead of a whole degree. +3 tests -> 27.
#
# v1.7.1 (03-07-2026): Deep-review MEDIUM batch. (1) _load_state now tolerates a
# malformed/legacy plugin_state.json (catches TypeError/AttributeError + naive-vs-
# aware datetime compares) so a corrupt state file can no longer crash __init__ and
# stop the plugin loading. (2) plugin_state.json, the setpoint cache, the overheat
# history and the weather cache are all written atomically (temp file + fsync +
# os.replace) so a crash mid-write can't corrupt them and silently drop an active
# 24h force-on or all overheat history. (3) The critical-overheat alert no longer
# crashes when the outdoor temperature is unavailable (None) — it would otherwise
# raise every cycle. (4) A missing TRV temperature reading now skips that zone for
# the cycle (TRV holds its last setpoint) instead of being treated as 0degC, which
# made a room look freezing and defeated overheat detection. (5) Door contacts are
# now read through the same _contact_is_open() reader as windows, so a Zigbee2MQTT
# door contact is read correctly rather than via the raw onOffState.ui. (6) The OWM
# fetch-error log redacts the API key that requests can echo in the request URL.
# menuForceFullLog's log-buffer swap is serialised with the cycle via a lock. +4
# regression tests -> 24.
#
# v1.7.0 (03-07-2026): Deep-review HIGH batch. (1) runConcurrentThread now isolates
# each tick (log-and-continue, re-raise StopThread) and each of the 12 zones
# (_safe_process_room) so one transient error can no longer silently kill the 24/7
# heating loop. (2) Every pluginPrefs int()/float() on the hot path is now guarded
# via _safe_int/_safe_float + a clamped _run_interval_mins() helper (a blank/zero
# config field previously raised on the next tick and stopped the loop; "0" would
# ZeroDivision the OverheatMonitor timers). (3) String log levels ("WARNING"/"ERROR")
# were being silently downgraded to Info by Indigo — all four modules now translate
# to logging ints (_to_level / _slog). (4) The five timed-boost/run-now/away actions
# were gated behind a Heating Controller device that does not exist on this install,
# so they were unusable — deviceFilter dropped, they are now plugin-level/scriptable.
#
# v1.6.1 (07-06-2026): Added showSummerStatus action (callable via executeAction
# from the Dashboards heating page control panel; mirrors menuShowSummerStatus).
# v1.6.0 (06-06-2026): Whole-house summer shut-off. When enabled (PluginConfig,
# default 1 Jun -> 30 Sep) every radiator is held at RADIATORS_OFF_TEMP (8 degC)
# and the En Suite floor heating is switched off; the normal per-room cycle and
# the En Suite morning boost are skipped while the window is active. A 24-hour
# "Force Heating On" action / menu item overrides the shut-off and restores
# fully normal heating, auto-reverting after 24h. The force expiry is persisted
# to plugin_state.json so it survives a plugin restart. New plugin-level actions
# forceHeatingOn24h / cancelForcedHeating, three menu items, two custom events
# (summerForceStarted / summerForceEnded) and a summerStatus device state. The
# off-window dates are configurable in PluginConfig with a master enable toggle.
#
# v1.5.5 (03-06-2026): Outdoor-temp high/low record variables are now referenced
# by NAME, not hard-coded id (Average_Outside_Temp_Highest / _Highest_Time /
# _Lowest / _Lowest_Time). The hard-coded ids broke when those variables were
# recreated, spamming "could not find ... element ID" errors every cycle. The
# get_variable_value / update_variable helpers already accept a name, so by-name
# lookup is immune to future id changes. Records feature only — no heating impact.
#
# v1.5.4 (29-05-2026): Hourly event-log dump (weather header + full room
# table) now fires on the first cycle of each new clock hour instead of
# gating on minute == 0. The heating cycle is dispatched on a time-delta and
# drifts ~10-12s/hour, so the old minute == 0 gate was missed for whole days
# once the firing phase crept past the :00 boundary — the hourly radiator
# report silently stopped a few hours after every restart. Tracking the clock
# hour is immune to that drift and to any runIntervalMins value.
#
# v1.5.2 (23-05-2026): Millisecond timestamp [HH:MM:SS.mmm] prefix on every
# log line via plugin_utils.install_timestamp_filter() — matches Device
# Activity Monitor convention. Module-level _log helper already used ms
# precision. New "Toggle Timestamps in Log" menu item.
#
# v1.5.1 (23-05-2026): weather.py OWMWeather default lat/lon switched from
#                       Clive's Medomsley coords (54.882, -1.818) to 0.0, 0.0
#                       so direct instantiation no longer leaks the developer
#                       location. Plugin startup path always passes real values.
#
# v1.5 (23-05-2026):
# - En Suite warm-morning skip: at 06:00, if outdoor temperature is at or above
#   EN_SUITE_WARM_MORNING_THRESHOLD (10 degC) the 22 degC morning slot is not
#   activated. Radiator stays off (held at RADIATORS_OFF_TEMP by extended
#   en_suite_special_rules logic for the remainder of 06-10); floor heating
#   switch is not turned on and floor thermostat is not modified. New
#   cancellation reason "warm_outdoor" set in store. New message code 24
#   ("Warm morning skip") logged for the radiator state.
#
# v1.4 (13-05-2026):
# - Overheat alert email moved to IndigoSecrets.OVERHEAT_ALERT_EMAIL with
#   PluginConfig fallback. Hardcoded "overheat-alert@strudwick.co.uk" removed
#   from plugin.py (2 places) and PluginConfig.xml defaultValue.
# - Location (lat/lon) moved to IndigoSecrets.LATITUDE / LONGITUDE with
#   PluginConfig fallback. Hardcoded 54.882 / -1.818 removed.
# - Ecowitt outdoor + indoor device ID defaults removed from PluginConfig.xml
#   (user-specific values — must now be entered or left to plugin defaults).
# - Removed `_OLD_OVERHEAT_HIST` legacy migration constant pointing at
#   Indigo 2025.1 — that path no longer exists and the migration is complete.
# - Silent `except Exception: pass` in Ecowitt indoor/outdoor sensor lookups
#   now log at debug level (no more silent device-lookup failures).

import os
import sys
import json
import shutil
import tempfile
import time
import logging
import threading
import traceback
from contextlib import nullcontext
import functools
from datetime import datetime, timedelta

import indigo

# ---------------------------------------------------------------------------
# Startup banner (bundled copy — no shared/system dependency)
# ---------------------------------------------------------------------------
sys.path.insert(0, os.getcwd())
try:
    from plugin_utils import log_startup_banner
except ImportError:
    log_startup_banner = None
try:
    from plugin_utils import install_timestamp_filter
except ImportError:
    install_timestamp_filter = None
try:
    from plugin_utils import as_bool
except ImportError:
    # Local fallback so a stale bundled plugin_utils cannot break pref reads.
    def as_bool(value, default=False):
        if isinstance(value, bool):
            return value
        if value is None or value == "":
            return default
        s = str(value).strip().lower()
        if s in ("true", "1", "yes", "on", "t"):
            return True
        if s in ("false", "0", "no", "off", "f"):
            return False
        return default

# ---------------------------------------------------------------------------
# OWM API key from IndigoSecrets.py (overrides PluginConfig if present)
# ---------------------------------------------------------------------------
sys.path.insert(0, "/Library/Application Support/Perceptive Automation")
try:
    from IndigoSecrets import OWM_API_KEY as _SECRETS_OWM_KEY
except ImportError:
    _SECRETS_OWM_KEY = ""

# Try to import Pushover user key from secrets too
try:
    from IndigoSecrets import PUSHOVER_USER_TOKEN as _SECRETS_PUSHOVER_KEY
except ImportError:
    _SECRETS_PUSHOVER_KEY = ""

# Overheat alert email — secrets-first, PluginConfig fallback
try:
    from IndigoSecrets import OVERHEAT_ALERT_EMAIL as _SECRETS_OVERHEAT_EMAIL
except ImportError:
    _SECRETS_OVERHEAT_EMAIL = ""

# Location (lat/lon) — secrets-first, PluginConfig fallback
try:
    from IndigoSecrets import LATITUDE as _SECRETS_LATITUDE
except ImportError:
    _SECRETS_LATITUDE = None
try:
    from IndigoSecrets import LONGITUDE as _SECRETS_LONGITUDE
except ImportError:
    _SECRETS_LONGITUDE = None

# ---------------------------------------------------------------------------
# Plugin modules
# ---------------------------------------------------------------------------
import log_stamp
from weather          import WeatherData
from overheat_monitor import OverheatMonitor, coerce_holdoff_mins, TARGET_DROP_HOLDOFF_MINS
from heating_logic    import (
    process_room_temperature,
    validate_configuration,
    calculate_temp_offset,
    update_variable,
    get_variable_value,
    conservatory_special_rules,
    dining_room_special_rules,
    en_suite_special_rules,
    VAR_BOTH_OUT_ID, VAR_GUEST_2_ID, VAR_GUEST_3_ID,
    VAR_AV_OUT_TEMP_HI_ID, VAR_AV_OUT_TEMP_HI_TIME_ID,
    VAR_AV_OUT_TEMP_LO_ID, VAR_AV_OUT_TEMP_LO_TIME_ID,
    VAR_TEMP_OFFSET_ID, VAR_HOME_AWAY_ID, VAR_BOOST_ID,
    DEV_BATHROOM_WINDOW_ID, DEV_BEDROOM_1_WINDOW_ID, DEV_BEDROOM_2_WINDOW_ID,
    DEV_BEDROOM_3_WINDOW_ID, DEV_EN_SUITE_WINDOW_ID,
    DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
    DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID, DEV_GARDEN_DOOR_ID,
    DEV_LIVING_ROOM_R_WIN_ID, DEV_LIVING_ROOM_L_WIN_ID,
    DEV_UTILITY_WINDOW_ID, DEV_UTILITY_DOOR_ID,
    DEV_BATHROOM_ID, DEV_BEDROOM_1_ID, DEV_BEDROOM_2_ID, DEV_BEDROOM_3_ID,
    DEV_CONSERVATORY_ID, DEV_DINING_ROOM_ID, DEV_EN_SUITE_ID,
    DEV_HALL_BEDROOM_ID, DEV_HALL_KITCHEN_ID,
    DEV_LIVING_ROOM_DOOR_ID, DEV_LIVING_ROOM_FRONT_ID, DEV_UTILITY_ROOM_ID,
    EN_SUITE_MORNING_TEMP,
    EN_SUITE_DRYING_TEMP,
    EN_SUITE_DRYING_MAX_OUTDOOR,
    EN_SUITE_DRYING_ROOM_BELOW,
    EN_SUITE_DRYING_START_HOUR,
    EN_SUITE_DRYING_END_HOUR,
    ALL_RADIATOR_IDS,
    WATCHED_CONTACTS,
    RADIATORS_OFF_TEMP,
    TEMP_CHANGE_TOLERANCE,
    is_within_summer_off,
    _contact_is_open,
)
import schedules
import heating_logic
import timetable_check

# Each radiator and the plan it should carry. The same pairs as _process_all_rooms; the
# timetable check (1.15.0) compares the Evohome controller's own timetable against these.
# Built when asked, not at import, so the plans are read from schedules as it stands.
def _room_plans():
    return (
        (DEV_BATHROOM_ID,          "Bathroom",          schedules.Bathroom),
        (DEV_BEDROOM_1_ID,         "Bedroom 1",         schedules.Bedroom_1),
        (DEV_BEDROOM_2_ID,         "Bedroom 2",         schedules.Bedroom_2),
        (DEV_BEDROOM_3_ID,         "Bedroom 3",         schedules.Bedroom_3),
        (DEV_EN_SUITE_ID,          "En Suite",          schedules.En_Suite),
        (DEV_CONSERVATORY_ID,      "Conservatory",      schedules.Conservatory),
        (DEV_DINING_ROOM_ID,       "Dining Room",       schedules.Dining_Room),
        (DEV_HALL_BEDROOM_ID,      "Hall Bedroom",      schedules.Hall_Bedroom),
        (DEV_HALL_KITCHEN_ID,      "Hall Kitchen",      schedules.Hall_Kitchen),
        (DEV_LIVING_ROOM_FRONT_ID, "Living Room Front", schedules.Living_Room_Front),
        (DEV_LIVING_ROOM_DOOR_ID,  "Living Room Door",  schedules.Living_Room_Door),
        (DEV_UTILITY_ROOM_ID,      "Utility Room",      schedules.Utility_Room),
    )


# Why a boosted room was given less than its boost target, by the message code
# process_room_temperature() recorded for it, in words the Heating page can show
# (1.26.0). An unknown code falls back to a plain "the heating rules".
BOOST_HELD_REASONS = {
    1: "a window is open", 2: "a window is open", 20: "a window is open",
    3: "an outside door is open", 4: "a window and a door are open", 21: "an outside door is open",
    5: "its sliding door is shut",
    7: "it is warm outside",
    8: "away mode is on", 15: "away mode is on",
    17: "it is already warmer than its boost target",
    23: "it is already warm from the sun or the rest of the house",
}


def _boost_started(saved, expiry, hours):
    """When a restored timed boost started, seconds since the epoch: the saved moment,
    or for a state file written before 1.30.0 the expiry less the boost's length."""
    try:
        if saved is not None and not isinstance(saved, bool) and float(saved) > 0:
            return float(saved)
    except (TypeError, ValueError):
        pass
    try:
        return expiry.timestamp() - float(hours) * 3600.0
    except (TypeError, ValueError, AttributeError):
        return None


def boost_outcome(rooms, last_setpoints, last_messages, targets, at, hand=None, blocked=None):
    """Per-room result of the latest heating check while a timed boost runs.

    rooms: (dev_id, room_name) pairs. Returns {str(dev_id): {...}} with the room,
    its boost target, the temperature this plugin last asked for, and a reason
    when that is below the target ("" when the room got its boost). A room the
    cycle has not reached yet has requested None. Pure, so it can be tested.

    hand (1.30.0): {str(dev_id): {"setpoint", "until"}} for a room somebody set by hand
    after the boost started. The heating check leaves such a room alone, so what this
    plugin last asked for is out of date: the entry carries the radiator's own setting,
    by_hand True and when the hold ends. blocked: {room: reason} for a room the boost
    cannot reach (Away, the Conservatory's shut door), which names the reason whatever
    message the check recorded.
    """
    out = {}
    hand = hand or {}
    blocked = blocked or {}
    for dev_id, room in rooms:
        if room not in targets:
            continue
        target = float(targets[room])
        sp = last_setpoints.get(room)
        requested = round(float(sp), 1) if sp is not None else None
        held = ""
        entry = {"room": room, "target": target, "at": at, "by_hand": False}
        mine = hand.get(str(dev_id))
        if mine is not None:
            try:
                requested = round(float(mine.get("setpoint")), 1)
            except (TypeError, ValueError):
                requested = None
            held = "it was set by hand"
            entry["by_hand"] = True
            entry["until"] = mine.get("until")
        elif requested is not None and requested < target - 0.05:
            held = blocked.get(room) or BOOST_HELD_REASONS.get(
                last_messages.get(room), "the heating rules")
        entry["requested"] = requested
        entry["held"] = held
        out[str(dev_id)] = entry
    return out


# RAMSES ESP reads the controller's timetables at 03:15; the check runs after that.
TIMETABLE_CHECK_MINUTE = 4 * 60
# A reading older than this means RAMSES ESP has stopped reading them.
TIMETABLE_STALE_HOURS  = 30
TIMETABLE_RETRY_SECONDS = 3600     # an incomplete daily check is tried again this much later

# Short month labels for summer-window status strings (index 1-12)
_MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PLUGIN_NAME     = "EvoHome Heating Controller"
PLUGIN_VERSION  = "1.35.1"
POLL_SLEEP_SECS = 30   # runConcurrentThread inner sleep

# En Suite humidity reading — used only to LOG what the drying run achieved, never
# to decide whether it runs. A reading older than this is reported as unknown: a
# zigbee2mqtt sensor holds its last value for ever once it drops off the mesh, and
# this one is known to go offline from time to time. The SNZB-02D reports at least
# hourly, so three hours of silence is well past normal.
EN_SUITE_HUMIDITY_MAX_AGE_MINS = 180
# A never-written numeric state reads 0.0, and this device logged exactly that four
# seconds before its first real report on 12-09-2026. A sensor that is transmitting
# cannot be in air of 0% relative humidity, so anything outside this band is not a
# reading.
EN_SUITE_HUMIDITY_VALID_RANGE  = (1.0, 100.0)
# Same trap for the room temperature: a state never written reads 0.0.
EN_SUITE_ROOM_TEMP_VALID_RANGE = (1.0, 40.0)


def _safe_float(value, default=0.0):
    """Coerce a config value to float, falling back to default on blank/non-numeric input.
    Config textfields come back as strings (and can be blank), so float() must be guarded."""
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _safe_int(value, default=None):
    """Coerce a config value to int, returning default on blank/non-numeric input."""
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _resolve_location(prefs, fallback_lat=0.0, fallback_lon=0.0):
    """(latitude, longitude) for the weather lookup: IndigoSecrets.py first, then
    the Configure dialog's boxes.

    The shipped IndigoSecrets_example.py carries LATITUDE = 0.0 and LONGITUDE = 0.0
    as placeholders, and a copy of it used to win over the dialog because 0.0 is a
    value. 0,0 is open sea that no house sits on, so a pair of zeros counts as NOT
    set. Both coordinates must come from the same place: half a location from each
    is not a location.
    """
    s_lat = _safe_float(_SECRETS_LATITUDE, None)
    s_lon = _safe_float(_SECRETS_LONGITUDE, None)
    if s_lat is not None and s_lon is not None and not (s_lat == 0.0 and s_lon == 0.0):
        return s_lat, s_lon
    return (_safe_float(prefs.get("owmLatitude"), fallback_lat),
            _safe_float(prefs.get("owmLongitude"), fallback_lon))


def _atomic_write_json(path, obj, **dump_kwargs):
    """Write JSON to path atomically (temp file + os.replace).

    A crash or power loss mid-write must never leave a half-written file that the
    reader then trusts (a truncated plugin_state.json would silently drop an active
    24h force-on; a truncated setpoint cache would make every room re-log). os.replace
    is atomic on the same filesystem, so the reader always sees either the old file
    or the fully-written new one.

    Each write gets its OWN temporary file. With one shared "<path>.tmp", two
    writers opened the same file, and the slower one went on writing into it after
    the faster one had renamed it into place - leaving invalid JSON behind.
    """
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".",
                               suffix=".tmp", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, **dump_kwargs)
            f.flush()
            os.fsync(f.fileno())
        # mkstemp makes the file private (0600); keep the mode the old file had.
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        except OSError:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# Saves of plugin_state.json come from the heating thread (timers, morning, drying)
# and from Indigo's callback thread (actions, menus). One lock around taking the
# snapshot AND writing it, so an older snapshot can never land after a newer one.
_STATE_WRITE_LOCK = threading.RLock()

# Ecowitt sensor device IDs come entirely from PluginConfig.xml
# (ecowittDeviceId = outdoor, ecowittIndoorDeviceId = indoor). A blank field
# simply skips that section — no hard-coded install-specific device id defaults.

# Solcast solar forecast variables are looked up BY NAME
# ("solcast_today_kwh" / "solcast_tomorrow_kwh") at the read site — no hard-coded
# ids, so a recreated or absent variable can never break the header.

# Legacy cache file paths (Python Scripts folder — migrate on first run).
# Overheat history migration was retired in v1.4 (Indigo 2025.1 install no
# longer exists; one-time migration already completed for this user).
_OLD_SETPOINT_CACHE = "/Library/Application Support/Perceptive Automation/Python Scripts/Radiator_setpoint_cache.json"
_OLD_WEATHER_CACHE  = "/Library/Application Support/Perceptive Automation/Python Scripts/Radiator_weather_cache.json"

# Daily log file handles (module-level so they survive across _tick() calls)
_heating_log_fh  = None
_changes_log_fh  = None
_log_date        = None


_LOG_LEVELS = {
    "INFO":    logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR":   logging.ERROR,
    "DEBUG":   logging.DEBUG,
    "CRITICAL": logging.CRITICAL,
}


def _to_level(level):
    """Translate a string log level to a Python logging int.

    indigo.server.log()'s level= expects a logging int; a STRING is silently
    ignored and the line is logged as Info. Callers throughout this plugin pass
    string levels ('WARNING'/'ERROR'), so translate here at the single choke point.
    """
    if isinstance(level, str):
        return _LOG_LEVELS.get(level.upper(), logging.INFO)
    return level


def _now_aware():
    """Now, with the local UTC offset attached. Timer expiries are kept this way so
    adding 1 or 24 hours is real elapsed time: a naive local time crossing the
    25 October clock change made a 1-hour boost run 2 hours and a 24-hour force-on 25."""
    return datetime.now().astimezone()


def _as_aware(value):
    """A datetime with an offset; a naive one (older state files) is taken as local."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.astimezone()


def _hour_words(hour):
    """An hour of the day as a person says it: 4 -> "4am", 0 -> "midnight"."""
    hour = int(hour) % 24
    if hour == 0:
        return "midnight"
    if hour == 12:
        return "midday"
    return f"{hour}am" if hour < 12 else f"{hour - 12}pm"


def _local_clock(value, fmt="%H:%M"):
    """Format an expiry in the CURRENT local time, whichever side of a clock change
    it was set on."""
    return _as_aware(value).astimezone().strftime(fmt)


# Settings from earlier versions of the Configure dialog that nothing reads any more.
# Removed once at startup (1.14.0) - among them an old OpenWeatherMap key in plain
# text ("apiKey"). An explicit list, never "anything not in the dialog", so a setting
# a later version adds can never be swept away by this.
_ORPHAN_PREF_KEYS = (
    "alertsLabel", "apiKey", "awayTemp", "bothOutOffset", "debugLabel", "debugLogging",
    "devBathroom", "devBathroomWindow", "devBedroom1", "devBedroom2", "devBedroom3",
    "devConservatory", "devConservatoryDoor", "devConservatoryWindowL",
    "devConservatoryWindowR", "devDiningRoom", "devDiningRoomSlideDoor", "devEnSuite",
    "devEnSuiteWindow", "devHallBedroom", "devHallKitchen", "devLivingRoomDoor",
    "devLivingRoomFront", "devLivingRoomFrontWindow", "devLocalFeelsLike",
    "devLocalHumidity", "devLocalSolarLux", "devLocalTemp", "devLocalWindDirection",
    "devLocalWindGust", "devLocalWindSpeed", "devUtilityRoom", "devUtilityRoomWindow",
    "emailAlertsEnabled", "infoLabel", "latitude", "longitude", "maxRoomTemp",
    "outdoorTempTrigger", "overheatLabel", "overheatMinOffCycles",
    "overheatRateThreshold", "overheatRecoveryThreshold", "overheatTriggerThreshold",
    "overheatUseRadiatorOff", "pushoverEnabled", "radiatorsLabel", "radiatorsOffTemp",
    "recordsLabel", "scheduleFileLabel", "scheduleFilePath", "sensorsLabel",
    "separator1", "separator10", "separator11", "separator2", "separator3",
    "separator4", "separator4b", "separator5", "separator6", "separator7",
    "separator8", "separator9", "tempChangeTolerance", "thresholdsLabel",
    "updateInterval", "updateLabel", "varAvOutTempHi", "varAvOutTempHiTime",
    "varAvOutTempLo", "varAvOutTempLoTime", "varBoost", "varBothOut", "varGuest2",
    "varGuest3", "varHomeAway", "varTempOffset", "variablesLabel", "weatherLabel",
    "windowsLabel",
)


def _log(message, level="INFO"):
    """Log to the Indigo event log, stamped unless Toggle Timestamps has turned it off."""
    indigo.server.log(log_stamp.stamp(message), level=_to_level(level))


def _wind_compass(degrees):
    """Convert wind bearing (degrees) to 16-point compass label."""
    try:
        labels = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                  "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
        return labels[round(float(degrees) / 22.5) % 16]
    except (ValueError, TypeError):
        return "?"


# ===========================================================================
class Plugin(indigo.PluginBase):
# ===========================================================================

    def __init__(self, plugin_id, plugin_display_name, plugin_version, plugin_prefs):
        super().__init__(plugin_id, plugin_display_name, plugin_version, plugin_prefs)

        # A saved dialog stores this as the string "false"/"true"; bool("false") is
        # truthy, so coerce by value (matching the showDebugInfo coercion) rather than
        # by truthiness. Missing/true -> enabled.
        self.timestamp_enabled = str(plugin_prefs.get("timestampEnabled", True)).strip().lower() \
            not in ("false", "0", "no", "off")
        if install_timestamp_filter:
            self._ts_filter = install_timestamp_filter(self, enabled=self.timestamp_enabled)
        else:
            self._ts_filter = None
        # The same switch for the lines that reach the Event Log without going
        # through self.logger - which is most of them.
        log_stamp.set_enabled(self.timestamp_enabled)

        # Startup banner moved to showPluginInfo on demand (revised 25-May-2026 per Jay).

        # Library check happens here (not startup()) so a missing dependency
        # aborts before any half-initialised state is created.
        self._check_libraries()

        self.debug = str(plugin_prefs.get("showDebugInfo", "false")).lower() == "true"

        # Data directory for JSON persistence and log files
        self.data_dir = self._get_data_dir()

        # ----------------------------------------------------------------
        # All mutable state in self.store (never use global variables)
        # ----------------------------------------------------------------
        self.store = {}

        # Poll timer
        self.store["last_heating_cycle"] = 0.0
        # Requests for a cycle now (actions, menus, saved settings). A counter rather
        # than zeroing last_heating_cycle: a cycle already running sets that marker
        # when it finishes, which wiped a request made while it ran.
        self.store["cycle_requests"]        = 0
        self.store["cycle_requests_served"] = 0

        # Clock hour of the last hourly event-log dump (header + full room
        # table). Tracked by clock hour rather than gating on minute == 0 so
        # the dump cannot be lost to cycle drift — see _run_heating_cycle.
        self.store["last_header_hour"] = None

        # Mode flags (read from Indigo variables each cycle)
        self.store["is_away"]     = False
        self.store["is_boost"]    = False
        self.store["is_both_out"] = False
        self.store["is_guest_2"]  = False
        self.store["is_guest_3"]  = False

        # Timed boost state (new requirement: 1h/2h boost for 4 living rooms)
        self.store["timed_boost_active"]  = False
        self.store["timed_boost_expiry"]  = None   # datetime object or None
        self.store["timed_boost_hours"]   = 0      # 1 or 2
        self.store["timed_boost_started"] = None   # seconds since the epoch, or None
        self.store["boost_started"]       = None   # when the Boost variable went to yes
        self.store["boost_var_read"]      = False  # True once the variable has been read

        # Whole-house summer shut-off: 24h force-on override state.
        # When active, the seasonal lockout yields and normal heating resumes
        # until the expiry datetime, then auto-reverts to summer-off.
        self.store["summer_force_active"] = False
        self.store["summer_force_expiry"] = None   # datetime object or None

        # Once-on-change latch for the summer shut-off status line. Holds the
        # exact sentence last put in the shared Indigo event log, or None when
        # the shut-off is not being announced. The shut-off is a STATE, not an
        # event: it was re-logged once per clock hour, which was 106 of this
        # plugin's 113 event-log lines over the 5 days to 06-09-2026 (about 21
        # identical sentences a day) in a log the whole estate shares. In-memory
        # only, so a plugin restart re-announces once and then stays quiet.
        self.store["summer_lockout_logged"] = None

        # En Suite morning schedule (auto EN_SUITE_MORNING_TEMP 06:00-09:59, cancelled by window open)
        self.store["en_suite_morning_active"]           = False
        self.store["en_suite_morning_cancelled_date"]   = None  # "YYYY-MM-DD"
        self.store["en_suite_morning_cancelled_reason"] = None
        # The floor was switched on ahead of the morning (1.31.0), so that a morning
        # which then does not start still gets its floor switched off.
        self.store["en_suite_floor_early"] = False

        # En Suite drying run — radiator only, independent of the morning schedule
        # above and of the floor heating. Runs inside the summer shut-off, which is
        # why _check_en_suite_drying is ticked rather than driven from the per-room
        # cycle (that cycle is skipped entirely while the shut-off is on).
        self.store["en_suite_drying_active"]         = False
        self.store["en_suite_drying_cancelled_date"] = None  # "YYYY-MM-DD"
        self.store["en_suite_drying_started"]        = None  # ISO timestamp
        self.store["en_suite_drying_start_humidity"] = None  # float or None
        self.store["en_suite_drying_temp"]           = EN_SUITE_DRYING_TEMP
        self.store["en_suite_drying_manual_expiry"]  = None  # datetime or None
        # Warn-once latch for a window contact that cannot be read. Ticking every
        # 30 s would otherwise put ~600 identical warnings in the log across one run.
        self.store["en_suite_window_warned"]         = None

        # Per-room setpoint + message cache (replaces _last_setpoints/_last_messages globals)
        self.store["last_setpoints"] = {}  # {room_name: float}
        self.store["last_messages"]  = {}  # {room_name: int}

        # Per-run log accumulation buffers (replaces _log_buffer/_changes_buffer globals)
        self.store["log_buffer"]     = []
        self.store["changes_buffer"] = []

        # Snow forecast cache (updated each heating cycle)
        self.store["snow_forecast"]  = []

        # Plugin modules — fully initialised in startup()
        self.weather  = None
        self.overheat = None

        # Active event triggers — populated by triggerStartProcessing / triggerStopProcessing
        self.event_triggers = {}

        # Serialises the per-cycle log buffer between the runConcurrentThread cycle
        # and menu-thread callbacks that temporarily swap it (menuForceFullLog), so
        # menu output can't leak into the daily log or clobber a live cycle's lines.
        self._cycle_lock = threading.Lock()

        # Load persisted state from previous run
        self._load_state()

    # -----------------------------------------------------------------------
    # Indigo lifecycle
    # -----------------------------------------------------------------------

    def _run_interval_mins(self):
        """Configured heating-cycle interval in minutes, coerced and clamped to >= 1.

        Config textfields come back as strings (blank after a dialog save), so a bare
        int() would raise on the hot path; a 0 would ZeroDivision the OverheatMonitor
        timers. Route every read of runIntervalMins through here.
        """
        n = _safe_int(self.pluginPrefs.get("runIntervalMins", 5), 5)
        return max(1, n)

    def _event_log_dump_enabled(self):
        """True if the hourly weather header and room table should also be
        echoed into the shared Indigo event log.

        Defaults to FALSE (quiet). In season this dump is by far the largest
        thing this plugin puts in the event log: measured from the dated event
        logs, the day after the hourly gate was fixed in v1.7.0 the plugin went
        from ~210 lines a day to 965-991 a day (24 dumps x ~40 lines), against
        an estate-wide total of about 2,031 lines a day. Every one of those
        lines is already written to this plugin's own daily radiator_<date>.log
        by _flush_log_buffers, so turning the echo off loses nothing - it just
        stops routine narration filling a log the whole house shares. Set the
        checkbox, or use the 'Show Full Weather Log' menu item, to see it."""
        return as_bool(self.pluginPrefs.get("logHourlyDumpToEventLog", False), False)

    def startup(self):
        _log(f"{PLUGIN_NAME} v{PLUGIN_VERSION} starting")

        run_interval = self._run_interval_mins()
        heating_logic.set_override_minutes(self._override_minutes(self.pluginPrefs))
        heating_logic.set_hand_hold_minutes(self.pluginPrefs.get(
            "handHoldMinutes", heating_logic.HAND_HOLD_DEFAULT_MINS))
        self._apply_floor_settings(self.pluginPrefs)
        self._remove_orphan_prefs()

        # OWM API key: IndigoSecrets.py wins over PluginConfig
        owm_key = _SECRETS_OWM_KEY or self.pluginPrefs.get("owmApiKey", "")
        if not owm_key:
            _log("[Startup] No OWM API key found in IndigoSecrets.py or PluginConfig", level="WARNING")

        # Resolve Pushover key
        pushover_key = _SECRETS_PUSHOVER_KEY or self.pluginPrefs.get("pushoverUserKey", "")

        # Weather module
        ecowitt_raw    = self.pluginPrefs.get("ecowittDeviceId", "")
        ecowitt_dev_id = _safe_int(ecowitt_raw, None) if ecowitt_raw else None

        lat, lon = _resolve_location(self.pluginPrefs)

        self.weather = WeatherData(
            api_key        = owm_key,
            cache_path     = os.path.join(self.data_dir, "weather_cache.json"),
            lat            = lat,
            lon            = lon,
            bypass         = self.pluginPrefs.get("weatherBypass", False),
            bypass_temp    = _safe_float(self.pluginPrefs.get("weatherBypassTemp"), 6.0),
            ecowitt_dev_id = ecowitt_dev_id,
        )

        # Overheat monitor
        self.overheat = OverheatMonitor(
            history_path      = os.path.join(self.data_dir, "overheat_history.json"),
            run_interval_mins = run_interval,
        )
        self.overheat.pushover_user_key = pushover_key
        self.overheat.target_drop_holdoff_mins = self._overheat_holdoff_mins(self.pluginPrefs)
        self.overheat.email_address     = (
            _SECRETS_OVERHEAT_EMAIL or self.pluginPrefs.get("alertEmailAddress", "")
        )
        if not self.overheat.email_address:
            _log(
                "No overheat-alert email configured, so alerts go by Pushover only. Set "
                "OVERHEAT_ALERT_EMAIL in IndigoSecrets.py or fill the Alert Email field "
                "in Plugin Preferences to have them emailed as well.",
            )
        # Wire up Indigo plugin events for overheat alert / all-clear
        self.overheat.event_callback    = self._fire_event

        # Validate Indigo variable IDs before first cycle
        if not validate_configuration():
            _log("[Startup] WARNING: Some Indigo variables or devices are missing — check IDs in heating_logic.py",
                 level="WARNING")

        # Set initial device states
        for dev in indigo.devices.iter("self"):
            self._set_device_initial_state(dev)

        _log(f"{PLUGIN_NAME} ready (cycle every {run_interval} min, poll every {POLL_SLEEP_SECS}s)")
        _log(f"[Summer] {self._summer_status_str()}")

        # Seed the once-on-change latch. The line just logged IS this restart's
        # announcement of the shut-off, so the first heating cycle must not say
        # it again - a restart is worth one line in the event log, not two.
        if self._summer_lockout_active():
            self.store["summer_lockout_logged"] = self._summer_lockout_summary()

    def shutdown(self):
        global _heating_log_fh, _changes_log_fh
        _log(f"{PLUGIN_NAME} shutting down")
        for fh in (_heating_log_fh, _changes_log_fh):
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
        _heating_log_fh = None
        _changes_log_fh = None

    def deviceStartComm(self, dev):
        self._set_device_initial_state(dev)

    def deviceStopComm(self, dev):
        pass

    @staticmethod
    def didDeviceCommPropertyChange(oldDevice, newDevice):
        """Suppress unnecessary deviceStopComm/deviceStartComm cycles.

        Devices in this plugin are created and managed internally; there are
        no user-editable pluginProps that justify a comm restart. Returning
        False prevents Indigo from cycling comm on every internal
        replacePluginPropsOnServer write.
        """
        return False

    def _remove_orphan_prefs(self):
        """Drop settings left by earlier versions that nothing reads (names only are
        logged, never values - one of them held an API key)."""
        gone = [k for k in _ORPHAN_PREF_KEYS if k in self.pluginPrefs]
        if not gone:
            return
        for key in gone:
            try:
                del self.pluginPrefs[key]
            except Exception:
                pass
        try:
            self.savePluginPrefs()
        except Exception:
            pass   # outside Indigo (tests) there is no savePluginPrefs
        _log(f"Removed {len(gone)} old settings from earlier versions that nothing uses "
             f"any more, among them an old OpenWeatherMap key stored in plain text.")

    @staticmethod
    def _override_minutes(prefs):
        """How long each setpoint holds, in minutes; 0 = permanent. 120 when unset."""
        minutes = _safe_int(prefs.get("overrideMinutes", 120), 120)
        return minutes if minutes in (0, 60, 120, 240) else 120

    @staticmethod
    def _overheat_holdoff_mins(prefs):
        """Minutes with no overheat judgement after a room's target steps down. 90 when
        the box is blank, never saved or not a number; 0 switches the wait off."""
        return coerce_holdoff_mins(prefs.get("overheatHoldOffMins", TARGET_DROP_HOLDOFF_MINS))

    def closedPrefsConfigUi(self, values_dict, user_cancelled):
        if not user_cancelled:
            self.debug = str(values_dict.get("showDebugInfo", "false")).lower() == "true"
            # Re-init modules with new prefs
            if self.weather:
                owm_key = _SECRETS_OWM_KEY or values_dict.get("owmApiKey", "")
                # Re-resolve coordinates (IndigoSecrets wins) and rebuild the request
                # URL, so a changed key OR location takes effect now — not only after
                # a restart (the URL bakes in key+lat+lon at construction time).
                lat, lon = _resolve_location(values_dict, self.weather.lat, self.weather.lon)
                self.weather.set_credentials(owm_key, lat, lon)
                self.weather.bypass         = values_dict.get("weatherBypass", False)
                self.weather.bypass_temp    = _safe_float(values_dict.get("weatherBypassTemp", 6.0), 6.0)
                ecowitt_raw                 = values_dict.get("ecowittDeviceId", "")
                self.weather.ecowitt_dev_id = _safe_int(ecowitt_raw, None) if ecowitt_raw else None
            if self.overheat:
                self.overheat.pushover_user_key = (
                    _SECRETS_PUSHOVER_KEY or values_dict.get("pushoverUserKey", "")
                )
                self.overheat.email_address = (
                    _SECRETS_OVERHEAT_EMAIL or values_dict.get("alertEmailAddress", "")
                )
                self.overheat.target_drop_holdoff_mins = self._overheat_holdoff_mins(values_dict)
                run_interval = max(1, _safe_int(values_dict.get("runIntervalMins", 5), 5))
                self.overheat.run_interval_mins        = run_interval
                self.overheat.critical_duration_cycles = (6 * 60) // run_interval
                self.overheat.all_clear_cycles         = max(2, 30 // run_interval)
            heating_logic.set_override_minutes(self._override_minutes(values_dict))
            heating_logic.set_hand_hold_minutes(values_dict.get(
                "handHoldMinutes", heating_logic.HAND_HOLD_DEFAULT_MINS))
            self._apply_floor_settings(values_dict)
            # Force an immediate cycle so any change (interval, sources, alerts)
            # takes effect now rather than at the next scheduled cycle.
            self._request_cycle()

    # -----------------------------------------------------------------------
    # Main polling loop
    # -----------------------------------------------------------------------

    def runConcurrentThread(self):
        while True:
            try:
                self._tick(time.time())
            except self.StopThread:
                raise
            except Exception as e:
                # Per-tick isolation: one transient error (blank pref, deleted
                # variable, a bad zone, a weather edge case) must NOT permanently
                # kill the 24/7 heating loop. Log and carry on to the next tick.
                self.logger.exception(f"[Cycle] Unhandled error in heating tick — continuing: {e}")
            try:
                # Keep normal work at 30 seconds, but notice a requested cycle promptly.
                # self.sleep keeps Indigo's shutdown cancellation intact.
                deadline = time.monotonic() + POLL_SLEEP_SECS
                while time.monotonic() < deadline:
                    self.sleep(min(1, max(0, deadline - time.monotonic())))
                    if self.store.get("cycle_requests", 0) != self.store.get("cycle_requests_served", 0):
                        break
            except self.StopThread:
                raise

    def _tick(self, now):
        """Called every POLL_SLEEP_SECS. Dispatches timed tasks."""
        run_interval_secs = self._run_interval_mins() * 60

        # Summer 24h force-on expiry check (every tick) — revert to shut-off.
        # Every per-tick check runs guarded: a fault in one is logged once and cannot stop
        # the others or the heating cycle. Four of them had no guard before 1.25.4 (review
        # finding 5); the other three had their own try but warned every 30 seconds until
        # 1.25.7. Each has its own tag, which is also the key its fault is remembered by.
        self._run_guarded("Summer", "24-hour force-on check",
                          lambda: self._check_summer_force_expiry())

        # En Suite morning auto-start / auto-cancel (every tick for responsiveness)
        self._run_guarded("EnSuiteMorning", "morning check",
                          lambda: self._check_en_suite_morning())

        # En Suite open window -> floor heating off, every tick, whatever the radiator
        # path decided (1.18.1).
        self._run_guarded("EnSuiteWindow", "En Suite window check",
                          lambda: self._check_en_suite_window_interlock())

        # En Suite drying run — every tick, so an opened window ends it within 30 s
        # rather than at the next 5-minute cycle.
        self._run_guarded("EnSuiteDrying", "drying-run check",
                          lambda: self._check_en_suite_drying())

        # Daily check that the Evohome controller's own timetable still matches the plans
        self._run_guarded("Timetable", "timetable check",
                          lambda: self._maybe_check_timetable(datetime.now()))

        # Timed boost expiry check (every tick)
        self._run_guarded("TimedBoost", "boost expiry check",
                          lambda: self._check_timed_boost_expiry())

        # A window or door opening or shutting gets a heating cycle at once (1.22.0),
        # not up to five minutes later.
        self._run_guarded("Windows", "window and door check",
                          lambda: self._check_contacts_changed())

        # Rooms held by hand, for the Heating page (1.29.0): every tick, so a tile shows
        # "held until" within half a minute of the change being confirmed.
        self._run_guarded("HandHolds", "hand-hold record",
                          lambda: self._record_hand_holds())

        # Main heating cycle (time-delta dispatch), or sooner when one was asked for.
        # The request count is read BEFORE the cycle, so a request that arrives while
        # it runs is still outstanding afterwards and gets its own cycle next tick.
        requested = self.store.get("cycle_requests", 0)
        if (now - self.store["last_heating_cycle"] >= run_interval_secs
                or requested != self.store.get("cycle_requests_served", 0)):
            self._run_heating_cycle()
            self.store["last_heating_cycle"]    = now
            self.store["cycle_requests_served"] = requested

    def _run_guarded(self, tag, what, check):
        """Run one per-tick check so that a fault in it cannot stop the rest of the tick,
        the heating cycle above all. The fault is logged once, with its traceback, and
        again only if it changes; when the check works again that is said once too. Every
        30 seconds a lasting fault would otherwise put 2,880 identical errors a day in the
        shared event log. StopThread is never caught: Indigo uses it to stop the plugin."""
        store  = self.store if isinstance(getattr(self, "store", None), dict) else {}
        faults = store.setdefault("tick_faults", {})
        try:
            check()
        except Exception as e:
            stop = getattr(self, "StopThread", None)
            if isinstance(stop, type) and isinstance(e, stop):
                raise
            key = f"{type(e).__name__}: {e}"
            if faults.get(tag) != key:
                faults[tag] = key
                _log(f"[{tag}] The {what} failed ({key}). The heating cycle carries on; the "
                     f"check is tried again every {POLL_SLEEP_SECS} seconds and this is not "
                     f"repeated unless the fault changes.\n{traceback.format_exc()}",
                     level="ERROR")
            return
        if faults.pop(tag, None) is not None:
            _log(f"[{tag}] The {what} is working again.")

    def _check_contacts_changed(self):
        """Ask for a heating cycle when any watched window or door has opened or shut
        since the last tick. The first tick only records what is open."""
        now_open = frozenset(dev_id for dev_id, _ in WATCHED_CONTACTS
                             if _contact_is_open(dev_id))
        last = self.store.get("open_contacts")
        self.store["open_contacts"] = now_open
        if last is not None and now_open != last:
            self._request_cycle()

    def _request_cycle(self):
        """Ask for a heating cycle at the next tick, even if one is running now."""
        self.store["cycle_requests"] = self.store.get("cycle_requests", 0) + 1

    # -----------------------------------------------------------------------
    # Heating cycle
    # -----------------------------------------------------------------------

    def _run_heating_cycle(self):
        """Run one heating cycle while holding the cycle lock, so a menu-thread
        buffer swap (menuForceFullLog) can't race the per-cycle log buffer."""
        with self._cycle_lock:
            self._run_heating_cycle_body()

    def _run_heating_cycle_body(self):
        """Execute one full heating cycle across all 12 zones."""
        now_dt  = datetime.now()
        hour    = now_dt.hour
        minute  = now_dt.minute

        # Clear per-run buffers
        self.store["log_buffer"]     = []
        self.store["changes_buffer"] = []

        # ----------------------------------------------------------------
        # Whole-house summer shut-off gate
        # ----------------------------------------------------------------
        # When the seasonal window is active (and no 24h force-on override is
        # running) skip the entire normal cycle: every radiator is held at
        # RADIATORS_OFF_TEMP and the En Suite floor heating is off. The status
        # sentence goes to the shared event log once on change and to this
        # plugin's own log every cycle - see _announce_summer_lockout.
        if self._summer_lockout_active():
            # Reset overheat tracking ONCE on lockout entry: update_room stops being
            # called during lockout, so a room left mid-alert would otherwise keep a
            # stale alert_sent for the whole season.
            if self.overheat and not self.store.get("summer_overheat_cleared"):
                self.overheat.reset_all_tracking()
                self.store["summer_overheat_cleared"] = True
            self._apply_summer_off()
            self._announce_summer_lockout()
            # No hourly header is emitted during the shut-off, so the tracked hour
            # would go stale for the whole season and could still match the hour
            # heating resumes in, silently skipping the first full dump of the
            # season. None guarantees that dump fires on the first in-season cycle.
            self.store["last_header_hour"] = None
            self._update_controller_device(None, 0.0)
            return

        # Not in summer lockout — re-arm the one-time reset for the next lockout entry.
        self.store["summer_overheat_cleared"] = False
        # Close the once-on-change latch if the season itself has ended.
        self._announce_summer_lockout_end()

        # Read Indigo mode variables
        self._read_mode_variables()

        # Update weather (uses cache if fresh) — guard against unexpected
        # exceptions so a transient network failure cannot abort the cycle.
        if self.weather:
            try:
                self.weather.update()
            except Exception as e:
                _log(f"[Weather] update() raised {type(e).__name__}: {e} — using stale data",
                     level="WARNING")

        # Get outdoor temperature and calculate offset
        outdoor_temp  = self.weather.get_outdoor_temp() if self.weather else None
        snow_forecast = self._get_snow_forecast()
        self.store["snow_forecast"] = snow_forecast
        temp_offset   = calculate_temp_offset(outdoor_temp)
        if snow_forecast and as_bool(self.pluginPrefs.get("snowHeatingEnabled", True), True):
            snow_boost   = _safe_float(self.pluginPrefs.get("snowHeatingBoost", "1.0"), 1.0)
            temp_offset += snow_boost
            # Fire only on rising edge (was no snow last cycle, snow this cycle).
            # The log line follows the same edge: it used to repeat every
            # 5-minute cycle (12 an hour) for as long as snow stayed forecast.
            if not self.store.get("_snow_event_fired"):
                _log(f"[Snow] Forecast detected — applying +{snow_boost:.1f}degC heating boost")
                self._fire_event("snowForecastDetected")
                self.store["_snow_event_fired"] = True
        elif not snow_forecast:
            self.store["_snow_event_fired"] = False
        update_variable(VAR_TEMP_OFFSET_ID, temp_offset)

        # Update high/low temperature records
        self._update_temp_records(outdoor_temp)

        # Hourly full event-log dump (header + full room table). Fire on the
        # FIRST cycle of each new clock hour rather than gating on minute == 0:
        # the cycle is dispatched on a time-delta and drifts ~10-12s/hour, so a
        # minute == 0 gate is missed for whole days once the phase creeps past
        # the :00 boundary. Tracking the clock hour is immune to that drift and
        # to any runIntervalMins value.
        do_hourly = (self.store.get("last_header_hour") != hour)
        if do_hourly:
            self._log_hourly_header(outdoor_temp, temp_offset)
            self.store["last_header_hour"] = hour

        # Process all 12 rooms
        run_interval = self._run_interval_mins()
        self._process_all_rooms(hour, minute, temp_offset, outdoor_temp, run_interval,
                                force_hourly=do_hourly)
        self._record_boost_outcome()

        # Save state
        self.overheat.save_history()
        self._save_setpoint_cache()

        # Write log files
        self._flush_log_buffers(do_hourly)

        # Update heatingController device states
        self._update_controller_device(outdoor_temp, temp_offset)

        if self.debug:
            _log(f"[Debug] Cycle complete — {datetime.now().strftime('%H:%M:%S')}")

    def _safe_process_room(self, **kwargs):
        """Per-room isolation wrapper: one failing zone (missing device, bad sensor
        read) must not abort the remaining zones or the save/flush tail of the cycle."""
        room = kwargs.get("room_name", "?")
        try:
            process_room_temperature(**kwargs)
        except Exception as e:
            _log(f"[Cycle] Room '{room}' processing failed — skipped this cycle: {e}",
                 level="ERROR")

    def _process_all_rooms(self, hour, minute, temp_offset, outdoor_temp, run_interval,
                           force_hourly=False):
        """Dispatch process_room_temperature() for all 12 RAMSES zones.

        force_hourly: when True this is the first cycle of a new clock hour, so
        every room's line is forced to the event log (the hourly full dump),
        regardless of the wall-clock minute.
        """
        guest_2 = self.store["is_guest_2"]
        guest_3 = self.store["is_guest_3"]
        guest_active = guest_2 or guest_3

        # En Suite special rules need access to self.store
        en_suite_rules = functools.partial(en_suite_special_rules, store=self.store)

        common = dict(
            current_hour         = hour,
            current_minute       = minute,
            temp_offset          = temp_offset,
            current_outdoor_temp = outdoor_temp,
            is_away              = self.store["is_away"],
            is_boost             = self.store["is_boost"],
            is_both_out          = self.store["is_both_out"],
            last_setpoints       = self.store["last_setpoints"],
            last_messages        = self.store["last_messages"],
            log_buffer           = self.store["log_buffer"],
            changes_buffer       = self.store["changes_buffer"],
            overheat_monitor     = self.overheat,
            run_interval_mins    = run_interval,
            timed_boost_active   = self.store["timed_boost_active"],
            timed_boost_rooms    = schedules.TIMED_BOOST_ROOMS,
            timed_boost_since    = self.store.get("timed_boost_started"),
            boost_since          = self.store.get("boost_started"),
            cancel_boost_holds   = self.store.setdefault("cancel_boost_holds", {}),
            force_log_override   = force_hourly,
            # Quiet by default: the hourly table still goes to the plugin's own
            # daily log, just not into the shared estate event log.
            event_log_dump       = self._event_log_dump_enabled(),
        )

        # 1. Bathroom
        self._safe_process_room(
            room_name      = "Bathroom",
            room_schedule  = schedules.Bathroom,
            guest_schedule = schedules.Bathroom_Guest if guest_active else None,
            window_devices = [DEV_BATHROOM_WINDOW_ID],
            ha_device_id   = DEV_BATHROOM_ID,
            is_guest       = guest_active,
            **common,
        )

        # 2. Bedroom 1
        self._safe_process_room(
            room_name      = "Bedroom 1",
            room_schedule  = schedules.Bedroom_1,
            window_devices = [DEV_BEDROOM_1_WINDOW_ID],
            ha_device_id   = DEV_BEDROOM_1_ID,
            **common,
        )

        # 3. Bedroom 2
        self._safe_process_room(
            room_name      = "Bedroom 2",
            room_schedule  = schedules.Bedroom_2,
            guest_schedule = schedules.Bedroom_2_Guest if guest_2 else None,
            window_devices = [DEV_BEDROOM_2_WINDOW_ID],
            ha_device_id   = DEV_BEDROOM_2_ID,
            is_guest       = guest_2,
            **common,
        )

        # 4. Bedroom 3
        self._safe_process_room(
            room_name      = "Bedroom 3",
            room_schedule  = schedules.Bedroom_3,
            guest_schedule = schedules.Bedroom_3_Guest if guest_3 else None,
            window_devices = [DEV_BEDROOM_3_WINDOW_ID],
            ha_device_id   = DEV_BEDROOM_3_ID,
            is_guest       = guest_3,
            **common,
        )

        # 5. En Suite (with morning schedule special rules + floor heating)
        morning_active = self.store.get("en_suite_morning_active", False)
        self._safe_process_room(
            room_name                  = "En Suite",
            room_schedule              = schedules.En_Suite,
            window_devices             = [DEV_EN_SUITE_WINDOW_ID],
            floor_heat_device          = DEV_EN_SUITE_FLOOR_THERMOSTAT_ID,
            special_rules              = en_suite_rules,
            ha_device_id               = DEV_EN_SUITE_ID,
            floor_heat_restore_enabled = (morning_active
                                          or bool(self.store.get("en_suite_floor_early"))),
            overheat_target_override   = self._en_suite_overheat_target(),
            overheat_exempt            = morning_active,
            **common,
        )
        self._note_en_suite_morning_cancelled(morning_active)

        # 6. Conservatory
        self._safe_process_room(
            room_name      = "Conservatory",
            room_schedule  = schedules.Conservatory,
            window_devices = [DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [DEV_GARDEN_DOOR_ID],
            special_rules  = conservatory_special_rules,
            ha_device_id   = DEV_CONSERVATORY_ID,
            **common,
        )

        # 7. Dining Room (garden window/door reduces rather than closes valve)
        self._safe_process_room(
            room_name      = "Dining Room",
            room_schedule  = schedules.Dining_Room,
            window_devices = [DEV_GARDEN_WINDOW_L_ID, DEV_GARDEN_WINDOW_R_ID],
            door_devices   = [DEV_GARDEN_DOOR_ID],
            special_rules  = dining_room_special_rules,
            ha_device_id   = DEV_DINING_ROOM_ID,
            **common,
        )

        # 8. Hall Bedroom
        self._safe_process_room(
            room_name     = "Hall Bedroom",
            room_schedule = schedules.Hall_Bedroom,
            ha_device_id  = DEV_HALL_BEDROOM_ID,
            **common,
        )

        # 9. Hall Kitchen
        self._safe_process_room(
            room_name     = "Hall Kitchen",
            room_schedule = schedules.Hall_Kitchen,
            ha_device_id  = DEV_HALL_KITCHEN_ID,
            **common,
        )

        # 10. Living Room Front
        self._safe_process_room(
            room_name      = "Living Room Front",
            room_schedule  = schedules.Living_Room_Front,
            window_devices = [DEV_LIVING_ROOM_L_WIN_ID, DEV_LIVING_ROOM_R_WIN_ID],
            ha_device_id   = DEV_LIVING_ROOM_FRONT_ID,
            **common,
        )

        # 11. Living Room Door
        self._safe_process_room(
            room_name      = "Living Room Door",
            room_schedule  = schedules.Living_Room_Door,
            window_devices = [DEV_LIVING_ROOM_L_WIN_ID, DEV_LIVING_ROOM_R_WIN_ID],
            ha_device_id   = DEV_LIVING_ROOM_DOOR_ID,
            **common,
        )

        # 12. Utility Room
        self._safe_process_room(
            room_name      = "Utility Room",
            room_schedule  = schedules.Utility_Room,
            window_devices = [DEV_UTILITY_WINDOW_ID],
            door_devices   = [DEV_UTILITY_DOOR_ID],
            ha_device_id   = DEV_UTILITY_ROOM_ID,
            **common,
        )

    # -----------------------------------------------------------------------
    # Timed boost
    # -----------------------------------------------------------------------

    def triggerStartProcessing(self, trigger):
        self.event_triggers[trigger.id] = trigger

    def triggerStopProcessing(self, trigger):
        self.event_triggers.pop(trigger.id, None)

    def _fire_event(self, event_id):
        """Fire all Indigo triggers configured for this plugin event."""
        try:
            for trigger in self.event_triggers.values():
                if trigger.pluginTypeId == event_id:
                    indigo.trigger.execute(trigger)
        except Exception as e:
            _log(f"[Events] Could not fire {event_id}: {e}", level="WARNING")

    def _record_boost_outcome(self):
        """After a heating check, save what each timed-boost room was asked for, and
        why a room got less, so the Heating page can say so (1.26.0). Cleared when no
        boost is running, so an old boost's result is never shown for a new one."""
        if not self.store.get("timed_boost_active"):
            if self.store.get("timed_boost_outcome"):
                self.store["timed_boost_outcome"] = {}
                self._save_state()
            return
        rooms = [(dev_id, room) for dev_id, room, _plan in _room_plans()
                 if room in schedules.TIMED_BOOST_ROOMS]
        hand, blocked = {}, {}
        holds = self._current_hand_holds()
        for dev_id, room in rooms:
            if self.store.get("is_away"):
                blocked[room] = "away mode is on"
            elif not heating_logic.timed_boost_wins(room, True, schedules.TIMED_BOOST_ROOMS, False):
                blocked[room] = "its sliding door is shut"
            held = holds.get(str(int(dev_id)))
            if held is not None:
                try:
                    setpoint = float(indigo.devices[dev_id].states.get("setpointHeat"))
                except Exception:
                    setpoint = None
                hand[str(dev_id)] = {"setpoint": setpoint, "until": held.get("until")}
        self.store["timed_boost_outcome"] = boost_outcome(
            rooms, self.store.get("last_setpoints", {}), self.store.get("last_messages", {}),
            schedules.BOOST_TARGETS, _now_aware().isoformat(), hand=hand, blocked=blocked)
        self._save_state()

    def _current_hand_holds(self):
        """Rooms held by hand now. A setting made before a running timed boost started
        is not a hold where the boost decides the room: the boost has replaced it."""
        is_boost = bool(self.store.get("is_boost"))
        timed    = bool(self.store.get("timed_boost_active"))
        replaced = {}
        if is_boost or timed:
            for room in schedules.BOOST_TARGETS:
                if not heating_logic.boost_wins(room, is_boost, timed,
                                                schedules.TIMED_BOOST_ROOMS,
                                                bool(self.store.get("is_away"))):
                    continue
                since = heating_logic.boost_since_for(
                    room, is_boost, self.store.get("boost_started"), timed,
                    schedules.TIMED_BOOST_ROOMS, self.store.get("timed_boost_started"))
                if since is not None:
                    replaced[room] = since
        return heating_logic.hand_holds(_room_plans(), indigo.devices,
                                        replaced_before=replaced)

    def _start_timed_boost(self, hours):
        """Activate timed boost for 1 or 2 hours on TIMED_BOOST_ROOMS."""
        if self._summer_lockout_active():
            _log("[TimedBoost] Ignored — whole-house summer shut-off is active. "
                 "Use 'Force Heating On (24h)' first if you need heat now.",
                 level="WARNING")
            return
        expiry = _now_aware() + timedelta(hours=hours)
        self.store["cancel_boost_holds"] = {}
        self.store["timed_boost_active"] = True
        self.store["timed_boost_expiry"] = expiry
        self.store["timed_boost_hours"]  = hours
        self.store["timed_boost_started"] = time.time()
        self.store["timed_boost_outcome"] = {}
        rooms  = ", ".join(sorted(schedules.TIMED_BOOST_ROOMS))
        _log(f"[TimedBoost] {hours}h boost started — "
             f"expires at {_local_clock(expiry)} — rooms: {rooms}")
        self._save_state()
        self._request_cycle()
        self._fire_event("timedBoostStarted")

    def _cancel_timed_boost(self, reason="expired"):
        """A manual cancel holds every radiator at 12 until its next plan change."""
        manual = reason in ("manual cancel", "menu cancel")
        with self._cycle_lock if manual else nullcontext():
            was_active = self.store.get("timed_boost_active", False)
            self.store["timed_boost_active"] = False
            self.store["timed_boost_expiry"] = None
            self.store["timed_boost_hours"] = 0
            self.store["timed_boost_started"] = None
            self.store["timed_boost_outcome"] = {}
            if manual:
                now = time.time()
                holds = {}
                for dev_id, room, plan in _room_plans():
                    guest = self.store.get("is_guest_2") or self.store.get("is_guest_3")
                    if room == "Bathroom" and guest:
                        plan = schedules.Bathroom_Guest
                    elif room == "Bedroom 2" and self.store.get("is_guest_2"):
                        plan = schedules.Bedroom_2_Guest
                    elif room == "Bedroom 3" and self.store.get("is_guest_3"):
                        plan = schedules.Bedroom_3_Guest
                    holds[str(dev_id)] = heating_logic.next_plan_change(plan, now)
                self.store["cancel_boost_holds"] = holds
                # Persist before dispatch so a restart cannot lose the user's intent.
                self._save_state()
                for dev_id in ALL_RADIATOR_IDS:
                    try:
                        dev = indigo.devices[dev_id]
                        end = holds[str(dev_id)]
                        if not heating_logic.send_setpoint(
                                dev, 12.0, until=heating_logic.hold_wire_time(end)):
                            _log(f"[TimedBoost] {dev.name} was not turned down to 12 degrees: "
                                 f"{heating_logic.last_refusal(dev)}. The next heating cycle "
                                 f"tries again.", level="WARNING")
                    except Exception as exc:
                        _log(f"[TimedBoost] Could not turn radiator {dev_id} down to "
                             f"12 degrees: {exc}", level="WARNING")
                self._save_setpoint_cache()
                _log("[TimedBoost] Cancel requested: all radiators are being set to 12 degrees "
                     "until each room's next scheduled temperature change.")
            elif was_active:
                self._save_state()
                _log(f"[TimedBoost] Cancelled ({reason}) - rooms reverting to schedule")
                self._log_boost_revert_summary()
            if was_active:
                self._fire_event("timedBoostEnded")
            self._request_cycle()

    def _check_timed_boost_expiry(self):
        """Cancel timed boost if its expiry datetime has passed."""
        if not self.store["timed_boost_active"]:
            return
        expiry = self.store.get("timed_boost_expiry")
        if expiry and _now_aware() >= _as_aware(expiry):
            self._cancel_timed_boost("timer expired")

    def _log_boost_revert_summary(self):
        """Log what each boosted room will revert to on the next cycle."""
        now_hour = datetime.now().hour
        try:
            outdoor_temp = self.weather.get_outdoor_temp() if self.weather else None
            from heating_logic import calculate_temp_offset
            offset = calculate_temp_offset(outdoor_temp)
            lines = ["[TimedBoost] Revert summary (next cycle setpoints):"]
            for room_name in sorted(schedules.TIMED_BOOST_ROOMS):
                sched_map = {
                    "Dining Room":       schedules.Dining_Room,
                    "Living Room Door":  schedules.Living_Room_Door,
                    "Living Room Front": schedules.Living_Room_Front,
                    "Hall Kitchen":      schedules.Hall_Kitchen,
                }
                sched = sched_map.get(room_name)
                if sched:
                    target = sched[now_hour] + offset
                    lines.append(f"  {room_name:<22s}  -> {target:.0f}degC (schedule + offset)")
            for line in lines:
                _log(line)
        except Exception:
            pass  # non-critical

    # -----------------------------------------------------------------------
    # Whole-house summer shut-off
    # -----------------------------------------------------------------------

    def _summer_enabled(self):
        """True if the summer shut-off feature is switched on in prefs."""
        return str(self.pluginPrefs.get("summerLockoutEnabled", True)).lower() in ("true", "1", "yes")

    def _summer_window(self):
        """Return (start_month, start_day, on_month, on_day) from prefs, coerced.

        Config values round-trip as strings after a dialog save, so every read
        is funnelled through _safe_int with a sensible default."""
        start_m = _safe_int(self.pluginPrefs.get("summerOffStartMonth", 6),  6)
        start_d = _safe_int(self.pluginPrefs.get("summerOffStartDay",   1),  1)
        on_m    = _safe_int(self.pluginPrefs.get("summerOnMonth",       9),  9)
        on_d    = _safe_int(self.pluginPrefs.get("summerOnDay",        30), 30)
        return start_m, start_d, on_m, on_d

    def _summer_window_active(self):
        """True when the feature is enabled AND today falls inside the seasonal
        off-window, IGNORING any 24h force-on override.

        Separate from _summer_lockout_active because the two answer different
        questions: "is the season on?" versus "is the shut-off being enforced
        this minute?". A force-on makes the second False while the first stays
        True, and only the first should close the once-on-change latch - the
        force-on logs its own START and END lines."""
        if not self._summer_enabled():
            return False
        start_m, start_d, on_m, on_d = self._summer_window()
        return is_within_summer_off(datetime.now().date(), start_m, start_d, on_m, on_d)

    def _summer_lockout_active(self):
        """True when the whole-house shut-off should be enforced right now:
        feature enabled, today inside the off-window, and no 24h force override."""
        if self.store.get("summer_force_active"):
            return False
        return self._summer_window_active()

    def _summer_hold_until(self, today=None):
        """Midnight at the start of the day heating is due back, as "YYYY-MM-DD HH:MM":
        the end of every summer hold, so the house goes back to its timetable then even
        if Indigo is not running."""
        _, _, on_m, on_d = self._summer_window()
        today = today or datetime.now().date()
        for year in (today.year, today.year + 1):
            try:
                day = datetime(year, on_m, on_d)
            except ValueError:
                continue
            if day.date() > today:
                return day.strftime("%Y-%m-%d %H:%M")
        return (datetime.combine(today, datetime.min.time()) + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")

    def _summer_on_date_str(self):
        _, _, on_m, on_d = self._summer_window()
        abbr = _MONTH_ABBR[on_m] if 1 <= on_m <= 12 else str(on_m)
        return f"{on_d} {abbr}"

    def _summer_off_start_str(self):
        start_m, start_d, _, _ = self._summer_window()
        abbr = _MONTH_ABBR[start_m] if 1 <= start_m <= 12 else str(start_m)
        return f"{start_d} {abbr}"

    def _summer_status_str(self):
        """One-line human-readable summary of the summer shut-off state."""
        if not self._summer_enabled():
            return "Summer shut-off DISABLED — heating follows the normal schedule year-round"
        if self.store.get("summer_force_active"):
            exp = self.store.get("summer_force_expiry")
            if exp:
                secs = max(0, (_as_aware(exp) - _now_aware()).total_seconds())
                hrs  = int(secs // 3600)
                mins = int((secs % 3600) // 60)
                return (f"FORCED ON — full heating for {hrs}h {mins}m more "
                        f"(reverts to summer shut-off {_local_clock(exp, '%a %d %b %H:%M')})")
            return "FORCED ON — full heating (24h override)"
        if self._summer_lockout_active():
            return (f"Summer shut-off ACTIVE — all radiators off, "
                    f"heating resumes {self._summer_on_date_str()}")
        return (f"In-season — heating normal. Summer shut-off runs "
                f"{self._summer_off_start_str()} to {self._summer_on_date_str()}")

    def _summer_lockout_summary(self):
        """The one-line summary of an ACTIVE whole-house shut-off.

        Kept as its own method so the cycle, the startup seed and the tests all
        compare the same sentence - the latch works by string equality, so a
        second copy of this text would re-announce on every cycle."""
        return (f"[Summer] Whole-house heating OFF for summer — all radiators "
                f"at {RADIATORS_OFF_TEMP:.0f}degC, En Suite floor heat off. "
                f"Resumes {self._summer_on_date_str()}.")

    def _announce_summer_lockout(self):
        """Record the active shut-off: event log ONCE per change, own log always.

        The shared Indigo event log is the estate's dashboard and this sentence
        was being re-logged once per clock hour - about 21 identical lines a day,
        106 of this plugin's 113 lines over the 5 days to 06-09-2026. It states a
        SEASON, so it belongs in the event log when the shut-off starts (or when
        its wording changes, e.g. the resume date is edited in prefs) and nowhere
        else. self.logger.debug still writes it every cycle to the plugin's own
        log file, which does not echo to the event log, so nothing is lost."""
        summary = self._summer_lockout_summary()
        self.logger.debug(summary)
        if self.store.get("summer_lockout_logged") != summary:
            _log(summary)
            self.store["summer_lockout_logged"] = summary

    def _announce_summer_lockout_end(self):
        """Announce the end of the shut-off once, and disarm the latch.

        Only fires when the SEASON has ended (or the feature was switched off).
        A 24h force-on also stops the lockout being enforced, but it already
        logs its own START and END lines, so the latch is deliberately left
        armed through it - otherwise ending a force-on would put the shut-off
        summary back in the event log a second time."""
        if not self.store.get("summer_lockout_logged"):
            return
        if self._summer_window_active():
            return
        _log("[Summer] Summer shut-off ENDED - normal heating resumed.")
        self.store["summer_lockout_logged"] = None

    def _record_hand_holds(self):
        """Save which rooms are being left alone because somebody set them by hand, and
        until when, so the Heating page can say so on each tile (1.29.0). Written only
        when it changes: this runs every tick."""
        holds = self._current_hand_holds()
        if holds != self.store.get("hand_holds", {}):
            self.store["hand_holds"] = holds
            self._save_state()

    def _apply_summer_off(self):
        """Hold every radiator at RADIATORS_OFF_TEMP and turn the En Suite floor
        heating off. Idempotent — only writes a TRV when its setpoint differs
        from the off temperature or its zone mode has drifted, mirroring the
        W 2349 decision in process_room_temperature() to avoid RAMSES spam.

        The En Suite is the one exception: while its drying run is live it is held
        at the drying temperature instead of the off temperature. Without that this
        method would push 8 degC back over the run every five minutes, which is
        exactly why the run could not have been a Python Script."""
        drying = self.store.get("en_suite_drying_active", False)
        try:
            plans = {dev_id: (room, hours) for dev_id, room, hours in _room_plans()}
        except (AttributeError, NameError):
            plans = {}   # no plan to hand: a hold made by hand then lasts until midnight
        hold_end = self._summer_hold_until()
        sent_any = False
        for dev_id in ALL_RADIATOR_IDS:
            try:
                dev = indigo.devices[dev_id]
            except Exception as e:
                _log(f"[Summer] Radiator {dev_id} not found: {e}", level="WARNING")
                continue
            room, hours = plans.get(dev_id, (dev.name, [0] * 24))
            if heating_logic.check_manual_hold(room, dev, hours):
                continue
            target = RADIATORS_OFF_TEMP
            if drying and dev_id == DEV_EN_SUITE_ID:
                target = self._en_suite_drying_temp()
            setpoint_str = dev.states.get("setpointHeat", "0")
            available    = setpoint_str not in (None, "null", "None", "", "unavailable", "unknown")
            try:
                before = float(setpoint_str) if available else None
            except (ValueError, TypeError):
                before = None
            # The 8 degC hold ends by itself on the day heating is due back (1.16.0),
            # so a stopped Indigo can neither heat the house in summer nor leave it
            # cold into the winter. The drying target is a normal two-hour setting.
            is_drying = drying and dev_id == DEV_EN_SUITE_ID
            until     = None if is_drying else hold_end
            changed   = (before is None) or (abs(before - target) > TEMP_CHANGE_TOLERANCE)
            if changed or heating_logic.needs_override_refresh(dev, until=until):
                sent_any = True
                try:
                    if heating_logic.send_setpoint(dev, target, until=until):
                        self.store.pop("summer_refusal_logged", None)
                    else:
                        # Said once per reason, not for every radiator every cycle: with
                        # RAMSES ESP stopped that was 12 lines each five minutes (1.25.2).
                        why = heating_logic.last_refusal(dev)
                        if self.store.get("summer_refusal_logged") != why:
                            self.store["summer_refusal_logged"] = why
                            _log(f"[Summer] {dev.name} was not set to {target:.0f} degrees: "
                                 f"{why}. Every radiator is tried again each cycle.",
                                 level="WARNING")
                except Exception as e:
                    _log(f"[Summer] Could not set radiator {dev.name} to "
                         f"{target:.0f}degC: {e}", level="WARNING")
        # Keep the record of what was sent across a restart (1.19.0); the heating
        # cycle that normally saves it does not run during the shut-off.
        if sent_any:
            try:
                self._save_setpoint_cache()
            except Exception as e:
                _log(f"[Summer] Could not save the setpoint cache: {e}", level="WARNING")

        # En Suite floor heating off, through its thermostat (1.21.0). Sends nothing
        # while the thermostat already reports Off, so this per-tick call is quiet.
        try:
            heating_logic.floor_heat_off("summer shut-off")
        except Exception as e:
            _log(f"[Summer] Could not turn off En Suite floor heat: {e}", level="WARNING")

        # Clear any lingering En Suite morning mode so it can't fight the lockout
        if self.store.get("en_suite_morning_active") or self.store.get("en_suite_floor_early"):
            self.store["en_suite_morning_active"] = False
            self.store["en_suite_floor_early"]    = False
            self._save_state()

    def _start_summer_force(self, hours=24):
        """Start a 24h force-on: suspend the summer shut-off and resume fully
        normal heating until the expiry, then auto-revert."""
        if not self._summer_enabled():
            _log("[Summer] Force-on requested but the summer shut-off feature is "
                 "disabled — nothing to override.", level="WARNING")
            return
        expiry = _now_aware() + timedelta(hours=hours)
        self.store["summer_force_active"] = True
        self.store["summer_force_expiry"] = expiry
        _log(f"[Summer] Force-on START — full heating restored for {hours}h, "
             f"reverts to summer shut-off at {_local_clock(expiry, '%a %d %b %H:%M')}")
        self._save_state()
        self._fire_event("summerForceStarted")
        # Apply normal heating immediately rather than waiting for the next cycle
        self._request_cycle()

    def _cancel_summer_force(self, reason="expired"):
        """End the 24h force-on and (if still in-window) re-assert the shut-off."""
        if self.store.get("summer_force_active"):
            self.store["summer_force_active"] = False
            self.store["summer_force_expiry"] = None
            _log(f"[Summer] Force-on END ({reason}) — {self._summer_status_str()}")
            self._save_state()
            self._fire_event("summerForceEnded")
            # Re-evaluate immediately so the lockout re-applies this cycle
            self._request_cycle()

    def _check_summer_force_expiry(self):
        """Cancel the 24h force-on once its expiry datetime has passed."""
        if not self.store.get("summer_force_active"):
            return
        exp = self.store.get("summer_force_expiry")
        if exp and _now_aware() >= _as_aware(exp):
            self._cancel_summer_force("24h timer expired")

    def _log_summer_status(self):
        """Log the current summer shut-off status (menu / on-demand)."""
        _log("=== Summer Shut-off Status ===")
        _log(f"  {self._summer_status_str()}")
        _log(f"  Off window:   {self._summer_off_start_str()} -> {self._summer_on_date_str()} "
             f"(heating returns on the end date)")
        _log(f"  Enabled:      {self._summer_enabled()}")
        _log(f"  Lockout now:  {self._summer_lockout_active()}")
        _log(f"  Force active: {self.store.get('summer_force_active', False)}")

    # -----------------------------------------------------------------------
    # En Suite drying run
    # -----------------------------------------------------------------------
    # Radiator only. The floor heating is CliveS's to switch by hand and nothing
    # here touches it. Ticked every POLL_SLEEP_SECS rather than driven from the
    # per-room cycle, because (a) an opened window then ends the run within 30 s
    # instead of up to five minutes, and (b) the per-room cycle does not run at all
    # during the summer shut-off, which the drying run is deliberately exempt from.
    # -----------------------------------------------------------------------

    @staticmethod
    def _hour_in_window(hour, start, end):
        """True when `hour` falls inside [start, end).

        A window that crosses midnight (start > end) needs `hour >= start or
        hour < end`. The obvious `start <= hour < end` is FALSE for every hour of
        such a window, so setting 22 -> 6 would silently CLOSE the run rather than
        widen it, with nothing logged and nothing to see.
        """
        if start == end:
            return False
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _en_suite_drying_enabled(self):
        return as_bool(self.pluginPrefs.get("enSuiteDryingEnabled", True), True)

    def _en_suite_drying_window(self):
        """(start_hour, end_hour) for the drying run, guarded against junk prefs."""
        start = _safe_int(self.pluginPrefs.get("enSuiteDryingStartHour"), EN_SUITE_DRYING_START_HOUR)
        end   = _safe_int(self.pluginPrefs.get("enSuiteDryingEndHour"),   EN_SUITE_DRYING_END_HOUR)
        if start is None or not 0 <= start <= 23:
            start = EN_SUITE_DRYING_START_HOUR
        if end is None or not 0 <= end <= 23:
            end = EN_SUITE_DRYING_END_HOUR
        return start, end

    def _en_suite_drying_temp(self):
        """The drying target, clamped to something it is sane to ask a radiator for."""
        target = _safe_float(self.pluginPrefs.get("enSuiteDryingTemp"), EN_SUITE_DRYING_TEMP)
        return max(RADIATORS_OFF_TEMP, min(target, 26.0))

    def _en_suite_drying_max_outdoor(self):
        """Only dry the room below this outdoor temperature. None means no limit.

        0 is the "no limit" token rather than a real threshold: nobody wants a drying
        run that fires only below freezing, and a blank or junk pref must not silently
        become one.
        """
        raw = _safe_float(self.pluginPrefs.get("enSuiteDryingMaxOutdoor"),
                          EN_SUITE_DRYING_MAX_OUTDOOR)
        if raw is None or raw <= 0:
            return None
        return min(raw, 30.0)

    def _en_suite_drying_room_limit(self):
        """Start a run when the room is colder than this. None means leave the room
        temperature out of it, which is the rule as it was before 1.17.0."""
        raw = _safe_float(self.pluginPrefs.get("enSuiteDryingRoomBelow"),
                          EN_SUITE_DRYING_ROOM_BELOW)
        if raw is None or raw <= 0:
            return None
        return min(raw, 26.0)

    def _say_no_run_once(self, today, text):
        """One line a day saying why no run has started. Saved, so a restart does not
        repeat it."""
        if self.store.get("en_suite_drying_warm_date") == today:
            return
        self.store["en_suite_drying_warm_date"] = today
        self._save_state()
        _log(f"[EnSuiteDrying] No drying run so far today: {text}")

    def _en_suite_drying_start_reason(self, today):
        """Why a run may start now, in words for the log, or None when it may not.

        CliveS, 30-09-2026, after a 17 degC morning left the room at 17.8 with no run:
        use the temperature inside as well as outside, so it comes on when the room is
        cold and stays off when it is warm. In order:

          1. The room is already at the temperature the run would hold: no run. The
             radiator would not open anyway, and a "started" line would be untrue.
          2. The room is colder than its limit: run, whatever the weather. A cold room
             is its own evidence, so this needs no outdoor reading.
          3. Otherwise the outdoor rule decides, as before.

        With no room reading worth trusting, only step 3 applies.
        """
        target     = self._en_suite_drying_temp()
        room_limit = self._en_suite_drying_room_limit()
        room       = self._en_suite_room_temp()[0] if room_limit is not None else None
        if room is not None and room >= target:
            self._say_no_run_once(
                today, f"the En Suite is already at {room:.1f}degC, and a run would "
                       f"only hold it at {target:.0f}degC.")
            return None
        if room is not None and room < room_limit:
            return "the room is cold"
        if self._en_suite_drying_max_outdoor() is None:
            return "the morning schedule"
        if self._en_suite_drying_cold_enough(today, room, room_limit):
            return "it is cold outside"
        return None

    def _en_suite_drying_cold_enough(self, today, room=None, room_limit=None):
        """Is it cold enough outside to be worth heating the room dry?

        CliveS, 15-09-2026, after watching a run heat the room for three and a half
        hours on a 16.9 degC morning: only turn the radiator on "when the outside temp
        goes below 12c".

        NO READING MEANS NO RUN, and that is deliberately the OPPOSITE of the
        warm-morning skip twenty lines down, which proceeds when the temperature is
        unknown. The two differ because the rules differ in kind: that one CANCELS a
        schedule when it is definitely warm, so the schedule is the default; this one
        permits a run ONLY when it is definitely cold, so evidence is the precondition.
        Running without a reading would defeat the whole point of the gate.

        A feature that silently stops is worse than one that misbehaves loudly, so a
        skip for want of a reading is logged as a WARNING once a day — enough for
        Log_Error_Watch to record it and for the status menu to show it, without a line
        every thirty seconds.
        """
        limit = self._en_suite_drying_max_outdoor()
        if limit is None:
            return True

        outdoor = self._en_suite_drying_outdoor_temp()
        if outdoor is None:
            if self.store.get("en_suite_drying_no_outdoor_date") != today:
                self.store["en_suite_drying_no_outdoor_date"] = today
                self._save_state()
                _log("[EnSuiteDrying] No outdoor temperature to hand, so the run is "
                     f"held: it only starts below {limit:.0f}degC and that cannot be "
                     "confirmed.", level="WARNING")
            return False

        if outdoor >= limit:
            # Said once a day (1.16.1): a skip for mild weather used to write nothing,
            # so a morning with no run had no line anywhere to explain it.
            _, end = self._en_suite_drying_window()
            if room is None or room_limit is None:
                self._say_no_run_once(
                    today, f"it is {outdoor:.1f}degC outside and a run only starts below "
                           f"{limit:.0f}degC. One will still start if it gets colder "
                           f"before {end}:00.")
            else:
                self._say_no_run_once(
                    today, f"the En Suite is at {room:.1f}degC and it is {outdoor:.1f}degC "
                           f"outside. A run starts when the room is below "
                           f"{room_limit:.0f}degC or it is below {limit:.0f}degC outside, "
                           f"and one will still start if either happens before {end}:00.")
            return False
        return True

    def _en_suite_drying_outdoor_temp(self):
        """A MEASURED outdoor temperature for the drying run's cold gate, or None.

        Never the configured fallback temperature. get_outdoor_temp() returns that
        fallback (6 degC to start with) when there is no reading, and 6 is below every
        limit on offer, so a house with no reading ran every morning whatever the
        weather - the opposite of what the setting promises.

        The summer shut-off skips the heating cycle, and with it the OpenWeatherMap
        refresh, so a house without an Ecowitt sensor had no fresh reading all
        summer. When there is no reading this asks the weather module to refresh, at
        most once every five minutes: it answers from its 15-minute cache when it can,
        so this costs no more calls than the heating season does.
        """
        if not self.weather:
            return None
        outdoor = self.weather.get_measured_outdoor_temp()
        if outdoor is not None:
            return outdoor
        now_ts = time.time()
        if now_ts - self.store.get("en_suite_drying_weather_tried", 0.0) < 300:
            return None
        self.store["en_suite_drying_weather_tried"] = now_ts
        try:
            self.weather.update()
        except Exception as e:
            _log(f"[EnSuiteDrying] Weather refresh raised {type(e).__name__}: {e}",
                 level="WARNING")
            return None
        return self.weather.get_measured_outdoor_temp()

    def _away_mode_on(self):
        """Read the Away variable now. The heating cycle's copy in self.store is not
        refreshed during the summer shut-off, which is when the drying run runs."""
        return str(get_variable_value(VAR_HOME_AWAY_ID, "false")).strip().lower() == "true"

    def _en_suite_humidity(self):
        """The En Suite humidity, or None when no reading is worth trusting."""
        return self._en_suite_sensor_reading("humidity", EN_SUITE_HUMIDITY_VALID_RANGE)

    def _en_suite_room_temp(self):
        """(temperature, where it came from), or (None, None) when there is no reading
        worth trusting.

        The room sensor first, because it reads the air in the room. When it has
        nothing fresh to say, the radiator valve's own reading, which sits about half
        a degree lower at rest (measured 13 to 30-09-2026) and so leans towards
        starting a run. A valve RAMSES ESP has not heard for ZONE_STALE_MINUTES, or
        whose last contact cannot be read, does not count: an old reading is not
        evidence that the room is cold now.
        """
        value = self._en_suite_sensor_reading("temperature", EN_SUITE_ROOM_TEMP_VALID_RANGE)
        if value is not None:
            return value, "sensor"
        try:
            dev = indigo.devices[DEV_EN_SUITE_ID]
            if not dev.enabled:
                return None, None
            age = heating_logic.zone_reading_age_minutes(dev)
            if age is None or age > heating_logic.ZONE_STALE_MINUTES:
                return None, None
            value = float(dev.states.get("temperatureInput1"))
        except Exception:
            return None, None
        low, high = EN_SUITE_ROOM_TEMP_VALID_RANGE
        return (value, "valve") if low <= value <= high else (None, None)

    def _en_suite_sensor_reading(self, state, valid_range):
        """One state of the En Suite room sensor as a float, or None.

        Humidity only describes what a run achieved; the temperature helps decide
        whether one starts (1.17.0), and a missing one falls back to the valve. None is
        returned - never a number - when the device is missing, disabled, its owning
        plugin is stopped, zigbee2mqtt reports it offline, its last contact is older
        than EN_SUITE_HUMIDITY_MAX_AGE_MINS, or the value sits outside
        valid_range. A zigbee sensor holds its last value for ever
        once it drops off the mesh, and a state that has never been written reads
        0.0 - this device logged exactly that four seconds before its first real
        report on 12-09-2026 - so neither an absent nor a stale reading may pass
        itself off as dry air.
        """
        raw    = self.pluginPrefs.get("enSuiteHumidityDeviceId", "")
        dev_id = _safe_int(raw, None) if str(raw).strip() else None
        if dev_id is None:
            return None
        try:
            dev = indigo.devices[dev_id]
        except Exception:
            return None
        if not dev.enabled:
            return None
        try:
            owner = indigo.server.getPlugin(dev.pluginId)
            if owner.isInstalled() and not owner.isRunning():
                return None
        except Exception:
            pass
        if str(dev.states.get("availability", "online")).strip().lower() == "offline":
            return None
        last = dev.lastSuccessfulComm
        if last is None:
            return None
        try:
            age_mins = (datetime.now() - last).total_seconds() / 60.0
        except TypeError:
            return None
        if age_mins > EN_SUITE_HUMIDITY_MAX_AGE_MINS:
            return None
        try:
            value = float(dev.states.get(state))
        except (TypeError, ValueError):
            return None
        low, high = valid_range
        return value if low <= value <= high else None

    def _warn_window_once(self, message):
        """Log a window-sensor problem once, and again only when it changes.

        The run is checked every 30 s, so an unlatched warning would put roughly 600
        identical lines in the log across a single five-hour run.
        """
        if message is None:
            self.store["en_suite_window_warned"] = None
            return
        if self.store.get("en_suite_window_warned") == message:
            return
        self.store["en_suite_window_warned"] = message
        _log(f"[EnSuiteDrying] The drying run is held off because {message}.", level="WARNING")

    def _en_suite_window_is_shut(self):
        """True only when the window contact positively reports SHUT.

        Deliberately NOT heating_logic._contact_is_open, which answers "closed" on
        any error because that is the safer side for ordinary heating. It is the
        wrong side here: an unreadable sensor would leave the radiator at the drying
        temperature into an open window for five hours. Heating the garden is the
        expensive error and a damp towel is the cheap one, so a doubtful read stops
        the run - and warns, because a guard that silently switches a feature off is
        worse than one that fails loudly.
        """
        try:
            dev = indigo.devices[DEV_EN_SUITE_WINDOW_ID]
        except Exception:
            self._warn_window_once("its window sensor is missing from Indigo")
            return False
        if not dev.enabled:
            self._warn_window_once("its window sensor is disabled")
            return False
        try:
            owner = indigo.server.getPlugin(dev.pluginId)
            if owner.isInstalled() and not owner.isRunning():
                self._warn_window_once("the plugin that owns its window sensor is stopped")
                return False
        except Exception:
            pass
        if str(dev.states.get("availability", "online")).strip().lower() == "offline":
            self._warn_window_once("zigbee2mqtt reports its window sensor offline")
            return False
        contact = dev.states.get("contact")
        if contact is None:
            self._warn_window_once("its window sensor has never said whether it is open")
            return False
        self._warn_window_once(None)
        # zigbee2mqtt reports contact False for an OPEN window.
        return str(contact).strip().lower() not in ("false", "0", "open")

    @staticmethod
    def _drying_points(n):
        """"1 point" or "N points" - a bare {n:.0f} says "1 points" at 0.6."""
        return "1 point" if round(abs(n)) == 1 else f"{abs(n):.0f} points"

    @classmethod
    def _drying_humidity_sentence(cls, before, after):
        """One plain-English sentence about what the run did to the humidity."""
        if before is None and after is None:
            return "There was no humidity reading at either end, so there is nothing to compare."
        if before is None:
            return (f"The room is at {after:.0f}% humidity now, but there was no reading "
                    f"when the run began.")
        if after is None:
            return f"It began at {before:.0f}% humidity and there is no reading now."
        change = before - after
        if round(change) == 0:
            return f"Humidity held at about {after:.0f}%, so the run made no measurable difference."
        if change > 0:
            return (f"Humidity fell from {before:.0f}% to {after:.0f}%, so the room dried out "
                    f"by {cls._drying_points(change)}.")
        return (f"Humidity rose from {before:.0f}% to {after:.0f}%, so the room got damper "
                f"by {cls._drying_points(change)}.")

    def _start_en_suite_drying(self, reason="the morning schedule", manual_minutes=None):
        """Begin a drying run and push the setpoint out on the next tick."""
        if self.store.get("en_suite_drying_active"):
            return
        humidity = self._en_suite_humidity()
        target   = self._en_suite_drying_temp()
        _, end   = self._en_suite_drying_window()
        self.store["en_suite_drying_active"]         = True
        self.store["en_suite_drying_started"]        = datetime.now().isoformat(timespec="seconds")
        self.store["en_suite_drying_start_humidity"] = humidity
        self.store["en_suite_drying_temp"]           = target
        self.store["en_suite_drying_manual_expiry"]  = (
            _now_aware() + timedelta(minutes=manual_minutes) if manual_minutes else None
        )
        if manual_minutes:
            until = f"for the next {manual_minutes} minutes"
        else:
            until = f"until {end}:00"
        damp = (f"The room is at {humidity:.0f}% humidity."
                if humidity is not None else "There is no humidity reading to hand.")
        # The outdoor reading that let this run start, recorded so the threshold can be
        # judged later from real mornings rather than from memory.
        outdoor = self.weather.get_measured_outdoor_temp() if self.weather else None
        if outdoor is not None:
            damp += f" It is {outdoor:.1f}degC outside."
        room = self._en_suite_room_temp()[0]
        if room is not None:
            damp += f" The room itself is at {room:.1f}degC."
        _log(f"[EnSuiteDrying] Started ({reason}) - holding the En Suite radiator at "
             f"{target:.0f}degC {until}, or until the window is opened. {damp}")
        self._save_state()
        self._fire_event("enSuiteDryingStarted")
        # Send the setpoint now rather than waiting up to a full cycle for it.
        self._request_cycle()

    def _stop_en_suite_drying(self, reason, cancel_for_today=False):
        """End a drying run and let the radiator return to its normal setpoint."""
        if not self.store.get("en_suite_drying_active"):
            return
        before = self.store.get("en_suite_drying_start_humidity")
        after  = self._en_suite_humidity()
        self.store["en_suite_drying_active"]         = False
        self.store["en_suite_drying_started"]        = None
        self.store["en_suite_drying_start_humidity"] = None
        self.store["en_suite_drying_manual_expiry"]  = None
        if cancel_for_today:
            self.store["en_suite_drying_cancelled_date"] = datetime.now().strftime("%Y-%m-%d")
        _log(f"[EnSuiteDrying] Finished ({reason}). "
             f"{self._drying_humidity_sentence(before, after)}")
        self._save_state()
        self._fire_event("enSuiteDryingEnded")
        # Return the radiator to its normal setpoint now, not at the next cycle.
        self._request_cycle()

    def _check_en_suite_drying(self):
        """The ONE owner of the drying run's start and stop decision."""
        active = self.store.get("en_suite_drying_active", False)

        if not self._en_suite_drying_enabled():
            if active:
                self._stop_en_suite_drying("the drying run was switched off in the settings")
            return

        now        = datetime.now()
        today      = now.strftime("%Y-%m-%d")
        start, end = self._en_suite_drying_window()
        in_window  = self._hour_in_window(now.hour, start, end)

        # A manual test run ignores the clock entirely and ends on its own timer, so
        # a forgotten one cannot hold the radiator warm all day.
        manual_expiry = self.store.get("en_suite_drying_manual_expiry")
        if active and manual_expiry:
            # Offset-aware, like the boost and force-on timers: a 30-minute test begun
            # in the repeated hour of 25 October must end 30 real minutes later, not 90.
            if _now_aware() >= _as_aware(manual_expiry):
                self._stop_en_suite_drying("the test run reached its time limit")
            elif not self._en_suite_window_is_shut():
                self._stop_en_suite_drying("the window was opened")
            return

        # THE HEATING SEASON OWNS THIS ROOM. From the day normal heating returns, the
        # hardcoded 06:00 morning schedule runs the En Suite, and the drying rule sits
        # ABOVE the morning rule in en_suite_special_rules and returns first — so an
        # active run would hold the room at the drying temperature and the morning
        # setpoint would never be reached. The drying run exists to dry the room while
        # nothing else is heating it, so it stands down.
        #
        # Keyed on the summer shut-off, NOT on a date. That flag IS "the morning
        # schedule is not running": the morning check returns immediately while the
        # lockout is in force and runs as soon as it lifts, so the two can never
        # disagree. It also follows the configured summer window rather than a literal
        # 1 October, so changing those dates moves this with them, and a 24h force-on —
        # which wakes the normal cycle mid-summer — stands the drying run down for its
        # duration too.
        #
        # A hand-fired TEST run is deliberate and still works: it is handled by the
        # manual branch above, which has already returned by here.
        if not self._summer_lockout_active():
            if active:
                self._stop_en_suite_drying(
                    "normal heating has resumed, so the morning schedule owns the room")
            return

        # AWAY MODE WINS: an empty house has no wet towels. Read from the variable on
        # every tick, because the cycle that normally reads the modes is skipped for
        # the whole summer shut-off. Not a cancellation for the day, so a household
        # that comes home at 7am still gets its run.
        if self._away_mode_on():
            if active:
                self._stop_en_suite_drying("away mode was switched on")
            return

        if active:
            if not self._en_suite_window_is_shut():
                self._stop_en_suite_drying("the window was opened", cancel_for_today=True)
            elif not in_window:
                self._stop_en_suite_drying(f"the {end}:00 finish was reached")
            return

        if not in_window:
            # Tidy yesterday's cancellation away so the log and the state file agree.
            if self.store.get("en_suite_drying_cancelled_date") not in (None, today):
                self.store["en_suite_drying_cancelled_date"] = None
                self._save_state()
            return

        if self.store.get("en_suite_drying_cancelled_date") == today:
            return
        # Gates the START only. A run already going is left to finish at its own hour
        # or on an opened window: stopping it because the sun came up would flap the
        # valve on a warming morning, and the room still needs drying. The flip side
        # is that a morning which only drops below the limit at 07:00 starts then —
        # this is re-asked every tick, not once at 05:00.
        reason = self._en_suite_drying_start_reason(today)
        if reason is None:
            return
        if self._en_suite_window_is_shut():
            self._start_en_suite_drying(reason)

    def _en_suite_overheat_target(self):
        """The temperature the En Suite's overheat check should judge the room against.

        None means "use the schedule". An elevated run needs the baseline raised to
        match it, or the room is measured against its 18-20 degC schedule and a
        perfectly ordinary 19.6 degC reads as overheating - which closes the valve on
        the very run that opened it. Drying wins over the morning schedule because it
        is the higher-priority rule in en_suite_special_rules, and the baseline has to
        agree with whichever target is actually being asked for.
        """
        if self.store.get("en_suite_drying_active"):
            return self._en_suite_drying_temp()
        if self.store.get("en_suite_morning_active"):
            return EN_SUITE_MORNING_TEMP
        return None

    def _log_en_suite_drying_status(self):
        """Log the drying run's settings and current state (menu / on-demand)."""
        start, end = self._en_suite_drying_window()
        humidity   = self._en_suite_humidity()
        _log("=== En Suite Drying Run ===")
        _log(f"  Enabled:      {self._en_suite_drying_enabled()}")
        # A setting whose behaviour has a seasonal gate is a trap unless the gate is
        # on screen beside it — this is the line that says why nothing ran in January.
        if self._summer_lockout_active():
            _log(f"  Season:       summer shut-off, so the drying run may start "
                 f"(normal heating returns {self._summer_on_date_str()})")
        else:
            _log("  Season:       normal heating, so the 06:00 morning schedule owns "
                 "the room and the drying run stands down")
        if self._away_mode_on():
            _log("  Away mode:    on, so no run starts until it is switched off")
        _log(f"  Window:       {start}:00 to {end}:00, radiator only, "
             f"target {self._en_suite_drying_temp():.0f}degC")
        limit   = self._en_suite_drying_max_outdoor()
        outdoor = self.weather.get_measured_outdoor_temp() if self.weather else None
        now_out = f"{outdoor:.1f}degC" if outdoor is not None else "no reading"
        if limit is None:
            _log(f"  Outdoor:      no limit set, so the weather cannot stop a run "
                 f"(it is {now_out} now)")
        else:
            verdict = ("cold enough" if outdoor is not None and outdoor < limit
                       else "too mild" if outdoor is not None
                       else "unknown, so a run is held")
            _log(f"  Outdoor:      starts below {limit:.0f}degC, now {now_out} "
                 f"({verdict})")
        room_limit   = self._en_suite_drying_room_limit()
        room, source = self._en_suite_room_temp()
        now_room     = (f"{room:.1f}degC on the {'room sensor' if source == 'sensor' else 'radiator valve'}"
                        if room is not None else "no reading worth trusting")
        if room_limit is None:
            _log(f"  Room:         left out of the decision (it is {now_room} now)")
        else:
            target  = self._en_suite_drying_temp()
            verdict = ("no reading, so only the outdoor rule applies" if room is None
                       else "already warm, so no run starts" if room >= target
                       else "cold, so a run may start" if room < room_limit
                       else "not cold, so the outdoor rule decides")
            _log(f"  Room:         starts below {room_limit:.0f}degC, now {now_room} ({verdict})")
        _log(f"  Running now:  {self.store.get('en_suite_drying_active', False)}")
        if self.store.get("en_suite_drying_started"):
            _log(f"  Started at:   {self.store['en_suite_drying_started']}")
        _log(f"  Window shut:  {self._en_suite_window_is_shut()}")
        _log("  Humidity:     " + (f"{humidity:.1f}%" if humidity is not None
                                   else "no reading worth trusting"))
        _log(f"  Cancelled:    {self.store.get('en_suite_drying_cancelled_date') or 'not today'}")

    # -----------------------------------------------------------------------
    # En Suite morning schedule
    # -----------------------------------------------------------------------

    def _check_en_suite_morning(self):
        """
        Auto-start En Suite morning schedule at 06:00 and auto-cancel at 10:00.
        Window-open cancellation is handled inside en_suite_special_rules().

        The plugin owns the floor heating switch completely:
          - Turned ON here at 6am start (so Indigo schedules for this are redundant)
          - Turned OFF here at 10am cancel (so Indigo schedules for this are redundant)
          - Also turned OFF inside process_room_temperature() when window opens

        1.31.0: the floor alone starts earlier, at heating_logic.floor_start_hour()
        when that setting is earlier than 6 (it is 6 unless changed, so by default
        there is no early start). The radiator's morning always starts at 6am. store["en_suite_floor_early"] records
        that the floor was switched on ahead of the morning, so it is switched off
        again if the morning then does not start (away, a cancelled day) or the
        plugin was not running at 6am.

        Cheap-out fast paths so the check is essentially free outside the
        morning window — _tick() runs this every POLL_SLEEP_SECS.
        """
        # Summer shut-off in force (and not overridden) — never start the
        # morning floor-heat boost; the lockout owns the En Suite.
        if self._summer_lockout_active():
            return

        hour  = datetime.now().hour

        # A morning still active outside 06:00-09:59 has run past its end, whatever
        # hour this is. Checked first: the plugin may not have been running during the
        # 10:00 hour (a restart, a sleeping Mac), and the room cycle's own fallback is
        # skipped when the En Suite zone is quiet, which left the floor switch on.
        if self.store["en_suite_morning_active"] and not (6 <= hour < 10):
            self.store["en_suite_morning_active"]           = False
            self.store["en_suite_morning_cancelled_reason"] = "10am_expired"
            _log("[EnSuiteMorning] 10am — reverting to normal schedule")
            self._en_suite_floor_off()
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")

        # A floor switched on early and still marked so outside the early start to
        # 10:00 was left behind (the plugin was not running at 6am). Off, unless a
        # morning is running, which owns the floor.
        floor_start = heating_logic.floor_start_hour()
        if self.store.get("en_suite_floor_early") and not (floor_start <= hour < 10):
            self.store["en_suite_floor_early"] = False
            self._en_suite_floor_off("early floor heating ended")
            self._save_state()

        # Outside the early start to 10:00, and 00:00 (midnight reset), the rest of
        # the function is a no-op — return early to avoid pointless work.
        in_morning_window = min(floor_start, 6) <= hour < 10
        is_midnight       = hour == 0
        if not (in_morning_window or is_midnight):
            return

        today = datetime.now().strftime("%Y-%m-%d")

        # Away mode: an empty house needs no warm floor. Stop a running morning and
        # do not start one. Not a cancel-for-today, so a return home before 10:00
        # still gets the rest of the morning.
        away = self._away_mode_on()
        if away and self.store["en_suite_morning_active"]:
            self.store["en_suite_morning_active"]           = False
            self.store["en_suite_morning_cancelled_reason"] = "away"
            _log("[EnSuiteMorning] Away mode is on - morning schedule stopped")
            self._en_suite_floor_off()
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")
        if away and self.store.get("en_suite_floor_early"):
            self.store["en_suite_floor_early"] = False
            _log("[EnSuiteMorning] Away mode is on - early floor heating stopped")
            self._en_suite_floor_off("away")
            self._save_state()

        # Early floor start (1.31.0): from the floor's start hour until 6am the floor
        # heating alone is on. Not while away, and not while the window is open - it
        # starts on the first tick after the window shuts.
        if (floor_start <= hour < 6
                and not away
                and not self.store.get("en_suite_floor_early")
                and not _contact_is_open(DEV_EN_SUITE_WINDOW_ID)):
            self.store["en_suite_floor_early"] = True
            _log(f"[EnSuiteMorning] {_hour_words(hour)} — floor heating on early, ahead of "
                 f"the 6am morning schedule")
            try:
                heating_logic.floor_heat_on()
            except Exception as e:
                _log(f"[EnSuiteMorning] Floor heat on error: {e}", level="ERROR")
            self._save_state()

        # Auto-start: 06:00-09:59, not already active, not cancelled by window today.
        # Not while the window is open (1.18.1): the window interlock would switch the
        # floor straight back off. It starts on the first tick after the window shuts.
        cancelled_today = self.store.get("en_suite_morning_cancelled_date") == today
        if (6 <= hour < 10
                and not away
                and not self.store["en_suite_morning_active"]
                and not cancelled_today
                and not _contact_is_open(DEV_EN_SUITE_WINDOW_ID)):

            # Every day, whatever the weather (1.20.0, CliveS: "I would like the
            # EnSuite to be 20 each day for the morning shower"). The warm-morning
            # skip at 10 degC outside is gone.
            self.store["en_suite_morning_active"]           = True
            self.store["en_suite_morning_cancelled_reason"] = None
            _log(f"[EnSuiteMorning] 6am — starting {EN_SUITE_MORNING_TEMP:.0f}degC morning schedule")
            # Floor heating on through its thermostat (1.21.0); powers it first if the
            # switch is off, and the heating cycle then sets it once it has started.
            try:
                heating_logic.floor_heat_on()
            except Exception as e:
                _log(f"[EnSuiteMorning] Floor heat on error: {e}", level="ERROR")
            self._save_state()
            self._fire_event("enSuiteMorningStarted")

        # 6am or later: the early start is over. A morning that started keeps the
        # floor; one that did not (cancelled today, window open, away) gives it up.
        if self.store.get("en_suite_floor_early") and hour >= 6:
            self.store["en_suite_floor_early"] = False
            if not self.store["en_suite_morning_active"]:
                self._en_suite_floor_off("the morning schedule did not start")
            self._save_state()

        # Reset cancelled_date at midnight so tomorrow auto-starts again.
        # Must persist to disk — otherwise a plugin restart before the next
        # _save_state() call would restore the cancelled_date and silently
        # block tomorrow's auto-start.
        if hour == 0 and self.store.get("en_suite_morning_cancelled_date") not in (None, today):
            self.store["en_suite_morning_cancelled_date"] = None
            self._save_state()

    def _check_en_suite_window_interlock(self):
        """An open En Suite window switches the floor heating off and ends a running
        morning schedule for the day. Runs on every 30-second tick (1.18.1).

        It used to happen only inside the radiator's heating cycle, after that cycle's
        early returns - a radiator held by hand, a missing temperature or a stale one -
        so on any of those the floor heated an open window until 10:00. The radiator is
        left alone here: a hand-set radiator stays as it was set."""
        if not _contact_is_open(DEV_EN_SUITE_WINDOW_ID):
            return
        if self.store.get("en_suite_morning_active"):
            self.store["en_suite_morning_active"]           = False
            self.store["en_suite_morning_cancelled_date"]   = datetime.now().strftime("%Y-%m-%d")
            self.store["en_suite_morning_cancelled_reason"] = "window_open"
            _log("[EnSuiteMorning] Window opened - morning schedule cancelled for today")
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")
        try:
            indigo.devices[DEV_EN_SUITE_FLOOR_THERMOSTAT_ID]
        except Exception:
            if not getattr(self, "_floor_missing_warned", False):
                self._floor_missing_warned = True
                _log("[EnSuiteMorning] The En Suite floor heating thermostat is missing from "
                     "Indigo, so an open window cannot switch the floor off", level="WARNING")
            return
        self._floor_missing_warned = False
        heating_logic.floor_heat_off("window open")

    def _apply_floor_settings(self, prefs):
        """Hand the two floor settings to heating_logic; blank or wrong gives the
        defaults (14 degrees from 6am, with the morning schedule)."""
        heating_logic.set_floor_heat_temp(prefs.get(
            "enSuiteFloorTemp", heating_logic.FLOOR_HEAT_ON_TEMP))
        heating_logic.set_floor_start_hour(prefs.get(
            "enSuiteFloorStartHour", heating_logic.EN_SUITE_FLOOR_START_HOUR))

    def _en_suite_floor_off(self, reason="morning schedule ended"):
        """Turn the En Suite floor heating off, the one way every path does it -
        through its thermostat since 1.21.0; the power switch is left on."""
        try:
            heating_logic.floor_heat_off(reason)
        except Exception as e:
            _log(f"[EnSuiteMorning] Floor heat off error: {e}", level="ERROR")

    def _restore_en_suite_morning(self, saved_active):
        """Bring back a morning schedule saved as running.

        Still inside 06:00-09:59 (and no summer shut-off): carry on, and put the
        floor heating back on. Otherwise the morning ended while the plugin was
        stopped, so nothing was there at 10:00 to switch the floor heating off -
        before 1.12.0 it then stayed on until 10:00 the next day. Switch it off now.
        """
        if not saved_active:
            return
        if 6 <= datetime.now().hour < 10 and not self._summer_lockout_active():
            self.store["en_suite_morning_active"] = True
            _log("[EnSuiteMorning] Restored from state — still within morning window")
            try:
                heating_logic.floor_heat_on()
            except Exception as e:
                _log(f"[EnSuiteMorning] Could not re-assert floor heat: {e}", level="WARNING")
            return
        _log("[EnSuiteMorning] The morning schedule ended while the plugin was stopped")
        self._en_suite_floor_off()

    def _note_en_suite_morning_cancelled(self, was_active):
        """Fire En Suite Morning Cancelled when the room's own rule ended the
        morning schedule during this cycle.

        Opening the window is noticed inside en_suite_special_rules, which runs in
        the heating cycle and cannot reach Indigo's triggers. Without this the
        trigger fired for the 10am finish and the warm-morning skip, but never for
        the window, although the event has always promised it. The cancellation is
        saved too, so a restart later that morning does not start the schedule again.
        """
        if was_active and not self.store.get("en_suite_morning_active", False):
            reason = self.store.get("en_suite_morning_cancelled_reason")
            if reason == "window_open":
                _log("[EnSuiteMorning] Window opened - morning schedule cancelled for today")
            elif reason == "10am_expired":
                # The cycle crossed 10:00 before the 30-second check did, and the
                # check only switches the floor off for a morning still marked active.
                _log("[EnSuiteMorning] 10am — reverting to normal schedule")
                self._en_suite_floor_off()
            self._save_state()
            self._fire_event("enSuiteMorningCancelled")

    # -----------------------------------------------------------------------
    # Device state helpers
    # -----------------------------------------------------------------------

    def _set_device_initial_state(self, dev):
        if dev.deviceTypeId == "heatingController":
            dev.updateStateOnServer("activeMode", value="Starting")
            dev.updateStateImageOnServer(indigo.kStateImageSel.SensorOff)

    def _update_controller_device(self, outdoor_temp, temp_offset):
        """Push current status into heatingController device states."""
        dev = self._find_device("heatingController")
        if not dev:
            return

        # Determine active mode display string (priority order)
        if self.store.get("summer_force_active"):
            mode = "Forced On (summer)"
        elif self._summer_lockout_active():
            mode = "Summer Off"
        elif self.store["is_away"]:
            mode = "Away"
        elif self.store["is_both_out"]:
            mode = "Both-Out"
        elif self.store["timed_boost_active"]:
            hrs  = self.store.get("timed_boost_hours", 1)
            mode = f"Timed Boost {hrs}h"
        elif self.store["is_boost"]:
            mode = "Boost"
        elif self.store["en_suite_morning_active"]:
            mode = "En Suite Morning"
        else:
            mode = "Schedule"

        overheating = self.overheat.get_overheating_rooms() if self.overheat else []
        overheat_str = ", ".join(overheating) if overheating else "None"

        expiry_str = ""
        if self.store["timed_boost_active"] and self.store.get("timed_boost_expiry"):
            expiry_str = _local_clock(self.store["timed_boost_expiry"])

        now_str = datetime.now().strftime("%d %b %Y %H:%M:%S")

        dev.updateStatesOnServer([
            {"key": "activeMode",          "value": mode},
            {"key": "outdoorTempC",        "value": f"{outdoor_temp:.1f}" if outdoor_temp is not None else "N/A"},
            {"key": "tempOffset",          "value": f"{temp_offset:.1f}"},
            {"key": "isAway",              "value": str(self.store["is_away"])},
            {"key": "isBothOut",           "value": str(self.store["is_both_out"])},
            {"key": "isBoost",             "value": str(self.store["is_boost"])},
            {"key": "timedBoostActive",    "value": str(self.store["timed_boost_active"])},
            {"key": "timedBoostExpiry",    "value": expiry_str},
            {"key": "enSuiteMorningActive","value": str(self.store["en_suite_morning_active"])},
            {"key": "summerStatus",        "value": self._summer_status_str()},
            {"key": "overheatRooms",       "value": overheat_str},
            {"key": "lastCycleTime",       "value": now_str},
            {"key": "lastUpdate",          "value": now_str},
        ])

        img = (indigo.kStateImageSel.SensorTripped
               if overheating
               else indigo.kStateImageSel.SensorOn)
        dev.updateStateImageOnServer(img)

    def _find_device(self, type_id):
        """Return the first enabled device of the given typeId, or None."""
        for dev in indigo.devices.iter("self"):
            if dev.deviceTypeId == type_id and dev.enabled:
                return dev
        return None

    # -----------------------------------------------------------------------
    # Mode variable reading
    # -----------------------------------------------------------------------

    def _note_boost_variable(self, was_boost):
        """Remember when the Boost variable went to yes, so a setting made by hand before
        then is replaced by the boost and one made after it is left alone (1.32.0). On the
        first read after a start the moment saved in plugin_state.json is kept; with none
        saved it stays unknown, and then a hand setting is left to stand."""
        first = not self.store.get("boost_var_read")
        self.store["boost_var_read"] = True
        before = self.store.get("boost_started")
        if not self.store["is_boost"]:
            self.store["boost_started"] = None
        elif not first and not was_boost:
            self.store["boost_started"] = time.time()
        if self.store.get("boost_started") != before:
            self._save_state()

    def _read_mode_variables(self):
        """Read current mode flags from Indigo variables into self.store."""
        self.store["is_away"]     = get_variable_value(VAR_HOME_AWAY_ID,  "false").lower() == "true"
        was_boost = bool(self.store.get("is_boost"))
        self.store["is_boost"]    = get_variable_value(VAR_BOOST_ID,      "no").lower()    == "yes"
        self._note_boost_variable(was_boost)
        self.store["is_both_out"] = get_variable_value(VAR_BOTH_OUT_ID,   "no").lower()    == "yes"
        self.store["is_guest_2"]  = get_variable_value(VAR_GUEST_2_ID,    "false").lower() == "true"
        self.store["is_guest_3"]  = get_variable_value(VAR_GUEST_3_ID,    "false").lower() == "true"

    # -----------------------------------------------------------------------
    # Temperature records
    # -----------------------------------------------------------------------

    def _update_temp_records(self, current_temp):
        """Update all-time outdoor temperature high/low Indigo variables.

        Defaults are inverted so the FIRST reading on a fresh install always
        sets both records: high default -999 (so any reading is higher),
        low default +999 (so any reading is lower).
        """
        if current_temp is None:
            return
        # An empty or non-numeric variable counts as "no record yet", so the first
        # reading fills it. float("") used to raise here and the method returned,
        # which left an empty record variable empty for ever.
        av_high = _safe_float(get_variable_value(VAR_AV_OUT_TEMP_HI_ID, "-999"), -999.0)
        av_low  = _safe_float(get_variable_value(VAR_AV_OUT_TEMP_LO_ID,  "999"),  999.0)

        ts = datetime.now().strftime("%A %d %b %Y %H:%M:%S")
        if current_temp <= av_low:
            update_variable(VAR_AV_OUT_TEMP_LO_ID,      current_temp)
            update_variable(VAR_AV_OUT_TEMP_LO_TIME_ID, ts)
        if current_temp >= av_high:
            update_variable(VAR_AV_OUT_TEMP_HI_ID,      current_temp)
            update_variable(VAR_AV_OUT_TEMP_HI_TIME_ID, ts)

    # -----------------------------------------------------------------------
    # Snow forecast helper
    # -----------------------------------------------------------------------

    def _get_snow_forecast(self):
        """Return snow forecast list, or [] if disabled / no snow expected."""
        if not self.weather:
            return []
        hours = _safe_int(self.pluginPrefs.get("snowForecastHours", "12"), 12)
        return self.weather.get_snow_forecast(hours)

    # -----------------------------------------------------------------------
    # Menu: force full log output
    # -----------------------------------------------------------------------

    def menuForceFullLog(self, valuesDict=None, typeId=None):
        """Immediately emit a full weather + status log, as if it were the top of the hour.

        Uses a throw-away buffer so the menu output never leaks into the next
        cycle's daily log file via _flush_log_buffers().
        """
        if self.weather:
            try:
                self.weather.update()
            except Exception as e:
                _log(f"[Weather] update() raised {type(e).__name__}: {e}", level="WARNING")
        outdoor_temp  = self.weather.get_outdoor_temp() if self.weather else None
        snow_forecast = self._get_snow_forecast()
        # Don't pollute the running cycle's snow_forecast cache from a menu click
        temp_offset   = calculate_temp_offset(outdoor_temp)
        if snow_forecast and as_bool(self.pluginPrefs.get("snowHeatingEnabled", True), True):
            temp_offset += _safe_float(self.pluginPrefs.get("snowHeatingBoost", "1.0"), 1.0)

        # Swap the log buffer for a throwaway one for the duration of this call.
        # Hold the cycle lock so a concurrent heating cycle can't observe the
        # throwaway buffer (menu lines leaking into the daily log) or have its own
        # buffer clobbered by the restore.
        with self._cycle_lock:
            saved_buf = self.store["log_buffer"]
            saved_snow = self.store.get("snow_forecast")
            self.store["log_buffer"]    = []
            self.store["snow_forecast"] = snow_forecast
            try:
                # to_event_log=True unconditionally: the user clicked a menu item
                # asking to SEE this, so it must appear whatever the quiet-by-default
                # logHourlyDumpToEventLog pref says. Throwing it only into the daily
                # file would make the menu item look broken.
                self._log_hourly_header(outdoor_temp, temp_offset, menu_mode=True,
                                        to_event_log=True)
            finally:
                self.store["log_buffer"]    = saved_buf
                self.store["snow_forecast"] = saved_snow

    # -----------------------------------------------------------------------
    # Hourly log header
    # -----------------------------------------------------------------------

    def _log_hourly_header(self, outdoor_temp, temp_offset, menu_mode=False,
                           to_event_log=None):
        """Log full weather header and mode status.

        menu_mode=True: omits the room-processing header lines — used by the
        'Show Full Weather Log' menu item which has no per-room table to
        precede.

        to_event_log: None (default) asks the logHourlyDumpToEventLog pref,
        which is quiet by default; True forces the echo for the on-demand menu
        item. Either way every line still reaches the per-cycle log buffer and
        so the plugin's own daily radiator_<date>.log, so the dump is never
        lost - only its copy in the shared estate event log is optional.

        Split into focused helpers (_b emits to the per-cycle log buffer, and
        to the Indigo event log when that is enabled):
          _log_weather_section  - Ecowitt + OWM + Solcast + snow + offset + suntimes
          _log_records_section  - all-time high/low
          _log_modes_section    - per-mode active/inactive + overheat status
        """
        echo = self._event_log_dump_enabled() if to_event_log is None else to_event_log

        def _b(msg, level="INFO"):
            # The daily file always keeps the time; the Event Log copy follows the
            # Toggle Timestamps switch, and self.logger has its own stamping filter.
            formatted = f"{log_stamp.now_stamp()} {msg}"
            # A fault must never be silenced by a verbosity pref: WARNING and
            # above always reach the event log, because Log_Error_Watch.py reads
            # the event log and nothing else. No line in this header is above
            # INFO today (the SNOW FORECAST line was demoted to INFO in 1.34.2,
            # at CliveS's request), so the guard is defensive: a fault line added
            # here later must still not go quiet when the dump pref is off, which
            # is the default. test_event_log_volume.py pins both halves.
            if echo or _to_level(level) >= logging.WARNING:
                indigo.server.log(log_stamp.stamp(msg), level=_to_level(level))
            else:
                self.logger.debug(msg)
            self.store["log_buffer"].append(formatted)

        _b("")
        _b(f"Todays Weather on {datetime.now().strftime('%A %d %B %Y at %H:%M:%S')}")
        _b("--------------------------------------------------")
        _b("")

        self._log_weather_section(_b, outdoor_temp, temp_offset)
        _b("")
        self._log_records_section(_b)
        _b("")
        self._log_modes_section(_b)

        if not menu_mode:
            _b("")
            _b("Processing room temperature updates...")
            _b("")
            _b("Room               Current   Schedule    New     Action")
            _b("=" * 80)

    def _log_weather_section(self, _b, outdoor_temp, temp_offset):
        """Emit weather lines: Ecowitt (active) + OWM (reference) + Solcast + snow + offset."""
        # Active outdoor temperature source
        using_ecowitt = bool(
            self.weather and not self.weather.bypass and self.weather.ecowitt_dev_id
        )
        if using_ecowitt and outdoor_temp is not None:
            _b(f"Ecowitt Temperature           {outdoor_temp:.1f}degC  (active source)")
        elif outdoor_temp is not None:
            _b(f"OWM Temperature               {outdoor_temp:.1f}degC  (active source)")

        # Ecowitt outdoor humidity (uses the CONFIGURED outdoor device, not a hardcoded ID)
        if using_ecowitt:
            try:
                out_dev = indigo.devices[self.weather.ecowitt_dev_id]
                out_hum = out_dev.states.get("humidity")
                if out_hum is not None:
                    _b(f"Ecowitt Humidity              {out_hum}%  (outdoor)")
            except Exception as exc:
                self.logger.debug(f"Ecowitt outdoor humidity lookup failed (dev_id={self.weather.ecowitt_dev_id}): {exc}")

        # Ecowitt indoor sensor — pressure + indoor temp/humidity (configurable ID).
        # Default None (matching the outdoor path + the empty XML default): a blank
        # field simply skips the indoor section rather than reading a device id that
        # only exists on the developer's install.
        indoor_id_raw = self.pluginPrefs.get("ecowittIndoorDeviceId", "")
        indoor_id     = _safe_int(indoor_id_raw, None) if indoor_id_raw else None
        if indoor_id:
            try:
                in_dev  = indigo.devices[indoor_id]
                press   = in_dev.states.get("pressureRelative")
                p_unit  = in_dev.states.get("pressureRelativeUnit", "hPa")
                in_temp = in_dev.states.get("temperature")
                in_hum  = in_dev.states.get("humidity")
                if press is not None:
                    _b(f"Ecowitt Pressure              {press}{p_unit}")
                if in_temp is not None and in_hum is not None:
                    _b(f"Ecowitt Indoor                {in_temp}degC  /  {in_hum}% humidity")
            except Exception as exc:
                self.logger.debug(f"Ecowitt indoor sensor lookup failed (dev_id={indoor_id}): {exc}")

        # OWM current conditions (reference — always shown for cloud/wind/UV context)
        if self.weather and self.weather.current:
            w          = self.weather
            desc       = w.get_current("weather", [{}])[0].get("description", "N/A").title()
            temp_c     = w.get_current("temp",       "N/A")
            feels      = w.get_current("feels_like", "N/A")
            humid      = w.get_current("humidity",   "N/A")
            wind_spd   = w.get_current("wind_speed")   # m/s
            wind_deg   = w.get_current("wind_deg")
            wind_gust  = w.get_current("wind_gust")    # m/s, optional
            uvi        = w.get_current("uvi")

            _b(f"OWM Conditions                {desc}")
            rain_1h = (w.get_current("rain") or {}).get("1h")
            snow_1h = (w.get_current("snow") or {}).get("1h")
            if snow_1h:
                _b(f"OWM Precipitation             {float(snow_1h):.1f}mm/h  SNOW")
            elif rain_1h:
                _b(f"OWM Precipitation             {float(rain_1h):.1f}mm/h  rain")
            if not using_ecowitt:
                _b(f"OWM Temperature               {temp_c}degC  (feels like {feels}degC)")
                _b(f"OWM Humidity                  {humid}%")

            # Wind speed + direction
            if wind_spd is not None:
                try:
                    mph        = float(wind_spd) * 2.237
                    compass    = _wind_compass(wind_deg)
                    wind_str   = f"{mph:.1f}mph {compass}"
                    if wind_gust is not None:
                        wind_str += f"  (gusting {float(wind_gust) * 2.237:.1f}mph)"
                    _b(f"OWM Wind                      {wind_str}")
                except Exception:
                    pass

            # UV Index
            if uvi is not None:
                _b(f"OWM UV Index                  {uvi}")

            # Solcast solar forecast — looked up BY NAME (not hard-coded id) so a
            # recreated/absent variable can't break it, and it silently omits the
            # lines on any install where the Solcast feed isn't present.
            try:
                sol_today    = get_variable_value("solcast_today_kwh")
                sol_tomorrow = get_variable_value("solcast_tomorrow_kwh")
                if sol_today is not None and sol_tomorrow is not None:
                    _b(f"Solcast Today                 {float(sol_today):.1f} kWh")
                    _b(f"Solcast Tomorrow              {float(sol_tomorrow):.1f} kWh")
            except Exception:
                pass
        else:
            _b("OpenWeatherMap data unavailable")

        # Snow forecast warning (from cached forecast computed during cycle)
        snow_forecast = self.store.get("snow_forecast", [])
        if snow_forecast:
            first     = snow_forecast[0]
            total_mm  = sum(h["mm"] for h in snow_forecast)
            count     = len(snow_forecast)
            mm_str    = f", {total_mm:.1f}mm total" if total_mm > 0.0 else ""
            _b(f"** SNOW FORECAST: starts {first['time_str']}, "
               f"{count}h affected{mm_str} **")

        if outdoor_temp is not None:
            _b(f"Temperature Offset            {temp_offset:+.1f}degC")

        # Sunrise / Sunset (OWM — shown last)
        if self.weather:
            try:
                sunrise_ts = self.weather.get_current("sunrise")
                sunset_ts  = self.weather.get_current("sunset")
                if sunrise_ts and sunset_ts:
                    sr = datetime.fromtimestamp(int(sunrise_ts)).strftime("%H:%M")
                    ss = datetime.fromtimestamp(int(sunset_ts)).strftime("%H:%M")
                    _b(f"Sunrise / Sunset              {sr}  /  {ss}")
            except Exception:
                pass

    def _log_records_section(self, _b):
        """Emit all-time outdoor temperature high/low records."""
        try:
            hi_raw = get_variable_value(VAR_AV_OUT_TEMP_HI_ID, None)
            lo_raw = get_variable_value(VAR_AV_OUT_TEMP_LO_ID, None)
            hi_t   = get_variable_value(VAR_AV_OUT_TEMP_HI_TIME_ID, "N/A")
            lo_t   = get_variable_value(VAR_AV_OUT_TEMP_LO_TIME_ID, "N/A")
            hi_str = f"{float(hi_raw):.1f}degC" if hi_raw not in (None, "") else "no record yet"
            lo_str = f"{float(lo_raw):.1f}degC" if lo_raw not in (None, "") else "no record yet"
            _b(f"Outside Temp Highest          {hi_str} on {hi_t}")
            _b(f"Outside Temp Lowest           {lo_str} on {lo_t}")
        except Exception:
            pass

    def _log_modes_section(self, _b):
        """Emit one line per active mode + overheat status."""
        for flag, label in [
            (self.store["is_away"],                 "AWAY"),
            (self.store["is_boost"],                "GLOBAL BOOST"),
            (self.store["timed_boost_active"],      "TIMED BOOST"),
            (self.store["is_both_out"],             "BOTH OUT"),
            (self.store["en_suite_morning_active"], "EN SUITE MORNING"),
        ]:
            status = "Active" if flag else "Inactive"
            _b(f"{label:<30}{status}")
        _b(f"{'OVERHEAT PREVENTION':<30}Enabled")

    # -----------------------------------------------------------------------
    # Log file management
    # -----------------------------------------------------------------------

    def _ensure_logs(self):
        """Open daily log file handles, rotating when date changes."""
        global _heating_log_fh, _changes_log_fh, _log_date
        today = datetime.now().strftime("%Y-%m-%d")
        if _log_date == today:
            return
        for fh in (_heating_log_fh, _changes_log_fh):
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
        log_dir = os.path.join(self.data_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        _heating_log_fh = open(os.path.join(log_dir, f"radiator_{today}.log"), "a", encoding="utf-8")
        _changes_log_fh = open(os.path.join(log_dir, f"changes_{today}.log"),  "a", encoding="utf-8")
        _log_date = today
        self._purge_old_logs(log_dir, days=14)

    def _purge_old_logs(self, log_dir, days=14):
        """Delete log files older than `days` days."""
        cutoff = time.time() - days * 86400
        try:
            for fname in os.listdir(log_dir):
                if not fname.endswith(".log"):
                    continue
                fpath = os.path.join(log_dir, fname)
                if os.path.getmtime(fpath) < cutoff:
                    os.remove(fpath)
        except Exception as e:
            _log(f"[Logs] Purge error: {e}", level="WARNING")

    def _flush_log_buffers(self, is_hourly):
        """Write accumulated log and changes buffers to daily log files.

        is_hourly: True on the first cycle of a new clock hour. On the hourly
        dump the table header is already present in log_buffer (added by
        _log_hourly_header), so it is not written again; on non-hourly cycles
        the header line is prepended here so each block is self-describing.
        """
        try:
            self._ensure_logs()
        except Exception as e:
            _log(f"[Logs] Could not open log files: {e}", level="WARNING")
            return

        log_buf     = self.store["log_buffer"]
        changes_buf = self.store["changes_buffer"]

        if log_buf and _heating_log_fh:
            try:
                if not is_hourly:
                    _heating_log_fh.write("Room               Current   Schedule    New     Action\n")
                    _heating_log_fh.write("=" * 80 + "\n")
                _heating_log_fh.write(datetime.now().strftime("%d %b %Y at %H:%M:%S") + "\n")
                for line in log_buf:
                    _heating_log_fh.write(line + "\n")
                _heating_log_fh.write("\n")
                _heating_log_fh.flush()
            except Exception as e:
                _log(f"[Logs] Heating log write error: {e}", level="WARNING")

        if changes_buf and _changes_log_fh:
            try:
                for line in changes_buf:
                    _changes_log_fh.write(line + "\n")
                _changes_log_fh.flush()
            except Exception as e:
                _log(f"[Logs] Changes log write error: {e}", level="WARNING")

    # -----------------------------------------------------------------------
    # Persistence
    # -----------------------------------------------------------------------

    def _get_data_dir(self):
        """Return (and create if needed) the plugin's data directory."""
        data_dir = os.path.join(
            indigo.server.getInstallFolderPath(),
            "Preferences", "Plugins",
            "com.clives.indigoplugin.evohomecontrol"
        )
        os.makedirs(data_dir, exist_ok=True)
        return data_dir

    def _load_state(self):
        """
        Load persisted state on startup:
          - Setpoint cache (with one-time migration from Python Scripts dir)
          - Timed boost + En Suite morning state (plugin_state.json)
        """
        # --- Setpoint cache ---
        cache_path = os.path.join(self.data_dir, "setpoint_cache.json")
        if not os.path.exists(cache_path) and os.path.exists(_OLD_SETPOINT_CACHE):
            try:
                shutil.copy2(_OLD_SETPOINT_CACHE, cache_path)
                _log("[EvoHomeControl] Migrated setpoint cache from Python Scripts dir")
            except Exception as e:
                _log(f"[EvoHomeControl] Setpoint cache migration failed: {e}", level="WARNING")

        self._load_setpoint_cache(cache_path)

        # --- Timed boost + En Suite morning (plugin_state.json) ---
        state_path = os.path.join(self.data_dir, "plugin_state.json")
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                st = json.load(f)

            self.store["cancel_boost_holds"] = heating_logic.valid_cancel_holds(
                st.get("cancel_boost_holds", {}))

            # When the Boost variable went to yes (1.32.0); dropped at the first read
            # of the variable if it is no longer yes.
            saved_boost = st.get("boost_started")
            if (isinstance(saved_boost, (int, float)) and not isinstance(saved_boost, bool)
                    and saved_boost > 0):
                self.store["boost_started"] = float(saved_boost)

            # Restore timed boost only if expiry is still in the future
            expiry_str = st.get("timed_boost_expiry")
            if expiry_str:
                try:
                    expiry = _as_aware(datetime.fromisoformat(expiry_str))
                    if expiry > _now_aware():
                        self.store["timed_boost_active"] = True
                        self.store["timed_boost_expiry"] = expiry
                        self.store["timed_boost_hours"]  = st.get("timed_boost_hours", 1)
                        self.store["timed_boost_started"] = _boost_started(
                            st.get("timed_boost_started"), expiry,
                            self.store["timed_boost_hours"])
                        _log(f"[TimedBoost] Restored from state — expires {_local_clock(expiry)}")
                except (ValueError, TypeError):
                    # Malformed/legacy value, or a tz-aware string compared to a
                    # naive now() — ignore the stale boost rather than crash startup.
                    pass

            # Restore summer 24h force-on only if expiry is still in the future
            force_expiry_str = st.get("summer_force_expiry")
            if force_expiry_str:
                try:
                    fexp = _as_aware(datetime.fromisoformat(force_expiry_str))
                    if fexp > _now_aware():
                        self.store["summer_force_active"] = True
                        self.store["summer_force_expiry"] = fexp
                        _log(f"[Summer] Force-on restored from state — "
                             f"reverts {_local_clock(fexp, '%a %d %b %H:%M')}")
                except (ValueError, TypeError):
                    pass

            # En Suite morning: carried on if still within 06:00-09:59, otherwise
            # the floor heating it switched on is switched off.
            self._restore_en_suite_morning(st.get("en_suite_morning_active"))
            # An early floor start is carried over as saved; the 30-second morning
            # check then keeps it, hands it to the morning or switches it off.
            self.store["en_suite_floor_early"] = bool(st.get("en_suite_floor_early"))

            self.store["en_suite_morning_cancelled_date"] = st.get("en_suite_morning_cancelled_date")
            self.store["timetable_alert_key"] = st.get("timetable_alert_key", "") or ""

            # Restore the drying run only if it is still legitimately live. A run
            # restored outside its hours would hold the radiator warm with nothing
            # left to end it until the next midnight. A stored MANUAL test run is
            # judged on its own expiry, never on the clock window it ignores.
            self.store["en_suite_drying_cancelled_date"] = st.get("en_suite_drying_cancelled_date")
            # The two once-a-day notices: without these a restart repeats the line.
            self.store["en_suite_drying_warm_date"]       = st.get("en_suite_drying_warm_date")
            self.store["en_suite_drying_no_outdoor_date"] = st.get("en_suite_drying_no_outdoor_date")
            if st.get("en_suite_drying_active"):
                manual_raw = st.get("en_suite_drying_manual_expiry")
                manual_exp = None
                if manual_raw:
                    try:
                        manual_exp = _as_aware(datetime.fromisoformat(manual_raw))
                    except (ValueError, TypeError):
                        manual_exp = None
                if manual_raw:
                    still_live = manual_exp is not None and manual_exp > _now_aware()
                else:
                    d_start, d_end = self._en_suite_drying_window()
                    still_live = self._hour_in_window(datetime.now().hour, d_start, d_end)
                if self._en_suite_drying_enabled() and still_live:
                    self.store["en_suite_drying_active"]         = True
                    self.store["en_suite_drying_started"]        = st.get("en_suite_drying_started")
                    self.store["en_suite_drying_start_humidity"] = st.get("en_suite_drying_start_humidity")
                    self.store["en_suite_drying_manual_expiry"]  = manual_exp
                    _log("[EnSuiteDrying] Restored from state — the run is still live")
                else:
                    _log("[EnSuiteDrying] The stored run was no longer live — not restored")

        except (OSError, ValueError, TypeError, AttributeError) as e:
            # Missing/corrupt/legacy plugin_state.json must never crash __init__ —
            # a malformed file just means a fresh start for the persisted flags.
            _log(f"[State] Could not restore plugin_state.json ({type(e).__name__}) — fresh start",
                 level="WARNING")

    def _load_setpoint_cache(self, cache_path):
        """Load the setpoint cache: what each room was last set to, and what this plugin
        last sent each zone (heating_logic._SENT), which is how a change made by hand
        through Indigo or the Home app is told apart from the plugin's own.

        No file is a normal fresh start and is not mentioned. A file that is there but
        cannot be read used to be ignored without a word (1.25.5, review finding 6): the
        plugin then forgot what it had sent, so a person's change could be taken for its
        own and undone at the next cycle. Now it says so once, keeps a copy of the bad
        file beside it as setpoint_cache.json.unreadable, and starts afresh."""
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return   # fresh start - all rooms log once on the first cycle
        except (OSError, ValueError) as e:
            self._setpoint_cache_unreadable(cache_path, f"{type(e).__name__}: {e}")
            return
        if isinstance(raw, dict) and "setpoints" in raw:
            setpoints, messages = raw.get("setpoints", {}), raw.get("messages", {})
            if not isinstance(setpoints, dict) or not isinstance(messages, dict):
                self._setpoint_cache_unreadable(cache_path, "its contents are not laid out "
                                                "as this plugin writes them")
                return
            self.store["last_setpoints"] = setpoints
            self.store["last_messages"]  = messages
            heating_logic.restore_sent(raw.get("sent", {}))
        elif isinstance(raw, dict):
            # The layout before 1.19.0: {room: temperature} and nothing else.
            self.store["last_setpoints"] = raw
            self.store["last_messages"]  = {}
        else:
            self._setpoint_cache_unreadable(cache_path, "its contents are not laid out as "
                                            "this plugin writes them")

    def _setpoint_cache_unreadable(self, cache_path, why):
        kept = cache_path + ".unreadable"
        try:
            shutil.copy2(cache_path, kept)
            where = f" A copy of it is kept as {os.path.basename(kept)}."
        except OSError:
            where = ""
        _log(f"[SetpointCache] The saved setpoint cache could not be read ({why}), so the "
             f"plugin starts without it.{where} Until each room has been set again, a "
             f"temperature changed by hand through Indigo or the Home app may be taken for "
             f"the plugin's own and put back at the next heating check.", level="WARNING")

    def _save_state(self):
        """Persist timed boost and En Suite morning state to plugin_state.json."""
        with _STATE_WRITE_LOCK:
            self._save_state_locked()

    def _save_state_locked(self):
        state_path = os.path.join(self.data_dir, "plugin_state.json")
        expiry     = self.store.get("timed_boost_expiry")
        force_exp  = self.store.get("summer_force_expiry")
        data = {
            "cancel_boost_holds":          self.store.get("cancel_boost_holds", {}),
            "timed_boost_active":           self.store["timed_boost_active"],
            "timed_boost_expiry":           expiry.isoformat() if expiry else None,
            "timed_boost_hours":            self.store.get("timed_boost_hours", 0),
            "timed_boost_started":          self.store.get("timed_boost_started"),
            "boost_started":                self.store.get("boost_started"),
            "timed_boost_outcome":          self.store.get("timed_boost_outcome", {}),
            "hand_holds":                   self.store.get("hand_holds", {}),
            "summer_force_active":          self.store.get("summer_force_active", False),
            "summer_force_expiry":          force_exp.isoformat() if force_exp else None,
            "en_suite_morning_active":      self.store["en_suite_morning_active"],
            "en_suite_floor_early":         bool(self.store.get("en_suite_floor_early")),
            "en_suite_morning_cancelled_date": self.store.get("en_suite_morning_cancelled_date"),
            "timetable_alert_key":          self.store.get("timetable_alert_key", ""),
            "en_suite_drying_active":          self.store.get("en_suite_drying_active", False),
            "en_suite_drying_cancelled_date":  self.store.get("en_suite_drying_cancelled_date"),
            "en_suite_drying_warm_date":       self.store.get("en_suite_drying_warm_date"),
            "en_suite_drying_no_outdoor_date": self.store.get("en_suite_drying_no_outdoor_date"),
            "en_suite_drying_started":         self.store.get("en_suite_drying_started"),
            "en_suite_drying_start_humidity":  self.store.get("en_suite_drying_start_humidity"),
            "en_suite_drying_manual_expiry":   (
                self.store["en_suite_drying_manual_expiry"].isoformat()
                if self.store.get("en_suite_drying_manual_expiry") else None
            ),
        }
        try:
            _atomic_write_json(state_path, data, indent=2)
        except OSError as e:
            _log(f"[State] Write error: {e}", level="WARNING")

    def _save_setpoint_cache(self):
        """Persist per-room setpoint and message cache."""
        cache_path = os.path.join(self.data_dir, "setpoint_cache.json")
        try:
            _atomic_write_json(cache_path, {
                "setpoints": self.store["last_setpoints"],
                "messages":  self.store["last_messages"],
                "sent":      heating_logic.sent_snapshot(),
            })
        except OSError as e:
            _log(f"[SetpointCache] Write error: {e}", level="WARNING")

    # -----------------------------------------------------------------------
    # Library guard
    # -----------------------------------------------------------------------

    def _check_libraries(self):
        """Abort startup if required third-party libraries are missing."""
        missing = []
        try:
            import requests  # noqa
        except ImportError:
            missing.append("requests")
        if missing:
            fix = f"pip3 install {' '.join(missing)}"
            indigo.server.log(
                log_stamp.stamp(f"[EvoHomeControl] Missing libraries: {', '.join(missing)} — "
                                f"Fix: open Terminal and run: {fix}"),
                isError=True
            )
            raise RuntimeError(f"Missing libraries: {', '.join(missing)}")

    # -----------------------------------------------------------------------
    # Action callbacks
    # -----------------------------------------------------------------------

    def actionStartTimedBoost1h(self, action):
        """Action: Start 1-hour timed boost on Dining/Living/HallKitchen."""
        self._start_timed_boost(hours=1)

    def actionStartTimedBoost2h(self, action):
        """Action: Start 2-hour timed boost on Dining/Living/HallKitchen."""
        self._start_timed_boost(hours=2)

    def actionCancelTimedBoost(self, action):
        """Action: Cancel timed boost immediately."""
        self._cancel_timed_boost(reason="manual cancel")

    def actionForceHeatingOn24h(self, action):
        """Action: Force whole-house heating on for 24h (override summer shut-off)."""
        self._start_summer_force(hours=24)

    def actionCancelForcedHeating(self, action):
        """Action: Cancel the 24h force-on and revert to the summer shut-off."""
        self._cancel_summer_force(reason="manual cancel")

    def actionStartEnSuiteDryingTest(self, action):
        """Action: start a 30-minute En Suite drying test run, whatever the clock says."""
        self._start_en_suite_drying(reason="a test run was requested", manual_minutes=30)

    def actionStopEnSuiteDrying(self, action):
        """Action: stop the En Suite drying run now."""
        if not self.store.get("en_suite_drying_active"):
            _log("[EnSuiteDrying] Nothing to stop — no drying run is going.")
            return
        self._stop_en_suite_drying("it was stopped by hand")

    def actionShowEnSuiteDryingStatus(self, action):
        """Action: log the En Suite drying run status."""
        self._log_en_suite_drying_status()

    def actionShowSummerStatus(self, action):
        """Action: Log the whole-house summer shut-off status (dashboard-invocable)."""
        self._log_summer_status()

    # -----------------------------------------------------------------------
    # Evohome controller timetable check (1.15.0)
    # -----------------------------------------------------------------------

    def _maybe_check_timetable(self, now):
        """Once a day after 04:00, after RAMSES ESP has read the timetables at 03:15.

        The day counts as done only when every room was checked (1.25.0, review finding
        7). A check with rooms missing or stale, or one that failed, is tried again an
        hour later, so a read RAMSES ESP retries later in the morning is still checked."""
        today = now.strftime("%Y-%m-%d")
        if self.store.get("timetable_check_date") == today:
            return
        if now.hour * 60 + now.minute < TIMETABLE_CHECK_MINUTE:
            return
        retry = str(self.store.get("timetable_retry_after") or "")
        if retry[:10] == today and now.strftime("%Y-%m-%d %H:%M") < retry:
            return
        try:
            complete = self._check_timetable(now, manual=False) is not False
        except Exception as exc:
            _log(f"[Timetable] The daily timetable check failed ({exc}). It runs again in "
                 f"an hour.", level="WARNING")
            complete = False
        if complete:
            self.store["timetable_check_date"]  = today
            self.store["timetable_retry_after"] = ""
        else:
            # Held in the same local time the check runs on; a retry left from an earlier
            # day is ignored by the date test above.
            later = now + timedelta(seconds=TIMETABLE_RETRY_SECONDS)
            self.store["timetable_retry_after"] = later.strftime("%Y-%m-%d %H:%M")

    def _check_timetable(self, now, manual=False):
        """Compare each room's timetable on the Evohome controller with its plan.

        That timetable is what a room falls back to within two hours if Indigo stops, so a
        difference is worth knowing about. Silent when everything matches (DEBUG), one
        WARNING per room that differs, and one Pushover when the set of differing rooms
        changes - keyed on the rooms and the differences, never on the message text.

        Returns True when every room was checked. Rooms that could not be checked are
        named, and "matches" is said only of rooms actually compared (1.25.0): it used to
        report "matches ... in all 0 rooms checked" when every reading was out of date."""
        plans = _room_plans()
        missing, stale, differ = [], [], []
        for dev_id, room, hours in plans:
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                missing.append(room)
                continue
            if "timetableData" not in dev.states:
                missing.append(room)
                continue
            read_at = str(dev.states.get("timetableRead", "") or "")
            week = timetable_check.parse(dev.states.get("timetableData", ""))
            try:
                age_h = (now - datetime.strptime(read_at[:16], "%Y-%m-%d %H:%M")).total_seconds() / 3600
            except ValueError:
                age_h = None
            if week is None or age_h is None or age_h > TIMETABLE_STALE_HOURS:
                stale.append(room)
                continue
            diff = timetable_check.first_difference(hours, week)
            if diff is not None:
                differ.append((room, diff))

        if len(missing) == len(plans):
            if manual:
                _log("[Timetable] The radiators carry no timetable yet. This needs RAMSES ESP "
                     "1.13.0 or later, which reads the Evohome controller's timetable each night.")
            return False
        for room, diff in differ:
            _log(f"[Timetable] {timetable_check.describe_difference(room, diff)} If Indigo "
                 f"stopped, this room would fall back to the controller's version.",
                 level="WARNING")
        unchecked = "missing:" + ",".join(sorted(missing)) + "|stale:" + ",".join(sorted(stale))
        if (stale or missing) and (manual or unchecked != self.store.get("timetable_unchecked_key")):
            # Said once for a given set of rooms, not on every hourly retry.
            self.store["timetable_unchecked_key"] = unchecked
            if stale:
                _log(f"[Timetable] RAMSES ESP has not read the Evohome timetable in the last "
                     f"{TIMETABLE_STALE_HOURS} hours for {timetable_check.join_names(stale)}, so "
                     f"they could not be checked.", level="WARNING")
            if missing:
                _log(f"[Timetable] {timetable_check.join_names(missing)} "
                     f"{'carries' if len(missing) == 1 else 'carry'} no timetable from RAMSES "
                     f"ESP, so {'it' if len(missing) == 1 else 'they'} could not be checked.",
                     level="WARNING")
        checked = len(plans) - len(missing) - len(stale)
        if not differ:
            if checked == 0:
                line = "[Timetable] No room could be checked: every timetable reading is missing or out of date."
            elif stale or missing:
                line = (f"[Timetable] The Evohome controller's timetable matches the plan in the "
                        f"{checked} room{'s' if checked != 1 else ''} that could be checked; "
                        f"{len(plans) - checked} could not be.")
            else:
                line = (f"[Timetable] The Evohome controller's timetable matches the plan in all "
                        f"{checked} rooms.")
            if manual:
                _log(line)
            else:
                self.logger.debug(line)

        key = "|".join(f"{room}:{d[0]}:{d[1]}:{d[2]}:{d[3]}" for room, d in differ)
        if key != self.store.get("timetable_alert_key", ""):
            self.store["timetable_alert_key"] = key
            self._save_state()
            if differ:
                self._send_timetable_alert(differ)
        if not (stale or missing):
            self.store["timetable_unchecked_key"] = None
        return not (stale or missing)

    def _send_timetable_alert(self, differ):
        rooms = [room for room, _d in differ]
        title = (f"Evohome timetable differs in the {rooms[0]}" if len(rooms) == 1
                 else f"Evohome timetable differs in {len(rooms)} rooms")
        body = (f"The timetable stored on the Evohome controller no longer matches the plan "
                f"for the {timetable_check.join_names(rooms)}. That timetable is what the "
                f"house falls back to if Indigo stops. "
                + " ".join(timetable_check.describe_difference(room, d) for room, d in differ)
                + " Write the plans to the controller again, or change the plan to match.")
        if self.overheat:
            self.overheat._send_pushover(title, body[:1024], priority=0)

    def actionCheckTimetable(self, action):
        self._check_timetable(datetime.now(), manual=True)

    def menuCheckTimetable(self, values_dict=None, type_id=None):
        self._check_timetable(datetime.now(), manual=True)
        return True

    def actionRunCycleNow(self, action):
        """Action: Force an immediate heating cycle."""
        _log("[Action] Manual heating cycle triggered")
        self._request_cycle()

    def actionSetAwayMode(self, action):
        """Action: Set or clear away mode via Indigo variable.

        Forces an immediate heating cycle so the change applies now rather
        than waiting up to runIntervalMins minutes for the next scheduled cycle.
        """
        active = str(action.props.get("awayActive", "true")).lower() == "true"
        update_variable(VAR_HOME_AWAY_ID, "true" if active else "false")
        _log(f"[Action] Away mode {'activated' if active else 'deactivated'} — forcing immediate cycle")
        self._request_cycle()

    # -----------------------------------------------------------------------
    # Menu callbacks
    # -----------------------------------------------------------------------

    def menuStartTimedBoost1h(self, values_dict=None, type_id=None):
        """Menu: Start 1-hour timed boost."""
        self._start_timed_boost(hours=1)
        return True

    def menuStartTimedBoost2h(self, values_dict=None, type_id=None):
        """Menu: Start 2-hour timed boost."""
        self._start_timed_boost(hours=2)
        return True

    def menuCancelTimedBoost(self, values_dict=None, type_id=None):
        """Menu: Cancel timed boost immediately."""
        self._cancel_timed_boost(reason="menu cancel")
        return True

    def menuForceHeatingOn24h(self, values_dict=None, type_id=None):
        """Menu: Force whole-house heating on for 24h (override summer shut-off)."""
        self._start_summer_force(hours=24)
        return True

    def menuCancelForcedHeating(self, values_dict=None, type_id=None):
        """Menu: Cancel the 24h force-on and revert to the summer shut-off."""
        self._cancel_summer_force(reason="menu cancel")
        return True

    def menuStartEnSuiteDryingTest(self, values_dict=None, type_id=None):
        """Menu: start a 30-minute En Suite drying test run."""
        self._start_en_suite_drying(reason="a test run was requested", manual_minutes=30)
        return True

    def menuStopEnSuiteDrying(self, values_dict=None, type_id=None):
        """Menu: stop the En Suite drying run now."""
        if not self.store.get("en_suite_drying_active"):
            _log("[EnSuiteDrying] Nothing to stop — no drying run is going.")
            return True
        self._stop_en_suite_drying("it was stopped by hand")
        return True

    def menuShowEnSuiteDryingStatus(self, values_dict=None, type_id=None):
        """Menu: log the En Suite drying run status."""
        self._log_en_suite_drying_status()
        return True

    def menuShowSummerStatus(self, values_dict=None, type_id=None):
        """Menu: Show the whole-house summer shut-off status."""
        self._log_summer_status()
        return True

    def menuRunCycleNow(self, values_dict=None, type_id=None):
        """Menu: Run heating cycle now."""
        _log("[Menu] Manual heating cycle triggered")
        self._request_cycle()
        return True

    def menuShowStatus(self, values_dict=None, type_id=None):
        """Menu: Show current heating controller status."""
        _log("=== EvoHome Heating Controller Status ===")
        _log(f"  Away mode:           {self.store['is_away']}")
        _log(f"  Both-Out mode:       {self.store['is_both_out']}")
        _log(f"  Global boost:        {self.store['is_boost']}")
        _log(f"  Timed boost active:  {self.store['timed_boost_active']}")
        if self.store["timed_boost_active"]:
            expiry = self.store.get("timed_boost_expiry")
            _log(f"  Timed boost expiry:  {_local_clock(expiry) if expiry else 'N/A'}")
        _log(f"  En Suite morning:    {self.store['en_suite_morning_active']}")
        _log(f"  En Suite floor:      heats to {heating_logic.floor_heat_temp():.0f} degrees "
             f"from {_hour_words(heating_logic.floor_start_hour())}"
             f"{' (on early now)' if self.store.get('en_suite_floor_early') else ''}")
        _log(f"  Summer shut-off:     {self._summer_status_str()}")
        if self.overheat:
            rooms = self.overheat.get_overheating_rooms()
            if not rooms:
                _log("  Overheating rooms:   None")
            else:
                _log("  Overheating rooms:")
                for room in rooms:
                    data        = self.overheat.history.get(room, {})
                    current     = data.get("current_temp")
                    setpoint    = data.get("target_temp")
                    cur_str = f"{current:.1f}degC" if current is not None else "N/A"
                    set_str = f"{setpoint:.1f}degC" if setpoint is not None else "N/A"
                    _log(f"    {room:<24}  temp: {cur_str:<10}  setpoint: {set_str}")
        return True

    def menuShowOverheatStatus(self, values_dict=None, type_id=None):
        """Menu: Show overheat monitor status."""
        if self.overheat:
            for line in self.overheat.get_status_summary().split("\n"):
                _log(line)
        else:
            _log("[OverheatMonitor] Not yet initialised")
        return True

    def menuShowTimedBoostStatus(self, values_dict=None, type_id=None):
        """Menu: Show timed boost status."""
        if self.store["timed_boost_active"]:
            expiry = self.store.get("timed_boost_expiry")
            hrs    = self.store.get("timed_boost_hours", 0)
            rooms  = ", ".join(sorted(schedules.TIMED_BOOST_ROOMS))
            _log(f"[TimedBoost] ACTIVE — {hrs}h boost, "
                 f"expires {_local_clock(expiry) if expiry else 'N/A'}")
            _log(f"[TimedBoost] Rooms: {rooms}")
        else:
            _log("[TimedBoost] Not active")
        return True

    def menuToggleDebug(self, values_dict=None, type_id=None):
        """Menu: Toggle debug logging.

        PluginPrefs round-trip as strings — store "true"/"false" for consistency.
        """
        self.debug = not self.debug
        self.pluginPrefs["showDebugInfo"] = "true" if self.debug else "false"
        _log(f"[Debug] Debug logging {'enabled' if self.debug else 'disabled'}")
        return True

    def showPluginInfo(self, values_dict=None, type_id=None):
        """Menu: Re-display startup banner and current status."""
        extras = [("Timestamps in Log:", "ON" if self.timestamp_enabled else "OFF")]
        if log_startup_banner:
            log_startup_banner(self.pluginId, self.pluginDisplayName, self.pluginVersion, extras=extras)
        else:
            _log(f"{self.pluginDisplayName} v{self.pluginVersion}")
            for label, value in extras:
                _log(f"  {label} {value}")
        # Also show current status
        self.menuShowStatus(values_dict, type_id)

    def menuToggleTimestamps(self, values_dict=None, type_id=None):
        """Menu: the [HH:MM:SS.mmm] stamp on every line this plugin writes to the
        Event Log, on or off. The daily radiator log file keeps its times either way.

        One switch covers every route to the Event Log (log_stamp.py) as well as
        self.logger's filter. Saved straight away: a pref written from a menu
        callback otherwise only reaches disk on a clean shutdown.
        """
        self.timestamp_enabled = not self.timestamp_enabled
        self.pluginPrefs["timestampEnabled"] = self.timestamp_enabled
        log_stamp.set_enabled(self.timestamp_enabled)
        if self._ts_filter:
            self._ts_filter.enabled = self.timestamp_enabled
        try:
            self.savePluginPrefs()
        except AttributeError:
            pass   # outside Indigo (tests) there is no savePluginPrefs
        state = "ON" if self.timestamp_enabled else "OFF"
        _log(f"[{self.pluginDisplayName}] Timestamps in Log -> {state}")
        return True
