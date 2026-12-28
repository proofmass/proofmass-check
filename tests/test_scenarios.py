# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses
import json
import math
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from fake_engine import IdealEngine

from proofmass_check import report, rules
from proofmass_check.checks import CheckResult
from proofmass_check.engines.base import EngineBuildError, EngineMismatchError
from proofmass_check.runner import run_checks
from proofmass_check.scenarios import CASES, gravity, run_scenarios, slope

SCHEMA = json.loads((Path(report.__file__).parent / "results.schema.json").read_text(encoding="utf-8"))
HELD = ["braked, facing up", "braked, facing down", "braked, sideways", "climbing"]


def rated(asset, angle):
    return dataclasses.replace(asset, wheeled=dataclasses.replace(asset.wheeled, max_slope=angle))


def test_scenarios_run_only_when_asked_for(rover):
    run = run_checks(IdealEngine(), rover, rules.Settings())
    assert run.scenarios is None and "scenarios" not in report.to_dict(run)


def test_the_slope_on_a_rover_that_slides_past_its_friction(rover):
    """The fake robot holds and climbs while tan(angle) <= 0.5: up to 25 deg (26.6), and slides at 30."""
    engine = IdealEngine()
    run = run_checks(engine, rover, rules.Settings(), scenarios=True)
    (result,) = run.scenarios
    assert result.id == "SLOPE" and result.verdict == "MEASURED" and run.passed
    assert result.detail == (
        "braked, facing up: holds up to 25 deg (30: slides, 5.26 m in 4 s); "
        "braked, facing down: holds up to 25 deg (30: slides, 5.26 m in 4 s); "
        "braked, sideways: holds up to 25 deg (30: slides, 5.26 m in 4 s); "
        "climbing: climbs up to 25 deg (30: the wheels slip, -1.81 of 0.50 m/s); friction 0.5"
    )
    assert [(m.case, m.quantity, m.limit, m.ok) for m in result.measurements] == [
        (case, "steepest slope climbed" if case == "climbing" else "steepest slope held", None, True) for case in HELD
    ]
    assert [m.value for m in result.measurements] == pytest.approx([math.radians(25)] * 4)
    worlds = [w for w in engine.worlds if w is not None]
    assert {w.friction for w in worlds} == {rules.SLOPE_FRICTION}
    assert len(worlds) == 4 * 6  # each case, up to the angle where it fails
    data = report.to_dict(run)
    jsonschema.validate(data, SCHEMA)
    assert data["scenarios"][0]["verdict"] == "MEASURED" and data["passed"]


def test_gravity_tilts_toward_the_downhill_side():
    g = gravity(30.0, CASES[0].downhill)  # facing up: down the slope is behind the robot
    assert g == pytest.approx((-rules.GRAVITY / 2, 0.0, -rules.GRAVITY * math.sqrt(3) / 2))
    assert gravity(30.0, CASES[2].downhill)[1] == pytest.approx(-rules.GRAVITY / 2)  # sideways: its right is down


def test_a_rating_is_met_or_missed(rover):
    met = run_checks(IdealEngine(), rated(rover, 20.0), rules.Settings(), scenarios=True).scenarios[0]
    assert met.verdict == "PASS" and met.detail.startswith("rated max_slope 20 deg; braked, facing up: holds up to 25")
    assert [m.limit for m in met.measurements] == pytest.approx([math.radians(20)] * 4)
    # 28 deg is tested itself, between 25 and 30, and tan(28) > 0.5
    run = run_checks(IdealEngine(), rated(rover, 28.0), rules.Settings(), scenarios=True)
    missed = run.scenarios[0]
    assert missed.verdict == "FAIL" and not run.passed and run.failed == 1
    assert "facing up: holds up to 25 deg (28: slides" in missed.detail
    assert [m.ok for m in missed.measurements] == [False] * 4


def test_drives_too_weak_for_the_slope(rover):
    engine = IdealEngine()
    engine.weak_above = 12.0
    result = run_checks(engine, rover, rules.Settings(), scenarios=True).scenarios[0]
    assert "braked, facing up: holds up to 10 deg (15: the wheels turn, 0.40 m in 4 s)" in result.detail
    assert "climbing: climbs up to 10 deg (15: the wheels turn at 50% of their command, 0.25 of 0.50 m/s)" in (
        result.detail
    )


class RockingEngine(IdealEngine):
    """Braked on a slope, the robot rolls on its wheels as one body with them, as a rover whose base hangs below its
    axle does in Newton: its lean swings between 0 and 3.5 times the slope's angle, and it rolls 0.1 m per radian of
    lean. The case ends mid-swing, at the swing's highest speed."""

    def drive(self, wheels, steer, seconds, lift, sample, world=None, ramp=None):
        trace = super().drive(wheels, steer, seconds, lift, sample, world, ramp)
        if world is None or any(wheels.values()):
            return trace
        gx, gy, gz = world.gravity
        downhill = np.array([gx, gy, 0.0]) / math.hypot(gx, gy)
        lean = 3.5 * math.atan2(math.hypot(gx, gy), -gz) * (1 - np.cos(4.5 * math.pi * trace.times / seconds)) / 2
        u = np.array([-downhill[1], downhill[0], 0.0])  # the axis it leans about
        cross = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
        rotations = np.array([np.eye(3) + math.sin(a) * cross + (1 - math.cos(a)) * cross @ cross for a in lean])
        positions = trace.positions[0] + 0.1 * lean[:, None] * downhill
        return dataclasses.replace(trace, positions=positions, rotations=rotations)


def test_a_robot_that_rocks_in_place_holds(rover):
    """At 5 deg it swings 0.03 m back and forth, moving at 0.05 m/s when the case ends: it holds. At 10 deg it swings
    0.06 m, past SLOPE_HOLD_MOVE, with its wheels still on their joints."""
    result = run_checks(RockingEngine(), rover, rules.Settings(), scenarios=True).scenarios[0]
    for case in HELD[:3]:
        assert f"{case}: holds up to 5 deg (10: rocks, leaning up to 35 deg, 0.06 m in 4 s)" in result.detail


def test_a_simulation_fault_fails_the_scenario(rover):
    engine = IdealEngine()
    engine.nan_above = 17.0
    run = run_checks(engine, rover, rules.Settings(), scenarios=True)
    result = run.scenarios[0]
    assert result.verdict == "FAIL" and not run.passed
    assert result.detail.startswith("simulation fault: NaN (braked, facing up, 20 deg), NaN (braked, facing down,")
    assert "climbing: climbs up to 15 deg (20: NaN)" in result.detail


def test_the_slope_needs_stand_and_drive_to_pass_on_the_level_floor(rover, arm):
    engine = IdealEngine()
    engine.open(rover, 0.0)
    passed = CheckResult("STAND", "PASS", "")
    failed = CheckResult("DRIVE", "FAIL", "speed 0.007 m/s")
    result = slope(engine, rover, {"STAND": passed, "DRIVE": failed}, 0.0, lambda *a, **k: None)
    assert result.verdict == "MEASURED"
    assert result.detail.endswith("climbing: not run, DRIVE is FAIL on the level floor; friction 0.5")
    assert [m.case for m in result.measurements] == HELD[:3]
    stand_failed = {"STAND": CheckResult("STAND", "FAIL", ""), "DRIVE": failed}
    not_run = slope(engine, rover, stand_failed, 0.0, lambda *a, **k: None)
    assert not_run.verdict == "N/A" and not_run.na_reason == "prerequisite"
    on_arm = run_checks(IdealEngine(), arm, rules.Settings(), scenarios=True).scenarios[0]
    assert on_arm.verdict == "N/A" and on_arm.detail.startswith("STAND does not apply: ")
    assert on_arm.na_reason == "no_data"  # STAND's: the arm has no mobile description


def test_the_code_of_a_slope_that_does_not_apply(rover):
    passed = {"STAND": CheckResult("STAND", "PASS", ""), "DRIVE": CheckResult("DRIVE", "PASS", "")}
    engine = IdealEngine()
    engine.open(rover, 0.0)
    assert slope(engine, rover, passed, None, lambda *a, **k: None).na_reason == "setting"  # no floor

    class NoWorld(IdealEngine):
        def drive(self, *args, **kwargs):
            raise EngineBuildError("the slope's world")

    engine = NoWorld()
    engine.open(rover, 0.0)
    (result,) = run_scenarios(engine, rover, passed, 0.0)
    assert result.verdict == "N/A" and result.na_reason == "engine"
    assert result.detail == "the fake engine cannot run this scenario: the slope's world"


def test_a_slope_that_the_engine_did_not_run_as_asked_stops_the_run(rover):
    """It is no N/A: the other results of that engine may be wrong too."""

    class OtherWorld(IdealEngine):
        def drive(self, *args, **kwargs):
            raise EngineMismatchError("another gravity")

    passed = {"STAND": CheckResult("STAND", "PASS", ""), "DRIVE": CheckResult("DRIVE", "PASS", "")}
    engine = OtherWorld()
    engine.open(rover, 0.0)
    with pytest.raises(EngineMismatchError, match="another gravity"):
        run_scenarios(engine, rover, passed, 0.0)


def test_an_omni_robot_climbs_with_drives_command(omni):
    result = run_checks(IdealEngine(), omni, rules.Settings(), scenarios=True).scenarios[0]
    assert result.verdict == "MEASURED"
    assert "climbing: climbs up to 25 deg" in result.detail
