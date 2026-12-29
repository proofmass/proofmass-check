# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The GUI's scripts parse. A syntax error stops the whole page at "Loading…", and no Python test sees it."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from proofmass_check import rules
from proofmass_check.gui import report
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


def test_the_lab_quotes_the_numbers_of_the_rules():
    """The Lab's entries explain the rules, so a number that changes in rules.py changes there too."""
    found = re.search(r"^const LAB_RULES = \{([^}]*)\};", (STATIC / "lab.js").read_text(encoding="utf-8"), re.M)
    quoted = {name: float(value) for name, value in re.findall(r"(\w+): ([\d.]+)", found.group(1))}
    assert quoted == {name: getattr(rules, name) for name in quoted} and len(quoted) == 16


def test_the_lab_quotes_the_steps_of_the_engines():
    """Read from the engines' files, not imported: an engine's module needs its engine."""
    script = (STATIC / "lab.js").read_text(encoding="utf-8")
    quoted = dict(re.findall(r"(\w+): (\d+)", re.search(r"^const LAB_STEPS = \{([^}]*)\};", script, re.M).group(1)))
    steps = {}
    for engine in ("physx", "newton"):
        source = (Path(rules.__file__).parent / "engines" / f"{engine}.py").read_text(encoding="utf-8")
        above, _, below = re.search(r"^STEP = ([\d.]+)( / (\d+))?", source, re.M).groups()
        steps[engine] = round(float(below or 1) / float(above))
    assert {name: int(value) for name, value in quoted.items()} == steps | {"isaacsim": round(1 / rules.SPEED_DT)}


def test_the_lab_names_checks_that_exist():
    script = (STATIC / "lab.js").read_text(encoding="utf-8")
    named = {name for names in re.findall(r"checks: \[([^\]]*)\]", script) for name in re.findall(r"'(\w+)'", names)}
    assert named and named <= set(TITLES)


def test_the_page_loads_every_style_the_shared_one_first():
    """proofmass.css comes first, so that app.css can change one of its rules for the GUI."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'<link rel="stylesheet" href="([^"]+)"', page) == ["proofmass.css", "app.css"]
    assert sorted(p.name for p in STATIC.glob("*.css")) == ["app.css", "proofmass.css"]


def test_colours_are_only_in_the_shared_style():
    """A colour typed again in another style would stay behind when the shared one changes."""
    app = (STATIC / "app.css").read_text(encoding="utf-8")
    for name, css in (("app.css", app), ("report.py", report._CSS)):
        rules = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        assert re.findall(r"#[0-9A-Fa-f]{3,8}\b|\b(?:rgb|hsl)a?\(", rules) == [], name
        used = set(re.findall(r"var\((--[a-z-]+)", rules)) - set(re.findall(r"(--[a-z-]+):", rules))
        assert used <= set(_shared_colours()) | {"--mono", "--sans", "--shadow"}, name


def _shared_colours() -> dict[str, str]:
    css = (STATIC / "proofmass.css").read_text(encoding="utf-8")
    return dict(re.findall(r"(--[a-z-]+):(#[0-9A-F]{6});", css))


def _contrast(a: str, b: str) -> float:
    """The contrast of two colours as WCAG 2 counts it, from 1 to 21."""

    def luminance(colour):
        parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    dark, light = sorted((luminance(a), luminance(b)))
    return (light + 0.05) / (dark + 0.05)


def test_the_text_has_enough_contrast():
    """WCAG 2 asks for 4.5:1 for small text: on the page, in tables, under their heads and in verdicts."""
    colours = _shared_colours()
    text = ("fg", "muted", "dim", "accent", "ok", "bad", "warn")
    pairs = [(t, on) for t in text for on in ("bg", "raised", "sunk")]
    pairs += [("ok", "ok-bg"), ("bad", "bad-bg"), ("fg", "warn-bg")]
    pairs += [("on-fill", "fill"), ("raised", "bad"), ("bg", "fg")]
    ratios = {(t, on): round(_contrast(colours[f"--{t}"], colours[f"--{on}"]), 1) for t, on in pairs}
    assert {pair: ratio for pair, ratio in ratios.items() if ratio < 4.5} == {}
