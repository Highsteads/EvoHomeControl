---
title: How it works
nav_order: 3
---

# How it works

You do not need to know all of this to use the plugin. It is here so you can tell why a room is at the temperature it is.

## The heating check

Every five minutes, or every 10 or 15 if you choose, the plugin runs a heating check. It reads the outdoor temperature and the mode variables, works out the right temperature for each of the twelve rooms in turn, and sends any change to that room's radiator through the RAMSES ESP plugin.

It sets each radiator to a target for two hours at a time — Evohome calls this a **temporary override** — and renews it once less than an hour is left (half way through with the one-hour setting), so while the plugin runs, the timetable in your Evohome controller does not run those radiators. If Indigo or the plugin stops, each radiator goes back to that timetable within two hours. You can change the two hours, or choose to hold the last setting indefinitely, in the [settings](settings.md). The summer 8 degree hold runs until the day heating returns, so it ends by itself even if Indigo has stopped.

## Morning targets

Morning targets are one degree lower for the Bathroom, Bedroom 2, Hall Bedroom and both Living Room radiators from 5am to noon, and the Dining Room from 6am to noon. The En Suite, guest plans and the rest of the day stay as before.

## Changing a room by hand

You can still change a room the ordinary Evohome way, at the controller, on a radiator valve's wheel or in the app, and the plugin will not undo it straight away. RAMSES ESP tells the plugin who made each change, and a room changed by hand is left alone for an hour from the moment it was changed. Then the plugin puts it back on its plan, even if the change was a permanent one (1.35.0). The Event Log says when a room is being left alone, giving the time such as *until 2:05pm*, and when it comes back. Opening a window or outside door in that room still turns its radiator down, and ends the setting made by hand.

The same goes for a room changed through Indigo itself, from the Indigo client, the Home app or a dashboard. The plugin remembers what it has sent each room in the last 15 minutes, up to six settings, and keeps that record across a restart, so a late reply to one of its own earlier settings is not taken for a person's change. A reply counts as the plugin's own only when its temperature, the kind of setting and its end time all match what was sent, so a person's timed setting at the same temperature is still theirs. A change through Indigo to any other temperature must be somebody else's, and it gets the same hour.

The controller can report a room's new temperature a little before it says who changed it, and a change on a radiator valve may only ever come through that first way. Either way the plugin leaves the room alone meanwhile, and times the hour from when it first saw the new temperature.

A radiator can also have its own highest temperature, set on the Evohome controller. When the plugin asks for more than that, the controller sets the highest it allows and reports it a few seconds later. The plugin recognises that answer as its own setting, not a change made by hand, so the room is not left alone for an hour. It needs RAMSES ESP 1.19.5 or later, which marks that answer as coming from Indigo. A lower figure set on the valve or the controller is always a change made by hand, and so is a permanent setting. The Event Log says once that the room is held at no more than that temperature, and the plugin does not send the same setting again at every check.

The **Hold a temperature set by hand for** setting changes the hour. With 0 a change lasts until the room's plan next changes, or midnight if that is sooner, and a room set permanently at the controller is then left alone until somebody puts it back on its timetable, for example by pressing **Auto** on the controller.

The Conservatory has one more rule. While its sliding door is shut, a change made by hand is not held at all, wherever it was made: the room goes back to 12 degrees at the next check, or to 8 during the summer shut-off. Only a sensor that says the door is shut counts. One that cannot be read is not taken as shut, so the room follows its plan and is not boosted, and the Event Log says so.

Because that timetable is the fallback, the plugin checks it every morning at 4am against its own plans, room by room, using the copy RAMSES ESP reads from the controller each night. If a room differs, the Event Log says where, once a day, and you get one Pushover message, which is not sent again while the same rooms differ in the same way. If none of the radiators carries a timetable, which needs RAMSES ESP 1.13.0 or later, the Event Log says so once a day.

Between heating checks, the plugin looks every 30 seconds at the things that need a quicker answer: a boost or a 24-hour override running out, the En Suite's 6am start and 10am finish, and the En Suite window during a drying run.

If one room fails — a radiator missing from Indigo, say — the other rooms are still done. The Event Log names the room and the fault once, rather than at every heating check, and says when the room is being checked again ([troubleshooting](troubleshooting.md)). If a radiator has no temperature reading, or its temperature has not been reported for 45 minutes, the plugin does not use the reading it has. The room follows its plan and every other rule, away mode, boosts, temperatures set by hand and the Conservatory's door included, and the radiator valve holds that setting by its own sensor. Only the overheat rule needs the room's temperature, so it is left out, and a turn-down it had made is lifted. The plugin says so once in the Event Log, and again once the room is reporting. While RAMSES ESP still hears the room's radiator valve (within the last 45 minutes, and none of the room's valves called silent), that line is plain information, because the controller has only left the room out of its broadcast for a while. When the valve has gone quiet too, or RAMSES ESP cannot say, it is a warning, and a warning follows the information line if the valve goes quiet later. With RAMSES ESP 1.16.0 or later this goes by the time of the last temperature report, and with 1.17.0 or later by a count of seconds that the clocks going back in October cannot confuse. Older versions can only say when anything was last heard from the room, and the controller keeps sending its setpoints even when the temperature has stopped.

If a whole heating check fails, the Event Log gives the error once, with the detail needed to find it, and says when the checks work again. The next check comes at the usual time, not straight away. A fault in the hourly report, the weather, the snow forecast or the plugin's own log files does not stop the rooms being done.

If RAMSES ESP is stopped, or refuses the settings, nothing can reach the radiators. The Event Log says so once, and each heating check tries again. When every setting has been refused for two hours, with refusals still coming at least every hour and a half, you get one Pushover message, and an email to the overheat alert address if one is set, saying the heating cannot reach the radiators, and one more when settings get through again. A restart in between sends neither again. Meanwhile each radiator goes back to the Evohome controller's own timetable once its last setting runs out.

## How each room's temperature is decided

**An open window or outside door comes first and beats everything else.** If one of a room's windows or outside doors is open, its radiator goes down to 8 degrees, whatever else is going on: a temperature set by hand, a boost, the En Suite morning or drying run, the Conservatory's sliding-door rule, or a reading that is missing or out of date. The plugin looks at the windows and doors every 30 seconds and runs a heating check as soon as one opens or shuts, so this happens within about half a minute. A temperature set by hand does not come back when the window shuts. The room goes back to its plan, and the Event Log says so when it happens. The one exception is the Dining Room, which has no window of its own and watches the conservatory's: it goes down to 16 degrees rather than 8, unless away mode is on or it is mild outside.

A window or door counts as open only when its sensor says so. A sensor that is missing or switched off in Indigo, that zigbee2mqtt reports offline, or that has not been heard from for more than 13 hours is not trusted, because a sensor whose battery died with the window open would otherwise hold that room at 8 degrees for ever. The room then keeps its heating as if the window were shut, and the Event Log says so once for each sensor and again when it reports. 13 hours lets a slow sensor, one that checks in about every four hours when nothing moves, miss three check-ins. The 13-hour check needs zigbee2mqtt's last seen setting switched on, so the sensor has a last seen time.

Otherwise, the plugin starts from the room's plan and works down this list. Where two things apply, the one lower down the list changes the answer the one above gave.

1. **The room's plan.** The temperature for this hour from `schedules.py`, or the guest plan when that room has a guest.
2. **The weather.** One degree comes off above 8 degrees outside, and two above 9. When snow is forecast, a little is added — one degree to start with.
3. **Bedroom limits.** Bedroom 1, Bedroom 2 and the Utility Room go no higher than 16 degrees, or 18 for Bedroom 2 when it has a guest. Bedroom 3, which holds my computers, goes no higher than 14.
4. **Overheating.** If the room is too warm, its radiator is turned down, and nothing below this in the list changes that. A boosted room, and the En Suite during its morning schedule, are not turned down. The section below explains it.
5. **The room's own rule.** The Conservatory is held at 12 degrees while its sliding door is shut, and an overheating Conservatory with its door shut is not set above 12 either. The En Suite has its [morning schedule and drying run](en-suite.md).
6. **Away.** Away mode sets every room to 14 degrees, or 16 when it is below 3 degrees outside. The En Suite gets 16 whatever the weather.
7. **Mild weather.** Above 14 degrees outside, the radiator goes down to 8 degrees. A boosted room, the Conservatory while its shut sliding door holds it at 12, and the En Suite's morning schedule and drying run are the exceptions.
8. **Boost.** The Boost variable or a timed boost sets the boosted rooms to 22 degrees, and beats overheating, mild weather and both out. Only an open window or outside door, away mode and the Conservatory's shut sliding door stop it. See [modes and boosts](modes-and-boosts.md).
9. **Both out.** Takes four degrees off, except while away mode is on, when it is mild outside, and for a boosted room, an overheating room, the Conservatory held at 12 by its sliding door and the En Suite's drying run.

The answer is rounded to the nearest half degree, which is as fine as Evohome goes, and kept between 8 and 30 degrees.

## Which sensors each room watches

| Room | Windows and doors it watches |
|---|---|
| Bathroom | The bathroom window |
| Bedroom 1, Bedroom 2, Bedroom 3 | Each bedroom's window |
| En Suite | The En Suite window |
| Conservatory | The two garden windows and the garden door, and its sliding door |
| Dining Room | The two garden windows and the garden door |
| Living Room Front, Living Room Door | The two living room windows |
| Utility Room | The utility room window and door |
| Hall Bedroom, Hall Kitchen | None |

## Stopping a room overheating

A radiator is still warm for a while after its valve shuts, so a room that is heated right up to its target will overshoot. The plugin watches how quickly each room is warming, and turns the radiator down by six degrees, never below 12, when the room:

- is more than a quarter of a degree above its target, or
- is warming fast and is almost at its target, or
- is still warming and is within a set margin of its target — half a degree for most rooms, up to 0.8 of a degree for the rooms that overshoot most, and none for the Bathroom and En Suite.

It turns the radiator back up once the room has stopped warming and settled back near its target, and only after it has been turned down for at least 45 minutes, so a valve is not opened and shut every few minutes. If the room falls a whole degree below its target before then, it turns the radiator back up at once.

A room's target can already be 12 degrees or less, such as a night plan of 12 on a mild night. There is then nothing lower to turn it down to, so the plugin leaves the setting at the target rather than raising it to 12. The room still counts as over its target: the log says it is **Above target** with **nothing lower to set**, and the room is shown in the overheat status.

A room turned down while it is still warming and below its target is not overheating. The plugin's log calls that an **Early cut** and says the room is **still warming**, and the room is not listed as overheating.

If a room is still above its target 15 minutes after its radiator was turned down, the warmth is probably coming from the sun or from inside the house. The plugin's log calls that **Above Target (solar gain)** rather than **Overheat**. Nothing tells the plugin whether the valve really closed, though. Since 1.25.9 it writes that to the log and the overheat status, and sends no message (see below).

Every one of these times is measured by the clock. A window or door that opens or shuts asks for an extra heating check, and so do a boost and a settings save, but an extra check does not shorten any of them.

### The gentler rule, on trial

Since 1.34.0 the Dining Room and the Living Room Door radiator use a gentler rule instead. They get their target and are left alone, because the valve closes by itself when the room reaches its setting. Only when a room has been more than 1.5 degrees above its target for half an hour, timed from the first reading over that line, is the setting lowered, by 1 degree and never below 12. It goes back as soon as the room is within half a degree of target. A reading back under the line starts the half hour again, and so does a boost. The half hour also counts time the plugin was stopped, so a room that was over the line before a restart and is still over after it is lowered at the first check, which does no harm because the cut is only 1 degree. The trial is to see whether those rooms hold a steadier temperature than they did with the 45 minute turn-down.

### Overheating alerts

Since 1.25.9 these are switched off. A room is only counted as overheating after its radiator has been turned down, and it can stay warm for hours after that, so the messages were almost always about a room that was cooling. The plugin now logs one line instead, saying how far over its target the room is, and shows the room in the overheat status. It sends no Pushover message, email or all-clear. A room six degrees or more over its target, or one still getting warmer, could have a valve stuck open, so the line asks for the valve and its batteries to be checked. A room six degrees over is logged as a warning. To switch the messages back on, set `ALERT_WHEN_RADIATOR_DOWN = True` in `overheat_monitor.py`. The rest of this section describes what happens when they are on.

If a room is six degrees or more above its target, or four degrees or more above it for six hours by the clock, the plugin sends a Pushover message and an email to warn that a radiator valve may be stuck. The message gives the target the room was judged against, including a boost, and the setting the radiator was actually turned down to. The message says how long the radiator has been turned down. When that has been 15 minutes or more, it says the warmth may be the sun or a valve stuck open, and goes at normal priority rather than high. It does not send one when it is above 12 degrees outside. For the first 90 minutes after a room's target steps down by a degree or more (the evening set-back, a boost ending), the room is compared with the target it had before the step, because it is still at the temperature it was heated to. A room that is well above that earlier target as well is still reported. For half a day after the step, a room that is no warmer than its earlier target is not reported by the six-hour rule either, because it has only not cooled yet. The **Wait after a room's target drops** setting changes that time, and the wait does not count towards the six hours. If the target stepped down in the last six hours, the message says when. If neither the Pushover message nor the email gets through, the plugin logs an error and tries again every 30 minutes until one does, or until the room settles. Once the room has been back to normal for 30 minutes, an all-clear follows.

Bedroom 3 is left out of the alerts, because its computers keep it warm whatever the radiator does.

## The outdoor temperature

The plugin takes the outdoor temperature from the first of these it can read:

1. Your **Ecowitt outdoor sensor**, if you have set one, unless **Force OWM temperature** is ticked. A reading that has not changed for 30 minutes is not used, because the station has probably stopped.
2. **OpenWeatherMap**, which the plugin asks for the weather at most once every 15 minutes. Weather more than three hours old is not used.
3. The **Fallback temperature** in the settings, 6 degrees to start with.

OpenWeatherMap also supplies the forecast the snow boost looks at, and the wind, cloud and sunrise details in the hourly report. The report names the source the temperature really came from. When OpenWeatherMap's weather is more than three hours old, the report says how old it is and leaves its conditions out, rather than showing them as the weather now.

The Event Log says once when the house moves onto the fallback temperature, at most once every 30 minutes, and once when a real reading comes back. If the house moves onto the fallback again within those 30 minutes and stays there for half an hour, the Event Log says so then. The moves in between are written only while debug logging is on. A missing OpenWeatherMap key, or weather that cannot be fetched, is said once, again if the reason changes, and once more when the weather comes through again. The highest and lowest outdoor temperatures the plugin records come from real readings only, never from the fallback.

During the [summer shut-off](summer-shut-off.md) the heating check stops, and so does the plugin's asking OpenWeatherMap for new weather.

## What goes in the logs

The Indigo Event Log only has the things worth knowing about: a boost starting and ending, the En Suite schedule and drying run starting and finishing, the summer shut-off starting and ending, the underfloor heating going off for an open window, the overheating alerts, and any warning or error.

Everything else goes to the plugin's own daily files, which are kept for 14 days:

- `radiator_` followed by the date — once an hour, a full report of the weather, the temperature records, which modes are on, and a line for every room with its temperature, its plan and what the plugin did. In between, a line whenever an open window or door, overheating or the En Suite changes a room.
- `changes_` followed by the date — one line for every change to a radiator's target, with the reason, such as **Window opened** or **Schedule step up**.

They are in your Indigo folder, such as `Indigo 2025.2`, under `Preferences`, `Plugins`, `com.clives.indigoplugin.evohomecontrol`, `logs`.

After every heating check the plugin also writes `heating_page.json`, one folder up from the logs: what it set each radiator to and why, the rule that decides the room once that has passed, the rooms a timed boost warms, the summer shut-off's dates, and when the En Suite's warm morning and its floor heating are next due. A room that is over its plan has "warm" as its reason, with the rule behind it beside it. For a radiator that does not show its new setting yet, it adds since when it has been asked for it. The Heating page of my Dashboards plugin (3.110.1 or later) reads it. The heating itself never does.

If you have Indigo variables named `solcast_today_kwh` and `solcast_tomorrow_kwh`, the hourly report shows those solar forecasts as well.
