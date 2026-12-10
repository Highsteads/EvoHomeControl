---
title: When something goes wrong
nav_order: 11
---

# When something goes wrong

Each section starts with what you see, then what it means and what to do.

## The log says a required variable or device is missing

When it starts, the plugin checks that each radiator and mode variable it knows about is in Indigo. A line such as **Missing required device: Bathroom TRV** means the number for it in `heating_logic.py` does not match anything in your Indigo.

- On a new install, this is expected until you have fitted the plugin to your house — see [Getting started](getting-started.md).
- If it was working before, check whether that device or variable has been deleted and made again, which gives it a new number. Put the new number in `heating_logic.py` and choose **Plugins → EvoHome Heating Controller → Reload**.

## The log says "No overheat-alert email configured"

Neither the **Overheat alert email** setting nor the shared settings file has an address. Fill one in, or ignore it if you do not want the alerts by email. The heating is not affected.

## The log says "There is no OpenWeatherMap API key"

The plugin has no OpenWeatherMap key. The heating still runs on your Ecowitt sensor, or on the **Fallback temperature** if you have no Ecowitt sensor, but there is no snow forecast. Add the key in the settings or the shared settings file. The plugin says this once, not at every heating check.

## The log says fetching the weather from OpenWeatherMap failed

The plugin asked OpenWeatherMap for the weather and got no usable answer, and the line gives the reason. It keeps the weather it already had, and tries again at each heating check. It says so once, again if the reason changes, and *The weather is being fetched from OpenWeatherMap again* once it works. Weather more than three hours old is not used for the outdoor temperature.

## The log says the Ecowitt outdoor sensor is offline, or its reading is not used

The plugin cannot read your Ecowitt outdoor sensor, so it takes the outdoor temperature from OpenWeatherMap instead, or the **Fallback temperature** when OpenWeatherMap has none. It says so at most once every 30 minutes. Check the Ecowitt plugin and the station. If the station will be out of action for a while, tick **Force OWM temperature** in the settings.

## The log says the Ecowitt outdoor reading has not changed for so many minutes

Your Ecowitt outdoor sensor has stopped updating, so the plugin takes the outdoor temperature from OpenWeatherMap instead, or the fallback. The Ecowitt plugin still shows the device as online, which is why the plugin goes by how old the reading is. Check the Ecowitt station and its plugin.

## The log says the heating works from the fallback temperature

Neither the Ecowitt sensor nor OpenWeatherMap has given an outdoor temperature, so every room's weather adjustment uses the **Fallback temperature** from the settings, 6 degrees to start with. The line says so once, and another line says when a real reading comes back. If the reading keeps coming and going, the warning is given at most once every 30 minutes, and once more if the fallback is then in use for half an hour without a break. The outdoor records are not changed while the fallback is in use. Look at the lines just before it for the reason, such as an Ecowitt sensor that is offline and an OpenWeatherMap fetch that failed.

## The log says no temperature has been reported for a zone

The room's temperature has not been reported for more than 45 minutes, so its temperature may be out of date and the plugin does not use it. The room follows its plan and every rule except the overheat one, and the radiator valve holds that setting by its own sensor. If RAMSES ESP still hears that room's radiator valve, the line is plain information, not a warning: the controller sometimes leaves a room out of its broadcast for a few hours (the Conservatory does), and nothing needs doing. It turns into a warning if the valve goes quiet too. When every room says so at once, the RAMSES ESP gateway has stopped: check that plugin and its gateway. When one room says so, check that radiator's valve and its batteries. The plugin says once in the Event Log when the room is reporting again. Just after RAMSES ESP is updated to 1.16.0, each room says it has not reported a temperature yet, until the controller next sends them a few minutes later.

## The log says a room's controller timetable does not match its plan

Every morning at 4am the plugin compares the timetable stored on the Evohome controller with its own plan for each room. That timetable is what a room goes back to if Indigo stops, so the two should agree. The line says the first time of day where they differ, such as *Dining Room: at 6am on Monday the controller has 16 degrees where the plan has 18.* Somebody may have changed the timetable on the controller or in the Evohome app. Write the plans to the controller again, or change the plan to match. Each difference is logged once a day, not at every retry. You also get one Pushover message when the list of rooms that differ, or how they differ, changes, and not again for the same differences.

## The log says RAMSES ESP has not read the Evohome timetable

The rooms named have no timetable reading from the last 30 hours, so they could not be checked. RAMSES ESP reads them at 3:15am. Check that RAMSES ESP is running and its gateway is online, or use its **Read Evohome Timetables Now** menu item. When none of the radiators carries a timetable at all, the log says so once a day: the check needs RAMSES ESP 1.13.0 or later. While any room could not be checked, the plugin checks again every hour that day, so a reading that arrives later in the morning is still checked. A room with no timetable reading at all is named in its own line, and if no room could be checked the log says so, rather than saying the timetables match.

## The log says radiator settings are not reaching Evohome

RAMSES ESP could not send the plugin's settings, and the line gives its reason, such as *the gateway is offline* or *the gateway is not hearing the Evohome controller*. Nothing was sent, so the plugin does not treat the rooms as changed, and it tries every room again each cycle. It says this once, and once more when the Evohome controller has taken a setting again, which it judges from the room showing the temperature that was sent. Check the RAMSES ESP plugin and its gateway.

If every setting has been refused for two hours, you also get a Pushover message titled *The heating cannot reach the radiators*, and an email to the overheat alert address if one is set. Meanwhile the rooms follow the Evohome controller's own timetable, so open windows, away mode and boosts no longer change them. One more message, *The heating can reach the radiators again*, follows when a setting gets through. If the plugin stops trying, because no room needs a new setting for an hour and a half, the spell ends quietly before any message goes, as it can in summer.

## The log says Evohome holds a radiator at no more than so many degrees

That radiator has its own highest temperature set on the Evohome controller, and the plugin asked for more. The controller set the highest it allows. This is not a fault, and the plugin does not treat it as a change made by hand. If you want the room warmer, raise that radiator's limit on the controller. The line is given once for each room and temperature, and again if the room is held back once more after reaching the temperature sent or being set to another.

## Every radiator is at 8 degrees

Check whether the summer shut-off is on — choose **Plugins → EvoHome Heating Controller → Show Summer Shut-off Status**. If it is and you want heat, choose **Force Heating On (24 hours)**, or change the dates in the settings.

If the shut-off is not on, it is probably more than 14 degrees outside, which turns the radiators down. **Show Full Weather Log** shows the outdoor temperature the plugin is using.

## One room is colder than its plan says

Look at the plugin's own daily log for that room — the [How it works](how-it-works.md) page says where to find it. The last column says what the plugin did and why, such as **Window open**, **Overheat** or **Outdoor >14.0degC**, each followed by **(valve closed)**. A window sensor that shows open when the window is shut will keep that room cold.

## A room shows "Above Target (solar gain)"

The room is warmer than its target although its radiator has been turned down for 15 minutes or more. Usually the warmth is from the sun or from inside the house. But a radiator valve stuck open, or one with flat batteries, looks exactly the same, and nothing tells the plugin whether the valve really closed. The overheating alerts are off unless you have switched them on (see [How it works](how-it-works.md)), so the plugin logs one line instead. If the room is six degrees or more over its target, or is still getting warmer, that line asks you to check the valve and its batteries. With the alerts switched on, a room that stays too warm for six hours gets an alert at normal priority, saying both.

## The log says the zone gives no temperature reading

The RAMSES ESP plugin has no temperature reading for that radiator. The plugin does not guess one: the room follows its plan and every rule except the overheat one, and the radiator valve holds that setting by its own sensor. It says so once, and again when the zone reports. It usually sorts itself out within a few minutes. If it goes on, look at the RAMSES ESP plugin and the radiator's batteries.

## The log says a window or door sensor has not reported, is offline or has never said whether it is open

The plugin cannot trust that sensor, so it does not take its window or door as open, and the room keeps its heating as if it were shut. For the Conservatory's sliding door the room follows its plan, neither held at 12 degrees for a shut door nor boosted for an open one. Check the sensor's battery and that zigbee2mqtt can see it. The Event Log says when it reports again. A sensor is not trusted once it has not been heard from for 13 hours. Most window sensors check in every few hours even when nothing moves, and 13 hours lets a slow one miss a few check-ins, but one that only reports when it opens or shuts would be counted as not reporting after 13 quiet hours.

## The log says the En Suite floor heating thermostat has still not reported Off

The plugin turned the underfloor heating off, at 10am, for away mode or at the end of an early start, and sent the off again at each heating check, no more than once every ten minutes, but the thermostat never reported that it was off. After six tries it stops sending and says so once, because the floor may still be heating. Check the thermostat and its power switch. It starts again the next time the floor is turned on or off.

## The log says the En Suite floor heating is kept off until the window sensor reports again

The plugin cannot read the En Suite window sensor, so it cannot see an open window, and the underfloor heating stays off until it can. The 6am morning still warms the radiator. Check the window sensor in Indigo and in zigbee2mqtt.

## The log says the heating cycle failed

Something went wrong in the heating check itself. The line gives the error, followed by the detail needed to find it, which is what to send if you ask for help. The plugin tries again at the next heating check rather than straight away, gives the error again only if it changes, and says *The heating cycle is working again* once it does.

## The log says a room could not be checked

Something went wrong while the plugin worked out one room, and the other rooms carried on. The line gives the error and the detail needed to find it, which is what to send if you ask for help. Until the fault clears the room may not be set at all, so its window, away and boost rules stop. Its last setting runs out after the time chosen in **If Indigo stops, radiators go back to the Evohome timetable after**, and the room then follows the timetable on your Evohome controller. With **Never** it keeps the last setting instead. The plugin tries the room again at every heating check, gives the error again only if it changes, and says the room *is being checked again* once it works.

## The log says the plugin's saved state could not be read

The file in which the plugin keeps a running timed boost, a summer force-on, the Cancel Timed Boost holds and the En Suite morning and drying run, so that they carry on after a restart, was damaged. The plugin starts without it and keeps a copy beside it as plugin_state.json.unreadable, in the plugin's folder under Indigo's Preferences. Start again anything that should still be running. On a first start there is no such file, and nothing is said.

## The log says the Boost variable has been set to yes for more than 4 hours

The Boost variable has no end of its own, unlike a timed boost, so the plugin mentions it once when it has been on that long. While it is on, the boosted rooms stay at their boost temperature and are not turned down when they get too warm. Set it back to `no` once you no longer want the boost.

## Cancel Timed Boost did nothing

No timed boost was running, so there was nothing to cancel, and the Event Log says so.

## A timed boost is "Ignored, because the whole-house summer shut-off is on"

A timed boost does not start during the summer shut-off. Choose **Force Heating On (24 hours)** first, then start the boost.

## The drying run did not happen

Choose **Plugins → EvoHome Heating Controller → Show En Suite Drying Run Status**. It shows each thing that decides whether a run starts:

- **Season** — the drying run only runs during the summer shut-off.
- **Outdoor** — **too mild** means it was not colder than your limit.
- **Window shut** — **False** means the window was open or its sensor could not be read.
- **Cancelled** — a date means the window was opened during a run that day, so it will not run again until tomorrow.

## The log says "The drying run is held off because..."

The plugin cannot be sure the En Suite window is shut — its sensor is missing, disabled, offline, owned by a stopped plugin, or has never reported. Until it can read the sensor, it will not hold the radiator warm. Check the window sensor in Indigo.

## Save in the settings marks a box and will not close

A box that takes a number or a device ID holds something the plugin cannot use, such as a minus number of minutes, a word, or a device ID that no Indigo device has. The note beside the box says what it needs. Put it right, or clear a device ID box, and click Save again.

## An overheating alert did not reach my phone

Since 1.25.9 the plugin sends no overheating alerts at all unless `ALERT_WHEN_RADIATOR_DOWN` is set to `True` in `overheat_monitor.py` (see [How it works](how-it-works.md)). If you have switched them on, read on.

- Check the Pushover plugin is installed and enabled. If it is not, the Event Log says **Pushover plugin not available**.
- Alerts go to the **Pushover user key** in the settings, or to the user set up in the Pushover plugin when that is blank. Check the key is the one on your Pushover account page.
- No alert is sent when it is above 12 degrees outside.

## The hourly room table is not in the Event Log

That is how it starts. Tick **Show the hourly weather and room table in the Indigo Event Log** in the settings, or choose **Show Full Weather Log** to see the weather report once. The table is always in the plugin's own daily log.

## The outdoor records say "no record yet" or the log has errors updating them

The four record variables are missing. [Getting started](getting-started.md) lists their names. A Highest or Lowest variable that is empty, or holds something other than a number, counts as having no record yet, and the next outdoor reading fills it.

## Still stuck?

Choose **Plugins → EvoHome Heating Controller → Show Plugin Info**, copy the lines it writes to the Event Log, and post them on the [Indigo forum](https://forums.indigodomo.com) with a description of what you see. You can also [raise an issue on GitHub](https://github.com/Highsteads/EvoHomeControl/issues).
