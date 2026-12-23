---
title: Version history
nav_order: 12
---

# Version history

The newest version is at the top.

## 1.36.1 - 23 December 2026

An addition to the reasons that the Heating page of my Dashboards plugin reads.

- **The page is told when a radiator has not answered yet.** A radiator takes a few seconds to show a new setting, and sometimes up to three quarters of a minute. The plugin now writes down since when it has been waiting for each one, so Dashboards 3.110.3 can go by the setting that was sent, and can say so when a radiator has not taken it after two minutes. A zone that its own limit in the Evohome controller keeps from a setting is not waited for. No room is heated any differently.

## 1.36.0 - 23 December 2026

The reasons behind the radiators' settings, for the Heating page of my Dashboards plugin.

- **Each radiator's reason is saved.** After every heating check the plugin writes down what it set each radiator to and why: an open window or outside door, the Conservatory's sliding door, a day above 14 degrees outside, away, both out, the En Suite's morning, a cancelled boost, a room that is over its plan, one set by hand or one that did not take its setting. Until now a page could only see the figure, so a Conservatory held at 12 degrees by its sliding door looked like one that somebody had turned down.
- **So is the rule behind it.** A room that is over its plan, or has its window open, goes back to its timetable afterwards on most days, but not while its sliding door is shut, you are away or it is a mild day. The plugin names the rule that decides the room then, says when the hold after a cancelled boost ends and what a guest plan has for the hour, and marks the rooms where a change by hand would be put back.
- **What is coming is saved too.** The page is told which rooms a timed boost warms, the dates of the summer shut-off and when it next begins or ends, and when the En Suite's warm morning and its floor heating are next due.
- Dashboards 3.110.1 or later shows all of this. An older version takes no notice of it.
- It is a report and nothing more. The heating never reads it back, and no room is heated any differently.

## 1.35.10 - 23 December 2026

A mistyped line in the shared secrets file no longer stops the heating.

- If `IndigoSecrets.py` has a slip in it, such as a password with no quotes round it, the plugin now starts all the same. The Event Log says which line to look at, and never shows what is on it. Until that is put right and the plugin restarted, it uses what is in the Configure boxes. Before, the plugin did not start at all, so nothing looked after the heating, and the line went into the Event Log, password and all.
- How long a temperature set by hand is held is now saved with the plugin's other records, so the Heating page of Dashboards 3.110.0 can say how long a change will last, if you have chosen another time than an hour.
- No room is heated any differently.

## 1.35.9 - 10 December 2026

Two changes asked for after the heating review.

- With away mode on, the En Suite is held at 16 degrees whatever the weather, where it used to get 14, or 16 below 3 degrees outside, like every other room. A day above 14 degrees outside still takes it down to 8, and an open window, a temperature set by hand and the overheat rule work as before. The Set Away Mode choice and the Event Log line say so. Every other room is unchanged.
- When a room's temperature has not been reported for 45 minutes but RAMSES ESP still hears its radiator valve, the Event Log now says so as information, not a warning. It is still a warning when the valve has gone quiet too, or RAMSES ESP cannot say, including when the valve goes quiet after the information line. What the heating does is the same either way.

## 1.35.8 - 7 December 2026

Heating deep review, batch A7: the wording of the Away choice and the dialog labels. The Away choice in Set Away Mode now says what Away does, 14 degrees, or 16 when it is below 3 degrees outside, where it used to say 14 degrees in every room. The labels in the plugin's dialogs are plain text now, with no long dashes or degree signs, and a test keeps them that way.

## 1.35.7 - 7 December 2026

Heating deep review, batch A5, from the audit of 1.35.6.

- A lower temperature set on a valve or the controller just after the heating plugin sent its own is now always treated as a change made by hand, so in the Conservatory with the sliding door shut the plugin puts its setting back at the next check.
- A cap at a radiator's highest temperature is now recognised only from RAMSES ESP 1.19.5 or later, and never from a permanent setting.
- The quiet lines about the outdoor temperature moving onto the fallback and back are now written only while debug logging is on.
- If the outdoor temperature stays on the fallback for half an hour after starting without a warning, the Event Log now gives the warning then, and later says when a real reading returns.

## 1.35.6 - 7 December 2026

Heating deep review, batch A4, from the audit of 1.35.5. That version was held at its audit and never installed, so 1.35.6 carries all of its changes as well as these.

- A late report of an earlier setting no longer makes the plugin think Evohome is holding a room down, so a boost straight after an hourly renewal is no longer held back for up to an hour.
- A room that Evohome holds below the temperature sent is recognised for up to two minutes after the send instead of 15 seconds, and stops being treated as held once it shows the temperature sent or is set to another one.
- A single refused setting with nothing refused after it for an hour and a half no longer leads to a "cannot reach the radiators" Pushover two hours later.
- If the outdoor reading keeps dropping out, the warning about using the fallback temperature now comes at most once every 30 minutes.
- New tests cover a cap recognised after a restart, a cap seen through the hand-change check, the floor heating staying off during Away, and a sensor with no time of its own.

## 1.35.5 - 7 December 2026

This version was held at its audit and never installed. Its changes shipped in 1.35.6.

Heating deep review, batch A3: the weather report, the En Suite floor and drying, the timetable check, the settings dialog, what survives a restart, and the notes from the audits of the first two batches.

- A room set at 12 degrees or below that is still above its target is logged as above target again, with nothing lower to set, and the overheat monitor watches it again. 1.35.4 called such a room heating.
- A setting that Evohome lowers to the room's own limit just after the plugin sends it is no longer taken as a change by hand, so the room keeps following its plan.
- The plugin keeps its record of recent settings across a restart, and a person's timed setting is held as theirs even when the plugin sent the same temperature, because the kind of setting and its end time are checked as well.
- No answer from RAMSES ESP to a timed setting now counts as a refusal, not as a setting sent, and an error raised while sending is warned about once per kind of error rather than once per room at every check.
- When every radiator setting has been refused for two hours, a Pushover (and an email to the overheat alert address, if one is set) says so, with one quiet all-clear when settings get through again. A restart repeats neither.
- A running Timed Boost comes back after a restart, and one that ran out while the plugin was stopped does not.
- If the En Suite floor thermostat does not take an Off in the heating season, the plugin sends it again, at most every ten minutes and up to six times, then warns once.
- The En Suite floor's second chance at heat no longer waits on the radiator's own hand-hold or stale checks.
- A drying run restored after a restart keeps the temperature it started with.
- The En Suite sensor counts as silent from its own last report, so the bridge's health reports no longer make a stopped sensor look fresh.
- The hourly weather section names the source it used and leaves out OpenWeatherMap conditions over three hours old. The log says once when the house falls back to the set temperature and once when it stops, and reports a missing key or a failed fetch once instead of every cycle. The all-time high and low never take the fallback.
- The timetable check logs each difference once a day, does not push it again when a silent room comes back unchanged, and says once a day when no radiator has a timetable.
- Save in the Configure dialog refuses junk or a blank in a number box, a negative hand hold and an Ecowitt number no device has, and names the box. The debug menu toggle now saves its choice.
- When a window and an outside door are open in the same room, the log says both.
- Log, Pushover and email text is plain ASCII, the En Suite morning lines give the real hours, and the Configure dialog says the summer hold runs until the day heating returns.

## 1.35.4 - 7 December 2026

Heating deep review, batch A2: the weather, the setting path, the clock change, the overheat rules and what survives a restart.

- Ecowitt temperatures are read in the unit the Ecowitt plugin is set to, and a reading in no unit or an unknown one is not used.
- With no usable location, OpenWeatherMap is not asked and the plugin says why. The settings dialog refuses half a location or 0,0.
- A timed setting that fails is tried again at the next check, instead of every room going to a permanent setting for 15 minutes.
- "Reaching Evohome again" is said only when the controller reports the timed setting itself, and "reaching RAMSES ESP again" only after a reply that was read and accepted. RAMSES ESP switched on but not running counts as a refusal.
- On the October clock-change night each room is renewed about once an hour, not at every check.
- The gentle overheat rule acts 30 minutes after the first reading over its line (it was 25), and every overheat wait is timed by the clock. After the update a room part-way through an overheat wait starts that wait again.
- A room below its target is no longer called or listed as overheating, and an overheat cut never turns a room up.
- A turned-down room six degrees or more over its target is logged as a warning that names the valve.
- A room that keeps failing is logged once with the detail needed to find the fault, and again when it recovers.
- A first start says nothing about saved state, and a damaged state file is kept as plugin_state.json.unreadable.
- A restart during the En Suite morning sends the floor its configured temperature, not 14.
- Hand holds and boost results that ended while the plugin was stopped leave the Heating page at the first check.

## 1.35.3 - 7 December 2026

Fixes from the heating deep review of 7 December 2026 (batch A1, 30 findings).

- After Cancel Timed Boost, a room changed by hand keeps the change for its hour and then follows its plan. Away, the Boost variable, a new boost or an open window now end or beat the 12-degree cancel hold. Cancel with no boost running changes nothing and says so, and in summer shut-off or Away it sets nothing.
- A cancel setting that Evohome refuses is reported once, and so is its recovery.
- A room whose temperature reading is missing or out of date follows its plan with no overheat cut, and the warning says so once.
- A window or door sensor that is offline, disabled or silent for more than 13 hours counts as shut for the radiators, so it can no longer hold a room at 8 for ever. Each room warns once and says when the sensor is back. The Conservatory's sliding-door rules and the En Suite floor need a real shut reading, so the floor stays off while its window sensor cannot be read.
- When the Conservatory overheats with its door shut it is set to 12, not 14. In summer shut-off a shut sliding door beats a hand change and puts it back to 8.
- A late echo of the plugin's own earlier setting is no longer held for an hour as if somebody had changed it by hand.
- A heating cycle that fails is logged once with its traceback and tried again at the normal interval, and its recovery is logged.
- The boost-end line names every boosted room, the Conservatory included.
- A Boost variable left on for four hours gives one warning, and the mode variables accept true, yes, on or 1 in any case.

## 1.35.2 - 30 November 2026

Housekeeping only: nothing changes in how the plugin works. The test files moved out of the plugin bundle into the repository's tests folder, so the bundle holds only what Indigo runs. The long version history at the top of plugin.py now lives only in the changelog.

## 1.35.1 - 30 November 2026

- **The Conservatory's shut sliding door now beats every change made by hand.** In 1.35.0 a temperature set through Indigo, the Home app or a dashboard kept its hour even with the door shut. Now it is treated like a change on the valve or the controller: the room goes back to its 12 degrees at the next check, and the Event Log says so once. With the door open a change made by hand keeps its hour as before.

## 1.35.0 - 29 November 2026

- **A radiator changed by hand goes back to its plan after an hour, wherever the change was made.** A room turned up or down on its valve, at the Evohome controller or in the Evohome app used to be left alone until its plan next changed, and a permanent setting made that way stayed until somebody ended it. My Conservatory was set to 25 degrees on a Saturday afternoon and was still there the next afternoon. Such a change is now held for the same hour as one made through Indigo, and then the room goes back to its plan. The setting that decides the hour is now called **Hold a temperature set by hand for (minutes)**; with 0 the old rules stand.
- **The Conservatory's shut sliding door beats a change made on the valve or the controller.** With the door shut the room goes back to its 12 degrees at the next check, and the Event Log says so once. A change made through Indigo with the door shut keeps its hour.

## 1.34.2 - 26 November 2026

- **The hourly snow forecast line is gone from the Event Log.** The hourly weather summary used to add a "SNOW FORECAST" warning whenever snow was forecast. It is now an ordinary line, so it shows only when the hourly dump is switched on, and the daily log file still records it. The heating boost is unchanged.

## 1.34.1 - 26 November 2026

- **The snow forecast line is logged once, not every five minutes.** While snow stayed in the forecast, the Event Log repeated "Snow forecast detected, applying +1.0 degC heating boost" at every heating cycle, twelve times an hour. It now appears once when snow comes into the forecast. The boost itself and the hourly weather summary are unchanged.

## 1.34.0 - 26 November 2026

- **A gentler overheat rule is on trial in two rooms.** The usual rule turns a radiator down by 6 degrees for at least 45 minutes as a room nears or passes its target. Over two weeks it did that about 36 times a day across the house, and rooms usually fell 0.4 to 2.3 degrees under target before the radiator was let back on. The Dining Room and the Living Room Door radiator now get their target and are left alone. Only after half an hour more than 1.5 degrees above target is the setting lowered, by 1 degree, and it goes back as soon as the room is within half a degree. Every other room keeps the usual rule while the two are compared.

## 1.33.0 - 26 November 2026

- **The En Suite morning is 22 degrees.** From 6am to 10am the radiator is set to 22, up from 20.
- **The overheat rule leaves the En Suite morning alone.** When a room passes its target, the plugin turns its radiator down by 6 degrees and holds it there for 45 minutes. In the En Suite that happened at 8:25am on the first morning the room reached 20, and by 9:30am it was back at 19. Between 6am and 10am the radiator now stays at its setting; the valve shuts by itself when the room gets there. An open window still closes it.

## 1.32.0 - 25 November 2026

- **The Boost variable follows the timed boost's rules.** With Boost set to `yes`, every boosted room is set to 22 degrees and stays there until you set it back to `no`. A room that is already warm is no longer turned down to 14 or 16 degrees, and a mild day outside or both-out mode no longer lowers it.
- **Boost replaces a temperature set by hand before it.** One you set by hand while Boost is on is still left alone for its hold time. If the plugin restarts while Boost is on and does not know when it was switched on, a hand setting is left alone.
- **The same three things still stop a room being boosted:** an open window or outside door, away mode, and the Conservatory's sliding door being shut.

## 1.31.1 - 25 November 2026

- **The En Suite underfloor heating is back to 6am and 14 degrees.** 1.31.0 moved it to 4am and 20 degrees. The floor is there to take the chill off the tiles, not to heat the room, and at about 180 watts it could not heat the room anyway, so the earlier start and higher temperature were not wanted. The two settings stay, set to 6am and 14.

## 1.31.0 - 25 November 2026

- **The En Suite underfloor heating's start time and temperature are settings.** **Switch the floor on at** offers 2am to 6am, and **Heat the floor to** takes 5 to 27 degrees. This version set them to 4am and 20; 1.31.1 put them back to 6am and 14.
- **An early floor start stops for the same things as the morning.** Away mode, an open En Suite window and the summer shut-off keep it off. If the morning does not start at 6am, the floor is switched off then.

## 1.30.0 - 25 November 2026

- **A timed boost holds 22 degrees for the whole time.** Until now a boosted room that was already warm, from the sun or from the rest of the house, was turned down to 14 or 16 degrees during the boost, and a mild day outside or both-out mode could lower it as well. The valve shuts by itself at 22 degrees, so turning the setting down gained nothing and made it hard to tell what a room was set to. A boosted room is now set to 22 degrees and stays there until the boost ends.
- **A boost replaces a temperature set by hand before it.** Pressing boost is the newer instruction, so it wins. A temperature you set by hand while the boost is running is still left alone for its hold time.
- **Three things still stop a room being boosted:** an open window or outside door, away mode, and the Conservatory's sliding door being shut.
- **The dashboard is told what a room is really set to.** For a room set by hand during a boost the plugin now records the radiator's own setting and when the hold ends. It used to record its own last request, which could be an hour out of date. My Dashboards plugin, 3.73.0 or later, shows it.

## 1.29.0 - 24 November 2026

- **Held rooms are recorded for the dashboard.** Twice a minute the plugin notes which rooms it is leaving alone because somebody set them by hand, and until when. My Dashboards plugin, 3.72.0 or later, shows this on each radiator tile, for example *set by hand, held until 2:05pm*. Nothing else about the heating changes.

## 1.28.0 - 24 November 2026

- **A temperature set through Indigo is held for an hour.** Set a room from the Indigo client, the Home app or a dashboard and the plugin used to leave it alone until the room's plan next changed. That could be almost no time at all: I set the En Suite to 24 at 9:58 one morning, the plan changed at 10, and the plugin turned the radiator down four minutes later. The same rule held another room until midnight. The plugin now holds the temperature for an hour from the moment you set it, through any plan change and past midnight, and then puts the room back on its plan. Change it again and the hour starts again.
- **A new setting, Hold a temperature set through Indigo for,** under HEATING CYCLE. It is 60 minutes to start with and can be anything up to 720. 0 means until the room's plan next changes, as before. A blank box, or one that does not hold a number, gives 60.
- **What has not changed.** A room changed at the Evohome controller, on a valve's wheel or in the Evohome app is still left alone until its plan next changes, or for as long as it is set permanently. An open window or outside door still turns the radiator down whatever was set by hand.

## 1.27.1 - 24 November 2026

- **"Reaching Evohome again" means it.** After the plugin has said that radiator settings are not reaching Evohome, it used to say they were reaching it again as soon as RAMSES ESP accepted the next setting to send. On 24 November that line appeared twice while my gateway could not hear the controller at all. The plugin now waits until the controller has taken a setting: the room shows the temperature that was sent, and the controller has reported on the room since. If that does not happen within ten minutes the plugin says nothing and carries on trying, as before.

## 1.27.0 - 10 November 2026

- **A wait after a room's target steps down.** At the evening set-back a room's target can fall by six degrees in one step, while the room is still at the temperature it was heated to. The plugin used to judge that as overheating within minutes, and with the alerts switched on it warned of a stuck radiator valve when the room was only cooling. Seven of the sixteen alerts sent between 27 October and 5 November were of this kind. For 90 minutes after a target falls by a degree or more, the room is now compared with the target it had before. A room that is only cooling is left alone, and that time does not count towards "too warm for six hours". A room that is six degrees over its earlier target as well, or climbing, is still reported straight away. The radiator is still turned down at once, and the overheat status still lists the room. If the target is raised again, by a boost for example, the wait ends. A second step down during the wait does not start it again.
- **The six-hour rule allows for a room that has not cooled.** For half a day after a step down, a room that is no warmer than its earlier target is not reported as "too warm for six hours". Without this a set-back at 8pm could have produced that message at half past three in the morning for a room that had simply held its warmth.
- **A new setting, Wait after a room's target drops,** under OVERHEAT ALERTS. It is 90 minutes to start with, and 0 means no wait. A blank box, or one that does not hold a number, gives 90.
- **Alert wording that is true when it is sent.** The message said the radiator "has been turned down for a while" even when that had happened three minutes earlier. It now says how long the radiator has really been turned down, or that it has just been turned down. If the target stepped down in the last 18 hours it says so, with the time, and says whether the room is cooling from its earlier setting or is warmer than that setting too. It writes "1 degree" rather than "1 degrees", and an all-clear that comes days later says "about 4 days ago" rather than "about 85 hours ago".
- The overheating alerts are still switched off, as they have been since 1.25.9, so nothing new is sent. These changes apply if you switch them back on.

## 1.26.0 - 9 November 2026

- **Each boosted room's result is saved.** After every heating check during a timed boost, the plugin saves what each boosted room was asked for and, when a room was given less than 22 degrees, why: an open window or door, away mode, a shut sliding door in the Conservatory, or a room already warm. Dashboards 3.70.0 reads this to show the boost room by room on its Heating page. It is cleared when the boost starts, is cancelled or runs out.

## 1.25.10 - 9 November 2026

- **Boost starts at once.** Starting a timed boost used to wait for the next five-minute heating check, so the radiators could take nearly four minutes to change. The plugin now runs a heating check within a second or two of the boost starting.
- **A boosted room is not held back while it warms up.** The plugin turns a radiator down a little before a room reaches its target, so it does not overshoot. A room boosted from its normal plan could carry that hold into the boost and stay at 16 degrees. A boosted room below 22 degrees now gets 22. Once it reaches 22 the usual overheating checks apply again, and open windows, doors and away mode still win.
- Needs RAMSES ESP 1.18.1, which sends the commands to the radiators a few seconds apart so the controller takes them all.

## 1.25.9 - 6 November 2026

- **No more messages about a room that is only cooling down.** A room can stay warm for hours after its radiator is turned down, from the sun or from the heat in the walls. The plugin used to send a Pushover message and an email, then an all-clear. It now writes one line to the log and sends nothing. The overheat status in the plugin menu still lists the room. If you want the messages back, set `ALERT_WHEN_RADIATOR_DOWN = True` in `overheat_monitor.py`.

## 1.25.8 - 1 November 2026

- **The right RAMSES ESP version in the warning.** When a setting could not be sent to run for a while, the warning said such settings need RAMSES ESP 1.12.0 or later. That is true for ordinary settings, but the summer hold and the hold after Cancel Timed Boost run until a set time, which needs RAMSES ESP 1.15.0 or later. The warning now names the right one.

## 1.25.7 - 1 November 2026

- **Fewer repeated warnings.** Three more of the half-minute checks (the En Suite window, the daily timetable check, and windows and doors opening or shutting) now work like the four fixed in 1.25.4. A fault that lasts is logged once, with the details needed to fix it, and the plugin says when the check works again. They used to put the same warning in the log every 30 seconds.

## 1.25.6 - 1 November 2026

- **Hand-set temperatures and the clocks changing.** A temperature set by hand is left alone until the room's plan next changes, or midnight at the latest. That was worked out on the clock face, so on the nights the clocks change it could end at an hour that never happened in March, or be judged against the wrong one of October's two 1 o'clocks. It is now worked out in real time, using the exact moment RAMSES ESP records for the change where it gives one.

## 1.25.5 - 1 November 2026

- **A damaged setpoint cache is reported.** The plugin keeps a small file, setpoint_cache.json, recording what it last set each room to. That is how it tells its own changes from a temperature somebody set by hand through Indigo or the Home app. If the file was damaged, the plugin ignored it without a word and forgot what it had sent, so for a while a change made by hand could be put back at the next heating check. Now it says once that the file could not be read and what that means, keeps a copy as setpoint_cache.json.unreadable, and starts afresh. A missing file, as on a first install, is still a quiet fresh start.

## 1.25.4 - 1 November 2026

- **One faulty check can no longer stop the heating.** Every 30 seconds the plugin checks the En Suite morning, the En Suite drying run, and whether a timed boost or a 24-hour force-on has run out, before deciding whether a heating cycle is due. If one of those checks went wrong, for example because a device had been deleted, the heating cycle behind it never ran, and the same error went into the log every 30 seconds. Now each check is on its own: a fault is logged once, with the details needed to fix it, the heating carries on, and the plugin says when the check works again.

## 1.25.3 - 1 November 2026

- **A refused hold is reported once, not twelve times every five minutes.** The summer 8 degree hold and the 12 degree hold after Cancel Timed Boost are sent with an end time. If RAMSES ESP could not take one, the plugin logged a warning for every radiator each time it tried, and asked RAMSES ESP again every time. It now handles this like any other timed setting that fails: one warning, permanent settings for 15 minutes, then it tries again and says when they get through.

## 1.25.2 - 1 November 2026

- **Nothing is counted as sent while RAMSES ESP is stopped.** With the RAMSES ESP plugin disabled or not installed, the plugin still "sent" each radiator a permanent setting, recorded it and carried on as if it had worked, although every radiator is a RAMSES ESP device and nothing could reach it. Now it says once that radiator settings are not reaching Evohome because RAMSES ESP is not running, keeps what it knew about each room, and tries again every cycle. Once RAMSES ESP is back, settings go out as normal, timed as before.
- During the summer shut-off the same problem is reported once, not for every radiator every five minutes.

## 1.25.1 - 1 November 2026

- **One failed radiator command no longer leaves the whole house on permanent settings.** If RAMSES ESP could not take a timed setting once (while it was restarting, for example), every room was sent permanent settings from then on, until the settings were saved or the plugin restarted. Then, if Indigo stopped, the radiators would stay where they were instead of going back to the Evohome timetable. The plugin now tries a timed setting again every 15 minutes and says when they are getting through again.
- **A second failure is reported too.** After saving the settings, a repeat of the same failure used to switch to permanent settings without a word. It now warns again.

## 1.25.0 - 24 October 2026

Fixes from a review of this plugin and RAMSES ESP together.

- **A setting RAMSES ESP could not send is not counted as sent.** While the gateway was offline, the plugin logged rooms as set and recorded the sends. It now says once that radiator settings are not reaching Evohome, tries every room again each cycle, and says when they get through. Needs RAMSES ESP 1.18.0; with an older RAMSES ESP it works as before.
- **A radiator turned down for overheating stays down for at least 45 minutes.** It used to open again after a single five-minute check. If the room falls a whole degree below its target before then, it opens again at once.
- **A room still too warm after its radiator is turned down now sends an alert.** It used to be called solar gain and sent nothing, but a valve stuck open looks just the same. The alert now says it may be either, at normal priority.
- **The overheating alert quotes the right numbers:** the target the room was judged against, including a boost, and the setting the radiator was actually turned down to.
- **The clocks going back no longer confuse it.** A change made through Indigo during the repeated hour is still recognised as a person's, and the age of an Ecowitt reading is worked out correctly.
- **The morning timetable check is honest.** It names any room it could not check, never says the timetables match when it checked none, and tries again every hour that day until every room is checked.

## 1.24.0 - 24 October 2026

Timed boost and the Boost variable now set the boosted rooms to 22 degrees, not a set number of degrees above the schedule. That covers the Dining Room, Hall Kitchen, Living Room Door and Living Room Front, and the Conservatory too. The Conservatory is boosted only while its sliding door is open. With the door shut it is held at 12 degrees, as before. An open garden window or garden door still stops its boost. The Conservatory now takes the timed boost as well as the global Boost.

## 1.23.0 - 20 October 2026

Cancel Timed Boost now sets all twelve radiators to 12 degrees, holding each room until its next scheduled temperature change. The holds survive a plugin restart. Starting a new timed boost clears them. Open-window protection still takes priority, and a boost that expires naturally returns to the normal schedule.

## 1.22.1 — 17 October 2026

Morning targets are one degree lower for the Bathroom, Bedroom 2, Hall Bedroom and both Living Room radiators from 5am to noon, and the Dining Room from 6am to noon. The En Suite, guest plans and the rest of the day stay as before.

## 1.22.0 — 9 October 2026

- **An open window beats everything.** Open a window or outside door and that room's radiator goes down to 8 degrees, even if somebody has set a temperature by hand, a boost is on, the En Suite morning or drying run is going, or the room's reading is missing or out of date. Before, a temperature set by hand kept heating an open window, as the En Suite did that morning at 25 degrees. The setting made by hand does not come back when the window shuts; the room returns to its plan. The Conservatory's 12 degree rule for a shut sliding door no longer beats an open garden window. The Dining Room still turns down to 16 rather than 8, because it reacts to the conservatory's windows rather than its own.
- **Within half a minute.** The plugin looks at every window and door every 30 seconds and runs a heating check as soon as one opens or shuts, instead of waiting up to five minutes.
- **The Bathroom window is watched again.** The plugin was looking for a Bathroom window sensor that no longer existed, so it never saw that window open. It now uses the right one, and checks every window and door sensor at start-up, logging an error for any that is missing.

## 1.21.0 — 9 October 2026

- **The En Suite underfloor heating is switched through its thermostat.** The plugin used to turn the floor on and off with the switch that powers its thermostat, so the thermostat had no power whenever the floor was off. It showed as faulty for a week, and the 6am setting was sent before the thermostat had started up. Now the thermostat is set to heat at 14 degrees for the morning and to off at other times, and the power switch is left on. If the switch is found off it is turned on, and the thermostat is set at the next heating check once it has started. Each check during the morning makes sure the thermostat really is heating.

## 1.20.0 — 9 October 2026

- **The En Suite is 20 degrees every morning for the shower.** From 6am to 10am the radiator is set to 20 degrees, every day, along with the underfloor heating as before. It used to be 22 degrees, and the whole morning was skipped when it was 10 degrees or more outside at 6am, which left the room at 16 degrees on a 14 degree morning. The rule that turns every radiator down above 14 degrees outside no longer applies to the En Suite during the morning either. Opening the window and away mode still end it, as before.

## 1.19.0 — 9 October 2026

- **A room changed through Indigo is left alone too.** Turn a radiator up or down from the Indigo client, the Home app or a dashboard and the plugin now treats it as a change made by hand: it leaves the room until its plan next changes, or midnight if that is sooner, and then carries on as normal. Until now only changes at the Evohome controller, on a valve or in the app counted, because RAMSES ESP reports anything sent through Indigo as Indigo's own, so the plugin put the room back at its next check, within five minutes. The plugin now remembers what it last sent each room, and a change through Indigo to a different temperature is somebody else's. Such a change is never held for good, even though Indigo sends it as a permanent setting, because nobody chose that. The Event Log says *En Suite was set to 20 degrees by hand through Indigo, so the heating plugin leaves it alone until 10am*.

## 1.18.1 — 5 October 2026

Two fixes from an external review.

- **An open En Suite window switches the underfloor heating off whatever the radiator is doing.** It used to happen only as part of the radiator's own heating check, which stops early for a radiator set by hand or one whose temperature is missing or out of date, so on those mornings the floor could heat an open window until 10am. Now it is checked every 30 seconds, and the radiator is still left alone when somebody has set it by hand. If the window is open at 6am, the morning waits until it is shut instead of starting and stopping straight away.
- **The clocks going back no longer confuse how old a reading is.** On 25 October the hour from 1am to 2am happens twice, and a reading 55 minutes old could look as if it came from five minutes in the future, so a room that had stopped reporting would be noticed up to an hour late. With RAMSES ESP 1.17.0 the plugin uses a count of seconds that cannot repeat, and with older versions it reads the time through the UK clock, both sides of the change.

## 1.18.0 — 2 October 2026

Fixes from an independent review of 1.17.0. None of them is known to have happened here.

- **A room whose temperature has stopped updating is left alone.** The plugin judged a room's reading by when the RAMSES ESP plugin last heard anything from it, and the Evohome controller keeps sending setpoints even when a temperature stops arriving, so an old reading could look current and the radiator be turned down or up on it. With RAMSES ESP 1.16.0 the plugin goes by when the temperature itself was last reported. A missing temperature is never treated as 0 degrees.
- **An overheating alert that does not get through is sent again.** When neither Pushover nor the email took it, the plugin still recorded it as sent and never tried again. Now it logs an error and tries every 30 minutes until one of them takes it. The **Critical Overheat Alert** trigger still fires once. The alert and the all-clear are written in plain sentences.
- **The En Suite morning ends even if the plugin missed 10am.** If the plugin was not running for the whole of the 10 o'clock hour, and the En Suite room was not reporting, the underfloor heating switch could stay on past the morning.
- **An old snow forecast no longer adds heat.** When OpenWeatherMap could not be reached, hours of snow that had already passed kept the snow boost on. A forecast is now read by its own times, and one more than three hours old is not used.
- **With the 1 hour setting, each room is renewed half way through.** It was renewed whenever less than an hour was left, which with a one-hour setting meant every five minutes.
- **Run Cycle Now, Away and saved settings always get their cycle.** Asked for while a check was already running, the request was lost until the next scheduled check.
- **The saved state cannot be spoilt by two saves at once.** An action and the heating check saving together could leave the file unreadable, which loses a running force-on or boost at the next restart.
- **The 30-minute drying test lasts 30 minutes on the night the clocks go back**, not 90.

## 1.17.0 — 30 September 2026

- **The En Suite drying run now looks at the room as well as the weather.** It used to start only when it was colder than 12 degrees outside, so a cold room on a mild morning got no heat. Now a run starts when the room is colder than **19 degrees**, whatever the weather, or when it is cold outside as before. It never starts when the room is already at the temperature the run would hold.
- The new setting is **Run when the room is colder than**, from 16 to 21 degrees, or **Ignore the room temperature** for the old rule.
- The room reading comes from the En Suite sensor, or from the radiator valve when the sensor has said nothing for three hours.
- The once-a-day line for a morning with no run now gives both readings and both limits, and the start line says which of the two started it.
- Nothing changes in the heating season: the drying run still only runs during the summer shut-off.

## 1.16.1 — 30 September 2026

- **A morning too warm for the En Suite drying run now says so.** The first time each day the run is held off because it is not cold enough outside, the Event Log has one line, such as *No drying run so far today: it is 17.1degC outside and a run only starts below 12degC. One will still start if it gets colder before 10:00.* Before, a mild morning wrote nothing, so there was no way to tell why the room had not warmed.

## 1.16.0 — 29 September 2026

- **A room changed by hand is left alone.** Change a room's temperature at the Evohome controller, on a valve's wheel or in the app, and the plugin no longer puts it back at its next check. It leaves the room until the room's plan next changes, or midnight if that comes first, and then carries on as normal. A room set permanently by hand is left alone for as long as it stays that way; pressing **Auto** on the controller, which puts the room back on its timetable, hands it back to the plugin. The Event Log says when a room is being left alone, such as *Bedroom 3 was set to 21 degrees by hand, so the heating plugin leaves it alone until 10pm*, and again when it comes back. This works during the summer shut-off too.
- **The summer hold ends by itself.** The 8 degree hold is now sent to run until midnight at the start of the day heating returns, instead of for ever. If Indigo is not running when that day comes, the house goes back to its Evohome timetable on time instead of staying cold into the winter. Tested on a real controller, which took an end date eight months away.
- Both need RAMSES ESP 1.15.0. With an older RAMSES ESP the summer hold stays permanent, as before, and hand changes are put back as before.

## 1.15.0 — 29 September 2026

- **Every morning at 4am the plugin checks the timetable stored on the Evohome controller against its own plans.** That timetable is what each room goes back to if Indigo stops. If a room differs, the Event Log says where, such as *Dining Room: at 6am on Monday the controller has 16 degrees where the plan has 18*, and you get one Pushover message whenever the list of rooms that differ changes. Nothing is logged when everything matches.
- It uses the timetable RAMSES ESP 1.13.0 reads from the controller each night, and says so when a reading is more than 30 hours old.
- New action and menu item: **Check Evohome Timetable Against the Plans**.

## 1.14.0 — 28 September 2026

- **Timed boosts and the 24-hour Force Heating On last the right time across a clock change.** When the clocks went back, a 1-hour boost would have run for 2 hours and a force-on for 25.
- **Away mode no longer adds up with other modes.** Away with Both out gave 10 degrees (12 instead of 16 in a frost), and Away with Boost gave 16. Both are now ignored while away mode is on.
- **An open window closes the radiator even while away mode is on.** It used to stay at 14 or 16 degrees.
- **Both out leaves an open window's setting alone.** It also no longer made the next check report a window as closed while it was still open.
- **The Boost variable is no longer cancelled by overheat checking.** A room was judged against its normal target, so one warming towards its boosted temperature had its radiator turned down. The Conservatory's extra three degrees could never happen.
- The Bathroom's guest plan at midnight is 16 degrees, like the rest of the night, instead of 10.
- "No overheat-alert email configured" is no longer logged as an error. It only means the alerts go by Pushover alone.
- Old settings from earlier versions that nothing reads are removed once, among them an old weather key stored in plain text.

## 1.13.0 — 28 September 2026

**If Indigo stops, the house goes back to the Evohome timetable.** Each radiator's temperature is now sent for two hours at a time and renewed about once an hour, instead of being held indefinitely. If Indigo, this plugin or RAMSES ESP stops, each radiator goes back to the timetable on the Evohome controller when its time runs out, rather than staying at whatever it was last told - which could have been 8 degrees in January. Tested on the real controller first.

- A new setting chooses how long: 1, 2 (to start with) or 4 hours, or never.
- The summer 8 degree hold is still permanent, so a stopped Indigo in summer cannot switch the heating back on. The En Suite drying run is timed, so it cannot outlast Indigo either.
- Needs RAMSES ESP 1.12.0 or later. With an older one the plugin sends permanent settings as before and says so once.
- A restart during the summer shut-off no longer logs that an empty overheating record was too old to use.

## 1.12.0 — 28 September 2026

Four fixes made before the heating came back on after the summer.

- **Overheating starts fresh after the summer.** The plugin kept last spring's overheating record on disk, with three rooms still marked as having a stuck valve, and a restart would have loaded it back. Every room would have started the season with its radiator turned down, and the plugin would have sent all-clear messages for rooms that were fine. It now clears the record when the shut-off begins, and ignores one more than an hour old.
- **A stopped Ecowitt station is noticed.** The Ecowitt plugin never marks its sensor offline, so a station that had stopped kept its last temperature for ever. On a mild day that would have held every radiator at 8 degrees. A reading that has not changed for 30 minutes is no longer used, and OpenWeatherMap weather more than three hours old is not used either.
- **A room that has gone quiet is left alone.** When the RAMSES ESP gateway stopped from 26 to 31 May, every room kept its last temperature for five days, and the plugin went on acting on them. A room the gateway has not heard from for 45 minutes now keeps its radiator where it is, and the Event Log says so once.
- **The En Suite underfloor heating is not left on.** Three things could leave it running until 10am the next day: the plugin not running at 10am, away mode (the morning schedule still switched it on at 6am), and opening the window while away mode was on. Away mode now stops the morning schedule, and the other two switch it off.

## 1.11.0 — 27 September 2026

A boost, or a timed boost, no longer heats a room with a window or outside door open. Boosting a room with the garden door open only heated the garden. The room keeps its open-window setting instead, so the Dining Room stays at 16 degrees with the garden door open rather than going to 18, and it picks the boost up again as soon as everything is shut.

## 1.10.0 — 27 September 2026

These are the things I found wrong while writing this guide.

- **The Dining Room stays at 16 degrees with a garden window or door open.** That was always meant to happen, but the plugin turned it straight back down to 8 degrees a moment later, so it never did.
- **The Pushover user key setting works.** Overheating alerts go to the key you set, or to the user set up in the Pushover plugin when it is blank. Before, the setting was ignored.
- **Away mode stops the En Suite drying run,** as the settings always said it would. It starts again that morning if away mode is switched off before the finish hour.
- **The drying run only starts when it knows it is cold outside.** With no Ecowitt sensor it used the fallback temperature of 6 degrees after a restart, which is below every limit, so it ran every morning whatever the weather. It now fetches the weather itself during the summer shut-off, and when there is no real reading it waits and says so once a day.
- **The En Suite Morning Cancelled trigger fires when opening the window ends the morning schedule,** as well as at 10am and on a warm morning.
- **A location of 0.0 and 0.0 in the shared settings file counts as not filled in,** so the Latitude and Longitude boxes are used instead of a point in the sea.
- **Empty outdoor record variables fill in.** A Highest or Lowest variable left empty used to stay empty for ever.
- **Toggle Timestamps in Log switches the time on every line** the plugin writes to the Event Log, not just a few of them, and remembers your choice straight away.

## 1.9.2 — 15 September 2026

- **The drying run only starts when it is cold outside,** below 12 degrees to start with. You can change the figure, or choose **No limit**, in the settings. It had been holding the En Suite radiator warm for three and a half hours on a morning that was 16.9 degrees outside at six.
- The plugin asks again every 30 seconds, so a morning that only turns cold at 7am still gets a run, and a run that has started is left to finish when the day warms up.
- The line that starts a run now gives the outdoor temperature, and **Show En Suite Drying Run Status** shows the limit, the temperature now and whether it counts as cold.

## 1.9.1 — 15 September 2026

- **The drying run stands down for the heating season.** From the day normal heating returns, the En Suite's 6am morning schedule looks after the room, and the drying run would otherwise have held it at its own, lower, temperature instead. It picks up again when the next summer shut-off begins, and stands down during a 24-hour **Force Heating On** too.
- It follows the summer shut-off dates in your settings, so moving those moves this with them.
- The 30-minute test run still works all year.
- **Show En Suite Drying Run Status** now says which side of the changeover you are on, and when heating returns.

## 1.9.0 — 12 September 2026

- **New En Suite drying run.** The radiator is held at 22 degrees from 5am to 10am to dry the room out, and stops the moment the window is opened. It runs through the summer shut-off and is not stopped by the mild-weather rules. It drives the radiator only, and never the underfloor heating.
- If the window sensor cannot be read, the run stops and the Event Log says why.
- An optional humidity sensor records how damp the room was at the start and end of each run.
- New menu items and actions to start a 30-minute test run, stop a run and show its status, and two new triggers for a run starting and ending.
- The times, the temperature and the whole feature can be changed in the settings.

## 1.8.2 — 11 September 2026

The plugin carries a note of where its code lives on GitHub, spelt the same way other Indigo plugins spell it. Nothing else changed.

## 1.8.1 — 7 September 2026

The settings window had grown wider than the screen allows, so the help text beside some settings was cut off. The longest help text now sits in its own paragraph, which wraps. No setting or behaviour changed.

## 1.8.0 — 6 September 2026

- **The summer shut-off is announced once,** when it starts, rather than about 21 times a day, and a new line says when it ends.
- **The hourly weather and room table stays out of the Event Log** unless you tick the new **Show the hourly weather and room table in the Indigo Event Log** setting. It is always in the plugin's own daily log, and **Show Full Weather Log** shows the weather report on demand.

## 1.7.4 — 8 August 2026

The **About** item in the Plugins menu opens this project's page. It went nowhere before.

## 1.7.3 — 21 July 2026

- Warnings and errors appear in the Event Log as warnings and errors. Before, they all appeared as ordinary lines.
- Log lines no longer come out with the time printed twice.

## 1.7.2 — 4 July 2026

- A new OpenWeatherMap key or location takes effect as soon as you click Save, rather than after a restart.
- The En Suite underfloor heating is no longer switched back on at a restart during the summer shut-off.
- The overheating records start clean at each summer shut-off, so a room cannot be left marked as alerted all summer.
- Alerts give the real amount a radiator was turned down by.
- Radiator targets keep their half degrees, rather than being rounded to a whole degree.
- The Ecowitt sensors and the solar forecast are no longer looked for by the device numbers from my house.

## 1.7.1 — 3 July 2026

- The plugin's saved files — boost and override timers, the overheating history and the weather — are written in a way that a power cut part-way through cannot spoil, and a spoilt or old one no longer stops the plugin loading.
- An overheating alert no longer fails when there is no outdoor temperature.
- A radiator with no temperature reading is left at its last target for that check, rather than being treated as freezing.
- Door sensors are read the same way as window sensors.
- The OpenWeatherMap key no longer appears in the log when the weather cannot be fetched.

## 1.7.0 — 3 July 2026

- One error in a room, a blank setting or a missing variable no longer stops the heating. Before, one error could stop every room until the plugin was restarted, with the plugin still showing as running.
- Every number in the settings is read carefully, so a cleared or mistyped setting cannot stop the plugin.
- Warnings and errors show in the Event Log as warnings and errors.
- **Start Timed Boost**, **Cancel Timed Boost**, **Run Heating Cycle Now** and **Set Away Mode** can be used as actions without a Heating Controller device.

## 1.6.2 — 10 June 2026

Tidying of the code and an automatic check each time it changes. No change in behaviour.

## 1.6.1 — 7 June 2026

New **Show Summer Shut-off Status** action, so a control page or dashboard can ask for the summer shut-off's state.

## 1.6.0 — 6 June 2026

- **New summer shut-off.** Between two dates you choose, 1 June to 30 September to start with, every radiator is held at 8 degrees and the En Suite underfloor heating is off.
- **Force Heating On (24 hours)** and **Cancel Forced Heating**, as menu items and actions, bring the heating back for a day. The 24 hours carry on after a restart.
- Two new triggers, and a **Summer Shut-off Status** state on the Heating Controller device.

## 1.5.7 — 5 June 2026

A setting holding something other than a number — the Ecowitt device, the location or the fallback temperature — no longer stops the plugin loading. The Pushover alert priority is passed the way the Pushover plugin expects.

## 1.5.6 — 4 June 2026

The heating check's log lines show the time to the thousandth of a second, like the rest of the plugin.

## 1.5.5 — 3 June 2026

The four outdoor temperature record variables are found by name. Before, making one of them again gave it a new number and the plugin logged an error at every check.

## 1.5.4 — 29 May 2026

The hourly report no longer stops for days at a time. It used to wait for a check that landed exactly on the hour, and the checks drift by a few seconds an hour.

## 1.5.3 — 25 May 2026

A behind-the-scenes change to how the plugin looks after its own device. No change in behaviour.

## 1.5.2 — 23 May 2026

Every log line starts with the time to the thousandth of a second, with a menu item to turn that off.

## 1.5.1 — 23 May 2026

A behind-the-scenes change so my home location cannot appear in the code. No change in behaviour.

## 1.5 — 23 May 2026

**The En Suite morning is skipped on a warm morning.** If it is 10 degrees or warmer outside at 6am, the radiator stays down and the underfloor heating stays off until 10am.

## 1.4 — 13 May 2026

- The overheating alert email address and your location can be kept in the shared settings file, with the Configure boxes as a fallback.
- The Ecowitt sensor settings no longer come filled in with the numbers from my house.
- The plugin's triggers work. Before, they never ran.
- A timed boost is no longer cancelled out by a room that is warm from the sun.

## 1.3 — 3 May 2026

- **An Ecowitt outdoor sensor** is the first choice for the outdoor temperature, with OpenWeatherMap behind it.
- **The snow boost,** with its settings.
- **Triggers** for alerts, boosts, snow and the En Suite morning.
- **Show Full Weather Log** in the Plugins menu.

Also since 1.0: a room warm from the sun is shown as **Above Target (solar gain)** and sends no alert, the timed boost is in the Plugins menu, the En Suite morning is no longer mistaken for overheating, and the plugin switches the En Suite underfloor heating and sets its thermostat itself.

## 1.0 — 15 April 2026

First release. My old heating script, rebuilt as a plugin that runs all the time, with the timed boost and the En Suite morning schedule added.

Versions 1.1 and 1.2 are not recorded.
