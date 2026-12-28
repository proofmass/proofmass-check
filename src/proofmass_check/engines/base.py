# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""What an engine must do for the checks.

An engine only runs the simulation. It does not decide which checks run or whether they pass:
plan.py and the modules in checks/ do that, the same way for every engine. So an engine gives a
few small operations, each starting from the asset's rest pose, and reports what it measured.

All values are in SI units, and joint values are in radians or metres.

For a run with a replay, the runner gives the engine a recorder before open(). Each operation, and
each trial of a grip scene, then gives it frames (replay.Recorder.frame): one at its start, after
the reset and any lift; one every replay.FPS-th of a simulated second, to the nearest step; and one
at its end. Each frame after the first also has the force at each joint of the recorder, after the
last step. Recording only reads the state, so it changes no result.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from proofmass_check.model import Asset, GripperSite
from proofmass_check.replay import Recorder


class EngineBuildError(RuntimeError):
    """The engine cannot build this asset at all, for a reason its own message gives.

    The run stops with that message as its error, without a traceback: it is about the asset and the
    engine, not a fault of proofmass-check.
    """


class EngineMismatchError(RuntimeError):
    """The engine ran another simulation than the checks asked for, so its numbers say nothing about the asset.

    The run stops with that message as its error, without a traceback. A scenario does not catch it.
    """


@dataclass(frozen=True)
class LoadOutcome:
    """How the engine built the asset.

    `missing` and `unknown` compare the engine's joints with the USD's. What an engine can compare
    depends on how it builds the asset, so each engine's docstring says what it compares.
    """

    missing: tuple[str, ...] = ()  # USD joints the engine did not build
    unknown: tuple[str, ...] = ()  # engine joints the reader does not know
    masses: Mapping[str, float] = field(default_factory=dict)  # kg, by body path
    coms: Mapping[str, np.ndarray] = field(default_factory=dict)  # centre of mass in the body's frame, m
    # Moving joints of the USD that the engine gives no list to compare with, so LOAD cannot say that it built them
    not_compared: tuple[str, ...] = ()
    # Joints the engine builds but cannot drive or measure one by one yet. The run leaves them out
    # of every check and says so in its notes, so they never pass by default.
    not_addressable: tuple[str, ...] = ()
    # Inertia the engine added to a joint to keep its drive steady, by joint name: kg m2, or kg along a prismatic one
    added_armature: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True, eq=False)
class DropOutcome:
    """The asset after a drop."""

    poses: Mapping[str, tuple[np.ndarray, np.ndarray]]  # body path: (3x3 rotation, position)
    root_speed: float  # m/s, of the root body
    finite: bool  # False when any value became NaN or infinite


@dataclass(frozen=True)
class JointState:
    """The joints after a settle."""

    positions: Mapping[str, float]  # rad or m, by joint name
    finite: bool
    max_speed: float  # the fastest joint at the end, rad/s or m/s


@dataclass(frozen=True, eq=False)
class Motion:
    """A move measured at every step."""

    speeds: Mapping[str, np.ndarray]  # each moved joint's speed at every step, rad/s or m/s
    positions: Mapping[str, float]  # every driven joint at the end
    finite: bool


@dataclass(frozen=True, eq=False)
class GripBox:
    """The box a gripper closes on: a full size along (closing, grip line, approach), in m."""

    size: tuple[float, float, float]
    centre: np.ndarray
    rotation: np.ndarray  # 3x3, columns: the box's axes in the world


@dataclass(frozen=True, eq=False)
class GripSetup:
    """What a grip scene needs."""

    site: GripperSite
    box: GripBox
    close: Mapping[str, float]  # finger joints and the limit each one closes to
    hold: Mapping[str, float]  # the other position-driven joints and their rest positions
    close_seconds: float  # time the fingers get to close
    pull_seconds: float  # how long a pull lasts
    shake_hz: float  # frequency of the shaking pull


@dataclass(frozen=True, eq=False)
class GripOutcome:
    """One pull on the box."""

    motion: np.ndarray  # how the box moved relative to the hand during the pull, in the world, m
    closed: Mapping[str, float]  # finger joint positions after closing, before the pull
    finite: bool


@dataclass(frozen=True, eq=False)
class BaseTrace:
    """The root body of a wheeled robot, recorded while it drives."""

    times: np.ndarray  # (n,), s
    positions: np.ndarray  # (n, 3), m
    rotations: np.ndarray  # (n, 3, 3)
    # (n, k), rad: the angle of each wheel joint drive() got, in the order of its wheels, unwrapped. None from an
    # engine that does not read them.
    wheel_angles: np.ndarray | None = None


@dataclass(frozen=True)
class World:
    """The surroundings of a scenario's drive (scenarios.py), where they differ from the checks'.

    gravity: m/s2, in the stage's frame. A slope tilts it; the floor stays level.
    friction: each contact of the robot gets min(its collider's own friction, friction), and at least
    rules.MIN_FRICTION, in every engine. A collider with no material has its engine's own friction:
    PhysX's default is 0.5, Newton's 1.0.
    """

    gravity: tuple[float, float, float]
    friction: float


def ramped(wheels: Mapping[str, float], ramp: Mapping[str, float], t: float) -> dict[str, float]:
    """The wheels' speed targets t seconds after a drive starts from rest: a wheel in ramp (rad/s2) reaches its speed
    (rad/s) at that rate, as its controller does; the others have theirs from the start (docs/spec.md, 4.2)."""
    return {
        name: speed if name not in ramp else float(np.sign(speed)) * min(abs(speed), ramp[name] * t)
        for name, speed in wheels.items()
    }


def ramp_seconds(wheels: Mapping[str, float], ramp: Mapping[str, float]) -> float:
    """How long the slowest ramp of ramped() lasts: 0 without one."""
    return max((abs(speed) / ramp[name] for name, speed in wheels.items() if name in ramp), default=0.0)


def names_in_asset(asset: Asset, listed: Iterable[tuple[str, str]]) -> list[str]:
    """The asset's names of the joints that an engine lists, each as the path of its prim in the file and the name the
    engine gives it.

    The path says which joint it is, and the name does not: Isaac Sim calls the second joint1 of a file joint1_0,
    which another joint of the file can have as its name. The name only tells the axes of one D6 joint apart: Isaac
    Sim uses the name that its MJCF importer gives an axis, else joint1:0, joint1:1 and joint1:2 for rotX, rotY and
    rotZ. An engine can add to the path of a joint with several axes the number of the axis. A joint that this does
    not find keeps its path, or an axis its own name: LOAD then fails, as the asset has no joint of that name.
    """
    names = []
    for path, own in listed:
        here = [j for j in asset.joints if j.prim == path]
        axes = here or [j for j in asset.joints if re.fullmatch(re.escape(j.prim) + r"\d+", path)]
        named = [j for j in axes if re.fullmatch(re.escape(j.repeated or j.name) + r"(_\d+)?", own)]
        numbered = [j for j in here if j.revolute and own.endswith(f":{'XYZ'.index(j.axis)}")]
        found = here if len(here) == 1 else named or numbered
        names.append(found[0].name if len(found) == 1 else own if here or not path else path)
    return names


class GripScene(Protocol):
    def trial(self, mass: float, direction: np.ndarray, shake: bool) -> GripOutcome:
        """From the rest pose, close the fingers on a box of this mass, then pull the box.

        The box has no weight. The pull is mass x g along direction for pull_seconds. With shake,
        it is mass x g x (1 + sin(2 pi shake_hz t)).
        """
        ...


class Engine(Protocol):
    name: str  # as on the command line: "physx", "newton"
    variant_sets: tuple[str, ...]  # the asset's variant sets this engine reads, preferred first
    supported: frozenset[str]  # the check IDs this engine can run
    reads_mjc_actuators: bool  # a joint without PhysicsDriveAPI takes the drive of its MjcActuator
    recorder: Recorder | None  # the runner sets it before open(): a Recorder for a run with a replay, or None

    def version(self) -> Mapping[str, str]:
        """The versions that affect results, for example {"isaacsim": "6.1.0"}."""
        ...

    def open(self, asset: Asset, floor: float | None, hold_base: bool = False) -> None:
        """Load the asset with its variants. floor is the floor height in m, or None for no floor.

        hold_base: load, settle, move, push and the grip scene hold the root body fixed where the file
        puts it, with no floor, as for a wheeled robot (Asset.wheeled) and a held asset (Asset.held).
        drop and drive do not hold it: drive puts a wheeled robot free on the floor. False: nothing is
        held, and every operation has the floor. Joints in asset.free_roots are switched off on the
        engine's stage.
        """
        ...

    def load(self) -> LoadOutcome: ...

    def drop(self, height: float, seconds: float) -> DropOutcome:
        """Lift every free body by height, then let the asset fall for seconds."""
        ...

    def settle(self, targets: Mapping[str, float], seconds: float) -> JointState:
        """Drive the position-driven joints to targets for seconds."""
        ...

    def move(self, targets: Mapping[str, float], seconds: float, step: float) -> Motion:
        """Like settle, but with the physics step `step`, and measured at every step."""
        ...

    def push(self, joint: str, effort: float, seconds: float) -> float:
        """Push one joint with a force (N) or torque (N m) for seconds; return where it ends."""
        ...

    def grip_scene(self, setup: GripSetup) -> GripScene: ...

    def drive(
        self,
        wheels: Mapping[str, float],
        steer: Mapping[str, float],
        seconds: float,
        lift: float,
        sample: float,
        world: World | None = None,
        ramp: Mapping[str, float] | None = None,
    ) -> BaseTrace:
        """A wheeled robot, free on the floor, from its rest pose lifted by lift (m).

        Wheel joints get these speeds (rad/s) and steering joints these angles (rad). The root
        body's pose, and the angle of each wheel joint, are recorded every `sample` seconds.
        world: the gravity and friction of a scenario; None for the checks' own.
        ramp: by wheel joint, the rate (rad/s2) at which its speed target grows from 0 to its speed (ramped()).
        """
        ...

    def close(self, exit_code: int = 0) -> None:
        """Stop the engine. After this, no other call is allowed.

        Isaac Sim ends the process here, so exit_code is the status the process ends with.
        """
        ...
