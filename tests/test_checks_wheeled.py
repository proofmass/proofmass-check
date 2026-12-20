# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses
import math

import numpy as np
import pytest
from fake_engine import IdealEngine

from proofmass_check.checks import TITLES
from proofmass_check.checks.wheeled import Commands, commands, drive_speed, evaluate
from proofmass_check.engines.base import ramp_seconds, ramped
from proofmass_check.model import SteeringJoint, Wheel, WheeledBase
from proofmass_check.plan import make_plan
from proofmass_check.rules import Settings
from proofmass_check.runner import run_checks


def test_the_rover_is_planned_as_a_wheeled_robot(rover):
    plan = make_plan(rover, "fake", frozenset(TITLES), Settings())
    assert [c for c in TITLES if plan.runs(c)] == ["LOAD", "STAND", "DRIVE", "TURN"]
    assert plan.skip["DROP"] == "a wheeled robot: STAND drops it instead"
    assert plan.skip["STEER"] == "a differential robot does not steer: see TURN"
    assert plan.skip["STRAFE"] == "a differential robot does not drive sideways: only omni wheels do"
    assert make_plan(rover, "fake", frozenset(TITLES), Settings(floor=False)).skip["STAND"] == (
        "the run has no floor (--no-floor)"
    )


def test_wheel_commands(rover):
    base = rover.wheeled
    drive = commands(base, "DRIVE")
    assert drive.wheels == {"left_wheel_joint": pytest.approx(5.0), "right_wheel_joint": pytest.approx(5.0)}  # 0.5 m/s
    turn = commands(base, "TURN")
    assert turn.wheels["left_wheel_joint"] == pytest.approx(-5.0) and turn.yaw_rate == pytest.approx(2.5)
    assert commands(base, "STAND").wheels == {"left_wheel_joint": 0.0, "right_wheel_joint": 0.0}
    # a wheel limited to 2 rad/s (0.2 m/s) halves to 0.1 m/s
    slow = dataclasses.replace(base, wheels=(dataclasses.replace(base.wheels[0], max_speed=2.0), base.wheels[1]))
    assert drive_speed(slow) == pytest.approx(0.1)


def test_ackermann_commands():
    """Front steering 1 m ahead of the driven axle, 0.6 m apart, +-30 deg: the inner wheel turns 15 deg."""
    wheels = tuple(
        Wheel(f"{side}_rear", side, True, 0.1, 1, np.array([0.0, y, 0.1]))
        for side, y in (("left", 0.3), ("right", -0.3))
    )
    steering = tuple(
        SteeringJoint(f"{side}_steer", side, 1.0, y, 1, math.radians(-30), math.radians(30))
        for side, y in (("left", 0.3), ("right", -0.3))
    )
    base = WheeledBase("ackermann", 0.1, 0.6, np.zeros(2), wheels, steering)
    steer = commands(base, "STEER")
    radius = 1.0 / math.tan(math.radians(15)) + 0.3
    assert steer.radius == pytest.approx(radius)
    assert steer.steer["left_steer"] == pytest.approx(math.radians(15))  # the inner wheel
    assert steer.steer["right_steer"] == pytest.approx(math.atan(1.0 / (radius + 0.3)))
    assert steer.wheels["left_rear"] == pytest.approx(0.5 * (radius - 0.3) / radius / 0.1)


def test_commands_of_a_robot_that_steers_at_four_corners():
    """Six driven wheels: the middle ones on the axle, the corners 1.0 m ahead and 1.2 m behind it, 0.6 m apart,
    +-30 deg. The rear corners are further from the axle, so the inner rear one turns furthest, 15 deg, to the
    right; the front ones turn left. Each wheel gets the speed of its own circle."""
    where = {"front": 1.0, "middle": 0.0, "rear": -1.2}
    wheels = tuple(
        Wheel(f"{axle}_{side}", side, True, 0.1, 1, np.array([x, y, 0.1]))
        for axle, x in where.items()
        for side, y in (("left", 0.3), ("right", -0.3))
    )
    steering = tuple(
        SteeringJoint(f"{axle}_{side}_steer", side, where[axle], y, 1, math.radians(-30), math.radians(30))
        for axle in ("front", "rear")
        for side, y in (("left", 0.3), ("right", -0.3))
    )
    base = WheeledBase("ackermann", 0.1, 0.6, np.zeros(2), wheels, steering)
    steer = commands(base, "STEER")
    radius = 1.2 / math.tan(math.radians(15)) + 0.3
    assert steer.radius == pytest.approx(radius)
    assert steer.steer["rear_left_steer"] == pytest.approx(-math.radians(15))
    assert steer.steer["rear_right_steer"] == pytest.approx(-math.atan(1.2 / (radius + 0.3)))
    assert steer.steer["front_left_steer"] == pytest.approx(math.atan(1.0 / (radius - 0.3)))
    assert steer.steer["front_right_steer"] == pytest.approx(math.atan(1.0 / (radius + 0.3)))
    assert steer.wheels["middle_left"] == pytest.approx(0.5 * (radius - 0.3) / radius / 0.1)
    assert steer.wheels["front_right"] == pytest.approx(0.5 * math.hypot(1.0, radius + 0.3) / radius / 0.1)
    assert steer.wheels["rear_left"] == pytest.approx(0.5 * math.hypot(1.2, radius - 0.3) / radius / 0.1)


def path(rows):
    return np.array(rows, float)


def straight(speed=0.5, drift=0.0, seconds=4.0):
    t = np.arange(0, seconds + 1e-9, 0.02)
    return path(np.c_[t, speed * t, drift * t, np.zeros_like(t), np.zeros_like(t)])


def test_evaluate_drive(rover):
    sent = Commands({}, seconds=4.0, speed=0.5)
    ok, detail, _ = evaluate(rover.wheeled, "DRIVE", sent, straight())
    assert ok and detail == "speed 0.500 m/s (commanded 0.500), sideways drift 0 mm over 1.25 m, heading change 0.0 deg"
    assert not evaluate(rover.wheeled, "DRIVE", sent, straight(drift=0.1))[0]  # 20 % sideways
    backwards = evaluate(rover.wheeled, "DRIVE", sent, straight(speed=-0.5))
    assert not backwards[0] and backwards[1].endswith("the robot drove toward -X: turn the model so its front faces +X")
    unstable = straight()
    unstable[10, 1] = np.nan
    assert evaluate(rover.wheeled, "DRIVE", sent, unstable) == (False, "the simulation became unstable (NaN)", [])


def test_drive_drift_and_heading_share_one_angle(rover):
    """A robot that turned 2.6 deg as it started and then drove straight passes: 4.5 % sideways, as TurtleBot3.
    The old limit of 3 % failed it. Past 3 deg, the drift fails."""
    sent = Commands({}, seconds=4.0, speed=0.5)
    for degrees, passes in ((2.6, True), (3.2, False)):
        angle = math.radians(degrees)
        aimed = straight(speed=0.5 * math.cos(angle), drift=0.5 * math.sin(angle))
        aimed[:, 3] = angle  # it points where it goes, from the start: no heading change
        ok, _, found = evaluate(rover.wheeled, "DRIVE", sent, aimed)
        assert ok is passes and next(m for m in found if m.quantity == "sideways drift").ok is passes


def test_a_robot_that_drives_backward_fails_one_measurement(rover):
    sent = Commands({}, seconds=4.0, speed=0.5)
    ok, _, found = evaluate(rover.wheeled, "DRIVE", sent, straight(speed=-0.5))
    assert not ok and [m.quantity for m in found if not m.ok] == ["distance along +X"]
    assert [m.quantity for m in found] == ["distance along +X", "speed error", "sideways drift", "heading change"]


def test_evaluate_turn_and_stand(rover):
    t = np.arange(0, 4.0 + 1e-9, 0.02)
    turning = path(np.c_[t, np.zeros_like(t), np.zeros_like(t), 2.5 * t, np.zeros_like(t)])
    ok, detail, _ = evaluate(rover.wheeled, "TURN", Commands({}, speed=0.5, yaw_rate=2.5), turning)
    assert ok and detail == "yaw rate 143.2 deg/s (expected 143.2), centre moved 0 mm"
    leaning = path(np.c_[t, np.zeros_like(t), np.zeros_like(t), np.zeros_like(t), np.full_like(t, math.radians(5))])
    assert evaluate(rover.wheeled, "STAND", Commands({}), leaning)[:2] == (
        False,
        "tilt 5.00 deg, speed 0.0 mm/s after the drop",
    )


def test_a_full_run_on_the_rover(rover):
    engine = IdealEngine()
    run = run_checks(engine, rover, Settings())
    # Spec 0.15: the joint checks hold the base where the file puts it, with no floor. The engine gets the floor for
    # the checks that drive the robot.
    assert engine.hold_base is True and run.floor is not None and engine.floor == run.floor
    verdicts = {r.id: r.verdict for r in run.results}
    assert {c: verdicts[c] for c in ("LOAD", "STAND", "DRIVE", "STRAFE", "TURN", "STEER")} == {
        "LOAD": "PASS",
        "STAND": "PASS",
        "DRIVE": "PASS",
        "STRAFE": "N/A",
        "TURN": "PASS",
        "STEER": "N/A",
    }


def test_an_omni_robot_is_planned_to_drive_sideways(omni):
    plan = make_plan(omni, "fake", frozenset(TITLES), Settings())
    assert [c for c in TITLES if plan.runs(c)] == ["LOAD", "STAND", "DRIVE", "STRAFE", "TURN"]
    assert plan.skip["STEER"] == "an omni robot does not steer: see TURN"


def test_a_skip_names_the_robot_of_each_drive(rover, car):
    skid = dataclasses.replace(rover, wheeled=dataclasses.replace(rover.wheeled, drive="skid_steer"))
    plans = {robot: make_plan(robot, "fake", frozenset(TITLES), Settings()) for robot in (skid, car)}
    assert plans[skid].skip["STRAFE"] == "a skid-steer robot does not drive sideways: only omni wheels do"
    assert plans[skid].skip["STEER"] == "a skid-steer robot does not steer: see TURN"
    assert plans[car].skip["STRAFE"] == "an Ackermann robot does not drive sideways: only omni wheels do"
    assert plans[car].skip["TURN"] == "an Ackermann robot turns by steering: see STEER"


def test_omni_wheel_commands(omni):
    """Wheels at 45, 135, 225 and 315 deg, 0.15 m from the centre, roll the robot along (1, -1), (1, 1), (-1, 1)
    and (-1, -1), over the square root of 2. Each rolls its rim at the speed, along its roll, of the robot's point
    above it: 0.5 m/s over the root of 2, at a radius of 0.05 m, is 7.07 rad/s."""
    drive, strafe, turn = (commands(omni.wheeled, c) for c in ("DRIVE", "STRAFE", "TURN"))
    names = ("wheel_0_joint", "wheel_1_joint", "wheel_2_joint", "wheel_3_joint")
    assert [drive.wheels[n] for n in names] == pytest.approx([7.071068, 7.071068, -7.071068, -7.071068])
    assert [strafe.wheels[n] for n in names] == pytest.approx([-7.071068, 7.071068, 7.071068, -7.071068])
    assert sorted(drive.wheels) == sorted(strafe.wheels) == list(names)
    # to the left at 0.5 / 0.15 rad/s: each wheel, 0.15 m out, rolls its rim back along its roll at 0.5 m/s
    assert turn.yaw_rate == pytest.approx(0.5 / 0.15)
    assert turn.wheels == dict.fromkeys(names, pytest.approx(-10.0))
    assert (drive.speed, strafe.seconds, turn.seconds) == (0.5, 4.0, 4.0)


def sideways(speed=0.5, drift=0.0, seconds=4.0):
    t = np.arange(0, seconds + 1e-9, 0.02)
    return path(np.c_[t, drift * t, speed * t, np.zeros_like(t), np.zeros_like(t)])


def test_evaluate_strafe(omni):
    sent = Commands({}, seconds=4.0, speed=0.5)
    ok, detail, found = evaluate(omni.wheeled, "STRAFE", sent, sideways())
    assert ok and detail == "speed 0.500 m/s (commanded 0.500), drift along X 0 mm over 1.25 m, heading change 0.0 deg"
    assert [m.quantity for m in found] == ["distance along +Y", "speed error", "drift along X", "heading change"]
    assert not evaluate(omni.wheeled, "STRAFE", sent, sideways(drift=0.1))[0]  # 20 % along X
    # omni wheels without rollers barely move sideways: LeKiwi's URDF went 0.6 % of the speed in Newton
    stuck = evaluate(omni.wheeled, "STRAFE", sent, sideways(speed=0.003))
    assert not stuck[0] and [m.quantity for m in stuck[2] if not m.ok] == ["speed error"]
    ahead = evaluate(omni.wheeled, "STRAFE", sent, straight())
    assert not ahead[0] and ahead[1].endswith("; the robot moved toward +X")
    # omni wheels send the robot whichever way its front faces: no hint to turn the model
    wrong_way = evaluate(omni.wheeled, "DRIVE", sent, sideways())
    assert not wrong_way[0] and wrong_way[1].endswith("sideways drift 1250 mm over 0.00 m, heading change 0.0 deg; "
                                                      "the robot moved toward +Y")  # fmt: skip


def test_a_full_run_on_the_omni_robot(omni):
    run = run_checks(IdealEngine(), omni, Settings())
    verdicts = {r.id: r.verdict for r in run.results}
    assert {c: verdicts[c] for c in ("STAND", "DRIVE", "STRAFE", "TURN", "STEER")} == {
        "STAND": "PASS",
        "DRIVE": "PASS",
        "STRAFE": "PASS",
        "TURN": "PASS",
        "STEER": "N/A",
    }
    strafe = next(r for r in run.results if r.id == "STRAFE")
    assert strafe.detail.startswith("speed 0.500 m/s (commanded 0.500), drift along X 0 mm")


def test_the_bogie_of_a_wheeled_robot_is_pushed_to_its_limits(rocker):
    """A passive suspension joint has limits, so PASSIVE pushes it, with the base held. Each engine leaves the floor
    out of a held scene, so the floor does not stop the bogie short of a limit (test_engines_gpu.py)."""
    plan = make_plan(rocker, "fake", frozenset(TITLES), Settings())
    assert [j.name for j in plan.passive] == ["bogie_joint"]
    assert [c for c in TITLES if plan.runs(c)] == ["LOAD", "PASSIVE", "STAND", "DRIVE", "TURN"]
    engine = IdealEngine()
    run = run_checks(engine, rocker, Settings())
    assert engine.hold_base is True
    assert {r.id: r.verdict for r in run.results}["PASSIVE"] == "PASS"


def test_a_wheel_with_max_acceleration_ramps_in_every_drive(omni):
    # spec 0.17: a driven wheel's max_acceleration reaches the engine with each drive, STAND's braked wheels included
    wheels = tuple(dataclasses.replace(w, max_acceleration=38.6) if w.driven else w for w in omni.wheeled.wheels)
    ramped = dataclasses.replace(omni, wheeled=dataclasses.replace(omni.wheeled, wheels=wheels))
    engine = IdealEngine()
    run = run_checks(engine, ramped, Settings())
    driven = {w.name for w in wheels if w.driven}
    assert engine.ramps and all(r == dict.fromkeys(driven, 38.6) for r in engine.ramps)
    assert {r.id: r.verdict for r in run.results}["DRIVE"] == "PASS"
    assert any(n.startswith("the wheels' speed commands ramp up at their max_acceleration (") for n in run.notes)
    assert not any("max_acceleration" in n for n in run_checks(IdealEngine(), omni, Settings()).notes)


def test_a_ramp_reaches_each_speed_at_its_own_rate():
    wheels, ramp = {"a": 2.0, "b": -1.0, "c": 3.0}, {"a": 40.0, "b": 40.0}
    assert ramped(wheels, ramp, 0.0) == {"a": 0.0, "b": 0.0, "c": 3.0}  # c has no ramp: its speed from the start
    assert ramped(wheels, ramp, 0.02) == pytest.approx({"a": 0.8, "b": -0.8, "c": 3.0})
    assert ramped(wheels, ramp, 0.03) == pytest.approx({"a": 1.2, "b": -1.0, "c": 3.0})  # b has its speed
    assert ramped(wheels, ramp, 1.0) == {"a": 2.0, "b": -1.0, "c": 3.0}
    assert ramp_seconds(wheels, ramp) == pytest.approx(0.05)
    assert ramp_seconds(wheels, {}) == 0.0
