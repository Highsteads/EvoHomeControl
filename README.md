# EvoHome Heating Controller for Indigo

**Runs a Honeywell Evohome house room by room from Indigo, around the clock, with no cloud involved.**

**Version:** 1.36.1 | **Author:** CliveS & Claude | **Needs:** Indigo 2025.2 or later and my RAMSES ESP plugin

**[Read the full guide](https://highsteads.github.io/EvoHomeControl/)** — setting up, how each room's temperature is decided, and what to do when something goes wrong.

---

## What it does

This plugin lets [Indigo](https://www.indigodomo.com) run the heating in a house with **Honeywell Evohome** radiator controls. It reaches the radiators through my [RAMSES ESP](https://github.com/Highsteads/RAMSES_ESP) plugin, which talks to them over their own radio, so nothing goes through Honeywell's servers. Every five minutes it works out the right temperature for each room and sets each radiator to match.

- **Heats each room to its own plan,** with a temperature for every hour of the day, and guest plans for when you have visitors.
- **Follows the weather,** taking a degree or two off as it gets milder outside, turning radiators down above 14 degrees, and adding a little heat when snow is forecast. It reads an Ecowitt weather station if you have one, and OpenWeatherMap if not.
- **Turns a radiator down when its window or door is open,** and back up when it shuts.
- **Stops rooms overheating,** turning a radiator down before the room overshoots, and can send a Pushover message and an email if a room stays well above where it should be. Those messages are switched off in this version.
- **Boosts the living areas,** holding them at 22 degrees for one or two hours, then puts them back.
- **Away and both out modes,** switched by Indigo variables, hold the house at a safe, cheaper temperature.
- **Shuts the heating off for summer** between dates you choose, with a menu item to have it back for 24 hours.
- **Looks after the En Suite** — a warm room from 6am on winter mornings with the underfloor heating on, and a morning drying run on cold summer mornings to deal with wet towels.

## Which houses it works with

I wrote this plugin for my own house. The twelve rooms, the window and door sensors in each one, and each room's temperature for every hour are written into the plugin, using the Indigo device numbers from my house. To use it on another house, those have to be changed in two of the plugin's files, which the guide explains. If editing a Python file is not for you, this plugin is not ready for your house yet.

It needs:

- Honeywell Evohome radiator controls, with my [RAMSES ESP](https://github.com/Highsteads/RAMSES_ESP) plugin working.
- A window or door sensor in Indigo for each window and door you want the heating to watch.
- An OpenWeatherMap API key, for the weather and the snow forecast.
- Optional: an Ecowitt weather station, the Pushover plugin and email set up in Indigo, for the outdoor temperature and the overheating alerts.

## Installing

1. Go to the [Releases page](https://github.com/Highsteads/EvoHomeControl/releases/latest) and download `EvoHomeControl.indigoPlugin.zip`
2. Unzip the downloaded file — you will get `EvoHomeControl.indigoPlugin`
3. Double-click `EvoHomeControl.indigoPlugin` — Indigo will install it automatically

## Setting it up

1. Put your own device and variable numbers into the plugin, and your own hour-by-hour temperatures, as the guide's [Getting started](https://highsteads.github.io/EvoHomeControl/getting-started.html) page explains, then choose **Plugins → EvoHome Heating Controller → Reload**.
2. Open **Plugins → EvoHome Heating Controller → Configure**, fill in your OpenWeatherMap key, your location, your Ecowitt outdoor sensor and the address for alerts, and check the summer shut-off dates — it is on from 1 June to 30 September to start with. Click **Save**.
3. Check the Event Log has no lines about missing devices or variables, and choose **Show Full Weather Log** to see the outdoor temperature the plugin is using.

The [full guide](https://highsteads.github.io/EvoHomeControl/) goes through each step, explains every setting, and covers what to do if something does not work.

## What's new

**v1.36.1** - The plugin now also writes down when a radiator has not shown its new setting yet, so the Heating page of Dashboards 3.110.3 no longer says that a room was turned down while its radiator is still answering. No room is heated any differently.

**v1.36.0** - After every heating check the plugin now writes down why each radiator is set as it is, such as an open window, the sliding door or a mild day, and which rule decides the room after that, so the Heating page of Dashboards 3.110.1 can say so. It also gives the page the rooms a boost warms, the summer shut-off's dates and the En Suite's next warm morning. No room is heated any differently.

**v1.35.10** - A mistyped line in the shared `IndigoSecrets.py` file no longer stops the plugin or shows itself in the Event Log, and the Heating page of Dashboards can say how long a change by hand is held.

**v1.35.9** - With away mode on, the En Suite is held at 16 degrees whatever the weather, and a room whose temperature has stopped arriving while its valve is still heard gets an information line in the Event Log rather than a warning.

**v1.35.8** - The Set Away Mode action now says what Away really does, 14 degrees, or 16 when it is below 3 degrees outside, and the dialog labels are plain text.

**v1.35.7** - The fifth batch of fixes from the heating review. A lower temperature set on a valve or the controller just after the plugin's own setting is always treated as a change by hand again, so a shut Conservatory door wins as it should, and the quiet weather-source lines are written only while debug logging is on.

**v1.35.6** - The fourth batch of fixes from the heating review, which also carries 1.35.5's changes, as that version was held and never installed. A late radio report of an earlier setting can no longer be taken for Evohome holding a room down, so a boost straight after the hourly renewal is sent at once, and a single refused setting in summer no longer leads to a false "cannot reach the radiators" alert.

**v1.35.5** - The third batch of fixes from the heating review. A setting Evohome trims to a room's own limit is no longer taken for a change by hand, a running Timed Boost now survives a restart, a Pushover says so if no radiator setting has got through for two hours, the En Suite floor is told again when it misses an Off, and the weather and timetable reports say each thing once instead of every hour.

**v1.35.4** - The second batch of fixes from the heating review. Outdoor temperatures are now read in the unit the Ecowitt plugin is set to, a missing location no longer leaves every radiator at 8, a failed setting is simply tried again at the next check, the October clock change no longer renews every room at every check, and the overheat rules are timed by the clock and never call a room that is still warming up overheating.

**v1.35.3** - Fixes from a deep review of the heating. A room changed by hand after Cancel Timed Boost now keeps the change for its hour, a window sensor that stops reporting can no longer hold a radiator at 8 for ever, a room with no fresh temperature still follows its plan, and the plugin no longer mistakes a late echo of its own setting for somebody changing it by hand.

**v1.35.2** - Housekeeping only: nothing changes in how the plugin works. The test files moved out of the plugin bundle into the repository's tests folder, so the bundle holds only what Indigo runs. The long version history at the top of plugin.py now lives only in the changelog.

**v1.35.1** - While the Conservatory's sliding door is shut, a temperature set by hand there is not held, however it was set. The room goes back to its 12 degrees at the next check. In 1.35.0 a change made through Indigo, the Home app or a dashboard still kept its hour.

**v1.35.0** - A radiator turned up or down by hand, on its valve, at the Evohome controller or in the Evohome app, now goes back to its plan after an hour, the same as one changed through Indigo. Until now such a change lasted until the room's plan next changed, and a permanent one stayed for good. The setting is now called **Hold a temperature set by hand for (minutes)**. The Conservatory also goes straight back to its plan if it is changed that way while its sliding door is shut.

**v1.34.2** - The hourly "SNOW FORECAST" line no longer appears in the Event Log. The daily log file still records it.

**v1.34.1** - The "Snow forecast detected" line in the Event Log now appears once when snow comes into the forecast, not every five minutes while it stays there. The heating boost itself is unchanged.

**v1.34.0** - A gentler overheat rule is on trial in the Dining Room and at the Living Room Door radiator. Those two get their target and are left alone; the setting is lowered by 1 degree only after half an hour well above target, with no 45-minute wait.

**v1.33.0** - The En Suite morning is 22 degrees, up from 20, and the overheat rule leaves it alone between 6am and 10am. That rule had been turning the radiator down to 14 for 45 minutes as soon as the room reached its target, which was shower time.

**v1.32.0** - The Boost variable now follows the same rules as a timed boost: every boosted room is held at 22 degrees for as long as Boost is `yes`. A room that is already warm is no longer turned down, a mild day outside or both-out mode does not lower it, and a temperature set by hand before Boost was switched on is replaced by it.

**v1.31.1** - The En Suite underfloor heating is back to 6am and 14 degrees, which is all a floor that only takes the chill off the tiles needs. The two settings from 1.31.0 stay.

**v1.31.0** - The En Suite underfloor heating's start time and temperature are now settings.

**v1.30.0** - A timed boost now holds its rooms at 22 degrees for the whole hour or two. A room that is already warm is no longer turned down during the boost, and a temperature set by hand before the boost started is replaced by it. Only an open window or outside door, away mode and the Conservatory's shut sliding door still stop a room being boosted.

**v1.29.0** - The plugin now records which rooms it is leaving alone because somebody set them by hand, and until when, so that my Dashboards plugin (3.72.0 or later) can show it on each radiator tile.

**v1.28.0** - A temperature you set from the Indigo client, the Home app or a dashboard is now held for an hour and then the room goes back to its plan. It used to be held until the plan next changed, which could be two minutes or most of a day. A new setting, **Hold a temperature set through Indigo for**, changes the length, and 0 brings back the old rule.

**v1.27.1** - The log line *Radiator settings are reaching Evohome again* now waits until the Evohome controller has taken a setting. It used to appear as soon as RAMSES ESP accepted one to send, which could be while the controller still could not be reached.

**v1.27.0** - For the first 90 minutes after a room's target steps down, such as at the evening set-back, the room is compared with the target it had before, because it is still at the temperature it was heated to. A new setting changes the wait. The overheating alerts, which are still switched off, now say how long the radiator has really been turned down.

**v1.26.0** - During a timed boost the plugin records, after each heating check, what each boosted room was asked for and why a room got less. Dashboards 3.70.0 shows this on its Heating page.

**v1.25.10** - Boost now starts within a second or two instead of waiting up to five minutes for the next heating check. A boosted room that is still below 22 degrees is no longer held back by the coasting from its normal plan. A room that is genuinely too warm, has a window open or is in away mode is still not boosted.

**v1.25.9** - A room that is too warm with its radiator already turned down no longer sends a Pushover message, an email or an all-clear. It is logged and still shows in the overheat status.

**v1.25.8** - The warning about settings that could not be sent timed now names the right RAMSES ESP version: 1.15.0 for the summer hold and the hold after Cancel Timed Boost.

**v1.25.7** - The three remaining half-minute checks (the En Suite window, the timetable check, and windows and doors) now report a lasting fault once instead of every 30 seconds.

**v1.25.6** - A temperature set by hand is now held for the right length of time on the nights the clocks change.

**v1.25.5** - A damaged setpoint cache file is no longer ignored without a word. The plugin says so once, keeps a copy of the file, and starts afresh.

**v1.25.4** - A fault in one of the half-minute checks (the En Suite morning or drying run, a boost or force-on running out) no longer stops the heating. It is logged once, the heating carries on, and the plugin says when the check works again.

**v1.25.3** - If RAMSES ESP cannot take the summer hold or the hold after Cancel Timed Boost, the plugin now says so once rather than for every radiator every five minutes, and tries again every 15 minutes.

**v1.25.2** - With the RAMSES ESP plugin stopped, radiator settings are no longer logged as sent when nothing could send them; the plugin says once that they are not reaching Evohome and tries again each cycle.

**v1.25.1** - One failed radiator command (RAMSES ESP restarting, say) no longer leaves every room on permanent settings until a restart; timed settings are tried again every 15 minutes, and a second failure is reported too.

**v1.25.0** - Fixes from a joint review with RAMSES ESP. A setting the gateway could not send is no longer counted as sent, an overheating radiator stays turned down for at least 45 minutes, a room still too warm after being turned down now sends an alert (a stuck valve looks the same as sun), the alert quotes the right numbers, the clocks going back no longer confuse it, and the morning timetable check names what it could not check and tries again.

**v1.24.0** - Timed boost and the Boost variable now set the boosted rooms to 22 degrees, not a set number of degrees above the schedule. That covers the Dining Room, Hall Kitchen, Living Room Door and Living Room Front, and the Conservatory too. The Conservatory is boosted only while its sliding door is open. With the door shut it is held at 12 degrees, as before. An open garden window or garden door still stops its boost. The Conservatory now takes the timed boost as well as the global Boost.

**v1.23.0** - Cancel Timed Boost now sets all twelve radiators to 12 degrees, holding each room until its next scheduled temperature change. The holds survive a plugin restart. Starting a new timed boost clears them. Open-window protection still takes priority, and a boost that expires naturally returns to the normal schedule.

**v1.22.1** — Morning targets are one degree lower for the Bathroom, Bedroom 2, Hall Bedroom and both Living Room radiators from 5am to noon, and the Dining Room from 6am to noon. The En Suite, guest plans and the rest of the day stay as before.

**v1.22.0** — An open window or outside door now turns its room's radiator down within about half a minute, whatever else is going on, including a temperature set by hand. The Bathroom's window is watched again.

**v1.21.0** — The En Suite underfloor heating is now turned on and off through its thermostat. The switch that powers the thermostat stays on, so the thermostat can always be reached.

**v1.20.0** — The En Suite is warmed to 20 degrees from 6am to 10am every day for the morning shower, whatever the weather. It used to be 22, and was skipped altogether when it was 10 degrees or more outside.

**v1.19.0** — A room you turn up or down through Indigo, the Home app or a dashboard is now left alone until its plan next changes, the same as a change made at the Evohome controller, a valve or the app. Until now the plugin put it back within five minutes.

**v1.18.1** — An open En Suite window switches the underfloor heating off within 30 seconds, even when the radiator is being left alone, and the clocks going back no longer confuse how old a room's reading is (best with RAMSES ESP 1.17.0).

**v1.18.0** — Fixes from an independent review: a room whose temperature has stopped updating is left alone (needs RAMSES ESP 1.16.0), an overheating alert that does not get through is tried again, and a missed 10am, an old snow forecast and the 1 hour setting no longer cause trouble.

**v1.17.0** — The En Suite drying run now looks at the room as well as the weather: it starts when the room is below 19 degrees, or when it is cold outside, and never when the room is already warm.

**v1.16.1** — On a morning too warm for the En Suite drying run, the Event Log now says so once, with the outdoor temperature.

**v1.16.0** — A room somebody changes by hand, at the Evohome controller, on a valve or in the app, is left alone until its plan next changes. The summer hold now ends by itself on the day heating is due back, even if Indigo is not running. Needs RAMSES ESP 1.15.0.

**v1.15.0** — Every morning the plugin checks the timetable on the Evohome controller against its own plans, and tells you if a room differs. Needs RAMSES ESP 1.13.0.

**v1.14.0** — Timed boosts and Force Heating On last the right time across a clock change. Away mode no longer adds up with Boost or Both out, and an open window closes the radiator while away. The Boost variable is no longer cancelled by overheat checking. Also a guest-plan fix, and old settings removed.

**v1.13.0** — If Indigo stops, the house goes back to the Evohome timetable: each radiator's temperature is sent for two hours at a time and renewed about hourly, instead of being held indefinitely. The summer hold stays permanent. Needs RAMSES ESP 1.12.0.

**v1.12.0** — Fixes made before the heating came back on. Last spring's overheating record is cleared rather than reloaded, a stopped Ecowitt station or a quiet radiator zone is noticed instead of trusted, and the En Suite underfloor heating is no longer left on by away mode, an open window or the plugin being stopped at 10am.

**v1.11.0** — A boost no longer heats a room with a window or outside door open. The room keeps its open-window setting, so the Dining Room stays at 16 degrees with the garden door open instead of going to 18, and picks the boost up again once everything is shut.

**v1.10.0** — The Dining Room now really does stay at 16 degrees with a garden window or door open, instead of dropping to 8. Overheating alerts go to the Pushover user key you set, away mode stops the En Suite drying run, and the drying run no longer starts on a morning it cannot tell is cold.

**v1.9.2** — The En Suite drying run only starts when it is colder outside than a limit you choose, 12 degrees to start with, or **No limit**. A morning that only turns cold at 7am still gets a run, and **Show En Suite Drying Run Status** shows the limit against the temperature now.

Every version is listed in the [version history](https://highsteads.github.io/EvoHomeControl/changelog.html).

## Authors & licence

Vibed into existence by **CliveS**, who knew what he wanted, argued until he got it, and tested it on a real house. Typed at inhuman speed by **Claude** (Anthropic), who mostly did as it was told.

© 2026 CliveS · [MIT licence](LICENSE) — copy it, fork it, bend it, break it, fix it, ship it. If it breaks, you get to keep both pieces.
