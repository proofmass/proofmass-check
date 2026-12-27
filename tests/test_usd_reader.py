# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses
import math

import numpy as np
import pytest
import usd_assets
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, Vt

from proofmass_check.usd_reader import (
    CUBE_CORNERS,
    CUBE_TRIANGLES,
    AssetError,
    _closed_volume,
    choose_variants,
    prims,
    read_asset,
)


def test_the_arm_in_si_units(arm):
    assert arm.name == "unit_arm" and arm.articulated
    assert {b.name: b.mass for b in arm.bodies.values()} == {"base": 8.0, "arm": pytest.approx(1.44)}
    assert [(j.name, j.kind) for j in arm.joints] == [("root_joint", "fixed"), ("arm_joint", "revolute")]
    hinge = arm.joint("arm_joint")
    assert (hinge.lower, hinge.upper) == (pytest.approx(math.radians(-30)), pytest.approx(math.radians(30)))
    assert hinge.max_speed == pytest.approx(math.radians(90))
    # the USD gives the drive per degree; the reader gives it per radian
    assert hinge.drive.stiffness == pytest.approx(100.0 * 180 / math.pi)
    assert hinge.drive.damping == pytest.approx(2.0 * 180 / math.pi)
    assert hinge.drive.max_force == 50.0 and hinge.drive_kind == "position"
    assert hinge.pivot == pytest.approx([0, 0, 0.25]) and hinge.direction == pytest.approx([0, 1, 0])
    assert arm.world_fixed == ("root_joint",) and arm.root_body == "/unit_arm/base"


def test_an_mjc_actuator_is_the_drive_of_a_joint_without_one_for_newton(actuated_arm, tmp_path):
    joint = actuated_arm.joint("arm_joint")
    assert joint.drive is None  # it has no PhysicsDriveAPI, so PhysX sees no drive
    drive = actuated_arm.with_mjc_drives().joint("arm_joint").drive
    assert drive == joint.mjc_drive
    assert (drive.stiffness, drive.damping, drive.max_force) == (5730.0, 115.0, 50.0)  # MuJoCo gives it per radian
    assert drive.kind == "position"

    def drive_with(name, change):
        stage = Usd.Stage.Open(str(usd_assets.actuated_arm(tmp_path / f"{name}.usda")))
        change(stage, stage.GetPrimAtPath("/unit_arm/arm_actuator"))
        stage.Save()
        return read_asset(tmp_path / f"{name}.usda").with_mjc_drives().joint("arm_joint").drive

    velocity = drive_with("velocity", lambda stage, prim: prim.GetAttribute("mjc:biasPrm").Set([0, 0, -5730.0]))
    assert (velocity.stiffness, velocity.damping, velocity.kind) == (0.0, 5730.0, "velocity")
    # a motor, an actuator with dynamics and one that is not active are not drives
    assert drive_with("motor", lambda stage, prim: prim.GetAttribute("mjc:biasType").Set("none")) is None
    assert drive_with("spring", lambda stage, prim: prim.GetAttribute("mjc:biasPrm").Set([0, -100.0, 0])) is None
    filtered = drive_with(
        "filtered", lambda stage, prim: prim.CreateAttribute("mjc:dynType", Sdf.ValueTypeNames.Token).Set("filter")
    )
    assert filtered is None
    assert drive_with("inactive", lambda stage, prim: prim.SetActive(False)) is None
    # PhysicsDriveAPI comes first
    both = drive_with(
        "both", lambda stage, prim: usd_assets.drive(stage.GetPrimAtPath("/unit_arm/arm_joint"), "angular", 100.0, 2.0)
    )
    assert both.stiffness == pytest.approx(100.0 * 180 / math.pi)


def test_the_type_and_target_of_a_drive(actuated_arm, tmp_path):
    """No check reads them: inspect shows them. The USD gives the target in degrees."""
    path = usd_assets.arm(tmp_path / "arm.usda")
    drive = read_asset(path).joint("arm_joint").drive
    assert (drive.mode, drive.target_position, drive.target_velocity) == ("force", 0.0, 0.0)  # the schema's defaults
    stage = Usd.Stage.Open(str(path))
    api = UsdPhysics.DriveAPI(stage.GetPrimAtPath("/unit_arm/arm_joint"), "angular")
    api.CreateTypeAttr("acceleration")
    api.CreateTargetPositionAttr(30.0)
    api.CreateTargetVelocityAttr(-90.0)
    stage.Save()
    drive = read_asset(path).joint("arm_joint").drive
    assert drive.mode == "acceleration" and drive.kind == "position"
    assert drive.target_position == pytest.approx(math.radians(30))
    assert drive.target_velocity == pytest.approx(-math.pi / 2)
    assert actuated_arm.joint("arm_joint").mjc_drive.mode is None  # an MjcActuator writes neither


def test_every_prim_as_the_file_writes_it(tmp_path):
    found = prims(usd_assets.omni(tmp_path / "omni.usda"), {})
    paths = [p["path"] for p in found]
    assert paths[0] == "/omni"
    assert all(paths.index(path.rsplit("/", 1)[0]) < i for i, path in enumerate(paths) if path.count("/") > 1)
    by_path = {p["path"]: p for p in found}
    hinge = by_path["/omni/wheel_0_joint"]
    assert hinge["type"] == "PhysicsRevoluteJoint" and hinge["schemas"] == ["PhysicsDriveAPI:angular"]
    assert hinge["relationships"] == {"physics:body0": ["/omni/base"], "physics:body1": ["/omni/wheel_0"]}
    assert hinge["attributes"]["drive:angular:physics:damping"] == "1.0"
    # a collider: its body, approximation and the physics material bound to it for physics
    roller = by_path["/omni/wheel_0_roller_00/collider"]
    assert roller["collider"] == {
        "body": "/omni/wheel_0_roller_00",
        "approximation": "convexHull",
        "material": {"path": "/omni/rubber", "static_friction": 1.0, "dynamic_friction": 1.0, "restitution": 0.0},
    }
    assert roller["relationships"] == {"material:binding:physics": ["/omni/rubber"]}
    assert by_path["/omni/base/collider"]["collider"] == {"body": "/omni/base", "approximation": None, "material": None}
    assert "collider" not in by_path["/omni/base"]
    # a long array: its first items, cut so that its length always shows
    points = roller["attributes"]["points"]
    assert points.startswith("[(") and points.endswith(", …] (144 values)") and len(points) <= 160


def test_the_gripper_site(gripper):
    (site,) = gripper.sites
    assert site.body == "/unit_gripper/hand"
    assert site.centre == pytest.approx([0, 0, 0.08])
    assert (site.forward, site.line) == (pytest.approx([0, 0, 1]), pytest.approx([0, 1, 0]))
    assert site.closing == pytest.approx([-1, 0, 0])  # forward x line
    assert (site.opening, site.pad, site.payload) == (pytest.approx(0.06), pytest.approx(0.02), 1.0)


def test_a_package_from_another_maker(tmp_path):
    """Polygons, a mass left to the engine, a joint that targets a mesh inside a body, a body nested
    in a body, a rest position, a speed limit in a variant, a PhysX mimic joint and a disabled joint."""
    path = tmp_path / "other.usda"
    stage = usd_assets.new_stage(path, "other")
    root = stage.GetDefaultPrim()
    UsdPhysics.RigidBodyAPI.Apply(UsdGeom.Xform.Define(stage, "/other/base").GetPrim())  # no MassAPI
    for b in ("/other/base", "/other/base/link"):
        hull = UsdGeom.Mesh.Define(stage, f"{b}/hull")
        hull.CreatePointsAttr([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1)])
        hull.CreateFaceVertexCountsAttr([4, 3])  # a quad and a triangle
        hull.CreateFaceVertexIndicesAttr([0, 1, 2, 3, 0, 1, 4])
        UsdPhysics.CollisionAPI.Apply(hull.GetPrim())
    link = stage.GetPrimAtPath("/other/base/link")
    UsdPhysics.RigidBodyAPI.Apply(link)
    UsdPhysics.MassAPI.Apply(link).CreateMassAttr(2.0)
    j = UsdPhysics.RevoluteJoint.Define(stage, "/other/hinge")
    j.CreateBody0Rel().SetTargets(["/other/base/hull"])
    j.CreateBody1Rel().SetTargets(["/other/base/link"])
    j.CreateAxisAttr("Z")
    j.CreateLowerLimitAttr(-10.0)
    j.CreateUpperLimitAttr(10.0)
    j.GetPrim().CreateAttribute("state:angular:physics:position", Sdf.ValueTypeNames.Float).Set(5.0)
    j.GetPrim().CreateAttribute("physxMimicJoint:rotZ:gearing", Sdf.ValueTypeNames.Float).Set(1.0)
    j.GetPrim().CreateRelationship("physxMimicJoint:rotZ:referenceJoint").SetTargets(["/other/off"])
    UsdPhysics.FixedJoint.Define(stage, "/other/off").CreateJointEnabledAttr(False)
    sets = root.GetVariantSets().AddVariantSet("PhysX")
    for v in ("Enabled", "Disabled"):
        sets.AddVariant(v)
    sets.SetVariantSelection("Enabled")
    with sets.GetVariantEditContext():
        stage.OverridePrim("/other/hinge").CreateAttribute("physxJoint:maxJointVelocity", Sdf.ValueTypeNames.Float).Set(
            90.0
        )
    sets.SetVariantSelection("Disabled")
    stage.Save()

    asset = read_asset(path)
    assert asset.bodies["/other/base"].mass is None and asset.bodies["/other/base/link"].mass == 2.0
    assert [h.name for h in asset.bodies["/other/base"].hulls] == ["hull"]  # the link's hull is the link's
    assert asset.bodies["/other/base"].hulls[0].triangles.tolist() == [[0, 1, 2], [0, 2, 3], [0, 1, 4]]
    (hinge,) = asset.joints  # the disabled joint is left out
    assert (hinge.body0, hinge.body1) == ("/other/base", "/other/base/link")
    assert (hinge.rest, hinge.max_speed) == (pytest.approx(math.radians(5)), math.inf)
    assert (hinge.mimic.leader, hinge.mimic.ratio) == ("off", -1.0)  # PhysX: follower + gearing x leader = 0
    assert read_asset(path, {"PhysX": "Enabled"}).joints[0].max_speed == pytest.approx(math.radians(90))
    assert choose_variants(path, ["Newton", "PhysX"], []) == {"PhysX": "Enabled"}
    assert choose_variants(path, ["PhysX"], ["PhysX=Disabled"]) == {"PhysX": "Disabled"}
    with pytest.raises(AssetError, match="no variant 'PhysX=Off'"):
        choose_variants(path, [], ["PhysX=Off"])


def _speed_limit(prim, value, axis=None):
    """physxJoint:maxJointVelocity, or with an axis the maxJointVelocity of that axis's PhysxJointAxisAPI."""
    name = "physxJoint:maxJointVelocity"
    if axis is not None:
        prim.AddAppliedSchema(f"PhysxJointAxisAPI:{axis}")
        name = f"physxJointAxis:{axis}:maxJointVelocity"
    prim.CreateAttribute(name, Sdf.ValueTypeNames.Float).Set(value)


def test_a_speed_limit_per_axis(tmp_path):
    """PhysxJointAxisAPI's maxJointVelocity for the joint's own axis takes precedence over physxJoint:maxJointVelocity,
    as the PhysX schema says, in the same units: deg/s for "angular", m/s for "linear". Another axis's is not read."""
    path = usd_assets.cabinet(tmp_path / "cabinet.usda")
    stage = Usd.Stage.Open(str(path))
    door, drawer = (stage.GetPrimAtPath(f"/unit_cabinet/{name}") for name in ("door_joint", "drawer_joint"))
    _speed_limit(door, 90.0)
    _speed_limit(door, 45.0, "angular")
    _speed_limit(drawer, 0.5)
    _speed_limit(drawer, 9.0, "angular")  # not the axis of a prismatic joint
    stage.Save()
    asset = read_asset(path)
    assert asset.joint("door_joint").max_speed == pytest.approx(math.radians(45))
    assert asset.joint("drawer_joint").max_speed == pytest.approx(0.5)  # the joint's own value
    _speed_limit(drawer, 0.2, "linear")
    stage.Save()
    assert read_asset(path).joint("drawer_joint").max_speed == pytest.approx(0.2)


def test_a_speed_limit_per_d6_axis(tmp_path):
    """Each free axis of a D6 joint reads its own PhysxJointAxisAPI instance ("rotX" to "rotZ"), else the joint's."""
    stage = usd_assets.new_stage(tmp_path / "d6.usda", "r")
    for name in ("a", "b"):
        UsdPhysics.RigidBodyAPI.Apply(UsdGeom.Xform.Define(stage, f"/r/{name}").GetPrim())
    handle = UsdPhysics.Joint.Define(stage, "/r/handle")
    handle.CreateBody0Rel().SetTargets(["/r/a"])
    handle.CreateBody1Rel().SetTargets(["/r/b"])
    prim = handle.GetPrim()
    for axis in ("transX", "transY", "transZ", "rotZ"):  # locked: low above high
        limit = UsdPhysics.LimitAPI.Apply(prim, axis)
        limit.CreateLowAttr(1.0)
        limit.CreateHighAttr(-1.0)
    _speed_limit(prim, 90.0)
    _speed_limit(prim, 30.0, "rotY")
    _speed_limit(prim, 9.0, "angular")  # not an axis of a D6 joint
    stage.Save()
    asset = read_asset(tmp_path / "d6.usda")
    assert [j.name for j in asset.joints] == ["handle:rotX", "handle:rotY"]
    assert asset.joint("handle:rotX").max_speed == pytest.approx(math.radians(90))
    assert asset.joint("handle:rotY").max_speed == pytest.approx(math.radians(30))


def _newton_speed_limit(prim, value):
    """newton:velocityLimit on NewtonJointAPI, as Isaac Sim 6.1's URDF importer writes it: deg/s or m/s."""
    prim.AddAppliedSchema("NewtonJointAPI")
    prim.CreateAttribute("newton:velocityLimit", Sdf.ValueTypeNames.Float).Set(value)


def test_a_speed_limit_from_the_newton_schema(tmp_path):
    """newton:velocityLimit, in the units of physxJoint:maxJointVelocity, when the joint has no PhysX speed limit:
    an asset that Isaac Sim 6.1 imports from URDF has only that one. A PhysX value comes first. inf is no limit."""
    path = usd_assets.cabinet(tmp_path / "cabinet.usda")
    stage = Usd.Stage.Open(str(path))
    door, drawer = (stage.GetPrimAtPath(f"/unit_cabinet/{name}") for name in ("door_joint", "drawer_joint"))
    _newton_speed_limit(door, math.degrees(2.0))  # <limit velocity="2.0"> in the URDF, in rad/s
    _newton_speed_limit(drawer, 0.3)
    stage.Save()
    asset = read_asset(path)
    assert asset.joint("door_joint").max_speed == pytest.approx(2.0)
    assert asset.joint("drawer_joint").max_speed == pytest.approx(0.3)
    _speed_limit(door, 90.0)
    _speed_limit(drawer, 0.2, "linear")
    stage.Save()
    asset = read_asset(path)
    assert asset.joint("door_joint").max_speed == pytest.approx(math.radians(90))
    assert asset.joint("drawer_joint").max_speed == pytest.approx(0.2)
    door.RemoveProperty("physxJoint:maxJointVelocity")
    door.GetAttribute("newton:velocityLimit").Set(math.inf)
    stage.Save()
    assert read_asset(path).joint("door_joint").max_speed == math.inf


def test_a_box_collider_with_scale(tmp_path):
    stage = usd_assets.new_stage(tmp_path / "box.usda", "root")
    usd_assets.body(stage, "/root/door", (0, 0, 1), 2.0)
    usd_assets.box_collider(stage, "/root/door/C001", (0, 0, 0), (0.3, 0.02, 0.2))
    stage.Save()
    (hull,) = read_asset(tmp_path / "box.usda").bodies["/root/door"].hulls
    assert hull.name == "C001" and hull.points.shape == (8, 3) and hull.triangles.shape == (12, 3)
    assert hull.points.min(axis=0) == pytest.approx([-0.3, -0.02, -0.2])
    assert hull.points.max(axis=0) == pytest.approx([0.3, 0.02, 0.2])


def test_a_sphere_collider_with_scale(tmp_path):
    """A ball caster or a wheel modelled as a ball: the reader keeps its centre and its largest scale."""
    stage = usd_assets.new_stage(tmp_path / "ball.usda", "root")
    usd_assets.body(stage, "/root/caster", (0, 0, 0.1), 0.1)
    ball = UsdGeom.Sphere.Define(stage, "/root/caster/ball")
    ball.GetRadiusAttr().Set(0.02)
    ball.AddTranslateOp().Set(Gf.Vec3d(0.01, 0, 0))
    ball.AddScaleOp().Set(Gf.Vec3f(1.0, 1.5, 1.0))
    UsdPhysics.CollisionAPI.Apply(ball.GetPrim())
    stage.Save()
    body = read_asset(tmp_path / "ball.usda").bodies["/root/caster"]
    (sphere,) = body.spheres
    assert sphere.name == "ball" and sphere.radius == pytest.approx(0.03)
    assert sphere.centre == pytest.approx([0.01, 0, 0]) and body.colliders == 1


def _round_collider(stage, schema, path, axis, radius, height, scale=(1, 1, 1), centre=(0, 0, 0)):
    shape = schema.Define(stage, path)
    shape.CreateAxisAttr(axis)
    shape.CreateRadiusAttr(radius)
    shape.CreateHeightAttr(height)
    shape.AddTranslateOp().Set(Gf.Vec3d(*centre))
    shape.AddScaleOp().Set(Gf.Vec3f(*scale))
    UsdPhysics.CollisionAPI.Apply(shape.GetPrim())
    return shape.GetPrim()


# its new name is not in OpenUSD 25.5, the oldest version this package takes
@pytest.mark.filterwarnings("ignore:LoadUsdPhysicsFromRange is deprecated:DeprecationWarning")
@pytest.mark.parametrize("schema", [UsdGeom.Cylinder, UsdGeom.Capsule, UsdGeom.Cone])
@pytest.mark.parametrize("axis", ["X", "Y", "Z"])
@pytest.mark.parametrize("scale", [(1.0, 1.0, 1.0), (0.1, 0.1, 0.1), (0.1, 0.2, 0.3), (-0.1, 0.2, -0.3)])
def test_a_round_collider_has_the_size_that_openusd_gives_the_engines(tmp_path, schema, axis, scale):
    """The radius, height and axis with the scale of the prim, as UsdPhysics' own parser reads them."""
    path = tmp_path / "round.usda"
    stage = usd_assets.new_stage(path, "root")
    usd_assets.body(stage, "/root/part", (0, 0, 1), 1.0)
    _round_collider(stage, schema, "/root/part/round", axis, 0.5, 2.0, scale, centre=(0.1, 0, 0))
    stage.Save()
    parsed = UsdPhysics.LoadUsdPhysicsFromRange(stage, ["/root"])
    ((_, (theirs,)),) = [found for kind, found in parsed.items() if str(kind).endswith("Shape")]
    body = read_asset(path).bodies["/root/part"]
    assert body.colliders == 1 and not body.unread_colliders
    along = np.eye(3)["XYZ".index(axis)]
    if schema is UsdGeom.Cone:
        (hull,) = body.hulls
        out = (hull.points - [0.1, 0, 0]) @ along
        across = np.linalg.norm(hull.points - [0.1, 0, 0] - np.outer(out, along), axis=1)
        assert (np.abs(out).max(), across.max()) == pytest.approx((theirs.halfHeight, theirs.radius))
        volume = _closed_volume(hull.points, hull.triangles)  # closed, with its triangles turned one way
        assert volume == pytest.approx(math.pi * theirs.radius**2 * 2 * theirs.halfHeight / 3, rel=0.002)
        return
    (side,) = body.cylinders or [c.side for c in body.capsules]
    assert (side.radius, side.height) == pytest.approx((theirs.radius, 2 * theirs.halfHeight))
    assert side.centre == pytest.approx([0.1, 0, 0]) and abs(side.axis @ along) == pytest.approx(1.0)
    if schema is UsdGeom.Capsule:  # the height is without the round ends
        (capsule,) = body.capsules
        assert [abs((end.centre - side.centre) @ along) for end in capsule.ends] == pytest.approx([side.height / 2] * 2)
        assert [end.radius for end in capsule.ends] == [side.radius] * 2


def test_the_apex_of_a_cone_is_at_the_end_of_its_axis(tmp_path):
    stage = usd_assets.new_stage(tmp_path / "cone.usda", "root")
    usd_assets.body(stage, "/root/cone", (0, 0, 0.15), 1.0)
    _round_collider(stage, UsdGeom.Cone, "/root/cone/col", "Z", 0.1, 0.3)
    stage.Save()
    (hull,) = read_asset(tmp_path / "cone.usda").bodies["/root/cone"].hulls
    assert hull.points[hull.points[:, 2] > 0] == pytest.approx(np.array([[0, 0, 0.15]]))
    assert not hull.convex_hull  # its 65 points get no note on hulls of more than 64 vertices


def test_a_collider_that_is_switched_off_or_of_another_type(tmp_path):
    """One that is switched off touches nothing, and the reader leaves it out. One of a type that the reader does not
    read is kept by name, for a note."""
    stage = usd_assets.new_stage(tmp_path / "part.usda", "root")
    usd_assets.body(stage, "/root/part", (0, 0, 1), 1.0)
    usd_assets.box_collider(stage, "/root/part/box", (0, 0, 0), (0.1, 0.1, 0.1))
    for name, schema in (("off", UsdGeom.Cube), ("off_plane", UsdGeom.Plane)):
        prim = schema.Define(stage, f"/root/part/{name}").GetPrim()
        UsdPhysics.CollisionAPI.Apply(prim).CreateCollisionEnabledAttr(False)
    for name, schema in (("plane", UsdGeom.Plane), ("group", UsdGeom.Xform)):
        UsdPhysics.CollisionAPI.Apply(schema.Define(stage, f"/root/part/{name}").GetPrim())
    stage.Save()
    body = read_asset(tmp_path / "part.usda").bodies["/root/part"]
    assert [h.name for h in body.hulls] == ["box"] and body.colliders == 1
    assert body.unread_colliders == ("plane (Plane)", "group (Xform)")
    assert body.volume == pytest.approx(0.2**3)


def _mesh_collider(stage, path, points, triangles, approximation=None):
    mesh = UsdGeom.Mesh.Define(stage, path)
    mesh.CreatePointsAttr([Gf.Vec3f(*map(float, p)) for p in points])
    mesh.CreateFaceVertexCountsAttr([3] * len(triangles))
    mesh.CreateFaceVertexIndicesAttr([int(i) for t in triangles for i in t])
    UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
    if approximation:
        UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr(approximation)


def test_a_mesh_collider_follows_its_approximation(tmp_path):
    """convexHull keeps the hull of the points, boundingSphere and boundingCube give a sphere and a box, as Newton
    builds them, and a mesh with no approximation, or one the reader does not build, keeps every point."""
    grid = [-0.03, 0.0, 0.03]
    inside = np.array([(x, y, z) for x in grid for y in grid for z in grid])  # points a hull leaves out
    box = 0.1 * CUBE_CORNERS * [2, 1, 0.5]  # 0.4 x 0.2 x 0.1 m
    points = np.vstack([box, inside])
    triangles = np.array([[0, i, i + 1] for i in range(1, len(points) - 1)])  # any faces: the reader keeps them
    stage = usd_assets.new_stage(tmp_path / "meshes.usda", "root")
    usd_assets.body(stage, "/root/part", (0, 0, 1), 1.0)
    for name, approximation in [("hull", "convexHull"), ("ball", "boundingSphere"), ("box", "boundingCube"),
                                ("plain", None), ("pieces", "convexDecomposition")]:  # fmt: skip
        _mesh_collider(stage, f"/root/part/{name}", points, triangles, approximation)
    flat = np.array([[0, 0, 0], [0.1, 0, 0], [0, 0.1, 0], [0.1, 0.1, 0]])
    _mesh_collider(stage, "/root/part/flat", flat, [[0, 1, 2], [1, 3, 2]], "convexHull")
    stage.Save()
    part = read_asset(tmp_path / "meshes.usda").bodies["/root/part"]
    hulls = {h.name: h for h in part.hulls}
    assert sorted(hulls) == ["box", "flat", "hull", "pieces", "plain"] and part.colliders == 6
    hull = hulls["hull"]
    assert len(hull.points) == 8 and len(hull.triangles) == 12 and hull.triangles.max() == 7
    assert sorted(map(tuple, hull.points.round(6))) == sorted(map(tuple, box.round(6)))
    assert len(hulls["plain"].points) == len(hulls["pieces"].points) == len(points)
    assert len(hulls["flat"].points) == 4  # a flat mesh has no hull: kept as it is
    assert [name for name, h in sorted(hulls.items()) if h.convex_hull] == ["hull"]  # its points are the hull's
    (ball,) = part.spheres
    assert ball.name == "ball" and ball.centre == pytest.approx(points.mean(axis=0))
    assert ball.radius == pytest.approx(np.linalg.norm(points - points.mean(axis=0), axis=1).max())
    corners = hulls["box"].points
    assert len(corners) == 8 and np.ptp(corners, axis=0) == pytest.approx([0.4, 0.2, 0.1], abs=1e-6)


def test_a_scaled_body_keeps_its_scale_in_the_colliders(tmp_path):
    """Engines report a body's pose without scale, so the scale goes into the collider points."""
    stage = usd_assets.new_stage(tmp_path / "scaled.usda", "root")
    prim = usd_assets.body(stage, "/root/crate", (0, 0, 0.5), 1.0, com=(0, 0, 0.1))
    UsdGeom.Xform(prim).AddScaleOp().Set(Gf.Vec3f(2, 2, 2))
    usd_assets.box_collider(stage, "/root/crate/collider", (0, 0, 0), (0.1, 0.1, 0.1))
    stage.Save()
    crate = read_asset(tmp_path / "scaled.usda").bodies["/root/crate"]
    assert crate.pose[:3, :3] == pytest.approx(np.eye(3)) and crate.pose[:3, 3] == pytest.approx([0, 0, 0.5])
    assert crate.hulls[0].points.max(axis=0) == pytest.approx([0.2, 0.2, 0.2])
    assert crate.com == pytest.approx([0, 0, 0.2])


def test_d6_joint_axes(tmp_path):
    """Each free axis becomes a joint. A locked axis (low above high) is left out."""
    stage = usd_assets.new_stage(tmp_path / "d6.usda", "r")
    for name in ("a", "b"):
        UsdPhysics.RigidBodyAPI.Apply(UsdGeom.Xform.Define(stage, f"/r/{name}").GetPrim())
    handle = UsdPhysics.Joint.Define(stage, "/r/handle")
    handle.CreateBody0Rel().SetTargets(["/r/a"])
    handle.CreateBody1Rel().SetTargets(["/r/b"])
    prim = handle.GetPrim()
    for axis, low, high in (("transX", 1, -1), ("transY", 1, -1), ("transZ", 1, -1), ("rotZ", 1, -1),
                            ("rotX", -45, 45), ("rotY", 0, 28.6)):  # fmt: skip
        limit = UsdPhysics.LimitAPI.Apply(prim, axis)
        limit.CreateLowAttr(low)
        limit.CreateHighAttr(high)
    prim.CreateAttribute("mjcf:rotX:name", Sdf.ValueTypeNames.String).Set("handle_temp_joint")
    UsdPhysics.DriveAPI.Apply(prim, "rotY").CreateStiffnessAttr(2.0)
    prim.CreateAttribute("physxJointAxis:rotY:staticFrictionEffort", Sdf.ValueTypeNames.Float).Set(1.5)
    stage.Save()
    asset = read_asset(tmp_path / "d6.usda")
    assert [(j.name, j.kind, j.axis, j.d6) for j in asset.joints] == [
        ("handle_temp_joint", "revolute", "X", "handle"),
        ("handle:rotY", "revolute", "Y", "handle"),
    ]
    rot_y = asset.joint("handle:rotY")
    assert rot_y.upper == pytest.approx(math.radians(28.6)) and rot_y.drive.stiffness == pytest.approx(
        2.0 * 180 / math.pi
    )
    assert asset.joint("handle_temp_joint").drive is None
    assert rot_y.physx_static_friction_effort == 1.5  # a friction effort belongs to its own axis
    assert asset.joint("handle_temp_joint").physx_static_friction_effort == 0.0


@pytest.mark.parametrize("instances", [False, True])
def test_joints_with_one_name_get_names_of_their_own(tmp_path, instances):
    """A robot that references one arm file twice has two joints joint1. Each check finds a joint by its name, so one
    would hide the other."""
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda", weak="left", instances=instances))
    assert [(j.name, j.repeated, j.prim) for j in asset.joints] == [
        ("root_joint", "", "/two_arms/root_joint"),
        ("left/joint1", "joint1", "/two_arms/left/joint1"),
        ("right/joint1", "joint1", "/two_arms/right/joint1"),
    ]
    assert asset.joint("left/joint1").drive.force_limit == pytest.approx(0.1)
    assert asset.joint("right/joint1").drive.force_limit == 50.0


def named_joints(path, *prims):
    """An asset with two bodies and a fixed joint between them at each of these paths below the default prim."""
    stage = usd_assets.new_stage(path, "r")
    for name in ("a", "b"):
        UsdPhysics.RigidBodyAPI.Apply(UsdGeom.Xform.Define(stage, f"/r/bodies/{name}").GetPrim())
    for prim in prims:
        fixed = UsdPhysics.FixedJoint.Define(stage, f"/r/{prim}")
        fixed.CreateBody0Rel().SetTargets(["/r/bodies/a"])
        fixed.CreateBody1Rel().SetTargets(["/r/bodies/b"])
    stage.Save()
    return stage


@pytest.mark.parametrize(
    ("prims", "names"),
    [
        (("x/hinge", "y/lock"), ["hinge", "lock"]),  # names of their own already
        (("hinge", "x/hinge"), ["r/hinge", "x/hinge"]),
        (("x/arm/hinge", "y/arm/hinge", "lock"), ["x/arm/hinge", "y/arm/hinge", "lock"]),  # arm/hinge is not enough
    ],
)
def test_as_many_prims_above_as_it_takes(tmp_path, prims, names):
    named_joints(tmp_path / "names.usda", *prims)
    assert [j.name for j in read_asset(tmp_path / "names.usda").joints] == names


def test_the_axes_of_d6_joints_get_names_of_their_own(tmp_path):
    """The axes of two D6 joints with one name, and three axes that Isaac Sim's importer names the same."""
    stage = named_joints(tmp_path / "d6.usda", "x/lock")
    for path, named in (("x/leg", {}), ("y/leg", {}), ("p", {"rotX": "hip"}), ("q", {"rotX": "hip", "rotY": "hip"})):
        leg = UsdPhysics.Joint.Define(stage, f"/r/{path}")
        leg.CreateBody0Rel().SetTargets(["/r/bodies/a"])
        leg.CreateBody1Rel().SetTargets(["/r/bodies/b"])
        for axis in ("transX", "transY", "transZ", "rotZ"):
            limit = UsdPhysics.LimitAPI.Apply(leg.GetPrim(), axis)
            limit.CreateLowAttr(1.0)
            limit.CreateHighAttr(-1.0)  # locked
        for axis, name in named.items():
            leg.GetPrim().CreateAttribute(f"mjcf:{axis}:name", Sdf.ValueTypeNames.String).Set(name)
    stage.Save()
    assert [j.name for j in read_asset(tmp_path / "d6.usda").joints] == [
        "lock", "x/leg:rotX", "x/leg:rotY", "y/leg:rotX", "y/leg:rotY",
        "r/p/hip#1", "p:rotY", "r/q/hip#1", "r/q/hip#2",
    ]  # fmt: skip


def test_a_joint_with_the_name_of_the_one_to_the_world_does_not_hold_the_asset(tmp_path):
    """A tool's fixed joint has the name of the base's and comes first in the file. The arm it is on is not the root."""
    stage = Usd.Stage.Open(str(usd_assets.arm(tmp_path / "arm.usda")))
    tool = usd_assets.body(stage, "/unit_arm/tool", (0, 0, 0.5), 0.1)
    held = UsdPhysics.FixedJoint.Define(stage, "/unit_arm/arm/root_joint")
    held.CreateBody0Rel().SetTargets(["/unit_arm/arm"])
    held.CreateBody1Rel().SetTargets([tool.GetPath()])
    stage.Save()
    asset = read_asset(tmp_path / "arm.usda")
    assert asset.world_fixed == ("unit_arm/root_joint",) and asset.root_body == "/unit_arm/base"


def test_a_mimic_follows_the_leader_of_its_own_arm(tmp_path):
    path = usd_assets.two_arms(tmp_path / "two.usda")
    stage = Usd.Stage.Open(str(path))
    follower = usd_assets.joint(
        stage, UsdPhysics.RevoluteJoint, "/two_arms/follower", "/two_arms/base", "/two_arms/left/link1", (0, 0, 0), "Y"
    )
    rel = follower.CreateRelationship("newton:mimicJoint")
    for leader, name in (("left/joint1", "left/joint1"), ("right/joint1", "right/joint1"), ("base", "base")):
        rel.SetTargets([f"/two_arms/{leader}"])
        stage.Save()
        assert read_asset(path).joint("follower").mimic.leader == name
    # a leader that is switched off is no joint, so the one that shares its name does not lead instead
    rel.SetTargets(["/two_arms/left/joint1"])
    UsdPhysics.Joint(stage.GetPrimAtPath("/two_arms/left/joint1")).CreateJointEnabledAttr(False)
    stage.Save()
    asset = read_asset(path)
    assert asset.joint("joint1").prim == "/two_arms/right/joint1"
    assert asset.joint("follower").mimic.leader == "/two_arms/left/joint1"


def test_a_wheel_described_by_a_name_that_two_joints_have(rover, tmp_path):
    """The description would drive one wheel for both, so it must say which joint it means."""
    path = usd_assets.rover(tmp_path / "rover.usda")
    stage = Usd.Stage.Open(str(path))
    (left, right) = (w.name for w in rover.wheeled.wheels)
    layer = stage.GetRootLayer()
    for side, name in (("left", left), ("right", right)):
        source = rover.joint(name).prim
        UsdGeom.Xform.Define(stage, f"/rover/{side}")
        assert Sdf.CopySpec(layer, source, layer, f"/rover/{side}/spin")
        stage.RemovePrim(source)
    data = dict(layer.customLayerData)
    wheels = data["SimReady_Metadata"]["mobile"]["wheels"]
    data["SimReady_Metadata"]["mobile"]["wheels"] = {"spin": wheels[left]}
    layer.customLayerData = data
    stage.Save()
    with pytest.raises(AssetError, match=r"describes spin, and 2 joints have that name.*left/spin, right/spin"):
        read_asset(path)
    data["SimReady_Metadata"]["mobile"]["wheels"] = {"left/spin": wheels[left], "right/spin": wheels[right]}
    layer.customLayerData = data
    stage.Save()
    asset = read_asset(path)
    assert [asset.joint(w.name).prim for w in asset.wheeled.wheels] == ["/rover/left/spin", "/rover/right/spin"]


def test_the_body_that_is_the_root_of_the_articulation(soft_arm, arm, prop):
    assert soft_arm.articulation_roots == ("/soft_arm/base",) and soft_arm.root_on_body == "/soft_arm/base"
    assert arm.articulation_roots == ("/unit_arm",) and arm.root_on_body is None
    assert prop.articulation_roots == () and prop.root_on_body is None and not prop.articulated


def test_the_only_root_counts_on_another_body_too(soft_arm):
    """The fixed joint then holds a link of an articulation that starts elsewhere: PhysX's base is free too."""
    on_the_link = dataclasses.replace(soft_arm, articulation_roots=("/soft_arm/upper",))
    assert on_the_link.root_body == "/soft_arm/base" and on_the_link.root_on_body == "/soft_arm/upper"
    # of two articulations, only the one of the root body is known to be the arm's
    two = dataclasses.replace(soft_arm, articulation_roots=("/soft_arm/upper", "/soft_arm/turret"))
    assert two.root_on_body is None


def test_a_d6_joint_to_the_world_with_every_axis_free_is_left_out(loose_arm, tmp_path):
    """Isaac Sim's articulation root (Franka Panda): PhysX keeps the base in place with it, Newton does not build it.
    With one axis limited, it is read as a joint."""
    assert [j.name for j in loose_arm.joints] == ["arm_joint"] and loose_arm.free_roots == ("/unit_arm/rootJoint",)
    assert not loose_arm.world_fixed and loose_arm.held and loose_arm.root_body == "/unit_arm/base"
    path = usd_assets.loose_arm(tmp_path / "limited.usda")
    stage = Usd.Stage.Open(str(path))
    limit = UsdPhysics.LimitAPI.Apply(stage.GetPrimAtPath("/unit_arm/rootJoint"), "transZ")
    limit.CreateLowAttr(1.0)
    limit.CreateHighAttr(-1.0)  # locked
    stage.Save()
    limited = read_asset(path)
    assert limited.free_roots == () and len([j for j in limited.joints if j.d6 == "rootJoint"]) == 5


def test_inertia_from_the_file(tmp_path):
    """diagonalInertia, in kg m^2; (0, 0, 0) leaves it to the engine."""
    stage = usd_assets.new_stage(tmp_path / "inertia.usda", "r")
    usd_assets.body(stage, "/r/given", (0, 0, 0), 2.0, inertia=(0.01, 0.02, 0.03))
    usd_assets.body(stage, "/r/computed", (1, 0, 0), 2.0, inertia=(0, 0, 0))
    stage.Save()
    asset = read_asset(tmp_path / "inertia.usda")
    assert asset.bodies["/r/given"].inertia == pytest.approx([0.01, 0.02, 0.03])
    assert asset.bodies["/r/computed"].inertia is None


def test_files_that_are_not_assets(tmp_path):
    empty = Usd.Stage.CreateNew(str(tmp_path / "empty.usda"))
    empty.Save()
    with pytest.raises(AssetError, match="no default prim"):
        read_asset(tmp_path / "empty.usda")
    stage = usd_assets.new_stage(tmp_path / "visual.usda", "visual")
    UsdGeom.Cube.Define(stage, "/visual/cube")
    stage.Save()
    with pytest.raises(AssetError, match="no rigid body"):
        read_asset(tmp_path / "visual.usda")


@pytest.mark.parametrize(
    ("metadata", "said"),
    [
        ({"metersPerUnit": 0.01}, "metersPerUnit is 0.01, not 1."),
        ({"upAxis": "Y"}, "upAxis is Y, not Z."),
        ({"kilogramsPerUnit": 0.001}, "kilogramsPerUnit is 0.001, not 1."),
        ({"metersPerUnit": 0.01, "upAxis": "Y"}, "metersPerUnit is 0.01, not 1; upAxis is Y, not Z."),
        ({"metersPerUnit": None}, "metersPerUnit is 0.01 (not given: the default of USD), not 1."),
        ({"upAxis": None}, "upAxis is Y (not given: the default of USD), not Z."),
    ],
)
def test_a_file_in_other_units_is_refused(tmp_path, metadata, said):
    path = usd_assets.prop(tmp_path / "prop.usda")
    read_asset(path)
    stage = Usd.Stage.Open(str(path))
    for name, value in metadata.items():
        stage.ClearMetadata(name) if value is None else stage.SetMetadata(name, value)
    stage.Save()
    with pytest.raises(AssetError) as refused:
        read_asset(path)
    assert str(refused.value).startswith(f"prop.usda: {said} The checks do not convert units")


def test_physx_joint_friction(tmp_path):
    path = usd_assets.cabinet(tmp_path / "cabinet.usda")
    stage = Usd.Stage.Open(str(path))
    hinge = stage.GetPrimAtPath("/unit_cabinet/door_joint")
    hinge.CreateAttribute("physxJoint:jointFriction", Sdf.ValueTypeNames.Float).Set(5.0)
    stage.Save()
    asset = read_asset(path)
    assert asset.joint("door_joint").physx_friction == pytest.approx(5.0)
    assert asset.joint("drawer_joint").physx_friction == 0.0


def test_physx_friction_efforts_per_axis(tmp_path):
    """PhysxJointAxisAPI, as Isaac Sim's importers write a joint's friction after 6.1: an effort for each axis, in N m
    or N, read as written (no degrees in it). The instance of another axis is not the joint's."""
    path = usd_assets.cabinet(tmp_path / "cabinet.usda")
    stage = Usd.Stage.Open(str(path))

    def efforts(joint, axis, static, dynamic):
        prim = stage.GetPrimAtPath(f"/unit_cabinet/{joint}")
        prim.AddAppliedSchema(f"PhysxJointAxisAPI:{axis}")
        prim.CreateAttribute(f"physxJointAxis:{axis}:staticFrictionEffort", Sdf.ValueTypeNames.Float).Set(static)
        prim.CreateAttribute(f"physxJointAxis:{axis}:dynamicFrictionEffort", Sdf.ValueTypeNames.Float).Set(dynamic)

    efforts("door_joint", "angular", 3.5, 2.0)
    efforts("drawer_joint", "linear", 20.0, 15.0)
    efforts("drawer_joint", "angular", 99.0, 99.0)  # not the axis of a prismatic joint
    stage.Save()
    asset = read_asset(path)
    door, drawer = asset.joint("door_joint"), asset.joint("drawer_joint")
    assert (door.physx_static_friction_effort, door.physx_dynamic_friction_effort) == (3.5, 2.0)
    assert (drawer.physx_static_friction_effort, drawer.physx_dynamic_friction_effort) == (20.0, 15.0)
    assert door.physx_friction == 0.0  # the coefficient of physxJoint:jointFriction stays apart


def test_a_wheel_rolls_forward_unless_its_description_says_otherwise(rover, omni, tmp_path):
    assert [w.roll for w in rover.wheeled.wheels] == [(1.0, 0.0), (1.0, 0.0)]
    assert omni.wheeled.drive == "omni" and omni.wheeled.wheels[0].roll == pytest.approx((0.7071068, -0.7071068))
    path = usd_assets.omni(tmp_path / "omni.usda")
    layer = Sdf.Layer.FindOrOpen(str(path))
    data = dict(layer.customLayerData)
    data["SimReady_Metadata"]["mobile"]["wheels"]["wheel_0_joint"]["roll"] = Vt.DoubleArray([0.0, 2.0])
    layer.customLayerData = data
    layer.Save()
    assert read_asset(path).wheeled.wheels[0].roll == (0.0, 1.0)  # a unit vector
    data["SimReady_Metadata"]["mobile"]["wheels"]["wheel_0_joint"]["roll"] = Vt.DoubleArray([0.0, 0.0])
    layer.customLayerData = data
    layer.Save()
    with pytest.raises(AssetError, match="roll"):
        read_asset(path)


def test_an_ackermann_robot_steers_ahead_of_or_behind_its_axle(corners, tmp_path):
    assert {s.name: s.x for s in corners.wheeled.steering} == {
        "front_left_steer_joint": 0.3, "front_right_steer_joint": 0.3,
        "rear_left_steer_joint": -0.3, "rear_right_steer_joint": -0.3,
    }  # fmt: skip
    path = usd_assets.corners(tmp_path / "corners.usda")
    layer = Sdf.Layer.FindOrOpen(str(path))
    data = dict(layer.customLayerData)
    data["SimReady_Metadata"]["mobile"]["axle_center"] = Vt.DoubleArray([0.3, 0.0])  # the front axle
    layer.customLayerData = data
    layer.Save()
    with pytest.raises(AssetError, match="front_left_steer_joint is on the line across the robot"):
        read_asset(path)
    data["SimReady_Metadata"]["mobile"]["axle_center"] = Vt.DoubleArray([0.0, 0.0])
    data["SimReady_Metadata"]["mobile"]["steering"]["rear_right_steer_joint"]["lower"] = 5.0
    layer.customLayerData = data
    layer.Save()
    with pytest.raises(AssetError, match="rear_right_steer_joint does not have straight ahead"):
        read_asset(path)


def test_the_root_body_with_joints_written_from_the_outer_links_in(rover, arm, loose_arm):
    """Isaac Sim's Leatherback writes each joint with the part nearer the chassis as body1. Then the wheels are
    carried by nothing, and the root is the body with the most joints: the chassis, not a wheel."""

    def reversed_joints(asset):
        flipped = [
            dataclasses.replace(j, body0=j.body1, body1=j.body0) if j.body0 and j.body1 else j for j in asset.joints
        ]
        return dataclasses.replace(asset, joints=tuple(flipped))

    assert rover.root_body == reversed_joints(rover).root_body == "/rover/base"
    # a body fixed to the world is the root, whichever way the other joints go
    assert arm.root_body == reversed_joints(arm).root_body == "/unit_arm/base"
    # a single chain written the other way has one body that nothing carries, and it is the root
    assert reversed_joints(loose_arm).root_body == "/unit_arm/arm"


def test_the_volume_of_a_body_is_that_of_its_colliders_as_written(tmp_path):
    """Cubes and round shapes with their scale, and a closed mesh as it is written, not as the engine approximates it.
    A body with a mesh that is not closed, or with no collider, has no volume."""
    stage = usd_assets.new_stage(tmp_path / "volume.usda", "root")
    usd_assets.body(stage, "/root/part", (0, 0, 1), 1.0)
    usd_assets.box_collider(stage, "/root/part/box", (0, 0, 0), (0.3, 0.02, 0.2))  # 0.6 x 0.04 x 0.4 m
    ball = UsdGeom.Sphere.Define(stage, "/root/part/ball")
    ball.GetRadiusAttr().Set(0.1)
    ball.AddScaleOp().Set(Gf.Vec3f(1.0, 2.0, 1.0))  # an ellipsoid as written; the engine builds a ball of 0.2 m
    wheel = UsdGeom.Cylinder.Define(stage, "/root/part/wheel")
    wheel.GetRadiusAttr().Set(0.05)
    wheel.GetHeightAttr().Set(0.02)
    for prim in (ball, wheel):
        UsdPhysics.CollisionAPI.Apply(prim.GetPrim())
    _round_collider(stage, UsdGeom.Capsule, "/root/part/capsule", "X", 0.1, 0.3, scale=(2, 1, 1))
    _round_collider(stage, UsdGeom.Cone, "/root/part/cone", "Y", 0.1, 0.3, scale=(1, 2, 1))
    _mesh_collider(stage, "/root/part/mesh", 0.1 * CUBE_CORNERS + [0, 0, 0.5], CUBE_TRIANGLES, "convexHull")
    usd_assets.body(stage, "/root/shell", (1, 0, 1), 1.0)
    _mesh_collider(stage, "/root/shell/mesh", 0.1 * CUBE_CORNERS, CUBE_TRIANGLES[2:])  # one face left open
    usd_assets.body(stage, "/root/bare", (2, 0, 1), 1.0)
    stage.Save()
    bodies = read_asset(tmp_path / "volume.usda").bodies
    expected = 0.6 * 0.04 * 0.4 + 4 / 3 * math.pi * 0.1**3 * 2 + math.pi * 0.05**2 * 0.02 + 0.2**3
    expected += 2 * math.pi * 0.1**2 * (0.3 + 4 / 3 * 0.1) + 2 * math.pi * 0.1**2 * 0.3 / 3
    assert bodies["/root/part"].volume == pytest.approx(expected)
    assert bodies["/root/shell"].volume is None and bodies["/root/bare"].volume is None


def test_a_mesh_is_closed_when_its_holes_have_no_area():
    """A seam where one edge meets two shorter ones (a T-junction) leaves a hole of no area, as CAD tools do. A
    missing triangle, or one that turns the other way from its neighbours, leaves a hole with area."""
    cube = 0.5 * CUBE_CORNERS  # 1 m on each side
    assert _closed_volume(cube, CUBE_TRIANGLES) == pytest.approx(1.0)
    soup = cube[CUBE_TRIANGLES.ravel()]  # each triangle with its own corners, as an STL writes them
    assert _closed_volume(soup, np.arange(len(soup)).reshape(-1, 3)) == pytest.approx(1.0)
    a, b, c = CUBE_TRIANGLES[0]
    seam = np.vstack([cube, (cube[a] + cube[b]) / 2])  # a point on the edge a-b, on this triangle's side only
    split = np.vstack([[[a, 8, c], [8, b, c]], CUBE_TRIANGLES[1:]])
    assert _closed_volume(seam, split) == pytest.approx(1.0)
    assert _closed_volume(cube, CUBE_TRIANGLES[1:]) is None
    flipped = CUBE_TRIANGLES.copy()
    flipped[0] = flipped[0, ::-1]
    assert _closed_volume(cube, flipped) is None
    assert _closed_volume(cube, CUBE_TRIANGLES[:0]) is None


def test_a_rated_slope_is_read_in_degrees(rover, tmp_path):
    assert rover.wheeled.max_slope is None
    path = usd_assets.rover(tmp_path / "rated.usda")
    layer = Sdf.Layer.FindOrOpen(str(path))
    data = dict(layer.customLayerData)
    data["SimReady_Metadata"]["mobile"]["max_slope"] = 12.5
    layer.customLayerData = data
    layer.Save()
    assert read_asset(path).wheeled.max_slope == 12.5
    data["SimReady_Metadata"]["mobile"]["max_slope"] = 90.0
    layer.customLayerData = data
    layer.Save()
    with pytest.raises(AssetError, match="max_slope"):
        read_asset(path)


def test_a_wheel_reads_its_max_acceleration(rover, tmp_path):
    assert all(w.max_acceleration is None for w in rover.wheeled.wheels)
    path = usd_assets.rover(tmp_path / "ramped.usda")
    layer = Sdf.Layer.FindOrOpen(str(path))
    data = dict(layer.customLayerData)
    wheels = data["SimReady_Metadata"]["mobile"]["wheels"]
    first = next(iter(wheels))
    wheels[first]["max_acceleration"] = 38.6
    layer.customLayerData = data
    layer.Save()
    rates = {w.name: w.max_acceleration for w in read_asset(path).wheeled.wheels}
    assert rates.pop(first) == 38.6
    assert set(rates.values()) == {None}  # the others have none
    wheels[first]["max_acceleration"] = 0.0
    layer.customLayerData = data
    layer.Save()
    with pytest.raises(AssetError, match=f"{first}: max_acceleration"):
        read_asset(path)
