#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_secrets_file.py
# Description: IndigoSecrets.py is typed by hand and holds passwords. A value with no
#              quotes round it, or a quote left open, is a fault Python reports by printing
#              the line. Until 1.35.10 that report was not caught, so the plugin did not
#              start, the heating was not looked after, and the password went into the Event
#              Log. Every file here is made up, in a folder of its own, and every value in
#              one has "MadeUp" in it: that word must reach nothing the plugin says. No test
#              here can read a real IndigoSecrets.py.
# Author:      CliveS & Claude Opus 5.6
# Date:        23-12-2026
# Version:     1.0

import ast
import os
import subprocess
import sys
import textwrap

import pytest
from conftest import REPO_ROOT, SERVER_PLUGIN
from test_weather_location import _startup_plugin

GOOD = 'OWM_API_KEY = "MadeUpKey1"\nPUSHOVER_USER_TOKEN = "MadeUpUser"\n'

# What was typed on the last line, the kind of fault it is, and its line.
SLIPS = {
    "no quotes":           ('OVERHEAT_ALERT_EMAIL = MadeUpPass99\n', "NameError", 3),
    "a quote left open":   ('OVERHEAT_ALERT_EMAIL = "MadeUpPass99\n', "SyntaxError", 3),
    "a quote in it":       ('OVERHEAT_ALERT_EMAIL = "MadeUp"Pass99"\n', "SyntaxError", 3),
    "a curly quote":       ('OVERHEAT_ALERT_EMAIL = \u201cMadeUpPass99\u201d\n', "SyntaxError", 3),
    "a wrong indent":      ('  OVERHEAT_ALERT_EMAIL = "MadeUpPass99"\n', "IndentationError", 3),
    "a bracket left open": ('LOGINS = {"192.0.2.5": ("MadeUpUser", "MadeUpPass99")\n', "SyntaxError", 3),
    "a word as a number":  ('LATITUDE = float("MadeUpPass99")\n', "ValueError", 3),
    "a file it wants":     ('from MadeUpPass99 import thing\n', "ModuleNotFoundError", 3),
    "an exit":             ('exit("MadeUpPass99")\n', "SystemExit", 3),
    "a comma left out":    ('LOGINS = [("192.0.2.5", "MadeUpPass99") ("192.0.2.6", "MadeUpPass98")]\n', "TypeError", 3),
    "a fault of its own":  ('raise type("MadeUpPass99", (Exception,), {})\n', "an error", 3),
}


@pytest.fixture
def written(tmp_path, monkeypatch):
    """Write a made-up IndigoSecrets.py and have it be the one found: every folder that
    holds one is taken off the path first."""
    import secrets_file
    monkeypatch.setattr(sys, "path", [str(tmp_path)] + [
        p for p in sys.path if not os.path.exists(os.path.join(p or ".", "IndigoSecrets.py"))])
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setitem(secrets_file._last, "problem", "")
    monkeypatch.delitem(sys.modules, "IndigoSecrets", raising=False)

    def write(text):
        (tmp_path / "IndigoSecrets.py").write_text(text, encoding="utf-8")
        return secrets_file
    yield write
    sys.modules.pop("IndigoSecrets", None)      # what a test loaded must not outlive it


@pytest.mark.parametrize("name", SLIPS)
def test_a_slip_is_told_by_its_kind_and_line_and_never_by_its_text(name, written, capfd):
    last, kind, line = SLIPS[name]
    m = written(GOOD + last)
    assert [m.secret("OWM_API_KEY"), m.secret("LATITUDE", None)] == ["", None]
    assert m.problem().startswith(f"IndigoSecrets.py cannot be read: {kind} at line {line}.")
    said = capfd.readouterr()
    for what in (m.problem(), said.out, said.err):
        assert "MadeUp" not in what


def test_the_hint_fits_the_two_common_slips(written):
    m = written(GOOD + SLIPS["no quotes"][0])
    m.secret("OWM_API_KEY")
    assert "no quotes round it" in m.problem()
    m._last["problem"] = ""
    written(GOOD + SLIPS["a quote left open"][0])
    m.secret("OWM_API_KEY")
    assert "A quote, a bracket or a comma" in m.problem()


def test_a_sound_file_gives_its_values_and_a_missing_name_blanks_no_other(written):
    m = written(GOOD)
    assert m.secret("OWM_API_KEY") == "MadeUpKey1" and m.secret("PUSHOVER_USER_TOKEN") == "MadeUpUser"
    assert m.secret("OVERHEAT_ALERT_EMAIL") == "" and m.secret("LATITUDE", None) is None
    assert m.problem() == ""


def test_no_file_at_all_is_not_a_fault(written):
    import secrets_file
    assert secrets_file.secret("OWM_API_KEY") == "" and secrets_file.problem() == ""


def test_a_fault_with_no_line_gives_no_advice_about_one(written, tmp_path):
    m = written("")
    (tmp_path / "IndigoSecrets.py").write_bytes(b'OWM_API_KEY = "MadeUp\0Pass99"\n')
    assert m.secret("OWM_API_KEY") == ""
    assert m.problem() == "IndigoSecrets.py cannot be read: SyntaxError."


def test_a_file_with_a_slip_is_read_once(written, tmp_path):
    ran = tmp_path / "ran"
    m = written(f'open({str(ran)!r}, "a").write("x")\nOWM_API_KEY = MadeUpPass99\n')
    assert [m.secret(n) for n in ("OWM_API_KEY", "PUSHOVER_USER_TOKEN", "LATITUDE")] == ["", "", ""]
    assert ran.read_text() == "x" and "line 2" in m.problem()


def test_code_in_the_file_that_fails_when_it_is_asked(written):
    m = written("def __getattr__(name):\n    raise KeyError('MadeUpPass99')\n")
    assert m.secret("OWM_API_KEY") == "" and "MadeUp" not in m.problem() and m.problem()


# ---------------------------------------------------------------------------
# The plugin itself
# ---------------------------------------------------------------------------

def _loaded(tmp_path, text):
    """plugin.py loaded in a process of its own beside `text` as IndigoSecrets.py."""
    (tmp_path / "IndigoSecrets.py").write_text(text, encoding="utf-8")
    code = textwrap.dedent(f"""
        import sys, types
        sys.dont_write_bytecode = True
        sys.path[:0] = [{str(tmp_path)!r}, {SERVER_PLUGIN!r}, {os.path.join(REPO_ROOT, "tests")!r}]
        sys.path.append("/Library/Application Support/Perceptive Automation")     # after the made-up one
        import conftest
        del sys.modules["IndigoSecrets"]                    # the stand-in of the other tests
        import plugin
        print("READ", [plugin._SECRETS_OWM_KEY, plugin._SECRETS_PUSHOVER_KEY,
                       plugin._SECRETS_OVERHEAT_EMAIL, plugin._SECRETS_LATITUDE, plugin._SECRETS_LONGITUDE])
        print("SAYS", plugin.secrets_problem())
    """)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60,
                          cwd=SERVER_PLUGIN, encoding="utf-8", errors="replace")


def test_the_plugin_loads_with_a_slip_in_the_file_and_shows_none_of_it(tmp_path):
    r = _loaded(tmp_path, GOOD + SLIPS["no quotes"][0])
    assert r.returncode == 0, r.stderr[-300:]
    assert "READ ['', '', '', None, None]" in r.stdout
    assert "SAYS IndigoSecrets.py cannot be read: NameError at line 3." in r.stdout
    assert "MadeUp" not in r.stdout + r.stderr


def test_the_plugin_reads_a_sound_file(tmp_path):
    r = _loaded(tmp_path, GOOD + "LATITUDE = 51.5\nLONGITUDE = -0.1\n")
    assert "READ ['MadeUpKey1', 'MadeUpUser', '', 51.5, -0.1]" in r.stdout, r.stderr[-300:]
    assert "SAYS \n" in r.stdout


@pytest.mark.parametrize("line", [
    'OWM_API_KEY = "MadeUp\\dKey"',                                # a backslash
    'OWM_API_KEY = "MadeUpKey"\nODD = "MadeUp" is "MadeUpPass99"',
    'LOGINS = [("192.0.2.5", "MadeUpPass99")\n ("192.0.2.6", "MadeUpPass98")]',
    'LOGINS = ["MadeUpPass99"] ["MadeUpPass98"]',
])
def test_a_warning_of_pythons_own_is_not_printed(line, tmp_path):
    """Python prints the line for these as a warning, before it runs any of it, and for
    the first two there is no fault to tell. pytest would catch a warning, so each is
    loaded in a process of its own."""
    r = _loaded(tmp_path, line + "\n")
    assert r.returncode == 0 and r.stderr == "", "something was printed"
    fault = "LOGINS" in line
    assert ("SAYS IndigoSecrets.py cannot be read: TypeError at line" in r.stdout) == fault
    assert ("READ ['MadeUp" in r.stdout) != fault
    assert "MadeUp" not in r.stdout.split("SAYS", 1)[1]


def test_the_start_puts_pythons_warnings_back(written):
    """Only this one file is read in silence."""
    import warnings
    before = list(warnings.filters)
    written(GOOD).secret("OWM_API_KEY")
    assert warnings.filters == before


@pytest.mark.parametrize("problem,errors", [("IndigoSecrets.py cannot be read: NameError at line 3.", 1), ("", 0)])
def test_the_plugin_starts_all_the_same_and_says_so_once(plugin_mod, indigo_mod, monkeypatch, hl, problem, errors):
    said = []
    monkeypatch.setattr(plugin_mod, "_log", lambda message, level="INFO": said.append((message, level)))
    monkeypatch.setattr(plugin_mod, "secrets_problem", lambda: problem)
    p = _startup_plugin(plugin_mod, indigo_mod, monkeypatch, {"owmLatitude": "53.5", "owmLongitude": "-1.25"})
    p.startup()
    red = [m for m, level in said if level == "ERROR"]
    assert len(red) == errors
    assert not errors or (problem in red[0] and "Configure" in red[0])
    assert (p.weather.lat, p.weather.lon) == (53.5, -1.25), "what Configure holds is used"
    assert any("ready" in m for m, _ in said)


def test_nothing_else_in_the_bundle_reads_the_file_for_itself():
    """A second reader would bring the old fault back with it."""
    for name in sorted(os.listdir(SERVER_PLUGIN)):
        if not name.endswith(".py") or name == "IndigoSecrets_example.py":
            continue
        with open(os.path.join(SERVER_PLUGIN, name), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert node.module != "IndigoSecrets", name
            if isinstance(node, ast.Import):
                assert "IndigoSecrets" not in [a.name for a in node.names], name
