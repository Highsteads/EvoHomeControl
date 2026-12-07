#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    house_clock.py
# Description: The house clock for test fixtures. The plugin reads a zone's
#              setpointChangedAt, temperatureSeen and lastSeen, and a contact's lastSeen,
#              as Europe/London wall time with no offset. A fixture that writes them from
#              the test machine's own clock is wrong anywhere but London, so those tests
#              failed under TZ=America/Los_Angeles and TZ=Pacific/Auckland. A zone's
#              zoneOverrideUntil is house time too: the plugin reads it as Europe/London
#              since 07-12-2026 (review findings 111 and 118). Times another plugin
#              writes in the Mac's own zone (the Ecowitt lastUpdate) keep the machine's
#              clock.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
STAMP  = "%Y-%m-%d %H:%M:%S"


def house_now():
    """Now on the house clock, naive, as the zone states give it."""
    return datetime.now(LONDON).replace(tzinfo=None)


def house_ago(minutes, fmt=STAMP):
    """The house-clock text for `minutes` ago."""
    return (house_now() - timedelta(minutes=minutes)).strftime(fmt)


def house_epoch(naive):
    """Seconds since the epoch for a naive house-clock time."""
    return naive.replace(tzinfo=LONDON).timestamp()
