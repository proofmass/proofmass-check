# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""What PhysX ran against what the checks asked for, with a stand-in for PhysX's step events and for its stage."""

import importlib
import sys
import types

import pytest

from proofmass_check.engines import EngineMismatchError
from proofmass_check.engines.readback import StepClock, differences

DOWN = (0.0, 0.0, -9.81)
STEP = 1 / 240
PHYSX = "proofmass_check.engines.physx"


def clock(steps, step=STEP, scenes=(1,)):
    """The clock after PhysX has taken so many steps of `step` s in each scene."""
    ran = StepClock()
    for _ in range(steps):
        for scene in scenes:
            ran(step, types.SimpleNamespace(scene_path=scene))
    return ran


def test_a_run_as_asked_has_no_difference():
    single = (0.0, 0.0, -9.8100004196167)  # as PhysX holds it, in single precision
    assert differences(clock(1200), 1200, STEP, single, DOWN) == []
    assert differences(clock(0), 0, STEP, DOWN, DOWN) == []  # an operation too short for a step


def test_a_step_that_isaac_sim_put_back_to_its_default():
    """NVIDIA/simready-foundation#58: 60 steps a second where 240 were asked for."""
    (found,) = differences(clock(240, 1 / 60), 240, STEP, DOWN, DOWN)
    assert found == "it ran 240 steps for 4 s in all, not 240 steps for 1 s"


def test_two_steps_of_physics_for_each_step_of_a_check():
    (found,) = differences(clock(480), 240, STEP, DOWN, DOWN)
    assert found == "it ran 480 steps for 2 s in all, not 240 steps for 1 s"
    assert differences(clock(480, STEP / 2), 240, STEP, DOWN, DOWN)  # the time is right, the steps are not


def test_a_rate_one_step_a_second_lower_is_a_difference():
    assert differences(clock(240, 1 / 239), 240, STEP, DOWN, DOWN)


def test_no_step_event_is_a_difference():
    """A clock that PhysX never calls must not pass."""
    assert differences(StepClock(), 240, STEP, DOWN, DOWN) == ["it ran 0 steps for 0 s in all, not 240 steps for 1 s"]


def test_each_physics_scene_counts_its_own_steps():
    assert differences(clock(240, scenes=(1, 2)), 240, STEP, DOWN, DOWN) == []


def test_another_gravity_is_a_difference():
    assert differences(clock(1), 1, STEP, (0.0, 0.0, -0.0), DOWN) == [
        "its gravity is (0, 0, 0) m/s2, not (0, 0, -9.81)"
    ]
    tilted = (1.7035, 0.0, -9.661)  # a slope of 10 deg
    assert differences(clock(1), 1, STEP, tilted, tilted) == []
    assert len(differences(clock(1), 1, STEP, DOWN, tilted)) == 1
    assert differences(clock(1), 1, STEP, None, DOWN) == ["it gives no gravity"]


@pytest.fixture
def scene(monkeypatch, tmp_path):
    """A scene of the PhysX engine without Isaac Sim, after one operation of 240 steps that ran as asked."""
    isaacsim = types.ModuleType("isaacsim")
    isaacsim.__file__ = str(tmp_path / "isaacsim" / "__init__.py")
    monkeypatch.setitem(sys.modules, "isaacsim", isaacsim)
    monkeypatch.delitem(sys.modules, PHYSX, raising=False)
    physx = importlib.import_module(PHYSX)
    view = types.SimpleNamespace(get_gravity=lambda: DOWN)
    made = physx._Scene.__new__(physx._Scene)
    made.recorder, made.step, made.gravity = None, STEP, DOWN
    made.world = types.SimpleNamespace(physics_sim_view=view)
    made.clock, made._steps, made._recorded_at = clock(240), 240, 0
    made._own_physics_scenes = lambda: []
    yield made
    sys.modules.pop(PHYSX, None)  # it holds the stand-in


def test_an_operation_that_ran_as_asked_ends(scene):
    scene.end()


def test_an_operation_with_another_step_stops_the_run(scene):
    scene.clock = clock(240, 1 / 60)
    with pytest.raises(EngineMismatchError, match=r"PhysX did not run .*: it ran 240 steps for 4 s in all.* for 1 s$"):
        scene.end()


def test_the_error_names_the_assets_own_physics_scene(scene):
    scene.world.physics_sim_view.get_gravity = lambda: (0.0, 0.0, -1.62)
    scene._own_physics_scenes = lambda: ["/arm/physicsScene"]
    with pytest.raises(EngineMismatchError, match=r"-1\.62.*physics scene of its own \(/arm/physicsScene\)"):
        scene.end()


def test_a_new_operation_starts_the_clock_again(scene):
    scene.begin()
    assert scene.clock.scenes == {} and scene._steps == 0
    scene.end()
