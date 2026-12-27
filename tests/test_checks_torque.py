# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""TORQUE and the static calculation behind it, against numbers worked out by hand (usd_assets.reach_arm)."""

import dataclasses
import math

import numpy as np
import pytest
import usd_assets
from fake_engine import IdealEngine

from proofmass_check.acceptance import judge
from proofmass_check.checks.load import with_engine_masses
from proofmass_check.checks.torque import ACCELERATION, NEEDED, force_limit_notes, torque, torque_joints
from proofmass_check.engines.base import LoadOutcome
from proofmass_check.model import Mimic
from proofmass_check.plan import make_plan
from proofmass_check.rules import TORQUE_SPARE, Settings
from proofmass_check.runner import run_checks
from proofmass_check.statics import Tree
from proofmass_check.usd_reader import read_asset

G = 9.81
SHOULDER, ELBOW = G * (3 * 0.25 + 1 * 0.7), G * 0.2  # N m, stretched out level


def reach_arm(tmp_path, **options):
    return read_asset(usd_assets.reach_arm(tmp_path / "reach_arm.usda", **options))


def driven(asset):
    return [j for j in asset.joints if j.moves and j.drive_kind == "position"]


def run(asset):
    return torque(asset, driven(asset), torque_joints(asset, driven(asset)))


def values(result, quantity=NEEDED, case=""):
    return {m.subject: m.value for m in result.measurements if m.quantity == quantity and m.case == case}


def with_joint(asset, name, **changes):
    joints = tuple(dataclasses.replace(j, **changes) if j.name == name else j for j in asset.joints)
    return dataclasses.replace(asset, joints=joints)


def test_the_load_in_a_pose(tmp_path):
    """Upright, gravity asks nothing. With the shoulder at 30 deg and the elbow at 60 the forearm is level."""
    asset = reach_arm(tmp_path)
    tree = Tree(asset, driven(asset))
    assert [j.name for j in tree.joints] == ["pan", "shoulder", "elbow"]
    upright, bent = tree.gravity(np.radians([[0.0, 0.0, 0.0], [45.0, 30.0, 60.0]]))
    assert upright == pytest.approx([0, 0, 0], abs=1e-9)
    # leaning toward +X turns the arm on, so each drive holds it back with a negative torque about Y
    assert bent == pytest.approx([0, -G * (3 * 0.125 + 1 * (0.25 + 0.2)), -ELBOW], abs=1e-6)


def test_the_worst_pose_is_found_and_judged(tmp_path):
    result = run(reach_arm(tmp_path))
    assert result.verdict == "PASS"
    assert values(result) == pytest.approx({"pan": 0, "shoulder": SHOULDER, "elbow": ELBOW}, rel=1e-4, abs=1e-6)
    assert "pan needs 0 of 30 N m" in result.detail and "shoulder needs 14.2 of 60 N m" in result.detail


def test_a_drive_too_weak_for_the_worst_pose_fails_though_it_holds_the_rest_pose(tmp_path):
    """12 N m holds the arm in its rest pose, which points up, and up to about 58 deg from it."""
    result = run_checks(IdealEngine(), reach_arm(tmp_path, shoulder=12.0), Settings())
    by_id = {r.id: r for r in result.results}
    assert by_id["HOLD"].verdict == "PASS" and by_id["TORQUE"].verdict == "FAIL" and not result.passed
    (failed,) = [m for m in by_id["TORQUE"].measurements if not m.ok]
    assert (failed.subject, failed.limit, failed.unit) == ("shoulder", 12.0, "N m")
    row = next(r for r in by_id["TORQUE"].detail.split("; ") if r.startswith("shoulder"))
    assert row.startswith("shoulder needs 14.2 of 12 N m FAIL, at shoulder ")  # the pan does not matter
    assert abs(float(row.split("at shoulder ")[1].split(" deg")[0])) == pytest.approx(90, abs=1)


@pytest.mark.parametrize("weak", ["left", "right"])
def test_a_weak_arm_fails_beside_a_strong_one_with_the_same_joint_name(tmp_path, weak):
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda", weak=weak))
    result = run(asset)
    load = G * 1.44 * 0.2
    assert result.verdict == "FAIL"
    assert values(result) == pytest.approx({"left/joint1": load, "right/joint1": load}, rel=1e-4)
    assert [(m.subject, m.limit) for m in result.measurements if not m.ok] == [(f"{weak}/joint1", pytest.approx(0.1))]


def test_the_acceleration_uses_the_inertia_about_the_axis(tmp_path):
    """Reported, not judged: gravity never loads the pan, so a wrong force limit shows only here."""
    result = run(reach_arm(tmp_path))
    fore = 0.03  # its own inertia about the elbow's axis, Y: the first of its principal moments
    elbow = 1 * 0.2**2 + fore
    shoulder = 3 * 0.25**2 + 0.06 + 1 * 0.7**2 + fore
    found = values(result, ACCELERATION)
    assert found["elbow"] == pytest.approx(10 / elbow, rel=1e-4)
    assert found["shoulder"] == pytest.approx(60 / shoulder, rel=1e-4)
    # level, each link has its own X axis along the vertical: 0.06 for the upper arm, and 0.01 for the forearm. The
    # turret adds 0.01.
    assert found["pan"] == pytest.approx(30 / (0.01 + 3 * 0.25**2 + 0.06 + 1 * 0.7**2 + 0.01), rel=1e-4)
    assert all(
        m.limit is None and m.ok and m.unit == "rad/s2" for m in result.measurements if m.quantity == ACCELERATION
    )


def test_the_rated_payload_is_reported_and_not_judged(tmp_path):
    result = run(reach_arm(tmp_path, shoulder=20.0, payload=2.0))
    loaded = values(result, case="with gripper_maxPayload")
    assert loaded["shoulder"] == pytest.approx(SHOULDER + G * 2 * 0.9, rel=1e-4)  # 31.9 N m, over the 20 it has
    assert loaded["elbow"] == pytest.approx(ELBOW + G * 2 * 0.4, rel=1e-4)
    assert result.verdict == "PASS" and "(31.9 with gripper_maxPayload)" in result.detail


def test_joints_written_from_the_outer_link_in(tmp_path):
    """body0 and body1 swapped: the same arm, so the same loads."""
    asset = reach_arm(tmp_path)
    j = asset.joint("elbow")
    turned = with_joint(asset, "elbow", body0=j.body1, body1=j.body0, local_pos0=j.local_pos1, local_pos1=j.local_pos0,
                        local_rot0=j.local_rot1, local_rot1=j.local_rot0)  # fmt: skip
    turned = dataclasses.replace(turned, bodies=asset.bodies)
    assert turned.root_body == asset.root_body
    assert values(run(turned)) == pytest.approx(values(run(asset)), rel=1e-4, abs=1e-6)


def test_a_leader_carries_what_its_followers_need(tmp_path):
    """The elbow follows the shoulder at -1: the forearm stays upright, and only its weight at the elbow counts."""
    asset = with_joint(reach_arm(tmp_path), "elbow", mimic=Mimic("shoulder", -1.0), drive=None)
    result = run(asset)
    assert values(result)["shoulder"] == pytest.approx(G * (3 * 0.25 + 1 * 0.5), rel=1e-4)
    assert "elbow" not in values(result)


def test_a_drive_without_a_force_limit_is_named_and_not_judged(tmp_path):
    asset = reach_arm(tmp_path)
    drive = dataclasses.replace(asset.joint("elbow").drive, max_force=3.4e38)
    asset = with_joint(asset, "elbow", drive=drive)
    result = run(asset)
    assert "elbow" not in values(result) and "not tested, as nothing limits their force: elbow" in result.detail
    for name in ("pan", "shoulder"):
        asset = with_joint(asset, name, drive=dataclasses.replace(drive, max_force=None))
    plan = make_plan(asset, "fake", IdealEngine.supported, Settings())
    assert plan.skip["TORQUE"] == "no joint with a position drive has a force limit (maxForce)"
    assert plan.reasons["TORQUE"] == "no_data"
    checked = run_checks(IdealEngine(), asset, Settings())
    accepted = judge(["manipulator"], checked.results, checked.passed)
    assert "TORQUE" in [r.id for r in accepted.gaps]


def test_the_joints_of_a_loop_are_not_computed(tmp_path):
    """A second hinge from the forearm to the turret closes a loop over the shoulder and the elbow."""
    asset = reach_arm(tmp_path)
    j = asset.joint("elbow")
    closing = dataclasses.replace(j, name="rod", body0=asset.joint("shoulder").body0, body1=j.body1, drive=None)
    asset = dataclasses.replace(asset, joints=(*asset.joints, closing))
    result = run(asset)
    assert list(values(result)) == ["pan"]
    assert "in a loop, on a D6 joint or not joined to the root: shoulder, elbow" in result.detail


def test_a_centre_of_mass_the_file_leaves_out_comes_from_the_engine(tmp_path):
    asset = reach_arm(tmp_path)
    path = "/reach_arm/fore"
    bodies = dict(asset.bodies) | {path: dataclasses.replace(asset.bodies[path], com=np.zeros(3), com_given=False)}
    masses = {p: b.mass for p, b in asset.bodies.items()}
    outcome = LoadOutcome(masses=masses | {path: 7.0}, coms={p: np.array([0, 0, 0.2]) for p in bodies})
    filled = with_engine_masses(dataclasses.replace(asset, bodies=bodies), outcome)
    assert filled.bodies[path].mass == 1.0 and filled.bodies[path].com == pytest.approx([0, 0, 0.2])
    assert filled.bodies["/reach_arm/upper"].com == pytest.approx([0, 0, 0.25])  # given in the file


def test_a_note_on_force_limits_far_above_what_gravity_asks(tmp_path):
    """Isaac Sim's Kinova Gen3 has 60 times its maker's torques, and passes every check."""

    def notes(asset):
        return force_limit_notes(asset, driven(asset), run(asset))

    assert notes(reach_arm(tmp_path)) == []  # 4 times
    strong = reach_arm(tmp_path, shoulder=2 * TORQUE_SPARE * SHOULDER)
    (note,) = notes(strong)
    assert note.startswith("each drive that gravity loads gives at least 40 times") and "(shoulder has" in note
    assert note in run_checks(IdealEngine(), strong, Settings()).notes
    # an axis that gravity does not load says nothing: here the shoulder and the elbow turn about the vertical
    level = dataclasses.replace(strong, bodies={p: dataclasses.replace(b, pose=_on_its_side(b.pose))
                                                for p, b in strong.bodies.items()})  # fmt: skip
    assert notes(with_joint(with_joint(level, "pan", lower=0.0, upper=0.0), "elbow")) == []


def _on_its_side(pose):
    turned = np.eye(4)
    turned[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]  # Y up: the hinges about Y are vertical
    return turned @ pose


def test_grippers_get_no_note(gripper):
    """Fingers are strong for their weight, and carry no other drive."""
    assert force_limit_notes(gripper, driven(gripper), run(gripper)) == []
    assert math.isclose(max(values(run(gripper)).values()), 0, abs_tol=1e-9)  # they slide level
