# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The GUI's scripts parse. A syntax error stops the whole page at "Loading…", and no Python test sees it."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from proofmass_check.gui.runs import TITLES

STATIC = Path(__file__).parents[1] / "src" / "proofmass_check" / "gui" / "static"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="needs Node.js to parse JavaScript")
@pytest.mark.parametrize("script", sorted(p.name for p in STATIC.glob("*.js")))
def test_the_script_parses(script):
    """0.4.0 shipped app.js with an apostrophe inside a single-quoted string, and the GUI never loaded."""
    checked = subprocess.run([NODE, "--check", str(STATIC / script)], capture_output=True, text=True, check=False)
    assert checked.returncode == 0, checked.stderr


def test_the_page_loads_every_script():
    """A script that index.html does not load leaves its functions undefined, and the page stops where it calls one."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert sorted(re.findall(r'<script src="([^"]+)"', page)) == sorted(p.name for p in STATIC.glob("*.js"))


def test_the_page_orders_every_check_and_scenario():
    """The matrix's columns follow ORDER in app.js: a check or scenario missing from it would come last."""
    found = re.search(r"^const ORDER = (\[[^\]]*\]);", (STATIC / "app.js").read_text(encoding="utf-8"), re.M | re.S)
    assert json.loads(found.group(1).replace("'", '"')) == list(TITLES)
