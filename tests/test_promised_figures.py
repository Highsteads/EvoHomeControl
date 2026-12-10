#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_promised_figures.py
# Description: The figures the user guide states in words, written out here. Most rule tests
#              build their expected value from the constant under test, so a changed constant
#              passed them all (heating deep review A13, A12 audit T1: BOTH_OUT_OFFSET -3).
#              Change a figure here only together with the guide.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026 16:20 UK
# Version:     1.0

import pytest

import heating_logic as hl

PROMISED = [
    # (constant, value, where the guide says it)
    ("RADIATORS_OFF_TEMP",          8.0,  "how-it-works.md: an open window takes the radiator down to 8 degrees"),
    ("OUTDOOR_TEMP_TRIGGER",        14.0, "how-it-works.md: above 14 degrees outside the radiator goes down to 8"),
    ("WARM_WEATHER_TRIGGER_LOW",    8.0,  "how-it-works.md: one degree comes off above 8 degrees outside"),
    ("WARM_WEATHER_REDUCTION_LOW",  1.0,  "how-it-works.md: one degree comes off above 8 degrees outside"),
    ("WARM_WEATHER_TRIGGER",        9.0,  "how-it-works.md: two degrees come off above 9"),
    ("WARM_WEATHER_REDUCTION",      2.0,  "how-it-works.md: two degrees come off above 9"),
    ("AWAY_TEMP",                   14.0, "how-it-works.md and modes-and-boosts.md: Away holds every room at 14"),
    ("EN_SUITE_AWAY_TEMP",          16.0, "how-it-works.md, modes-and-boosts.md and en-suite.md: Away holds the En Suite at 16"),
    ("BOTH_OUT_OFFSET",             -4,   "how-it-works.md: Both out takes four degrees off"),
    ("CONSERVATORY_DOOR_SHUT_TEMP", 12.0, "how-it-works.md: the shut sliding door holds the Conservatory at 12"),
]


@pytest.mark.parametrize("name, value, where", PROMISED, ids=[p[0] for p in PROMISED])
def test_a_figure_the_guide_promises(name, value, where):
    assert getattr(hl, name) == value, where
