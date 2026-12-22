# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""What the GUI's page does when the user is faster than the server, and what it warns of (gui_page.js)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = Path(__file__).parent / "gui_page.js"
NODE = shutil.which("node")
SCENARIOS = re.findall(r"^  async (\w+)\(\) \{$", PAGE.read_text(encoding="utf-8"), re.M)


@pytest.mark.skipif(NODE is None, reason="needs Node.js to run the page's scripts")
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_page(scenario):
    done = subprocess.run(
        [NODE, str(PAGE), scenario], capture_output=True, text=True, encoding="utf-8", timeout=30, check=False
    )
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(NODE is None, reason="needs Node.js to run the page's scripts")
def test_every_scenario_is_found():
    listed = subprocess.run([NODE, str(PAGE)], capture_output=True, text=True, timeout=30, check=False)
    assert listed.stdout.split() == SCENARIOS and SCENARIOS
