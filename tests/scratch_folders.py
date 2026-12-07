#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    scratch_folders.py
# Description: One scratch folder for the whole test run, inside the system's temporary
#              folder ($TMPDIR on a Mac), removed when the run ends. It stands in for the
#              Indigo install folder the stubs report and holds every file a test writes,
#              so no test writes to /tmp or to a fixed path (review 07-12-2026, finding 153).
# Author:      CliveS & Claude Opus 5.5
# Date:        07-12-2026
# Version:     1.0

import atexit
import os
import shutil
import tempfile

_ROOT = tempfile.mkdtemp(prefix="evohome-tests-")
atexit.register(shutil.rmtree, _ROOT, ignore_errors=True)

# What a stub's indigo.server.getInstallFolderPath() answers.
INSTALL_FOLDER = os.path.join(_ROOT, "install")
os.makedirs(INSTALL_FOLDER, exist_ok=True)


def scratch_dir(prefix="t-"):
    """A new empty folder inside the run's scratch folder."""
    return tempfile.mkdtemp(prefix=prefix, dir=_ROOT)


def scratch_path(name, prefix="t-"):
    """A path for a file called `name` in a new empty scratch folder."""
    return os.path.join(scratch_dir(prefix), name)
