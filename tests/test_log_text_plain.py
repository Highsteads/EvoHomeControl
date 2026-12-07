#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_log_text_plain.py
# Description: The text the plugin writes to the Event Log, Pushover and email is plain
#              ASCII (the house rule; the pound sign is written as the escape "£"),
#              and the En Suite morning lines say what is true at the hour they are
#              written, not a fixed "6am" or "10am" (review 07-12-2026, finding 55).
#              No Indigo server is needed.
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import ast
import io
import pathlib
import tempfile
import tokenize
import types
import unittest
from unittest import mock

import plugin as plugin_mod
import test_fixes_1_12 as t12
from test_fixes_1_12 import hl

SERVER_PLUGIN = pathlib.Path(plugin_mod.__file__).resolve().parent


def _docstring_lines(tree):
    lines = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                lines.update(range(first.lineno, first.end_lineno + 1))
    return lines


def _non_ascii_strings(path):
    """Every string literal outside a docstring that holds a character above 127."""
    src  = path.read_text(encoding="utf-8")
    docs = _docstring_lines(ast.parse(src))
    kinds = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
    found = []
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if (tok.type in kinds and tok.start[0] not in docs
                and any(ord(c) > 127 for c in tok.string)):
            found.append(f"{path.name}:{tok.start[0]}: {tok.string[:60]}")
    return found


class TestTheTextIsAscii(unittest.TestCase):

    def test_there_is_code_to_check(self):
        names = {p.name for p in SERVER_PLUGIN.glob("*.py")}
        self.assertIn("plugin.py", names)
        self.assertIn("heating_logic.py", names)

    def test_no_string_the_plugin_builds_carries_a_non_ascii_character(self):
        found = []
        for path in sorted(SERVER_PLUGIN.glob("*.py")):
            found.extend(_non_ascii_strings(path))
        self.assertEqual(found, [])

    def test_the_check_can_fail(self):
        """A guard that proves a negative must first prove it can fail."""
        with tempfile.TemporaryDirectory() as folder:
            sample = pathlib.Path(folder) / "sample.py"
            sample.write_text('def f():\n    """Docstrings may say 20°C."""\n'
                              '    return "[Summer] In-season — heating normal"\n',
                              encoding="utf-8")
            found = _non_ascii_strings(sample)
        self.assertEqual(len(found), 1)
        self.assertIn(":3:", found[0])


class TestTheMorningLinesSayWhatIsTrue(unittest.TestCase):
    # Borrow the fixture, not the tests: subclassing would run them all twice.
    _F       = t12.TestEnSuiteFloorHeating
    setUp    = _F.setUp
    tearDown = _F.tearDown
    _plugin  = _F._plugin
    _at      = _F._at

    def _said(self, p):
        lines = []
        with mock.patch.object(plugin_mod, "_log",
                               side_effect=lambda msg, **k: lines.append(msg)):
            p._check_en_suite_morning()
        return [line for line in lines if line.startswith("[EnSuiteMorning]")]

    def test_a_morning_that_starts_at_eight_does_not_say_six(self):
        p = self._plugin()
        p.weather = types.SimpleNamespace(get_outdoor_temp=lambda: 5.0)
        self._at(8)
        said = self._said(p)
        self.assertTrue(p.store["en_suite_morning_active"])
        self.assertEqual(said, [
            "[EnSuiteMorning] The morning schedule has started: the En Suite is held at "
            f"{hl.EN_SUITE_MORNING_TEMP:g} degrees until 10am."])

    def test_a_morning_found_running_in_the_afternoon_does_not_say_ten(self):
        p = self._plugin(store={"en_suite_morning_active": True})
        self._at(15)
        said = self._said(p)
        self.assertFalse(p.store["en_suite_morning_active"])
        self.assertEqual(said, [
            "[EnSuiteMorning] The morning schedule has ended, so the En Suite goes back "
            "to its plan and its floor heating is turned off."])

    def test_an_early_floor_names_its_own_start_hour(self):
        p = self._plugin()
        self._at(5)
        with mock.patch.object(hl, "floor_start_hour", return_value=4):
            said = self._said(p)
        self.assertTrue(p.store.get("en_suite_floor_early"))
        self.assertEqual(said, [
            "[EnSuiteMorning] The floor heating is on early, from "
            f"{plugin_mod._hour_words(4)}, ahead of the 6am morning schedule."])


class TestTheBoostLinesArePlain(unittest.TestCase):

    def _plugin(self, lockout):
        p = plugin_mod.Plugin.__new__(plugin_mod.Plugin)
        p.store = {}
        p._summer_lockout_active = lambda: lockout
        p._save_state = lambda: None
        p._fire_event = lambda *a, **k: None
        return p

    def _said(self, p, hours):
        lines = []
        rooms = {"Dining Room", "Hall Kitchen", "Conservatory"}
        with mock.patch.object(plugin_mod, "_log",
                               side_effect=lambda msg, **k: lines.append(msg)), \
                mock.patch.object(plugin_mod.schedules, "TIMED_BOOST_ROOMS", rooms,
                                  create=True), \
                mock.patch.object(plugin_mod, "_local_clock", return_value="18:30"):
            p._start_timed_boost(hours)
        return lines

    def test_a_started_boost_says_how_long_when_and_which_rooms(self):
        self.assertEqual(self._said(self._plugin(lockout=False), 2), [
            "[TimedBoost] A 2-hour boost has started and ends at 18:30. Rooms: "
            "Conservatory, Dining Room and Hall Kitchen."])

    def test_a_boost_in_the_summer_shut_off_says_why_it_is_ignored(self):
        self.assertEqual(self._said(self._plugin(lockout=True), 1), [
            "[TimedBoost] Ignored, because the whole-house summer shut-off is on. Use "
            "'Force Heating On (24h)' first if you need heat now."])


if __name__ == "__main__":
    unittest.main()
