---
title: Modes and boosts
nav_order: 4
---

# Modes and boosts

Most of the modes are Indigo variables, so anything in Indigo can switch them — a schedule, a trigger, a control page button, or a presence sensor. The plugin reads them at every heating check. It ignores spaces and capitals, and takes `yes`, `true`, `on` or `1` as on for every one of them, so ` True ` and `yes` both switch on away mode. None of them has any effect during the [summer shut-off](summer-shut-off.md), when the heating check does not run.

## Away

For when the house is empty for days at a time.

Set the **Away** variable to `true`, or use the **Set Away Mode** action, and every room is held at 14 degrees, or 16 degrees when it is below 3 degrees outside, to keep the house safe from frost. The En Suite is held at 16 degrees whatever the weather. A room that is overheating is still turned down, and an open window or door still takes its radiator down to 8 degrees, as does a day above 14 degrees outside. Boost and Both out make no difference while away mode is on. Set it back to `false`, or run **Set Away Mode** with **Inactive (resume schedule)**, and the rooms go back to their plans.

The **Set Away Mode** action runs a heating check straight away, so the change happens within 30 seconds rather than at the next check.

## Both out

For a few hours out, when the house will need to be warm again soon.

Set the **Both out** variable to `yes` and every room's target drops by four degrees. Set it to `no` to go back to normal. It does not change a room with a window or door open, a room turned down for mild weather, or anything while away mode is on.

## Guests

- Set the **Bedroom 2 guest** variable to `true` and Bedroom 2 follows its guest plan, a degree or two warmer, and may go up to 18 degrees rather than 16.
- Set the **Bedroom 3 guest** variable to `true` and Bedroom 3 follows its guest plan.
- Either one also puts the Bathroom on its guest plan, which is warmer from 5am to 10am and cooler the rest of the day.

## Boost

Set the **Boost** variable to `yes` and the living areas are heated to 22 degrees until you set it back to `no`. Unlike a timed boost it has no end of its own, so if it is left at `yes` for more than four hours the Event Log says so once, as a warning. That waits while away mode is on, because Away beats the boost:

| Room | Boosted to |
|---|---|
| Conservatory | 22 degrees, only while its sliding door is open |
| Dining Room | 22 degrees |
| Hall Kitchen | 22 degrees |
| Living Room Door | 22 degrees |
| Living Room Front | 22 degrees |

The Conservatory's sliding door decides it. Shut, the Conservatory is held at 12 degrees and is not boosted. Open, it is boosted, unless one of its garden windows or its garden door is open.

The bedrooms, Bathroom, En Suite, Hall Bedroom and Utility Room are not boosted.

A boosted room is set to 22 degrees and stays there for as long as Boost is `yes` (1.32.0). A room that is already warm is not turned down, because its valve shuts by itself at 22 degrees, and a mild day outside or both-out mode does not lower it either. A room is not boosted while away mode is on.

A temperature you set by hand before switching Boost on is replaced by the boost. One you set by hand while Boost is on is left alone for its usual hold time.

A room with a window or outside door open is not boosted either. It keeps its open-window setting, so the Dining Room stays at 16 degrees with the garden door open, and goes back to its boosted temperature once everything is shut.

## Timed boost

A timed boost sets the **Conservatory** (only while its sliding door is open), **Dining Room**, **Hall Kitchen**, **Living Room Door** and **Living Room Front** to 22 degrees for one hour or two, then ends by itself. Start it from **Plugins → EvoHome Heating Controller → Start Timed Boost (1 hour)** or **(2 hours)**, or from the actions of the same names, which you can put on a control page button.

- **Cancel Timed Boost** ends it early and sets all twelve radiators to 12 degrees until each room's next scheduled temperature change. The hold survives a restart. It gives way as a plan would: an open window or door still takes a room down to 8 degrees, a temperature set by hand after the cancel is left alone for its usual hold time and the room then goes back to its plan, and switching away mode on, setting Boost to `yes` or starting a new timed boost ends the hold in every room. A room whose plan has no temperature changes resumes its plan at midnight.
- If RAMSES ESP refuses one of those 12-degree settings, the Event Log says so once, the next heating checks try again, and the Event Log says when it gets through.
- With no timed boost running, **Cancel Timed Boost** changes nothing and says so in the Event Log. With the summer shut-off or away mode on, it ends the boost without the 12-degree hold, because those decide the rooms then.
- When a boost runs out by itself, the Event Log names the rooms that go back to their plans. It gives no temperatures, because what each room gets turns on away mode, guests, its windows, any temperature set by hand and the overheat rule, which the next heating check works out.
- A timed boost carries on after the plugin or Indigo restarts, as long as its time has not run out.
- It does not start during the summer shut-off. Use **Force Heating On (24 hours)** first if you need the heat.

The boost starts within a second or two: the radiators are sent their new temperature straight away, a few seconds apart. Every boosted room is set to 22 degrees and stays there until the boost ends, by the same rules as the Boost variable above (1.30.0). A room that is already warm is not turned down, because its valve shuts by itself at 22 degrees, and a mild day outside or both-out mode does not lower it either.

Three things stop a room being boosted: a window or outside door open in that room, away mode, and, for the Conservatory, its sliding door being shut.

A temperature you set by hand before starting the boost is replaced by the boost. One you set by hand while the boost is running is left alone for its usual hold time.

The boost does not stack on top of the Boost variable. After each heating check the plugin saves what each boosted room is set to, and for a room that is not boosted the reason, which the Dashboards Heating page shows room by room. From 1.36.0 that page names the rooms beside its Boost buttons as well.

## Snow boost

When OpenWeatherMap forecasts snow or freezing rain in the next 12 hours, one degree is added to every room, and the Event Log says so. You can change the extra, the number of hours ahead it looks, or switch it off, in the [settings](settings.md). The **Snow Forecast Detected** trigger runs when snow first appears in the forecast.

This needs an OpenWeatherMap key, because an Ecowitt station does not forecast.
