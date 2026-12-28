# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Small test assets, built in code so that every number in the tests can be traced to a line here.

All assets are Z-up, in metres.
"""

import math
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade, Vt


def new_stage(path: Path, name: str) -> Usd.Stage:
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, f"/{name}").GetPrim())
    return stage


def body(stage, path, position, mass, com=None, inertia=None) -> Usd.Prim:
    xform = UsdGeom.Xform.Define(stage, path)
    xform.AddTranslateOp().Set(Gf.Vec3d(*position))
    prim = xform.GetPrim()
    UsdPhysics.RigidBodyAPI.Apply(prim)
    api = UsdPhysics.MassAPI.Apply(prim)
    api.CreateMassAttr(mass)
    if com is not None:
        api.CreateCenterOfMassAttr(Gf.Vec3f(*com))
    if inertia is not None:
        api.CreateDiagonalInertiaAttr(Gf.Vec3f(*inertia))
    return prim


def box_collider(stage, path, centre, half) -> None:
    """A box collider: a Cube of size 2, moved to centre and scaled to the half sizes."""
    cube = UsdGeom.Cube.Define(stage, path)
    cube.CreateSizeAttr(2.0)
    cube.AddTranslateOp().Set(Gf.Vec3d(*centre))
    cube.AddScaleOp().Set(Gf.Vec3f(*half))
    UsdPhysics.CollisionAPI.Apply(cube.GetPrim())


def fix_to_world(stage, path, target) -> None:
    UsdPhysics.FixedJoint.Define(stage, path).CreateBody1Rel().SetTargets([target])


def drive(joint_prim, dof, stiffness, damping, max_force=None) -> None:
    api = UsdPhysics.DriveAPI.Apply(joint_prim, dof)
    api.CreateStiffnessAttr(stiffness)
    api.CreateDampingAttr(damping)
    if max_force is not None:
        api.CreateMaxForceAttr(max_force)


def joint(stage, cls, path, body0, body1, pos0, axis, lower=None, upper=None):
    """A revolute or prismatic joint whose frame sits at body1's origin."""
    j = cls.Define(stage, path)
    j.CreateBody0Rel().SetTargets([body0])
    j.CreateBody1Rel().SetTargets([body1])
    j.CreateLocalPos0Attr(Gf.Vec3f(*pos0))
    j.CreateLocalPos1Attr(Gf.Vec3f(0, 0, 0))
    j.CreateAxisAttr(axis)
    if lower is not None:
        j.CreateLowerLimitAttr(lower)
        j.CreateUpperLimitAttr(upper)
    return j.GetPrim()


def prop(path: Path) -> Path:
    """A 2 kg box, 0.2 m on each side, standing on z = 0."""
    stage = new_stage(path, "unit_box")
    body(stage, "/unit_box/box", (0, 0, 0.1), 2.0)
    box_collider(stage, "/unit_box/box/collider", (0, 0, 0), (0.1, 0.1, 0.1))
    stage.Save()
    return path


def prop_in_a_world(path: Path) -> Path:
    """The prop, and beside its default prim a world of its own, as Isaac Sim's Jetbot has: a physics scene with
    gravity 10 m/s2, and a static floor, a plane at z = 0.05. Neither is part of the asset."""
    stage = Usd.Stage.Open(str(prop(path)))
    scene = UsdPhysics.Scene.Define(stage, "/World/physicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(10.0)
    plane = UsdGeom.Plane.Define(stage, "/World/floor/collisionPlane")
    plane.CreateAxisAttr("Z")
    plane.AddTranslateOp().Set(Gf.Vec3d(0, 0, 0.05))
    UsdPhysics.CollisionAPI.Apply(plane.GetPrim())
    stage.Save()
    return path


def prop_with_a_scene(path: Path, gravity: float, owner: bool = False) -> Path:
    """The prop, with a physics scene of its own inside the default prim: `gravity` in m/s2, and 30 steps a second.
    owner: the body and its collider name that scene as theirs."""
    stage = Usd.Stage.Open(str(prop(path)))
    scene = UsdPhysics.Scene.Define(stage, stage.GetDefaultPrim().GetPath().AppendChild("physicsScene"))
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(gravity)
    scene.GetPrim().CreateAttribute("physxScene:timeStepsPerSecond", Sdf.ValueTypeNames.UInt).Set(30)
    for prim in stage.Traverse() if owner else ():
        for api in (UsdPhysics.RigidBodyAPI, UsdPhysics.CollisionAPI):
            if prim.HasAPI(api):
                api(prim).CreateSimulationOwnerRel().SetTargets([scene.GetPath()])
    stage.Save()
    return path


def mesh_disc(path: Path, sides: int = 100) -> Path:
    """A 1 kg disc, 0.1 m in radius and 0.04 m thick, lying flat on z = 0. Its collider is a mesh of 2 x `sides`
    points on its rim, with physics:approximation convexHull: each point is a vertex of the hull, 200 by default, as
    the fine CAD mesh of a wheel or an omni roller gives (LeKiwi's rollers have hulls of 1035 vertices)."""
    stage = new_stage(path, "disc")
    body(stage, "/disc/disc", (0, 0, 0.02), 1.0)
    around = np.linspace(0.0, 2 * math.pi, sides, endpoint=False)
    points = [Gf.Vec3f(0.1 * math.cos(a), 0.1 * math.sin(a), z) for z in (-0.02, 0.02) for a in around]
    faces = [[k, (k + 1) % sides, sides + (k + 1) % sides, sides + k] for k in range(sides)]  # the rim
    faces += [list(range(sides))[::-1], list(range(sides, 2 * sides))]  # the two faces
    mesh = UsdGeom.Mesh.Define(stage, "/disc/disc/collider")
    mesh.CreatePointsAttr(points)
    mesh.CreateFaceVertexCountsAttr([len(f) for f in faces])
    mesh.CreateFaceVertexIndicesAttr([i for f in faces for i in f])
    UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
    UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr("convexHull")
    stage.Save()
    return path


def arm(path: Path) -> Path:
    """A base fixed to the world, and a 0.4 m bar on a hinge about Y, 0.25 m up.

    base: 8 kg, a 0.2 m box from z = 0 to 0.2.
    arm: 1.44 kg, centre of mass 0.2 m out along X, 0.06 m thick.
    arm_joint: -30 to 30 deg, a position drive of 100 N m/deg and 2 N m s/deg, at most 90 deg/s.
    """
    stage = new_stage(path, "unit_arm")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/unit_arm/base", (0, 0, 0), 8.0)
    box_collider(stage, "/unit_arm/base/collider", (0, 0, 0.1), (0.1, 0.1, 0.1))
    body(stage, "/unit_arm/arm", (0, 0, 0.25), 1.44, com=(0.2, 0, 0))
    box_collider(stage, "/unit_arm/arm/collider", (0.2, 0, 0), (0.2, 0.03, 0.03))
    fix_to_world(stage, "/unit_arm/root_joint", "/unit_arm/base")
    hinge = joint(
        stage, UsdPhysics.RevoluteJoint, "/unit_arm/arm_joint", "/unit_arm/base", "/unit_arm/arm", (0, 0, 0.25), "Y",
        -30.0, 30.0,
    )  # fmt: skip
    drive(hinge, "angular", 100.0, 2.0, 50.0)
    hinge.CreateAttribute("physxJoint:maxJointVelocity", Sdf.ValueTypeNames.Float).Set(90.0)
    stage.Save()
    return path


def reach_arm(path: Path, shoulder=60.0, payload=None) -> Path:
    """An arm of three hinges that rests pointing up: a pan about Z, and a shoulder and an elbow about Y.

    base: 10 kg, fixed to the world. turret: 2 kg, on the axis of the pan, 0.2 m up.
    upper: 3 kg, its centre 0.25 m from the shoulder, 0.3 m up. fore: 1 kg, its centre 0.2 m from the elbow, which is
    0.5 m from the shoulder. Each hinge turns +-100 deg.
    Stretched out level, the shoulder carries g (3 x 0.25 + 1 x 0.7) = 14.22 N m, and the elbow g x 0.2 = 1.96 N m.
    The forearm has the moments (0.03, 0.02, 0.01) kg m^2 about its own Y, Z and X: principalAxes turns them.
    shoulder: the force limit of its drive. payload: gripper_maxPayload of a site 0.4 m from the elbow.
    """
    stage = new_stage(path, "reach_arm")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/reach_arm/base", (0, 0, 0), 10.0)
    box_collider(stage, "/reach_arm/base/collider", (0, 0, 0.05), (0.1, 0.1, 0.05))
    fix_to_world(stage, "/reach_arm/root_joint", "/reach_arm/base")
    body(stage, "/reach_arm/turret", (0, 0, 0.2), 2.0, com=(0, 0, 0), inertia=(0.01, 0.01, 0.01))
    body(stage, "/reach_arm/upper", (0, 0, 0.3), 3.0, com=(0, 0, 0.25), inertia=(0.06, 0.06, 0.003))
    fore = body(stage, "/reach_arm/fore", (0, 0, 0.8), 1.0, com=(0, 0, 0.2), inertia=(0.03, 0.02, 0.01))
    # the principal axes x, y, z of the forearm are its Y, Z, X: a turn of 120 deg about (1, 1, 1)
    UsdPhysics.MassAPI(fore).CreatePrincipalAxesAttr(Gf.Quatf(0.5, 0.5, 0.5, 0.5))
    for name, parent, child, at, axis, limit in (
        ("pan", "base", "turret", (0, 0, 0.2), "Z", 30.0),
        ("shoulder", "turret", "upper", (0, 0, 0.1), "Y", shoulder),
        ("elbow", "upper", "fore", (0, 0, 0.5), "Y", 10.0),
    ):
        hinge = joint(stage, UsdPhysics.RevoluteJoint, f"/reach_arm/{name}", f"/reach_arm/{parent}",
                      f"/reach_arm/{child}", at, axis, -100.0, 100.0)  # fmt: skip
        drive(hinge, "angular", 100.0, 10.0, limit)
    if payload is not None:
        site = UsdGeom.Xform.Define(stage, "/reach_arm/fore/grasp")
        site.AddTranslateOp().Set(Gf.Vec3d(0, 0, 0.4))
        site.GetPrim().CreateAttribute("gripper_maxOpening", Sdf.ValueTypeNames.Float).Set(0.06)
        site.GetPrim().CreateAttribute("gripper_maxPayload", Sdf.ValueTypeNames.Float).Set(payload)
        for name, points in (
            ("gripper_forward_axis", [(0, 0, 0), (0, 0, 0.05)]),
            ("gripper_grip_line", [(0, -0.01, 0), (0, 0.01, 0)]),
        ):
            UsdGeom.BasisCurves.Define(stage, f"/reach_arm/fore/grasp/{name}").CreatePointsAttr(points)
    stage.Save()
    return path


def two_arms(path: Path, weak: str | None = None, instances: bool = False) -> Path:
    """A robot with two arms, left and right, that references one arm twice: each has a link1 and a joint1.

    base: 8 kg, a 0.2 m box, fixed to the world 0.5 m up. link1: 1.44 kg, its centre of mass 0.2 m out along X from
    joint1, a hinge about Y that turns +-60 deg. So each joint1 carries 9.81 x 1.44 x 0.2 = 2.83 N m, on a drive of
    100 N m/deg and 2 N m s/deg, at most 50 N m.
    weak: the arm whose drive gives at most 0.1 N m, so it falls. instances: the arms are instances of one prim.
    """
    stage = new_stage(path, "two_arms")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    base = body(stage, "/two_arms/base", (0, 0, 0.5), 8.0)
    box_collider(stage, "/two_arms/base/collider", (0, 0, 0), (0.1, 0.1, 0.1))
    fixed = UsdPhysics.FixedJoint.Define(stage, "/two_arms/root_joint")
    fixed.CreateBody1Rel().SetTargets([base.GetPath()])
    fixed.CreateLocalPos0Attr(Gf.Vec3f(0, 0, 0.5))
    for side, y in (("left", 0.3), ("right", -0.3)):
        source = f"/arm_{side}"  # beside the default prim: not a part of the asset
        UsdGeom.Xform.Define(stage, source)
        body(stage, f"{source}/link1", (0.1, y, 0.5), 1.44, com=(0.2, 0, 0))
        box_collider(stage, f"{source}/link1/collider", (0.2, 0, 0), (0.2, 0.03, 0.03))
        hinge = joint(stage, UsdPhysics.RevoluteJoint, f"{source}/joint1", base.GetPath(), f"{source}/link1",
                      (0.1, y, 0), "Y", -60.0, 60.0)  # fmt: skip
        drive(hinge, "angular", 100.0, 2.0, 0.1 if side == weak else 50.0)
        arm = UsdGeom.Xform.Define(stage, f"/two_arms/{side}").GetPrim()
        arm.GetReferences().AddInternalReference(source)
        arm.SetInstanceable(instances)
    stage.Save()
    return path


def wrist(path: Path, *free: str, weak: str | None = None, named: bool = False) -> Path:
    """A base fixed to the world and a hand on a D6 joint, wrist, that is free along or about these axes.

    base: 8 kg, a 0.2 m box, 0.5 m up. hand: 1.44 kg, its centre of mass 0.1 m out along X from the joint. Each axis
    has limits of its own, and a drive of 100 N m/deg and 2 N m s/deg, or 1e5 N/m and 2e3 N s/m, at most 50 N m or
    500 N. Holding the hand takes 9.81 x 1.44 x 0.1 = 1.41 N m about Y.
    weak: the axis whose drive gives at most 0.1 N m. named: each axis has a name, as Isaac Sim's MJCF importer writes
    it: hand_rotX and so on.
    """
    limits = {"transX": 0.1, "transY": 0.11, "transZ": 0.12, "rotX": 20.0, "rotY": 30.0, "rotZ": 40.0}
    stage = new_stage(path, "wrist_arm")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    base = body(stage, "/wrist_arm/base", (0, 0, 0.5), 8.0)
    box_collider(stage, "/wrist_arm/base/collider", (0, 0, 0), (0.1, 0.1, 0.1))
    fixed = UsdPhysics.FixedJoint.Define(stage, "/wrist_arm/root_joint")
    fixed.CreateBody1Rel().SetTargets([base.GetPath()])
    fixed.CreateLocalPos0Attr(Gf.Vec3f(0, 0, 0.5))
    hand = body(stage, "/wrist_arm/hand", (0.15, 0, 0.5), 1.44, com=(0.1, 0, 0))
    box_collider(stage, "/wrist_arm/hand/collider", (0.1, 0, 0), (0.05, 0.03, 0.03))
    d6 = d6_joint(stage, "/wrist_arm/wrist", base.GetPath(), hand.GetPath(), (0.15, 0, 0), {a: limits[a] for a in free})
    for axis in free:
        drive(d6, axis, *((100.0, 2.0, 0.1 if axis == weak else 50.0) if "rot" in axis else (1e5, 2e3, 500.0)))
        if named:
            d6.CreateAttribute(f"mjcf:{axis}:name", Sdf.ValueTypeNames.Token).Set(f"hand_{axis}")
    stage.Save()
    return path


def d6_joint(stage, path, body0, body1, pos0, free) -> Usd.Prim:
    """A D6 joint whose frame sits at body1's origin, free up to these limits to both sides and locked elsewhere."""
    j = UsdPhysics.Joint.Define(stage, path)
    j.CreateBody0Rel().SetTargets([body0])
    j.CreateBody1Rel().SetTargets([body1])
    j.CreateLocalPos0Attr(Gf.Vec3f(*pos0))
    j.CreateLocalPos1Attr(Gf.Vec3f(0, 0, 0))
    for axis in ("transX", "transY", "transZ", "rotX", "rotY", "rotZ"):
        limit = UsdPhysics.LimitAPI.Apply(j.GetPrim(), axis)
        limit.CreateLowAttr(-free.get(axis, -1.0))  # a locked axis: low above high
        limit.CreateHighAttr(free.get(axis, -1.0))
    return j.GetPrim()


def lidded_box(path: Path, hinge: str) -> Path:
    """A free box with a lid on a hinge about Y with this name, without a drive: 2 kg and 0.5 kg, on z = 0."""
    stage = new_stage(path, "lidded")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/lidded/box", (0, 0, 0.1), 2.0)
    box_collider(stage, "/lidded/box/collider", (0, 0, 0), (0.1, 0.1, 0.1))
    body(stage, "/lidded/lid", (-0.1, 0, 0.21), 0.5, com=(0.1, 0, 0))
    box_collider(stage, "/lidded/lid/collider", (0.1, 0, 0), (0.09, 0.09, 0.005))
    joint(stage, UsdPhysics.RevoluteJoint, f"/lidded/{hinge}", "/lidded/box", "/lidded/lid", (-0.1, 0, 0.11), "Y",
          -90.0, 0.0)  # fmt: skip
    stage.Save()
    return path


def loose_arm(path: Path) -> Path:
    """The arm, with its base on a D6 joint to the world that leaves every axis free, as Isaac Sim writes the
    root of an articulation (Franka Panda)."""
    arm(path)
    stage = Usd.Stage.Open(str(path))
    stage.RemovePrim("/unit_arm/root_joint")
    root = UsdPhysics.Joint.Define(stage, "/unit_arm/rootJoint")
    root.CreateBody0Rel().SetTargets(["/unit_arm/base"])
    root.GetPrim().CreateAttribute("articulationType", Sdf.ValueTypeNames.Token).Set("articulatedRoot")
    stage.Save()
    return path


def soft_arm(path: Path, fixed: bool = False) -> Path:
    """A small arm on soft servos whose light base is itself the root of the articulation, as in LeKiwi and SO-101.

    base: 0.15 kg. turret: 0.1 kg, on a pan about Z, 0.03 m in front of the base's centre. upper: 0.5 kg, on a shoulder
    about Y, its centre 0.1 m out along X. Both hinges turn +-90 deg, on drives of 20 N m/rad and 2 N m s/rad.
    The pan carries no load, so its drive reaches every target. The shoulder carries g x 0.5 x 0.1 = 0.49 N m at rest,
    so its spring sags by 1.4 deg.
    PhysX's settings for the articulation, 16 position iterations and 1 velocity iteration, are on the base too.
    fixed: a fixed joint of the file holds the base to the world, as in SO-101.
    """
    stage = new_stage(path, "soft_arm")
    base = body(stage, "/soft_arm/base", (0, 0, 0), 0.15, com=(0, 0, 0.03), inertia=(1.3e-4, 1.3e-4, 1.3e-4))
    box_collider(stage, "/soft_arm/base/collider", (0, 0, 0.025), (0.03, 0.03, 0.025))
    UsdPhysics.ArticulationRootAPI.Apply(base)
    base.AddAppliedSchema("PhysxArticulationAPI")
    for name, count in (("solverPositionIterationCount", 16), ("solverVelocityIterationCount", 1)):
        base.CreateAttribute(f"physxArticulation:{name}", Sdf.ValueTypeNames.Int).Set(count)
    if fixed:
        fix_to_world(stage, "/soft_arm/root_joint", "/soft_arm/base")
    body(stage, "/soft_arm/turret", (0.03, 0, 0.06), 0.1, com=(0, 0, 0.02), inertia=(5e-5, 5e-5, 5e-5))
    box_collider(stage, "/soft_arm/turret/collider", (0, 0, 0.015), (0.02, 0.02, 0.01))
    body(stage, "/soft_arm/upper", (0.03, 0, 0.1), 0.5, com=(0.1, 0, 0), inertia=(4e-5, 3.5e-4, 3.5e-4))
    box_collider(stage, "/soft_arm/upper/collider", (0.1, 0, 0), (0.05, 0.01, 0.01))
    for name, parent, child, at, axis in (
        ("pan", "base", "turret", (0.03, 0, 0.06), "Z"),
        ("shoulder", "turret", "upper", (0, 0, 0.04), "Y"),
    ):
        hinge = joint(
            stage, UsdPhysics.RevoluteJoint, f"/soft_arm/{name}", f"/soft_arm/{parent}", f"/soft_arm/{child}", at, axis,
            -90.0, 90.0,
        )  # fmt: skip
        drive(hinge, "angular", math.radians(20.0), math.radians(2.0), 5.0)  # USD's drives are per degree
    stage.Save()
    return path


def actuator(stage, path, target, gain, bias, force=None, bias_type="affine") -> Usd.Prim:
    """An MjcActuator on a joint: force = gain x control + bias[0] + bias[1] x position + bias[2] x speed."""
    prim = stage.DefinePrim(path, "MjcActuator")
    prim.CreateRelationship("mjc:target").SetTargets([target])
    prim.CreateAttribute("mjc:gainType", Sdf.ValueTypeNames.Token, variability=Sdf.VariabilityUniform).Set("fixed")
    prim.CreateAttribute("mjc:biasType", Sdf.ValueTypeNames.Token, variability=Sdf.VariabilityUniform).Set(bias_type)
    # the schema's arrays hold 10 values, and Newton accepts no other length
    prim.CreateAttribute("mjc:gainPrm", Sdf.ValueTypeNames.DoubleArray).Set([gain] + [0.0] * 9)
    prim.CreateAttribute("mjc:biasPrm", Sdf.ValueTypeNames.DoubleArray).Set([*bias] + [0.0] * (10 - len(bias)))
    if force is not None:
        prim.CreateAttribute("mjc:forceRange:min", Sdf.ValueTypeNames.Double).Set(-force)
        prim.CreateAttribute("mjc:forceRange:max", Sdf.ValueTypeNames.Double).Set(force)
    return prim


def actuated_arm(path: Path) -> Path:
    """The arm with its drive as an MjcActuator and no PhysicsDriveAPI: 5730 N m/rad, 115 N m s/rad, at most 50 N m."""
    stage = Usd.Stage.Open(str(arm(path)))
    stage.GetPrimAtPath("/unit_arm/arm_joint").RemoveAPI(UsdPhysics.DriveAPI, "angular")
    actuator(stage, "/unit_arm/arm_actuator", "/unit_arm/arm_joint", 5730.0, (0, -5730.0, -115.0), force=50.0)
    stage.Save()
    return path


def tooled_arm(path: Path) -> Path:
    """The arm with a 0.1 kg tool fixed to its tip: a fixed joint after the last moving joint.

    tool: a 0.02 m box from x = 0.4 to 0.42, thinner than the arm, so at 30 deg it stays above the floor.
    """
    stage = Usd.Stage.Open(str(arm(path)))
    body(stage, "/unit_arm/tool", (0.4, 0, 0.25), 0.1)
    box_collider(stage, "/unit_arm/tool/collider", (0.01, 0, 0), (0.01, 0.01, 0.01))
    fixed = UsdPhysics.FixedJoint.Define(stage, "/unit_arm/tool_joint")
    fixed.CreateBody0Rel().SetTargets(["/unit_arm/arm"])
    fixed.CreateBody1Rel().SetTargets(["/unit_arm/tool"])
    fixed.CreateLocalPos0Attr(Gf.Vec3f(0.4, 0, 0))
    fixed.CreateLocalPos1Attr(Gf.Vec3f(0, 0, 0))
    stage.Save()
    return path


def gripper(path: Path) -> Path:
    """A hand fixed to the world with two fingers that close along X on a site 0.08 m up.

    The site allows 0.06 m opening and 1 kg payload. Its grip line is 0.02 m long, along Y.
    finger_l starts at x = -0.03 and closes to 0.025; finger_r starts at x = 0.03 and closes to -0.025.
    """
    stage = new_stage(path, "unit_gripper")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/unit_gripper/hand", (0, 0, 0), 0.5)
    box_collider(stage, "/unit_gripper/hand/collider", (0, 0, 0), (0.05, 0.02, 0.01))
    fix_to_world(stage, "/unit_gripper/root_joint", "/unit_gripper/hand")
    site = UsdGeom.Xform.Define(stage, "/unit_gripper/hand/grasp")
    site.AddTranslateOp().Set(Gf.Vec3d(0, 0, 0.08))
    site.GetPrim().CreateAttribute("gripper_maxOpening", Sdf.ValueTypeNames.Float).Set(0.06)
    site.GetPrim().CreateAttribute("gripper_maxPayload", Sdf.ValueTypeNames.Float).Set(1.0)
    for name, points in (
        ("gripper_forward_axis", [(0, 0, 0), (0, 0, 0.05)]),
        ("gripper_grip_line", [(0, -0.01, 0), (0, 0.01, 0)]),
    ):
        UsdGeom.BasisCurves.Define(stage, f"/unit_gripper/hand/grasp/{name}").CreatePointsAttr(points)
    for side, x, lower, upper in (("l", -0.03, 0.0, 0.025), ("r", 0.03, -0.025, 0.0)):
        finger = f"/unit_gripper/finger_{side}"
        body(stage, finger, (x, 0, 0.08), 0.05)
        box_collider(stage, f"{finger}/collider", (0, 0, 0), (0.005, 0.01, 0.01))
        slide = joint(
            stage, UsdPhysics.PrismaticJoint, f"/unit_gripper/finger_{side}_joint", "/unit_gripper/hand", finger,
            (x, 0, 0.08), "X", lower, upper,
        )  # fmt: skip
        drive(slide, "linear", 1000.0, 10.0, 20.0)
    stage.Save()
    return path


def mimic_gripper(path: Path) -> Path:
    """The gripper, half closed in the file, with finger_l a PhysX mimic follower of finger_r.

    Each finger rests 0.01 m toward the centre: finger_l at joint position 0.01, finger_r at -0.01.
    finger_l has no drive: PhysX holds finger_l + 1 x finger_r = 0.
    """
    stage = Usd.Stage.Open(str(gripper(path)))
    for side, rest in (("l", 0.01), ("r", -0.01)):
        finger = stage.GetPrimAtPath(f"/unit_gripper/finger_{side}")
        start = finger.GetAttribute("xformOp:translate").Get()
        finger.GetAttribute("xformOp:translate").Set(start + Gf.Vec3d(rest, 0, 0))
        slide = stage.GetPrimAtPath(f"/unit_gripper/finger_{side}_joint")
        slide.AddAppliedSchema("PhysicsJointStateAPI:linear")
        slide.CreateAttribute("state:linear:physics:position", Sdf.ValueTypeNames.Float).Set(rest)
    follower = stage.GetPrimAtPath("/unit_gripper/finger_l_joint")
    follower.RemoveAPI(UsdPhysics.DriveAPI, "linear")
    follower.AddAppliedSchema("PhysxMimicJointAPI:rotX")
    follower.CreateAttribute("physxMimicJoint:rotX:gearing", Sdf.ValueTypeNames.Float).Set(1.0)
    follower.CreateAttribute("physxMimicJoint:rotX:offset", Sdf.ValueTypeNames.Float).Set(0.0)
    follower.CreateRelationship("physxMimicJoint:rotX:referenceJoint").SetTargets(["/unit_gripper/finger_r_joint"])
    stage.Save()
    return path


def cabinet(path: Path) -> Path:
    """A cabinet fixed to the world with a drawer and a door, both without drives.

    frame: 10 kg, only a back panel behind the drawer.
    drawer: 2 kg, slides 0 to 0.4 m along X, with 20 N s/m of damping and no stiffness (a closer).
    door: 3 kg, its centre of mass 0.25 m from a vertical hinge, turns 0 to 90 deg.
    """
    stage = new_stage(path, "unit_cabinet")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/unit_cabinet/frame", (0, 0, 0), 10.0)
    box_collider(stage, "/unit_cabinet/frame/collider", (-0.32, 0, 0.3), (0.02, 0.3, 0.3))
    fix_to_world(stage, "/unit_cabinet/root_joint", "/unit_cabinet/frame")
    body(stage, "/unit_cabinet/drawer", (0, 0, 0.1), 2.0)
    box_collider(stage, "/unit_cabinet/drawer/collider", (0, 0, 0), (0.25, 0.25, 0.05))
    slide = joint(
        stage, UsdPhysics.PrismaticJoint, "/unit_cabinet/drawer_joint", "/unit_cabinet/frame", "/unit_cabinet/drawer",
        (0, 0, 0.1), "X", 0.0, 0.4,
    )  # fmt: skip
    drive(slide, "linear", 0.0, 20.0)
    body(stage, "/unit_cabinet/door", (0.3, -0.25, 0.4), 3.0, com=(0, 0.25, 0))
    box_collider(stage, "/unit_cabinet/door/collider", (0, 0.25, 0), (0.01, 0.25, 0.2))
    joint(
        stage, UsdPhysics.RevoluteJoint, "/unit_cabinet/door_joint", "/unit_cabinet/frame", "/unit_cabinet/door",
        (0.3, -0.25, 0.4), "Z", 0.0, 90.0,
    )  # fmt: skip
    stage.Save()
    return path


def rover(path: Path) -> Path:
    """A differential-drive rover described by SimReady_Metadata.mobile.

    base: 4 kg, a box 0.4 m long, 0.18 m wide and 0.1 m high on the axle, narrow enough to stay
    clear of the wheels. Two driven wheels of radius 0.1 m at y = +-0.2 m on continuous joints about
    Y, with velocity drives. The driven axle is at x = y = 0.

    The rover has no caster, so its base hangs from the axle: its centre of mass is 0.05 m below
    the axle, as if a battery hung there. From the box alone it would be 0.05 m above the axle, and
    the base would balance on the axle and fall at the smallest push: in PhysX, the rover's centre
    then moved 53 mm in TURN, which wants less than 50 mm.

    The wheels are balls, as Jetbot's are: a ball touches the floor at one point, under its centre.
    PhysX's own cylinder can put nearly all of a wheel's weight on one rim (docs/spec.md, section 5).
    """
    stage = new_stage(path, "rover")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/rover/base", (0, 0, 0.1), 4.0, com=(0, 0, -0.05))
    box_collider(stage, "/rover/base/collider", (0, 0, 0.05), (0.2, 0.09, 0.05))
    wheels = {}
    for side, y in (("left", 0.2), ("right", -0.2)):
        wheel = f"/rover/{side}_wheel"
        body(stage, wheel, (0, y, 0.1), 0.5)
        ball = UsdGeom.Sphere.Define(stage, f"{wheel}/collider")
        ball.CreateRadiusAttr(0.1)
        UsdPhysics.CollisionAPI.Apply(ball.GetPrim())
        hinge = joint(
            stage, UsdPhysics.RevoluteJoint, f"/rover/{side}_wheel_joint", "/rover/base", wheel, (0, y, 0), "Y"
        )
        drive(hinge, "angular", 0.0, 1.0)
        wheels[f"{side}_wheel_joint"] = {
            "side": side,
            "driven": True,
            "radius": 0.1,
            "spin": 1,
            "center": Vt.DoubleArray([0.0, y, 0.1]),
        }
    stage.GetRootLayer().customLayerData = {
        "SimReady_Metadata": {
            "mobile": {
                "drive": "differential",
                "radius": 0.1,
                "track": 0.4,
                "axle_center": Vt.DoubleArray([0.0, 0.0]),
                "wheels": wheels,
                "steering": {},
            }
        }
    }
    stage.Save()
    return path


def rocker(path: Path) -> Path:
    """The rover of rover(), with a bogie behind it on a passive suspension joint, as a rocker-bogie has.

    bogie: 0.1 kg, on a revolute joint about Y at the bottom of the base's back face (x = -0.2 m, 0.1 m up), with
    limits of -45 and +45 deg and no drive. It carries a ball of radius 0.05 m, 0.2 m behind the pivot and 0.05 m
    below it, which touches the floor in the file pose, as the wheels do. Its centre of mass is the ball's centre, so
    the ball, not the base, carries the bogie's weight, and the base stays level.

    Toward the lower limit the ball swings 0.13 m down. Held 0.05 m up over the floor, as spec 0.14 held a wheeled
    robot, it met the floor at about -15 deg.
    """
    rover(path)
    stage = Usd.Stage.Open(str(path))
    body(stage, "/rover/bogie", (-0.2, 0, 0.1), 0.1, com=(-0.2, 0, -0.05))
    ball = UsdGeom.Sphere.Define(stage, "/rover/bogie/collider")
    ball.CreateRadiusAttr(0.05)
    ball.AddTranslateOp().Set(Gf.Vec3d(-0.2, 0, -0.05))
    UsdPhysics.CollisionAPI.Apply(ball.GetPrim())
    joint(
        stage, UsdPhysics.RevoluteJoint, "/rover/bogie_joint", "/rover/base", "/rover/bogie", (-0.2, 0, 0), "Y",
        -45.0, 45.0,
    )  # fmt: skip
    stage.Save()
    return path


def omni(path: Path) -> Path:
    """A robot on four omni wheels in an X, described by SimReady_Metadata.mobile (drive "omni").

    base: 3 kg, a box 0.14 m on each side and 0.06 m high, clear of the wheels. Each wheel, 0.15 m from the centre
    at 45, 135, 225 and 315 deg, turns about the radial axis on a joint with a velocity drive. Its hub, 0.2 kg with a
    ball of radius 0.015 m, carries 12 rollers (barrels), each on a joint about the tangent of the wheel's rim, with
    no drive: so the wheel also rolls along its axis. OMNI_ROLLERS gives their shape. A positive wheel speed rolls
    the robot along axis x Z.

    The rollers are rubber, with friction 1.0, as an omni wheel's are. An omni robot drives slower than commanded in
    both engines, the more so with less friction: with PhysX's default friction, 0.5, it drove at 85 % of its
    command in DRIVE and 81 % in STRAFE in PhysX, at 92 % in Newton; with 1.0, at 91 % in PhysX, 95 % in Newton
    (docs/spec.md, section 5).

    The robot is its own mirror image about X and about Y, so neither DRIVE nor STRAFE has a side to turn to. On three
    wheels at 90, 210 and 330 deg, as LeKiwi's, it turned about 1 deg/s in DRIVE in Newton, more than DRIVE's 3 deg in
    4 s, and STRAFE, along its mirror axis, went straight.
    """
    stage = new_stage(path, "omni")
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    body(stage, "/omni/base", (0, 0, 0.05), 3.0)
    box_collider(stage, "/omni/base/collider", (0, 0, 0.04), (0.07, 0.07, 0.03))
    wheels = {}
    rubber = UsdShade.Material.Define(stage, "/omni/rubber")
    friction = UsdPhysics.MaterialAPI.Apply(rubber.GetPrim())
    friction.CreateStaticFrictionAttr(OMNI_ROLLERS["friction"])
    friction.CreateDynamicFrictionAttr(OMNI_ROLLERS["friction"])
    for n, deg in enumerate((45, 135, 225, 315)):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        turn = Gf.Quatf(math.cos(math.radians(deg) / 2), 0, 0, math.sin(math.radians(deg) / 2))  # about Z
        centre, axis, roll = Gf.Vec3d(0.15 * c, 0.15 * s, 0.05), Gf.Vec3d(c, s, 0), Gf.Vec3d(s, -c, 0)
        wheel = f"/omni/wheel_{n}"
        body(stage, wheel, centre, 0.2)
        hub = UsdGeom.Sphere.Define(stage, f"{wheel}/collider")
        hub.CreateRadiusAttr(0.015)
        UsdPhysics.CollisionAPI.Apply(hub.GetPrim())
        hinge = joint(stage, UsdPhysics.RevoluteJoint, f"/omni/wheel_{n}_joint", "/omni/base", wheel,
                      (0.15 * c, 0.15 * s, 0), "X")  # fmt: skip
        hinge.GetAttribute("physics:localRot0").Set(turn)
        hinge.GetAttribute("physics:localRot1").Set(turn)
        drive(hinge, "angular", 0.0, 1.0)
        _rollers(stage, wheel, centre, axis, roll, rubber)
        wheels[f"wheel_{n}_joint"] = {
            "side": "left" if s > 0 else "right",
            "driven": True,
            "radius": OMNI_ROLLERS["radius"],
            "spin": 1,
            "center": Vt.DoubleArray(list(centre)),
            "roll": Vt.DoubleArray([s, -c]),  # (c, s, 0) x Z
        }
    stage.GetRootLayer().customLayerData = {
        "SimReady_Metadata": {
            "mobile": {
                "drive": "omni",
                "radius": OMNI_ROLLERS["radius"],
                "track": 0.3,
                "axle_center": Vt.DoubleArray([0.0, 0.0]),
                "wheels": wheels,
                "steering": {},
            }
        }
    }
    stage.Save()
    return path


# An omni wheel's rollers: two rows of `per_row`, `offset` m to each side of the wheel's plane, a row turned half a
# step (30 deg) from the other. A roller is the rim's arc of +-`half_arc` turned about the rim's tangent at its
# middle, `axle` m from the wheel's axis: a barrel 8 mm in radius whose outer edge is the rim. So the wheel touches
# the floor at `radius` whatever its angle, and as half_arc is over 15 deg, a roller is always under it. The rollers
# stay clear of each other: those of one row by 18 mm, the rows by 4 mm.
OMNI_ROLLERS = {"radius": 0.05, "axle": 0.042, "per_row": 6, "half_arc": math.radians(16), "offset": 0.01,
                "mass": 0.01, "sides": 16, "rings": 9, "friction": 1.0}  # fmt: skip


def _rollers(stage, wheel: str, centre, axis, roll, material) -> None:
    """The rollers of the wheel whose hub body is `wheel`, at `centre`, turning about `axis`; `roll` = axis x Z. Each
    roller's collider has `material` for physics."""
    r, axle, per_row = OMNI_ROLLERS["radius"], OMNI_ROLLERS["axle"], OMNI_ROLLERS["per_row"]
    arc = np.linspace(-OMNI_ROLLERS["half_arc"], OMNI_ROLLERS["half_arc"], OMNI_ROLLERS["rings"])
    around = np.linspace(0.0, 2 * math.pi, OMNI_ROLLERS["sides"], endpoint=False)
    up = Gf.Vec3d(0, 0, 1)
    for row, side in enumerate((-1, 1)):
        for k in range(per_row):
            angle = 2 * math.pi * (k + row / 2) / per_row  # from straight down, toward `roll`
            out = -math.cos(angle) * up + math.sin(angle) * roll  # from the wheel's axis to the roller
            along = math.cos(angle) * roll + math.sin(angle) * up  # the rim's tangent: the roller's axis
            middle = centre + side * OMNI_ROLLERS["offset"] * axis + axle * out
            name = f"{wheel}_roller_{row}{k}"
            body(stage, name, middle, OMNI_ROLLERS["mass"])
            # rings about the roller's axis: at r sin(b) along it, with the rim's distance r cos(b) - axle from it
            rings = [(r * math.sin(b) * along, r * math.cos(b) - axle) for b in arc]
            spokes = [math.cos(p) * out + math.sin(p) * axis for p in around]
            points = [Gf.Vec3f(*(at + size * spoke)) for at, size in rings for spoke in spokes]
            m = len(around)
            faces = [[i * m + j, i * m + (j + 1) % m, (i + 1) * m + (j + 1) % m, (i + 1) * m + j]
                     for i in range(len(arc) - 1) for j in range(m)]  # fmt: skip
            faces += [list(range(m))[::-1], [(len(arc) - 1) * m + j for j in range(m)]]  # the two ends
            mesh = UsdGeom.Mesh.Define(stage, f"{name}/collider")
            mesh.CreatePointsAttr(points)
            mesh.CreateFaceVertexCountsAttr([len(f) for f in faces])
            mesh.CreateFaceVertexIndicesAttr([i for f in faces for i in f])
            UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
            UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr("convexHull")
            binding = UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim())
            binding.Bind(material, UsdShade.Tokens.weakerThanDescendants, "physics")
            spin = Gf.Quatf(Gf.Rotation(Gf.Vec3d(1, 0, 0), along).GetQuat())
            free = joint(stage, UsdPhysics.RevoluteJoint, f"{name}_joint", wheel, name, middle - centre, "X")
            free.GetAttribute("physics:localRot0").Set(spin)
            free.GetAttribute("physics:localRot1").Set(spin)


def car(path: Path, wheel_damping: float = 10.0) -> Path:
    """An Ackermann car described by SimReady_Metadata.mobile.

    base: 4 kg, a 0.4 m box with its bottom 0.06 m up, its centre 0.15 m ahead of the rear axle.
    Four wheels of radius 0.05 m, the left ones at y = 0.15 m. The rear wheels, at x = 0, are
    driven: continuous joints about Y with velocity drives of wheel_damping N m s per degree.
    The front wheels, at x = 0.3 m, roll freely on knuckles that steer them: revolute joints about
    Z through the wheel's centre, with position drives and limits of +-30 deg.
    """
    return _steered(path, "car", 0.15, (("rear", 0.0, False, True), ("front", 0.3, True, False)), wheel_damping,
                    {"wheelbase": 0.3, "front_track": 0.3})  # fmt: skip


def corners(path: Path) -> Path:
    """A robot that steers at four corners, as a rover based on JPL's Open Source Rover does, described by
    SimReady_Metadata.mobile as Ackermann.

    As the car, with six driven wheels: the middle ones at x = 0, on the base, and at each corner, x = +-0.3 m, a
    wheel on a knuckle that steers it +-30 deg. The base's centre is over the middle axle. In a left turn the front
    corners turn left and the rear ones right, about a centre on the middle axle's line.
    """
    axles = (("front", 0.3, True, True), ("middle", 0.0, False, True), ("rear", -0.3, True, True))
    return _steered(path, "corners", 0.0, axles, 10.0, {})


def _steered(path: Path, name: str, base_x: float, axles, wheel_damping: float, extra: dict) -> Path:
    """A base with wheels of radius 0.05 m at y = +-0.15 m on axles (name, x, steered, driven), described as an
    Ackermann robot whose driven axle is at x = y = 0. A steered wheel turns on a knuckle, a steering joint about Z
    through the wheel's centre with a position drive and limits of +-30 deg."""
    stage = new_stage(path, name)
    UsdPhysics.ArticulationRootAPI.Apply(stage.GetDefaultPrim())
    base = f"/{name}/base"
    body(stage, base, (base_x, 0, 0.05), 4.0)
    box_collider(stage, f"{base}/collider", (0, 0, 0.03), (0.2, 0.1, 0.02))
    wheels, steering = {}, {}
    for axle, x, steered, driven in axles:
        for side, y in (("left", 0.15), ("right", -0.15)):
            parent, pos0 = base, (x - base_x, y, 0)
            if steered:
                knuckle = f"/{name}/{axle}_{side}_knuckle"
                body(stage, knuckle, (x, y, 0.05), 0.1, inertia=(1e-4, 1e-4, 1e-4))
                steer = joint(stage, UsdPhysics.RevoluteJoint, f"/{name}/{axle}_{side}_steer_joint", base, knuckle,
                              pos0, "Z", -30.0, 30.0)  # fmt: skip
                drive(steer, "angular", 1.0, 0.05)  # per degree
                steering[f"{axle}_{side}_steer_joint"] = {
                    "side": side, "x": x, "y": y, "sign": 1, "lower": -30.0, "upper": 30.0
                }  # fmt: skip
                parent, pos0 = knuckle, (0, 0, 0)
            wheel = f"/{name}/{axle}_{side}_wheel"
            body(stage, wheel, (x, y, 0.05), 0.3 if driven else 0.2)
            cylinder = UsdGeom.Cylinder.Define(stage, f"{wheel}/collider")
            cylinder.CreateAxisAttr("Y")
            cylinder.CreateRadiusAttr(0.05)
            cylinder.CreateHeightAttr(0.03)
            UsdPhysics.CollisionAPI.Apply(cylinder.GetPrim())
            hinge = joint(stage, UsdPhysics.RevoluteJoint, f"/{name}/{axle}_{side}_wheel_joint", parent, wheel, pos0,
                          "Y")  # fmt: skip
            if driven:
                drive(hinge, "angular", 0.0, wheel_damping)
            wheels[f"{axle}_{side}_wheel_joint"] = {
                "side": side,
                "driven": driven,
                "radius": 0.05,
                "spin": 1,
                "center": Vt.DoubleArray([x, y, 0.05]),
            }
    stage.GetRootLayer().customLayerData = {
        "SimReady_Metadata": {
            "mobile": {
                "drive": "ackermann",
                "radius": 0.05,
                "track": 0.3,
                "axle_center": Vt.DoubleArray([0.0, 0.0]),
                "wheels": wheels,
                "steering": steering,
                **extra,
            }
        }
    }
    stage.Save()
    return path
