#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_xml_labels_plain.py
# Description: Heating deep review batch A7 (07-12-2026): every label in the bundle's
#              XML is plain ASCII, and the Away option in Set Away Mode says what Away
#              does, 14 degrees, or 16 when it is below 3 degrees outside.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026 UK
# Version:     1.0

import glob
import os
import xml.etree.ElementTree as ET

import heating_logic as hl

SERVER_PLUGIN = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..",
    "EvoHomeControl.indigoPlugin", "Contents", "Server Plugin"))


def _xml_files():
    files = sorted(glob.glob(os.path.join(SERVER_PLUGIN, "*.xml")))
    assert files, "no XML found in the bundle"
    return files


def test_every_xml_file_in_the_bundle_is_ascii():
    for path in _xml_files():
        with open(path, encoding="utf-8") as fh:
            for number, line in enumerate(fh, 1):
                assert line.isascii(), f"{os.path.basename(path)}:{number} is not ASCII"


def test_the_away_option_says_both_away_temperatures():
    root = ET.parse(os.path.join(SERVER_PLUGIN, "Actions.xml")).getroot()
    action = root.find(".//Action[@id='setAwayMode']")
    option = action.find(".//Field[@id='awayActive']/List/Option[@value='true']")
    text = option.text
    assert f"{hl.AWAY_TEMP:g} degrees" in text
    assert f"{hl.AWAY_TEMP + 2.0:g} below 3 degrees outside" in text
    assert f"En Suite always {hl.EN_SUITE_AWAY_TEMP:g}" in text
