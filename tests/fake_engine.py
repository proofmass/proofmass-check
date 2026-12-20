# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""An engine without physics, for unit tests of the checks.

IdealEngine does what a perfect simulator would do: drives reach their targets, limits stop them,
a dropped asset lands flat on the floor, a gripper holds anything. A test that needs a bad engine
overrides one method.

On a scenario's slope (a World with gravity tilted by an angle), the robot holds or drives as commanded while
tan(angle) <= the friction; steeper, its wheels slip and it slides down. A test can make its drives too weak
above an angle (weak_above: braked wheels turn, and driving wheels turn at half their command), or the
simulation give NaN above one (nan_above).

With a recorder, each operation records frames as a real engine does: at the start, replay.FPS
times per second, and at the end. Every body stays in its file pose, and the grip box at the origin.
Every joint has no force, from the second frame on: the first comes before any step.
"""

import math

import numpy as np

from proofmass_check import replay
from proofmass_check.checks import TITLES
from proofmass_check.engines.base import BaseTrace, DropOutcome, GripOutcome, JointState, LoadOutcome, Motion
from proofmass_check.geometry import lowest_collider


def record(recorder, asset, seconds, box=False):
    """The frames of one operation of `seconds`, when the run has a recorder."""
    if recorder is None:
        return
    rows = [np.r_[b.pose[:3, 3], 1.0, 0.0, 0.0, 0.0] for b in asset.bodies.values()]
    if box:
        rows.append(np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]))
    forces = np.zeros(len(recorder.joints))
    for t in [k / replay.FPS for k in range(math.ceil(seconds * replay.FPS - 1e-9))] + [seconds]:
        recorder.frame(t, np.array(rows), forces if t else None)


def on_slope(world):
    """The slope's angle (deg), the direction down it, and how fast the robot slides down it (m/s2): 0 while the
    friction holds it."""
    if world is None:
        return 0.0, np.zeros(2), 0.0
    gx, gy, gz = world.gravity
    along = math.hypot(gx, gy)
    downhill = np.array([gx, gy]) / along if along else np.zeros(2)
    slip = max(along - world.friction * -gz, 0.0)  # steeper than the friction holds: m/s2 down the slope
    return math.degrees(math.atan2(along, -gz)), downhill, slip


class IdealEngine:
    name = "fake"
    variant_sets = ("PhysX",)
    reads_mjc_actuators = False
    supported = frozenset(TITLES)
    recorder = None  # the runner sets it for a run with a replay

    def __init__(self):
        self.asset = None
        self.floor = None
        self.calls = []  # (operation, arguments), in order
        self.weak_above = None  # deg: on a steeper slope the drives are too weak
        self.nan_above = None  # deg: on a steeper slope the simulation gives NaN
        self.worlds = []  # the World of each drive, None for the checks'
        self.ramps = []  # the ramp of each drive: its wheels never slip, so a ramp changes nothing else here

    def version(self):
        return {"fake": "1"}

    def open(self, asset, floor, hold_base=False):
        self.asset, self.floor, self.hold_base = asset, floor, hold_base

    def load(self):
        bodies = self.asset.bodies.values()
        return LoadOutcome(masses={b.path: b.mass or 1.0 for b in bodies}, coms={b.path: b.com for b in bodies})

    def drop(self, height, seconds):
        """Every body keeps its file rotation; the asset lands with its lowest collider on the floor."""
        bodies = self.asset.bodies.values()
        lowest = min(lowest_collider(b, b.pose[:3, :3], b.pose[:3, 3]) for b in bodies)
        shift = np.array([0.0, 0.0, self.floor - lowest])
        poses = {b.path: (b.pose[:3, :3], b.pose[:3, 3] + shift) for b in bodies}
        record(self.recorder, self.asset, seconds)
        return DropOutcome(poses=poses, root_speed=0.0, finite=True)

    def _clip(self, name, value):
        j = self.asset.joint(name)
        return float(np.clip(value, j.lower, j.upper))

    def settle(self, targets, seconds):
        self.calls.append(("settle", dict(targets), seconds))
        record(self.recorder, self.asset, seconds)
        return JointState({n: self._clip(n, v) for n, v in targets.items()}, finite=True, max_speed=0.0)

    def move(self, targets, seconds, step):
        """Each joint that moves goes at exactly its speed limit."""
        self.calls.append(("move", dict(targets), seconds))
        record(self.recorder, self.asset, seconds)
        steps = round(seconds / step)
        speeds = {}
        for name, target in targets.items():
            j = self.asset.joint(name)
            moving = target != j.rest and math.isfinite(j.max_speed)
            speeds[name] = np.full(steps, j.max_speed if moving else 0.0)
        return Motion(speeds=speeds, positions={n: self._clip(n, v) for n, v in targets.items()}, finite=True)

    def push(self, joint, effort, seconds):
        self.calls.append(("push", joint, effort))
        record(self.recorder, self.asset, seconds)
        j = self.asset.joint(joint)
        return j.upper if effort > 0 else j.lower

    def grip_scene(self, setup):
        return IdealGrip(setup, self)

    def drive(self, wheels, steer, seconds, lift, sample, world=None, ramp=None):
        """A robot on wheels that never slip: the left and right wheel speeds set its speed and yaw rate. Omni
        wheels set its velocity and yaw rate, as least squares fits them to what each wheel rolls along its roll.
        On a slope, see the module's text."""
        record(self.recorder, self.asset, seconds)
        self.worlds.append(world)
        self.ramps.append(ramp)
        angle, downhill, slip = on_slope(world)
        weak = self.weak_above is not None and angle > self.weak_above
        turning = 0.5 if weak and any(wheels.values()) else 1.0
        wheels = {name: v * turning for name, v in wheels.items()} if not slip else wheels
        base = self.asset.wheeled
        by_name = {w.name: w for w in base.wheels}

        def side_speed(side):
            speeds = [v * by_name[n].radius * by_name[n].spin for n, v in wheels.items() if by_name[n].side == side]
            return sum(speeds) / len(speeds) if speeds else 0.0

        if base.drive == "omni":
            rows, rolled = [], []
            for name, v in wheels.items():
                w = by_name[name]
                dx, dy = w.centre[0] - base.axle_centre[0], w.centre[1] - base.axle_centre[1]
                rows.append([w.roll[0], w.roll[1], w.roll[1] * dx - w.roll[0] * dy])
                rolled.append(v * w.radius * w.spin)
            vx, vy, rate = np.linalg.lstsq(np.array(rows), np.array(rolled), rcond=None)[0]
        else:
            left, right = side_speed("left"), side_speed("right")
            vx, vy, rate = (left + right) / 2, 0.0, (right - left) / base.track
        if slip:  # the wheels spin in place, and the robot slides down
            vx = vy = rate = 0.0
        braked_rolls = weak and not any(wheels.values()) and not slip  # the drives let the wheels turn
        root = self.asset.bodies[self.asset.root_body].pose[:3, 3]
        axle0 = np.array([base.axle_centre[0], base.axle_centre[1], root[2]])
        times, positions, rotations, angles = [], [], [], []
        for k in range(round(seconds / sample) + 1):
            t = k * sample
            yaw = rate * t
            if rate:  # the body's velocity (vx, vy) turns with it
                ahead, aside = math.sin(yaw), 1 - math.cos(yaw)
                x, y = (vx * ahead - vy * aside) / rate, (vx * aside + vy * ahead) / rate
            else:
                x, y = vx * t, vy * t
            down = 0.5 * slip * t**2 + (0.1 * t if braked_rolls else 0.0)
            x, y = x + down * downhill[0], y + down * downhill[1]
            r = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
            times.append(t)
            positions.append(axle0 + np.array([x, y, 0.0]) - r @ (axle0 - root))
            rotations.append(r)
            rolled = 0.1 * t / base.radius if braked_rolls else 0.0
            angles.append([v * t + rolled for v in wheels.values()])
        positions = np.array(positions)
        if self.nan_above is not None and angle > self.nan_above:
            positions[len(positions) // 2 :] = np.nan
        return BaseTrace(
            np.array(times), positions, np.array(rotations), np.array(angles, float).reshape(len(times), -1)
        )

    def close(self, exit_code=0):
        self.closed_with = exit_code


class IdealGrip:
    """Fingers that stop on the box halfway to their limits, and a box that moves 1 mm along the pull."""

    def __init__(self, setup, engine=None):
        self.setup = setup
        self.engine = engine  # for its recorder and asset
        self.trials = []

    def trial(self, mass, direction, shake):
        self.trials.append((mass, tuple(np.round(direction, 6)), shake))
        if self.engine is not None:
            seconds = self.setup.close_seconds + self.setup.pull_seconds
            record(self.engine.recorder, self.engine.asset, seconds, box=True)
        closed = {name: limit / 2 for name, limit in self.setup.close.items()}
        return GripOutcome(motion=0.001 * np.asarray(direction, float), closed=closed, finite=True)
