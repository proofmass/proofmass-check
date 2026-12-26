# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses
import math

import pytest
import usd_assets
from fake_engine import IdealEngine

from proofmass_check.checks.joints import SAG, hold, limit, stable, track
from proofmass_check.checks.speed import far_target, speed
from proofmass_check.engines.base import JointState, Motion
from proofmass_check.rules import SAG_MAX, TRACK_AT, UNSTABLE_SPEED, Settings
from proofmass_check.runner import run_checks
from proofmass_check.usd_reader import read_asset

SETTINGS = Settings(settle_s=1.0)


def engine_for(asset, cls=IdealEngine):
    engine = cls()
    engine.open(asset, floor=0.0)
    return engine


def driven(asset):
    return [j for j in asset.joints if j.drive_kind == "position"]


def test_an_ideal_engine_passes(gripper):
    engine, joints = engine_for(gripper), driven(gripper)
    assert hold(engine, gripper, joints, SETTINGS).verdict == "PASS"
    result = track(engine, gripper, joints, joints, SETTINGS)
    assert result.verdict == "PASS"
    assert result.detail == (
        "finger_l_joint@25% 0.00 mm; finger_l_joint@75% 0.00 mm; finger_r_joint@25% 0.00 mm; finger_r_joint@75% 0.00 mm"
    )
    assert limit(engine, joints, joints, SETTINGS).verdict == "PASS"
    assert stable(engine, joints, joints, SETTINGS).detail == "0 unstable"


def test_an_engine_that_ignores_limits_fails_limit(arm):
    class NoLimits(IdealEngine):
        def settle(self, targets, seconds):
            return JointState(dict(targets), finite=True, max_speed=0.0)

    hinge = arm.joint("arm_joint")
    result = limit(engine_for(arm, NoLimits), [hinge], [hinge], SETTINGS)
    assert result.verdict == "FAIL"
    # 20 % of the 60 deg range
    assert result.detail == "arm_joint upper 12.000 deg past FAIL; arm_joint lower 12.000 deg past FAIL"


def test_a_limit_that_holds_on_one_side_only_fails(arm):
    class NoLowerLimit(IdealEngine):
        def settle(self, targets, seconds):
            state = super().settle(targets, seconds)
            return dataclasses.replace(
                state, positions={n: min(q, targets[n]) for n, q in state.positions.items()}
            )  # fmt: skip

    hinge = arm.joint("arm_joint")
    result = limit(engine_for(arm, NoLowerLimit), [hinge], [hinge], SETTINGS)
    assert result.verdict == "FAIL"
    assert result.detail == "arm_joint upper 0.000 deg past; arm_joint lower 12.000 deg past FAIL"


def test_a_joint_that_stops_short_of_a_limit_did_not_test_it(arm):
    """A weak drive or a link in the way is no failure of the limit, but the result must not say the limit held."""

    class Weak(IdealEngine):
        def settle(self, targets, seconds):
            return JointState({n: 0.5 * q for n, q in super().settle(targets, seconds).positions.items()}, True, 0.0)

    hinge = arm.joint("arm_joint")
    result = limit(engine_for(arm, Weak), [hinge], [hinge], SETTINGS)
    assert result.verdict == "PASS"
    assert result.detail == (
        "arm_joint upper 15.000 deg short of the limit, so not tested; "
        "arm_joint lower 15.000 deg short of the limit, so not tested"
    )
    short = [m for m in result.measurements if m.quantity == "short of the limit"]
    assert [(m.case, m.limit, m.ok) for m in short] == [("upper", None, True), ("lower", None, True)]
    assert [m.value for m in short] == pytest.approx([math.radians(15)] * 2)


def test_an_engine_that_blows_up_fails_stable(arm):
    class BlowsUp(IdealEngine):
        def settle(self, targets, seconds):
            return dataclasses.replace(super().settle(targets, seconds), max_speed=2 * UNSTABLE_SPEED)

    hinge = arm.joint("arm_joint")
    assert stable(engine_for(arm, BlowsUp), [hinge], [hinge], SETTINGS).detail == "50 unstable"


def test_moves_start_from_the_rest_pose(gripper):
    """HOLD holds the rest pose. TRACK and LIMIT move one joint while the others hold their rest."""
    engine, joints = engine_for(gripper), driven(gripper)
    hold(engine, gripper, joints, SETTINGS)
    track(engine, gripper, joints, joints, SETTINGS)
    targets = [call[1] for call in engine.calls]
    assert targets[0] == {"finger_l_joint": 0.0, "finger_r_joint": 0.0}
    assert targets[1] == {"finger_l_joint": pytest.approx(0.00625), "finger_r_joint": 0.0}  # 25 % of 0..0.025
    assert targets[3] == {"finger_l_joint": 0.0, "finger_r_joint": pytest.approx(-0.01875)}  # 25 % of -0.025..0


def test_a_drift_back_to_zero_fails_hold(arm):
    hinge = dataclasses.replace(arm.joint("arm_joint"), rest=math.radians(10))
    assert hold(engine_for(arm), arm, [hinge], SETTINGS).verdict == "PASS"  # the ideal engine holds 10 deg

    class DriftsToZero(IdealEngine):
        def settle(self, targets, seconds):
            return JointState({n: 0.0 for n in targets}, finite=True, max_speed=0.0)

    assert hold(engine_for(arm, DriftsToZero), arm, [hinge], SETTINGS).detail == "arm_joint 10.000 deg FAIL"


def test_moves_get_the_time_their_speed_limit_needs(arm):
    """arm_joint has a 90 deg/s limit: from 0 to -15 deg takes 1/6 s more than settle_s."""
    engine, hinge = engine_for(arm), arm.joint("arm_joint")
    track(engine, arm, [hinge], [hinge], SETTINGS)
    limit(engine, [hinge], [hinge], SETTINGS)
    seconds = [call[2] for call in engine.calls]
    assert seconds == pytest.approx([1.0 + 15 / 90, 1.0 + 15 / 90, 1.0 + 30 / 90, 1.0 + 30 / 90])


def test_speed_sends_each_drive_to_the_far_end(arm):
    engine, hinge = engine_for(arm), arm.joint("arm_joint")
    result = speed(engine, [hinge], [hinge], SETTINGS)
    assert result.verdict == "PASS" and result.detail == "arm_joint 90 of 90 deg/s"
    # from rest at 0, the upper end less 5 % of the 60 deg range
    assert far_target(hinge) == pytest.approx(math.radians(27))
    assert engine.calls[0][1] == {"arm_joint": pytest.approx(math.radians(27))}


def test_speed_fails_a_joint_over_its_limit_or_out_of_its_limits(arm):
    hinge = arm.joint("arm_joint")

    def engine_with(over=1.0, end=None):
        class Capped(IdealEngine):
            def move(self, targets, seconds, step):
                steps = round(seconds / step)
                speeds = {n: [over * hinge.max_speed] * steps for n in targets}
                return Motion(speeds=speeds, positions={n: end if end is not None else t for n, t in targets.items()},
                              finite=True)  # fmt: skip

        return engine_for(arm, Capped)

    assert speed(engine_with(over=1.04), [hinge], [hinge], SETTINGS).verdict == "PASS"  # within SPEED_TOL
    assert speed(engine_with(over=1.2), [hinge], [hinge], SETTINGS).detail == "arm_joint 108 of 90 deg/s FAIL"
    blown = speed(engine_with(end=-30.0), [hinge], [hinge], SETTINGS)
    assert blown.detail == "arm_joint 90 of 90 deg/s, a joint left its limits FAIL"


def test_speed_says_when_the_move_ended_in_the_steps_it_does_not_measure(arm):
    hinge = arm.joint("arm_joint")

    class Short(IdealEngine):
        """The joint moves at 2/3 of its limit for 3 steps and then stands."""

        def move(self, targets, seconds, step):
            steps = round(seconds / step)
            speeds = {n: [hinge.max_speed * 2 / 3] * 3 + [0.0] * (steps - 3) for n in targets}
            return Motion(speeds=speeds, positions=dict(targets), finite=True)

    result = speed(engine_for(arm, Short), [hinge], [hinge], SETTINGS)
    assert result.verdict == "PASS"
    assert result.detail == "arm_joint 0 of 90 deg/s (60 in the first 5 steps, which are not measured)"


# --- HOLD and TRACK with a soft drive. The forearm of usd_assets.reach_arm is level at rest: 1 kg, 0.2 m from the
# elbow, so gravity asks 1.962 N m x sin(elbow) of the elbow's drive. The arm turns down as the elbow's angle grows.

LEVEL = math.pi / 2
WEIGHT = 9.81 * 0.2  # N m


def sag_of(stiffness, target=LEVEL):
    """Where the spring and gravity balance: stiffness x sag = WEIGHT x sin(target + sag)."""
    if target < 0:
        return -sag_of(stiffness, -target)
    low, high = 0.0, math.pi - target
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (low, middle) if stiffness * middle > WEIGHT * math.sin(target + middle) else (middle, high)
    return low


def level_arm(tmp_path, **drive):
    """The arm, with other values for the drive of its elbow. The file's drives are stiff: 5730 N m/rad."""
    asset = read_asset(usd_assets.reach_arm(tmp_path / "reach_arm.usda"))
    joints = tuple(
        dataclasses.replace(j, rest=LEVEL, drive=dataclasses.replace(j.drive, **drive)) if j.name == "elbow" else j
        for j in asset.joints
    )
    return dataclasses.replace(asset, joints=joints)


def sagging(sag):
    """An engine whose elbow ends this far below its target. sag: an angle, or a function of the target."""

    class Sags(IdealEngine):
        def settle(self, targets, seconds):
            state, target = super().settle(targets, seconds), targets["elbow"]
            end = target + (sag(target) if callable(sag) else sag)
            return dataclasses.replace(state, positions=state.positions | {"elbow": end})

    return Sags


def held(asset, sag):
    return hold(engine_for(asset, sagging(sag)), asset, driven(asset), SETTINGS)


def test_a_soft_drive_may_sag_to_where_it_balances_gravity(tmp_path):
    sag = sag_of(20.0)
    assert math.degrees(sag) == pytest.approx(5.59, abs=0.01)
    result = held(level_arm(tmp_path, stiffness=20.0), sag)
    assert result.verdict == "PASS"
    assert result.detail == "pan 0.000 deg; shoulder 0.000 deg; elbow 5.594 deg sag, as its stiffness gives"
    error, sagged = (m for m in result.measurements if m.subject == "elbow")
    assert (error.quantity, error.value, error.ok) == ("error", pytest.approx(0.0, abs=1e-6), True)
    assert (sagged.quantity, sagged.value, sagged.ok) == (SAG, pytest.approx(sag), True)
    assert sagged.limit == pytest.approx(math.radians(10))


@pytest.mark.parametrize(
    ("drive", "part"),
    [
        ({"stiffness": 200.0}, 1.0),  # ten times as stiff: it sags too far for its spring
        ({"stiffness": 20.0}, 0.5),  # on a limit or another link, halfway down
        ({"stiffness": 20.0}, -1.0),  # as far, but up
        ({"stiffness": 20.0, "max_force": 1.0}, 1.0),  # the spring asks for more than the drive gives
        ({"stiffness": 20.0, "mode": "acceleration"}, 1.0),  # the stiffness is not a torque per angle
    ],
)
def test_a_joint_that_its_spring_does_not_explain_fails_hold(tmp_path, drive, part):
    sag = part * sag_of(20.0)
    result = held(level_arm(tmp_path, **drive), sag)
    assert result.verdict == "FAIL"
    assert result.detail.endswith(f"elbow {math.degrees(abs(sag)):.3f} deg FAIL")
    (error,) = (m for m in result.measurements if m.subject == "elbow")
    assert (error.quantity, error.value, error.ok) == ("error", pytest.approx(abs(sag)), False)


def test_a_drive_that_is_far_too_soft_fails_hold(tmp_path):
    """The stiffness divided by 57.3 once too often: the spring explains the sag, but nothing holds the arm up."""
    stiffness = math.radians(20.0)
    sag = sag_of(stiffness)
    assert sag > SAG_MAX * SETTINGS.angular_tol
    result = held(level_arm(tmp_path, stiffness=stiffness), sag)
    assert result.verdict == "FAIL" and result.detail.endswith("deg sag, as its stiffness gives FAIL")
    assert [(m.quantity, m.ok) for m in result.measurements if m.subject == "elbow"] == [("error", True), (SAG, False)]


def tracked(asset, sag):
    elbow = asset.joint("elbow")
    return track(engine_for(asset, sagging(sag)), asset, driven(asset), [elbow], SETTINGS)


def test_a_soft_drive_may_sag_from_each_target_of_track(tmp_path):
    """The elbow goes to -50 and 50 deg, and sags outward from both."""
    result = tracked(level_arm(tmp_path, stiffness=20.0), lambda target: sag_of(20.0, target))
    assert result.verdict == "PASS"
    sag = math.degrees(sag_of(20.0, math.radians(50)))
    assert sag == pytest.approx(4.58, abs=0.01)
    assert result.detail == "; ".join(f"elbow@{f:.0%} {sag:.3f} deg sag, as its stiffness gives" for f in TRACK_AT)
    assert [(m.case, m.quantity, m.ok) for m in result.measurements] == [
        ("25%", "error", True), ("25%", SAG, True), ("75%", "error", True), ("75%", SAG, True)
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("drive", "part"),
    [
        ({"stiffness": 200.0}, 1.0),  # it sags too far for its spring
        ({"stiffness": 20.0}, 0.5),  # another link holds it halfway
        ({"stiffness": 20.0}, -1.0),  # it stops short of the target on the way up, as a drive with too much damping
        ({"stiffness": 20.0, "max_force": 1.0}, 1.0),  # the drive is too weak
        ({"stiffness": math.radians(20.0)}, 1.0),  # nothing holds the arm up
    ],
)
def test_a_joint_that_its_spring_does_not_explain_fails_track(tmp_path, drive, part):
    result = tracked(level_arm(tmp_path, **drive), lambda target: part * sag_of(min(20.0, drive["stiffness"]), target))
    assert result.verdict == "FAIL" and result.detail.count("FAIL") == 2


def test_a_run_notes_the_joints_that_sag(tmp_path):
    """HOLD's sag at the level rest pose is larger than TRACK's at 50 deg. The note gives the largest."""
    asset = level_arm(tmp_path, stiffness=20.0)
    run = run_checks(sagging(lambda target: sag_of(20.0, target))(), asset, SETTINGS)
    assert {r.id: r.verdict for r in run.results if r.id in ("HOLD", "TRACK")} == {"HOLD": "PASS", "TRACK": "PASS"}
    notes = [n for n in run.notes if "sag" in n]
    assert len(notes) == 1 and "elbow 5.594 deg (20 N m/rad)" in notes[0] and "shoulder" not in notes[0]
    assert not [n for n in run_checks(IdealEngine(), asset, SETTINGS).notes if "sag" in n]
