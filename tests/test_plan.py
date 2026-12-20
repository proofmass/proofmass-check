# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses

import usd_assets

from proofmass_check.checks import NA_REASONS, TITLES
from proofmass_check.model import Mimic
from proofmass_check.plan import make_plan
from proofmass_check.rules import Settings
from proofmass_check.usd_reader import read_asset

ALL = frozenset(TITLES)


def ran(plan):
    return [check_id for check_id in TITLES if plan.runs(check_id)]


def test_a_prop_is_dropped(prop):
    plan = make_plan(prop, "fake", ALL, Settings())
    assert ran(plan) == ["LOAD", "DROP"]
    assert plan.skip["HOLD"] == "no joint has a position drive"
    assert plan.skip["GRIP"] == "the asset has no gripper site (gripper_maxOpening)"


def test_an_arm_fixed_to_the_world(arm):
    plan = make_plan(arm, "fake", ALL, Settings())
    assert ran(plan) == ["LOAD", "HOLD", "TRACK", "LIMIT", "STABLE", "SPEED"]
    assert plan.skip["DROP"] == "the asset is fixed to the world by root_joint"
    assert [j.name for j in plan.speed_limited] == ["arm_joint"]


def test_a_gripper(gripper):
    plan = make_plan(gripper, "fake", ALL, Settings())
    assert ran(plan) == ["LOAD", "HOLD", "TRACK", "LIMIT", "STABLE", "GRIP", "SHAKE"]
    assert plan.skip["SPEED"] == "no joint with a position drive has a speed limit"
    assert plan.site.name == "grasp"


def test_a_cabinet(cabinet):
    plan = make_plan(cabinet, "fake", ALL, Settings())
    assert ran(plan) == ["LOAD", "PASSIVE"]


def test_no_floor_and_checks_an_engine_cannot_run(prop, arm):
    assert make_plan(prop, "fake", ALL, Settings(floor=False)).skip["DROP"] == "the run has no floor (--no-floor)"
    plan = make_plan(arm, "newton", ALL - {"SPEED"}, Settings())
    assert plan.skip["SPEED"] == "the newton engine cannot run this check on this asset yet"
    assert plan.engine_cannot_run == ("SPEED",)
    assert "the newton engine cannot run SPEED on this asset yet, so this result does not cover them" in plan.notes
    assert make_plan(arm, "fake", ALL, Settings()).engine_cannot_run == ()
    # a check the asset does not need is not one the engine could not run
    assert make_plan(prop, "newton", ALL - {"SPEED"}, Settings()).engine_cannot_run == ()


def test_every_check_the_plan_puts_out_has_a_code(prop, arm, gripper, cabinet, rover, car, omni):
    for asset in (prop, arm, gripper, cabinet, rover, car, omni):
        for settings in (Settings(), Settings(floor=False)):
            plan = make_plan(asset, "newton", ALL - {"SPEED"}, settings)
            assert set(plan.reasons) == set(plan.skip), asset.name
            assert set(plan.reasons.values()) <= set(NA_REASONS), asset.name


def test_the_code_tells_a_check_that_cannot_apply_from_one_that_lacks_data(prop, arm, car, omni):
    on_prop = make_plan(prop, "fake", ALL, Settings()).reasons
    assert on_prop["HOLD"] == on_prop["SPEED"] == "no_data"  # no position drive
    assert on_prop["GRIP"] == on_prop["SHAKE"] == "no_data"  # no gripper site
    assert on_prop["STAND"] == on_prop["DRIVE"] == "no_data"  # no mobile description
    assert make_plan(prop, "fake", ALL, Settings(floor=False)).reasons["DROP"] == "setting"
    assert make_plan(arm, "fake", ALL, Settings()).reasons["DROP"] == "not_applicable"  # fixed to the world
    assert make_plan(arm, "newton", ALL - {"SPEED"}, Settings()).reasons["SPEED"] == "engine"
    ackermann = make_plan(car, "fake", ALL, Settings()).reasons
    assert ackermann["STRAFE"] == ackermann["TURN"] == "not_applicable"
    assert make_plan(omni, "fake", ALL, Settings()).reasons["STEER"] == "not_applicable"


def test_physx_joint_friction_is_noted_in_the_engines_that_do_not_read_it(cabinet):
    door = dataclasses.replace(cabinet.joint("door_joint"), physx_friction=5.0)
    rubbing = dataclasses.replace(cabinet, joints=tuple(door if j.name == door.name else j for j in cabinet.joints))
    note = (
        "only PhysX reads joint friction (physxJoint:jointFriction), so in the newton engine these joints move "
        "without it: door_joint 5"
    )
    assert note in make_plan(rubbing, "newton", ALL, Settings()).notes
    assert not any("jointFriction" in n for n in make_plan(rubbing, "physx", ALL, Settings()).notes)
    assert not any("jointFriction" in n for n in make_plan(cabinet, "newton", ALL, Settings()).notes)


def test_physx_friction_efforts_are_noted_in_the_engines_that_do_not_read_them(cabinet):
    """PhysxJointAxisAPI's efforts: a torque about a revolute joint, a force along a prismatic one."""
    changed = {
        "door_joint": {"physx_static_friction_effort": 3.5, "physx_dynamic_friction_effort": 2.0},
        "drawer_joint": {"physx_static_friction_effort": 20.0},
    }
    rubbing = dataclasses.replace(
        cabinet, joints=tuple(dataclasses.replace(j, **changed.get(j.name, {})) for j in cabinet.joints)
    )
    note = (
        "only PhysX reads the friction efforts of PhysxJointAxisAPI (physxJointAxis:<axis>:staticFrictionEffort and "
        "dynamicFrictionEffort), so in the newton engine these joints move without them: drawer_joint static 20 N, "
        "dynamic 0 N; door_joint static 3.5 N m, dynamic 2 N m"
    )
    notes = make_plan(rubbing, "newton", ALL, Settings()).notes
    assert note in notes
    assert not any("jointFriction" in n for n in notes)  # the coefficient's note is a different one
    assert not any("FrictionEffort" in n for n in make_plan(rubbing, "physx", ALL, Settings()).notes)
    assert not any("FrictionEffort" in n for n in make_plan(cabinet, "newton", ALL, Settings()).notes)


def test_wheels_without_their_description_are_noted(rover, cabinet):
    bare = dataclasses.replace(rover, wheeled=None)  # a robot from another maker: wheels, but no mobile description
    note = (
        "left_wheel_joint, right_wheel_joint look like wheels (no limits, a horizontal axis, a velocity drive), but "
        "the asset has no SimReady_Metadata.mobile, so STAND, DRIVE, STRAFE, TURN and STEER do not run: "
        "proofmass-check describe-wheels proposes one (docs/wheeled-robots.md)"
    )
    plan = make_plan(bare, "physx", ALL, Settings())
    assert note in plan.notes and plan.wheels_without_mobile == ("left_wheel_joint", "right_wheel_joint")
    assert make_plan(rover, "physx", ALL, Settings()).wheels_without_mobile == ()
    assert not any("look like wheels" in n for n in make_plan(rover, "physx", ALL, Settings()).notes)
    assert not any("look like wheels" in n for n in make_plan(cabinet, "physx", ALL, Settings()).notes)


def test_wheels_without_a_drive_are_noted(rover):
    # LeKiwi's URDF: wheels with no drive and no mobile description; nothing else in the run says it never drove
    joints = tuple(dataclasses.replace(j, drive=None) for j in rover.joints)
    free = dataclasses.replace(rover, wheeled=None, joints=joints)
    note = (
        "left_wheel_joint, right_wheel_joint look like wheels without a drive (no limits, a horizontal axis), and "
        "the asset has no SimReady_Metadata.mobile: a robot that drives on them needs a velocity drive on each driven "
        "wheel and the description, else STAND, DRIVE, STRAFE, TURN and STEER do not run (docs/wheeled-robots.md)"
    )
    plan = make_plan(free, "physx", ALL, Settings())
    assert note in plan.notes
    assert plan.wheels_without_mobile == ()  # the list keeps the driven wheels describe-wheels can describe
    # the driven wheels' note covers a robot that has both, as one with free casters
    mixed = tuple(dataclasses.replace(j, drive=None) if j.name == "right_wheel_joint" else j for j in rover.joints)
    plan = make_plan(dataclasses.replace(rover, wheeled=None, joints=mixed), "physx", ALL, Settings())
    assert plan.wheels_without_mobile == ("left_wheel_joint",)
    assert not any("without a drive" in n for n in plan.notes)
    described = make_plan(dataclasses.replace(rover, joints=joints), "physx", ALL, Settings())
    assert not any("without a drive" in n for n in described.notes)


def test_wheels_without_a_force_limit_are_noted(rover, arm):
    note = (
        "left_wheel_joint, right_wheel_joint have no force limit (maxForce), so their motors give any torque: STAND, "
        "DRIVE, STRAFE, TURN and STEER do not test whether the motors can move the robot (docs/spec.md, section 3)"
    )
    plan = make_plan(rover, "physx", ALL, Settings())  # the rover's wheel drives have no maxForce, as Isaac Sim's
    assert note in plan.notes and plan.wheels_without_force_limit == ("left_wheel_joint", "right_wheel_joint")
    left = rover.joint("left_wheel_joint")
    limited = dataclasses.replace(left, drive=dataclasses.replace(left.drive, max_force=5.0))
    one = dataclasses.replace(rover, joints=tuple(limited if j is left else j for j in rover.joints))
    assert make_plan(one, "physx", ALL, Settings()).wheels_without_force_limit == ("right_wheel_joint",)
    largest = dataclasses.replace(left, drive=dataclasses.replace(left.drive, max_force=3.4028234663852886e38))
    as_isaac = dataclasses.replace(rover, joints=tuple(largest if j is left else j for j in rover.joints))
    assert make_plan(as_isaac, "physx", ALL, Settings()).wheels_without_force_limit == plan.wheels_without_force_limit
    assert make_plan(arm, "physx", ALL, Settings()).wheels_without_force_limit == ()
    bare = dataclasses.replace(rover, wheeled=None)  # its wheels are not checked at all, which has its own mark
    assert make_plan(bare, "physx", ALL, Settings()).wheels_without_force_limit == ()


def test_fingers_without_a_gripper_site_are_noted(gripper, arm):
    bare = dataclasses.replace(gripper, sites=())  # a gripper from another maker: fingers, no site
    plan = make_plan(bare, "physx", ALL, Settings())
    assert len(plan.gripper_without_site) == 2
    assert any("look like a gripper's fingers" in n and "GRIP and SHAKE do not run" in n for n in plan.notes)
    assert make_plan(gripper, "physx", ALL, Settings()).gripper_without_site == ()
    assert make_plan(arm, "physx", ALL, Settings()).gripper_without_site == ()


def _rockers(rocker, wheels_on_rockers=True):
    """The rover of the rocker fixture with two rockers on its base in place of the bogie, the right one following
    the left one (a mimic), as a rover's differential couples them. The wheels hang from the rockers, or stay on
    the base."""
    bogie = rocker.joint("bogie_joint")
    left = dataclasses.replace(bogie, name="rocker_l_joint", body1="/rover/rocker_l")
    right = dataclasses.replace(left, name="rocker_r_joint", body1="/rover/rocker_r", mimic=Mimic(left.name, 1.0))
    hang = {"left_wheel_joint": "/rover/rocker_l", "right_wheel_joint": "/rover/rocker_r"} if wheels_on_rockers else {}
    joints = [dataclasses.replace(j, body0=hang.get(j.name, j.body0)) for j in rocker.joints if j is not bogie]
    bodies = {path: b for path, b in rocker.bodies.items() if path != bogie.body1}
    for side in "lr":
        path = f"/rover/rocker_{side}"
        bodies[path] = dataclasses.replace(rocker.bodies[bogie.body1], path=path, name=f"rocker_{side}")
    return dataclasses.replace(rocker, joints=(*joints, left, right), bodies=bodies)


def test_a_rover_differential_is_not_a_gripper(rocker):
    """Leo Rover's URDF couples its rockers by a mimic, as its differential does, and each rocker carries wheels."""
    assert make_plan(_rockers(rocker), "physx", ALL, Settings()).gripper_without_site == ()
    undescribed = dataclasses.replace(_rockers(rocker), wheeled=None)  # wheels known only by how they look
    assert make_plan(undescribed, "physx", ALL, Settings()).gripper_without_site == ()
    # the same pair with no wheel below it still looks like a gripper's fingers
    bare = _rockers(rocker, wheels_on_rockers=False)
    assert make_plan(bare, "physx", ALL, Settings()).gripper_without_site == ("rocker_l_joint", "rocker_r_joint")
    # a leader that is not one of the asset's joints, as a D6 joint the reader split into axes
    right = dataclasses.replace(bare.joint("rocker_r_joint"), mimic=Mimic("d6_joint", 1.0))
    split = dataclasses.replace(bare, joints=tuple(right if j.name == right.name else j for j in bare.joints))
    assert make_plan(split, "physx", ALL, Settings()).gripper_without_site == ("rocker_r_joint",)


def _with_parts(asset, *parts):
    """The asset with these masses and volumes: (body name, kg, m3). A name the asset does not have adds a body."""
    bodies = dict(asset.bodies)
    paths = {b.name: path for path, b in bodies.items()}
    template = next(iter(bodies.values()))
    for name, mass, volume in parts:
        path = paths.get(name, f"/{asset.name}/{name}")
        bodies[path] = dataclasses.replace(bodies.get(path, template), path=path, name=name, mass=mass, volume=volume)
    return dataclasses.replace(asset, bodies=bodies)


def test_masses_of_one_density_are_noted(arm):
    """LeKiwi's URDF gives most of its parts the density of steel, Autodesk Fusion's default material."""
    steel = _with_parts(arm, ("base", 7.85, 1e-3), ("arm", 1.57, 2e-4), ("bracket", 0.3925, 5e-5), ("cover", 0.1, 1e-4))
    plan = make_plan(steel, "fake", ALL, Settings())
    assert plan.bodies_of_one_density == ("base", "arm", "bracket")
    assert (
        "3 bodies, 99% of the mass, have one density, 7850 kg/m3 (steel, the default material of Autodesk Fusion): "
        "their masses likely come from one material given to every part, as a CAD tool gives a part without a "
        "material its default, and no check tests a body's mass (docs/spec.md, section 3)"
    ) in plan.notes
    assert ran(plan) == ran(make_plan(arm, "fake", ALL, Settings()))  # a note, not a check
    assert make_plan(arm, "fake", ALL, Settings()).bodies_of_one_density == ()


def test_which_masses_count_as_one_density(arm):
    def uniform(*parts):
        return make_plan(_with_parts(arm, *parts), "fake", ALL, Settings()).bodies_of_one_density

    # a body without a mass in the USD is not counted; densities within 1 % are one
    assert uniform(("base", None, 1e-3), ("arm", 1.57 * 1.0099, 2e-4), ("bracket", 0.3925, 5e-5),
                   ("plate", 0.785, 1e-4), ("cover", 0.1, 1e-4)) == ("arm", "bracket", "plate")  # fmt: skip
    # copies of one part share a density whatever they are made of, as Jackal's four wheels, its only masses
    wheels = [(f"wheel_{i}", 0.477, 1.2e-3) for i in range(4)]
    assert uniform(("base", None, 1e-3), ("arm", None, 2e-4), *wheels) == ()
    assert uniform(("base", 7.85, 1e-3), ("arm", 1.57, 2e-4), ("copy", 1.57, 2e-4)) == ()  # two parts
    # less than 80 % of the mass
    assert uniform(("base", 7.85, 1e-3), ("arm", 1.57, 2e-4), ("bracket", 0.3925, 5e-5), ("battery", 5.0, 2.5e-3)) == ()
    # 2 % apart
    assert uniform(("base", 7.85, 1e-3), ("arm", 1.57 * 1.02, 2e-4), ("bracket", 0.3925 * 1.04, 5e-5)) == ()
    # a body without a volume is counted in the mass only
    assert uniform(("base", 7.85, None), ("arm", 1.57, 2e-4), ("bracket", 0.3925, 5e-5), ("plate", 0.785, 1e-4)) == ()


def test_hulls_of_more_than_64_vertices_are_noted(tmp_path, omni):
    """PhysX and Newton keep at most 64 vertices of a convexHull collider: LeKiwi's omni rollers, hulls of 1035
    vertices, rolled as polyhedra, and the robot drifted in DRIVE whatever their friction."""
    disc = read_asset(usd_assets.mesh_disc(tmp_path / "disc.usda"))
    assert len(disc.bodies["/disc/disc"].hulls[0].points) == 200
    plan = make_plan(disc, "fake", ALL, Settings())
    assert (
        "1 convexHull collider has a hull of 200 vertices (disc/collider): PhysX and Newton (by default) keep at "
        "most 64 vertices of a hull, so the engine's collider is coarser than the file's, and round parts such as "
        "wheels and omni rollers roll as polyhedra; split such a part into convex pieces of at most 64 vertices "
        "each, as a change of friction does not fix it (docs/spec.md, section 3)"
    ) in plan.notes
    assert ran(plan) == ["LOAD", "DROP"]  # a note, not a check
    # the omni robot's 48 rollers, barrels of 16 sides x 9 rings: those with the most vertices first, three named
    rollers = [(len(h.points), b.name) for b in omni.bodies.values() for h in b.hulls if h.convex_hull]
    most = max(rollers)[0]
    first = [name for count, name in rollers if count == most][:3]
    (note,) = [n for n in make_plan(omni, "fake", ALL, Settings()).notes if "convexHull" in n]
    assert note.startswith(
        f"48 convexHull colliders have hulls of more than 64 vertices, up to {most} "
        f"({first[0]}/collider, {first[1]}/collider, {first[2]}/collider, ...): "
    )


def test_hulls_of_at_most_64_vertices_get_no_note(tmp_path, prop):
    disc = read_asset(usd_assets.mesh_disc(tmp_path / "disc.usda", sides=32))
    assert len(disc.bodies["/disc/disc"].hulls[0].points) == 64
    assert not [n for n in make_plan(disc, "fake", ALL, Settings()).notes if "convexHull" in n]
    assert not [n for n in make_plan(prop, "physx", ALL, Settings()).notes if "convexHull" in n]  # a box
