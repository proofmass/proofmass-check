# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""A real engine on the small test assets of usd_assets.py. Each asset is built to pass.

These tests need the engine's Python environment with pytest in it, and a GPU for Newton:

    pytest tests/test_engines_gpu.py -m gpu --engine physx
    pytest tests/test_engines_gpu.py -m gpu --engine newton
"""

import math

import pytest

pytestmark = pytest.mark.gpu


@pytest.fixture(scope="module")
def engine(request):
    """One engine for the whole module: Isaac Sim can start only once in a process.

    conftest.py closes it after pytest's summary, because Isaac Sim ends the process when it closes.
    """
    from conftest import ENGINE

    from proofmass_check import engines

    started = engines.create(request.config.getoption("--engine"))
    request.config.stash[ENGINE] = started
    return started


def verdicts(engine, asset, recorder=None):
    from proofmass_check.rules import Settings
    from proofmass_check.runner import run_checks

    run = run_checks(engine, asset, Settings(), recorder=recorder)
    return {r.id: (r.verdict, r.detail) for r in run.results}


def expect(results, check_id, verdict="PASS"):
    assert results[check_id][0] == verdict, f"{check_id}: {results[check_id][1]}"


def test_a_prop_comes_to_rest(engine, prop):
    results = verdicts(engine, prop)
    expect(results, "LOAD")
    expect(results, "DROP")


def test_isaac_sim_runs_without_its_file_watcher_and_its_crash_reporter(engine):
    """With the watcher, Kit loads an extension again when one of its files changes, also in the middle of a check.
    The crash reporter sends NVIDIA a dump of the process's memory."""
    if engine.name != "physx":
        pytest.skip("the settings of Isaac Sim")
    import carb

    assert carb.settings.get_settings().get("/app/extensions/fsWatcherEnabled") is False
    plugins = [plugin.impl.name for plugin in carb.get_framework().get_plugins()]
    assert "carb.settings.plugin" in plugins  # the list is read right
    assert not [name for name in plugins if "crashreporter" in name]


def test_the_physx_floor_is_one_plane_with_the_floor_material(engine, prop):
    """Isaac Sim's GroundPlane puts two colliders at one place, a Plane and a triangle Mesh, and on the Mesh PhysX
    gave a cylinder wheel far too much friction. The floor keeps only the Plane, with a material for physics: the
    least friction, and the combine mode "max", so that a contact gets the friction of the asset's collider."""
    if engine.name != "physx":
        pytest.skip("the floor of the PhysX engine")
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import PhysxSchema, Usd, UsdPhysics, UsdShade

    from proofmass_check.engines import physx
    from proofmass_check.rules import MIN_FRICTION

    engine.open(prop, floor=0.0)
    engine.scene()
    floor = Usd.PrimRange(get_current_stage().GetPrimAtPath(physx.FLOOR))
    colliders = [
        prim
        for prim in floor
        if prim.HasAPI(UsdPhysics.CollisionAPI) and UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get()
    ]
    assert [prim.GetTypeName() for prim in colliders] == ["Plane"]
    material, _ = UsdShade.MaterialBindingAPI(colliders[0]).ComputeBoundMaterial("physics")
    values = UsdPhysics.MaterialAPI(material.GetPrim())
    assert values.GetStaticFrictionAttr().Get() == pytest.approx(MIN_FRICTION)
    assert values.GetDynamicFrictionAttr().Get() == pytest.approx(MIN_FRICTION)
    assert values.GetRestitutionAttr().Get() == pytest.approx(physx.FLOOR_RESTITUTION)
    assert PhysxSchema.PhysxMaterialAPI(material.GetPrim()).GetFrictionCombineModeAttr().Get() == "max"


def test_physx_reports_the_steps_and_the_gravity_that_the_checks_asked_for(engine, prop):
    if engine.name != "physx":
        pytest.skip("the read-back of the PhysX engine")
    engine.open(prop, floor=0.0)
    engine.drop(0.1, 0.5)
    scene = engine.scene(held=False)
    assert [steps for steps, _ in scene.clock.scenes.values()] == [120]
    assert [seconds for _, seconds in scene.clock.scenes.values()] == pytest.approx([0.5], rel=1e-4)
    assert [scene.world.physics_sim_view.get_gravity()[i] for i in range(3)] == pytest.approx([0, 0, -9.81], abs=1e-4)


@pytest.mark.parametrize("fault", ["step", "gravity"])
def test_physx_with_other_settings_than_asked_stops_the_run(engine, prop, fault):
    """Isaac Sim can put its own settings back and say nothing, as in NVIDIA's joint tests
    (NVIDIA/simready-foundation#58): 60 steps a second, not the 240 that the test asked for."""
    if engine.name != "physx":
        pytest.skip("the read-back of the PhysX engine")
    from proofmass_check.engines import EngineMismatchError

    engine.open(prop, floor=0.0)
    context = engine.scene(held=False).world.get_physics_context()
    if fault == "step":
        context.set_physics_dt(1 / 60)
    else:
        context.set_gravity(-1.62)
    why = r"120 steps for 2 s in all, not 120 steps for 0\.5 s" if fault == "step" else r"gravity is \(0, 0, -1\.62\)"
    with pytest.raises(EngineMismatchError, match=why):
        engine.drop(0.1, 0.5)


@pytest.mark.parametrize("gravity", [9.81, 1.62])
def test_a_physics_scene_inside_the_asset_does_not_change_the_fall(engine, tmp_path, gravity):
    """In PhysX the asset's scene is on the stage beside the checks' own. With another gravity in it, the asset falls
    as on Earth all the same, or the run stops and names that scene."""
    import usd_assets

    from proofmass_check.engines import EngineMismatchError
    from proofmass_check.usd_reader import read_asset

    asset = read_asset(usd_assets.prop_with_a_scene(tmp_path / "prop.usda", gravity))
    engine.open(asset, floor=0.0)
    seconds = 0.15
    try:
        poses = engine.drop(0.2, seconds).poses
    except EngineMismatchError as e:
        assert gravity != 9.81 and "/unit_box/physicsScene" in str(e), str(e)
        return
    (path,) = asset.bodies
    fell = asset.bodies[path].pose[2, 3] + 0.2 - poses[path][1][2]
    assert fell == pytest.approx(0.5 * 9.81 * seconds**2, rel=0.05)


def test_newton_gives_a_collider_with_no_material_physx_default_friction(engine, tmp_path):
    """MuJoCo gives a contact the larger friction of its two shapes, and Newton gives a shape with no material 1.0.
    The engine gives such a shape DEFAULT_FRICTION, PhysX's default, and the floor MIN_FRICTION: a contact then gets
    the friction of the asset's collider, in Newton as in PhysX. A collider with a material keeps its own."""
    if engine.name != "newton":
        pytest.skip("the friction of the Newton engine")
    import usd_assets
    from pxr import Usd, UsdPhysics, UsdShade

    from proofmass_check.rules import DEFAULT_FRICTION, MIN_FRICTION
    from proofmass_check.usd_reader import read_asset

    path = usd_assets.prop(tmp_path / "prop.usda")
    stage = Usd.Stage.Open(str(path))
    usd_assets.box_collider(stage, "/unit_box/box/rubber", (0, 0, 0.2), (0.1, 0.1, 0.1))  # a second collider on top
    material = UsdShade.Material.Define(stage, "/unit_box/rubber_material")
    values = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
    values.CreateStaticFrictionAttr(0.9)
    values.CreateDynamicFrictionAttr(0.8)
    collider = stage.GetPrimAtPath("/unit_box/box/rubber")
    UsdShade.MaterialBindingAPI.Apply(collider).Bind(material, UsdShade.Tokens.weakerThanDescendants, "physics")
    stage.Save()
    engine.open(read_asset(path), floor=0.0)
    model = engine.sim.model
    mu = dict(zip(model.shape_label, model.shape_material_mu.numpy().tolist(), strict=True))
    assert mu["/unit_box/box/collider"] == pytest.approx(DEFAULT_FRICTION)
    assert mu["/unit_box/box/rubber"] == pytest.approx(0.8)  # Newton's one friction: the dynamic one
    assert mu["ground_plane"] == pytest.approx(MIN_FRICTION)


def test_only_the_default_prim_is_loaded(engine, tmp_path):
    """The asset is its file's default prim: the reader reads only it, and PhysX references only it. Newton's
    importer reads the whole stage unless it gets a root, so Isaac Sim's Jetbot had a second floor in Newton
    alone, 1 mm above the checks' floor. Here that floor would hold the box 0.05 m up, and DROP would fail."""
    import usd_assets

    from proofmass_check.usd_reader import read_asset

    results = verdicts(engine, read_asset(usd_assets.prop_in_a_world(tmp_path / "prop.usda")))
    expect(results, "LOAD")
    expect(results, "DROP")
    if engine.name == "newton":
        model = engine.sim.model
        assert [label for label in model.shape_label if label.startswith("/World")] == []
        assert tuple(model.gravity.numpy()[0]) == pytest.approx((0, 0, -9.81))  # not the scene's 10 m/s2


def test_a_drive_that_torque_fails_does_not_hold_the_worst_pose(engine, tmp_path):
    """TORQUE computes and runs nothing, so here an engine shows that it is right. Stretched out level, the arm asks
    14.2 N m of its shoulder: with 12 N m it sinks to its limit, 10 deg further, and with 20 N m it stays."""
    import usd_assets

    from proofmass_check.checks.torque import torque, torque_joints
    from proofmass_check.usd_reader import read_asset

    for limit, verdict in ((12.0, "FAIL"), (20.0, "PASS")):
        asset = read_asset(usd_assets.reach_arm(tmp_path / f"reach_{limit:g}.usda", shoulder=limit))
        driven = [j for j in asset.joints if j.moves]
        assert torque(asset, driven, torque_joints(asset, driven)).verdict == verdict
        engine.open(asset, floor=None)
        level = {"pan": 0.0, "shoulder": math.radians(90), "elbow": 0.0}
        sunk = math.degrees(engine.settle(level, 5.0).positions["shoulder"]) - 90
        assert sunk == pytest.approx(10 if verdict == "FAIL" else 0, abs=1), f"{limit:g} N m"


def test_an_arm_follows_its_drive(engine, arm):
    results = verdicts(engine, arm)
    for check_id in ("LOAD", "HOLD", "TRACK", "LIMIT", "STABLE", "TORQUE"):
        expect(results, check_id)
    expect(results, "SPEED", "PASS" if "SPEED" in engine.supported else "N/A")


def test_an_arm_on_a_free_root_joint_is_held(engine, loose_arm):
    """Spec 0.5: the D6 joint with every axis free is switched off, and the checks hold the base."""
    results = verdicts(engine, loose_arm)
    for check_id in ("LOAD", "HOLD", "TRACK", "LIMIT", "STABLE"):
        expect(results, check_id)
    expect(results, "DROP", "N/A")


def test_a_soft_arm_whose_base_is_the_articulation_root_is_held(engine, soft_arm):
    """Spec 0.23: the joint that holds the base is the root of the articulation. In PhysX, a fixed joint beside a root
    on the base let the pan stop 1.13 deg from its target, though it carries no load."""
    results = verdicts(engine, soft_arm)
    for check_id in ("LOAD", "HOLD", "TRACK"):
        expect(results, check_id)
    motion = engine.settle({"pan": math.radians(-45), "shoulder": 0.0}, 3.0)
    assert math.degrees(motion.positions["pan"]) == pytest.approx(-45, abs=0.05)
    assert 1.3 < math.degrees(motion.positions["shoulder"]) < 1.5  # the sag of its spring


def test_only_newton_drives_a_joint_from_its_mjc_actuator(engine, actuated_arm):
    results = verdicts(engine, actuated_arm)
    expect(results, "LOAD")
    if engine.reads_mjc_actuators:
        for check_id in ("HOLD", "TRACK", "LIMIT", "STABLE"):
            expect(results, check_id)
    else:  # PhysX: the joint has no drive, so it swings freely, as a door does
        for check_id in ("HOLD", "TRACK", "LIMIT", "STABLE", "SPEED"):
            expect(results, check_id, "N/A")
        expect(results, "PASSIVE")


def test_a_fixed_joint_after_the_last_moving_joint(engine, tooled_arm):
    results = verdicts(engine, tooled_arm)
    for check_id in ("LOAD", "HOLD", "TRACK", "LIMIT", "STABLE"):
        expect(results, check_id)


def test_a_drawer_and_a_door_open(engine, cabinet):
    results = verdicts(engine, cabinet)
    expect(results, "LOAD")
    expect(results, "PASSIVE")


def test_a_gripper_holds_its_payload(engine, gripper):
    results = verdicts(engine, gripper)
    for check_id in ("LOAD", "HOLD", "TRACK", "LIMIT", "GRIP", "SHAKE"):
        expect(results, check_id)


def test_newton_stops_the_pads_at_the_faces_of_the_grip_box(engine, gripper):
    """MuJoCo's contacts are soft. With their default time constant, the pads of the test gripper sank 1.1 mm each
    into the box, and those of Brooks PreciseFlex 400 6 mm, so its finger ended within LIMIT_TOL of its closing
    limit: GRIP said NOT GRIPPED. The engine makes the box's contacts hard (BOX_SOLREF)."""
    if engine.name != "newton":
        pytest.skip("the soft contacts are MuJoCo's")
    from proofmass_check.checks.grip import choose_site, closing_targets, grip_box
    from proofmass_check.engines.base import GripSetup
    from proofmass_check.rules import GRIP_HOLD_S, GRIP_LOADS, SHAKE_HZ, Settings

    engine.open(gripper, floor=None)
    site, _ = choose_site(gripper)
    box = grip_box(site)
    close = closing_targets(gripper, site)
    setup = GripSetup(site, box, close, {}, Settings().settle_s, GRIP_HOLD_S, SHAKE_HZ)
    outcome = engine.grip_scene(setup).trial(GRIP_LOADS[0] * site.payload, site.forward, shake=False)
    # Each finger is 0.01 m thick, with its centre 0.03 m from the grasp centre: its pad meets the box after
    # 0.025 m - half the box. The box can drift along the closing axis, so the test adds the two fingers' moves.
    moved = outcome.closed["finger_l_joint"] - outcome.closed["finger_r_joint"]
    touch = 2 * (0.025 - box.size[0] / 2)
    assert moved - touch < 1e-4


def test_a_rover_stands_drives_and_turns(engine, rover):
    results = verdicts(engine, rover)
    for check_id in ("LOAD", "STAND", "DRIVE", "TURN"):
        expect(results, check_id)
    expect(results, "STEER", "N/A")  # a differential robot
    expect(results, "STRAFE", "N/A")  # it has no omni wheels


def test_a_bogie_turns_to_both_limits_where_the_floor_would_stop_it(engine, rocker):
    """Spec 0.15: the joint checks hold a wheeled robot's base with no floor. Held 0.05 m up over the floor, as
    spec 0.14 held it, the bogie's ball met the floor at about -15 deg, short of the -45 deg limit."""
    results = verdicts(engine, rocker)
    expect(results, "LOAD")
    expect(results, "PASSIVE")


def test_a_robot_on_omni_wheels_drives_sideways(engine, omni):
    """Its wheels' rollers turn, so it drives along +X and +Y and turns in place."""
    results = verdicts(engine, omni)
    for check_id in ("LOAD", "STAND", "DRIVE", "STRAFE", "TURN"):
        expect(results, check_id)
    expect(results, "STEER", "N/A")


def test_a_wheel_ramps_its_speed_at_its_max_acceleration(engine, rover):
    """Spec 0.17: a wheel with max_acceleration gets its speed as a ramp. Ramped to its speed in 1 s, each of the
    rover's wheels turns speed x t^2 / 2 in the first t = 0.5 s, a quarter of what its speed at once turns. DRIVE,
    which measures the speed after 1.5 s, passes."""
    import dataclasses

    import numpy as np

    from proofmass_check import rules
    from proofmass_check.checks.wheeled import commands
    from proofmass_check.geometry import run_floor

    speed = abs(next(iter(commands(rover.wheeled, "DRIVE").wheels.values())))  # rad/s, the same for every wheel
    wheels = tuple(dataclasses.replace(w, max_acceleration=speed) if w.driven else w for w in rover.wheeled.wheels)
    ramped = dataclasses.replace(rover, wheeled=dataclasses.replace(rover.wheeled, wheels=wheels))
    engine.open(ramped, run_floor(ramped, rules.Settings()), hold_base=True)
    engine.load()
    sent = commands(ramped.wheeled, "DRIVE")
    assert sent.ramp == dict.fromkeys(sent.wheels, speed)

    def turned(ramp):  # rad, each wheel, in the first 0.5 s
        trace = engine.drive(sent.wheels, sent.steer, 1.0, 0.0, rules.BASE_SAMPLE_DT, ramp=ramp)
        i = int(np.argmin(abs(trace.times - 0.5)))
        return abs(trace.wheel_angles[i] - trace.wheel_angles[0]), trace.times[i]

    angles, t = turned(sent.ramp)
    np.testing.assert_allclose(angles, speed * t**2 / 2, rtol=0.15)
    at_once, t = turned({})
    np.testing.assert_allclose(at_once, speed * t, rtol=0.15)
    expect(verdicts(engine, ramped), "DRIVE")


def test_a_rover_on_slopes_passes_none_steeper_than_its_friction(engine, rover):
    """SLOPE gives each contact of the robot at most SLOPE_FRICTION, in both engines. So no case holds or climbs a
    slope steeper than atan(0.5) = 26.6 deg. In Newton the rover holds 5 deg facing up and down (at
    10 deg it rocks on its wheels, leaning up to 30 deg), 20 deg sideways, and climbs 20 deg."""
    from proofmass_check.rules import SLOPE_FRICTION, Settings
    from proofmass_check.runner import run_checks

    run = run_checks(engine, rover, Settings(), scenarios=True)
    [slope] = run.scenarios
    assert slope.verdict == "MEASURED", slope.detail
    steepest = {m.case: math.degrees(m.value) for m in slope.measurements}
    assert len(steepest) == 4, slope.detail
    assert all(5.0 <= angle < math.degrees(math.atan(SLOPE_FRICTION)) for angle in steepest.values()), slope.detail


def test_a_drive_without_a_world_after_a_slope_is_the_checks_drive(engine, rover):
    """A scenario's world lasts for its own drive only. In Newton, numbers can differ from run to run, so the two
    drives on the level floor must end within 1 cm of each other."""
    import numpy as np

    from proofmass_check import rules
    from proofmass_check.checks.wheeled import commands
    from proofmass_check.engines.base import World
    from proofmass_check.geometry import run_floor
    from proofmass_check.scenarios import gravity

    engine.open(rover, run_floor(rover, rules.Settings()), hold_base=True)
    engine.load()
    sent = commands(rover.wheeled, "DRIVE")

    def drive(world=None):
        return engine.drive(sent.wheels, sent.steer, sent.seconds, 0.0, rules.BASE_SAMPLE_DT, world).positions[-1]

    before = drive()
    steep = drive(World(gravity(30.0, (-1.0, 0.0)), rules.SLOPE_FRICTION))  # too steep to climb: it goes down
    after = drive()
    assert steep[0] < before[0] - 1.0
    np.testing.assert_allclose(after, before, atol=0.01)


def test_a_car_with_ideal_motors_drives_and_steers(engine, tmp_path):
    """Isaac Sim gives a wheel's drive 1e7 N m s per degree. In Newton, such damping on a light wheel pushed the
    robot off the floor or spun it in place, until the engine capped it (newton.VELOCITY_DAMPING)."""
    import usd_assets

    from proofmass_check.usd_reader import read_asset

    car = read_asset(usd_assets.car(tmp_path / "car.usda", wheel_damping=1e7))
    results = verdicts(engine, car)
    for check_id in ("STAND", "DRIVE", "STEER"):
        expect(results, check_id)


def test_a_car_steers(engine, car):
    results = verdicts(engine, car)
    for check_id in ("LOAD", "HOLD", "TRACK", "LIMIT", "STABLE", "STAND", "DRIVE", "STEER"):
        expect(results, check_id)
    expect(results, "TURN", "N/A")  # an Ackermann robot
    expect(results, "STRAFE", "N/A")


def test_a_robot_steers_at_four_corners(engine, corners):
    """The rear corners turn the other way than the front ones, about a centre on the middle axle's line: spec 0.15
    could not command it (it wanted the steering joints ahead of the driven axle)."""
    results = verdicts(engine, corners)
    for check_id in ("STAND", "DRIVE", "STEER"):
        expect(results, check_id)
    expect(results, "TURN", "N/A")


def test_a_reset_puts_a_mimic_follower_at_its_rest_position(engine, mimic_gripper):
    """Isaac Sim alone resets a PhysX mimic follower to 0: the finger would start inside the grip box."""
    if engine.name != "physx":
        pytest.skip("the asset couples its fingers with a PhysX mimic joint")
    engine.open(mimic_gripper, floor=None)
    after_reset = engine.settle({"finger_r_joint": -0.01}, seconds=0.0)
    assert after_reset.positions["finger_l_joint"] == pytest.approx(0.01, abs=1e-5)
    assert after_reset.positions["finger_r_joint"] == pytest.approx(-0.01, abs=1e-5)


def test_the_first_run_is_as_long_as_the_next(engine, arm):
    """The Newton engine records its steps as a CUDA graph in the first run. Recording does not run them."""
    if engine.name != "newton":
        pytest.skip("the fault was in the Newton engine")
    engine.open(arm, floor=None)
    first = engine.settle({"arm_joint": 0.2}, seconds=0.1)
    second = engine.settle({"arm_joint": 0.2}, seconds=0.1)
    assert first.positions["arm_joint"] > 0.1
    assert first.positions == pytest.approx(second.positions, abs=1e-6)


def test_a_run_that_ends_in_nan_does_not_spoil_the_next_run(engine, arm):
    """Newton's solver keeps some data from step to step. When a contact or a limit acts in the first step, the
    solver starts from that data, so a reset must clear it. Here the floor cuts through the bar: contacts act
    from the first step.
    """
    if engine.name != "newton":
        pytest.skip("the fault was in the Newton engine")
    engine.open(arm, floor=0.25)
    before = engine.settle({"arm_joint": 0.0}, seconds=0.2)
    assert math.isnan(engine.push("arm_joint", math.inf, seconds=0.1))  # an infinite effort ends in NaN
    after = engine.settle({"arm_joint": 0.0}, seconds=0.2)
    assert before.finite and after.finite
    assert after.positions == pytest.approx(before.positions, abs=1e-6)


@pytest.mark.parametrize(
    ("authored", "solreflimit"),
    [
        ({}, None),  # the engine's hard limit (LIMIT_SOLREF, two steps)
        ({"mjc:solreflimit": [0.05, 0.5]}, (0.05, 0.5)),  # the asset's own MuJoCo limit
        ({"newton:limitStiffness": 1e5}, (0.0, 0.0)),  # the asset's own Newton limit: no MuJoCo solreflimit
        ({"physxLimit:angular:stiffness": 100.0}, (0.0, 0.0)),  # the asset's soft PhysX limit: Newton's own limit
    ],
)
def test_newton_makes_a_limit_hard_unless_the_asset_authors_one(engine, tmp_path, authored, solreflimit):
    """Newton's own default limit is a soft spring: the bar would go several degrees past it and bounce."""
    if engine.name != "newton":
        pytest.skip("the soft limits are Newton's")
    import usd_assets
    from pxr import Sdf, Usd

    from proofmass_check.usd_reader import read_asset

    path = usd_assets.arm(tmp_path / "arm.usda")
    stage = Usd.Stage.Open(str(path))
    joint = stage.GetPrimAtPath("/unit_arm/arm_joint")
    for name, value in authored.items():
        value_type = Sdf.ValueTypeNames.DoubleArray if isinstance(value, list) else Sdf.ValueTypeNames.Float
        joint.CreateAttribute(name, value_type).Set(value)
    stage.Save()
    if solreflimit is None:
        from proofmass_check.engines import newton

        solreflimit = newton.LIMIT_SOLREF
    engine.open(read_asset(path), floor=None)
    dof = engine.sim.qd_at["arm_joint"]
    assert tuple(engine.sim.model.mujoco.solreflimit.numpy()[dof]) == pytest.approx(solreflimit)


@pytest.mark.parametrize(
    ("authored", "fingers_collide"),
    [
        ({}, True),
        ({"physxArticulation:enabledSelfCollisions": False}, False),
        ({"physxArticulation:enabledSelfCollisions": True}, True),
        ({"physxArticulation:enabledSelfCollisions": False, "newton:selfCollisionEnabled": True}, True),
    ],
)
def test_newton_turns_off_self_collisions_as_the_asset_says(engine, tmp_path, authored, fingers_collide):
    """Newton reads only newton:selfCollisionEnabled. Without the PhysX flag, an arm whose links touch would
    collide with itself in Newton alone."""
    if engine.name != "newton":
        pytest.skip("PhysX reads its own flag")
    import usd_assets
    from pxr import Sdf, Usd

    from proofmass_check.usd_reader import read_asset

    path = usd_assets.gripper(tmp_path / "gripper.usda")
    stage = Usd.Stage.Open(str(path))
    for name, value in authored.items():
        stage.GetDefaultPrim().CreateAttribute(name, Sdf.ValueTypeNames.Bool).Set(value)
    stage.Save()
    engine.open(read_asset(path), floor=None)
    model, bodies = engine.sim.model, engine.sim.bodies
    shape_body = model.shape_body.numpy().tolist()
    left, right = (shape_body.index(bodies[f"/unit_gripper/finger_{side}"]) for side in "lr")
    assert ((min(left, right), max(left, right)) not in model.shape_collision_filter_pairs) == fingers_collide


@pytest.mark.parametrize(
    ("authored", "armature"),
    [
        ({}, 0.0),
        ({"physxJoint:armature": 0.1}, 0.1),
        ({"physxJoint:armature": 0.1, "physxJointAxis:angular:armature": 0.2}, 0.2),
        ({"physxJointAxis:angular:armature": 0.2, "mjc:armature": 0.3}, 0.3),
        ({"mjc:armature": 0.3, "newton:armature": 0.4}, 0.4),
    ],
)
def test_newton_reads_the_armature_of_every_schema(engine, tmp_path, authored, armature):
    """Newton reads only newton:armature, so an arm from Isaac Sim would lose the inertia of its rotors."""
    if engine.name != "newton":
        pytest.skip("PhysX reads its own armature")
    import usd_assets
    from pxr import Sdf, Usd

    from proofmass_check.usd_reader import read_asset

    path = usd_assets.arm(tmp_path / "arm.usda")
    stage = Usd.Stage.Open(str(path))
    for name, value in authored.items():
        stage.GetPrimAtPath("/unit_arm/arm_joint").CreateAttribute(name, Sdf.ValueTypeNames.Float).Set(value)
    stage.Save()
    engine.open(read_asset(path), floor=None)
    assert engine.sim.model.joint_armature.numpy()[engine.sim.qd_at["arm_joint"]] == pytest.approx(armature)
    assert not engine.load().added_armature  # its drive moves more inertia than its damping over a step


def small_jaw(path, armature=None, servo=(18.6, 2.1, 3.35), max_speed=10.0):
    """usd_assets.reach_arm with a forearm as light as the jaw of an SO-101, 1.4e-5 kg m2, on its servo.

    servo: the stiffness (N m/rad), the damping (N m s/rad) and the force limit (N m) of the elbow's drive.
    max_speed: the elbow's speed limit (rad/s), or None."""
    import usd_assets
    from pxr import Gf, Sdf, Usd, UsdPhysics

    from proofmass_check.usd_reader import read_asset

    stage = Usd.Stage.Open(str(usd_assets.reach_arm(path)))
    mass = UsdPhysics.MassAPI(stage.GetPrimAtPath("/reach_arm/fore"))
    mass.GetMassAttr().Set(0.012)
    mass.GetCenterOfMassAttr().Set(Gf.Vec3f(0, 0, 0.02))
    mass.GetDiagonalInertiaAttr().Set(Gf.Vec3f(9e-6, 9e-6, 9e-6))
    elbow = stage.GetPrimAtPath("/reach_arm/elbow")
    drive = UsdPhysics.DriveAPI(elbow, "angular")
    stiffness, damping, force = servo
    drive.GetStiffnessAttr().Set(math.radians(stiffness))
    drive.GetDampingAttr().Set(math.radians(damping))
    drive.GetMaxForceAttr().Set(force)
    if max_speed is not None:
        speed = elbow.CreateAttribute("physxJoint:maxJointVelocity", Sdf.ValueTypeNames.Float)
        speed.Set(math.degrees(max_speed))
    if armature is not None:
        elbow.CreateAttribute("physxJoint:armature", Sdf.ValueTypeNames.Float).Set(armature)
    stage.Save()
    return read_asset(path)


@pytest.mark.parametrize("armature", [None, 0.028])
def test_newton_keeps_a_light_joint_steady_at_its_drives_force_limit(engine, tmp_path, armature):
    """The drive asks for more than its 3.35 N m from 10 deg on. Without the added inertia, the joint turned between
    its speed limits, 10 rad/s, at every step, and its drive pushed the rest of the arm at every step too."""
    if engine.name != "newton":
        pytest.skip("PhysX solves the drive with its limit")
    engine.open(small_jaw(tmp_path / "arm.usda", armature=armature), floor=None)
    added = engine.load().added_armature
    if armature is None:
        assert added["elbow"] == pytest.approx(2.1 * 0.0005, rel=0.03)  # damping x step, less its own 1.4e-5
    else:
        assert "elbow" not in added  # the maker's rotor is more than enough
    sim, speeds = engine.sim, []
    sim.reset()
    sim.targets({"elbow": math.radians(20), "shoulder": 0.0, "pan": 0.0})
    for _ in range(50):
        sim.advance(2)
        speeds.append(float(sim.s0.joint_qd.numpy()[sim.qd_at["elbow"]]))
    assert min(speeds) > -0.01 and max(speeds) < 3.5  # one way, at stiffness x 20 deg / damping = 3.1 rad/s at most
    state = engine.settle({"elbow": math.radians(20), "shoulder": 0.0, "pan": 0.0}, 1.5)
    assert math.degrees(state.positions["elbow"]) == pytest.approx(20, abs=0.1)
    assert math.degrees(state.positions["shoulder"]) == pytest.approx(0, abs=0.1)


@pytest.mark.parametrize(
    ("max_speed", "inertia"),
    [
        (None, 10.0 * 0.0005 / 1.0),  # one step at the force limit changes the speed by SPEED_JUMP
        (2.61, 10.0 * (5730.0 / 143240.0) / 2.61),  # the drive stops it from the speed limit within kd / kp
    ],
)
def test_newton_adds_no_more_inertia_than_the_drive_can_stop(engine, tmp_path, max_speed, inertia):
    """A drive with much damping for its force, as on the wrist of Fanuc's CRX-10iA/L. Damping x step is 2.9 kg m2.
    With all of it as inertia, the drive swung the elbow past its target, and after TRACK's time it was still 37 deg
    off, or 15 deg with the speed limit."""
    if engine.name != "newton":
        pytest.skip("PhysX solves the drive with its limit")
    asset = small_jaw(tmp_path / "arm.usda", servo=(143240.0, 5730.0, 10.0), max_speed=max_speed)
    engine.open(asset, floor=None)
    assert engine.load().added_armature["elbow"] == pytest.approx(inertia, rel=0.03)
    seconds = 1.5 + (math.radians(50) / max_speed if max_speed else 0.0)  # as TRACK gives it
    state = engine.settle({"elbow": math.radians(50), "shoulder": 0.0, "pan": 0.0}, seconds)
    assert math.degrees(state.positions["elbow"]) == pytest.approx(50, abs=0.1)
    assert math.degrees(state.positions["shoulder"]) == pytest.approx(0, abs=0.1)


@pytest.mark.parametrize("weak", [None, "left", "right"])
def test_each_of_two_joints_with_one_name_is_tested(engine, tmp_path, weak):
    """An arm that falls beside one that holds, both on a joint joint1. By the name alone, one of them stood for both:
    the arm that fell could pass."""
    import usd_assets

    from proofmass_check.rules import Settings
    from proofmass_check.runner import run_checks
    from proofmass_check.usd_reader import read_asset

    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda", weak=weak))
    results = {r.id: r for r in run_checks(engine, asset, Settings()).results}
    assert results["LOAD"].verdict == "PASS", results["LOAD"].detail
    fails = {f"{weak}/joint1"} if weak else set()
    for check in ("HOLD", "TRACK"):
        rows = results[check].measurements
        assert {m.subject for m in rows} == {"left/joint1", "right/joint1"}
        assert {m.subject for m in rows if not m.ok} == fails, results[check].detail
        assert results[check].verdict == ("FAIL" if weak else "PASS")


def needs_physx(engine):
    if engine.name != "physx":
        pytest.skip("Newton does not address the axes of a D6 joint")


@pytest.mark.parametrize("named", [False, True])
@pytest.mark.parametrize("weak", [None, "rotY"])
def test_physx_tests_each_axis_of_a_d6_joint(engine, tmp_path, weak, named):
    """Isaac Sim numbers the axes that have no name of their own, and LOAD failed."""
    needs_physx(engine)
    import usd_assets

    from proofmass_check.rules import Settings
    from proofmass_check.runner import run_checks
    from proofmass_check.usd_reader import read_asset

    asset = read_asset(usd_assets.wrist(tmp_path / "wrist.usda", "rotX", "rotY", "rotZ", weak=weak, named=named))
    own = "hand_" if named else "wrist:"
    results = {r.id: r for r in run_checks(engine, asset, Settings()).results}
    assert results["LOAD"].verdict == "PASS", results["LOAD"].detail
    for check in ("HOLD", "TRACK", "LIMIT"):
        rows = results[check].measurements
        assert {m.subject for m in rows} == {f"{own}{axis}" for axis in ("rotX", "rotY", "rotZ")}
        assert results[check].verdict == ("FAIL" if weak and check != "LIMIT" else "PASS"), results[check].detail
    assert {m.subject for m in results["HOLD"].measurements if not m.ok} == ({f"{own}rotY"} if weak else set())


@pytest.mark.parametrize("free", [("transX",), ("transX", "transY", "rotZ")])
def test_physx_load_names_the_slides_of_a_d6_joint(engine, tmp_path, free):
    """PhysX locks them in an articulation. The hand does not slide as the file says, so no other check runs."""
    needs_physx(engine)
    import usd_assets

    from proofmass_check.rules import Settings
    from proofmass_check.runner import run_checks
    from proofmass_check.usd_reader import read_asset

    asset = read_asset(usd_assets.wrist(tmp_path / "wrist.usda", *free))
    slides = tuple(j.name for j in asset.joints if j.kind == "prismatic")
    engine.open(asset, floor=None)
    outcome = engine.load()
    assert (outcome.missing, outcome.unknown, outcome.not_compared) == (slides, (), ())
    results = {r.id: r for r in run_checks(engine, asset, Settings()).results}
    assert results["LOAD"].verdict == "FAIL" and results["HOLD"].na_reason == "not_built"


@pytest.mark.parametrize("d6", [False, True])
def test_physx_leaves_out_a_joint_outside_the_articulation(engine, tmp_path, d6):
    """HOLD and PASSIVE stopped with a ValueError on a joint that LOAD does not compare."""
    needs_physx(engine)
    import usd_assets
    from pxr import Usd, UsdPhysics

    from proofmass_check.rules import Settings
    from proofmass_check.runner import run_checks
    from proofmass_check.usd_reader import read_asset

    path = usd_assets.two_arms(tmp_path / "two.usda")
    stage = Usd.Stage.Open(str(path))
    ends = ("/two_arms/left/link1", "/two_arms/right/link1")
    if d6:
        joint = usd_assets.d6_joint(stage, "/two_arms/link", *ends, (0, -0.6, 0), {"transX": 0.1, "rotY": 90.0})
        names = ("link:transX", "link:rotY")
    else:
        kind = UsdPhysics.RevoluteJoint
        joint = usd_assets.joint(stage, kind, "/two_arms/link", *ends, (0, -0.6, 0), "Y", -90.0, 90.0)
        names = ("link",)
    UsdPhysics.Joint(joint).CreateExcludeFromArticulationAttr(True)
    stage.Save()
    run = run_checks(engine, read_asset(path), Settings())
    results = {r.id: r for r in run.results}
    assert [results[c].verdict for c in ("LOAD", "HOLD")] == ["PASS", "PASS"], results["LOAD"].detail
    assert all(name in results["LOAD"].detail for name in names)
    assert results["PASSIVE"].verdict == "N/A"
    assert any("so no check tests them: " + ", ".join(names) in note for note in run.notes)


def test_newton_finds_joints_with_one_name_in_instances(engine, tmp_path):
    """PhysX does not build rigid bodies in instances."""
    if engine.name != "newton":
        pytest.skip("the instances that Newton builds")
    import usd_assets

    from proofmass_check.usd_reader import read_asset

    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda", instances=True))
    engine.open(asset, floor=None)
    assert engine.load().missing == ()
    targets = {"left/joint1": 0.2, "right/joint1": -0.3}
    assert engine.settle(targets, 1.5).positions == pytest.approx(targets, abs=1e-3)


def test_newton_lifts_a_free_asset_whose_joint_has_the_name_newton_gives_its_base(engine, tmp_path):
    """Newton calls the free joint it adds for the base joint_1. DROP lifts that one, not the asset's joint_1."""
    if engine.name != "newton":
        pytest.skip("the names of the Newton engine")
    import usd_assets

    from proofmass_check.usd_reader import read_asset

    engine.open(read_asset(usd_assets.lidded_box(tmp_path / "box.usda", "joint_1")), floor=0.0)
    sim = engine.sim
    assert sorted(label.rsplit("/", 1)[-1] for label in sim.model.joint_label) == ["joint_1", "joint_1"]
    before = sim.init.body_q.numpy()[:, 2].copy()
    sim.reset(lift=0.25)
    assert sim.s0.body_q.numpy()[:, 2] == pytest.approx(before + 0.25, abs=1e-5)
    assert sim.s0.joint_q.numpy()[sim.q_at["joint_1"]] == 0.0


def test_newton_refuses_a_joint_written_from_the_outer_link_in_with_one_line(engine, tmp_path):
    """Newton's importer refuses such a joint (Isaac Sim's Leatherback has them) with a ValueError. The engine
    reports it as an EngineBuildError, which the CLI prints as one line, not a traceback."""
    if engine.name != "newton":
        pytest.skip("PhysX builds such a joint")
    import usd_assets
    from pxr import Gf, Usd, UsdPhysics

    from proofmass_check.engines import EngineBuildError
    from proofmass_check.usd_reader import read_asset

    path = usd_assets.arm(tmp_path / "arm.usda")
    stage = Usd.Stage.Open(str(path))
    hinge = UsdPhysics.RevoluteJoint(stage.GetPrimAtPath("/unit_arm/arm_joint"))
    hinge.GetBody0Rel().SetTargets(["/unit_arm/arm"])
    hinge.GetBody1Rel().SetTargets(["/unit_arm/base"])
    hinge.GetLocalPos0Attr().Set(Gf.Vec3f(0, 0, 0))
    hinge.GetLocalPos1Attr().Set(Gf.Vec3f(0, 0, 0.25))
    stage.Save()
    with pytest.raises(EngineBuildError, match=r"^Newton cannot load this asset: Reversed joints are not supported"):
        engine.open(read_asset(path), floor=None)


def test_newton_keeps_a_joint_within_its_speed_limit(engine, arm):
    """Newton's MuJoCo solver has no joint speed limit: the bar would swing at up to 680 deg/s, not 90."""
    if engine.name != "newton":
        pytest.skip("PhysX has its own speed limit")
    engine.open(arm, floor=None)
    sim = engine.sim
    sim.reset()
    sim.targets({"arm_joint": math.radians(30)})
    speeds = []
    for _ in range(50):  # 0.05 s: the bar is still on its way
        sim.advance(2)  # the clamp acts in each step of a CUDA graph
        speeds.append(abs(float(sim.s0.joint_qd.numpy()[sim.qd_at["arm_joint"]])))
    assert max(speeds) == pytest.approx(math.radians(90), rel=1e-5)


def test_a_measurement_that_runs_out_of_a_solver_buffer_runs_again_with_a_larger_one(engine, arm, monkeypatch):
    """MuJoCo Warp leaves out the contacts and constraints that do not fit in its buffers. With buffers this small,
    and no larger ones, the bar would go through the floor to 0.3 rad.
    """
    if engine.name != "newton":
        pytest.skip("the buffers are MuJoCo Warp's")
    from proofmass_check.engines import newton as newton_engine

    engine.open(arm, floor=0.2)  # just under the bar
    newton_sizes = engine.settle({"arm_joint": 0.3}, seconds=0.5)  # drives the bar down onto the floor
    monkeypatch.setattr(newton_engine, "FIRST_SIZES", {"njmax": 4, "nconmax": 4})  # the move needs 24 and 16
    engine.open(arm, floor=0.2)
    small_sizes = engine.settle({"arm_joint": 0.3}, seconds=0.5)
    assert newton_sizes.positions["arm_joint"] < 0.1  # the floor stops the bar
    assert small_sizes.positions == pytest.approx(newton_sizes.positions, abs=1e-6)


def test_a_buffer_that_runs_out_before_the_last_step_grows(engine, arm, monkeypatch):
    """Newton clears MuJoCo Warp's overflow bits at each step. From the last step's bits alone, the engine would take
    the result of a run that left out constraints on its way. For LeKiwi on rollers, that can turn DRIVE into a FAIL.
    """
    if engine.name != "newton":
        pytest.skip("the buffers are MuJoCo Warp's")
    from proofmass_check.engines import newton as newton_engine

    monkeypatch.setattr(newton_engine, "FIRST_SIZES", {"njmax": 4})  # the bar on the floor needs 8
    engine.open(arm, floor=0.2)  # just under the bar
    sim = engine.sim
    sim.reset()
    sim.targets({"arm_joint": 0.3})  # down onto the floor, where the buffer runs out
    sim.run(0.5)
    sim.targets({"arm_joint": -0.3})  # and up again, where it does not
    sim.run(0.5)
    assert sim.solver.mjw_data.overflow.numpy()[0] == 0  # what the last step says
    assert sim.grow()
    sim.reset()
    assert not sim.grow()  # a reset starts the count again


def test_an_asset_after_another_gives_the_same_results(engine, arm, prop):
    """`run` with several assets runs them in one start of the engine, so a run must not depend on the one before.

    Newton's numbers can differ from run to run (docs/spec.md, section 5), so there only the verdicts must match.
    """
    first = verdicts(engine, arm)
    verdicts(engine, prop)
    again = verdicts(engine, arm)
    if engine.name == "newton":
        first, again = ({k: v for k, (v, _) in r.items()} for r in (first, again))
    assert again == first


@pytest.mark.parametrize("name", ["prop", "arm", "cabinet", "gripper", "rover", "loose_arm", "soft_arm"])
def test_a_replay_changes_no_result(engine, name, request):
    """Recording only reads the state (docs/gui.md, section 5.5). In Newton, numbers can differ from run to run,
    so there only the verdicts must match.
    """
    import numpy as np

    from proofmass_check import replay
    from proofmass_check.rules import DROP_HEIGHT, GRAVITY
    from proofmass_check.runner import STATIC

    no_clip = {"LOAD", "TORQUE", *STATIC}  # they run no step

    asset = request.getfixturevalue(name)
    recorder = replay.Recorder.for_asset(asset)
    without, recorded = verdicts(engine, asset), verdicts(engine, asset, recorder)
    if engine.name == "newton":
        without, recorded = ({k: v for k, (v, _) in r.items()} for r in (without, recorded))
    assert recorded == without
    ran = {c for c, v in recorded.items() if (v if engine.name == "newton" else v[0]) != "N/A"} - no_clip
    assert {c.check for c in recorder.clips} == ran
    for clip in recorder.clips:
        frames = np.stack(clip.frames)
        times = frames[:, 0]
        a = clip.arguments
        seconds = a["close_seconds"] + a["pull_seconds"] if clip.operation == "trial" else a["seconds"]
        assert times[0] == 0 and np.all(np.diff(times) > 0), clip.check
        assert times[-1] == pytest.approx(seconds, abs=0.02), clip.check  # the state the check measured
        assert 0.025 < np.median(np.diff(times)) < 0.04, clip.check  # about replay.FPS frames per second
        width = 1 + 7 * (len(recorder.bodies) + (clip.box is not None))
        forces = frames[:, width:]
        assert forces.shape[1] == len(recorder.joints) and np.isfinite(frames[:, :width]).all(), clip.check
        assert np.isnan(forces[0]).all(), clip.check  # the first frame comes before any step
        # A joint has a force in every later frame, or in none: one the engine does not read.
        assert (np.isfinite(forces[1:]).all(axis=0) | np.isnan(forces[1:]).all(axis=0)).all(), clip.check
    if name == "arm":
        # Held still against gravity, the drive gives the arm's weight times its lever, 1.44 kg at 0.2 m. The
        # weight turns the arm in the joint's positive direction, about +Y, so the drive pushes back.
        (hold,) = [c for c in recorder.clips if c.check == "HOLD"]
        assert recorder.joints == ("arm_joint",)
        assert hold.frames[-1][-1] == pytest.approx(-1.44 * GRAVITY * 0.2, rel=0.05)
    if name == "prop":  # the first frame is after the lift
        (drop,) = recorder.clips
        z = drop.frames[0][3]
        assert z == pytest.approx(asset.bodies["/unit_box/box"].pose[2, 3] + DROP_HEIGHT, abs=1e-3)
