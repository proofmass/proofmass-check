# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""proofmass-check inspect: what the reader reads and the expected plan, without an engine."""

import json
import math

import numpy as np
import pytest
import usd_assets
from pxr import UsdGeom, UsdPhysics

from proofmass_check import cli
from proofmass_check.engines.capabilities import supported
from proofmass_check.inspection import SHOWN_POINTS, inspect_asset
from proofmass_check.rules import DEFAULT_FRICTION, GRAVITY, Settings
from proofmass_check.usd_reader import read_asset


def plan_of(data: dict) -> dict:
    return {p["id"]: (p["runs"], p["reason"]) for p in data["plan"]}


def test_inspect_the_arm(tmp_path):
    data = inspect_asset(usd_assets.arm(tmp_path / "arm.usda"), "physx", [], Settings(), geometry=False)
    json.dumps(data, allow_nan=False)  # strict JSON: no NaN or infinity
    assert data["name"] == "unit_arm" and data["articulated"] and data["world_fixed"] == ["root_joint"]
    assert data["held"] is False and data["free_roots"] == []
    plan = plan_of(data)
    assert plan["HOLD"] == (True, None) and plan["SPEED"] == (True, None)
    assert plan["DROP"] == (False, "the asset is fixed to the world by root_joint")
    codes = {p["id"]: p["na_reason"] for p in data["plan"]}
    assert codes["DROP"] == "not_applicable" and codes["STAND"] == "no_data" and codes["HOLD"] is None
    hinge = next(j for j in data["joints"] if j["name"] == "arm_joint")
    assert hinge["prim"] == "/unit_arm/arm_joint" and hinge["drive_from"] == "PhysicsDriveAPI"
    assert hinge["lower"] == pytest.approx(-math.radians(30)) and hinge["max_speed"] == pytest.approx(math.radians(90))
    # The bar of 1.44 kg has its centre 0.2 m from the horizontal axis.
    assert hinge["carried_mass"] == pytest.approx(1.44) and hinge["lever"] == pytest.approx(0.2)
    assert hinge["gravity_load"] == pytest.approx(1.44 * GRAVITY * 0.2)
    assert hinge["schemas"] == ["PhysicsDriveAPI:angular"]
    assert hinge["attributes"]["physxJoint:maxJointVelocity"] == "90.0"
    assert "hulls" not in data["bodies"][0]


def test_bodies_drives_and_prims_for_the_page(tmp_path):
    data = inspect_asset(usd_assets.arm(tmp_path / "arm.usda"), "physx", [], Settings(), geometry=False)
    base = next(b for b in data["bodies"] if b["name"] == "base")
    assert base["inertia"] is None  # the file leaves it to the engine
    assert base["volume"] == pytest.approx(0.008) and base["density"] == pytest.approx(1000.0)  # 8 kg in a 0.2 m box
    hinge = next(j for j in data["joints"] if j["name"] == "arm_joint")
    assert hinge["drive"]["kind"] == "position" and hinge["drive"]["mode"] == "force"
    assert (hinge["drive"]["target_position"], hinge["drive"]["target_velocity"]) == (0.0, 0.0)
    assert hinge["relationships"] == {"physics:body0": ["/unit_arm/base"], "physics:body1": ["/unit_arm/arm"]}
    prims = {p["path"]: p for p in data["prims"]}
    assert prims["/unit_arm/arm_joint"]["attributes"] == hinge["attributes"]
    collider = prims["/unit_arm/base/collider"]["collider"]
    assert collider == {"body": "/unit_arm/base", "approximation": None, "material": None}
    assert data["default_friction"] == DEFAULT_FRICTION  # what the checks give a collider with no material


def test_a_hull_of_many_points_is_drawn_with_fewer(tmp_path):
    """A convexHull of a fine mesh is drawn as the hull of SHOWN_POINTS of its points. The checks use the whole."""
    path = usd_assets.omni(tmp_path / "omni.usda")
    data = inspect_asset(path, "newton", [], Settings(), geometry=True)
    (hull,) = next(b for b in data["bodies"] if b["name"] == "wheel_0_roller_00")["hulls"]
    whole = read_asset(path).bodies["/omni/wheel_0_roller_00"].hulls[0]
    assert hull["shown_of"] == len(whole.points) > SHOWN_POINTS and len(hull["points"]) <= SHOWN_POINTS
    assert all(np.isclose(whole.points, p).all(axis=1).any() for p in hull["points"])  # some of the hull's own points
    assert max(max(t) for t in hull["triangles"]) == len(hull["points"]) - 1
    assert hull["hull_vertices"] == len(whole.points)  # of the whole hull: PhysX and Newton keep at most 64
    (box,) = next(b for b in data["bodies"] if b["name"] == "base")["hulls"]
    assert box["shown_of"] is None and len(box["points"]) == 8
    assert box["hull_vertices"] is None  # a cube, not a convexHull


def test_geometry_for_a_3d_view(tmp_path):
    data = inspect_asset(usd_assets.car(tmp_path / "car.usda"), "physx", [], Settings(), geometry=True)
    hulls = [h for b in data["bodies"] for h in b["hulls"]]
    cylinders = [c for b in data["bodies"] for c in b["cylinders"]]
    assert hulls and all(len(h["points"]) >= 4 and h["triangles"] for h in hulls)
    assert cylinders and all(c["radius"] > 0 for c in cylinders)
    assert data["wheeled"]["drive"] == "ackermann" and len(data["bodies"][0]["pose"]) == 4
    assert all(b["spheres"] == [] for b in data["bodies"])  # the car has no ball: the key is there, empty
    rover = inspect_asset(usd_assets.rover(tmp_path / "rover.usda"), "physx", [], Settings(), geometry=True)
    assert [s["radius"] for b in rover["bodies"] for s in b["spheres"]] == pytest.approx([0.1, 0.1])  # its wheels


def test_a_capsule_is_drawn_as_a_cylinder_and_two_spheres(tmp_path):
    stage = usd_assets.new_stage(tmp_path / "link.usda", "root")
    usd_assets.body(stage, "/root/link", (0, 0, 1), 1.0)
    capsule = UsdGeom.Capsule.Define(stage, "/root/link/tube")
    capsule.CreateRadiusAttr(0.05)
    capsule.CreateHeightAttr(0.2)
    UsdPhysics.CollisionAPI.Apply(capsule.GetPrim())
    stage.Save()
    (body,) = inspect_asset(tmp_path / "link.usda", "physx", [], Settings(), geometry=True)["bodies"]
    assert body["colliders"] == 1
    assert [(c["name"], c["radius"], c["height"]) for c in body["cylinders"]] == [("tube", pytest.approx(0.05), 0.2)]
    assert [s["centre"] for s in body["spheres"]] == [pytest.approx([0, 0, -0.1]), pytest.approx([0, 0, 0.1])]


def test_the_plan_depends_on_the_engine(tmp_path):
    asset = usd_assets.actuated_arm(tmp_path / "actuated_arm.usda")
    physx = inspect_asset(asset, "physx", [], Settings(), geometry=False)
    newton = inspect_asset(asset, "newton", [], Settings(), geometry=False)
    assert plan_of(physx)["HOLD"] == (False, "no joint has a position drive")  # PhysX reads no MjcActuator
    assert plan_of(newton)["HOLD"] == (True, None)
    assert plan_of(newton)["SPEED"] == (False, "the newton engine cannot run this check on this asset yet")
    hinge = next(j for j in newton["joints"] if j["name"] == "arm_joint")
    assert hinge["drive_from"] == "MjcActuator" and hinge["drive"]["max_force"] == pytest.approx(50.0)


def test_what_each_engine_supports(prop, arm):
    assert supported("physx", prop) == {"LOAD", "INERTIA", "DROP", "TORQUE", "PASSIVE"}  # no PhysicsArticulationRootAPI
    assert "HOLD" in supported("physx", arm) and "SPEED" in supported("physx", arm)
    assert "SPEED" not in supported("newton", arm)
    assert {"STAND", "DRIVE", "TURN", "STEER"} <= supported("newton", arm)


def test_the_inspect_command(tmp_path, capsys):
    arm = usd_assets.arm(tmp_path / "arm.usda")
    assert cli.main(["inspect", str(arm), "--out", str(tmp_path / "arm.json"), "--geometry"]) == cli.PASSED
    assert json.loads((tmp_path / "arm.json").read_text(encoding="utf-8"))["bodies"][0]["hulls"]
    assert cli.main(["inspect", str(arm), "--no-floor"]) == cli.PASSED
    assert json.loads(capsys.readouterr().out)["floor"] is None
    assert cli.main(["inspect", str(arm), "--variant", "PhysX=On"]) == cli.ERROR
    assert "no variant 'PhysX=On'" in capsys.readouterr().err
    assert cli.main(["inspect", str(tmp_path / "none.usda")]) == cli.ERROR


def test_which_joints_the_checks_test(tmp_path):
    arm = inspect_asset(usd_assets.arm(tmp_path / "arm.usda"), "physx", [], Settings(), geometry=False)
    hinge = next(j for j in arm["joints"] if j["name"] == "arm_joint")
    assert (hinge["driven"], hinge["pushed"], hinge["limited"]) == (True, False, True)
    # The centre of what the hinge carries is 0.2 m from its axis: a 3D view draws the arc of its range there.
    arm_out = np.subtract(hinge["carried_centre"], hinge["pivot"])
    assert np.linalg.norm(np.cross(arm_out, hinge["direction"])) == pytest.approx(0.2)
    cabinet = inspect_asset(usd_assets.cabinet(tmp_path / "cabinet.usda"), "physx", [], Settings(), geometry=False)
    assert {j["name"] for j in cabinet["joints"] if j["pushed"]} == {"drawer_joint", "door_joint"}
    assert not any(j["driven"] for j in cabinet["joints"])


def test_the_grip_box_of_a_gripper_site(tmp_path):
    data = inspect_asset(usd_assets.gripper(tmp_path / "gripper.usda"), "physx", [], Settings(), geometry=False)
    box = data["sites"][0]["grip_box"]
    assert box["size"] == pytest.approx([0.042, 0.02, 0.02])  # 0.7 of the 60 mm opening, and the pad size
    assert box["centre"] == pytest.approx([0.0, 0.0, 0.08]) and np.linalg.det(box["rotation"]) == pytest.approx(1.0)
