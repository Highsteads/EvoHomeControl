#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    secrets_file.py
# Description: The one place in this plugin that reads IndigoSecrets.py, the file people
#              type passwords and keys into by hand. A slip in it (a value with no quotes
#              round it, a quote not closed) is a NameError or a SyntaxError, not the
#              ImportError of a file that is not there, and Python's own report of either
#              shows the line, password and all. So that report never leaves this module:
#              a fault is told as its kind and its line number, and the plugin goes on
#              with what its Configure dialog holds.
#              Nothing here needs Indigo, and nothing here is about this plugin: the same
#              file serves any plugin that reads IndigoSecrets.py.
# Author:      CliveS & Claude Opus 5.6
# Date:        23-12-2026
# Version:     1.0

import importlib
import os
import sys
import warnings

NAME        = "IndigoSecrets"
FILE        = NAME + ".py"
SECRETS_DIR = "/Library/Application Support/Perceptive Automation"
if SECRETS_DIR not in sys.path:
    sys.path.insert(0, SECRETS_DIR)

_LOOK_FOR = {
    "NameError":        " A value there probably has no quotes round it.",
    "SyntaxError":      " A quote, a bracket or a comma is probably missing there or just above "
                        "it, or a quote is a curly one.",
    "IndentationError": " The line probably starts with spaces it should not have.",
}

# What was wrong at the last reading, or "". A file with a slip in it is read once, not
# once for every value wanted from it.
_last = {"problem": ""}


def _line(exc):
    """The line of IndigoSecrets.py that `exc` came from, 0 when it gives none."""
    line = 0
    if isinstance(exc, SyntaxError) and os.path.basename(str(exc.filename or "")) == FILE:
        line = exc.lineno or 0
    step = exc.__traceback__
    while step is not None:
        if os.path.basename(step.tb_frame.f_code.co_filename) == FILE:
            line = step.tb_lineno
        step = step.tb_next
    return line


def _words(exc):
    """What is wrong with the file, in words that hold none of it.

    Never str(exc), exc.text or a traceback: the first quotes the value of an unquoted
    password, and the other two the whole line."""
    line = _line(exc)
    kind = type(exc).__name__ if type(exc).__module__ == "builtins" else "an error"
    return (f"{FILE} cannot be read: {kind}"
            + (f" at line {line}.{_LOOK_FOR.get(kind, '')}" if line else "."))


def _module():
    """IndigoSecrets.py as a module, or None when there is no such file (an install that
    keeps everything in Configure) or it has a fault in it, which problem() then tells."""
    ready = sys.modules.get(NAME)
    if ready is not None:
        return ready
    if _last["problem"]:
        return None
    try:
        # Python also prints the line as a warning, with or without a fault in it: for a
        # backslash in a password, or a comma left out between two logins.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return importlib.import_module(NAME)
    except BaseException as exc:                        # an exit() in it must not end the plugin
        if not (isinstance(exc, ModuleNotFoundError) and exc.name == NAME):
            _last["problem"] = _words(exc)
    return None


def secret(name, default=""):
    """One value from IndigoSecrets.py, or `default` when the file or the name is not
    there, or the file cannot be read. One missing name never blanks another."""
    try:
        return getattr(_module(), name, default)
    except Exception as exc:                            # code in the file, run as the name is asked for
        _last["problem"] = _words(exc)
        return default


def problem():
    """What was wrong with the file when it was read, or ""."""
    return _last["problem"]
