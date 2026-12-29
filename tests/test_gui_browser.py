# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The GUI in a real browser: what the page's scripts and styles make of it together (docs/gui.md, section 9).

gui_page.js tests what the page says, on a stand-in without a layout. These tests see the rest: an error in the
console, a page wider than its window, a part of the inspector that covers another one, an empty 3D view.
They use the Chrome or the Edge of the computer, and download none. Without one they are skipped, but not in CI.
"""

import itertools
import json
import os
import threading
import urllib.parse

import pytest
import usd_assets
from fake_engine import IdealEngine

from proofmass_check import cli, engines
from proofmass_check.engines.base import JointState
from proofmass_check.gui import server

playwright = pytest.importorskip("playwright.sync_api")

TOKEN = "test-token"
WIDE, SMALL, PHONE = (1440, 900), (1024, 700), (390, 844)


class SaggingEngine(IdealEngine):
    """Drives that stop 3 degrees below their target, so HOLD fails on the joint, and the page has something to mark."""

    name = "physx"

    def settle(self, targets, seconds):
        state = super().settle(targets, seconds)
        return JointState({n: v + 0.05 for n, v in state.positions.items()}, finite=True, max_speed=0.0)


@pytest.fixture(scope="module")
def address(tmp_path_factory):
    """A GUI with the runs of an arm and of a rover open, each with a replay. Gives the address of one of its pages."""
    folder = tmp_path_factory.mktemp("gui")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(engines, "create", lambda name: SaggingEngine())
        for name in ("arm", "rover"):
            asset = getattr(usd_assets, name)(folder / f"{name}.usda")
            cli.main(["run", str(asset), "--out", str(folder / "runs" / name), "--replay"])
    app = server.App(TOKEN, settings_path=folder / "settings" / "gui.json", workspace=folder / "ws")
    opened = app.open(folder / "runs")
    httpd = server.make_server(app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def of(page: str, asset: str = "arm", **shown) -> str:
        def quoted(value) -> str:  # as the page's own links write it
            return urllib.parse.quote(value if isinstance(value, str) else json.dumps(value), safe="")

        run = f"{asset}/results.json"
        both = [[opened, f"{name}/results.json"] for name in ("arm", "rover")]
        spec = {"file": str(folder / f"{asset}.usda"), "engine": "physx", "run": [opened, run], **shown}
        places = {
            "folder": f"#/f/{opened}",
            "run": f"#/f/{opened}/r/{quoted(run)}",
            "compare": f"#/compare/{quoted(both)}",
            "inspect": f"#/inspect/{quoted(spec)}",
        }
        return f"http://127.0.0.1:{httpd.server_address[1]}/?token={TOKEN}{places.get(page, page)}"

    yield of
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as started:
        for channel in ("chrome", "msedge"):
            try:
                found = started.chromium.launch(channel=channel)
            except playwright.Error:
                continue
            yield found
            found.close()
            return
        if os.environ.get("CI"):
            pytest.fail("no Chrome and no Edge: in CI these tests must run")
        pytest.skip("needs Chrome or Edge")


@pytest.fixture
def page(browser):
    """A page that fails its test when a script stops with an error, or the console gets one."""
    context = browser.new_context(viewport={"width": WIDE[0], "height": WIDE[1]})
    opened = context.new_page()
    opened.set_default_timeout(15_000)
    problems = []
    opened.on("pageerror", lambda error: problems.append(str(error)))
    opened.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    yield opened
    context.close()
    assert not problems


def inspect(page, address, **shown):
    """Open the inspector, and wait for the replay."""
    page.goto(address("inspect", **shown))
    page.locator(".player").wait_for(state="attached")


def boxes(page, *names):
    """The place of each part on the page: {name: (left, top, right, bottom)}."""
    found = {}
    for name in names:
        box = page.locator(name).bounding_box()
        found[name] = (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"])
    return found


PAGES = ["#/", "folder", "run", "compare", "#/new", "#/settings", "#/lab", "#/lab/words", "inspect", "inspect tables"]
LAB = [
    *("radian", "mass", "torque", "centre-of-mass", "inertia", "stiffness", "damping", "speed", "armature"),
    *("friction", "colliders", "servo", "step"),
]


@pytest.mark.parametrize("name", PAGES + [f"#/lab/{entry}" for entry in LAB])
def test_a_page_fits_every_window(page, address, name):
    page.goto(address("inspect", tables=True) if name == "inspect tables" else address(name))
    page.locator("main h1").wait_for()
    page.wait_for_load_state("networkidle")
    assert page.locator("main h1").inner_text() not in ("Something went wrong", "No token")
    for width, height in (WIDE, SMALL, PHONE):
        page.set_viewport_size({"width": width, "height": height})
        wide = page.evaluate("document.documentElement.scrollWidth")
        assert wide <= width, f"{name} is {wide} px wide in a window of {width} px"
    text = page.locator("main").inner_text()
    assert not [word for word in ("undefined", "NaN", "[object") if word in text]


@pytest.mark.parametrize("window", [WIDE, SMALL])
@pytest.mark.parametrize("asset", ["arm", "rover"])
def test_the_inspector_fills_one_window(page, address, asset, window):
    """Its parts stand side by side and end with the window, however long the list of joints is: only they scroll."""
    page.set_viewport_size({"width": window[0], "height": window[1]})
    inspect(page, address, asset=asset)
    assert page.evaluate("document.documentElement.scrollHeight") <= window[1]
    at = boxes(page, ".work-bar", ".work-left", ".work-view", ".work-dock", ".work-right")
    left, view, dock, right = at[".work-left"], at[".work-view"], at[".work-dock"], at[".work-right"]
    assert left[2] <= view[0] and view[2] <= right[0] and view[3] <= dock[1]
    assert max(left[3], dock[3], right[3]) <= window[1] + 1
    assert view[3] - view[1] >= 200 and dock[3] - dock[1] >= 100  # both parts stay large enough to use
    for name in (".work-left", ".work-right", ".work-dock"):  # no part needs to scroll sideways
        assert page.locator(name).evaluate("e => e.scrollWidth <= e.clientWidth"), name


def test_a_phone_gets_one_column(page, address):
    page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    inspect(page, address)
    at = list(boxes(page, ".work-bar", ".work-view", ".work-dock", ".work-left", ".work-right").values())
    assert all(above[3] <= below[1] + 1 for above, below in itertools.pairwise(at))


def test_the_view_draws_the_asset_and_the_joint_picked(page, address):
    inspect(page, address)
    colours = """canvas => {
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      const found = new Map();
      for (let i = 0; i < pixels.length; i += 4) {
        if (pixels[i + 3] === 255) { const c = pixels.slice(i, i + 3).join(); found.set(c, (found.get(c) || 0) + 1); }
      }
      return Object.fromEntries(found);
    }"""
    canvas = page.locator("canvas.viewer")
    page.locator(".part", has_text="unit_arm").first.click()
    before = canvas.evaluate(f"async c => {{ await new Promise(requestAnimationFrame); return ({colours})(c); }}")
    assert len(before) > 20  # the faces of two boxes, the floor, the joints and the axes
    page.locator(".part", has_text="arm_joint").click()
    after = canvas.evaluate(f"async c => {{ await new Promise(requestAnimationFrame); return ({colours})(c); }}")
    orange = "232,93,14"  # the range of the joint picked
    assert after.get(orange, 0) > before.get(orange, 0) + 100


def test_a_failed_joint_is_marked_and_its_values_are_on_the_right(page, address):
    inspect(page, address)
    row = page.locator(".part", has_text="arm_joint")
    assert row.locator(".part-sign").inner_text() == "✕"
    row.click()
    panel = page.locator(".work-right")
    assert panel.locator("h2").inner_text() == "arm_joint"
    assert "HOLD error" in panel.inner_text() and "-30.0 deg to 30.0 deg" in panel.inner_text()
    assert panel.locator("details").get_attribute("open") is None  # what the file writes is long, so it starts folded
    panel.get_by_text("In the USD file").click()
    assert "drive:angular:physics:stiffness" in panel.inner_text()


def test_the_keys_move_along_the_names_and_play_the_replay(page, address):
    inspect(page, address, asset="rover")
    page.locator(".part").nth(1).focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert page.locator(".part.picked .part-name").inner_text() == page.locator(".part-name").nth(2).inner_text()
    time = page.locator(".player .time")
    start = time.inner_text()
    page.keyboard.press("Space")
    page.wait_for_function("was => document.querySelector('.player .time').textContent !== was", arg=start)
    page.keyboard.press("Space")
    assert page.locator(".player button.primary").inner_text() == "▶ Play"


def test_the_tables_take_the_place_of_the_view(page, address):
    page.set_viewport_size({"width": 1440, "height": 560})  # low, so that the tables need to scroll
    inspect(page, address, asset="rover")
    page.get_by_text("Tables", exact=True).click()
    assert not page.locator(".work-view").is_visible() and not page.locator(".work-dock").is_visible()
    tables = page.locator(".work-tables")
    tables.evaluate("e => { e.scrollTop = 130; }")  # into the rows of the first table
    head = tables.locator("thead").first
    assert head.bounding_box()["y"] < tables.bounding_box()["y"]
    assert abs(head.locator("th").first.bounding_box()["y"] - tables.bounding_box()["y"]) < 2  # it stays in sight
    row = tables.locator("tr[tabindex]").last  # the last body, far below the joints
    row.click()
    picked = row.locator("td").first.inner_text().strip()
    page.get_by_text("3D view", exact=True).click()
    assert page.locator(".work-right h2").inner_text() == picked
    page.reload()
    page.locator(".player").wait_for(state="attached")
    assert page.locator(".work-right h2").inner_text() == picked  # the address keeps the pick


def test_the_tree_shows_the_prim_picked_elsewhere(page, address):
    """The tree is hidden when the joint is picked, so it scrolls to it only when its tab opens."""
    page.set_viewport_size({"width": 1440, "height": 560})
    inspect(page, address, asset="rover")
    last = page.locator(".parts[aria-label='The joints'] > .part").last
    name = last.locator(".part-name").inner_text()
    last.click()
    page.get_by_text("Prims", exact=True).click()
    row = page.locator(".prim.picked")
    assert name in row.inner_text()
    tree, place = page.locator(".tree").bounding_box(), row.bounding_box()
    assert tree["y"] <= place["y"] and place["y"] + place["height"] <= tree["y"] + tree["height"]
